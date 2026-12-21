"""FastAPI app: /health (P0), the P5 routers and P7 holds. OpenAPI is at /openapi.json."""

from __future__ import annotations

import logging
import re
import time

import redis
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from fraudlens.api.deps import _pool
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
logger = logging.getLogger(__name__)

app = FastAPI(title="FraudLens API")


@app.middleware("http")
async def server_timing(request: Request, call_next):
    """Time spent inside the API, as a Server-Timing header the browser's devtools show: tells
    a slow database apart from a slow network or proxy.

    It also turns an unhandled error into a JSON 500 here, inside CORSMiddleware: Starlette's own
    500 is built outside every middleware, so it carried no CORS header and a cross-origin browser
    showed "Failed to fetch" instead of the error."""
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        response = JSONResponse(
            {"detail": "Internal server error", "error": "InternalError"}, status_code=500
        )
    response.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - start) * 1000:.1f}"
    return response


def add_cors(app: FastAPI, origins: list[str]) -> None:
    """Let the deployed frontend (another origin) call this API from a browser. Nothing is added
    for an empty list, so a local run behind the Vite proxy is unchanged. Origins are trimmed and
    lose any trailing slash: the browser's Origin header has neither, so `https://x.app/` in the
    env would otherwise never match."""
    origins = [o.strip().rstrip("/") for o in origins if o.strip()]
    if not origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Server-Timing"],
    )


add_cors(app, get_settings().cors_origins)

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
    """Through the request pool: Compose's healthcheck (every 10 s) then opens the pool at startup
    and keeps its connections recently used, so user requests skip both the connect and the check.
    A fresh connection per check took ~1.6 s to Supabase, close to the old 2 s timeout."""
    try:
        with _pool(get_settings().database_url).connection(timeout=5) as conn:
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
