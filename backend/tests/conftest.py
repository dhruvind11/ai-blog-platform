"""Tests run against a real PostgreSQL: TEST_DATABASE_URL, or an embedded server."""

import logging
import os
import tempfile
import time
from pathlib import Path

import pytest

logging.getLogger("pixeltable_pgserver").setLevel(logging.ERROR)
_tmp = Path(tempfile.mkdtemp(prefix="blog-tests-"))


def _database_url() -> str:
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    import pixeltable_pgserver

    server = pixeltable_pgserver.get_server(_tmp / "pg")
    return server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)


# Must be set before the app is imported.
os.environ |= {
    "DATABASE_URL": _database_url(),
    "ENVIRONMENT": "test",
    "TASK_BACKEND": "thread",
    "JWT_SECRET": "test-secret-test-secret-test-secret",
    "COOKIE_SECURE": "false",
    "STORAGE_DIR": str(_tmp / "storage"),
    "RATE_LIMIT_PER_MINUTE": "100000",
    "AUTH_RATE_LIMIT_PER_MINUTE": "100000",
}

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import bootstrap  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import get_engine, session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.services import cache_service, platform_catalog, provider_service, research_service, source_discovery  # noqa: E402
from app.services.http_fetch import FetchedPage  # noqa: E402
from app.services.llm import provider_manager  # noqa: E402
from app.services.llm.provider_manager import ProviderManager, set_llm  # noqa: E402
from tests.fakes import PAGE_A, PAGE_B, FakeProvider  # noqa: E402

PAGES = {"https://survey.example.edu/report": PAGE_A, "https://garden.example.com/guide": PAGE_B}


@pytest.fixture(scope="session", autouse=True)
def database():
    bootstrap.main()
    yield
    get_engine().dispose()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    # A developer's .env may hold real keys. Without them no real API is ever called.
    for key in ("gemini_api_key", "openai_api_key", "xai_api_key", "tavily_api_key"):
        monkeypatch.setattr(get_settings(), key, None)
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with get_engine().begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    with session_scope() as db:
        platform_catalog.seed(db)
        provider_service.seed(db)
    cache_service._memory.clear()
    yield
    set_llm(None)


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(provider_manager.time, "sleep", lambda _: None)
    provider = FakeProvider("gemini")
    set_llm(ProviderManager({"gemini": provider}))
    return provider


@pytest.fixture
def web(monkeypatch):
    """Replaces the internet with two pages. Tests may edit the returned dict."""
    pages = dict(PAGES)
    items = [{"title": "Drip irrigation", "url": u, "publisher": "x", "date": "2026-01-01"} for u in pages]
    monkeypatch.setattr(source_discovery, "candidates", lambda query, broad=False, keyword="": list(items))
    monkeypatch.setattr(source_discovery, "signals", lambda niche: list(items))
    monkeypatch.setattr(research_service, "robots_allows", lambda url: True)
    monkeypatch.setattr(
        research_service,
        "fetch",
        lambda url: FetchedPage(url, 200 if url in pages else 404, pages.get(url, ""), "text/html"),
    )
    return pages


@pytest.fixture
def client():
    with TestClient(app) as anonymous:
        yield anonymous


@pytest.fixture
def admin(client):
    response = client.post("/api/v1/auth/register", json={"email": "admin@example.com", "password": "correct horse battery"})
    assert response.status_code == 201, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return client


def wait_for(client, workflow_id: str, *statuses: str, timeout: float = 40) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = client.get(f"/api/v1/workflows/{workflow_id}").json()
        if data["status"] in statuses:
            return data
        if data["status"] == "failed" and "failed" not in statuses:
            raise AssertionError(f"Workflow failed: {data['error']}")
        time.sleep(0.1)
    raise AssertionError(f"Timed out in {data['status']} at {data['current_node']}")


@pytest.fixture
def start(admin, gemini, web):
    """Starts a workflow from a discovered topic and returns its id."""

    def run(**options) -> str:
        topics = admin.post("/api/v1/topics/discover", json={"niche": "gardening"}).json()
        response = admin.post("/api/v1/blogs/generate", json={"topic_id": topics[0]["id"], "target_words": 400, **options})
        assert response.status_code == 202, response.text
        return response.json()["id"]

    return run
