"""Rule-based SEO review. Costs no tokens, so it can run on every edit."""

import re

from app.core.text import headings, links, normalise, plain_text, split_sections, word_count
from app.models import BlogArticle

# Problems the SEO agent can fix by regenerating metadata.
METADATA_CHECKS = {"seo_title_length", "meta_length", "slug", "keyword_title"}

DISCLAIMER = "This score reviews on-page basics. It does not predict or guarantee search rankings."


def audit(article: BlogArticle) -> dict:
    content = article.content_markdown
    text = normalise(plain_text(content))
    keyword = normalise(article.primary_keyword)
    words = word_count(content)
    sections = split_sections(content)
    levels = [level for level, _ in headings(content)]
    title_len, meta_len = len(article.seo_title), len(article.meta_description)
    density = 100 * text.count(keyword) * len(keyword.split()) / words if keyword and words else 0.0
    intro = normalise(sections[0].body)
    h2s = [normalise(s.heading) for s in sections[1:]]
    keyword_words = set(keyword.split())
    all_links = [url for _, url in links(content) if url.startswith("http")]
    long_paragraphs = [p for p in re.split(r"\n\s*\n", content) if len(p.split()) > 150]
    skipped_level = any(b - a > 1 for a, b in zip([1, *levels], levels, strict=False))

    checks = [
        _check("seo_title_length", "SEO title length", 10, 30 <= title_len <= 60,
               f"{title_len} characters. Aim for 30 to 60 so it is less likely to be cut off."),
        _check("keyword_title", "Keyword in SEO title", 12, bool(keyword) and _contains(article.seo_title, keyword_words),
               "The title should tell searchers it covers their query."),
        _check("meta_length", "Meta description length", 8, 110 <= meta_len <= 155,
               f"{meta_len} characters. Aim for 110 to 155."),
        _check("slug", "Readable URL slug", 6, bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", article.slug)) and len(article.slug) <= 80,
               "Use short, lowercase words joined by hyphens."),
        _check("keyword_intro", "Keyword in introduction", 10, bool(keyword) and _contains(intro, keyword_words),
               "Mention the subject early so readers know they are in the right place."),
        _check("keyword_headings", "Topic reflected in a heading", 6, any(keyword_words & set(h.split()) for h in h2s),
               "At least one H2 should relate to the main topic."),
        _check("no_stuffing", "No keyword stuffing", 10, density <= 2.5,
               f"Keyword density is {density:.1f}%. Above 2.5% usually reads as repetitive."),
        _check("structure", "Heading structure", 10, len(h2s) >= 3 and not skipped_level and 1 not in levels,
               "Use at least three H2s, do not skip levels, and keep the H1 for the title."),
        _check("length", "Length matches the brief", 8, words >= article.target_words * 0.7,
               f"{words} words against a target of {article.target_words}."),
        _check("paragraphs", "Readable paragraphs", 5, not long_paragraphs,
               f"{len(long_paragraphs)} paragraph(s) exceed 150 words."),
        _check("references", "External references", 10, bool(all_links),
               f"{len(all_links)} link(s) in the article. Cite sources for factual claims."),
        _check("alt_text", "Featured image alt text", 5, bool(article.seo.get("featured_image_alt")),
               "Describe the featured image for screen readers."),
    ]
    total = sum(c["weight"] for c in checks)
    earned = sum(c["weight"] for c in checks if c["passed"])
    return {"score": round(100 * earned / total), "checks": checks, "disclaimer": DISCLAIMER}


def _check(id_: str, label: str, weight: int, passed: bool, detail: str) -> dict:
    return {"id": id_, "label": label, "weight": weight, "passed": passed, "detail": detail}


def _contains(text: str, words: set[str]) -> bool:
    """All keyword words present, in any order and allowing for simple plurals."""
    lowered = normalise(text)
    return all(w.rstrip("s") in lowered for w in words)


def metadata_problems(review: dict) -> list[str]:
    return [
        f"{c['label']}: {c['detail']}"
        for c in review["checks"]
        if c["id"] in METADATA_CHECKS and not c["passed"]
    ]
