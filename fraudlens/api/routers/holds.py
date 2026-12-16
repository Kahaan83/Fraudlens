"""Mule debit holds (P7): propose, move through the RBI workflow, and the NCRP referral pack.

Every route reads the demo clock (get_hold_clock), so deadlines follow the admin's time travel.
Who may send which event is checked in fraudlens.workflow.holds (role re-read from app_users);
errors map to HTTP statuses in fraudlens.api.main.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse

from fraudlens.api.auth import Conn, User, require_role
from fraudlens.api.deps import get_hold_clock
from fraudlens.api.schemas import HoldDetail, HoldEventIn, HoldEventOut, HoldOut, HoldProposeIn
from fraudlens.workflow.holds import (
    EVENTS,
    HOLD_COLUMNS,
    Clock,
    Hold,
    HoldState,
    get_hold,
    hold_events,
    hold_transition,
    propose_hold,
)
from fraudlens.workflow.ncrp import build_ncrp_pack, render_ncrp_html

router = APIRouter(tags=["holds"])

AnyRole = Annotated[User, Depends(require_role("analyst", "reviewer", "admin"))]
HoldClock = Annotated[Clock, Depends(get_hold_clock)]


def _out(hold: Hold) -> HoldOut:
    return HoldOut(**hold.__dict__)


def _hold_or_404(conn, hold_id: int) -> Hold:
    hold = get_hold(conn, hold_id)
    if hold is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such hold")
    return hold


@router.post("/cases/{case_id}/holds", response_model=HoldOut,
             status_code=status.HTTP_201_CREATED)
def propose(case_id: int, body: HoldProposeIn, conn: Conn, clock: HoldClock,
            user: Annotated[User, Depends(require_role("analyst"))]) -> HoldOut:
    """An analyst proposes a debit hold on the case's subject account."""
    return _out(propose_hold(conn, case_id, user, clock, reason=body.reason))


@router.post("/holds/{hold_id}/events", response_model=HoldOut)
def send_event(hold_id: int, body: HoldEventIn, conn: Conn, clock: HoldClock,
               user: AnyRole) -> HoldOut:
    """One workflow event. 403 for the wrong role (or the proposer approving), 409 for a stale
    version or an event the current state does not allow, 422 for a missing reason."""
    return _out(hold_transition(conn, hold_id, body.event, user, clock,
                                expected_version=body.expected_version, payload=body.payload))


@router.get("/holds", response_model=list[HoldOut])
def list_holds(conn: Conn, _: AnyRole,
               state: Annotated[HoldState | None, Query()] = None,
               case_id: Annotated[int | None, Query()] = None) -> list[HoldOut]:
    rows = conn.execute(
        f"SELECT {HOLD_COLUMNS} FROM holds WHERE (%(state)s::text IS NULL OR state = %(state)s)"
        " AND (%(case)s::bigint IS NULL OR case_id = %(case)s) ORDER BY id",
        {"state": state, "case": case_id}).fetchall()
    return [_out(Hold(*r)) for r in rows]


@router.get("/holds/{hold_id}", response_model=HoldDetail)
def hold_detail(hold_id: int, conn: Conn, clock: HoldClock, _: AnyRole) -> HoldDetail:
    hold = _hold_or_404(conn, hold_id)
    emails = dict(conn.execute("SELECT id::text, email FROM app_users").fetchall())
    events = [HoldEventOut(id=e.id, ts=e.ts, actor=e.actor, actor_email=emails.get(e.actor),
                           event=e.event, payload=e.payload)
              for e in hold_events(conn, hold_id)]
    allowed = {name: rule.role for name, rule in EVENTS.items() if hold.state in rule.from_states}
    return HoldDetail(hold=_out(hold), events=events, next_events=allowed, now=clock.now())


@router.get("/holds/{hold_id}/ncrp")
def ncrp_pack(hold_id: int, conn: Conn, _: AnyRole) -> dict:
    """The referral pack as JSON (409 until the bank refers the hold)."""
    return build_ncrp_pack(conn, hold_id)


@router.get("/holds/{hold_id}/ncrp.html", response_class=HTMLResponse)
def ncrp_html(hold_id: int, conn: Conn, _: AnyRole) -> HTMLResponse:
    return HTMLResponse(render_ncrp_html(build_ncrp_pack(conn, hold_id)))
