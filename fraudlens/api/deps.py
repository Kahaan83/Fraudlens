"""Shared FastAPI dependencies. Tests swap Redis and the task queue via dependency_overrides."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator
from functools import lru_cache
from typing import Annotated

import psycopg
from fastapi import Depends
from psycopg_pool import ConnectionPool

from fraudlens.config import get_settings


@lru_cache(maxsize=4)
def _pool(url: str) -> ConnectionPool:
    """A small pool per database URL (tests switch databases); Supabase caps direct
    connections, and a new TLS connection per request cost hundreds of milliseconds."""
    return ConnectionPool(url, min_size=0, max_size=10, kwargs={"autocommit": True},
                          check=ConnectionPool.check_connection, open=True)


def get_conn() -> Iterator[psycopg.Connection]:
    """One pooled autocommit connection per request; workflow code opens its own transactions."""
    with _pool(get_settings().database_url).connection() as conn:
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


def get_hold_clock(conn: Annotated[psycopg.Connection, Depends(get_conn)]):
    """The clock hold deadlines use: database time plus the admin's demo offset (P7).
    Tests override this dependency with a fixed clock."""
    from fraudlens.workflow.holds import DemoClock

    return DemoClock(conn)
