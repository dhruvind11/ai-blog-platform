"""Conditional routing. Every loop is bounded by a counter in execution_metadata."""

from langgraph.graph import END

from app.database.session import session_scope
from app.graph.state import BlogState
from app.services import settings_service

MAX_SEO_ATTEMPTS = 2


def after_research(state: BlogState) -> str:
    return "blog_writing" if state["research_data"].get("cached") else "research_validation"


def after_validation(state: BlogState) -> str:
    # The validation node raises once attempts run out, so this cannot loop forever.
    return "blog_writing" if state["research_data"]["sufficient"] else "research"


def after_seo(state: BlogState) -> str:
    attempts = state["execution_metadata"].get("seo_attempts", 0)
    if state["seo_metadata"]["problems"] and attempts < MAX_SEO_ATTEMPTS:
        return "seo_optimization"
    return "fact_checking"


def after_fact_check(state: BlogState) -> str:
    if state["fact_check_results"]["problems"]:
        with session_scope() as db:
            limit = settings_service.get_config(db).max_fact_corrections
        if state["execution_metadata"].get("fact_corrections", 0) < limit:
            return "fact_correction"
    # Remaining flags are shown to the reviewer.
    return "quality_check"


def after_quality_check(state: BlogState) -> str:
    result = state["quality_results"]
    # Once a person has reviewed the article, only they decide on further edits.
    if result["problems"] and not result.get("stuck") and not state.get("decision"):
        with session_scope() as db:
            limit = settings_service.get_config(db).max_quality_fixes
        if state["execution_metadata"].get("quality_fixes", 0) < limit:
            return "quality_fix"
    return "reader_questions"


def after_approval(state: BlogState) -> str:
    return {"approve": "platform_selection", "regenerate": "selective_regeneration"}.get(
        state["approval_status"], END
    )


def after_final_review(state: BlogState) -> str:
    return {"approve": "package_generation", "regenerate": "platform_adaptation"}.get(
        state["approval_status"], END
    )
