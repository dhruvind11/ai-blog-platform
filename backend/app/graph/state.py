"""Typed workflow state.

LangGraph checkpoints the whole state after every step, so it carries ids, hashes
and counts. Article text, research and platform copy stay in their own tables.
That keeps checkpoints small and means edits made while a workflow waits for
approval are always picked up on resume.
"""

from typing import Any, TypedDict


class ExecutionMetadata(TypedDict, total=False):
    research_attempts: int
    seo_attempts: int
    fact_corrections: int
    quality_fixes: int
    export_id: str


class BlogState(TypedDict, total=False):
    workflow_id: str
    topic_id: str
    topic: str
    category: str
    target_audience: str
    primary_keywords: list[str]
    secondary_keywords: list[str]
    research_data: dict[str, Any]  # research_id, facts, sources, cached, sufficient
    source_references: list[str]  # URLs supplied by a person or found by discovery
    article_content: dict[str, Any]  # article_id, title, word_count, content_hash
    seo_metadata: dict[str, Any]  # score, problems
    fact_check_results: dict[str, Any]  # status, problems
    quality_results: dict[str, Any]  # problems, stuck
    platform_content: dict[str, Any]  # selected platform ids and their statuses
    backlink_suggestions: list[str]  # backlink_records ids
    image_prompts: list[str]  # image_prompts ids
    image_uploads: list[str]  # approved image ids included in the package
    workflow_status: str
    approval_status: str
    decision: dict[str, Any]  # latest human decision
    errors: list[str]
    execution_metadata: ExecutionMetadata
