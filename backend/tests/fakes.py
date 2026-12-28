"""A scripted provider that stands in for Gemini or Grok below the provider manager."""

import json
import re
from collections.abc import Callable

from app import prompts
from app.services.llm.base import ProviderRequest, ProviderResponse

PAGE_A = """<html><head><title>Drip irrigation report</title></head><body><article><h1>Drip irrigation report</h1>
<p>Drip irrigation delivers water slowly to the root zone of each plant through emitters placed along a tube.</p>
<p>The 2025 field survey found that drip irrigation reduced water use by 40 percent compared with sprinklers on test plots.</p>
<p>Growers with small plots in the survey replaced emitters every three years on average because mineral deposits blocked the openings over time.</p>
<p>Filters rated at 150 mesh prevented most blockages in the drip irrigation systems that the survey team inspected.</p>
</article></body></html>"""
PAGE_B = """<html><head><title>Garden water guide</title></head><body><article><h1>Garden water guide</h1>
<p>Home gardeners often lose water to evaporation when they run sprinklers in the middle of a hot summer day.</p>
<p>Watering before 9 am reduces evaporation and gives leaves time to dry, which lowers the chance of fungal disease.</p>
<p>A basic drip irrigation kit covers about 25 square metres of beds and needs a pressure regulator to work reliably.</p>
<p>Mulch spread 5 centimetres deep keeps soil moist for longer and works well together with drip irrigation lines.</p>
</article></body></html>"""

FACTS = [
    ("Drip irrigation cut water use by 40 percent on test plots.", 1, "drip irrigation reduced water use by 40 percent"),
    ("Emitters were replaced about every three years.", 1, "replaced emitters every three years on average"),
    ("150 mesh filters prevented most blockages.", 1, "Filters rated at 150 mesh prevented most blockages"),
    ("Watering before 9 am reduces evaporation.", 2, "Watering before 9 am reduces evaporation"),
    ("A basic kit covers about 25 square metres.", 2, "kit covers about 25 square metres of beds"),
    ("Drip systems last for a century.", 2, "drip systems last for a hundred years"),  # quote is not in the source
]
BAD_CLAIM = "Exactly 93 percent of gardeners regret buying sprinklers."


def _topics(_):
    return {
        "topics": [
            {
                "title": f"Drip irrigation for small gardens {i}",
                "summary": "Why it helps and how to start.",
                "category": "Gardening",
                "target_audience": "Home gardeners",
                "search_intent": "informational",
                "primary_keyword": "drip irrigation",
                "secondary_keywords": ["garden watering", "save water"],
                "questions": ["How much water does drip irrigation save?"],
                "source_indexes": [1, 99],
            }
            for i in range(1, 3)
        ]
    }


def _research(_):
    return {
        "summary": "Drip irrigation saves water.",
        "facts": [{"claim": c, "source": s, "quote": q, "time_sensitive": False} for c, s, q in FACTS],
        "assumptions": ["Savings vary by climate."],
        "conflicts": [],
        "outdated": [],
    }


def _article(_):
    filler = "Plan the layout on paper first, then walk the beds and mark where each plant sits. " * 6
    return {
        "title": "Drip Irrigation for Small Gardens",
        "introduction": f"Drip irrigation puts water where roots need it. {filler}",
        "sections": [
            {
                "heading": "How drip irrigation saves water",
                "body_markdown": f"In [a field survey](S1), water use fell by 40 percent. {BAD_CLAIM} {filler}",
            },
            {"heading": "Choosing a kit", "body_markdown": f"A kit covers about 25 square metres, says [this guide](S2). {filler}"},
            {"heading": "Keeping it running", "body_markdown": f"Read [more here](https://invented.example/page). {filler}"},
        ],
        "conclusion_heading": "Start small",
        "conclusion": "Begin with one bed and expand.",
        "faq_heading": "Questions",
        "faqs": [{"question": "When should I water?", "answer": "Water early in the morning, before 9 am."}],
    }


def _seo(_):
    return {
        "seo_title": "Drip Irrigation for Small Gardens: A Guide",
        "meta_description": "Learn how drip irrigation saves water in small gardens, how to choose a kit, and how to keep every emitter clear.",
        "slug": "drip-irrigation-small-gardens",
        "focus_keyword": "drip irrigation",
        "secondary_keywords": ["garden watering"],
        "internal_links": [{"page": 1, "anchor_text": "garden tools", "reason": "Related"}, {"page": 9, "anchor_text": "x", "reason": "x"}],
        "suggested_faqs": [],
        "missing_elements": [],
        "featured_image_alt": "Drip line watering lettuce",
    }


def _facts_check(prompt: str):
    sentences = re.findall(r"^(\d+)\. (.+)$", prompt.split("Sentences:\n")[1], flags=re.M)
    return {
        "verdicts": [
            {"sentence": int(n), "verdict": "unsupported", "fact_ids": [], "note": "No fact supports this."}
            if BAD_CLAIM in text
            else {"sentence": int(n), "verdict": "supported", "fact_ids": ["F1"], "note": ""}
            for n, text in sentences
        ]
    }


def _platform(prompt: str):
    name = re.search(r"Platform: (\w+)", prompt)[1]
    if name == "Hashnode":
        return _adapted(name) | {"suitable": False, "skip_reason": "Not a technical topic.", "body_markdown": ""}
    return _adapted(name)


def _adapted(name: str):
    unique = " ".join(f"{name.lower()}{i} idea{i}" for i in range(120))
    return {
        "suitable": True,
        "skip_reason": "",
        "title": f"{name} title",
        "subtitle": "Sub",
        "body_markdown": f"{unique}\n\nSee [the full guide](ARTICLE) or [fake](https://invented.example/).",
        "tags": ["#garden"],
        "meta_description": "Short",
        "image_suggestion": "A garden",
        "call_to_action": "Try it",
        "target_questions": ["How do I save water?"],
        "communities": [{"name": "r/gardening", "reason": "Relevant"}],
    }


def _backlinks(_):
    base = {"context": "In the intro", "placement": "Intro", "purpose": "Source", "spam_risk": "Low"}
    return {
        "suggestions": [
            base | {"platform": "medium", "target": 0, "anchor_text": "our small-garden guide"},
            base | {"platform": "blogger", "target": 1, "anchor_text": "drip irrigation"},
            base | {"platform": "nowhere", "target": 0, "anchor_text": "ignored"},
        ],
        "resource_opportunities": ["Offer the layout template to gardening clubs"],
    }


def _images(_):
    idea = {"prompt": "A drip line watering lettuce at dawn", "placement": "Choosing a kit", "visual_style": "photo", "aspect_ratio": "16:9", "alt_text": "Lettuce"}
    return {"featured": idea, "in_article": [idea, idea]}


def _questions(prompt: str):
    count = len(re.findall(r"^\d+\. ", prompt.split("Facts:\n")[0], flags=re.M))
    row = {"verdict": "answered", "quote": "water use fell by 40 percent", "fact_ids": ["F1", "F99"], "note": ""}
    return {"answers": [row | {"question": n} for n in range(1, count + 1)]}


SCRIPT: dict[str, Callable[[str], dict]] = {
    prompts.TOPIC_RESEARCH: _topics,
    prompts.RESEARCH_VALIDATION: _research,
    prompts.BLOG_WRITER: _article,
    prompts.SECTION_WRITER: lambda _: {"text": "A freshly rewritten part with [a source](S1)."},
    prompts.SEO: _seo,
    prompts.FACT_CHECKER: _facts_check,
    prompts.FACT_CORRECTION: lambda _: {"corrections": [{"sentence": 1, "replacement": ""}]},
    prompts.QUESTION_COVERAGE: _questions,
    prompts.QUALITY_FIXER: lambda _: {"edits": []},
    prompts.PLATFORM_ADAPTATION: _platform,
    prompts.BACKLINK_STRATEGY: _backlinks,
    prompts.IMAGE_PROMPT: _images,
}


class FakeProvider:
    def __init__(self, name: str = "gemini"):
        self.name = name
        self.calls: list[ProviderRequest] = []
        self.failures: list[Exception] = []  # raised in order before answering
        self.report_usage = True
        self.raw: list[ProviderResponse] = []  # returned in order before the script

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        self.calls.append(request)
        if self.failures:
            raise self.failures.pop(0)
        if self.raw:
            return self.raw.pop(0)
        handler = SCRIPT.get(request.system, lambda _: {"text": "A New Title"})
        text = json.dumps(handler(request.prompt))
        if not self.report_usage:
            return ProviderResponse(text)
        return ProviderResponse(text, input_tokens=100, output_tokens=50)

    def count(self, system: str) -> int:
        return sum(c.system == system for c in self.calls)
