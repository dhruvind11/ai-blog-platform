import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import Admin, CurrentUser, Db, Editor, PageNumber, PageSize
from app.core.errors import Conflict, Unprocessable
from app.models import PlatformContent, PublishingPlatform
from app.models.enums import GenerationStatus, PublicationStatus
from app.schemas.api import (
    Page,
    PlatformContentOut,
    PlatformContentUpdate,
    PlatformGenerateIn,
    PlatformOut,
    PlatformUpdate,
    PublicationIn,
)
from app.services import article_service, audit_service, platform_service

router = APIRouter(tags=["platforms"])


def _out(content: PlatformContent) -> PlatformContent:
    content.article_title = content.article.title
    return content


@router.get("/platforms")
def list_platforms(_: CurrentUser, db: Db) -> list[PlatformOut]:
    return list(db.scalars(select(PublishingPlatform).order_by(PublishingPlatform.sort_order)))


@router.put("/platforms/{platform_id}")
def update_platform(platform_id: uuid.UUID, body: PlatformUpdate, user: Admin, db: Db) -> PlatformOut:
    platform = platform_service.get_platform(db, platform_id)
    changes = body.model_dump(exclude_none=True)
    if platform.is_primary and changes.get("is_enabled") is False:
        raise Conflict("Your own website is the primary destination and cannot be disabled.")
    for key, value in changes.items():
        setattr(platform, key, value)
    if platform.min_words > platform.max_words:
        raise Unprocessable("Minimum words cannot exceed maximum words.")
    audit_service.record(db, user.id, "platform.updated", "platform", platform.id, fields=sorted(changes))
    db.commit()
    return platform


@router.post("/platforms/{platform_id}/generate")
def generate(platform_id: uuid.UUID, body: PlatformGenerateIn, _: Editor, db: Db) -> PlatformContentOut:
    article = article_service.get(db, body.article_id)
    platform = platform_service.get_platform(db, platform_id)
    content = platform_service.generate(db, article, platform, body.instructions)
    db.commit()
    return _out(content)


@router.get("/platform-content")
def list_content(
    _: CurrentUser, db: Db, status: PublicationStatus | None = None, page: PageNumber = 1, size: PageSize = 50
) -> Page[PlatformContentOut]:
    """Publishing Tracker: prepared content across all articles."""
    query = (
        select(PlatformContent)
        .where(PlatformContent.generation_status.in_([GenerationStatus.generated, GenerationStatus.approved, GenerationStatus.skipped]))
        .order_by(PlatformContent.updated_at.desc())
    )
    if status:
        query = query.where(PlatformContent.publication_status == status)
    result = article_service.paginate(db, query, page, size)
    for content in result["items"]:
        _out(content)
    return result


@router.put("/platform-content/{content_id}")
def update_content(content_id: uuid.UUID, body: PlatformContentUpdate, _: Editor, db: Db) -> PlatformContentOut:
    content = platform_service.get_content(db, content_id)
    changes = body.model_dump(exclude_none=True)
    if content.platform.is_primary and "body_markdown" in changes:
        raise Conflict("Edit the original article to change the website version.")
    for key, value in changes.items():
        setattr(content, key, value)
    if body.body_markdown is not None:
        if content.generation_status in (GenerationStatus.pending, GenerationStatus.skipped, GenerationStatus.failed):
            # Written by hand after the AI skipped or failed it.
            content.generation_status = GenerationStatus.generated
            content.publication_status = PublicationStatus.not_ready
            content.skip_reason = ""
        platform_service.refresh_warnings(db, content, content.article)
    db.commit()
    return _out(content)


@router.post("/platform-content/{content_id}/approve")
def approve(content_id: uuid.UUID, user: Editor, db: Db) -> PlatformContentOut:
    content = platform_service.get_content(db, content_id)
    platform_service.approve(db, content)
    audit_service.record(db, user.id, "platform_content.approved", "platform_content", content.id)
    db.commit()
    return _out(content)


@router.post("/platform-content/{content_id}/publication")
def publication(content_id: uuid.UUID, body: PublicationIn, user: Editor, db: Db) -> PlatformContentOut:
    content = platform_service.get_content(db, content_id)
    platform_service.set_publication(db, content, body.status, body.published_url, body.published_at, body.notes)
    audit_service.record(db, user.id, f"publication.{body.status}", "platform_content", content.id, url=body.published_url)
    db.commit()
    return _out(content)
