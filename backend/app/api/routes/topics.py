import uuid

from fastapi import APIRouter
from sqlalchemy import or_, select

from app.api.deps import CurrentUser, Db, Editor, PageNumber, PageSize
from app.models import BlogTopic
from app.models.enums import TopicStatus
from app.schemas.api import DiscoverIn, Page, TopicFields, TopicOut, TopicUpdate
from app.services import audit_service, topic_service
from app.services.article_service import paginate

router = APIRouter(prefix="/topics", tags=["topics"])


@router.post("/discover", status_code=201)
def discover(body: DiscoverIn, user: Editor, db: Db) -> list[TopicOut]:
    topics = topic_service.discover(db, **body.model_dump(), user_id=user.id)
    db.commit()
    return topics


@router.post("", status_code=201)
def create_topic(body: TopicFields, user: Editor, db: Db) -> TopicOut:
    topic = BlogTopic(**body.model_dump(), created_by=user.id)
    db.add(topic)
    db.commit()
    return topic


@router.get("")
def list_topics(
    _: CurrentUser, db: Db, status: TopicStatus | None = None, q: str = "", page: PageNumber = 1, size: PageSize = 20
) -> Page[TopicOut]:
    query = select(BlogTopic).order_by(BlogTopic.created_at.desc())
    if status:
        query = query.where(BlogTopic.status == status)
    if q:
        query = query.where(
            or_(BlogTopic.title.icontains(q, autoescape=True), BlogTopic.primary_keyword.icontains(q, autoescape=True))
        )
    result = paginate(db, query, page, size)
    topic_service.decorate(db, result["items"])
    return result


@router.get("/{topic_id}")
def get_topic(topic_id: uuid.UUID, _: CurrentUser, db: Db) -> TopicOut:
    return topic_service.decorate(db, [topic_service.get(db, topic_id)])[0]


@router.put("/{topic_id}")
def update_topic(topic_id: uuid.UUID, body: TopicUpdate, _: Editor, db: Db) -> TopicOut:
    topic = topic_service.get(db, topic_id)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(topic, key, value)
    db.commit()
    return topic_service.decorate(db, [topic])[0]


@router.delete("/{topic_id}", status_code=204)
def delete_topic(topic_id: uuid.UUID, user: Editor, db: Db) -> None:
    """Research and articles made from the topic are kept."""
    topic = topic_service.get(db, topic_id)
    audit_service.record(db, user.id, "topic.deleted", "topic", topic.id, title=topic.title)
    db.delete(topic)
    db.commit()
