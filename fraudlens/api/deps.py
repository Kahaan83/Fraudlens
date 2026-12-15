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


def get_enqueue_rerun() -> Callable[[int, int], None]:
    """How the API asks the worker to run a case it claimed: (case_id, claimed version)."""
    from fraudlens.workflow.cases import enqueue_claimed_run

    return enqueue_claimed_run
