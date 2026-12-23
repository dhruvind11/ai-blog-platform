import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import Db
from app.api.routes import (
    analytics,
    auth,
    backlinks,
    blogs,
    exports,
    images,
    platforms,
    research,
    settings,
    topics,
    users,
    workflows,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import rate_limit_middleware
from app.graph.checkpointer import close_checkpointer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if get_settings().task_backend == "thread":
        from app.services.workflow_service import fail_orphans

        fail_orphans()
    yield
    close_checkpointer()


def _error(status: int, code: str, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, **extra}}, status_code=status)


def create_app() -> FastAPI:
    cfg = get_settings()
    production = cfg.environment == "production"
    app = FastAPI(
        title="AI Blog Platform",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if production else "/api/docs",
        redoc_url=None,
        openapi_url=None if production else "/api/openapi.json",
    )
    app.middleware("http")(rate_limit_middleware)
    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.exception_handler(AppError)
    async def on_app_error(_: Request, exc: AppError):
        return _error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(_: Request, exc: RequestValidationError):
        # Submitted values are left out, because they can include passwords.
        fields = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
        first = fields[0] if fields else {"field": "", "message": "Invalid request"}
        message = f"{first['field']}: {first['message']}" if first["field"] else first["message"]
        return _error(422, "validation_error", message, fields=fields)

    @app.exception_handler(Exception)
    async def on_unexpected(request: Request, exc: Exception):
        log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return _error(500, "internal_error", "Something went wrong on the server.")

    api = APIRouter(prefix="/api/v1")
    for module in (
        auth, users, topics, research, blogs, workflows, platforms, backlinks, images, exports, analytics, settings,
    ):
        api.include_router(module.router)
    app.include_router(api)

    @app.get("/health", include_in_schema=False)
    def health(db: Db) -> dict:
        db.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
