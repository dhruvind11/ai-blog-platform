"""Starts, resumes, cancels and executes blog workflows."""

import logging
import uuid
from datetime import UTC, datetime

from langgraph.types import Command
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound, Unprocessable
from app.database.session import get_engine, session_scope
from app.graph.blog_graph import get_graph
from app.graph.nodes import WorkflowCancelled
from app.models import BlogApproval, BlogArticle, BlogTopic, BlogWorkflow
from app.models.enums import ArticleStatus, WorkflowStatus
from app.services.llm.provider_manager import current_workflow
from app.workers import dispatch

log = logging.getLogger(__name__)

ACTIVE = (
    WorkflowStatus.queued,
    WorkflowStatus.running,
    WorkflowStatus.awaiting_approval,
    WorkflowStatus.awaiting_final_review,
)
WAITING = {
    "human_approval": WorkflowStatus.awaiting_approval,
    "final_review": WorkflowStatus.awaiting_final_review,
}
STAGES = {status: node for node, status in WAITING.items()}


def get(db: Session, workflow_id: uuid.UUID, lock: bool = False) -> BlogWorkflow:
    workflow = db.get(BlogWorkflow, workflow_id, with_for_update=lock)
    if not workflow:
        raise NotFound("Workflow not found")
    return workflow


def start(db: Session, topic: BlogTopic, config: dict, user_id: uuid.UUID) -> BlogWorkflow:
    db.refresh(topic, with_for_update=True)  # serialises double clicks on Generate
    running = db.scalar(
        select(BlogWorkflow.id).where(BlogWorkflow.topic_id == topic.id, BlogWorkflow.status.in_(ACTIVE))
    )
    if running:
        raise Conflict("A workflow is already running for this topic.")
    workflow = BlogWorkflow(topic_id=topic.id, config=config, created_by=user_id)
    db.add(workflow)
    db.commit()
    _enqueue(db, workflow)
    return workflow


def decide(db: Session, workflow_id: uuid.UUID, decision: dict, notes: str, user_id: uuid.UUID) -> BlogWorkflow:
    workflow = get(db, workflow_id, lock=True)
    stage = STAGES.get(workflow.status)
    if not stage:
        raise Conflict("This workflow is not waiting for a decision.")
    if decision["action"] == "regenerate":
        key = "sections" if stage == "human_approval" else "platform_ids"
        if not decision.get(key):
            raise Unprocessable("Choose at least one part to regenerate.")
    db.add(
        BlogApproval(
            workflow_id=workflow.id,
            article_id=workflow.article_id,
            stage=stage,
            decision=decision["action"],
            notes=notes,
            decided_by=user_id,
        )
    )
    workflow.status = WorkflowStatus.queued
    db.commit()
    _enqueue(db, workflow, decision={**decision, "stage": stage})
    return workflow


def retry(db: Session, workflow_id: uuid.UUID, source_urls: list[str]) -> BlogWorkflow:
    """Continues from the last checkpoint. A workflow stopped at validation searches again first,
    because checking the same pages twice would only fail twice."""
    workflow = get(db, workflow_id, lock=True)
    if workflow.status != WorkflowStatus.failed:
        raise Conflict("Only failed workflows can be retried.")
    if source_urls:
        workflow.config = {
            **workflow.config,
            "source_urls": list(dict.fromkeys([*workflow.config.get("source_urls", []), *source_urls])),
        }
    workflow.status = WorkflowStatus.queued
    workflow.error = ""
    workflow.finished_at = None
    db.commit()
    _enqueue(db, workflow, restart_research=True)
    return workflow


def cancel(db: Session, workflow_id: uuid.UUID) -> BlogWorkflow:
    """Takes effect before the next step. An AI call already in progress still finishes."""
    workflow = get(db, workflow_id, lock=True)
    if workflow.status not in (*ACTIVE, WorkflowStatus.failed):
        raise Conflict("This workflow has already finished.")
    workflow.status = WorkflowStatus.cancelled
    workflow.finished_at = datetime.now(UTC)
    if workflow.article_id:
        article = db.get(BlogArticle, workflow.article_id)
        if article.status == ArticleStatus.pending_approval:
            article.status = ArticleStatus.draft
    db.commit()
    return workflow


def _enqueue(db: Session, workflow: BlogWorkflow, **payload) -> None:
    try:
        dispatch.workflow(workflow.id, payload)
    except Exception:
        log.exception("Could not queue workflow %s", workflow.id)
        workflow.status = WorkflowStatus.failed
        workflow.error = "The background queue is unavailable. Check Redis and the worker, then retry."
        db.commit()


def execute(workflow_id: uuid.UUID, payload: dict) -> None:
    """Worker entry point. An advisory lock keeps duplicate deliveries from overlapping."""
    with get_engine().connect() as lock:
        lock_key = {"key": workflow_id.int & 0x7FFF_FFFF_FFFF_FFFF}
        if not lock.scalar(text("SELECT pg_try_advisory_lock(:key)"), lock_key):
            log.warning("Workflow %s is already running", workflow_id)
            return
        lock.commit()  # session-level lock: do not hold a transaction open
        token = current_workflow.set(workflow_id)
        try:
            _run(workflow_id, payload)
        except WorkflowCancelled:
            log.info("Workflow %s cancelled", workflow_id)
        except Exception as exc:
            log.exception("Workflow %s failed", workflow_id)
            message = exc.message if isinstance(exc, AppError) else f"Unexpected error ({type(exc).__name__}). See the server logs."
            _finish(workflow_id, WorkflowStatus.failed, message)
        finally:
            current_workflow.reset(token)
            lock.execute(text("SELECT pg_advisory_unlock(:key)"), lock_key)
            lock.commit()


def _run(workflow_id: uuid.UUID, payload: dict) -> None:
    with session_scope() as db:
        workflow = get(db, workflow_id, lock=True)
        if workflow.status not in (WorkflowStatus.queued, WorkflowStatus.running):
            return
        workflow.status = WorkflowStatus.running
        workflow.started_at = workflow.started_at or datetime.now(UTC)
        topic_id = workflow.topic_id
        source_urls = workflow.config.get("source_urls", [])

    graph = get_graph()
    config = {"configurable": {"thread_id": str(workflow_id)}, "recursion_limit": 60}
    snapshot = graph.get_state(config)
    decision = payload.get("decision")
    data: dict | Command | None = None  # None continues from the last checkpoint
    if not snapshot.values:
        data = {"workflow_id": str(workflow_id), "topic_id": str(topic_id)}
    elif decision and snapshot.next == (decision["stage"],):
        data = Command(resume=decision)
    elif payload.get("restart_research") and "research_validation" in snapshot.next:
        known = snapshot.values.get("source_references", [])
        graph.update_state(
            config,
            {
                "source_references": list(dict.fromkeys([*source_urls, *known])),
                "execution_metadata": {},
            },
            as_node="topic_discovery",
        )

    graph.invoke(data, config, durability="sync")

    snapshot = graph.get_state(config)
    if snapshot.next:
        status = WAITING[snapshot.next[0]]
        with session_scope() as db:
            article = db.get(BlogArticle, uuid.UUID(snapshot.values["article_content"]["article_id"]))
            if status == WorkflowStatus.awaiting_approval:
                article.status = ArticleStatus.pending_approval
    else:
        status = snapshot.values["workflow_status"]
    _finish(workflow_id, status)


def _finish(workflow_id: uuid.UUID, status: str, error: str = "") -> None:
    """Only a running workflow changes state, so a concurrent cancel is never overwritten."""
    ended = status in (WorkflowStatus.failed, WorkflowStatus.rejected)
    with session_scope() as db:
        db.execute(
            update(BlogWorkflow)
            .where(
                BlogWorkflow.id == workflow_id,
                BlogWorkflow.status.in_([WorkflowStatus.running, WorkflowStatus.queued]),
            )
            .values(status=status, error=error, finished_at=datetime.now(UTC) if ended else None)
        )


def fail_orphans() -> None:
    """In thread mode a restart kills running jobs, so mark them retryable."""
    with session_scope() as db:
        db.execute(
            update(BlogWorkflow)
            .where(BlogWorkflow.status.in_([WorkflowStatus.queued, WorkflowStatus.running]))
            .values(status=WorkflowStatus.failed, error="The server restarted while this was running. Retry to continue.")
        )
