from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine():
    return create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=10)


@lru_cache
def _factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Request session. Services commit explicitly; anything uncommitted rolls back."""
    with _factory()() as session:
        yield session


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commit-on-success session for workers, graph nodes and usage logging."""
    with _factory()() as session, session.begin():
        yield session
