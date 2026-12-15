"""Shared FastAPI dependencies. Tests swap Redis and the task queue via dependency_overrides."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator

import psycopg

from fraudlens.config import get_settings


def get_conn() -> Iterator[psycopg.Connection]:
    """One autocommit connection per request; workflow code opens its own transactions."""
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        yield conn


async def get_async_redis() -> AsyncIterator:
    """An asyncio Redis client for the SSE relay, closed when the response ends."""
    import redis.asyncio as aioredis

    client = aioredis.Redis.from_url(get_settings().redis_url)
    try:
        yield client
    finally:
        await client.aclose()


def _enqueue_rerun(case_id: int) -> None:
    from fraudlens.worker.tasks import rerun_investigation

    rerun_investigation.delay(case_id)


def get_enqueue_rerun() -> Callable[[int], None]:
    """How the API asks the worker to (re)investigate a case."""
    return _enqueue_rerun
