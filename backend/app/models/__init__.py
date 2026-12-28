"""SQLAlchemy models: the 17 specified tables plus refresh_tokens, audit_logs,
content_exports and ai_providers."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, IdMixin, TimestampMixin
from app.models.enums import (
    ArticleStatus,
    BacklinkStatus,
    GenerationStatus,
    ImageStatus,
    LinkAttribute,
    PublicationStatus,
    ResearchStatus,
    Role,
    TopicStatus,
    VerificationResult,
    WorkflowStatus,
)

Json = dict[str, Any]


def _in(column: str, enum) -> CheckConstraint:
    values = ", ".join(f"'{v.value}'" for v in enum)
    return CheckConstraint(f"{column} IN ({values})", name=column)


def _fk(target: str, ondelete: str = "CASCADE", **kw):
    return mapped_column(ForeignKey(target, ondelete=ondelete), index=True, **kw)


def _jsonb(default):
    literal = "'[]'::jsonb" if default is list else "'{}'::jsonb"
    return mapped_column(JSONB, default=default, server_default=text(literal))


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (_in("role", Role),)

    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=Role.viewer)
    is_active: Mapped[bool] = mapped_column(default=True)
    settings: Mapped["UserSettings"] = relationship(cascade="all, delete-orphan", uselist=False)


class UserSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "user_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    theme: Mapped[str] = mapped_column(String(10), default="system")
    default_tone: Mapped[str] = mapped_column(String(100), default="Clear and practical")
    default_audience: Mapped[str] = mapped_column(String(300), default="")
    default_language: Mapped[str] = mapped_column(String(50), default="English")


class RefreshToken(IdMixin, Base):
    """Hashed, rotating refresh tokens. `family_id` links one login's rotations."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = _fk("users.id")
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    rotated_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AuditLog(IdMixin, Base):
    __tablename__ = "audit_logs"

    user_id: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(50), default="")
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[Json] = _jsonb(dict)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class BlogTopic(IdMixin, TimestampMixin, Base):
    __tablename__ = "blog_topics"
    __table_args__ = (_in("status", TopicStatus),)

    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    target_audience: Mapped[str] = mapped_column(String(300), default="")
    search_intent: Mapped[str] = mapped_column(String(50), default="")
    primary_keyword: Mapped[str] = mapped_column(String(200), default="")
    secondary_keywords: Mapped[list[str]] = _jsonb(list)
    questions: Mapped[list[str]] = _jsonb(list)
    source_urls: Mapped[list[Json]] = _jsonb(list)
    status: Mapped[str] = mapped_column(String(20), default=TopicStatus.suggested, index=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")


class BlogResearch(IdMixin, TimestampMixin, Base):
    """One row per research run: both the research library and the research cache."""

    __tablename__ = "blog_research"
    __table_args__ = (
        _in("status", ResearchStatus),
        Index("ix_blog_research_cache", "query_key", "status", "expires_at"),
    )

    topic_id: Mapped[uuid.UUID | None] = _fk("blog_topics.id", "SET NULL")
    query: Mapped[str] = mapped_column(String(500))
    query_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default=ResearchStatus.pending)
    summary: Mapped[str] = mapped_column(Text, default="")
    facts: Mapped[list[Json]] = _jsonb(list)
    assumptions: Mapped[list[str]] = _jsonb(list)
    conflicts: Mapped[list[str]] = _jsonb(list)
    outdated: Mapped[list[str]] = _jsonb(list)
    error: Mapped[str] = mapped_column(Text, default="")
    retrieved_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")
    sources: Mapped[list["SourceReference"]] = relationship(
        cascade="all, delete-orphan", order_by="SourceReference.position"
    )


class SourceReference(IdMixin, TimestampMixin, Base):
    __tablename__ = "source_references"
    __table_args__ = (UniqueConstraint("research_id", "url"),)

    research_id: Mapped[uuid.UUID] = _fk("blog_research.id")
    position: Mapped[int] = mapped_column(default=0)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(500), default="")
    publisher: Mapped[str] = mapped_column(String(200), default="")
    published_on: Mapped[date | None]
    retrieved_at: Mapped[datetime]
    credibility: Mapped[str] = mapped_column(String(10), default="medium")
    credibility_reason: Mapped[str] = mapped_column(String(300), default="")
    extract: Mapped[str] = mapped_column(Text, default="")


class BlogArticle(IdMixin, TimestampMixin, Base):
    """`content_markdown` is the single source of truth for the article body."""

    __tablename__ = "blog_articles"
    __table_args__ = (_in("status", ArticleStatus),)

    topic_id: Mapped[uuid.UUID | None] = _fk("blog_topics.id", "SET NULL")
    research_id: Mapped[uuid.UUID | None] = _fk("blog_research.id", "SET NULL")
    title: Mapped[str] = mapped_column(String(300))
    content_markdown: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    target_audience: Mapped[str] = mapped_column(String(300), default="")
    tone: Mapped[str] = mapped_column(String(100), default="")
    language: Mapped[str] = mapped_column(String(50), default="English")
    target_words: Mapped[int] = mapped_column(default=1200)
    word_count: Mapped[int] = mapped_column(default=0)
    primary_keyword: Mapped[str] = mapped_column(String(200), default="")
    secondary_keywords: Mapped[list[str]] = _jsonb(list)
    seo_title: Mapped[str] = mapped_column(String(200), default="")
    meta_description: Mapped[str] = mapped_column(String(400), default="")
    slug: Mapped[str] = mapped_column(String(200), default="", index=True)
    # AI model that wrote the first draft. Empty for articles from before this was recorded.
    written_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    seo: Mapped[Json] = _jsonb(dict)
    fact_check: Mapped[Json] = _jsonb(dict)
    quality: Mapped[Json] = _jsonb(dict)
    status: Mapped[str] = mapped_column(String(20), default=ArticleStatus.draft, index=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")
    research: Mapped["BlogResearch | None"] = relationship()


class BlogWorkflow(IdMixin, TimestampMixin, Base):
    """`id` doubles as the LangGraph thread_id."""

    __tablename__ = "blog_workflows"
    __table_args__ = (_in("status", WorkflowStatus),)

    topic_id: Mapped[uuid.UUID | None] = _fk("blog_topics.id", "SET NULL")
    article_id: Mapped[uuid.UUID | None] = _fk("blog_articles.id", "SET NULL")
    status: Mapped[str] = mapped_column(String(30), default=WorkflowStatus.queued, index=True)
    current_node: Mapped[str] = mapped_column(String(50), default="")
    config: Mapped[Json] = _jsonb(dict)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")


class BlogApproval(IdMixin, TimestampMixin, Base):
    __tablename__ = "blog_approvals"

    workflow_id: Mapped[uuid.UUID] = _fk("blog_workflows.id")
    article_id: Mapped[uuid.UUID | None] = _fk("blog_articles.id", "SET NULL")
    stage: Mapped[str] = mapped_column(String(30))
    decision: Mapped[str] = mapped_column(String(30))
    notes: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")


class BlogExecutionLog(IdMixin, Base):
    __tablename__ = "blog_execution_logs"

    workflow_id: Mapped[uuid.UUID] = _fk("blog_workflows.id")
    node: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class BlogAutomationSettings(IdMixin, TimestampMixin, Base):
    """Single workspace-wide row, validated by schemas.settings.AutomationConfig."""

    __tablename__ = "blog_automation_settings"

    key: Mapped[str] = mapped_column(String(50), unique=True, default="default")
    config: Mapped[Json] = _jsonb(dict)
    updated_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")


class AIProvider(IdMixin, TimestampMixin, Base):
    """An AI service. `kind` is gemini, responses or chat (OpenAI-compatible)."""

    __tablename__ = "ai_providers"

    slug: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(20))
    # Empty for built-in providers, whose addresses are fixed in code.
    base_url: Mapped[str] = mapped_column(String(300), default="")
    light_model: Mapped[str] = mapped_column(String(100))
    heavy_model: Mapped[str] = mapped_column(String(100))
    encrypted_key: Mapped[str | None] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(4), default="")
    is_builtin: Mapped[bool] = mapped_column(default=False)


class LLMUsageLog(IdMixin, Base):
    """One row per attempt. Token and cost columns stay NULL when unreported."""

    __tablename__ = "llm_usage_logs"

    provider: Mapped[str] = mapped_column(String(30), index=True)
    model: Mapped[str] = mapped_column(String(100))
    agent: Mapped[str] = mapped_column(String(50), index=True)
    workflow_id: Mapped[uuid.UUID | None] = _fk("blog_workflows.id", "SET NULL")
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cached_tokens: Mapped[int | None]
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    latency_ms: Mapped[int] = mapped_column(default=0)
    retry_count: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(30), index=True)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class ImagePrompt(IdMixin, TimestampMixin, Base):
    __tablename__ = "image_prompts"

    article_id: Mapped[uuid.UUID] = _fk("blog_articles.id")
    kind: Mapped[str] = mapped_column(String(20), default="featured")
    prompt: Mapped[str] = mapped_column(Text)
    placement: Mapped[str] = mapped_column(String(300), default="")
    visual_style: Mapped[str] = mapped_column(String(200), default="")
    aspect_ratio: Mapped[str] = mapped_column(String(10), default="16:9")
    width: Mapped[int] = mapped_column(default=1200)
    height: Mapped[int] = mapped_column(default=675)
    alt_text: Mapped[str] = mapped_column(String(300), default="")
    uploads: Mapped[list["ImageUpload"]] = relationship(
        cascade="all, delete-orphan", order_by="ImageUpload.created_at.desc()"
    )


class ImageUpload(IdMixin, TimestampMixin, Base):
    __tablename__ = "image_uploads"
    __table_args__ = (_in("status", ImageStatus),)

    article_id: Mapped[uuid.UUID] = _fk("blog_articles.id")
    prompt_id: Mapped[uuid.UUID | None] = _fk("image_prompts.id")
    storage_name: Mapped[str] = mapped_column(String(100))
    original_name: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    warnings: Mapped[list[str]] = _jsonb(list)
    status: Mapped[str] = mapped_column(String(20), default=ImageStatus.pending)


class PublishingPlatform(IdMixin, TimestampMixin, Base):
    __tablename__ = "publishing_platforms"

    slug: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(50))
    content_format: Mapped[str] = mapped_column(String(30))
    min_words: Mapped[int]
    max_words: Mapped[int]
    structure: Mapped[str] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(String(300))
    link_guidance: Mapped[str] = mapped_column(Text)
    publishing_instructions: Mapped[list[str]] = _jsonb(list)
    compliance_warnings: Mapped[list[str]] = _jsonb(list)
    is_primary: Mapped[bool] = mapped_column(default=False)
    is_enabled: Mapped[bool] = mapped_column(default=True)
    sort_order: Mapped[int] = mapped_column(default=0)


class PlatformContent(IdMixin, TimestampMixin, Base):
    """Adapted content. For the primary website `body_markdown` stays empty and
    the article itself is used, so the body is never stored twice."""

    __tablename__ = "platform_content"
    __table_args__ = (
        UniqueConstraint("article_id", "platform_id"),
        _in("generation_status", GenerationStatus),
        _in("publication_status", PublicationStatus),
    )

    article_id: Mapped[uuid.UUID] = _fk("blog_articles.id")
    platform_id: Mapped[uuid.UUID] = _fk("publishing_platforms.id")
    title: Mapped[str] = mapped_column(String(300), default="")
    subtitle: Mapped[str] = mapped_column(String(400), default="")
    body_markdown: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[str]] = _jsonb(list)
    extras: Mapped[Json] = _jsonb(dict)
    warnings: Mapped[list[str]] = _jsonb(list)
    skip_reason: Mapped[str] = mapped_column(Text, default="")
    generation_status: Mapped[str] = mapped_column(String(20), default=GenerationStatus.pending, index=True)
    publication_status: Mapped[str] = mapped_column(
        String(20), default=PublicationStatus.not_ready, index=True
    )
    published_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None]
    notes: Mapped[str] = mapped_column(Text, default="")
    platform: Mapped["PublishingPlatform"] = relationship(lazy="joined")
    article: Mapped["BlogArticle"] = relationship()


class BacklinkRecord(IdMixin, TimestampMixin, Base):
    __tablename__ = "backlink_records"
    __table_args__ = (
        _in("status", BacklinkStatus),
        _in("verification_status", VerificationResult),
        _in("link_attribute", LinkAttribute),
    )

    article_id: Mapped[uuid.UUID] = _fk("blog_articles.id")
    platform_id: Mapped[uuid.UUID] = _fk("publishing_platforms.id")
    target_website: Mapped[str] = mapped_column(String(300), default="")
    # NULL until the article is live, when the link targets the article itself.
    destination_url: Mapped[str | None] = mapped_column(Text)
    anchor_text: Mapped[str] = mapped_column(String(300))
    link_context: Mapped[str] = mapped_column(Text, default="")
    placement: Mapped[str] = mapped_column(String(300), default="")
    purpose: Mapped[str] = mapped_column(String(300), default="")
    risk_flags: Mapped[list[str]] = _jsonb(list)
    publication_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(20), default=BacklinkStatus.suggested, index=True)
    verification_status: Mapped[str] = mapped_column(String(20), default=VerificationResult.unverified)
    last_checked_at: Mapped[datetime | None]
    link_attribute: Mapped[str] = mapped_column(String(20), default=LinkAttribute.unknown)
    detected_anchor: Mapped[str] = mapped_column(String(300), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    platform: Mapped["PublishingPlatform"] = relationship(lazy="joined")
    article: Mapped["BlogArticle"] = relationship()
    verifications: Mapped[list["BacklinkVerificationLog"]] = relationship(
        cascade="all, delete-orphan", order_by="BacklinkVerificationLog.created_at.desc()"
    )


class BacklinkVerificationLog(IdMixin, Base):
    __tablename__ = "backlink_verification_logs"

    backlink_id: Mapped[uuid.UUID] = _fk("backlink_records.id")
    method: Mapped[str] = mapped_column(String(10))
    result: Mapped[str] = mapped_column(String(20))
    http_status: Mapped[int | None]
    link_attribute: Mapped[str] = mapped_column(String(20), default=LinkAttribute.unknown)
    raw_rel: Mapped[str] = mapped_column(String(200), default="")
    anchor_text: Mapped[str] = mapped_column(String(300), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    checked_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class ContentExport(IdMixin, TimestampMixin, Base):
    __tablename__ = "content_exports"

    article_id: Mapped[uuid.UUID] = _fk("blog_articles.id")
    storage_name: Mapped[str] = mapped_column(String(100))
    filename: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int]
    manifest: Mapped[Json] = _jsonb(dict)
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", "SET NULL")
