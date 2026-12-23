import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents import backlink_strategy_agent
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.text import clip, headings, normalise
from app.models import BacklinkRecord, BacklinkVerificationLog, BlogArticle
from app.models.enums import (
    BacklinkStatus,
    GenerationStatus,
    LinkAttribute,
    PublicationStatus,
    VerificationResult,
)
from app.services import article_service, link_checker, platform_service, settings_service
from app.services.link_checker import LinkCheck

# States in which the external page is live, so checking for the link makes sense.
LIVE = {
    BacklinkStatus.published,
    BacklinkStatus.link_detected,
    BacklinkStatus.link_not_found,
    BacklinkStatus.removed,
}
# Changes a person may make by hand. Live and verified states need evidence.
MANUAL = {
    BacklinkStatus.suggested,
    BacklinkStatus.approved,
    BacklinkStatus.ready_to_publish,
    BacklinkStatus.platform_rejected,
    BacklinkStatus.skipped,
}
GENERIC_ANCHORS = {"click here", "here", "read more", "this", "link", "website", "this article", "learn more"}


def get(db: Session, backlink_id: uuid.UUID) -> BacklinkRecord:
    link = db.get(BacklinkRecord, backlink_id)
    if not link:
        raise NotFound("Backlink not found")
    return link


def suggest(db: Session, article: BlogArticle, use_cache: bool = True) -> list[BacklinkRecord]:
    """Replaces untouched suggestions. Anything a person acted on is kept."""
    cfg = settings_service.get_config(db)
    contents = [
        c
        for c in platform_service.for_article(db, article.id)
        if not c.platform.is_primary
        and c.generation_status in (GenerationStatus.generated, GenerationStatus.approved)
        and c.publication_status != PublicationStatus.published
    ]
    if not contents:
        return []

    db.execute(
        delete(BacklinkRecord).where(
            BacklinkRecord.article_id == article.id, BacklinkRecord.status == BacklinkStatus.suggested
        )
    )
    used = list(db.scalars(select(BacklinkRecord.anchor_text).order_by(BacklinkRecord.created_at.desc()).limit(40)))
    website = str(cfg.website_url) if cfg.website_url else ""
    article_url = article_service.website_url(db, article.id)
    # Index 0 is the article itself. Its URL may not exist yet.
    targets: list[tuple[str, str | None]] = [(f"This article: {article.title}", article_url)]
    targets += [(f"{p.title}: {p.description}", str(p.url)) for p in cfg.site_pages[:30]]

    plan = backlink_strategy_agent.run(
        article_title=article.title,
        keyword=article.primary_keyword,
        targets=[label for label, _ in targets],
        platforms=[
            {
                "slug": c.platform.slug,
                "title": c.title,
                "outline": " | ".join(h for _, h in headings(c.body_markdown)) or c.body_markdown[:200],
                "link_guidance": c.platform.link_guidance,
            }
            for c in contents
        ],
        used_anchors=used[:20],
        use_cache=use_cache,
    )
    by_slug = {c.platform.slug: c for c in contents}
    per_platform: dict[str, int] = {}
    seen = [normalise(a) for a in used]
    created = []
    for item in plan.suggestions:
        content = by_slug.get(item.platform)
        if not content or not 0 <= item.target < len(targets) or not item.anchor_text.strip():
            continue
        if per_platform.get(item.platform, 0) >= 2:
            continue
        per_platform[item.platform] = per_platform.get(item.platform, 0) + 1
        link = BacklinkRecord(
            article_id=article.id,
            platform_id=content.platform_id,
            platform=content.platform,
            target_website=urlsplit(website).hostname or "",
            destination_url=targets[item.target][1],
            anchor_text=clip(item.anchor_text, 300),
            link_context=item.context,
            placement=clip(item.placement, 300),
            purpose=clip(item.purpose, 300),
            risk_flags=risk_flags(item.anchor_text, article.primary_keyword, seen, content.platform.slug)
            + ([item.spam_risk] if _is_risk(item.spam_risk) else []),
        )
        seen.append(normalise(item.anchor_text))
        db.add(link)
        created.append(link)
    article.seo = {**article.seo, "resource_opportunities": plan.resource_opportunities[:6]}
    db.flush()
    return created


def _is_risk(text: str) -> bool:
    return normalise(text).strip(".") not in ("", "none", "low", "no", "n/a", "minimal", "low risk")


def risk_flags(anchor: str, keyword: str, seen: list[str], platform: str) -> list[str]:
    flags, value = [], normalise(anchor)
    if value in seen:
        flags.append("This anchor text is already used elsewhere. Vary it.")
    if keyword and value == normalise(keyword):
        flags.append("Exact-match keyword anchor. A descriptive phrase looks more natural.")
    if value in GENERIC_ANCHORS:
        flags.append("Generic anchor text tells readers nothing about the destination.")
    if len(value.split()) > 10:
        flags.append("Long anchor text. Aim for 2 to 7 words.")
    if platform == "reddit":
        flags.append("Check the subreddit's self-promotion rules first.")
    if platform == "quora":
        flags.append("Disclose your affiliation with the linked website.")
    return flags


def set_status(link: BacklinkRecord, status: str) -> None:
    if status not in MANUAL:
        raise Unprocessable("This status is set by recording a publication or verifying the link.")
    if link.status in LIVE and status in (BacklinkStatus.suggested, BacklinkStatus.approved, BacklinkStatus.ready_to_publish):
        raise Conflict("This backlink is already published.")
    link.status = status


def record_publication(
    db: Session, link: BacklinkRecord, url: str, destination_url: str | None, published_at: datetime | None
) -> None:
    if destination_url:
        link.destination_url = destination_url
    if url != link.publication_url:
        # A different page needs fresh verification.
        link.verification_status = VerificationResult.unverified
        link.link_attribute = LinkAttribute.unknown
        link.detected_anchor = ""
        link.last_checked_at = None
        link.status = BacklinkStatus.published
    elif link.status not in LIVE:
        link.status = BacklinkStatus.published
    link.publication_url = url
    link.published_at = published_at or link.published_at or datetime.now(UTC)
    db.flush()


def verify(db: Session, link: BacklinkRecord, user_id: uuid.UUID | None, manual: LinkCheck | None = None) -> BacklinkVerificationLog:
    """Automatic check, or `manual` findings entered by a person."""
    if not link.publication_url or link.status not in LIVE:
        raise Conflict("Record the published page URL before verifying.")
    if manual is None and not link.destination_url:
        raise Conflict("Set the destination URL first. Publish the article on your website, or enter a URL.")
    found = manual or link_checker.check(link.publication_url, link.destination_url)

    entry = BacklinkVerificationLog(
        method="manual" if manual else "automatic",
        result=found.result,
        http_status=found.http_status,
        link_attribute=found.attribute,
        raw_rel=found.raw_rel,
        anchor_text=found.anchor_text,
        detail=found.detail,
        checked_by=user_id,
    )
    was_detected = link.status in (BacklinkStatus.link_detected, BacklinkStatus.removed)
    link.verifications.append(entry)
    link.last_checked_at = datetime.now(UTC)
    if found.result == VerificationResult.detected:
        link.status = BacklinkStatus.link_detected
        link.link_attribute = found.attribute
        link.detected_anchor = found.anchor_text
        link.verification_status = found.result
    elif found.result == VerificationResult.not_found:
        # Once seen and now gone is a removal. Never seen is simply not found.
        link.status = BacklinkStatus.removed if was_detected else BacklinkStatus.link_not_found
        link.link_attribute = LinkAttribute.unknown
        link.verification_status = found.result
    elif link.verification_status == VerificationResult.unverified:
        # An unreadable page proves nothing, so earlier findings stand.
        link.verification_status = found.result
    db.flush()
    db.refresh(entry)
    return entry
