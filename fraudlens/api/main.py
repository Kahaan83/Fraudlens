"""FastAPI app: /health (P0) and the P5 routers. OpenAPI is at /openapi.json."""

from __future__ import annotations

import psycopg
import redis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fraudlens.api.routers import admin, alerts, cases, demo, eval, events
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

app = FastAPI(title="FraudLens API")
for module in (alerts, cases, events, str_router, admin, eval, demo):
    app.include_router(module.router)

# Most specific first: ReasonRequired is an InvalidTransition.
ERROR_STATUS: list[tuple[type[WorkflowError], int]] = [
    (CaseNotFound, 404),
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
        client = redis.Redis.from_url(
            get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2
        )
        return bool(client.ping())
    except Exception:
        return False


@app.get("/health")
def health() -> dict:
    """Liveness plus dependency reachability. 200 while the API process is up."""
    return {"status": "ok", "db": check_db(), "redis": check_redis()}
