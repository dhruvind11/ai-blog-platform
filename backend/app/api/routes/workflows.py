import uuid

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Db, Editor, PageNumber, PageSize
from app.graph.blog_graph import STEPS
from app.models import BlogApproval, BlogExecutionLog, BlogTopic, BlogWorkflow
from app.models.enums import WorkflowStatus
from app.schemas.api import DecisionIn, Page, RetryIn, WorkflowDetail, WorkflowOut
from app.services import audit_service, workflow_service
from app.services.article_service import paginate

router = APIRouter(prefix="/workflows", tags=["workflows"])


def _titles(db: Session, workflows: list[BlogWorkflow]) -> None:
    ids = {w.topic_id for w in workflows if w.topic_id}
    titles = dict(db.execute(select(BlogTopic.id, BlogTopic.title).where(BlogTopic.id.in_(ids))).all())
    for workflow in workflows:
        workflow.topic_title = titles.get(workflow.topic_id, "Deleted topic")


def _detail(db: Session, workflow: BlogWorkflow) -> WorkflowDetail:
    _titles(db, [workflow])
    workflow.steps = STEPS
    workflow.logs = list(
        db.scalars(
            select(BlogExecutionLog)
            .where(BlogExecutionLog.workflow_id == workflow.id)
            .order_by(BlogExecutionLog.created_at)
        )
    )
    workflow.approvals = list(
        db.scalars(
            select(BlogApproval).where(BlogApproval.workflow_id == workflow.id).order_by(BlogApproval.created_at)
        )
    )
    return WorkflowDetail.model_validate(workflow)


@router.get("")
def list_workflows(
    _: CurrentUser, db: Db, status: WorkflowStatus | None = None, page: PageNumber = 1, size: PageSize = 20
) -> Page[WorkflowOut]:
    query = select(BlogWorkflow).order_by(BlogWorkflow.created_at.desc())
    if status:
        query = query.where(BlogWorkflow.status == status)
    result = paginate(db, query, page, size)
    _titles(db, result["items"])
    return result


@router.get("/{workflow_id}")
def get_workflow(workflow_id: uuid.UUID, _: CurrentUser, db: Db) -> WorkflowDetail:
    return _detail(db, workflow_service.get(db, workflow_id))


@router.post("/{workflow_id}/decision", status_code=202)
def decide(workflow_id: uuid.UUID, body: DecisionIn, user: Editor, db: Db) -> WorkflowDetail:
    """Approve, reject or selectively regenerate at either review stage."""
    decision = body.model_dump(mode="json", exclude={"notes"})
    workflow = workflow_service.decide(db, workflow_id, decision, body.notes, user.id)
    audit_service.record(db, user.id, f"workflow.{body.action}", "workflow", workflow.id)
    db.commit()
    return _detail(db, workflow)


@router.post("/{workflow_id}/retry", status_code=202)
def retry(workflow_id: uuid.UUID, body: RetryIn, _: Editor, db: Db) -> WorkflowDetail:
    return _detail(db, workflow_service.retry(db, workflow_id, body.source_urls))


@router.post("/{workflow_id}/cancel")
def cancel(workflow_id: uuid.UUID, user: Editor, db: Db) -> WorkflowDetail:
    workflow = workflow_service.cancel(db, workflow_id)
    audit_service.record(db, user.id, "workflow.cancelled", "workflow", workflow.id)
    db.commit()
    return _detail(db, workflow)
