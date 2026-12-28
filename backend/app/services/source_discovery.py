"""Finds candidate source URLs without spending LLM tokens.

Uses open APIs (GDELT news, Hacker News, Wikipedia), plus Tavily when a key is
configured. Every provider is best-effort: one failing never blocks the others.
"""

import json
import logging
import threading
import time
from urllib.parse import quote, urlencode, urlsplit

import httpx

from app.core.config import get_settings
from app.core.text import query_terms
from app.services import cache_service
from app.services.http_fetch import FetchError, fetch

log = logging.getLogger(__name__)

_gdelt_lock = threading.Lock()
_gdelt_last = 0.0
GDELT_SPACING = 5.5
# Pages that cannot be read without a login or JavaScript.
UNREADABLE = (
    "youtube.com", "youtu.be", "twitter.com", "x.com", "news.google.com", "instagram.com", "tiktok.com",
    "facebook.com", "linkedin.com",
)


def _get_json(url: str) -> dict:
    page = fetch(url, accept="application/json")
    if page.status != 200:
        raise FetchError(f"{urlsplit(url).hostname} returned {page.status}")
    return json.loads(page.text)


def _gdelt(query: str, limit: int) -> list[dict]:
    """GDELT allows one request every 5 seconds."""
    global _gdelt_last
    terms = " ".join(t for t in query_terms(query) if len(t) > 2)[:120]
    if not terms:
        return []
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urlencode(
        {
            "query": f"{terms} sourcelang:english",
            "mode": "artlist",
            "format": "json",
            "maxrecords": limit,
            "timespan": "30d",
            "sort": "hybridrel",
        }
    )
    with _gdelt_lock:
        for attempt in range(2):
            time.sleep(max(0.0, _gdelt_last + GDELT_SPACING - time.monotonic()))
            _gdelt_last = time.monotonic()
            try:
                data = _get_json(url)
                break
            except FetchError:
                if attempt:
                    raise
    return [
        {
            "title": a["title"].strip(),
            "url": a["url"],
            "publisher": a.get("domain", ""),
            "date": f"{a['seendate'][:4]}-{a['seendate'][4:6]}-{a['seendate'][6:8]}",
        }
        for a in data.get("articles", [])
        if a.get("title") and a.get("url") and a.get("seendate")
    ]


def _hacker_news(query: str, limit: int) -> list[dict]:
    since = int(time.time()) - 365 * 86400
    data = _get_json(
        "https://hn.algolia.com/api/v1/search?"
        + urlencode(
            {
                "query": query,
                "optionalWords": query,  # rank by matching words instead of requiring all
                "tags": "story",
                "hitsPerPage": limit,
                "numericFilters": f"points>5,created_at_i>{since}",
            }
        )
    )
    return [
        {
            "title": h["title"],
            "url": h["url"],
            "publisher": urlsplit(h["url"]).hostname or "",
            "date": h["created_at"][:10],
        }
        for h in data.get("hits", [])
        if h.get("url") and h.get("title")
    ]


def _wikipedia(query: str, limit: int) -> list[dict]:
    if not get_settings().http_contact:
        return []  # Wikimedia's robot policy requires a contact in the User-Agent
    data = _get_json(
        "https://en.wikipedia.org/w/api.php?"
        + urlencode({"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": limit})
    )
    return [
        {
            "title": r["title"],
            "url": "https://en.wikipedia.org/wiki/" + quote(r["title"].replace(" ", "_")),
            "publisher": "en.wikipedia.org",
            "date": r["timestamp"][:10],
        }
        for r in data["query"]["search"]
    ]


def _tavily(query: str, limit: int) -> list[dict]:
    key = get_settings().tavily_api_key
    if not key:
        return []
    response = httpx.post(
        "https://api.tavily.com/search",
        json={"query": query, "max_results": limit, "exclude_domains": list(UNREADABLE)},
        headers={"Authorization": f"Bearer {key.get_secret_value()}"},
        timeout=20,
    )
    response.raise_for_status()
    return [
        {
            "title": r.get("title", ""),
            "url": r["url"],
            "publisher": urlsplit(r["url"]).hostname or "",
            "date": (r.get("published_date") or "")[:10] or "unknown",
        }
        for r in response.json().get("results", [])
    ]


def _relevant(item: dict, terms: list[str]) -> bool:
    """Cheap title filter. Pages are checked again after they are read."""
    text = item["title"].lower()
    matched = sum(t.rstrip("s") in text for t in terms)
    return matched >= min(2, len(terms))


def _collect(query: str, plan: list[tuple], cache_seconds: int) -> list[dict]:
    # The limits are part of the key, or a broader search would get the narrow one's results.
    key = f"discover:{[(f.__name__, n) for f, n in plan]}:{query.lower().strip()}"
    if (cached := cache_service.get(key)) is not None:
        return cached
    terms = query_terms(query)
    found: dict[str, dict] = {}
    for provider, limit in plan:
        try:
            for item in provider(query, limit):
                # Tavily ranks by meaning, so a good result may not repeat the words.
                if provider is _tavily or _relevant(item, terms):
                    found.setdefault(item["url"], item)
        except (FetchError, httpx.HTTPError, ValueError, KeyError) as exc:
            log.warning("Source provider %s failed: %s", provider.__name__, exc)
    items = list(found.values())
    if items:
        cache_service.put(key, items, cache_seconds)
    return items


def signals(niche: str, limit: int = 30) -> list[dict]:
    """Recent headlines, used as evidence for topic discovery."""
    plan = [(_tavily, 10), (_gdelt, 25), (_hacker_news, 15)]
    return _collect(niche, plan, 3600)[:limit]


def candidates(query: str, broad: bool = False, keyword: str = "") -> list[dict]:
    """URLs worth reading for a research query, best providers first.

    Many sites block automated reading, so this returns more than are needed. A
    broad search asks for more again, and also searches for the topic's keyword.
    """
    size = 10 if broad else 6
    plan = [(_tavily, 20 if broad else 12), (_wikipedia, 3), (_gdelt, size), (_hacker_news, size)]
    found = _collect(query, plan, 3600)
    if broad and keyword and query_terms(keyword) != query_terms(query):
        known = {item["url"] for item in found}
        extra = _collect(keyword, [(_tavily, 20), (_wikipedia, 3)], 3600)
        found = found + [item for item in extra if item["url"] not in known]
    return found
