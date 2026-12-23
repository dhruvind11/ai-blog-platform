import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import topic_research_agent
from app.core.errors import NotFound
from app.core.text import clip
from app.models import BlogArticle, BlogResearch, BlogTopic
from app.services import source_discovery


def get(db: Session, topic_id: uuid.UUID) -> BlogTopic:
    topic = db.get(BlogTopic, topic_id)
    if not topic:
        raise NotFound("Topic not found")
    return topic


def discover(
    db: Session, *, niche: str, audience: str, language: str, count: int, user_id: uuid.UUID
) -> list[BlogTopic]:
    signals = source_discovery.signals(niche)
    recent = list(db.scalars(select(BlogTopic.title).order_by(BlogTopic.created_at.desc()).limit(25)))
    ideas = topic_research_agent.run(
        niche=niche, audience=audience, language=language, count=count, signals=signals, avoid=recent
    )
    existing = {t.lower() for t in db.scalars(select(BlogTopic.title))}
    topics = []
    for idea in ideas.topics[:count]:
        title = clip(idea.title, 300)
        if not title or title.lower() in existing:
            continue
        existing.add(title.lower())
        topic = BlogTopic(
            title=title,
            summary=idea.summary,
            category=clip(idea.category, 100),
            target_audience=clip(idea.target_audience or audience, 300),
            search_intent=idea.search_intent,
            primary_keyword=clip(idea.primary_keyword, 200),
            secondary_keywords=idea.secondary_keywords[:10],
            questions=idea.questions[:8],
            # Only real headlines can be cited, because the model returns indexes.
            source_urls=[signals[i - 1] for i in dict.fromkeys(idea.source_indexes) if 1 <= i <= len(signals)],
            created_by=user_id,
        )
        db.add(topic)
        topics.append(topic)
    db.flush()
    return topics


def decorate(db: Session, topics: list[BlogTopic]) -> list[BlogTopic]:
    """Attaches the latest research status and article id, in two queries."""
    ids = [t.id for t in topics]
    research = dict(
        db.execute(
            select(BlogResearch.topic_id, BlogResearch.status)
            .where(BlogResearch.topic_id.in_(ids))
            .order_by(BlogResearch.created_at)
        ).all()
    )
    articles = dict(
        db.execute(
            select(BlogArticle.topic_id, BlogArticle.id)
            .where(BlogArticle.topic_id.in_(ids))
            .order_by(BlogArticle.created_at)
        ).all()
    )
    for topic in topics:
        topic.research_status = research.get(topic.id)
        topic.article_id = articles.get(topic.id)
    return topics
