from datetime import UTC, datetime, timedelta

from sqlalchemy import Date, case, cast, func, select
from sqlalchemy.orm import Session

from app.models import (
    BacklinkRecord,
    BlogArticle,
    BlogExecutionLog,
    BlogTopic,
    BlogWorkflow,
    LLMUsageLog,
    PlatformContent,
    PublishingPlatform,
)
from app.models.enums import ArticleStatus, GenerationStatus, PublicationStatus, WorkflowStatus
from app.services import settings_service
from app.services.backlink_service import LIVE

INDEXING_NOTE = "Published posts and detected links are tracked here. Search indexing is not measured."


def _grouped(db: Session, column, *where) -> dict[str, int]:
    return {str(k): n for k, n in db.execute(select(column, func.count()).where(*where).group_by(column)).all()}


def _external_published():
    return (
        PlatformContent.publication_status == PublicationStatus.published,
        PlatformContent.platform.has(is_primary=False),
    )


def overview(db: Session) -> dict:
    articles = _grouped(db, BlogArticle.status)
    workflows = _grouped(db, BlogWorkflow.status)
    month = datetime.now(UTC) - timedelta(days=30)
    recent = db.execute(
        select(BlogExecutionLog, BlogTopic.title, BlogWorkflow.article_id)
        .join(BlogWorkflow, BlogWorkflow.id == BlogExecutionLog.workflow_id)
        .outerjoin(BlogTopic, BlogTopic.id == BlogWorkflow.topic_id)
        .order_by(BlogExecutionLog.created_at.desc())
        .limit(12)
    ).all()
    return {
        "topics": db.scalar(select(func.count(BlogTopic.id))),
        "articles": sum(articles.values()),
        "approved_articles": articles.get(ArticleStatus.approved, 0),
        "pending_approvals": workflows.get(WorkflowStatus.awaiting_approval, 0)
        + workflows.get(WorkflowStatus.awaiting_final_review, 0),
        "active_workflows": workflows.get(WorkflowStatus.running, 0) + workflows.get(WorkflowStatus.queued, 0),
        "platform_content": db.scalar(
            select(func.count(PlatformContent.id)).where(
                PlatformContent.generation_status.in_([GenerationStatus.generated, GenerationStatus.approved]),
                PlatformContent.platform.has(is_primary=False),
            )
        ),
        "published_posts": db.scalar(select(func.count(PlatformContent.id)).where(*_external_published())),
        "detected_backlinks": db.scalar(
            select(func.count(BacklinkRecord.id)).where(BacklinkRecord.status == "link_detected")
        ),
        "usage": usage_totals(db, month),
        "articles_by_status": articles,
        "recent_activity": [
            {
                "id": str(entry.id),
                "topic": title or "Deleted topic",
                "article_id": str(article_id) if article_id else None,
                "workflow_id": str(entry.workflow_id),
                "node": entry.node,
                "status": entry.status,
                "message": entry.message,
                "created_at": entry.created_at,
            }
            for entry, title, article_id in recent
        ],
    }


def backlinks(db: Session) -> dict:
    statuses = _grouped(db, BacklinkRecord.status)
    by_platform = db.execute(
        select(PublishingPlatform.name, func.count())
        .join(BacklinkRecord, BacklinkRecord.platform_id == PublishingPlatform.id)
        .group_by(PublishingPlatform.name)
        .order_by(func.count().desc())
    ).all()
    targets = db.execute(
        select(BacklinkRecord.destination_url, func.count())
        .where(BacklinkRecord.destination_url.is_not(None))
        .group_by(BacklinkRecord.destination_url)
        .order_by(func.count().desc())
        .limit(15)
    ).all()
    day = cast(PlatformContent.published_at, Date)
    timeline = db.execute(
        select(day, func.count()).where(*_external_published()).group_by(day).order_by(day)
    ).all()
    return {
        "published_posts": db.scalar(select(func.count(PlatformContent.id)).where(*_external_published())),
        "total": sum(statuses.values()),
        "live": sum(statuses.get(s, 0) for s in LIVE),
        "detected": statuses.get("link_detected", 0),
        "missing": statuses.get("link_not_found", 0),
        "removed": statuses.get("removed", 0),
        "by_status": statuses,
        "by_platform": [{"name": n, "count": c} for n, c in by_platform],
        "by_target": [{"url": u, "count": c} for u, c in targets],
        "by_attribute": _grouped(db, BacklinkRecord.link_attribute, BacklinkRecord.status == "link_detected"),
        "timeline": [{"date": d.isoformat(), "count": c} for d, c in timeline],
        "note": INDEXING_NOTE,
    }


def platforms(db: Session) -> list[dict]:
    def total(column, *values):
        return func.coalesce(func.sum(case((column.in_(values), 1), else_=0)), 0)

    rows = db.execute(
        select(
            PublishingPlatform.name,
            PublishingPlatform.is_enabled,
            total(PlatformContent.generation_status, "generated", "approved").label("generated"),
            total(PlatformContent.publication_status, "ready_to_publish").label("ready"),
            total(PlatformContent.publication_status, "published").label("published"),
            total(PlatformContent.publication_status, "skipped").label("skipped"),
            total(PlatformContent.publication_status, "rejected").label("rejected"),
        )
        .outerjoin(PlatformContent, PlatformContent.platform_id == PublishingPlatform.id)
        .group_by(PublishingPlatform.id)
        .order_by(PublishingPlatform.sort_order)
    )
    return [dict(row._mapping) for row in rows]


def usage_totals(db: Session, since: datetime) -> dict:
    """Sums reported figures only. `*_unreported` shows how many calls had none."""
    real = LLMUsageLog.status != "cache_hit"
    row = db.execute(
        select(
            func.count().filter(real).label("requests"),
            func.count().filter(LLMUsageLog.status == "cache_hit").label("cache_hits"),
            func.count().filter(real, LLMUsageLog.status != "success").label("failed"),
            func.sum(LLMUsageLog.input_tokens).label("input_tokens"),
            func.sum(LLMUsageLog.output_tokens).label("output_tokens"),
            func.sum(LLMUsageLog.estimated_cost_usd).label("estimated_cost_usd"),
            func.count().filter(LLMUsageLog.status == "success", LLMUsageLog.input_tokens.is_(None)).label("tokens_unreported"),
            func.count().filter(LLMUsageLog.status == "success", LLMUsageLog.estimated_cost_usd.is_(None)).label("cost_unreported"),
            func.round(func.avg(LLMUsageLog.latency_ms).filter(LLMUsageLog.status == "success")).label("avg_latency_ms"),
        ).where(LLMUsageLog.created_at >= since)
    ).one()
    return dict(row._mapping)


def llm_usage(db: Session, days: int) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    cfg = settings_service.get_config(db)
    real = (LLMUsageLog.created_at >= since, LLMUsageLog.status != "cache_hit")

    def group(*columns):
        rows = db.execute(
            select(
                *columns,
                func.count().label("requests"),
                func.sum(LLMUsageLog.input_tokens).label("input_tokens"),
                func.sum(LLMUsageLog.output_tokens).label("output_tokens"),
                func.sum(LLMUsageLog.estimated_cost_usd).label("estimated_cost_usd"),
            )
            .where(*real)
            .group_by(*columns)
            .order_by(func.count().desc())
        )
        return [dict(r._mapping) for r in rows]

    day = cast(func.timezone("UTC", LLMUsageLog.created_at), Date).label("date")
    recent = db.scalars(
        select(LLMUsageLog).where(LLMUsageLog.created_at >= since).order_by(LLMUsageLog.created_at.desc()).limit(50)
    )
    return {
        "days": days,
        "totals": usage_totals(db, since),
        "today": usage_totals(db, midnight),
        "limits": {"requests": cfg.daily_request_limit, "tokens": cfg.daily_token_limit},
        "by_model": group(LLMUsageLog.provider, LLMUsageLog.model),
        "by_agent": group(LLMUsageLog.agent),
        "by_day": sorted(group(day), key=lambda r: r["date"]),
        "recent": [
            {
                c: getattr(r, c)
                for c in (
                    "id", "provider", "model", "agent", "workflow_id", "input_tokens", "output_tokens",
                    "estimated_cost_usd", "latency_ms", "retry_count", "status", "error", "created_at",
                )
            }
            for r in recent
        ],
        "cost_note": "Estimates use published list prices and ignore free-tier allowances. "
        "Check your provider's billing page for real charges.",
    }
