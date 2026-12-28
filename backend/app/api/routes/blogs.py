import uuid

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Db, Editor, PageNumber, PageSize
from app.core.errors import Conflict
from app.core.text import split_sections
from app.models import BlogArticle, BlogWorkflow
from app.models.enums import ArticleStatus, WorkflowStatus
from app.schemas.api import (
    ArticleOut,
    ArticleSummary,
    ArticleUpdate,
    GenerateIn,
    Page,
    PlatformContentOut,
    RegenerateIn,
    WorkflowOut,
)
from app.services import article_service, audit_service, platform_service, quality_fixer, topic_service, workflow_service

router = APIRouter(prefix="/blogs", tags=["blogs"])


def _latest_workflow(db: Session, article_id: uuid.UUID) -> BlogWorkflow | None:
    return db.scalar(
        select(BlogWorkflow)
        .where(BlogWorkflow.article_id == article_id)
        .order_by(BlogWorkflow.created_at.desc())
        .limit(1)
    )


def _out(db: Session, article: BlogArticle) -> ArticleOut:
    workflow = _latest_workflow(db, article.id)
    article.sections = split_sections(article.content_markdown)
    article.fact_check_stale = article_service.is_fact_check_stale(article)
    article.questions_stale = article_service.are_questions_stale(article)
    article.faithfulness = article_service.faithfulness(article)
    article.workflow_id = workflow.id if workflow else None
    article.website_url = article_service.website_url(db, article.id)
    return ArticleOut.model_validate(article)


def _editable(db: Session, article_id: uuid.UUID) -> BlogArticle:
    """Edits are refused while a workflow step may be writing to the article."""
    article = article_service.get(db, article_id)
    workflow = _latest_workflow(db, article_id)
    if workflow and workflow.status in (WorkflowStatus.queued, WorkflowStatus.running):
        raise Conflict("The workflow is updating this article. Try again when it pauses.")
    return article


@router.post("/generate", status_code=202)
def generate(body: GenerateIn, user: Editor, db: Db) -> WorkflowOut:
    topic = topic_service.get(db, body.topic_id)
    config = body.model_dump(mode="json", exclude={"topic_id"})
    config["target_audience"] = config["target_audience"] or topic.target_audience
    config["category"] = config["category"] or topic.category
    config["primary_keyword"] = config["primary_keyword"] or topic.primary_keyword or topic.title[:200]
    config["secondary_keywords"] = config["secondary_keywords"] or topic.secondary_keywords
    workflow = workflow_service.start(db, topic, config, user.id)
    audit_service.record(db, user.id, "workflow.started", "workflow", workflow.id)
    db.commit()
    return workflow


@router.get("")
def list_blogs(
    _: CurrentUser, db: Db, status: ArticleStatus | None = None, q: str = "", page: PageNumber = 1, size: PageSize = 20
) -> Page[ArticleSummary]:
    query = select(BlogArticle).order_by(BlogArticle.created_at.desc())
    if status:
        query = query.where(BlogArticle.status == status)
    if q:
        query = query.where(BlogArticle.title.icontains(q, autoescape=True))
    return paginate_articles(db, query, page, size)


def paginate_articles(db: Session, query, page: int, size: int) -> dict:
    return article_service.paginate(db, query, page, size)


@router.get("/{article_id}")
def get_blog(article_id: uuid.UUID, _: CurrentUser, db: Db) -> ArticleOut:
    return _out(db, article_service.get(db, article_id))


@router.put("/{article_id}")
def update_blog(article_id: uuid.UUID, body: ArticleUpdate, _: Editor, db: Db) -> ArticleOut:
    article = _editable(db, article_id)
    changes = body.model_dump(exclude_none=True)
    if (content := changes.pop("content_markdown", None)) is not None:
        article_service.set_content(article, content)
    if "slug" in changes:
        changes["slug"] = article_service.unique_slug(db, changes["slug"], article.id)
    for key, value in changes.items():
        setattr(article, key, value)
    article_service.refresh_checks(db, article)
    db.commit()
    return _out(db, article)


@router.post("/{article_id}/regenerate-section")
def regenerate_section(article_id: uuid.UUID, body: RegenerateIn, _: Editor, db: Db) -> ArticleOut:
    article = _editable(db, article_id)
    article_service.regenerate(db, article, body.target, body.instructions)
    db.commit()
    return _out(db, article)


@router.post("/{article_id}/seo")
def run_seo(article_id: uuid.UUID, _: Editor, db: Db) -> ArticleOut:
    article = _editable(db, article_id)
    article_service.optimise_seo(db, article, use_cache=False)
    db.commit()
    return _out(db, article)


@router.post("/{article_id}/fact-check")
def run_fact_check(article_id: uuid.UUID, _: Editor, db: Db) -> ArticleOut:
    """Re-checks only sentences that changed since the last report."""
    article = _editable(db, article_id)
    article_service.fact_check(db, article)
    db.commit()
    return _out(db, article)


@router.post("/{article_id}/quality")
def run_quality_check(article_id: uuid.UUID, _: Editor, db: Db) -> ArticleOut:
    """Rule-based, so it uses no AI."""
    article = _editable(db, article_id)
    article_service.refresh_checks(db, article)
    db.commit()
    return _out(db, article)


@router.post("/{article_id}/quality/questions")
def check_reader_questions(article_id: uuid.UUID, _: Editor, db: Db) -> ArticleOut:
    article = _editable(db, article_id)
    article_service.check_questions(db, article, use_cache=False)
    db.commit()
    return _out(db, article)


@router.post("/{article_id}/quality/fix")
def fix_quality(article_id: uuid.UUID, _: Editor, db: Db) -> ArticleOut:
    """One round of edits. Undone when it does not reduce the number of problems."""
    article = _editable(db, article_id)
    quality_fixer.fix(db, article)
    db.commit()
    return _out(db, article)


@router.post("/{article_id}/approve")
def approve(article_id: uuid.UUID, user: Editor, db: Db) -> ArticleOut:
    """For articles whose workflow was cancelled or failed. Otherwise use the workflow decision."""
    article = _editable(db, article_id)
    workflow = _latest_workflow(db, article_id)
    if workflow and workflow.status in workflow_service.ACTIVE:
        raise Conflict("Approve this article through its workflow.")
    article.status = ArticleStatus.approved
    audit_service.record(db, user.id, "article.approved", "article", article.id)
    db.commit()
    return _out(db, article)


@router.get("/{article_id}/platform-content")
def platform_content(article_id: uuid.UUID, _: CurrentUser, db: Db) -> list[PlatformContentOut]:
    article, contents = platform_service.article_content(db, article_id)
    for content in contents:
        content.article_title = article.title
    return contents
