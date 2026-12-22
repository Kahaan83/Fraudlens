"""Filling the demo tabs: the committed plan walks cases and holds through the real workflow
(DB tests: confirm in CI)."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from fraudlens.audit.log import verify_chain
from fraudlens.workflow.holds import IST, tick
from scripts.fill_demo_tabs import PLAN, fill
from tests.p5_seed import add_case, add_user, report_body
from tests.p7_seed import FixedClock

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=IST)


@pytest.fixture
def people(conn):
    return {role: add_user(conn, role) for role in ("analyst", "reviewer", "admin")}


def plan_with_cases(conn, plan):
    """Give every plan item a case whose report agrees with it, as after a real investigation."""
    cases = []
    for item in plan:
        body = report_body("close" if item.get("outcome") == "close" else "escalate")
        body["mule_hold_suggested"] = bool(item.get("hold"))
        case_id = add_case(conn, body=body)
        conn.execute("UPDATE cases SET report_id = (SELECT id FROM reports WHERE case_id = %s)"
                     " WHERE id = %s", [case_id, case_id])
        conn.execute("UPDATE alerts SET transaction_id = %s WHERE id ="
                     " (SELECT alert_id FROM cases WHERE id = %s)",
                     [item["transaction_id"], case_id])
        cases.append(case_id)
    return cases


def snapshot(conn):
    return [conn.execute(f"SELECT * FROM {t} ORDER BY id").fetchall()
            for t in ("cases", "strs", "holds", "decisions", "audit_events")]


def test_committed_plan_fills_every_tab_once(conn, people):
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    cases = plan_with_cases(conn, plan)
    clock = FixedClock(NOW)
    before = snapshot(conn)
    assert {r["result"] for r in fill(conn, plan, clock=clock)} == {"ok"}
    assert snapshot(conn) == before, "without --apply nothing is written"

    assert {r["result"] for r in fill(conn, plan, apply=True, clock=clock)} == {"applied"}
    tick(conn, clock)
    states = {r[0] for r in conn.execute("SELECT state FROM holds")}
    assert states == {"senior_approved", "awaiting_explanation", "explanation_overdue",
                      "under_decision", "referred_ncrp", "released", "archived"}
    assert {r[0] for r in conn.execute("SELECT status FROM strs")} == {"signed_off", "returned"}
    assert {r[0] for r in conn.execute("SELECT status FROM cases")} == {
        "report_ready", "closed", "str_signed_off"}
    assert conn.execute("SELECT count(*) FROM audit_events WHERE action = 'demo.seeded'"
                        ).fetchone() == (len(cases),)
    assert verify_chain(conn).ok

    after = snapshot(conn)
    assert {r["result"] for r in fill(conn, plan, apply=True, clock=clock)} == {"done"}
    assert snapshot(conn) == after, "a second run changes nothing"


def test_plan_never_contradicts_the_report(conn, people):
    plan = [{"transaction_id": "tx-close", "label": "x", "outcome": "close", "reason": "r"},
            {"transaction_id": "tx-hold", "label": "y",
             "hold": [{"event": "propose", "days_ago": 1, "payload": {"reason": "r"}}]},
            {"transaction_id": "tx-none", "label": "z", "outcome": "close", "reason": "r"}]
    cases = plan_with_cases(conn, plan[:2])
    conn.execute("UPDATE reports SET body = jsonb_set(jsonb_set(body, '{recommendation}',"
                 " '\"escalate\"'), '{mule_hold_suggested}', 'false')")
    before = snapshot(conn)
    out = fill(conn, plan, apply=True, clock=FixedClock(NOW))
    assert [r["case_id"] for r in out] == [*cases, None]
    assert "says escalate" in out[0]["result"]
    assert "does not suggest" in out[1]["result"]
    assert "investigate the alert first" in out[2]["result"]
    assert snapshot(conn) == before
