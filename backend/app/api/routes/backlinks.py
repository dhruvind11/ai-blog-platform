import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Editor, PageNumber, PageSize
from app.core.errors import Conflict
from app.models import BacklinkRecord
from app.models.enums import ArticleStatus, BacklinkStatus
from app.schemas.api import (
    BacklinkDetail,
    BacklinkOut,
    BacklinkSuggestIn,
    BacklinkUpdate,
    Page,
    RecordPublicationIn,
    VerifyIn,
)
from app.services import article_service, audit_service, backlink_service
from app.services.link_checker import LinkCheck

router = APIRouter(prefix="/backlinks", tags=["backlinks"])


def _out(link: BacklinkRecord) -> BacklinkRecord:
    link.article_title = link.article.title
    link.platform_name = link.platform.name
    return link


@router.post("/suggest", status_code=201)
def suggest(body: BacklinkSuggestIn, _: Editor, db: Db) -> list[BacklinkOut]:
    article = article_service.get(db, body.article_id)
    if article.status != ArticleStatus.approved:
        raise Conflict("Approve the article and generate platform content first.")
    created = backlink_service.suggest(db, article, use_cache=False)
    db.commit()
    for link in created:
        db.refresh(link)
    return [_out(link) for link in created]


@router.get("")
def list_backlinks(
    _: CurrentUser,
    db: Db,
    status: BacklinkStatus | None = None,
    platform_id: uuid.UUID | None = None,
    article_id: uuid.UUID | None = None,
    page: PageNumber = 1,
    size: PageSize = 50,
) -> Page[BacklinkOut]:
    query = select(BacklinkRecord).order_by(BacklinkRecord.created_at.desc())
    if status:
        query = query.where(BacklinkRecord.status == status)
    if platform_id:
        query = query.where(BacklinkRecord.platform_id == platform_id)
    if article_id:
        query = query.where(BacklinkRecord.article_id == article_id)
    result = article_service.paginate(db, query, page, size)
    for link in result["items"]:
        _out(link)
    return result


@router.get("/{backlink_id}")
def get_backlink(backlink_id: uuid.UUID, _: CurrentUser, db: Db) -> BacklinkDetail:
    return _out(backlink_service.get(db, backlink_id))


@router.put("/{backlink_id}")
def update_backlink(backlink_id: uuid.UUID, body: BacklinkUpdate, _: Editor, db: Db) -> BacklinkDetail:
    link = backlink_service.get(db, backlink_id)
    changes = body.model_dump(exclude_none=True)
    if status := changes.pop("status", None):
        backlink_service.set_status(link, status)
    for key, value in changes.items():
        setattr(link, key, value)
    db.commit()
    return _out(link)


@router.post("/{backlink_id}/record-publication")
def record_publication(
    backlink_id: uuid.UUID, body: RecordPublicationIn, user: Editor, db: Db
) -> BacklinkDetail:
    link = backlink_service.get(db, backlink_id)
    backlink_service.record_publication(db, link, body.publication_url, body.destination_url, body.published_at)
    audit_service.record(db, user.id, "backlink.published", "backlink", link.id, url=body.publication_url)
    db.commit()
    return _out(link)


@router.post("/{backlink_id}/verify")
def verify(backlink_id: uuid.UUID, body: VerifyIn, user: Editor, db: Db) -> BacklinkDetail:
    link = backlink_service.get(db, backlink_id)
    manual = None
    if body.manual_result:
        found = body.manual_result == "detected"
        manual = LinkCheck(
            result=body.manual_result,
            detail=body.note or "Confirmed by a person.",
            attribute=body.link_attribute if found else "unknown",
            anchor_text=body.anchor_text if found else "",
        )
    backlink_service.verify(db, link, user.id, manual)
    db.commit()
    db.refresh(link)
    return _out(link)
