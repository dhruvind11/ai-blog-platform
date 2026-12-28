"""Article operations shared by the workflow graph and the REST API."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import blog_writer_agent, fact_checker_agent, question_coverage_agent, seo_agent
from app.agents.blog_writer_agent import Brief, ResearchContext, research_context
from app.core.errors import NotFound, Unprocessable
from app.core.text import (
    claim_sentences,
    clip,
    content_hash,
    replace_section,
    slugify,
    split_sections,
    word_count,
)
from app.models import BlogArticle, BlogResearch, BlogTopic, PlatformContent
from app.models.enums import ArticleStatus, PublicationStatus
from app.services import quality_service, seo_service, settings_service
from app.services.llm.provider_manager import last_model


def get(db: Session, article_id: uuid.UUID) -> BlogArticle:
    article = db.get(BlogArticle, article_id)
    if not article:
        raise NotFound("Article not found")
    return article


def facts_for(article: BlogArticle) -> ResearchContext:
    if not article.research:
        return ResearchContext([], {})
    return research_context(article.research.facts, article.research.sources)


def set_content(article: BlogArticle, content: str) -> None:
    article.content_markdown = content
    article.word_count = word_count(content)


def article_hash(article: BlogArticle) -> str:
    return content_hash(article.title, article.content_markdown)


def outline(article: BlogArticle) -> list[str]:
    return [s.heading for s in split_sections(article.content_markdown) if s.heading]


def write(
    db: Session, topic: BlogTopic, research: BlogResearch, config: dict, article: BlogArticle | None
) -> BlogArticle:
    """Writes the first draft. Passing `article` overwrites it, so a retried node
    does not leave duplicates behind."""
    brief = Brief(
        topic=topic.title,
        audience=config["target_audience"],
        tone=config["tone"],
        language=config["language"],
        category=config["category"],
        primary_keyword=config["primary_keyword"],
        secondary_keywords=config["secondary_keywords"],
        target_words=config["target_words"],
        questions=topic.questions,
    )
    title, content = blog_writer_agent.write(brief, research_context(research.facts, research.sources))
    if article is None:
        article = BlogArticle(created_by=topic.created_by)
        db.add(article)
    article.topic_id = topic.id
    article.research_id = research.id
    article.title = clip(title, 300)
    article.category = brief.category
    article.target_audience = brief.audience
    article.tone = brief.tone
    article.language = brief.language
    article.target_words = brief.target_words
    article.primary_keyword = brief.primary_keyword
    article.secondary_keywords = brief.secondary_keywords
    used = last_model.get()
    article.written_by = used.model if used else ""
    article.seo, article.fact_check, article.quality = {}, {}, {}
    article.status = ArticleStatus.draft
    set_content(article, content)
    db.flush()
    db.refresh(article, ["research"])
    return article


def optimise_seo(
    db: Session,
    article: BlogArticle,
    feedback: list[str] | None = None,
    only: str | None = None,
    use_cache: bool = True,
) -> list[str]:
    """Generates metadata and audits the article. Returns unresolved metadata problems.

    `only` limits the update to one field, for selective regeneration.
    """
    cfg = settings_service.get_config(db)
    pages = [p.model_dump(mode="json") for p in cfg.site_pages[:30]]
    meta = seo_agent.run(
        title=article.title,
        introduction=split_sections(article.content_markdown)[0].body,
        outline=outline(article),
        primary_keyword=article.primary_keyword,
        secondary_keywords=article.secondary_keywords,
        language=article.language,
        site_pages=pages,
        feedback=feedback or [],
        use_cache=use_cache,
    )
    if only in (None, "seo_title"):
        article.seo_title = clip(meta.seo_title, 70)
    if only in (None, "meta_description"):
        article.meta_description = clip(meta.meta_description, 165)
    if only is None:
        article.slug = unique_slug(db, slugify(meta.slug or article.title), article.id)
        article.primary_keyword = article.primary_keyword or clip(meta.focus_keyword, 200)
        article.secondary_keywords = article.secondary_keywords or meta.secondary_keywords[:8]
        article.seo = {
            "focus_keyword": meta.focus_keyword,
            "suggested_keywords": meta.secondary_keywords,
            "internal_links": [
                {"title": pages[i.page - 1]["title"], "url": pages[i.page - 1]["url"],
                 "anchor_text": i.anchor_text, "reason": i.reason}
                for i in meta.internal_links
                if 1 <= i.page <= len(pages)
            ],
            "suggested_faqs": meta.suggested_faqs,
            "missing_elements": meta.missing_elements,
            "featured_image_alt": clip(meta.featured_image_alt, 200),
        }
    return seo_service.metadata_problems(refresh_checks(db, article))


def refresh_checks(db: Session, article: BlogArticle) -> dict:
    """Runs the free checks again. Returns the SEO review; the rest is in `article.quality`."""
    review = seo_service.audit(article)
    # The reader questions come from the AI, so they are kept until someone checks again.
    kept = {key: value for key, value in (article.quality or {}).items() if key == "questions"}
    article.quality = quality_service.review(db, article) | kept
    article.seo = {**article.seo, "review": review}
    return review


def unique_slug(db: Session, slug: str, article_id: uuid.UUID) -> str:
    taken = set(
        db.scalars(
            select(BlogArticle.slug).where(BlogArticle.slug.like(f"{slug}%"), BlogArticle.id != article_id)
        )
    )
    candidate, number = slug, 2
    while candidate in taken:
        candidate, number = f"{slug}-{number}", number + 1
    return candidate


def fact_check(db: Session, article: BlogArticle, use_cache: bool = True) -> dict:
    """Checks claim-like sentences only, carrying over verdicts for unchanged ones."""
    context = facts_for(article)
    sentences = claim_sentences(article.content_markdown, everything=article.language.lower() != "english")
    facts_hash = content_hash(*context.facts)
    previous = article.fact_check or {}
    known = {}
    if use_cache and previous.get("facts_hash") == facts_hash:
        known = {row["sentence"]: row for row in previous.get("claims", [])}
    fresh = [s for s in sentences if s not in known]
    outdated = article.research.outdated if article.research else []
    if fresh:
        known |= {r["sentence"]: r for r in fact_checker_agent.check(fresh, context.facts, outdated, use_cache)}
    claims = [known[s] for s in sentences]

    counts: dict[str, int] = {}
    for row in claims:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    problems = sum(counts.get(v, 0) for v in fact_checker_agent.PROBLEMS)
    status = "failed" if problems else "needs_review" if counts.get("needs_review") else "passed"
    article.fact_check = {
        "status": status,
        "counts": counts,
        "claims": claims,
        "problems": problems,
        "facts_hash": facts_hash,
        "content_hash": article_hash(article),
        "note": "Claims are compared with the saved research, not with the live web.",
    }
    db.flush()
    return article.fact_check


def correct_facts(db: Session, article: BlogArticle) -> int:
    """Rewrites or removes flagged sentences. Returns how many changed."""
    flagged = [
        row for row in article.fact_check.get("claims", []) if row["verdict"] in fact_checker_agent.PROBLEMS
    ]
    if not flagged:
        return 0
    context = facts_for(article)
    content = article.content_markdown
    changed = 0
    for original, replacement in fact_checker_agent.correct(flagged, context.facts).items():
        if original in content and replacement != original:
            # A removed sentence takes its trailing space with it.
            target = original if replacement or f"{original} " not in content else f"{original} "
            content = content.replace(target, replacement, 1)
            changed += 1
    set_content(article, content)
    db.flush()
    return changed


def regenerate(db: Session, article: BlogArticle, target: str, instructions: str = "") -> None:
    """Regenerates exactly one part: title, seo_title, meta_description or a section key."""
    if target == "title":
        article.title = clip(
            blog_writer_agent.rewrite_title(
                title=article.title,
                outline=outline(article),
                keyword=article.primary_keyword,
                language=article.language,
                instructions=instructions,
            ),
            300,
        )
    elif target in ("seo_title", "meta_description"):
        optimise_seo(db, article, feedback=[instructions] if instructions else [], only=target, use_cache=False)
    else:
        section = next((s for s in split_sections(article.content_markdown) if s.key == target), None)
        if section is None:
            raise Unprocessable(f"Unknown section '{target}'")
        body = blog_writer_agent.rewrite_section(
            title=article.title,
            outline=outline(article),
            section=section,
            instructions=instructions,
            tone=article.tone,
            language=article.language,
            research=facts_for(article),
        )
        set_content(article, replace_section(article.content_markdown, target, body))
    refresh_checks(db, article)
    db.flush()


def faithfulness(article: BlogArticle) -> dict | None:
    """Share of checkable claims that the research supports. General knowledge does not count."""
    counts = (article.fact_check or {}).get("counts", {})
    total = sum(n for verdict, n in counts.items() if verdict != "common_knowledge")
    if not total:
        return None
    supported = counts.get("supported", 0)
    # Rounded down, so 100 always means every claim.
    return {"score": 100 * supported // total, "supported": supported, "total": total}


def check_questions(db: Session, article: BlogArticle, use_cache: bool = True) -> dict:
    """Asks the AI which reader questions the article answers. Costs one request."""
    topic = db.get(BlogTopic, article.topic_id) if article.topic_id else None
    questions = topic.questions[:8] if topic else []
    rows = question_coverage_agent.run(
        # A topic typed in by hand has no questions, but its title is what readers came for.
        questions=questions or [topic.title if topic else article.title],
        title=article.title,
        content=article.content_markdown,
        facts=facts_for(article).facts,
        use_cache=use_cache,
    )
    report = {"items": rows, "from_title": not questions, "content_hash": article_hash(article)}
    article.quality = {**(article.quality or {}), "questions": report}
    db.flush()
    return report


def are_questions_stale(article: BlogArticle) -> bool:
    report = (article.quality or {}).get("questions")
    return bool(report) and report["content_hash"] != article_hash(article)


def is_fact_check_stale(article: BlogArticle) -> bool:
    return bool(article.fact_check) and article.fact_check.get("content_hash") != article_hash(article)


def website_url(db: Session, article_id: uuid.UUID) -> str | None:
    """The live URL on your own site, once someone has recorded it."""
    return db.scalar(
        select(PlatformContent.published_url).where(
            PlatformContent.article_id == article_id,
            PlatformContent.platform.has(is_primary=True),
            PlatformContent.publication_status == PublicationStatus.published,
        )
    )


def paginate(db: Session, query, page: int, size: int) -> dict:
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    items = db.scalars(query.offset((page - 1) * size).limit(size)).unique().all()
    return {"items": items, "total": total, "page": page, "size": size}
