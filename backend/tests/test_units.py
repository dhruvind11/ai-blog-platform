import socket
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import select, update

from app.core import text as t
from app.core.errors import LLMUnavailable, UsageLimitReached
from app.database.session import session_scope
from app.models import BlogResearch, LLMUsageLog, RefreshToken
from app.services import http_fetch, link_checker, research_service, settings_service
from app.services.http_fetch import FetchedPage
from app.services.llm.base import ProviderResponse, QuotaExhausted, RateLimited, compact_schema
from app.services.llm.grok import GrokProvider
from app.services.llm.pricing import estimate_cost
from app.services.llm.provider_manager import ProviderManager, set_llm
from tests.fakes import FakeProvider

API = "/api/v1"


class Answer(BaseModel):
    text: str


def ask(manager, **kw):
    return manager.generate(**{"agent": "test", "system": "s", "prompt": "p", "schema": Answer} | kw)


def configure(**changes):
    import uuid

    from app.models import User

    with session_scope() as db:
        user = User(id=uuid.uuid4(), email=f"{uuid.uuid4()}@example.com", password_hash="x", role="admin")
        db.add(user)
        db.flush()
        config = settings_service.get_config(db).model_copy(update=changes)
        settings_service.save_config(db, config, user.id)


def logs():
    with session_scope() as db:
        return list(db.scalars(select(LLMUsageLog).order_by(LLMUsageLog.created_at)))


# --- Provider manager ---


def test_rate_limit_is_retried_and_logged(gemini):
    gemini.failures = [RateLimited("slow down", retry_after=1)]
    assert ask(ProviderManager({"gemini": gemini})).text == "A New Title"
    assert [(r.status, r.retry_count) for r in logs()] == [("rate_limited", 0), ("success", 1)]


def test_quota_exhaustion_falls_back_only_when_enabled(gemini):
    grok = FakeProvider("grok")
    manager = ProviderManager({"gemini": gemini, "grok": grok})
    gemini.failures = [QuotaExhausted("daily quota")]
    with pytest.raises(LLMUnavailable):
        ask(manager)
    assert not grok.calls, "a paid fallback must be opted into"

    configure(fallback_enabled=True)
    assert ask(manager).text
    assert len(gemini.calls) == 1 and len(grok.calls) == 1, "the exhausted model stays in cooldown"
    assert grok.calls[0].model == "grok-4.3"


def test_identical_requests_are_served_from_cache(gemini):
    manager = ProviderManager({"gemini": gemini})
    ask(manager), ask(manager)
    assert len(gemini.calls) == 1
    ask(manager, use_cache=False)
    assert len(gemini.calls) == 2
    assert [r.status for r in logs()] == ["success", "cache_hit", "success"]
    assert logs()[1].input_tokens is None


def test_invalid_output_is_repaired_and_truncation_gets_more_room(gemini):
    gemini.raw = [ProviderResponse("not json"), ProviderResponse("{", truncated=True)]
    ask(ProviderManager({"gemini": gemini}), max_output_tokens=500)
    assert "Previous attempt failed" in gemini.calls[1].prompt
    assert gemini.calls[2].max_output_tokens == 1000


def test_daily_limits_stop_requests(gemini):
    configure(daily_token_limit=200)
    manager = ProviderManager({"gemini": gemini})
    ask(manager, use_cache=False), ask(manager, use_cache=False)
    with pytest.raises(UsageLimitReached):
        ask(manager, use_cache=False)


def test_unreported_usage_is_never_invented(gemini):
    gemini.report_usage = False
    ask(ProviderManager({"gemini": gemini}))
    row = logs()[0]
    assert (row.input_tokens, row.output_tokens, row.estimated_cost_usd) == (None, None, None)


def test_no_key_gives_a_clear_error(client, admin):
    set_llm(ProviderManager({}))
    response = admin.post(f"{API}/topics/discover", json={"niche": "gardening"})
    # Discovery gathers live headlines first, so only the AI step can fail.
    assert response.status_code == 503 and "GEMINI_API_KEY" in response.json()["error"]["message"]


def test_pricing_uses_dated_rates_and_never_guesses():
    assert estimate_cost("gemini-3.8-flash", 1_000_000, 0, date(2026, 12, 31)) == Decimal("0.75")
    assert estimate_cost("gemini-3.8-flash", 1_000_000, 0, date(2027, 1, 1)) == Decimal("1.50")
    assert estimate_cost("unknown-model", 10, 10) is None


def test_grok_request_and_error_mapping():
    seen = {}

    def handler(request):
        import json

        seen.update(json.loads(request.content), path=request.url.path)
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {"type": "reasoning", "summary": []},
                    {"type": "message", "content": [{"type": "output_text", "text": '{"text":"hi"}'}]},
                ],
                "usage": {"input_tokens": 7, "output_tokens": 3, "input_tokens_details": {"cached_tokens": 2}},
            },
        )

    from app.services.llm.base import ProviderRequest

    request = ProviderRequest("grok-4.3", "sys", "hello", compact_schema(Answer), 500, 10)
    result = GrokProvider("k", "https://api.example/v1", httpx.MockTransport(handler)).generate(request)
    assert (result.text, result.input_tokens, result.cached_tokens) == ('{"text":"hi"}', 7, 2)
    assert seen["path"] == "/v1/responses" and seen["text"]["format"]["type"] == "json_schema"

    def failing(code, body):
        transport = httpx.MockTransport(lambda _: httpx.Response(code, text=body))
        return GrokProvider("k", "https://api.example/v1", transport)

    with pytest.raises(RateLimited):
        failing(429, "too many requests").generate(request)
    with pytest.raises(QuotaExhausted):
        failing(403, "You have run out of credits").generate(request)


def test_compact_schema_keeps_fields_named_like_keywords():
    class Page(BaseModel):
        title: str
        format: str

    schema = compact_schema(Page)
    assert set(schema["properties"]) == {"title", "format"}
    assert "title" not in schema and "title" not in schema["properties"]["title"]


# --- Text helpers ---

DOC = "Intro text.\n\n## One\n\nBody one.\n\n```\n## not a heading\n```\n\n## Two\n\nBody two.\n"


def test_sections_round_trip_and_replace():
    assert t.join_sections(t.split_sections(DOC)) == DOC
    assert [s.key for s in t.split_sections(DOC)] == ["introduction", "section-1", "section-2"]
    assert t.replace_section(DOC, "section-2", "New.") == DOC.replace("Body two.", "New.")


def test_links_claims_and_html():
    source = "[a](S1) [b](S9) [c](javascript:alert(1))"
    assert "](https://x.com)" in t.resolve_links(source, {"S1": "https://x.com"})
    assert "S9" not in t.resolve_links(source, {"S1": "https://x.com"})
    claims = t.claim_sentences("# 2025\n\nThis is a soft statement. Sales rose 12% in 2025, the report said.")
    assert claims == ["Sales rose 12% in 2025, the report said."]
    html = t.to_html("<script>alert(1)</script>\n\n[x](javascript:alert(1))\n\n**ok**")
    assert "script" not in html and "javascript" not in html and "<strong>ok</strong>" in html
    assert t.similarity("a b c d e f g", "a b c d e f g") == 1 and t.similarity("a b c d e f", "z y x w v u") == 0


# --- Fetching and link checks ---


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "::ffff:127.0.0.1", "100.64.0.1"])
def test_private_addresses_are_blocked(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 80))])
    with pytest.raises(http_fetch.BlockedUrl):
        http_fetch.fetch("http://innocent.example/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://x.com/", "http://user:pw@x.com/", "http://x.com:6379/"])
def test_unsafe_urls_are_blocked(url):
    with pytest.raises(http_fetch.BlockedUrl):
        http_fetch.fetch(url)


TEXT = "<p>" + "Plenty of readable content on this page. " * 30 + "</p>"


@pytest.mark.parametrize(
    ("html", "attribute"),
    [
        ('<a href="https://me.com/a">x</a>', "ordinary"),
        ('<a rel="noopener nofollow" href="https://me.com/a/">x</a>', "nofollow"),
        ('<a rel="ugc sponsored" href="http://www.me.com/a">x</a>', "sponsored"),
        ('<a href="https://t.umblr.com/redirect?z=https%3A%2F%2Fme.com%2Fa">x</a>', "ordinary"),
        ('<meta name="robots" content="index, nofollow"><a href="https://me.com/a">x</a>', "nofollow"),
    ],
)
def test_link_detection(html, attribute):
    found = link_checker.check_html(TEXT + html, "https://host.com/p", "https://me.com/a")
    assert (found.result, found.attribute) == ("detected", attribute)


def test_link_absence_is_only_claimed_when_the_page_was_readable():
    assert link_checker.check_html(TEXT, "https://h.com", "https://me.com/a").result == "not_found"
    assert link_checker.check_html("<div id=root></div>", "https://h.com", "https://me.com/a").result == "inaccessible"


# --- Research cache ---


def test_expired_research_is_not_reused():
    now = datetime.now(UTC)
    with session_scope() as db:
        record = research_service.create(db, "How to save water", None, None)
        record.status, record.retrieved_at, record.expires_at = "validated", now, now + timedelta(days=1)
    with session_scope() as db:
        assert research_service.find_cached(db, "save water: how to?").id == record.id
        db.execute(update(BlogResearch).values(expires_at=now - timedelta(seconds=1)))
        assert research_service.find_cached(db, "How to save water") is None


def test_standalone_research_endpoint(admin, gemini, web):
    import time

    created = admin.post(f"{API}/research", json={"query": "drip irrigation"})
    assert created.status_code == 202
    for _ in range(100):
        record = admin.get(f"{API}/research/{created.json()['id']}").json()
        if record["status"] not in ("pending", "running"):
            break
        time.sleep(0.1)
    assert record["status"] == "validated", record["error"]
    cached = admin.post(f"{API}/research", json={"query": "drip irrigation"})
    assert cached.status_code == 200 and cached.json()["from_cache"]


# --- Auth and permissions ---


def test_registration_closes_and_roles_apply(client, admin):
    assert admin.get(f"{API}/auth/me").json()["role"] == "admin"
    body = {"email": "two@example.com", "password": "another long password"}
    assert client.post(f"{API}/auth/register", json=body).status_code == 403

    assert admin.post(f"{API}/users", json=body | {"role": "viewer"}).status_code == 201
    token = client.post(f"{API}/auth/login", json=body).json()["access_token"]
    viewer = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{API}/topics", headers=viewer).status_code == 200
    assert client.post(f"{API}/topics", headers=viewer, json={"title": "Nope"}).status_code == 403
    assert client.put(f"{API}/settings", headers=viewer, json={}).status_code == 403


def test_every_route_needs_a_token(client):
    public = {"/auth/status", "/auth/register", "/auth/login", "/auth/refresh", "/auth/logout"}
    paths = client.get("/api/openapi.json").json()["paths"]
    for path, methods in paths.items():
        if path.removeprefix(API) in public:
            continue
        url = path.replace("{", "").replace("}", "")
        for method in methods:
            assert client.request(method, url).status_code == 401, f"{method} {path}"


def test_refresh_rotation_detects_reuse(client, admin):
    old = client.cookies["refresh_token"]
    assert client.post(f"{API}/auth/refresh").status_code == 200
    new = client.cookies["refresh_token"]
    assert new != old
    with session_scope() as db:  # move the rotation outside the grace window
        db.execute(update(RefreshToken).where(RefreshToken.rotated_at.is_not(None)).values(rotated_at=datetime.now(UTC) - timedelta(minutes=5)))
    client.cookies.clear()
    assert client.post(f"{API}/auth/refresh", headers={"Cookie": f"refresh_token={old}"}).status_code == 401
    assert client.post(f"{API}/auth/refresh", headers={"Cookie": f"refresh_token={new}"}).status_code == 401


def test_settings_never_expose_keys(admin, monkeypatch):
    from pydantic import SecretStr

    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr("super-secret-key"))
    response = admin.get(f"{API}/settings")
    assert response.json()["providers"][0]["configured"] is True
    assert "super-secret-key" not in response.text
    assert admin.put(f"{API}/settings", json={"min_sources": 5, "max_sources": 2}).status_code == 422


def test_discovered_pages_must_match_the_query(monkeypatch):
    html = (
        "<html><head><title>Soil</title></head><body><article>"
        + "<p>Small farms test their soil every spring and record the results in a shared notebook for later.</p>"
        + "<p>Clay holds nutrients well but drains slowly, so many growers add compost in autumn to open it up and feed the worms.</p>"
        + "<p>Drip lines and garden beds are covered in a separate note about irrigation and seasonal planning for the whole year ahead.</p>"
        + "</article></body></html>"
    )
    monkeypatch.setattr(research_service, "robots_allows", lambda url: True)
    monkeypatch.setattr(research_service, "fetch", lambda url: FetchedPage(url, 200, html, "text/html"))
    page = {"title": "", "url": "https://a.example/x", "publisher": ""}
    long_title = "Drip irrigation for small gardens: saving water through hot dry summers"
    assert research_service._read(page, long_title)
    assert not research_service._read(page, "small business email marketing")
    assert research_service._read(page | {"seed": True}, "small business email marketing")
