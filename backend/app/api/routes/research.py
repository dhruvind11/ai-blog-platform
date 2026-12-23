import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, Editor, PageNumber, PageSize
from app.core.errors import Conflict
from app.models import BlogResearch
from app.models.enums import ResearchStatus
from app.schemas.api import Page, RefreshIn, ResearchIn, ResearchOut, ResearchSummary
from app.services import research_service
from app.services.article_service import paginate
from app.workers import dispatch

router = APIRouter(prefix="/research", tags=["research"])


@router.post("", status_code=202)
def start_research(body: ResearchIn, response: Response, user: Editor, db: Db) -> ResearchOut:
    """Returns unexpired cached research with 200, or queues a new run with 202."""
    if body.use_cache and not body.source_urls and (cached := research_service.find_cached(db, body.query)):
        response.status_code = 200
        result = ResearchOut.model_validate(cached)
        result.from_cache = True
        return result
    record = research_service.create(db, body.query, body.topic_id, user.id)
    db.commit()
    dispatch.research(record.id, body.source_urls)
    return record


@router.get("")
def list_research(
    _: CurrentUser, db: Db, q: str = "", status: ResearchStatus | None = None, page: PageNumber = 1, size: PageSize = 20
) -> Page[ResearchSummary]:
    query = select(BlogResearch).order_by(BlogResearch.created_at.desc())
    if q:
        query = query.where(BlogResearch.query.icontains(q, autoescape=True))
    if status:
        query = query.where(BlogResearch.status == status)
    return paginate(db, query, page, size)


@router.get("/{research_id}")
def get_research(research_id: uuid.UUID, _: CurrentUser, db: Db) -> ResearchOut:
    return research_service.get(db, research_id)


@router.post("/{research_id}/refresh", status_code=202)
def refresh_research(research_id: uuid.UUID, body: RefreshIn, user: Editor, db: Db) -> ResearchOut:
    """Creates a new record, so articles keep the research they were written from."""
    record = research_service.get(db, research_id)
    if record.status in (ResearchStatus.pending, ResearchStatus.running):
        raise Conflict("This research is still running.")
    urls = list(dict.fromkeys([*body.source_urls, *(s.url for s in record.sources)]))
    fresh = research_service.create(db, record.query, record.topic_id, user.id)
    db.commit()
    dispatch.research(fresh.id, urls, refresh=True)
    return fresh
