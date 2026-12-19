"""Shared FastAPI dependencies. Tests swap Redis and the task queue via dependency_overrides."""

from __future__ import annotations

import time
import weakref
from collections.abc import AsyncIterator, Callable, Iterator
from functools import lru_cache
from typing import Annotated

import psycopg
from fastapi import Depends
from psycopg_pool import ConnectionPool

from fraudlens.config import get_settings

# The database may be far away (Supabase eu-west-1 from India: ~170 ms a round trip, ~1.6 s for a
# new TLS connection). Checking every connection on checkout cost one round trip per request, so
# only connections idle longer than this are checked; recently used ones are known to be alive.
CHECK_AFTER_IDLE_S = 30.0
_last_used: weakref.WeakKeyDictionary[psycopg.Connection, float] = weakref.WeakKeyDictionary()


def _check_if_idle(conn: psycopg.Connection) -> None:
    if time.monotonic() - _last_used.get(conn, 0.0) > CHECK_AFTER_IDLE_S:
        ConnectionPool.check_connection(conn)


def _mark_used(conn: psycopg.Connection) -> None:
    _last_used[conn] = time.monotonic()


@lru_cache(maxsize=4)
def _pool(url: str) -> ConnectionPool:
    """A small pool per database URL (tests switch databases); Supabase caps direct
    connections. Four stay open (the SPA sends a few requests at once) so a request rarely pays
    for a new connection; connections are
    replaced every 10 minutes so none outlives the pooler's idea of it."""
    return ConnectionPool(url, min_size=4, max_size=10, kwargs={"autocommit": True},
                          check=_check_if_idle, reset=_mark_used, max_lifetime=600, open=True)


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
