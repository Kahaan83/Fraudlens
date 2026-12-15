"""Live investigation progress: Server-Sent Events relaying Redis channel case:{id}.

EventSource cannot set headers, so the token may also come as ``?access_token=``. Auth uses a
short-lived connection so a long stream does not hold a database connection open.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from fraudlens import db
from fraudlens.api.auth import User, bearer_token, user_from_token
from fraudlens.api.deps import get_async_redis
from fraudlens.config import get_settings

router = APIRouter(tags=["events"])
ALLOWED = frozenset({"analyst", "admin"})
KEEPALIVE_S = 15


def _authenticate(token: str) -> User:
    with db.connect(get_settings().database_url, autocommit=True) as conn:
        return user_from_token(token, conn)


async def relay(redis, channel: str, request: Request) -> AsyncIterator[str]:
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)
    try:
        yield "event: ready\ndata: {}\n\n"
        idle = 0.0
        while not await request.is_disconnected():
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message is None:
                idle += 1.0
                if idle >= KEEPALIVE_S:
                    idle = 0.0
                    yield ": keepalive\n\n"
                continue
            idle = 0.0
            data = message["data"]
            if isinstance(data, bytes):
                data = data.decode("utf-8", "replace")
            yield "".join(f"data: {line}\n" for line in str(data).splitlines() or [""]) + "\n"
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()


@router.get("/cases/{case_id}/events", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}}})
async def case_events(
    case_id: int,
    request: Request,
    redis: Annotated[object, Depends(get_async_redis)],
    access_token: Annotated[str | None, Query()] = None,
) -> StreamingResponse:
    token = access_token or bearer_token(request)
    user = await run_in_threadpool(_authenticate, token)
    if user.role not in ALLOWED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="role not allowed")
    return StreamingResponse(
        relay(redis, f"case:{case_id}", request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
