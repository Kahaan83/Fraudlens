"""RBI mule-account debit-hold workflow (spec §5.9), as a state machine on a case.

    proposed --approve (reviewer, not the proposer)--> senior_approved
    senior_approved --place_and_notify--> awaiting_explanation       (notice given now)
                                      --> hold_placed                (offline notice: it takes
                                                                      effect the next working
                                                                      day; tick moves it on)
    awaiting_explanation --tick, 7 days after notice--> explanation_overdue
    awaiting_explanation | explanation_overdue --record_explanation--> under_decision
    under_decision | explanation_overdue --decide_release--> released
                                         --decide_refer---> referred_ncrp (NCRP pack, EDD)
    referred_ncrp --tick, 31 days after referral--> release_due
    referred_ncrp | release_due --release (day 31 passed, EDD satisfactory, no police
                                           direction)--> released
    released --archive--> archived (retained 5 years from release)

A person moves a hold; the agent only suggests one (report.mule_hold_suggested). Each event
re-reads the actor's role from ``app_users``, locks the hold row, checks ``expected_version``,
bumps ``version``, writes a ``hold_events`` row and an audit event. Deadlines are computed from a
``Clock``: in the app that is ``DemoClock`` (system time plus the admin's demo offset), so the
mentors can move time forward and watch deadlines fall due. ``tick`` applies the deadlines that
have passed; it is idempotent and runs from Celery beat every minute.

Working days skip Saturday and Sunday only. National and bank holidays are out of scope (the UI
says so). The directions cover banks, not NBFCs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any, Literal, Protocol
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from fraudlens.api.auth import User
from fraudlens.audit import log as audit
from fraudlens.workflow.cases import (
    CaseNotFound,
    Forbidden,
    FourEyesViolation,
    InvalidTransition,
    ReasonRequired,
    VersionConflict,
    WorkflowError,
)

HoldState = Literal["proposed", "senior_approved", "hold_placed", "awaiting_explanation",
                    "explanation_overdue", "under_decision", "referred_ncrp", "release_due",
                    "released", "archived"]
HoldEvent = Literal["approve", "place_and_notify", "record_explanation", "decide_release",
                    "decide_refer", "release", "archive"]

EXPLANATION_WINDOW = timedelta(days=7)   # customer's explanation, from notice
DECISION_WINDOW = timedelta(days=7)      # bank's decision, from the explanation (or its due date)
RELEASE_AFTER = timedelta(days=31)       # earliest release, from the NCRP referral
RETENTION_YEARS = 5
IST = timezone(timedelta(hours=5, minutes=30), "IST")  # working days are Indian calendar days

# A hold can be proposed once the case has a report the analyst has read.
PROPOSABLE_CASE_STATUSES = ("report_ready", "str_draft", "str_signed_off")


@dataclass(frozen=True)
class EventRule:
    role: str
    from_states: frozenset[str]


EVENTS: dict[str, EventRule] = {
    "approve": EventRule("reviewer", frozenset({"proposed"})),
    "place_and_notify": EventRule("analyst", frozenset({"senior_approved"})),
    "record_explanation": EventRule("analyst",
                                    frozenset({"awaiting_explanation", "explanation_overdue"})),
    "decide_release": EventRule("reviewer", frozenset({"under_decision", "explanation_overdue"})),
    "decide_refer": EventRule("reviewer", frozenset({"under_decision", "explanation_overdue"})),
    "release": EventRule("reviewer", frozenset({"referred_ncrp", "release_due"})),
    "archive": EventRule("admin", frozenset({"released"})),
}
PROPOSE_ROLE = "analyst"


class HoldNotFound(WorkflowError):
    pass


# ---------------------------------------------------------------------------------------- clocks


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class DemoClock:
    """Database time plus ``demo_clock.offset_seconds`` (moved by the admin's POST /demo/clock),
    the same expression GET /demo/clock shows, so the UI's countdowns and the ticker agree."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def now(self) -> datetime:
        (now,) = self.conn.execute(
            "SELECT now() + make_interval(secs => offset_seconds) FROM demo_clock WHERE id = 1"
        ).fetchone()
        return now


def next_working_day(d: date) -> date:
    """The next Monday-to-Friday after ``d`` (Friday -> Monday). Holidays are not modelled."""
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _add_years(ts: datetime, years: int) -> datetime:
    try:
        return ts.replace(year=ts.year + years)
    except ValueError:  # 29 February
        return ts.replace(year=ts.year + years, day=28)


# ------------------------------------------------------------------------------------------ rows


@dataclass(frozen=True)
class Hold:
    id: int
    case_id: int
    account_key: str
    state: str
    version: int
    proposed_by: UUID
    approved_by: UUID | None
    placed_at: datetime | None
    notified_at: datetime | None
    explanation_due: datetime | None
    explanation_at: datetime | None
    explanation: str | None
    decision_due: datetime | None
    decision: str | None
    decision_reason: str | None
    referred_at: datetime | None
    release_due: datetime | None
    released_at: datetime | None
    retain_until: datetime | None
    created_at: datetime


HOLD_COLUMNS = ", ".join(Hold.__dataclass_fields__)


@dataclass(frozen=True)
class HoldEventRow:
    id: int
    hold_id: int
    ts: datetime
    actor: str
    event: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class DeadlineEvent:
    hold_id: int
    event: str  # notice_effective | explanation_overdue | release_due
    state: str  # the state the hold moved to
    due: datetime


def get_hold(conn: psycopg.Connection, hold_id: int) -> Hold | None:
    row = conn.execute(f"SELECT {HOLD_COLUMNS} FROM holds WHERE id = %s", [hold_id]).fetchone()
    return Hold(*row) if row else None


def hold_events(conn: psycopg.Connection, hold_id: int) -> list[HoldEventRow]:
    rows = conn.execute("SELECT id, hold_id, ts, actor, event, payload FROM hold_events"
                        " WHERE hold_id = %s ORDER BY id", [hold_id]).fetchall()
    return [HoldEventRow(*r) for r in rows]


def _check_actor(conn: psycopg.Connection, actor: User, role: str) -> None:
    row = conn.execute("SELECT role FROM app_users WHERE id = %s", [actor.id]).fetchone()
    if row is None:
        raise Forbidden("only a FraudLens user can change a hold")
    if row[0] != role:
        raise Forbidden(f"this hold event needs the {role} role")


def _record(conn: psycopg.Connection, hold: Hold, ts: datetime, actor: str, actor_kind: str,
            event: str, payload: dict[str, Any]) -> None:
    """The hold_events row, then the audit event (last: it takes the audit advisory lock)."""
    conn.execute("INSERT INTO hold_events (hold_id, ts, actor, event, payload)"
                 " VALUES (%s, %s, %s, %s, %s)", [hold.id, ts, actor, event, Jsonb(payload)])
    audit.append(conn, actor=actor, actor_kind=actor_kind, action=f"hold.{event}",
                 entity="hold", entity_id=str(hold.id),
                 payload={**payload, "case_id": hold.case_id, "version": hold.version,
                          "demo_ts": ts.isoformat()})


def _update(conn: psycopg.Connection, hold_id: int, fields: dict[str, Any]) -> Hold:
    sets = ", ".join(f"{name} = %s" for name in fields)
    row = conn.execute(
        f"UPDATE holds SET {sets}, version = version + 1 WHERE id = %s RETURNING {HOLD_COLUMNS}",
        [*fields.values(), hold_id]).fetchone()
    return Hold(*row)


# ------------------------------------------------------------------------------------ transitions


def propose_hold(conn: psycopg.Connection, case_id: int, actor: User, clock: Clock, *,
                 reason: str | None = None) -> Hold:
    """An analyst proposes a debit hold on the case's subject account (state ``proposed``)."""
    reason = reason.strip() if reason else None
    with conn.transaction():
        _check_actor(conn, actor, PROPOSE_ROLE)
        row = conn.execute("SELECT status, subject_account_key FROM cases WHERE id = %s"
                           " FOR UPDATE", [case_id]).fetchone()
        if row is None:
            raise CaseNotFound(f"unknown case {case_id}")
        status, account_key = row
        if status not in PROPOSABLE_CASE_STATUSES:
            raise InvalidTransition(f"cannot propose a hold on a case that is {status}")
        if not account_key:
            raise InvalidTransition(f"case {case_id} has no subject account")
        if conn.execute("SELECT 1 FROM holds WHERE case_id = %s", [case_id]).fetchone():
            raise InvalidTransition(f"case {case_id} already has a hold")
        suggested = conn.execute(
            "SELECT (r.body ->> 'mule_hold_suggested')::boolean FROM cases c"
            " JOIN reports r ON r.case_id = c.id WHERE c.id = %s"
            " AND (c.report_id IS NULL OR r.id = c.report_id)"
            " ORDER BY r.created_at DESC, r.id DESC LIMIT 1", [case_id]).fetchone()
        (hold_id,) = conn.execute(
            "INSERT INTO holds (case_id, account_key, proposed_by) VALUES (%s, %s, %s)"
            " RETURNING id", [case_id, account_key, actor.id]).fetchone()
        hold = get_hold(conn, hold_id)
        _record(conn, hold, clock.now(), str(actor.id), "user", "propose",
                {"to": "proposed", "reason": reason,
                 "agent_suggested": bool(suggested and suggested[0])})
    return hold


def _require_text(payload: dict[str, Any], key: str, event: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ReasonRequired(f"{event} needs a non-empty {key!r} in its payload")
    return value.strip()


def _fields_for(event: str, hold: Hold, now: datetime, payload: dict[str, Any],
                actor: User) -> tuple[str, dict[str, Any]]:
    """The new state and the columns an event sets (payload already validated by the caller)."""
    if event == "approve":
        if hold.proposed_by == actor.id:
            raise FourEyesViolation("the person who proposed a hold cannot approve it")
        return "senior_approved", {"approved_by": actor.id}
    if event == "place_and_notify":
        channel = payload.get("channel", "electronic")
        if channel not in ("electronic", "offline"):
            raise InvalidTransition("channel must be 'electronic' or 'offline'")
        notified_at = now
        if channel == "offline":
            local = now.astimezone(IST)
            notified_at = now + (next_working_day(local.date()) - local.date())
        state = "awaiting_explanation" if notified_at <= now else "hold_placed"
        return state, {"placed_at": now, "notified_at": notified_at,
                       "explanation_due": notified_at + EXPLANATION_WINDOW}
    if event == "record_explanation":
        return "under_decision", {"explanation_at": now,
                                  "explanation": _require_text(payload, "explanation", event),
                                  "decision_due": now + DECISION_WINDOW}
    if event == "decide_release":
        return "released", {"decision": "release",
                            "decision_reason": _require_text(payload, "reason", event),
                            "released_at": now}
    if event == "decide_refer":
        return "referred_ncrp", {"decision": "refer",
                                 "decision_reason": _require_text(payload, "reason", event),
                                 "referred_at": now, "release_due": now + RELEASE_AFTER}
    if event == "release":
        if hold.release_due is None or now < hold.release_due:
            raise InvalidTransition(
                f"a referred hold cannot be released before {hold.release_due} (day 31)")
        if payload.get("edd_satisfactory") is not True:
            raise InvalidTransition("release needs edd_satisfactory=true")
        if payload.get("police_direction") is not False:
            raise InvalidTransition("release needs police_direction=false (no police direction)")
        return "released", {"released_at": now}
    if event == "archive":
        return "archived", {"retain_until": _add_years(hold.released_at, RETENTION_YEARS)}
    raise InvalidTransition(f"unknown hold event {event!r}")


def hold_transition(conn: psycopg.Connection, hold_id: int, event: str, actor: User,
                    clock: Clock, *, expected_version: int,
                    payload: dict[str, Any] | None = None) -> Hold:
    """Apply one person's event to a hold and return the updated hold."""
    rule = EVENTS.get(event)
    if rule is None:
        raise InvalidTransition(f"unknown hold event {event!r}")
    payload = dict(payload or {})
    with conn.transaction():
        _check_actor(conn, actor, rule.role)
        row = conn.execute(f"SELECT {HOLD_COLUMNS} FROM holds WHERE id = %s FOR UPDATE",
                           [hold_id]).fetchone()
        if row is None:
            raise HoldNotFound(f"unknown hold {hold_id}")
        hold = Hold(*row)
        if hold.version != expected_version:
            raise VersionConflict(
                f"hold {hold_id} is at version {hold.version}, not {expected_version}")
        if hold.state not in rule.from_states:
            raise InvalidTransition(f"cannot {event} a hold that is {hold.state}")
        now = clock.now()
        state, fields = _fields_for(event, hold, now, payload, actor)
        updated = _update(conn, hold_id, {**fields, "state": state})
        _record(conn, updated, now, str(actor.id), "user", event,
                # The payload is the caller's: our own keys go last so it cannot overwrite them.
                {**payload, "from": hold.state, "to": state})
    return updated


# ---------------------------------------------------------------------------------------- ticker


def tick(conn: psycopg.Connection, clock: Clock) -> list[DeadlineEvent]:
    """Apply every deadline that has passed by ``clock.now()``. Idempotent: a hold moves out of
    the state that made it due, so a second tick at the same time finds nothing."""
    events: list[DeadlineEvent] = []
    with conn.transaction():
        now = clock.now()
        rows = conn.execute(
            f"SELECT {HOLD_COLUMNS} FROM holds WHERE"
            " (state = 'hold_placed' AND notified_at <= %(now)s)"
            " OR (state = 'awaiting_explanation' AND explanation_due <= %(now)s)"
            " OR (state = 'referred_ncrp' AND release_due <= %(now)s)"
            " ORDER BY id FOR UPDATE SKIP LOCKED", {"now": now}).fetchall()
        for row in rows:
            hold = Hold(*row)
            # A hold can pass more than one deadline in one tick (the clock jumped).
            while True:
                if hold.state == "hold_placed" and hold.notified_at <= now:
                    event, state, due, fields = ("notice_effective", "awaiting_explanation",
                                                 hold.notified_at, {})
                elif hold.state == "awaiting_explanation" and hold.explanation_due <= now:
                    event, state, due = "explanation_overdue", "explanation_overdue", \
                        hold.explanation_due
                    fields = {"decision_due": hold.explanation_due + DECISION_WINDOW}
                elif hold.state == "referred_ncrp" and hold.release_due <= now:
                    event, state, due, fields = ("release_due", "release_due",
                                                 hold.release_due, {})
                else:
                    break
                previous = hold.state
                hold = _update(conn, hold.id, {**fields, "state": state})
                _record(conn, hold, now, "system", "system", event,
                        {"from": previous, "to": state, "due": due.isoformat()})
                events.append(DeadlineEvent(hold.id, event, state, due))
    return events
