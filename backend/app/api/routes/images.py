import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, Db, Editor
from app.core.config import get_settings
from app.core.errors import NotFound, Unprocessable
from app.schemas.api import ImageOut, ImagePromptOut, ImagePromptsIn, ImagePromptUpdate, ImageStatusIn
from app.services import article_service, image_service

router = APIRouter(prefix="/images", tags=["images"])


@router.post("/prompts/generate", status_code=201)
def generate_prompts(body: ImagePromptsIn, _: Editor, db: Db) -> list[ImagePromptOut]:
    article = article_service.get(db, body.article_id)
    image_service.generate_prompts(db, article, body.in_article, use_cache=False)
    db.commit()
    return image_service.prompts_for(db, article.id)


@router.get("/prompts")
def list_prompts(article_id: uuid.UUID, _: CurrentUser, db: Db) -> list[ImagePromptOut]:
    return image_service.prompts_for(db, article_id)


@router.put("/prompts/{prompt_id}")
def update_prompt(prompt_id: uuid.UUID, body: ImagePromptUpdate, _: Editor, db: Db) -> ImagePromptOut:
    prompt = image_service.get_prompt(db, prompt_id)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(prompt, key, value)
    db.commit()
    return prompt


@router.post("/upload", status_code=201)
def upload(
    _: Editor, db: Db, prompt_id: Annotated[uuid.UUID, Form()], file: Annotated[UploadFile, File()]
) -> ImageOut:
    """Uploading again for the same prompt replaces the image."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise Unprocessable(f"Images must be {get_settings().max_upload_mb} MB or smaller.")
    prompt = image_service.get_prompt(db, prompt_id)
    return image_service.save_upload(db, prompt, file.filename or "image", data)


@router.get("/{image_id}")
def get_image(image_id: uuid.UUID, _: CurrentUser, db: Db) -> ImageOut:
    return image_service.get_upload(db, image_id)


@router.get("/{image_id}/file")
def download_image(image_id: uuid.UUID, _: CurrentUser, db: Db) -> FileResponse:
    image = image_service.get_upload(db, image_id)
    path = image_service.path_for(image.storage_name)
    if not path.is_file():
        raise NotFound("The image file is missing.")
    return FileResponse(path, media_type=image.mime_type, filename=image.original_name)


@router.patch("/{image_id}")
def set_status(image_id: uuid.UUID, body: ImageStatusIn, _: Editor, db: Db) -> ImageOut:
    image = image_service.get_upload(db, image_id)
    image.status = body.status
    db.commit()
    return image


@router.delete("/{image_id}", status_code=204)
def delete_image(image_id: uuid.UUID, _: Editor, db: Db) -> None:
    image_service.delete_upload(db, image_service.get_upload(db, image_id))
