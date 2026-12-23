import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import platform_adaptation_agent
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.text import ARTICLE_URL, clip, links, resolve_links, similarity, word_count
from app.models import BacklinkRecord, BlogArticle, BlogWorkflow, PlatformContent, PublishingPlatform
from app.models.enums import (
    ArticleStatus,
    BacklinkStatus,
    GenerationStatus,
    PublicationStatus,
    WorkflowStatus,
)
from app.services import article_service

# Above this share of copied 5-word phrases, the adaptation is flagged.
DUPLICATE_THRESHOLD = 0.35


def get_platform(db: Session, platform_id: uuid.UUID) -> PublishingPlatform:
    platform = db.get(PublishingPlatform, platform_id)
    if not platform:
        raise NotFound("Platform not found")
    return platform


def get_content(db: Session, content_id: uuid.UUID) -> PlatformContent:
    content = db.get(PlatformContent, content_id)
    if not content:
        raise NotFound("Platform content not found")
    return content


def for_article(db: Session, article_id: uuid.UUID) -> list[PlatformContent]:
    return list(
        db.scalars(
            select(PlatformContent)
            .join(PlatformContent.platform)
            .where(PlatformContent.article_id == article_id)
            .order_by(PublishingPlatform.sort_order)
        )
    )


def _get_or_create(db: Session, article: BlogArticle, platform: PublishingPlatform) -> PlatformContent:
    content = db.scalar(
        select(PlatformContent).where(
            PlatformContent.article_id == article.id, PlatformContent.platform_id == platform.id
        )
    )
    if not content:
        content = PlatformContent(article_id=article.id, platform_id=platform.id, platform=platform)
        db.add(content)
        db.flush()
    return content


def generate(
    db: Session, article: BlogArticle, platform: PublishingPlatform, instructions: str = ""
) -> PlatformContent:
    if article.status != ArticleStatus.approved:
        raise Conflict("Approve the original article before adapting it for platforms.")
    if not platform.is_enabled:
        raise Conflict(f"{platform.name} is disabled.")
    content = _get_or_create(db, article, platform)
    if content.publication_status == PublicationStatus.published:
        raise Conflict(f"The {platform.name} version is already published.")

    content.publication_status = PublicationStatus.not_ready
    content.skip_reason = ""
    if platform.is_primary:
        # The website version is the article itself: no copy and no LLM call.
        content.title = article.title
        content.tags = article.secondary_keywords
        content.generation_status = GenerationStatus.generated
        db.flush()
        return content

    result = platform_adaptation_agent.run(article, platform, instructions)
    if not result.suitable:
        content.generation_status = GenerationStatus.skipped
        content.publication_status = PublicationStatus.skipped
        content.skip_reason = result.skip_reason or "The topic does not suit this platform."
        content.title = content.subtitle = content.body_markdown = ""
        content.warnings = []
        db.flush()
        return content

    # Only the article link and links already cited in the article survive.
    allowed = {url: url for _, url in links(article.content_markdown)}
    content.title = clip(result.title, 300)
    content.subtitle = clip(result.subtitle, 400)
    content.body_markdown = resolve_links(result.body_markdown, {**allowed, "ARTICLE": ARTICLE_URL})
    content.tags = [t.strip().lstrip("#") for t in result.tags if t.strip()][:10]
    content.extras = {
        "meta_description": clip(result.meta_description, 165),
        "image_suggestion": result.image_suggestion,
        "call_to_action": result.call_to_action,
        "target_questions": result.target_questions[:8],
        "communities": [c.model_dump() for c in result.communities[:6]],
    }
    content.generation_status = GenerationStatus.generated
    refresh_warnings(db, content, article)
    db.flush()
    return content


def refresh_warnings(db: Session, content: PlatformContent, article: BlogArticle) -> None:
    platform = content.platform
    if platform.is_primary:
        content.warnings = []
        return
    warnings = []
    copied = similarity(content.body_markdown, article.content_markdown)
    if copied > DUPLICATE_THRESHOLD:
        warnings.append(f"{copied:.0%} of phrases match the original article. Regenerate or rewrite before publishing.")
    for other in for_article(db, article.id):
        if other.id != content.id and other.body_markdown:
            overlap = similarity(content.body_markdown, other.body_markdown)
            if overlap > DUPLICATE_THRESHOLD:
                warnings.append(f"{overlap:.0%} of phrases match the {other.platform.name} version.")
    words = word_count(content.body_markdown)
    if not platform.min_words * 0.6 <= words <= platform.max_words * 1.4:
        warnings.append(f"{words} words; {platform.min_words} to {platform.max_words} is recommended.")
    if platform.slug == "linkedin" and len(content.body_markdown) > 3000:
        warnings.append("Longer than LinkedIn's post limit of about 3,000 characters.")
    if platform.slug == "quora" and ARTICLE_URL in content.body_markdown:
        warnings.append("Add an affiliation disclosure because this answer links to your website.")
    if platform.slug == "reddit" and ARTICLE_URL in content.body_markdown:
        warnings.append("Contains a link to your website. Remove it unless the subreddit allows self-promotion.")
    content.warnings = warnings


def render_body(content: PlatformContent, article: BlogArticle, article_url: str | None) -> str:
    """Final Markdown, with the article placeholder filled in when the URL is known."""
    body = article.content_markdown if content.platform.is_primary else content.body_markdown
    return body.replace(ARTICLE_URL, article_url) if article_url else body


def approve(db: Session, content: PlatformContent) -> None:
    if content.generation_status not in (GenerationStatus.generated, GenerationStatus.approved):
        raise Conflict("Only generated content can be approved.")
    content.generation_status = GenerationStatus.approved
    if content.publication_status == PublicationStatus.not_ready:
        content.publication_status = PublicationStatus.ready_to_publish
        _advance_backlinks(db, content, {BacklinkStatus.approved}, BacklinkStatus.ready_to_publish)
    db.flush()


def set_publication(
    db: Session,
    content: PlatformContent,
    status: str,
    url: str | None = None,
    published_at: datetime | None = None,
    notes: str | None = None,
) -> None:
    """The only path to `published`, and it requires a live URL as evidence."""
    if status == PublicationStatus.published:
        if not url:
            raise Unprocessable("Add the live URL to mark this as published.")
        if content.generation_status != GenerationStatus.approved:
            raise Conflict("Approve this content before marking it as published.")
        content.published_url = url
        content.published_at = published_at or content.published_at or datetime.now(UTC)
        if content.platform.is_primary:
            _fill_article_destinations(db, content.article_id, url)
    elif status == PublicationStatus.ready_to_publish and content.generation_status != GenerationStatus.approved:
        raise Conflict("Approve this content before marking it as ready.")
    else:
        content.published_url = None
        content.published_at = None
    content.publication_status = status
    if notes is not None:
        content.notes = notes

    pending = {BacklinkStatus.suggested, BacklinkStatus.approved, BacklinkStatus.ready_to_publish}
    if status == PublicationStatus.published:
        for link in _backlinks(db, content):
            if link.status in (BacklinkStatus.approved, BacklinkStatus.ready_to_publish):
                link.status = BacklinkStatus.published
                link.publication_url = url
                link.published_at = content.published_at
    elif status == PublicationStatus.rejected:
        _advance_backlinks(db, content, pending, BacklinkStatus.platform_rejected)
    elif status == PublicationStatus.skipped:
        _advance_backlinks(db, content, pending, BacklinkStatus.skipped)
    db.flush()
    _complete_workflows(db, content.article_id)


def _backlinks(db: Session, content: PlatformContent) -> list[BacklinkRecord]:
    return list(
        db.scalars(
            select(BacklinkRecord).where(
                BacklinkRecord.article_id == content.article_id,
                BacklinkRecord.platform_id == content.platform_id,
            )
        )
    )


def _advance_backlinks(db: Session, content: PlatformContent, sources: set, target: str) -> None:
    for link in _backlinks(db, content):
        if link.status in sources:
            link.status = target


def _fill_article_destinations(db: Session, article_id: uuid.UUID, url: str) -> None:
    """Backlinks planned before the article was live now get its real URL."""
    for link in db.scalars(
        select(BacklinkRecord).where(
            BacklinkRecord.article_id == article_id, BacklinkRecord.destination_url.is_(None)
        )
    ):
        link.destination_url = url


def _complete_workflows(db: Session, article_id: uuid.UUID) -> None:
    """A workflow is complete once every destination is published, skipped or rejected."""
    open_states = (PublicationStatus.not_ready, PublicationStatus.ready_to_publish)
    contents = for_article(db, article_id)
    done = bool(contents) and all(c.publication_status not in open_states for c in contents)
    for workflow in db.scalars(
        select(BlogWorkflow).where(
            BlogWorkflow.article_id == article_id,
            BlogWorkflow.status.in_([WorkflowStatus.ready_to_publish, WorkflowStatus.completed]),
        )
    ):
        workflow.status = WorkflowStatus.completed if done else WorkflowStatus.ready_to_publish
        workflow.finished_at = datetime.now(UTC) if done else None


def article_content(db: Session, article_id: uuid.UUID) -> tuple[BlogArticle, list[PlatformContent]]:
    return article_service.get(db, article_id), for_article(db, article_id)
