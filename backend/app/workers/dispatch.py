"""Hands long-running jobs to Celery, or to a local thread pool in development."""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from app.core.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def _pool() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=2, thread_name_prefix="jobs")


def workflow(workflow_id: uuid.UUID, payload: dict) -> None:
    _send("run_workflow", str(workflow_id), payload)


def research(research_id: uuid.UUID, source_urls: list[str], refresh: bool = False) -> None:
    _send("run_research", str(research_id), source_urls, refresh)


def _send(name: str, *args) -> None:
    from app.workers import tasks  # imported late: tasks depend on the services

    task = getattr(tasks, name)
    if get_settings().task_backend == "thread":
        _pool().submit(_run_logged, task, *args)
    else:
        task.apply_async(args=args, retry=False)


def _run_logged(task, *args) -> None:
    try:
        task(*args)
    except Exception:
        log.exception("Background job failed")
