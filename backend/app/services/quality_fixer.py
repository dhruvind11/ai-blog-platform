"""One round of "Fix with AI": small edits to the passages that failed a check.

The model only sees and returns those passages, so nothing else in the article can
change. The article is then checked again, and a round that does not help is undone.
"""

import re

from sqlalchemy.orm import Session

from app.agents import fact_checker_agent, quality_fixer_agent
from app.core.text import clip, links, resolve_links, sentences, split_sections
from app.models import BlogArticle
from app.services import article_service, quality_service

LIMITS = {"title": 300, "seo_title": 70, "meta_description": 165}
MAX_PASSAGES = 25
_EMPTY_ITEM = re.compile(r"^[ \t]*(?:[-*+]|\d+\.|>)[ \t]*\n", re.M)
_SEO_FIELDS = {
    "seo_title_length": "seo_title",
    "keyword_title": "seo_title",
    "meta_length": "meta_description",
}
_SEO_TEXT = {"keyword_intro", "keyword_headings", "no_stuffing", "paragraphs"}


def fix(db: Session, article: BlogArticle) -> dict:
    """Returns {changed, kept, message}. The caller commits."""
    before = _measure(db, article)
    passages = problems(article)
    if not passages:
        return _finish(article, 0, True, "Nothing here can be fixed with a small edit.")
    snapshot = {f: getattr(article, f) for f in (*LIMITS, "content_markdown", "word_count", "fact_check", "seo", "quality")}
    context = article_service.facts_for(article)
    replacements = quality_fixer_agent.run(
        passages=[(text, " ".join(notes)) for (_, text), notes in passages.items()],
        facts=context.facts,
        keyword=article.primary_keyword,
        language=article.language,
    )
    changed = _apply(article, list(passages), replacements, context.references)
    if not changed:
        return _finish(article, 0, True, "The AI suggested no usable change.")
    after = _measure(db, article)
    if after >= before:
        for field, value in snapshot.items():
            setattr(article, field, value)
        db.flush()
        return _finish(article, 0, False, "The suggested edits did not improve the article, so they were undone.")
    left = sum(after)
    edits = f"{changed} {'edit' if changed == 1 else 'edits'} made. "
    return _finish(article, changed, True, edits + (f"{left} still to review." if left else "No problems left."))


def _finish(article: BlogArticle, changed: int, kept: bool, message: str) -> dict:
    outcome = {"changed": changed, "kept": kept, "message": message}
    article.quality = {**article.quality, "last_fix": outcome}
    return outcome


def _measure(db: Session, article: BlogArticle) -> tuple[int, int]:
    """(accuracy problems, SEO problems). Accuracy counts first: better SEO never excuses a new error."""
    # Verdicts carry over, so only new or changed sentences cost a request.
    facts = article_service.fact_check(db, article)
    article_service.refresh_checks(db, article)
    failing = {c["id"] for c in article.seo["review"]["checks"] if not c["passed"]}
    return article.quality["problems"] + facts["problems"], len(failing & (_SEO_TEXT | set(_SEO_FIELDS)))


def problems(article: BlogArticle) -> dict[tuple[str, str], list[str]]:
    """{(field, exact passage): what is wrong}. The field is "" for the article body."""
    found: dict[tuple[str, str], list[str]] = {}

    def add(field: str, text: str, note: str) -> None:
        found.setdefault((field, text), []).append(note)

    for check in article.quality.get("checks", []):
        for issue in check["issues"]:
            advice = (
                "Use the figure from the facts, or say it without a figure."
                if check["id"] == "figures"
                else "Say it in your own words and sentence structure."
            )
            add(issue["field"], issue["text"], f"{issue['note']}. {advice}")
    for row in article.fact_check.get("claims", []):
        if row["verdict"] in fact_checker_agent.PROBLEMS:
            add("", row["sentence"], f"Fact check: {row['verdict']}. {row['note']}")
    _seo_problems(article, add)
    return dict(list(found.items())[:MAX_PASSAGES])


def _seo_problems(article: BlogArticle, add) -> None:
    keyword = article.primary_keyword
    failing = {c["id"]: c["detail"] for c in article.seo.get("review", {}).get("checks", []) if not c["passed"]}
    for check, field in _SEO_FIELDS.items():
        if check in failing and getattr(article, field):
            add(field, getattr(article, field), f"This is the {quality_service.META_FIELDS[field]}. {failing[check]}")
    body = sentences(article.content_markdown)
    prose = [s.text for s in body if not s.text.startswith(("#", "|"))]
    if keyword and "keyword_intro" in failing:
        intro = sentences(split_sections(article.content_markdown)[0].body)
        if intro:
            add("", intro[0].text, f"Mention “{keyword}” naturally here.")
    if keyword and "keyword_headings" in failing:
        heading = next((s.text for s in body if s.text.startswith("## ")), None)
        if heading:
            add("", heading, f"Relate this heading to “{keyword}”.")
    if keyword and "no_stuffing" in failing:
        for text in [t for t in prose if keyword.lower() in t.lower()][1::2][:8]:
            add("", text, f"Say this without the phrase “{keyword}”, which is repeated too often.")
    if "paragraphs" in failing:
        for block in re.split(r"\n\s*\n", article.content_markdown):
            if len(block.split()) > 150 and not re.match(r"\s*(?:[-*+>|#]|\d+\.|```|~~~)", block):
                add("", block.strip(), "Split this into shorter paragraphs with a blank line between them. Keep the wording.")


def _apply(
    article: BlogArticle, targets: list[tuple[str, str]], replacements: dict[int, str], references: dict[str, str]
) -> int:
    content = article.content_markdown
    # Links already in the article stay valid. Any other URL the model adds is removed.
    allowed = references | {url: url for _, url in links(content)}
    changed = 0
    # Shortest first: a long paragraph may contain a sentence that is edited too.
    for index in sorted(replacements, key=lambda i: len(targets[i][1])):
        field, original = targets[index]
        new = replacements[index].strip()
        if field:
            new = clip(" ".join(new.split()), LIMITS[field])
            if new and new != original:
                setattr(article, field, new)
                changed += 1
            continue
        new = _shape(original, resolve_links(new, allowed))
        if new is None or new == original or original not in content:
            continue
        if not new and f"{original} " in content:
            original += " "
        content = content.replace(original, new, 1)
        changed += 1
    article_service.set_content(article, _EMPTY_ITEM.sub("", content))
    return changed


def _shape(original: str, new: str) -> str | None:
    """Keeps the Markdown structure of the original. None means the edit is unusable."""
    if heading := re.match(r"#+\s+", original):
        text = " ".join(new.lstrip("# ").split())
        return heading[0] + text if text else None
    if original.startswith("|"):
        new = " ".join(new.split())
        return new if new.count("|") == original.count("|") else None
    if new and not {url for _, url in links(original)} <= {url for _, url in links(new)}:
        return None  # it lost a citation
    if len(original.split()) <= 150:
        new = " ".join(new.split())
    return None if re.match(r"#+\s", new) else new
