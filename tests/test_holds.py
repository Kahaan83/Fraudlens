"""Task 7.1: mule debit-hold state machine, deadlines and the demo clock."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from fraudlens.audit.log import verify_chain
from fraudlens.workflow.holds import (
    EVENTS,
    IST,
    DemoClock,
    Forbidden,
    FourEyesViolation,
    InvalidTransition,
    ReasonRequired,
    VersionConflict,
    get_hold,
    hold_events,
    hold_transition,
    next_working_day,
    propose_hold,
    tick,
)
from tests.p5_seed import SUBJECT, add_case, add_user

MONDAY = datetime(2026, 12, 21, 10, 0, tzinfo=IST)


class FixedClock:
    def __init__(self, now: datetime):
        self.t = now

    def now(self) -> datetime:
        return self.t

    def advance(self, **kwargs) -> None:
        self.t += timedelta(**kwargs)


# ------------------------------------------------------------------------------ pure (no DB)


@pytest.mark.parametrize(("day", "expected"), [
    (date(2026, 12, 21), date(2026, 12, 22)),  # Mon -> Tue
    (date(2026, 12, 24), date(2026, 12, 25)),  # Thu -> Fri (holidays are out of scope)
    (date(2026, 12, 25), date(2026, 12, 28)),  # Fri -> Mon
    (date(2026, 12, 26), date(2026, 12, 28)),  # Sat -> Mon
    (date(2026, 12, 27), date(2026, 12, 28)),  # Sun -> Mon
])
def test_next_working_day(day, expected):
    assert next_working_day(day) == expected


def test_event_roles():
    assert {e: r.role for e, r in EVENTS.items()} == {
        "approve": "reviewer", "place_and_notify": "analyst", "record_explanation": "analyst",
        "decide_release": "reviewer", "decide_refer": "reviewer", "release": "reviewer",
        "archive": "admin"}


# ---------------------------------------------------------------------------------- DB tests


@pytest.fixture
def people(conn):
    return {role: add_user(conn, role) for role in ("analyst", "reviewer", "admin")}


def step(conn, hold_id, event, actor, clock, payload=None):
    version = get_hold(conn, hold_id).version
    return hold_transition(conn, hold_id, event, actor, clock, expected_version=version,
                           payload=payload)


def placed_hold(conn, people, clock, channel="electronic"):
    hold = propose_hold(conn, add_case(conn), people["analyst"], clock, reason="mule pattern")
    step(conn, hold.id, "approve", people["reviewer"], clock)
    return step(conn, hold.id, "place_and_notify", people["analyst"], clock,
                {"channel": channel})


def referred_hold(conn, people, clock):
    hold = placed_hold(conn, people, clock)
    step(conn, hold.id, "record_explanation", people["analyst"], clock,
         {"explanation": "Money was from my cousin."})
    return step(conn, hold.id, "decide_refer", people["reviewer"], clock,
                {"reason": "explanation does not match the inflows"})


def test_full_happy_path_dates(conn, people):
    clock = FixedClock(MONDAY)
    hold = propose_hold(conn, add_case(conn), people["analyst"], clock, reason="mule pattern")
    assert (hold.state, hold.version, hold.account_key) == ("proposed", 0, SUBJECT)

    hold = step(conn, hold.id, "approve", people["reviewer"], clock)
    assert (hold.state, hold.approved_by) == ("senior_approved", people["reviewer"].id)

    clock.advance(hours=2)
    t_notice = clock.now()
    hold = step(conn, hold.id, "place_and_notify", people["analyst"], clock)
    assert hold.state == "awaiting_explanation"
    assert hold.placed_at == hold.notified_at == t_notice
    assert hold.explanation_due == t_notice + timedelta(days=7)

    clock.advance(days=3, hours=4)
    t_expl = clock.now()
    hold = step(conn, hold.id, "record_explanation", people["analyst"], clock,
                {"explanation": "Salary from my employer."})
    assert hold.state == "under_decision"
    assert hold.explanation_at == t_expl
    assert hold.decision_due == t_expl + timedelta(days=7)
    assert hold.explanation == "Salary from my employer."

    clock.advance(days=2)
    t_ref = clock.now()
    hold = step(conn, hold.id, "decide_refer", people["reviewer"], clock,
                {"reason": "inflows from 14 unrelated accounts"})
    assert (hold.state, hold.decision, hold.referred_at) == ("referred_ncrp", "refer", t_ref)
    assert hold.release_due == t_ref + timedelta(days=31)

    clock.advance(days=31)
    assert [(e.event, e.state) for e in tick(conn, clock)] == [("release_due", "release_due")]
    t_rel = clock.now()
    hold = step(conn, hold.id, "release", people["reviewer"], clock,
                {"edd_satisfactory": True, "police_direction": False})
    assert (hold.state, hold.released_at) == ("released", t_rel)

    hold = step(conn, hold.id, "archive", people["admin"], clock)
    assert hold.state == "archived"
    assert hold.retain_until == t_rel.replace(year=t_rel.year + 5)
    assert hold.version == 7


def test_offline_notification_next_working_day(conn, people):
    friday = datetime(2026, 12, 25, 11, 30, tzinfo=IST)
    clock = FixedClock(friday)
    hold = placed_hold(conn, people, clock, channel="offline")
    monday = datetime(2026, 12, 28, 11, 30, tzinfo=IST)
    assert hold.state == "hold_placed"
    assert hold.placed_at == friday
    assert hold.notified_at == monday
    assert hold.explanation_due == monday + timedelta(days=7)

    clock.advance(days=1)  # Saturday: the notice has not taken effect yet
    assert tick(conn, clock) == []
    clock.advance(days=2)  # Monday 11:30
    events = tick(conn, clock)
    assert [(e.event, e.state) for e in events] == [("notice_effective", "awaiting_explanation")]


def test_decide_release_lifts_hold(conn, people):
    clock = FixedClock(MONDAY)
    hold = placed_hold(conn, people, clock)
    step(conn, hold.id, "record_explanation", people["analyst"], clock,
         {"explanation": "Payments for my shop."})
    with pytest.raises(ReasonRequired):
        step(conn, hold.id, "decide_release", people["reviewer"], clock, {"reason": " "})
    hold = step(conn, hold.id, "decide_release", people["reviewer"], clock,
                {"reason": "invoices match"})
    assert (hold.state, hold.decision, hold.released_at) == ("released", "release", MONDAY)
    assert hold.referred_at is None


def test_proposer_cannot_approve(conn, people):
    clock = FixedClock(MONDAY)
    hold = propose_hold(conn, add_case(conn), people["analyst"], clock)
    with pytest.raises(Forbidden):  # still an analyst
        step(conn, hold.id, "approve", people["analyst"], clock)
    conn.execute("UPDATE app_users SET role = 'reviewer' WHERE id = %s",
                 [people["analyst"].id])
    with pytest.raises(FourEyesViolation):
        step(conn, hold.id, "approve", people["analyst"], clock)
    assert get_hold(conn, hold.id).state == "proposed"


def test_wrong_role_state_and_version_are_refused(conn, people):
    clock = FixedClock(MONDAY)
    case_id = add_case(conn)
    with pytest.raises(Forbidden):
        propose_hold(conn, case_id, people["reviewer"], clock)
    hold = propose_hold(conn, case_id, people["analyst"], clock)
    with pytest.raises(InvalidTransition):  # one hold per case
        propose_hold(conn, case_id, people["analyst"], clock)
    with pytest.raises(InvalidTransition):  # not approved yet
        step(conn, hold.id, "place_and_notify", people["analyst"], clock)
    with pytest.raises(VersionConflict):
        hold_transition(conn, hold.id, "approve", people["reviewer"], clock,
                        expected_version=hold.version + 1)
    with pytest.raises(InvalidTransition):
        propose_hold(conn, add_case(conn, "investigating"), people["analyst"], clock)
    assert get_hold(conn, hold.id).version == 0


def test_release_blocked_before_day_31(conn, people):
    clock = FixedClock(MONDAY)
    hold = referred_hold(conn, people, clock)
    ok = {"edd_satisfactory": True, "police_direction": False}
    clock.advance(days=30, hours=23)
    with pytest.raises(InvalidTransition, match="day 31"):
        step(conn, hold.id, "release", people["reviewer"], clock, ok)
    clock.advance(hours=1)  # exactly 31 days, before any tick
    with pytest.raises(InvalidTransition, match="edd_satisfactory"):
        step(conn, hold.id, "release", people["reviewer"], clock,
             {"edd_satisfactory": False, "police_direction": False})
    with pytest.raises(InvalidTransition, match="police_direction"):
        step(conn, hold.id, "release", people["reviewer"], clock,
             {"edd_satisfactory": True, "police_direction": True})
    assert get_hold(conn, hold.id).state == "referred_ncrp"
    hold = step(conn, hold.id, "release", people["reviewer"], clock, ok)
    assert hold.state == "released"


def test_tick_marks_explanation_overdue_once(conn, people):
    clock = FixedClock(MONDAY)
    hold = placed_hold(conn, people, clock)
    clock.advance(days=6, hours=23)
    assert tick(conn, clock) == []
    clock.advance(hours=1)
    events = tick(conn, clock)
    assert [(e.hold_id, e.event, e.due) for e in events] == [
        (hold.id, "explanation_overdue", MONDAY + timedelta(days=7))]
    assert tick(conn, clock) == []
    clock.advance(days=1)
    assert tick(conn, clock) == []
    after = get_hold(conn, hold.id)
    assert after.state == "explanation_overdue"
    assert after.decision_due == MONDAY + timedelta(days=14)
    assert [e.event for e in hold_events(conn, hold.id)].count("explanation_overdue") == 1
    # A late explanation is still recorded, and the bank then decides.
    after = step(conn, hold.id, "record_explanation", people["analyst"], clock,
                 {"explanation": "late reply"})
    assert after.state == "under_decision"


def test_tick_applies_several_deadlines_after_a_jump(conn, people):
    clock = FixedClock(datetime(2026, 12, 25, 11, 30, tzinfo=IST))
    hold = placed_hold(conn, people, clock, channel="offline")
    clock.advance(days=30)
    assert [e.event for e in tick(conn, clock)] == ["notice_effective", "explanation_overdue"]
    assert get_hold(conn, hold.id).state == "explanation_overdue"


def test_demo_clock_offset_applies(conn, people):
    demo = DemoClock(conn)
    before = datetime.now(UTC)
    assert abs(demo.now() - before) < timedelta(minutes=1)
    conn.execute("UPDATE demo_clock SET offset_seconds = %s WHERE id = 1", [8 * 86400])
    assert abs(demo.now() - (before + timedelta(days=8))) < timedelta(minutes=1)

    conn.execute("UPDATE demo_clock SET offset_seconds = 0 WHERE id = 1")
    hold = placed_hold(conn, people, demo)
    assert tick(conn, demo) == []
    conn.execute("UPDATE demo_clock SET offset_seconds = %s WHERE id = 1", [8 * 86400])
    assert [e.event for e in tick(conn, demo)] == ["explanation_overdue"]
    assert get_hold(conn, hold.id).state == "explanation_overdue"


def test_every_event_audited(conn, people):
    clock = FixedClock(MONDAY)
    hold = referred_hold(conn, people, clock)
    clock.advance(days=31)
    tick(conn, clock)
    step(conn, hold.id, "release", people["reviewer"], clock,
         {"edd_satisfactory": True, "police_direction": False})
    step(conn, hold.id, "archive", people["admin"], clock)

    events = hold_events(conn, hold.id)
    assert [e.event for e in events] == [
        "propose", "approve", "place_and_notify", "record_explanation", "decide_refer",
        "release_due", "release", "archive"]
    audited = conn.execute(
        "SELECT action, actor_kind, payload ->> 'to' FROM audit_events"
        " WHERE entity = 'hold' AND entity_id = %s ORDER BY id", [str(hold.id)]).fetchall()
    assert [a[0] for a in audited] == [f"hold.{e.event}" for e in events]
    assert [a[1] for a in audited].count("system") == 1
    assert audited[-1][2] == "archived"
    assert verify_chain(conn).ok
