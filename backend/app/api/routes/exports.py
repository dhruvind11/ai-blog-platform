import uuid

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, Db, Editor
from app.schemas.api import ExportOut
from app.services import article_service, export_service

router = APIRouter(prefix="/exports", tags=["exports"])


@router.get("/preview/{article_id}")
def preview(article_id: uuid.UUID, _: CurrentUser, db: Db) -> dict:
    """The package as JSON, for copying and single-file downloads."""
    return export_service.build(db, article_service.get(db, article_id))


@router.post("/{article_id}", status_code=201)
def create_export(article_id: uuid.UUID, user: Editor, db: Db) -> ExportOut:
    export = export_service.create(db, article_service.get(db, article_id), user.id)
    db.commit()
    return export


@router.get("/{export_id}")
def download_export(export_id: uuid.UUID, _: CurrentUser, db: Db) -> FileResponse:
    export = export_service.get(db, export_id)
    return FileResponse(
        export_service.path_for(export.storage_name), media_type="application/zip", filename=export.filename
    )
