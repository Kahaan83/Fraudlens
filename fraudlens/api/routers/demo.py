"""Demo time travel (admin only): mule-hold deadlines read now() plus this offset (P7)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from fraudlens.api.auth import Conn, User, require_role
from fraudlens.api.schemas import ClockAdvance, ClockOut
from fraudlens.audit import log as audit

Admin = Annotated[User, Depends(require_role("admin"))]
router = APIRouter(tags=["demo"])

NOW_SQL = ("SELECT offset_seconds, now() + make_interval(secs => offset_seconds)"
           " FROM demo_clock WHERE id = 1")


@router.get("/demo/clock", response_model=ClockOut)
def get_clock(conn: Conn, _: Admin) -> ClockOut:
    offset, now = conn.execute(NOW_SQL).fetchone()
    return ClockOut(offset_seconds=offset, now=now)


@router.post("/demo/clock", response_model=ClockOut)
def advance_clock(body: ClockAdvance, conn: Conn, user: Admin) -> ClockOut:
    with conn.transaction():
        (before,) = conn.execute("SELECT offset_seconds FROM demo_clock WHERE id = 1"
                                 " FOR UPDATE").fetchone()
        conn.execute("UPDATE demo_clock SET offset_seconds = GREATEST(0, offset_seconds + %s)"
                     " WHERE id = 1", [body.advance_seconds])
        offset, now = conn.execute(NOW_SQL).fetchone()
        audit.append(conn, actor=str(user.id), actor_kind="user", action="demo.clock_advanced",
                     entity="demo_clock", entity_id="1",
                     payload={"from": before, "to": offset, "requested": body.advance_seconds})
    return ClockOut(offset_seconds=offset, now=now)
