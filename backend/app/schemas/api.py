"""Request and response models for the REST API."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StringConstraints

from app.models.enums import BacklinkStatus, LinkAttribute, PublicationStatus, Role, TopicStatus

T = TypeVar("T")
# Validated as an HTTP URL but kept exactly as typed.
Url = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000), AfterValidator(lambda v: (HttpUrl(v), v)[1])]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Keywords = Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]], Field(max_length=20)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(Out, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int


# --- Auth and users ---


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    full_name: Text200 = ""


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(Out):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime


class AuthStatusOut(BaseModel):
    registration_open: bool


class UserCreate(RegisterIn):
    role: Role = Role.editor


class UserUpdate(BaseModel):
    full_name: Text200 | None = None
    role: Role | None = None
    is_active: bool | None = None


class ProfileIn(BaseModel):
    full_name: Text200


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


class Preferences(Out):
    theme: Literal["light", "dark", "system"] = "system"
    default_tone: str = Field(default="Clear and practical", max_length=100)
    default_audience: str = Field(default="", max_length=300)
    default_language: str = Field(default="English", min_length=2, max_length=50)


class AuditOut(Out):
    id: uuid.UUID
    user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: str
    detail: dict
    created_at: datetime


# --- Topics and research ---


class DiscoverIn(BaseModel):
    niche: str = Field(min_length=2, max_length=200)
    audience: str = Field(default="", max_length=300)
    language: str = Field(default="English", max_length=50)
    count: int = Field(default=6, ge=1, le=12)


class TopicFields(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    summary: str = Field(default="", max_length=3000)
    category: str = Field(default="", max_length=100)
    target_audience: str = Field(default="", max_length=300)
    search_intent: str = Field(default="", max_length=50)
    primary_keyword: Text200 = ""
    secondary_keywords: Keywords = []


class TopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=300)
    summary: str | None = Field(default=None, max_length=3000)
    category: str | None = Field(default=None, max_length=100)
    target_audience: str | None = Field(default=None, max_length=300)
    search_intent: str | None = Field(default=None, max_length=50)
    primary_keyword: Text200 | None = None
    secondary_keywords: Keywords | None = None
    status: TopicStatus | None = None


class TopicOut(Out):
    id: uuid.UUID
    title: str
    summary: str
    category: str
    target_audience: str
    search_intent: str
    primary_keyword: str
    secondary_keywords: list[str]
    questions: list[str]
    source_urls: list[dict]
    status: TopicStatus
    created_at: datetime
    research_status: str | None = None
    article_id: uuid.UUID | None = None


class ResearchIn(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    topic_id: uuid.UUID | None = None
    source_urls: list[Url] = Field(default=[], max_length=10)
    use_cache: bool = True


class RefreshIn(BaseModel):
    source_urls: list[Url] = Field(default=[], max_length=10)


class SourceOut(Out):
    id: uuid.UUID
    url: str
    title: str
    publisher: str
    published_on: date | None
    retrieved_at: datetime
    credibility: str
    credibility_reason: str


class ResearchSummary(Out):
    id: uuid.UUID
    topic_id: uuid.UUID | None
    query: str
    status: str
    summary: str
    error: str
    retrieved_at: datetime | None
    expires_at: datetime | None
    created_at: datetime


class ResearchOut(ResearchSummary):
    facts: list[dict]
    assumptions: list[str]
    conflicts: list[str]
    outdated: list[str]
    sources: list[SourceOut]
    from_cache: bool = False


# --- Articles and workflows ---


class GenerateIn(BaseModel):
    topic_id: uuid.UUID
    tone: str = Field(default="Clear and practical", min_length=2, max_length=100)
    language: str = Field(default="English", min_length=2, max_length=50)
    target_words: int = Field(default=1200, ge=400, le=3000)
    target_audience: str = Field(default="", max_length=300)
    category: str = Field(default="", max_length=100)
    primary_keyword: Text200 = ""
    secondary_keywords: Keywords = []
    source_urls: list[Url] = Field(default=[], max_length=10)


class ArticleSummary(Out):
    id: uuid.UUID
    title: str
    category: str
    status: str
    word_count: int
    primary_keyword: str
    created_at: datetime
    updated_at: datetime


class SectionOut(Out):
    key: str
    heading: str


class ArticleOut(ArticleSummary):
    topic_id: uuid.UUID | None
    research_id: uuid.UUID | None
    content_markdown: str
    target_audience: str
    tone: str
    language: str
    target_words: int
    secondary_keywords: list[str]
    seo_title: str
    meta_description: str
    slug: str
    written_by: str
    seo: dict
    fact_check: dict
    fact_check_stale: bool
    quality: dict
    questions_stale: bool
    faithfulness: dict | None
    sections: list[SectionOut]
    workflow_id: uuid.UUID | None
    website_url: str | None


class ArticleUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=300)
    content_markdown: str | None = Field(default=None, min_length=1, max_length=200_000)
    category: str | None = Field(default=None, max_length=100)
    primary_keyword: Text200 | None = None
    secondary_keywords: Keywords | None = None
    seo_title: Text200 | None = None
    meta_description: str | None = Field(default=None, max_length=400)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=200)


class RegenerateIn(BaseModel):
    target: str = Field(pattern=r"^(title|seo_title|meta_description|introduction|section-\d{1,3})$")
    instructions: str = Field(default="", max_length=1000)


SectionKey = Annotated[str, StringConstraints(pattern=r"^(title|seo_title|meta_description|introduction|section-\d{1,3})$")]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class DecisionIn(BaseModel):
    action: Literal["approve", "reject", "regenerate"]
    notes: str = Field(default="", max_length=2000)
    instructions: str = Field(default="", max_length=1000)
    sections: list[SectionKey] = Field(default=[], max_length=20)
    platform_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)


class RetryIn(BaseModel):
    source_urls: list[Url] = Field(default=[], max_length=10)


class LogOut(Out):
    id: uuid.UUID
    node: str
    status: str
    message: str
    duration_ms: int | None
    created_at: datetime


class ApprovalOut(Out):
    id: uuid.UUID
    stage: str
    decision: str
    notes: str
    created_at: datetime


class WorkflowOut(Out):
    id: uuid.UUID
    topic_id: uuid.UUID | None
    article_id: uuid.UUID | None
    status: str
    current_node: str
    config: dict
    error: str
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    topic_title: str = ""


class WorkflowDetail(WorkflowOut):
    steps: list[str]
    logs: list[LogOut]
    approvals: list[ApprovalOut]


# --- Platforms ---


class PlatformOut(Out):
    id: uuid.UUID
    slug: str
    name: str
    url: str
    category: str
    content_format: str
    min_words: int
    max_words: int
    structure: str
    audience: str
    link_guidance: str
    publishing_instructions: list[str]
    compliance_warnings: list[str]
    is_primary: bool
    is_enabled: bool


class PlatformUpdate(BaseModel):
    url: str | None = Field(default=None, max_length=300)
    category: str | None = Field(default=None, max_length=50)
    min_words: int | None = Field(default=None, ge=20, le=10000)
    max_words: int | None = Field(default=None, ge=50, le=10000)
    structure: str | None = Field(default=None, max_length=2000)
    audience: str | None = Field(default=None, max_length=300)
    link_guidance: str | None = Field(default=None, max_length=1000)
    publishing_instructions: list[str] | None = Field(default=None, max_length=20)
    compliance_warnings: list[str] | None = Field(default=None, max_length=20)
    is_enabled: bool | None = None


class PlatformGenerateIn(BaseModel):
    article_id: uuid.UUID
    instructions: str = Field(default="", max_length=1000)


class PlatformContentOut(Out):
    id: uuid.UUID
    article_id: uuid.UUID
    platform: PlatformOut
    title: str
    subtitle: str
    body_markdown: str
    tags: list[str]
    extras: dict
    warnings: list[str]
    skip_reason: str
    generation_status: str
    publication_status: str
    published_url: str | None
    published_at: datetime | None
    notes: str
    updated_at: datetime
    article_title: str = ""


class PlatformContentUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    subtitle: str | None = Field(default=None, max_length=400)
    body_markdown: str | None = Field(default=None, max_length=200_000)
    tags: list[Tag] | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=5000)


class PublicationIn(BaseModel):
    status: PublicationStatus
    published_url: Url | None = None
    published_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=5000)


# --- Backlinks ---


class BacklinkSuggestIn(BaseModel):
    article_id: uuid.UUID


class VerificationOut(Out):
    id: uuid.UUID
    method: str
    result: str
    http_status: int | None
    link_attribute: str
    raw_rel: str
    anchor_text: str
    detail: str
    created_at: datetime


class BacklinkOut(Out):
    id: uuid.UUID
    article_id: uuid.UUID
    article_title: str = ""
    platform_id: uuid.UUID
    platform_name: str = ""
    target_website: str
    destination_url: str | None
    anchor_text: str
    link_context: str
    placement: str
    purpose: str
    risk_flags: list[str]
    publication_url: str | None
    published_at: datetime | None
    status: str
    verification_status: str
    last_checked_at: datetime | None
    link_attribute: str
    detected_anchor: str
    notes: str
    created_at: datetime


class BacklinkDetail(BacklinkOut):
    verifications: list[VerificationOut]


class BacklinkUpdate(BaseModel):
    anchor_text: str | None = Field(default=None, min_length=1, max_length=300)
    destination_url: Url | None = None
    link_context: str | None = Field(default=None, max_length=2000)
    placement: str | None = Field(default=None, max_length=300)
    purpose: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=5000)
    status: BacklinkStatus | None = None


class RecordPublicationIn(BaseModel):
    publication_url: Url
    destination_url: Url | None = None
    published_at: datetime | None = None


class VerifyIn(BaseModel):
    """Leave `manual_result` empty for an automatic check."""

    manual_result: Literal["detected", "not_found"] | None = None
    link_attribute: LinkAttribute = LinkAttribute.unknown
    anchor_text: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=1000)


# --- Images and exports ---


class ImagePromptsIn(BaseModel):
    article_id: uuid.UUID
    in_article: int = Field(default=2, ge=0, le=5)


class ImageOut(Out):
    id: uuid.UUID
    article_id: uuid.UUID
    prompt_id: uuid.UUID | None
    original_name: str
    mime_type: str
    size_bytes: int
    width: int
    height: int
    warnings: list[str]
    status: str
    created_at: datetime


class ImagePromptOut(Out):
    id: uuid.UUID
    article_id: uuid.UUID
    kind: str
    prompt: str
    placement: str
    visual_style: str
    aspect_ratio: str
    width: int
    height: int
    alt_text: str
    uploads: list[ImageOut]


class ImagePromptUpdate(BaseModel):
    prompt: str | None = Field(default=None, min_length=5, max_length=3000)
    alt_text: str | None = Field(default=None, max_length=300)


class ImageStatusIn(BaseModel):
    status: Literal["pending", "approved", "rejected"]


class ExportOut(Out):
    id: uuid.UUID
    article_id: uuid.UUID
    filename: str
    size_bytes: int
    manifest: dict[str, Any]
    created_at: datetime
