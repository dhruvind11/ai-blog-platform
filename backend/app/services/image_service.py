import io
import uuid
import warnings
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents import image_prompt_agent
from app.core.config import get_settings
from app.core.errors import NotFound, Unprocessable
from app.core.text import clip
from app.models import BlogArticle, ImagePrompt, ImageUpload
from app.services import article_service

FORMATS = {"JPEG": ("image/jpeg", ".jpg"), "PNG": ("image/png", ".png"), "WEBP": ("image/webp", ".webp")}
MIN_SIDE, MAX_SIDE = 200, 8000


def generate_prompts(
    db: Session, article: BlogArticle, in_article: int = 2, use_cache: bool = True
) -> list[ImagePrompt]:
    """Replaces prompts that have no upload. Prompts already in use are kept."""
    plan = image_prompt_agent.run(
        title=article.title,
        summary=article.meta_description,
        outline=article_service.outline(article),
        in_article=in_article,
        use_cache=use_cache,
    )
    in_use = select(ImageUpload.prompt_id).where(ImageUpload.prompt_id.is_not(None))
    db.execute(
        delete(ImagePrompt).where(ImagePrompt.article_id == article.id, ImagePrompt.id.not_in(in_use))
    )
    ideas = [("featured", plan.featured)] + [("in_article", idea) for idea in plan.in_article[:in_article]]
    created = []
    for kind, idea in ideas:
        width, height = image_prompt_agent.DIMENSIONS[idea.aspect_ratio]
        prompt = ImagePrompt(
            article_id=article.id,
            kind=kind,
            prompt=idea.prompt,
            placement="Top of article" if kind == "featured" else clip(idea.placement, 300),
            visual_style=clip(idea.visual_style, 200),
            aspect_ratio=idea.aspect_ratio,
            width=width,
            height=height,
            alt_text=clip(idea.alt_text, 300),
        )
        db.add(prompt)
        created.append(prompt)
    db.flush()
    return created


def prompts_for(db: Session, article_id: uuid.UUID) -> list[ImagePrompt]:
    return list(
        db.scalars(
            select(ImagePrompt)
            .where(ImagePrompt.article_id == article_id)
            .order_by(ImagePrompt.kind, ImagePrompt.created_at)
        )
    )


def get_prompt(db: Session, prompt_id: uuid.UUID) -> ImagePrompt:
    prompt = db.get(ImagePrompt, prompt_id)
    if not prompt:
        raise NotFound("Image prompt not found")
    return prompt


def get_upload(db: Session, image_id: uuid.UUID) -> ImageUpload:
    upload = db.get(ImageUpload, image_id)
    if not upload:
        raise NotFound("Image not found")
    return upload


def inspect(data: bytes) -> tuple[str, str, int, int]:
    """Returns (mime, extension, width, height) read from the file, not its name."""
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise Unprocessable(f"Images must be {get_settings().max_upload_mb} MB or smaller.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=list(FORMATS)) as image:
                image.verify()
                mime, extension = FORMATS[image.format]
                width, height = image.size
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise Unprocessable("Upload a valid JPG, PNG or WebP image.") from exc
    if min(width, height) < MIN_SIDE or max(width, height) > MAX_SIDE:
        raise Unprocessable(f"Each side must be {MIN_SIDE} to {MAX_SIDE} pixels. This image is {width} x {height}.")
    return mime, extension, width, height


def save_upload(db: Session, prompt: ImagePrompt, filename: str, data: bytes) -> ImageUpload:
    """Stores a new image and replaces any earlier upload for the prompt."""
    mime, extension, width, height = inspect(data)
    notes = []
    if width < prompt.width or height < prompt.height:
        notes.append(f"Smaller than the suggested {prompt.width} x {prompt.height}.")
    if abs(width / height - prompt.width / prompt.height) > 0.1:
        notes.append(f"Aspect ratio differs from the suggested {prompt.aspect_ratio}.")

    old = list(prompt.uploads)
    storage_name = f"{uuid.uuid4().hex}{extension}"
    path = path_for(storage_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    upload = ImageUpload(
        article_id=prompt.article_id,
        prompt_id=prompt.id,
        storage_name=storage_name,
        original_name=Path(filename or "image").name[:255],
        mime_type=mime,
        size_bytes=len(data),
        width=width,
        height=height,
        warnings=notes,
    )
    db.add(upload)
    for previous in old:
        db.delete(previous)
    db.commit()
    for previous in old:
        path_for(previous.storage_name).unlink(missing_ok=True)
    return upload


def delete_upload(db: Session, upload: ImageUpload) -> None:
    db.delete(upload)
    db.commit()
    path_for(upload.storage_name).unlink(missing_ok=True)


def path_for(storage_name: str) -> Path:
    return get_settings().storage_dir / "images" / storage_name
