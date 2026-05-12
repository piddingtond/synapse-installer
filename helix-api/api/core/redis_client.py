"""
Helix API — core/redis_client.py
Shared async Redis connection pool.
"""

from __future__ import annotations
import redis.asyncio as aioredis
from functools import lru_cache
from api.core.config import settings


_redis: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=20,
        )
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis:
        await _redis.aclose()
        _redis = None
