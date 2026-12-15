"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator

import psycopg

from fraudlens.config import get_settings


def get_conn() -> Iterator[psycopg.Connection]:
    """One autocommit connection per request; workflow code opens its own transactions."""
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        yield conn
