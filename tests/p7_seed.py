"""Seed helpers for P7 hold tests: a settable clock and holds walked to a given state."""

from __future__ import annotations

from datetime import datetime, timedelta

from fraudlens.workflow.holds import IST, get_hold, hold_transition, propose_hold
from tests.p5_seed import add_case

MONDAY = datetime(2026, 12, 21, 10, 0, tzinfo=IST)


class FixedClock:
    def __init__(self, now: datetime):
        self.t = now

    def now(self) -> datetime:
        return self.t

    def advance(self, **kwargs) -> None:
        self.t += timedelta(**kwargs)


def step(conn, hold_id, event, actor, clock, payload=None):
    version = get_hold(conn, hold_id).version
    return hold_transition(conn, hold_id, event, actor, clock, expected_version=version,
                           payload=payload)


def placed_hold(conn, people, clock, channel="electronic", case_id=None):
    hold = propose_hold(conn, case_id or add_case(conn), people["analyst"], clock,
                        reason="mule pattern")
    step(conn, hold.id, "approve", people["reviewer"], clock)
    return step(conn, hold.id, "place_and_notify", people["analyst"], clock,
                {"channel": channel})


def referred_hold(conn, people, clock, case_id=None):
    hold = placed_hold(conn, people, clock, case_id=case_id)
    step(conn, hold.id, "record_explanation", people["analyst"], clock,
         {"explanation": "Money was from my cousin."})
    return step(conn, hold.id, "decide_refer", people["reviewer"], clock,
                {"reason": "explanation does not match the inflows"})
