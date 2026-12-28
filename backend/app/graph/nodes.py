"""Workflow nodes. Each opens its own transaction and returns a partial state."""

import time
import uuid
from collections import Counter
from collections.abc import Callable
from functools import wraps

from langgraph.errors import GraphInterrupt
from langgraph.types import interrupt
from sqlalchemy import select

from app.core.errors import AppError, LLMUnavailable, UsageLimitReached
from app.database.session import session_scope
from app.graph.state import BlogState
from app.models import BlogExecutionLog, BlogTopic, BlogWorkflow, PublishingPlatform
from app.models.enums import (
    ArticleStatus,
    GenerationStatus,
    ImageStatus,
    PublicationStatus,
    TopicStatus,
    WorkflowStatus,
)
from app.services import (
    article_service,
    backlink_service,
    export_service,
    image_service,
    platform_service,
    quality_fixer,
    research_service,
    settings_service,
)
from app.services.llm.provider_manager import last_model


class WorkflowCancelled(Exception):
    pass


def _log(workflow_id: str, node: str, status: str, message: str = "", started: float | None = None) -> None:
    with session_scope() as db:
        db.add(
            BlogExecutionLog(
                workflow_id=uuid.UUID(workflow_id),
                node=node,
                status=status,
                message=message[:2000],
                duration_ms=int((time.monotonic() - started) * 1000) if started else None,
            )
        )


def _check_cancelled(workflow_id: str, node: str | None = None) -> None:
    with session_scope() as db:
        workflow = db.get(BlogWorkflow, uuid.UUID(workflow_id))
        if workflow is None or workflow.status == WorkflowStatus.cancelled:
            raise WorkflowCancelled
        if node:
            workflow.current_node = node


def tracked(fn: Callable[[BlogState], dict]) -> Callable[[BlogState], dict]:
    """Adds cancellation checks, progress tracking and execution logs to a node."""

    @wraps(fn)
    def wrapper(state: BlogState) -> dict:
        workflow_id, name = state["workflow_id"], fn.__name__
        _check_cancelled(workflow_id, name)
        started = time.monotonic()
        try:
            update = fn(state)
        except GraphInterrupt:
            _log(workflow_id, name, "waiting", "Waiting for a person")
            raise
        except WorkflowCancelled:
            raise
        except Exception as exc:
            message = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"
            _log(workflow_id, name, "failed", message, started)
            raise
        _log(workflow_id, name, "completed", update.pop("_message", ""), started)
        return update

    return wrapper


def _config(db, state: BlogState) -> dict:
    return db.get(BlogWorkflow, uuid.UUID(state["workflow_id"])).config


def _article(db, state: BlogState):
    return article_service.get(db, uuid.UUID(state["article_content"]["article_id"]))


def _article_ref(article) -> dict:
    return {
        "article_id": str(article.id),
        "title": article.title,
        "word_count": article.word_count,
        "content_hash": article_service.article_hash(article),
    }


def _bump(state: BlogState, key: str) -> dict:
    meta = dict(state.get("execution_metadata", {}))
    meta[key] = meta.get(key, 0) + 1
    return meta


@tracked
def topic_discovery(state: BlogState) -> dict:
    """Loads the topic a person selected. Discovery itself ran earlier, so no LLM call."""
    with session_scope() as db:
        topic = db.get(BlogTopic, uuid.UUID(state["topic_id"]))
        if topic is None:
            raise AppError("The topic was deleted.")
        config = _config(db, state)
        topic.status = TopicStatus.selected
        supplied = config.get("source_urls", [])
        found = [s["url"] for s in topic.source_urls if s.get("url")]
        return {
            "topic": topic.title,
            "category": config["category"],
            "target_audience": config["target_audience"],
            "primary_keywords": [config["primary_keyword"]],
            "secondary_keywords": config["secondary_keywords"],
            "source_references": list(dict.fromkeys([*supplied, *found])),
            "workflow_status": WorkflowStatus.running,
            "execution_metadata": {},
        }


@tracked
def research(state: BlogState) -> dict:
    meta = _bump(state, "research_attempts")
    attempt = meta["research_attempts"]
    with session_scope() as db:
        workflow = db.get(BlogWorkflow, uuid.UUID(state["workflow_id"]))
        supplied = workflow.config.get("source_urls", [])
        # Hand-picked sources must be read, so they bypass the cache.
        if attempt == 1 and not supplied and (cached := research_service.find_cached(db, state["topic"])):
            return {
                "research_data": {
                    "research_id": str(cached.id),
                    "facts": len(cached.facts),
                    "sources": len(cached.sources),
                    "cached": True,
                    "sufficient": True,
                },
                "execution_metadata": meta,
                "_message": f"Reused cached research ({len(cached.facts)} facts)",
            }
        existing = state.get("research_data", {}).get("research_id")
        if existing:
            record = research_service.get(db, uuid.UUID(existing))
        else:
            record = research_service.create(
                db, state["topic"], uuid.UUID(state["topic_id"]), workflow.created_by
            )
        count = research_service.collect_sources(
            db, record, state.get("source_references", []), broad=attempt > 1
        )
        return {
            "research_data": {"research_id": str(record.id), "sources": count, "cached": False},
            "execution_metadata": meta,
            "_message": f"Collected {count} sources (attempt {attempt})",
        }


@tracked
def research_validation(state: BlogState) -> dict:
    with session_scope() as db:
        record = research_service.get(db, uuid.UUID(state["research_data"]["research_id"]))
        ok = research_service.validate(db, record)
        limit = settings_service.get_config(db).max_research_attempts
        reason = record.error
        data = {
            **state["research_data"],
            "facts": len(record.facts),
            "sources": len(record.sources),
            "sufficient": ok,
        }
    if not ok and state["execution_metadata"]["research_attempts"] >= limit:
        # Raised after the commit, so the partial research stays visible.
        raise AppError(f"Not enough reliable research. {reason} Add source URLs and retry.")
    return {"research_data": data, "_message": f"{data['facts']} verified facts from {data['sources']} sources"}


@tracked
def blog_writing(state: BlogState) -> dict:
    with session_scope() as db:
        workflow = db.get(BlogWorkflow, uuid.UUID(state["workflow_id"]))
        topic = db.get(BlogTopic, uuid.UUID(state["topic_id"]))
        record = research_service.get(db, uuid.UUID(state["research_data"]["research_id"]))
        existing = article_service.get(db, workflow.article_id) if workflow.article_id else None
        article = article_service.write(db, topic, record, workflow.config, existing)
        workflow.article_id = article.id
        message = f"Drafted {article.word_count} words with {article.written_by}"
        used = last_model.get()
        if used and used.model != used.preferred:
            message += f", because {used.preferred} was unavailable"
        return {"article_content": _article_ref(article), "_message": message}


@tracked
def seo_optimization(state: BlogState) -> dict:
    meta = _bump(state, "seo_attempts")
    with session_scope() as db:
        article = _article(db, state)
        feedback = state.get("seo_metadata", {}).get("problems", [])
        problems = article_service.optimise_seo(db, article, feedback)
        score = article.seo["review"]["score"]
    return {
        "seo_metadata": {"score": score, "problems": problems},
        "execution_metadata": meta,
        "_message": f"SEO review score {score}/100",
    }


@tracked
def fact_checking(state: BlogState) -> dict:
    with session_scope() as db:
        article = _article(db, state)
        report = article_service.fact_check(db, article)
        article_service.refresh_checks(db, article)
        return {
            "fact_check_results": {"status": report["status"], "problems": report["problems"]},
            "article_content": _article_ref(article),
            "_message": f"{len(report['claims'])} claims checked, {report['problems']} flagged",
        }


@tracked
def fact_correction(state: BlogState) -> dict:
    with session_scope() as db:
        changed = article_service.correct_facts(db, _article(db, state))
    return {
        "execution_metadata": _bump(state, "fact_corrections"),
        "_message": f"Corrected {changed} sentences",
    }


@tracked
def quality_check(state: BlogState) -> dict:
    with session_scope() as db:
        article = _article(db, state)
        last_fix = article.quality.get("last_fix")
        article_service.refresh_checks(db, article)
        if last_fix:
            article.quality = {**article.quality, "last_fix": last_fix}
        problems = article.quality["problems"]
        return {
            "quality_results": {**state.get("quality_results", {}), "problems": problems},
            "article_content": _article_ref(article),
            "_message": f"{problems} to review" if problems else "No figure or copying problems found",
        }


@tracked
def quality_fix(state: BlogState) -> dict:
    """An optional improvement, so an unavailable AI leaves the problems to the reviewer."""
    try:
        with session_scope() as db:
            outcome = quality_fixer.fix(db, _article(db, state))
    except LLMUnavailable as exc:
        outcome = {"changed": 0, "message": f"Left for you to review: {exc.message}"}
    return {
        "execution_metadata": _bump(state, "quality_fixes"),
        "quality_results": {**state["quality_results"], "stuck": not outcome["changed"]},
        "_message": outcome["message"],
    }


@tracked
def reader_questions(state: BlogState) -> dict:
    """Information for the reviewer, so an unavailable AI does not stop the workflow."""
    try:
        with session_scope() as db:
            article = _article(db, state)
            report = (article.quality or {}).get("questions")
            if not report or article_service.are_questions_stale(article):
                report = article_service.check_questions(db, article)
    except LLMUnavailable as exc:
        return {"_message": f"Skipped: {exc.message}"}
    answered = sum(row["verdict"] == "answered" for row in report["items"])
    return {"_message": f"{answered} of {len(report['items'])} reader questions answered"}


@tracked
def human_approval(state: BlogState) -> dict:
    decision = interrupt({"stage": "human_approval", "article_id": state["article_content"]["article_id"]})
    with session_scope() as db:
        article = _article(db, state)
        if decision["action"] == "approve":
            article.status = ArticleStatus.approved
        elif decision["action"] == "reject":
            article.status = ArticleStatus.rejected
        else:
            article.status = ArticleStatus.draft
        return {
            "decision": decision,
            "approval_status": decision["action"],
            "workflow_status": WorkflowStatus.rejected if decision["action"] == "reject" else WorkflowStatus.running,
            "article_content": _article_ref(article),
            "_message": f"Decision: {decision['action']}",
        }


@tracked
def selective_regeneration(state: BlogState) -> dict:
    decision = state["decision"]
    for target in decision.get("sections", []):
        _check_cancelled(state["workflow_id"])
        with session_scope() as db:
            article_service.regenerate(db, _article(db, state), target, decision.get("instructions", ""))
    return {"_message": f"Regenerated: {', '.join(decision.get('sections', []))}"}


@tracked
def platform_selection(state: BlogState) -> dict:
    wanted = state["decision"].get("platform_ids")
    with session_scope() as db:
        query = select(PublishingPlatform).where(PublishingPlatform.is_enabled).order_by(PublishingPlatform.sort_order)
        platforms = [p for p in db.scalars(query) if wanted is None or str(p.id) in wanted or p.is_primary]
        return {
            "platform_content": {"selected": [str(p.id) for p in platforms], "force": [], "statuses": {}},
            "_message": f"Selected: {', '.join(p.name for p in platforms)}",
        }


@tracked
def platform_adaptation(state: BlogState) -> dict:
    """Each platform commits separately, so a retry skips finished ones."""
    selection = state["platform_content"]
    force = set(selection.get("force", []))
    instructions = state["decision"].get("instructions", "") if force else ""
    statuses, errors = dict(selection.get("statuses", {})), []
    for platform_id in selection.get("force") or selection["selected"]:
        _check_cancelled(state["workflow_id"])
        try:
            with session_scope() as db:
                article = _article(db, state)
                platform = platform_service.get_platform(db, uuid.UUID(platform_id))
                current = article_service.article_hash(article)
                done = next(
                    (c for c in platform_service.for_article(db, article.id) if c.platform_id == platform.id), None
                )
                finished = done and (
                    done.publication_status == PublicationStatus.published
                    or (
                        platform_id not in force
                        and done.generation_status != GenerationStatus.failed
                        and done.extras.get("source_hash") == current
                    )
                )
                if not finished:
                    done = platform_service.generate(db, article, platform, instructions)
                    done.extras = {**done.extras, "source_hash": current}
                statuses[platform.slug] = str(done.generation_status)
        except UsageLimitReached:
            raise
        except LLMUnavailable as exc:
            errors.append(exc.message)
            statuses[platform_id] = "failed"
    if errors and not any(s in ("generated", "approved", "skipped") for k, s in statuses.items() if k != "own_website"):
        raise LLMUnavailable(errors[0])
    return {
        "platform_content": {"selected": selection["selected"], "force": [], "statuses": statuses},
        "errors": errors,
        "_message": ", ".join(f"{n} {status}" for status, n in Counter(statuses.values()).items()),
    }


@tracked
def backlink_strategy(state: BlogState) -> dict:
    with session_scope() as db:
        created = backlink_service.suggest(db, _article(db, state))
        return {
            "backlink_suggestions": [str(b.id) for b in created],
            "_message": f"Suggested links: {len(created)}",
        }


@tracked
def image_prompt_generation(state: BlogState) -> dict:
    with session_scope() as db:
        article = _article(db, state)
        existing = image_service.prompts_for(db, article.id)
        prompts = existing or image_service.generate_prompts(db, article)
        return {
            "image_prompts": [str(p.id) for p in prompts],
            "_message": "Kept existing prompts" if existing else f"{len(prompts)} image prompts",
        }


@tracked
def final_review(state: BlogState) -> dict:
    decision = interrupt({"stage": "final_review", "article_id": state["article_content"]["article_id"]})
    update: dict = {
        "decision": decision,
        "approval_status": decision["action"],
        "_message": f"Decision: {decision['action']}",
    }
    if decision["action"] == "regenerate":
        update["platform_content"] = {**state["platform_content"], "force": decision.get("platform_ids") or []}
    elif decision["action"] == "reject":
        update["workflow_status"] = WorkflowStatus.rejected
        with session_scope() as db:
            _article(db, state).status = ArticleStatus.rejected
    else:
        with session_scope() as db:
            article = _article(db, state)
            for content in platform_service.for_article(db, article.id):
                if (
                    content.generation_status == GenerationStatus.generated
                    and content.publication_status == PublicationStatus.not_ready
                ):
                    platform_service.approve(db, content)
    return update


@tracked
def package_generation(state: BlogState) -> dict:
    """Prepares the package. Publishing stays manual and is tracked separately."""
    with session_scope() as db:
        workflow = db.get(BlogWorkflow, uuid.UUID(state["workflow_id"]))
        article = _article(db, state)
        export = export_service.create(db, article, workflow.created_by)
        uploads = [
            str(u.id)
            for p in image_service.prompts_for(db, article.id)
            for u in p.uploads
            if u.status == ImageStatus.approved
        ]
        return {
            "workflow_status": WorkflowStatus.ready_to_publish,
            "image_uploads": uploads,
            "execution_metadata": {**state.get("execution_metadata", {}), "export_id": str(export.id)},
            "_message": f"Package ready ({export.size_bytes // 1024} KB)",
        }
