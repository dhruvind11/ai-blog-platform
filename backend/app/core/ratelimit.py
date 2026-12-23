"""Fixed-window, per-client rate limiting, counted in Redis when available."""

import time

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.services import cache_service

AUTH_PATHS = ("/api/v1/auth/login", "/api/v1/auth/register")


async def rate_limit_middleware(request: Request, call_next):
    cfg = get_settings()
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)

    is_auth = path in AUTH_PATHS
    limit = cfg.auth_rate_limit_per_minute if is_auth else cfg.rate_limit_per_minute
    client = request.client.host if request.client else "unknown"
    window = int(time.time() // 60)
    key = f"rl:{'auth' if is_auth else 'api'}:{client}:{window}"
    if await run_in_threadpool(cache_service.increment, key, 60) > limit:
        return JSONResponse(
            {"error": {"code": "rate_limited", "message": "Too many requests. Try again shortly."}},
            status_code=429,
            headers={"Retry-After": str(60 - int(time.time() % 60))},
        )
    return await call_next(request)
