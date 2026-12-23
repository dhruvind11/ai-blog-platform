"""Builds downloadable content packages. Exporting never changes publication status."""

import io
import json
import uuid
import zipfile
from html import escape
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFound
from app.core.text import ARTICLE_URL, slugify, to_html
from app.models import BacklinkRecord, BlogArticle, ContentExport, PlatformContent
from app.models.enums import BacklinkStatus, GenerationStatus, ImageStatus
from app.services import article_service, image_service, platform_service

_INACTIVE_LINKS = (BacklinkStatus.skipped, BacklinkStatus.platform_rejected)


def website_package(db: Session, article: BlogArticle) -> dict:
    references = article.research.sources if article.research else []
    return {
        "title": article.title,
        "seo_title": article.seo_title,
        "meta_description": article.meta_description,
        "slug": article.slug,
        "primary_keyword": article.primary_keyword,
        "secondary_keywords": article.secondary_keywords,
        "markdown": article.content_markdown,
        "html": to_html(article.content_markdown),
        "internal_links": article.seo.get("internal_links", []),
        "external_references": [{"title": s.title, "url": s.url, "publisher": s.publisher} for s in references],
        "images": [
            {
                "kind": p.kind,
                "prompt": p.prompt,
                "alt_text": p.alt_text,
                "placement": p.placement,
                "dimensions": f"{p.width}x{p.height}",
            }
            for p in image_service.prompts_for(db, article.id)
        ],
    }


def platform_package(
    content: PlatformContent, article: BlogArticle, links: list[BacklinkRecord], article_url: str | None
) -> dict:
    body = platform_service.render_body(content, article, article_url)
    warnings = [*content.platform.compliance_warnings, *content.warnings]
    if ARTICLE_URL in body:
        warnings.append(f"Replace {ARTICLE_URL} with your article's live URL before publishing.")
    return {
        "platform": content.platform.name,
        "platform_slug": content.platform.slug,
        "platform_url": content.platform.url,
        "title": content.title,
        "subtitle": content.subtitle,
        "markdown": body,
        "html": to_html(body),
        "tags": content.tags,
        "image_instructions": content.extras.get("image_suggestion", ""),
        "details": content.extras,
        "links": [
            {"target_url": b.destination_url, "anchor_text": b.anchor_text, "placement": b.placement}
            for b in links
            if b.platform_id == content.platform_id and b.status not in _INACTIVE_LINKS
        ],
        "instructions": content.platform.publishing_instructions,
        "warnings": warnings,
        "publication_status": content.publication_status,
    }


def build(db: Session, article: BlogArticle) -> dict:
    """The whole package as data. The ZIP and the Publishing Studio both use this."""
    links = list(db.scalars(select(BacklinkRecord).where(BacklinkRecord.article_id == article.id)))
    article_url = article_service.website_url(db, article.id)
    return {
        "article_id": str(article.id),
        "website": website_package(db, article),
        "platforms": [
            platform_package(c, article, links, article_url)
            for c in platform_service.for_article(db, article.id)
            if not c.platform.is_primary
            and c.generation_status in (GenerationStatus.generated, GenerationStatus.approved)
        ],
    }


def create(db: Session, article: BlogArticle, user_id: uuid.UUID | None) -> ContentExport:
    package = build(db, article)
    data = _zip(db, article, package)
    storage_name = f"{uuid.uuid4().hex}.zip"
    path = path_for(storage_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    export = ContentExport(
        article_id=article.id,
        storage_name=storage_name,
        filename=f"{article.slug or slugify(article.title)}-package.zip",
        size_bytes=len(data),
        manifest={"platforms": [p["platform_slug"] for p in package["platforms"]]},
        created_by=user_id,
    )
    db.add(export)
    db.flush()
    return export


def get(db: Session, export_id: uuid.UUID) -> ContentExport:
    export = db.get(ContentExport, export_id)
    if not export or not path_for(export.storage_name).is_file():
        raise NotFound("Export not found")
    return export


def path_for(storage_name: str) -> Path:
    return get_settings().storage_dir / "exports" / storage_name


def _zip(db: Session, article: BlogArticle, package: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        site = package["website"]
        _write_set(archive, "website", site["title"], site)
        for item in package["platforms"]:
            _write_set(archive, f"platforms/{item['platform_slug']}", item["title"], item)
            archive.writestr(f"platforms/{item['platform_slug']}/README.txt", _readme(item))
        for prompt in image_service.prompts_for(db, article.id):
            for upload in prompt.uploads:
                path = image_service.path_for(upload.storage_name)
                if upload.status == ImageStatus.approved and path.is_file():
                    archive.write(path, f"images/{prompt.kind}-{path.name[:8]}{path.suffix}")
    return buffer.getvalue()


def _write_set(archive: zipfile.ZipFile, folder: str, title: str, item: dict) -> None:
    metadata = {k: v for k, v in item.items() if k not in ("markdown", "html")}
    archive.writestr(f"{folder}/content.md", f"# {title}\n\n{item['markdown']}")
    archive.writestr(
        f"{folder}/content.html",
        f'<!doctype html>\n<meta charset="utf-8">\n<title>{escape(title)}</title>\n'
        f"<h1>{escape(title)}</h1>\n{item['html']}",
    )
    archive.writestr(f"{folder}/metadata.json", json.dumps(metadata, indent=2, ensure_ascii=False))


def _readme(item: dict) -> str:
    lines = [f"Publishing on {item['platform']}", item["platform_url"], "", "Steps:"]
    lines += [f"{i}. {step}" for i, step in enumerate(item["instructions"], 1)]
    lines += ["", "Warnings:"] + [f"- {w}" for w in item["warnings"]]
    if item["links"]:
        lines += ["", "Suggested links:"]
        lines += [f"- \"{x['anchor_text']}\" -> {x['target_url'] or 'your article URL'}" for x in item["links"]]
    return "\n".join(lines) + "\n"
