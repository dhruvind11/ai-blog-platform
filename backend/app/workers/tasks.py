import logging
import uuid

from celery import Celery

from app.core.config import get_settings
from app.core.errors import AppError
from app.database.session import session_scope
from app.models.enums import ResearchStatus

log = logging.getLogger(__name__)

celery_app = Celery("blog", broker=get_settings().redis_url)
celery_app.conf.update(
    task_ignore_result=True,
    # Redeliver if a worker dies. Checkpoints and an advisory lock make that safe.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_transport_options={"visibility_timeout": 7200, "socket_connect_timeout": 3},
    broker_connection_retry_on_startup=True,
    task_time_limit=3600,
)


@celery_app.task(name="run_workflow")
def run_workflow(workflow_id: str, payload: dict) -> None:
    from app.services import workflow_service

    workflow_service.execute(uuid.UUID(workflow_id), payload)


@celery_app.task(name="run_research")
def run_research(research_id: str, source_urls: list[str], refresh: bool) -> None:
    from app.services import research_service

    try:
        with session_scope() as db:
            record = research_service.get(db, uuid.UUID(research_id))
            research_service.run(db, record, source_urls, refresh)
    except Exception as exc:
        log.exception("Research %s failed", research_id)
        with session_scope() as db:
            record = research_service.get(db, uuid.UUID(research_id))
            record.status = ResearchStatus.failed
            record.error = exc.message if isinstance(exc, AppError) else f"Unexpected error ({type(exc).__name__})."
