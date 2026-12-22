"""Fill the empty demo tabs: closed cases, signed-off and returned STRs, and mule holds by stage.

    docker compose exec worker python -m scripts.fill_demo_tabs            # check only, no writes
    docker compose exec worker python -m scripts.fill_demo_tabs --apply

The plan (``scripts/fill_demo_tabs.json``) lists existing queue alerts by transaction id. Each one
must already have a real agent report (investigate it first); this script never writes a report.
It only makes the human decisions, through the same functions as the API
(``workflow.cases.transition`` and ``workflow.holds``), so roles, four-eyes, versions, decisions
and the audit chain all apply. A decision must agree with the report: a case is closed only if the
agent said close, escalated only if it said escalate, and held only if it suggested a hold.

* Decisions are made as the app's own analyst, reviewer and admin (Kahaan's ruling, 22 Dec 2026).
  Every case also gets a ``demo.seeded`` system audit event naming this script.
* Hold steps are dated in the past (``days_ago``) by passing a shifted clock, so deadlines look
  real. The shared demo clock is never moved. The minute ticker then applies passed deadlines.
* Safe to run again: an item whose case has moved past ``report_ready`` or has a hold is skipped.
  Each item is one transaction.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import psycopg

from fraudlens import db
from fraudlens.api.auth import User
from fraudlens.audit import log as audit
from fraudlens.workflow.cases import transition
from fraudlens.workflow.holds import EVENTS, Clock, DemoClock, hold_transition, propose_hold

PLAN = Path(__file__).with_suffix(".json")
OUTCOMES = {"close": "close", "sign_off": "escalate", "return": "escalate", None: None}


class ShiftedClock:
    """``base`` moved back by ``days``: when a seeded hold step is said to have happened."""

    def __init__(self, base: Clock, days: float):
        self.base, self.days = base, days

    def now(self) -> datetime:
        return self.base.now() - timedelta(days=self.days)


def actors(conn: psycopg.Connection) -> dict[str, User]:
    """The one user of each role; refuses to guess when a role has none or several."""
    out = {}
    for role in ("analyst", "reviewer", "admin"):
        rows = conn.execute("SELECT id, email, role, display_name FROM app_users WHERE role = %s",
                            [role]).fetchall()
        if len(rows) != 1:
            raise ValueError(f"expected one {role}, found {len(rows)}")
        out[role] = User(*rows[0])
    return out


def check(conn: psycopg.Connection, item: dict) -> tuple[int | None, int | None, str]:
    """(case id, case version, verdict): "ok", "done" or the reason the item cannot be applied."""
    row = conn.execute(
        "SELECT c.id, c.version, c.status, r.valid, r.body ->> 'recommendation',"
        " (r.body ->> 'mule_hold_suggested')::boolean, h.id"
        " FROM alerts a JOIN cases c ON c.alert_id = a.id"
        " LEFT JOIN reports r ON r.id = c.report_id LEFT JOIN holds h ON h.case_id = c.id"
        " WHERE a.transaction_id = %s AND NOT a.is_eval", [item["transaction_id"]]).fetchone()
    if row is None:
        return None, None, "no case yet: investigate the alert first"
    case_id, version, status, valid, recommendation, suggested, hold_id = row
    # A returned STR leaves the case at report_ready, so its decisions say whether it was done.
    decided = conn.execute("SELECT 1 FROM decisions WHERE case_id = %s", [case_id]).fetchone()
    if hold_id or decided or status in ("closed", "str_draft", "str_signed_off"):
        return case_id, version, "done"
    if status != "report_ready" or not valid:
        return case_id, version, f"case is {status}, valid report: {bool(valid)}"
    needed = OUTCOMES[item.get("outcome")]
    if needed and recommendation != needed:
        return case_id, version, f"the report says {recommendation}, the plan needs {needed}"
    if item.get("hold") and not suggested:
        return case_id, version, "the report does not suggest a hold"
    return case_id, version, "ok"


def apply_item(conn: psycopg.Connection, item: dict, case_id: int, version: int,
               who: dict[str, User], clock: Clock) -> None:
    with conn.transaction():
        audit.append(conn, actor="system", actor_kind="system", action="demo.seeded",
                     entity="case", entity_id=str(case_id),
                     payload={"by": "scripts/fill_demo_tabs.py", "outcome": item.get("outcome"),
                              "hold_steps": [s["event"] for s in item.get("hold", [])]})
        hold = None
        for step in item.get("hold", []):
            at = ShiftedClock(clock, step["days_ago"])
            payload = step.get("payload", {})
            if step["event"] == "propose":
                hold = propose_hold(conn, case_id, who["analyst"], at, reason=payload["reason"])
            else:
                hold = hold_transition(conn, hold.id, step["event"],
                                       who[EVENTS[step["event"]].role], at,
                                       expected_version=hold.version, payload=payload)
        outcome = item.get("outcome")
        if outcome == "close":
            transition(conn, case_id, "approve_close", who["analyst"], reason=item["reason"],
                       expected_version=version)
        elif outcome in ("sign_off", "return"):
            case = transition(conn, case_id, "approve_escalate", who["analyst"],
                              expected_version=version)
            transition(conn, case_id, "sign_off" if outcome == "sign_off" else "return_str",
                       who["reviewer"], reason=item.get("reason"), expected_version=case.version)


def fill(conn: psycopg.Connection, plan: list[dict], *, apply: bool = False,
         clock: Clock | None = None) -> list[dict]:
    clock = clock or DemoClock(conn)
    who = actors(conn)
    out = []
    for item in plan:
        case_id, version, verdict = check(conn, item)
        if verdict == "ok" and apply:
            apply_item(conn, item, case_id, version, who, clock)
            verdict = "applied"
        out.append({"case_id": case_id, "label": item["label"], "result": verdict})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.fill_demo_tabs",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--apply", action="store_true", help="write; without it, only check")
    args = parser.parse_args(argv)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    with db.connect(autocommit=True) as conn:
        out = fill(conn, plan, apply=args.apply)
    print(json.dumps(out, indent=1))
    return 0 if all(r["result"] in ("ok", "done", "applied") for r in out) else 1


if __name__ == "__main__":
    sys.exit(main())
