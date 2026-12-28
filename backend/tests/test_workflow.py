import io
import json
import zipfile

from PIL import Image

from app import prompts
from app.services.llm.base import QuotaExhausted
from tests.conftest import wait_for
from tests.fakes import BAD_CLAIM

API = "/api/v1"


def decide(client, workflow_id, **body):
    response = client.post(f"{API}/workflows/{workflow_id}/decision", json=body)
    assert response.status_code == 202, response.text


def content_by_slug(client, article_id):
    rows = client.get(f"{API}/blogs/{article_id}/platform-content").json()
    return {row["platform"]["slug"]: row for row in rows}


def test_full_pipeline_to_tracked_backlink(admin, gemini, web, start, monkeypatch):
    admin.put(
        f"{API}/settings",
        json={"website_url": "https://mysite.com", "site_pages": [{"title": "Tools", "url": "https://mysite.com/tools"}]},
    ).raise_for_status()
    workflow_id = start()
    workflow = wait_for(admin, workflow_id, "awaiting_approval")
    article = admin.get(f"{API}/blogs/{workflow['article_id']}").json()

    assert article["status"] == "pending_approval"
    assert BAD_CLAIM not in article["content_markdown"], "unsupported claim should be corrected"
    assert article["fact_check"]["status"] == "passed" and not article["fact_check_stale"]
    assert "https://survey.example.edu/report" in article["content_markdown"], "S1 resolves to its source"
    assert "invented.example" not in article["content_markdown"], "unknown links are removed"
    assert article["seo"]["review"]["score"] >= 80
    assert [x["url"] for x in article["seo"]["internal_links"]] == ["https://mysite.com/tools"]

    research = admin.get(f"{API}/research/{article['research_id']}").json()
    assert len(research["facts"]) == 5
    assert "Drip systems last for a century." in research["assumptions"], "unquoted fact is demoted"
    assert {s["credibility"] for s in research["sources"]} >= {"high"}

    # Only the changed content should be adapted: choose three platforms.
    platforms = {p["slug"]: p["id"] for p in admin.get(f"{API}/platforms").json()}
    assert len(platforms) == 9
    decide(admin, workflow_id, action="approve", platform_ids=[platforms[s] for s in ("medium", "blogger", "hashnode")])
    wait_for(admin, workflow_id, "awaiting_final_review")
    contents = content_by_slug(admin, article["id"])
    assert set(contents) == {"own_website", "medium", "blogger", "hashnode"}
    assert contents["hashnode"]["generation_status"] == "skipped"
    assert "{{ARTICLE_URL}}" in contents["medium"]["body_markdown"]
    assert "invented.example" not in contents["medium"]["body_markdown"]

    links = {b["platform_name"]: b for b in admin.get(f"{API}/backlinks").json()["items"]}
    assert set(links) == {"Medium", "Blogger"}
    assert links["Medium"]["destination_url"] is None, "article is not live yet"
    assert any("Exact-match" in f for f in links["Blogger"]["risk_flags"])

    decide(admin, workflow_id, action="approve")
    wait_for(admin, workflow_id, "ready_to_publish")
    contents = content_by_slug(admin, article["id"])
    assert contents["medium"]["publication_status"] == "ready_to_publish", "never auto-published"

    # Publish the website version, then Medium. Both need a live URL.
    def publish(slug, **body):
        return admin.post(f"{API}/platform-content/{contents[slug]['id']}/publication", json={"status": "published", **body})

    assert publish("medium").status_code == 422
    assert publish("own_website", published_url="https://mysite.com/drip").status_code == 200
    medium = admin.get(f"{API}/backlinks/{links['Medium']['id']}").json()
    assert medium["destination_url"] == "https://mysite.com/drip"
    admin.put(f"{API}/backlinks/{medium['id']}", json={"status": "approved"}).raise_for_status()
    assert publish("medium", published_url="https://medium.com/p/1").status_code == 200
    medium = admin.get(f"{API}/backlinks/{medium['id']}").json()
    assert (medium["status"], medium["publication_url"]) == ("published", "https://medium.com/p/1")

    from app.services import link_checker
    from app.services.http_fetch import FetchedPage

    body = "<p>" + "Plenty of readable text here. " * 40 + "</p>"
    page = {"status": 200, "html": f'{body}<a rel="nofollow ugc" href="https://www.mysite.com/drip/?utm_source=m">guide</a>'}
    monkeypatch.setattr(link_checker, "fetch", lambda url: FetchedPage(url, page["status"], page["html"], "text/html"))
    verify = lambda **b: admin.post(f"{API}/backlinks/{medium['id']}/verify", json=b).json()  # noqa: E731
    result = verify()
    assert (result["status"], result["link_attribute"], result["detected_anchor"]) == ("link_detected", "ugc", "guide")
    page["status"] = 403
    assert verify()["status"] == "link_detected", "an unreadable page proves nothing"
    page |= {"status": 200, "html": body}
    result = verify()
    assert result["status"] == "removed" and len(result["verifications"]) == 3

    stats = admin.get(f"{API}/analytics/backlinks").json()
    assert (stats["published_posts"], stats["total"], stats["removed"], stats["detected"]) == (1, 2, 1, 0)

    # Blogger is the last open destination.
    admin.post(f"{API}/platform-content/{contents['blogger']['id']}/publication", json={"status": "skipped"}).raise_for_status()
    assert admin.get(f"{API}/workflows/{workflow_id}").json()["status"] == "completed"

    overview = admin.get(f"{API}/analytics").json()
    assert overview["approved_articles"] == 1 and overview["recent_activity"]
    usage = admin.get(f"{API}/analytics/llm-usage").json()
    assert usage["totals"]["requests"] == len(gemini.calls)
    assert usage["totals"]["input_tokens"] == 100 * len(gemini.calls)
    admin.get(f"{API}/analytics/platforms").raise_for_status()


def test_website_version_costs_no_tokens_and_is_not_duplicated(admin, gemini, start):
    workflow_id = start()
    workflow = wait_for(admin, workflow_id, "awaiting_approval")
    decide(admin, workflow_id, action="approve", platform_ids=[])
    wait_for(admin, workflow_id, "awaiting_final_review")
    contents = content_by_slug(admin, workflow["article_id"])
    assert set(contents) == {"own_website"} and contents["own_website"]["body_markdown"] == ""
    assert gemini.count(prompts.PLATFORM_ADAPTATION) == 0


def test_selective_regeneration_touches_one_section(admin, gemini, start):
    workflow_id = start()
    workflow = wait_for(admin, workflow_id, "awaiting_approval")
    url = f"{API}/blogs/{workflow['article_id']}"
    before = admin.get(url).json()["content_markdown"]
    decide(admin, workflow_id, action="regenerate", sections=["section-2"], instructions="Shorter")
    wait_for(admin, workflow_id, "awaiting_approval")
    after = admin.get(url).json()["content_markdown"]
    assert "freshly rewritten part" in after
    assert after.split("## Choosing a kit")[0] == before.split("## Choosing a kit")[0]
    assert after.split("## Keeping it running")[1] == before.split("## Keeping it running")[1]
    assert gemini.count(prompts.BLOG_WRITER) == 1, "the article itself is not rewritten"


def test_edits_made_during_review_are_used(admin, start):
    workflow_id = start()
    workflow = wait_for(admin, workflow_id, "awaiting_approval")
    url = f"{API}/blogs/{workflow['article_id']}"
    updated = admin.put(url, json={"title": "My better title"}).json()
    assert updated["fact_check_stale"]
    decide(admin, workflow_id, action="approve", platform_ids=[])
    wait_for(admin, workflow_id, "awaiting_final_review")
    assert content_by_slug(admin, workflow["article_id"])["own_website"]["title"] == "My better title"


def test_failed_workflow_resumes_without_repeating_work(admin, gemini, web, start):
    real = gemini.generate
    gemini.generate = lambda r: (_ for _ in ()).throw(QuotaExhausted("daily quota")) if r.system == prompts.SEO else real(r)
    workflow_id = start()
    failed = wait_for(admin, workflow_id, "failed")
    assert "quota" in failed["error"] and failed["current_node"] == "seo_optimization"

    gemini.generate = real
    from app.services import cache_service

    cache_service._memory.clear()  # the cooldown has passed
    admin.post(f"{API}/workflows/{workflow_id}/retry", json={}).raise_for_status()
    wait_for(admin, workflow_id, "awaiting_approval")
    assert gemini.count(prompts.BLOG_WRITER) == 1 and gemini.count(prompts.RESEARCH_VALIDATION) == 1


def test_article_records_which_model_wrote_it(admin, gemini, start):
    from app.services.llm.base import TransientError

    real = gemini.generate
    busy = "gemini-3.8-flash"
    gemini.generate = lambda r: (_ for _ in ()).throw(TransientError("503 high demand")) if r.model == busy else real(r)
    done = wait_for(admin, start(), "awaiting_approval")
    article = admin.get(f"{API}/blogs/{done['article_id']}").json()
    assert article["written_by"] == "gemini-3.5-flash-lite"
    assert any(f"because {busy} was unavailable" in log["message"] for log in done["logs"])


def test_insufficient_research_stops_then_continues_with_new_sources(admin, gemini, web, start):
    pages = dict(web)
    web.clear()
    workflow_id = start()
    failed = wait_for(admin, workflow_id, "failed")
    assert "Not enough reliable research" in failed["error"]
    assert [log["node"] for log in failed["logs"]].count("research") == 2, "research is retried once"
    assert gemini.count(prompts.BLOG_WRITER) == 0

    web.update(pages)
    admin.post(f"{API}/workflows/{workflow_id}/retry", json={"source_urls": list(pages)}).raise_for_status()
    wait_for(admin, workflow_id, "awaiting_approval")


def test_retry_without_urls_searches_again(admin, gemini, web, start):
    pages = dict(web)
    web.clear()
    workflow_id = start()
    wait_for(admin, workflow_id, "failed")
    web.update(pages)
    admin.post(f"{API}/workflows/{workflow_id}/retry", json={}).raise_for_status()
    wait_for(admin, workflow_id, "awaiting_approval")


def test_standalone_research_that_finds_nothing_ends_and_can_be_refreshed(admin, gemini, web):
    from app.database.session import session_scope
    from app.services import research_service

    web.clear()
    with session_scope() as db:
        record = research_service.create(db, "obscure topic", None, None)
        assert not research_service.run(db, record, [])
        research_id = record.id

    data = admin.get(f"{API}/research/{research_id}").json()
    assert data["status"] == "insufficient", "must not stay running once the job has ended"
    assert "No readable sources" in data["error"]
    assert admin.post(f"{API}/research/{research_id}/refresh", json={}).status_code == 202


def test_research_is_reused_for_the_same_topic(admin, gemini, start):
    first = start()
    wait_for(admin, first, "awaiting_approval")
    admin.post(f"{API}/workflows/{first}/cancel").raise_for_status()
    topic = admin.get(f"{API}/workflows/{first}").json()["topic_id"]
    again = admin.post(f"{API}/blogs/generate", json={"topic_id": topic, "target_words": 400}).json()["id"]
    done = wait_for(admin, again, "awaiting_approval")
    assert gemini.count(prompts.RESEARCH_VALIDATION) == 1
    assert any("cached research" in log["message"] for log in done["logs"])


def test_cancel_and_reject(admin, start):
    workflow_id = start()
    wait_for(admin, workflow_id, "awaiting_approval")
    assert admin.post(f"{API}/workflows/{workflow_id}/cancel").json()["status"] == "cancelled"
    assert admin.post(f"{API}/workflows/{workflow_id}/decision", json={"action": "approve"}).status_code == 409

    topic = admin.get(f"{API}/topics").json()["items"][0]["id"]
    second = admin.post(f"{API}/blogs/generate", json={"topic_id": topic, "target_words": 400}).json()["id"]
    assert admin.post(f"{API}/blogs/generate", json={"topic_id": topic}).status_code == 409, "one workflow per topic"
    workflow = wait_for(admin, second, "awaiting_approval")
    decide(admin, second, action="reject", notes="Off brand")
    assert wait_for(admin, second, "rejected")["approvals"][0]["notes"] == "Off brand"
    assert admin.get(f"{API}/blogs/{workflow['article_id']}").json()["status"] == "rejected"


def test_final_review_can_regenerate_one_platform(admin, gemini, start):
    workflow_id = start()
    wait_for(admin, workflow_id, "awaiting_approval")
    platforms = {p["slug"]: p["id"] for p in admin.get(f"{API}/platforms").json()}
    decide(admin, workflow_id, action="approve", platform_ids=[platforms["medium"], platforms["tumblr"]])
    wait_for(admin, workflow_id, "awaiting_final_review")
    assert gemini.count(prompts.PLATFORM_ADAPTATION) == 2
    decide(admin, workflow_id, action="regenerate", platform_ids=[platforms["tumblr"]], instructions="Funnier")
    wait_for(admin, workflow_id, "awaiting_final_review")
    assert gemini.count(prompts.PLATFORM_ADAPTATION) == 3
    assert "Funnier" in next(c.prompt for c in reversed(gemini.calls) if c.system == prompts.PLATFORM_ADAPTATION)
    assert gemini.count(prompts.IMAGE_PROMPT) == 1


def test_images_and_export(admin, start):
    workflow_id = start()
    article_id = wait_for(admin, workflow_id, "awaiting_approval")["article_id"]
    prompts_ = admin.post(f"{API}/images/prompts/generate", json={"article_id": article_id}).json()
    assert [p["kind"] for p in prompts_] == ["featured", "in_article", "in_article"]

    def upload(data, name="a.png"):
        return admin.post(f"{API}/images/upload", data={"prompt_id": prompts_[0]["id"]}, files={"file": (name, data)})

    def png(size):
        buffer = io.BytesIO()
        Image.new("RGB", size, "green").save(buffer, "PNG")
        return buffer.getvalue()

    assert upload(b"<svg onload=alert(1)>", "x.png").status_code == 422
    assert upload(png((50, 50))).status_code == 422
    first = upload(png((600, 600))).json()
    assert len(first["warnings"]) == 2
    image = upload(png((1200, 675))).json()
    assert image["warnings"] == []
    assert admin.get(f"{API}/images/{first['id']}").status_code == 404, "replaced"
    admin.patch(f"{API}/images/{image['id']}", json={"status": "approved"}).raise_for_status()
    assert admin.get(f"{API}/images/{image['id']}/file").headers["content-type"] == "image/png"

    export = admin.post(f"{API}/exports/{article_id}").json()
    archive = zipfile.ZipFile(io.BytesIO(admin.get(f"{API}/exports/{export['id']}").content))
    names = archive.namelist()
    assert {"website/content.md", "website/content.html", "website/metadata.json"} <= set(names)
    assert any(n.startswith("images/featured-") for n in names)
    metadata = json.loads(archive.read("website/metadata.json"))
    assert metadata["slug"] == "drip-irrigation-small-gardens" and "html" not in metadata
