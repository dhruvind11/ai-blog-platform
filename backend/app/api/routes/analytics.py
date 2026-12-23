from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, Db
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("")
def overview(_: CurrentUser, db: Db) -> dict:
    return analytics_service.overview(db)


@router.get("/backlinks")
def backlinks(_: CurrentUser, db: Db) -> dict:
    return analytics_service.backlinks(db)


@router.get("/platforms")
def platforms(_: CurrentUser, db: Db) -> list[dict]:
    return analytics_service.platforms(db)


@router.get("/llm-usage")
def llm_usage(_: CurrentUser, db: Db, days: Annotated[int, Query(ge=1, le=365)] = 30) -> dict:
    return analytics_service.llm_usage(db, days)
