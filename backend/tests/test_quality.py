import re
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app import prompts
from app.database.session import session_scope
from app.models import BlogArticle, BlogTopic
from app.services import article_service
from app.services import quality_service as q
from app.services.llm.base import QuotaExhausted
from tests import fakes
from tests.conftest import wait_for

API = "/api/v1"
YEAR = datetime.now(UTC).year


def article(content: str, *extracts: str, **fields) -> SimpleNamespace:
    sources = [SimpleNamespace(title=f"Source {i}", url=f"https://s{i}.com", extract=e, published_on=None) for i, e in enumerate(extracts, 1)]
    base = {"title": "", "seo_title": "", "meta_description": "", "content_markdown": content}
    return SimpleNamespace(**base | fields, research=SimpleNamespace(sources=sources, facts=[]) if sources else None)


@pytest.mark.parametrize(
    ("written", "source"),
    [
        ("The band is ₹100 to ₹105 per share.", "Price band Rs 100-105"),
        ("The issue is worth ₹1,250 crore.", "It raised Rs. 1250 cr in total"),
        ("The issue is worth ₹5 billion.", "a Rs 500 crore issue"),
        ("It costs ₹1,00,000 at least.", "a minimum of 1 lakh rupees"),
        ("Retail gets 35% of shares.", "35 per cent is reserved for retail"),
        ("Growth was 10% that year.", "growth of 10 to 15 percent"),
        ("Bidding opens on 7 January 2026.", "opens 2026-01-07"),
        ("Bidding opens on January 7, 2026.", "opens 07/01/2026"),
        ("Bidding runs from January 7 to 9.", "from 7th to 9th Jan"),
        ("A lot has 14 shares.", "fourteen shares per lot"),
        (f"Rules changed in {YEAR}.", "nothing"),
        ("Follow these 3 steps with a 5G phone, 80C savings and 24/7 help.", "nothing"),
        ("Suppose you invest ₹15,000. You would own 140 shares.", "nothing"),
        ("See [the list](https://x.com/2019/77).", "nothing"),
    ],
)
def test_figures_found_in_a_source_pass(written, source):
    result = q.check_figures(article(written, source))
    assert result["status"] == "passed", result["issues"]


@pytest.mark.parametrize(
    ("written", "source", "missing"),
    [
        ("The band is ₹100 to ₹115.", "Price band Rs 100-105", "₹115"),
        ("Retail gets 35% of shares.", "35 companies", "35%"),
        ("Bidding opens on 8 January.", "opens on 7 January", "8 January"),
        ("It listed in 2019.", "It listed in 2021", "2019"),
        ("It raised ₹500 crore.", "It raised ₹500 lakh", "₹500 crore"),
        ("| Lot | 75 |", "a lot of 57", "75"),
    ],
)
def test_figures_missing_from_the_sources_are_flagged(written, source, missing):
    result = q.check_figures(article(written, source))
    assert [i["note"] for i in result["issues"]] == [f"Not in the saved sources: {missing}"]
    assert result["issues"][0]["text"] == written


def test_figures_in_titles_and_after_an_example_are_checked():
    result = q.check_figures(article("Suppose it costs ₹900.\n\nIt costs ₹800.", "x", title="Save 60% today"))
    assert [(i["field"], i["text"]) for i in result["issues"]] == [("title", "Save 60% today"), ("", "It costs ₹800.")]
    assert q.check_figures(article("It costs ₹800."))["status"] == "not_checked"


def test_copied_wording_is_flagged_unless_quoted():
    source = "Investors should always read the full prospectus carefully before they apply for shares in any issue."
    copied = f"First, think. {source} Then decide."
    result = q.check_copying(article(copied, source))
    assert [i["text"] for i in result["issues"]] == [source] and result["issues"][0]["source_url"] == "https://s1.com"
    for fine in (f"The guide says “{source}” to everyone.", f"> {source}", "Read the full prospectus before you apply."):
        assert q.check_copying(article(fine, source))["status"] == "passed"
    mine = SimpleNamespace(title="Old post", content_markdown=copied)
    assert q.check_copying(article(copied, "x"), [mine])["issues"][0]["source_title"] == "Your article: Old post"


BAD_FIGURE = "A full kit costs $87 in most shops."


@pytest.fixture
def flawed(monkeypatch):
    """The writer adds a figure no source has. Returns a function that sets the fixer's answer."""
    draft = fakes._article(None)
    draft["sections"][1]["body_markdown"] += f"\n\n- {BAD_FIGURE}\n- Compare two shops."
    monkeypatch.setitem(fakes.SCRIPT, prompts.BLOG_WRITER, lambda _: draft)

    def answer(replacement: str):
        def edit(prompt: str) -> dict:
            found = re.search(rf"^(\d+)\. {re.escape(BAD_FIGURE)}$", prompt, re.M)
            return {"edits": [{"passage": int(found[1]), "replacement": replacement}, {"passage": 99, "replacement": "x"}]}

        monkeypatch.setitem(fakes.SCRIPT, prompts.QUALITY_FIXER, edit)

    return answer


def load(client, workflow) -> dict:
    return client.get(f"{API}/blogs/{workflow['article_id']}").json()


def test_workflow_fixes_an_unsourced_figure_before_approval(admin, gemini, start, flawed):
    flawed("A full kit has a price [worth comparing](https://invented.example/x).")
    workflow = wait_for(admin, start(), "awaiting_approval")
    done = load(admin, workflow)
    assert "- A full kit has a price worth comparing.\n- Compare two shops." in done["content_markdown"]
    assert done["quality"]["status"] == "passed" and done["quality"]["last_fix"]["changed"] == 1
    assert not done["fact_check_stale"] and done["status"] == "pending_approval"
    assert gemini.count(prompts.QUALITY_FIXER) == 1
    assert "quality_check" in workflow["steps"]


def test_unhelpful_fix_is_undone_and_left_to_the_reviewer(admin, gemini, start, flawed):
    flawed("A full kit costs $88 in most shops.")
    workflow = wait_for(admin, start(), "awaiting_approval")
    done = load(admin, workflow)
    assert BAD_FIGURE in done["content_markdown"] and "$88" not in done["content_markdown"]
    assert done["quality"]["problems"] == 1 and not done["quality"]["last_fix"]["kept"]
    assert gemini.count(prompts.QUALITY_FIXER) == 1, "a round that did not help is not repeated"

    # The person's edit is checked at once, without AI.
    url, calls = f"{API}/blogs/{done['id']}", len(gemini.calls)
    edited = admin.put(url, json={"content_markdown": done["content_markdown"].replace("$87", "$40")}).json()
    assert "$40" in edited["quality"]["checks"][0]["issues"][0]["note"] and len(gemini.calls) == calls
    admin.put(url, json={"content_markdown": done["content_markdown"]}).raise_for_status()

    # Regenerating a part never triggers automatic edits. The button does.
    admin.post(f"{API}/workflows/{workflow['id']}/decision", json={"action": "regenerate", "sections": ["title"]}).raise_for_status()
    wait_for(admin, workflow["id"], "awaiting_approval")
    assert gemini.count(prompts.QUALITY_FIXER) == 1
    flawed("")
    fixed = admin.post(f"{url}/quality/fix").json()
    assert BAD_FIGURE not in fixed["content_markdown"] and "\n- \n" not in fixed["content_markdown"]
    assert fixed["quality"]["status"] == "passed"


def test_unavailable_ai_does_not_stop_the_workflow(admin, gemini, start, flawed):
    flawed("unused")
    real = gemini.generate
    gemini.generate = lambda r: (_ for _ in ()).throw(QuotaExhausted("quota")) if r.system == prompts.QUALITY_FIXER else real(r)
    workflow = wait_for(admin, start(), "awaiting_approval")
    assert load(admin, workflow)["quality"]["problems"] == 1
    assert any("Left for you to review" in log["message"] for log in workflow["logs"])


def test_fixes_can_be_turned_off_and_old_articles_checked(admin, gemini, start, flawed):
    flawed("unused")
    admin.put(f"{API}/settings", json={"max_quality_fixes": 0}).raise_for_status()
    done = load(admin, wait_for(admin, start(), "awaiting_approval"))
    assert done["quality"]["problems"] == 1 and gemini.count(prompts.QUALITY_FIXER) == 0
    with session_scope() as db:
        db.get(BlogArticle, uuid.UUID(done["id"])).quality = {}
    assert admin.get(f"{API}/blogs/{done['id']}").json()["quality"] == {}
    assert admin.post(f"{API}/blogs/{done['id']}/quality").json()["quality"]["problems"] == 1


def test_edits_keep_markdown_structure():
    from app.services.quality_fixer import _shape

    assert _shape("## Old heading", "New\nheading") == "## New heading"
    assert _shape("## Old heading", "") is None
    assert _shape("| a | 75 |", "| a | many |") == "| a | many |"
    assert _shape("| a | 75 |", "") is None
    assert _shape("Up [5%](https://a.com).", "Up a little.") is None, "a citation must not be lost"
    assert _shape("Up [5%](https://a.com).", "") == ""


def test_reader_questions_are_checked_against_the_article(admin, gemini, start, monkeypatch):
    workflow_id = start()
    with session_scope() as db:
        db.get(BlogTopic, uuid.UUID(admin.get(f"{API}/workflows/{workflow_id}").json()["topic_id"])).questions = list("ABCD")
    rows = [
        {"question": 1, "verdict": "answered", "quote": "Water use fell by 40 percent.", "fact_ids": ["F1", "F99"], "note": ""},
        {"question": 2, "verdict": "answered", "quote": "words that are not there", "fact_ids": [], "note": ""},
        {"question": 3, "verdict": "missing", "quote": "", "fact_ids": ["F2"], "note": "No price."},
    ]
    done = load(admin, wait_for(admin, workflow_id, "awaiting_approval"))
    monkeypatch.setitem(fakes.SCRIPT, prompts.QUESTION_COVERAGE, lambda _: {"answers": rows})
    url = f"{API}/blogs/{done['id']}"
    items = admin.post(f"{url}/quality/questions").json()["quality"]["questions"]["items"]
    assert [i["verdict"] for i in items] == ["answered", "needs_review", "missing", "needs_review"]
    assert items[0]["facts"] == ["F1"] and items[2]["facts"] == ["F2"]

    # An edit keeps the result but marks it as out of date, without a new AI request.
    calls = len(gemini.calls)
    edited = admin.put(url, json={"content_markdown": done["content_markdown"] + "\nMore."}).json()
    assert edited["questions_stale"] and len(edited["quality"]["questions"]["items"]) == 4
    assert len(gemini.calls) == calls


def test_questions_run_once_per_text_and_fall_back_to_the_title(admin, gemini, start):
    workflow_id = start()
    done = load(admin, wait_for(admin, workflow_id, "awaiting_approval"))
    assert not done["questions_stale"] and gemini.count(prompts.QUESTION_COVERAGE) == 1
    admin.post(f"{API}/workflows/{workflow_id}/decision", json={"action": "regenerate", "sections": ["seo_title"]}).raise_for_status()
    wait_for(admin, workflow_id, "awaiting_approval")
    assert gemini.count(prompts.QUESTION_COVERAGE) == 1, "the text did not change"
    with session_scope() as db:
        db.get(BlogTopic, uuid.UUID(done["topic_id"])).questions = []
    report = admin.post(f"{API}/blogs/{done['id']}/quality/questions").json()["quality"]["questions"]
    assert report["from_title"] and len(report["items"]) == 1


def test_questions_are_skipped_when_ai_is_unavailable(admin, gemini, start):
    real = gemini.generate
    gemini.generate = lambda r: (_ for _ in ()).throw(QuotaExhausted("quota")) if r.system == prompts.QUESTION_COVERAGE else real(r)
    workflow = wait_for(admin, start(), "awaiting_approval")
    assert "questions" not in load(admin, workflow)["quality"]
    assert any(log["message"].startswith("Skipped:") for log in workflow["logs"])


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({"supported": 199, "needs_review": 1, "common_knowledge": 9}, {"score": 99, "supported": 199, "total": 200}),
        ({"unsupported": 2}, {"score": 0, "supported": 0, "total": 2}),
        ({"common_knowledge": 3}, None),
        (None, None),
    ],
)
def test_faithfulness(counts, expected):
    report = {"counts": counts} if counts else {}
    assert article_service.faithfulness(SimpleNamespace(fact_check=report)) == expected
