"""Research pipeline: discover, fetch, extract, validate, cache.

Only validation uses an LLM, and it sees just the passages relevant to the query.
"""

import logging
import math
import uuid
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit

import trafilatura
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import research_validation_agent
from app.core.config import get_settings
from app.core.errors import NotFound
from app.core.text import content_hash, query_terms, relevant_passages
from app.models import BlogResearch, BlogTopic, SourceReference
from app.models.enums import ResearchStatus
from app.schemas.settings import AutomationConfig
from app.services import settings_service, source_discovery
from app.services.http_fetch import FetchError, fetch, robots_allows

log = logging.getLogger(__name__)

EXTRACT_CHARS = 3000
_USER_CONTENT = ("reddit.com", "quora.com", "medium.com", "blogspot.com", "tumblr.com", "substack.com", "facebook.com")


def query_key(query: str) -> str:
    """Word order and stopwords do not change what we would look up."""
    return content_hash(*sorted(query_terms(query)))


def find_cached(db: Session, query: str) -> BlogResearch | None:
    """Expired research is never reused, so stale time-sensitive facts drop out."""
    return db.scalar(
        select(BlogResearch)
        .where(
            BlogResearch.query_key == query_key(query),
            BlogResearch.status == ResearchStatus.validated,
            BlogResearch.expires_at > datetime.now(UTC),
        )
        .order_by(BlogResearch.retrieved_at.desc())
        .limit(1)
    )


def create(
    db: Session, query: str, topic_id: uuid.UUID | None, user_id: uuid.UUID | None
) -> BlogResearch:
    research = BlogResearch(
        query=query[:500], query_key=query_key(query), topic_id=topic_id, created_by=user_id
    )
    db.add(research)
    db.flush()
    return research


def get(db: Session, research_id: uuid.UUID) -> BlogResearch:
    research = db.get(BlogResearch, research_id)
    if not research:
        raise NotFound("Research not found")
    return research


def collect_sources(
    db: Session, research: BlogResearch, seed_urls: list[str], broad: bool = False
) -> int:
    """Fetches pages into source_references, keeping any already collected."""
    cfg = settings_service.get_config(db)
    seeds = [
        {"title": "", "url": url, "publisher": urlsplit(url).hostname or "", "date": "", "seed": True}
        for url in seed_urls
    ]
    have = {s.url for s in research.sources}
    limit = cfg.max_sources + (2 if broad else 0)
    tried = 0
    topic = db.get(BlogTopic, research.topic_id) if broad and research.topic_id else None
    keyword = topic.primary_keyword if topic else ""
    for item in seeds + source_discovery.candidates(research.query, broad, keyword):
        if len(have) >= limit or tried >= limit * 4:
            break
        host = (urlsplit(item["url"]).hostname or "").removeprefix("www.")
        if item["url"] in have or _matches(host, source_discovery.UNREADABLE):
            continue
        tried += 1
        source = _read(item, research.query)
        if source and source.url not in have:
            source.position = len(have)
            research.sources.append(source)
            have.add(source.url)
    research.status = ResearchStatus.running
    research.retrieved_at = datetime.now(UTC)
    db.flush()
    return len(have)


def _read(item: dict, query: str) -> SourceReference | None:
    try:
        if not robots_allows(item["url"]):
            return None
        page = fetch(item["url"])
    except FetchError as exc:
        log.info("Skipping %s: %s", item["url"], exc)
        return None
    if page.status != 200 or "html" not in page.content_type:
        return None
    document = trafilatura.bare_extraction(page.text, url=page.url, with_metadata=True)
    if not document or not document.text or len(document.text) < 300:
        return None
    terms = query_terms(query)
    lowered = document.text.lower()
    matched = sum(t.removesuffix("s") in lowered for t in terms)
    # Capped at 3, or long topic titles would reject good pages. URLs a person
    # supplied are trusted to be relevant.
    if terms and not item.get("seed") and matched < min(3, math.ceil(len(terms) * 2 / 3)):
        return None
    published = _parse_date(document.date)
    level, reason = credibility(page.url, document.author, published)
    return SourceReference(
        url=page.url,
        title=(document.title or item["title"] or page.url)[:500],
        publisher=(document.sitename or item["publisher"])[:200],
        published_on=published,
        retrieved_at=datetime.now(UTC),
        credibility=level,
        credibility_reason=reason,
        extract=relevant_passages(document.text, query, EXTRACT_CHARS) or document.text[:EXTRACT_CHARS],
    )


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def credibility(url: str, author: str | None, published: date | None) -> tuple[str, str]:
    """A transparent heuristic. It guides review and does not prove accuracy."""
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    labels = host.split(".")
    if {"gov", "edu", "mil"} & set(labels[-2:]) or labels[-2:-1] == ["ac"]:
        return "high", "Government or academic domain"
    if _matches(host, _USER_CONTENT):
        return "low", "User-generated content platform"
    if host.endswith("wikipedia.org"):
        return "medium", "Community-edited reference; confirm key facts at the primary source"
    if parts.scheme != "https":
        return "low", "Not served over HTTPS"
    if author and published:
        return "medium", "Named author and publication date"
    return "medium" if published else "low", "Publication date shown" if published else "No author or date found"


def validate(db: Session, research: BlogResearch, use_cache: bool = True) -> bool:
    """Extracts facts with one LLM call. Returns whether they meet the thresholds."""
    cfg = settings_service.get_config(db)
    sources = list(research.sources)
    if not sources:
        research.status = ResearchStatus.insufficient
        research.error = "No readable sources were found."
        if not get_settings().tavily_api_key:
            research.error += " Web search is off because TAVILY_API_KEY is not set on the server."
        return False

    result = research_validation_agent.run(
        query=research.query,
        sources=[
            {"title": s.title, "publisher": s.publisher, "published_on": s.published_on, "extract": s.extract}
            for s in sources
        ],
        today=datetime.now(UTC).date().isoformat(),
        use_cache=use_cache,
    )
    research.summary = result.summary
    research.facts = [
        {
            "claim": f.claim,
            "quote": f.quote,
            "time_sensitive": f.time_sensitive,
            "source_url": sources[f.source - 1].url,
            "credibility": sources[f.source - 1].credibility,
        }
        for f in result.facts
    ]
    research.assumptions = result.assumptions
    research.conflicts = result.conflicts
    research.outdated = result.outdated
    research.expires_at = _expiry(cfg, any(f.time_sensitive for f in result.facts))

    used = {f["source_url"] for f in research.facts}
    ok = len(research.facts) >= cfg.min_facts and len(used) >= cfg.min_sources
    research.status = ResearchStatus.validated if ok else ResearchStatus.insufficient
    research.error = (
        ""
        if ok
        else f"Found {len(research.facts)} verified facts from {len(used)} sources; "
        f"{cfg.min_facts} facts from {cfg.min_sources} sources are required."
    )
    db.flush()
    return ok


def _expiry(cfg: AutomationConfig, time_sensitive: bool) -> datetime:
    """Research holding time-sensitive facts is cached for at most one day."""
    days = min(cfg.research_cache_days, 1) if time_sensitive else cfg.research_cache_days
    return datetime.now(UTC) + timedelta(days=days)


def run(db: Session, research: BlogResearch, seed_urls: list[str], refresh: bool = False) -> bool:
    """Standalone research, outside a workflow."""
    if refresh:
        seed_urls = seed_urls or [s.url for s in research.sources]
        research.sources.clear()
        db.flush()
    cfg = settings_service.get_config(db)
    for attempt in range(cfg.max_research_attempts):
        before = len(research.sources)
        found = collect_sources(db, research, seed_urls, broad=attempt > 0)
        if attempt and found == before:
            # Nothing new to validate, so do not spend another call. Collecting set
            # the status back to running, so restore the last validation's outcome.
            research.status = ResearchStatus.insufficient
            db.flush()
            break
        if validate(db, research, use_cache=not refresh):
            return True
    return False
