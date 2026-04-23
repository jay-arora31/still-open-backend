from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable

import diskcache
import structlog

from src.config import settings

log = structlog.get_logger(__name__)

_CACHE_DIR = Path(__file__).parent.parent.parent / ".cache"
_cache = diskcache.Cache(str(_CACHE_DIR))


def _make_key(fn_name: str, args: tuple, kwargs: dict) -> str:
    payload = json.dumps({"fn": fn_name, "args": args, "kwargs": kwargs}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def cached(ttl: int | None = None):
    """Async-compatible disk cache decorator."""
    def decorator(fn: Callable):
        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            key = _make_key(fn.__qualname__, args, kwargs)
            cached_val = _cache.get(key)
            if cached_val is not None:
                log.debug("cache.hit", fn=fn.__qualname__, key=key[:12])
                return cached_val
            result = await fn(*args, **kwargs)
            effective_ttl = ttl if ttl is not None else settings.cache_ttl_seconds
            _cache.set(key, result, expire=effective_ttl)
            log.debug("cache.set", fn=fn.__qualname__, key=key[:12])
            return result
        return wrapper
    return decorator
