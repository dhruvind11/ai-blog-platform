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
from app.services.llm.openai_api import ChatProvider, ResponsesProvider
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
    gemini.failures = [QuotaExhausted("daily quota"), QuotaExhausted("daily quota")]
    with pytest.raises(LLMUnavailable):
        ask(manager)
    assert not grok.calls, "a paid fallback must be opted into"

    configure(fallback_enabled=True)
    assert ask(manager).text
    assert len(gemini.calls) == 2 and len(grok.calls) == 1, "exhausted models stay in cooldown"
    assert grok.calls[0].model == "grok-4.3"


def test_other_model_steps_in_when_one_is_busy(gemini):
    from app.services.llm.base import ProviderConfigError, TransientError
    from app.services.llm.provider_manager import last_model

    light, heavy = "gemini-3.5-flash-lite", "gemini-3.8-flash"
    manager = ProviderManager({"gemini": gemini})
    gemini.failures = [TransientError("503 high demand")] * 3  # the first try and both retries
    ask(manager, tier="heavy", use_cache=False)
    assert [c.model for c in gemini.calls] == [heavy] * 3 + [light]
    assert (last_model.get().model, last_model.get().preferred) == (light, heavy)

    gemini.calls.clear()
    ask(manager, tier="heavy", use_cache=False)
    assert [c.model for c in gemini.calls] == [heavy], "the preferred model is tried first again"

    gemini.calls.clear()
    gemini.failures = [ProviderConfigError("bad key")]
    with pytest.raises(LLMUnavailable, match="bad key"):
        ask(manager, use_cache=False)
    assert len(gemini.calls) == 1, "another model cannot fix a bad key"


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
    assert response.status_code == 503 and "AI Settings" in response.json()["error"]["message"]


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
    result = ResponsesProvider("grok", "Grok", "k", "https://api.example/v1", httpx.MockTransport(handler)).generate(request)
    assert (result.text, result.input_tokens, result.cached_tokens) == ('{"text":"hi"}', 7, 2)
    assert seen["path"] == "/v1/responses" and seen["text"]["format"]["type"] == "json_schema"

    def failing(code, body):
        transport = httpx.MockTransport(lambda _: httpx.Response(code, text=body))
        return ResponsesProvider("grok", "Grok", "k", "https://api.example/v1", transport)

    with pytest.raises(RateLimited):
        failing(429, "too many requests").generate(request)
    with pytest.raises(QuotaExhausted):
        failing(403, "You have run out of credits").generate(request)


def test_openai_errors_are_told_apart():
    from app.services.llm.base import ProviderConfigError, ProviderRequest

    request = ProviderRequest("gpt-6-luna", "s", "p", compact_schema(Answer), 500, 10)

    def failing(status, message, **error):
        transport = httpx.MockTransport(lambda _: httpx.Response(status, json={"error": {"message": message, **error}}))
        ResponsesProvider("openai", "OpenAI", "sk-secret-value", "https://a.example/v1", transport).generate(request)

    with pytest.raises(QuotaExhausted):
        failing(429, "No balance", code="credit_balance_exhausted", type="insufficient_quota")
    with pytest.raises(RateLimited):
        failing(429, "Slow down. Raise limits at /account/billing", code="rate_limit_exceeded")
    with pytest.raises(ProviderConfigError) as caught:
        failing(401, "Incorrect API key: sk-secret-value")
    assert "sk-secret-value" not in str(caught.value)


def test_models_without_reasoning_still_work():
    import json

    from app.services.llm.base import ProviderRequest

    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        if "reasoning" in bodies[-1]:
            return httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'reasoning.effort'"}})
        return httpx.Response(200, json={"output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}]})

    provider = ResponsesProvider("openai", "OpenAI", "k", "https://a.example/v1", httpx.MockTransport(handler), strict=False)
    request = ProviderRequest("old-model", "s", "p", {}, 500, 10)
    provider.generate(request), provider.generate(request)
    assert ["reasoning" in b for b in bodies] == [True, False, False], "the rejection is remembered"
    assert bodies[0]["text"]["format"]["strict"] is False


def test_chat_provider_steps_down_to_a_supported_format():
    import json

    from app.services.llm.base import ProviderRequest

    formats = []

    def handler(request):
        body = json.loads(request.content)
        formats.append((body.get("response_format") or {}).get("type"))
        assert request.url.path == "/v1/chat/completions"
        if formats[-1] == "json_schema":
            return httpx.Response(400, text="response_format type is unavailable")
        content = '<think>hmm</think>\n```json\n{"text":"hi"}\n```'
        usage = {"prompt_tokens": 7, "completion_tokens": 3}
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}], "usage": usage})

    provider = ChatProvider("x", "X", "k", "https://a.example/v1", httpx.MockTransport(handler))
    request = ProviderRequest("m", "s", "p", compact_schema(Answer), 500, 10)
    result = provider.generate(request)
    assert (result.text, result.input_tokens, result.output_tokens, result.truncated) == ('{"text":"hi"}', 7, 3, False)
    provider.generate(request)
    assert formats == ["json_schema", "json_object", "json_object"], "the working format is remembered"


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


CUSTOM = {
    "name": "My Service", "base_url": "https://llm.example.com/v1/", "light_model": "small", "heavy_model": "big",
    "api_key": "custom-secret-key-1234",
}


def provider(response, slug):
    return next(p for p in response.json()["providers"] if p["slug"] == slug)


def test_saved_keys_are_encrypted_hidden_and_used_without_restart(admin, monkeypatch):
    from app.core.config import get_settings
    from app.models import AIProvider, AuditLog
    from app.services import provider_service

    used = []

    def build(connection):
        used.append((connection.slug, connection.api_key))
        return FakeProvider(connection.slug)

    monkeypatch.setattr("app.services.llm.provider_manager.build_provider", build)
    manager = ProviderManager()
    models = {"light_model": "gpt-6-luna", "heavy_model": "gpt-6.1-terra"}
    response = admin.put(f"{API}/settings/providers/openai", json=models | {"api_key": "  sk-first-secret-abcd "})
    assert response.status_code == 200 and "sk-first" not in response.text
    saved = provider(response, "openai")
    assert (saved["key_source"], saved["key_hint"], saved["configured"]) == ("saved", "abcd", True)

    configure(primary_provider="openai")
    ask(manager, use_cache=False), ask(manager, use_cache=False)
    admin.put(f"{API}/settings/providers/openai", json=models | {"api_key": "sk-second-secret-wxyz"})
    admin.put(f"{API}/settings/providers/openai", json=models | {"api_key": ""})  # empty keeps the key
    ask(manager, use_cache=False)
    assert used == [("openai", "sk-first-secret-abcd"), ("openai", "sk-second-secret-wxyz")]

    with session_scope() as db:
        assert "sk-" not in db.scalar(select(AIProvider.encrypted_key).where(AIProvider.slug == "openai"))
        assert not any("sk-" in str(entry.detail) for entry in db.scalars(select(AuditLog)))
        secret = get_settings().jwt_secret
        monkeypatch.setattr(get_settings(), "jwt_secret", type(secret)("another-secret-another-secret-another"))
        openai = next(p for p in provider_service.describe_all(db) if p.slug == "openai")
        assert (openai.key_source, openai.configured) == ("unreadable", False)
        monkeypatch.setattr(get_settings(), "jwt_secret", secret)

    assert provider(admin.delete(f"{API}/settings/providers/openai/key"), "openai")["key_source"] == "none"
    with pytest.raises(LLMUnavailable, match="OpenAI GPT"):
        ask(manager, use_cache=False)


def test_custom_provider_lifecycle(admin):
    response = admin.post(f"{API}/settings/providers", json=CUSTOM)
    assert response.status_code == 201 and CUSTOM["api_key"] not in response.text
    added = provider(response, "my-service")
    assert added["base_url"] == "https://llm.example.com/v1" and added["configured"]
    assert provider(admin.post(f"{API}/settings/providers", json=CUSTOM), "my-service-2")

    url = f"{API}/settings/providers/my-service"
    moved = CUSTOM | {"base_url": "https://elsewhere.example.com/v1", "api_key": ""}
    assert admin.put(url, json=moved).status_code == 422, "a saved key must not follow a changed address"
    assert admin.put(url, json=moved | {"api_key": "another-secret-key-9"}).status_code == 200

    config = admin.get(f"{API}/settings").json()["config"]
    assert admin.put(f"{API}/settings", json=config | {"primary_provider": "nope"}).status_code == 422
    assert admin.put(f"{API}/settings", json=config | {"primary_provider": "my-service"}).status_code == 200
    assert admin.delete(url).status_code == 409, "in use"
    admin.put(f"{API}/settings", json=config)
    assert admin.delete(url).status_code == 204
    assert admin.delete(f"{API}/settings/providers/gemini").status_code == 409


@pytest.mark.parametrize(
    ("url", "status"),
    [
        ("http://llm.example.com/v1", 422),
        ("http://169.254.169.254/v1", 422),
        ("https://user:pass@llm.example.com", 422),
        ("ftp://localhost", 422),
        ("https://llm.example.com:bad/v1", 422),
        ("http://localhost:11434/v1", 201),
        ("https://llm.example.com/v1/chat/completions", 201),
    ],
)
def test_provider_addresses_are_checked(admin, url, status):
    response = admin.post(f"{API}/settings/providers", json=CUSTOM | {"base_url": url, "api_key": None})
    assert response.status_code == status, response.text
    if status == 201:
        assert provider(response, "my-service")["configured"] is ("localhost" in url)


def test_connection_test_reports_success_and_failure(admin, monkeypatch):
    from app.services.llm.base import ProviderConfigError

    fake = FakeProvider("openai")
    monkeypatch.setattr("app.services.llm.provider_manager.build_provider", lambda _: fake)
    url = f"{API}/settings/providers/openai/test"
    assert admin.post(url).status_code == 503, "no key yet"
    models = {"light_model": "a", "heavy_model": "b", "api_key": "sk-something-long"}
    admin.put(f"{API}/settings/providers/openai", json=models)
    fake.raw = [ProviderResponse('{"reply":"ok"}'), ProviderResponse('{"reply":"ok"}')]
    assert admin.post(url).json()["ok"] is True
    assert [c.model for c in fake.calls] == ["a", "b"]
    fake.failures = [ProviderConfigError("unknown model")]
    assert admin.post(url).json() == {"ok": False, "message": "a: unknown model"}


def test_only_administrators_manage_providers(client, admin):
    body = {"email": "ed@example.com", "password": "another long password", "role": "editor"}
    admin.post(f"{API}/users", json=body)
    admin.post(f"{API}/settings/providers", json=CUSTOM)
    token = client.post(f"{API}/auth/login", json=body).json()["access_token"]
    editor = {"Authorization": f"Bearer {token}"}
    assert client.post(f"{API}/settings/providers", headers=editor, json=CUSTOM).status_code == 403
    assert client.delete(f"{API}/settings/providers/my-service", headers=editor).status_code == 403
    assert client.post(f"{API}/settings/providers/my-service/test", headers=editor).status_code == 403
    assert provider(client.get(f"{API}/settings", headers=editor), "my-service")["key_hint"] == ""


def test_broad_search_is_not_answered_from_the_narrow_cache(monkeypatch):
    from app.services import source_discovery as discovery

    calls = []

    def tavily(query, limit):
        calls.append((query, limit))
        return [{"title": "Unrelated words", "url": f"https://{query[:4]}.example/{n}", "publisher": "", "date": ""} for n in range(limit)]

    monkeypatch.setattr(discovery, "_tavily", tavily)
    for name in ("_wikipedia", "_gdelt", "_hacker_news"):
        monkeypatch.setattr(discovery, name, lambda query, limit: [])
        getattr(discovery, name).__name__ = name
    narrow = discovery.candidates("Watering small gardens")
    broad = discovery.candidates("Watering small gardens", broad=True, keyword="drip irrigation")
    assert len(broad) > len(narrow) and {i["url"] for i in narrow} < {i["url"] for i in broad}
    assert [q for q, _ in calls] == ["Watering small gardens", "Watering small gardens", "drip irrigation"]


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
