"""Redis key/value cache with an in-process fallback.

The cache is an optimisation, so a Redis outage must never fail a request:
every operation falls back to process memory.
"""

import json
import logging
import threading
import time
from typing import Any

import redis

from app.core.config import get_settings

log = logging.getLogger(__name__)

_lock = threading.Lock()
_memory: dict[str, tuple[float, Any]] = {}
_client: redis.Redis | None = None
_retry_at = 0.0


def _redis() -> redis.Redis | None:
    global _client
    if get_settings().task_backend == "thread" or time.monotonic() < _retry_at:
        return None
    if _client is None:
        _client = redis.Redis.from_url(
            get_settings().redis_url, socket_timeout=1, socket_connect_timeout=1, decode_responses=True
        )
    return _client


def _failed(exc: Exception) -> None:
    global _retry_at
    _retry_at = time.monotonic() + 30
    log.warning("Redis unavailable, using in-process cache for 30s: %s", exc)


def get(key: str) -> Any | None:
    if client := _redis():
        try:
            raw = client.get(key)
            return json.loads(raw) if raw is not None else None
        except redis.RedisError as exc:
            _failed(exc)
    with _lock:
        item = _memory.get(key)
        if item and item[0] > time.time():
            return item[1]
        _memory.pop(key, None)
        return None


def put(key: str, value: Any, ttl: int) -> None:
    if ttl <= 0:
        return
    if client := _redis():
        try:
            client.set(key, json.dumps(value), ex=ttl)
            return
        except redis.RedisError as exc:
            _failed(exc)
    with _lock:
        _prune()
        _memory[key] = (time.time() + ttl, value)


def delete(key: str) -> None:
    if client := _redis():
        try:
            client.delete(key)
        except redis.RedisError as exc:
            _failed(exc)
    with _lock:
        _memory.pop(key, None)


def increment(key: str, ttl: int) -> int:
    if client := _redis():
        try:
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, ttl, nx=True)
            return int(pipe.execute()[0])
        except redis.RedisError as exc:
            _failed(exc)
    with _lock:
        _prune()
        expires, count = _memory.get(key, (0.0, 0))
        if expires <= time.time():
            expires, count = time.time() + ttl, 0
        _memory[key] = (expires, count + 1)
        return count + 1


def _prune() -> None:
    if len(_memory) > 5000:
        now = time.time()
        for key in [k for k, (exp, _) in _memory.items() if exp <= now]:
            del _memory[key]
