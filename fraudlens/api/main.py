"""FastAPI app: /health (P0), the P5 routers and P7 holds. OpenAPI is at /openapi.json."""

from __future__ import annotations

import logging
import re

import psycopg
import redis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fraudlens.api.routers import admin, alerts, cases, demo, eval, events, holds
from fraudlens.api.routers import str as str_router
from fraudlens.config import get_settings
from fraudlens.workflow.cases import (
    CaseNotFound,
    Forbidden,
    FourEyesViolation,
    InvalidTransition,
    ReasonRequired,
    VersionConflict,
    WorkflowError,
)
from fraudlens.workflow.holds import HoldNotFound

TOKEN_IN_URL = re.compile(r"(access_token=)[^&\s]+")


class RedactTokenFilter(logging.Filter):
    """SSE takes ?access_token= (EventSource cannot set headers): keep it out of the access log,
    whose args are (client, method, path with query, http version, status)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) >= 3:
            args = list(record.args)
            args[2] = TOKEN_IN_URL.sub(r"\1REDACTED", str(args[2]))
            record.args = tuple(args)
        return True


logging.getLogger("uvicorn.access").addFilter(RedactTokenFilter())

app = FastAPI(title="FraudLens API")
for module in (alerts, cases, events, str_router, admin, eval, demo, holds):
    app.include_router(module.router)

# Most specific first: ReasonRequired is an InvalidTransition.
ERROR_STATUS: list[tuple[type[WorkflowError], int]] = [
    (CaseNotFound, 404),
    (HoldNotFound, 404),
    (Forbidden, 403),
    (FourEyesViolation, 403),
    (ReasonRequired, 422),
    (VersionConflict, 409),
    (InvalidTransition, 409),
]


@app.exception_handler(WorkflowError)
async def workflow_error(_: Request, exc: WorkflowError) -> JSONResponse:
    code = next((c for kind, c in ERROR_STATUS if isinstance(exc, kind)), 400)
    return JSONResponse({"detail": str(exc), "error": type(exc).__name__}, status_code=code)


def check_db() -> bool:
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def check_redis() -> bool:
    try:
        with redis.Redis.from_url(
            get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2
        ) as client:
            return bool(client.ping())
    except Exception:
        return False


@app.get("/health")
def health() -> dict:
    """Liveness plus dependency reachability. 200 while the API process is up."""
    return {"status": "ok", "db": check_db(), "redis": check_redis()}
