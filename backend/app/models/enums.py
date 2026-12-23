from enum import StrEnum


class Role(StrEnum):
    admin = "admin"
    editor = "editor"
    viewer = "viewer"


class TopicStatus(StrEnum):
    suggested = "suggested"
    selected = "selected"
    archived = "archived"


class ResearchStatus(StrEnum):
    pending = "pending"
    running = "running"
    validated = "validated"
    insufficient = "insufficient"
    failed = "failed"


class ArticleStatus(StrEnum):
    draft = "draft"
    pending_approval = "pending_approval"
    approved = "approved"
    rejected = "rejected"


class WorkflowStatus(StrEnum):
    queued = "queued"
    running = "running"
    awaiting_approval = "awaiting_approval"
    awaiting_final_review = "awaiting_final_review"
    ready_to_publish = "ready_to_publish"
    completed = "completed"
    rejected = "rejected"
    failed = "failed"
    cancelled = "cancelled"


class GenerationStatus(StrEnum):
    pending = "pending"
    generated = "generated"
    approved = "approved"
    skipped = "skipped"
    failed = "failed"


class PublicationStatus(StrEnum):
    not_ready = "not_ready"
    ready_to_publish = "ready_to_publish"
    published = "published"
    rejected = "rejected"
    skipped = "skipped"


class BacklinkStatus(StrEnum):
    suggested = "suggested"
    approved = "approved"
    ready_to_publish = "ready_to_publish"
    published = "published"
    link_detected = "link_detected"
    link_not_found = "link_not_found"
    removed = "removed"
    platform_rejected = "platform_rejected"
    skipped = "skipped"


class VerificationResult(StrEnum):
    unverified = "unverified"
    detected = "detected"
    not_found = "not_found"
    inaccessible = "inaccessible"


class LinkAttribute(StrEnum):
    """`ordinary` means no restrictive rel value was seen, not a promise of equity."""

    ordinary = "ordinary"
    nofollow = "nofollow"
    ugc = "ugc"
    sponsored = "sponsored"
    unknown = "unknown"


class ImageStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
