"""Task 5.2: case state machine with four-eyes and optimistic locking."""

from __future__ import annotations

import uuid

import pytest

from fraudlens.api.auth import User
from fraudlens.workflow.cases import (
    ACTIONS,
    Forbidden,
    FourEyesViolation,
    InvalidTransition,
    ReasonRequired,
    VersionConflict,
    claim_rerun,
    transition,
)
from tests.p5_seed import add_case, add_user, case_state

STATUSES = ["new", "investigating", "investigation_failed", "report_ready", "str_draft",
            "str_signed_off", "closed"]
ALLOWED = {
    ("approve_escalate", "report_ready"): "str_draft",
    ("approve_close", "report_ready"): "closed",
    ("reject", "report_ready"): "investigating",
    ("sign_off", "str_draft"): "str_signed_off",
    ("return_str", "str_draft"): "report_ready",
}
ROLE_FOR = {"approve_escalate": "analyst", "approve_close": "analyst", "reject": "analyst",
            "sign_off": "reviewer", "return_str": "reviewer"}


@pytest.fixture
def reruns():
    return []


def act(conn, case_id, action, actor, reruns, **kwargs):
    kwargs.setdefault("expected_version", case_state(conn, case_id)[1])
    kwargs.setdefault("reason", "checked the evidence")
    return transition(conn, case_id, action, actor,
                      enqueue_rerun=lambda c, v: reruns.append(c), **kwargs)


def escalated_case(conn, reruns):
    """A case an analyst has escalated, so it is in str_draft with an STR."""
    analyst = add_user(conn, "analyst")
    case_id = add_case(conn)
    act(conn, case_id, "approve_escalate", analyst, reruns)
    return case_id, analyst


def test_actions_are_the_five_known():
    assert set(ACTIONS) == set(ROLE_FOR)


@pytest.mark.parametrize("status", STATUSES)
@pytest.mark.parametrize("action", sorted(ROLE_FOR))
def test_allowed_transitions_table(conn, reruns, action, status):
    if status == "str_draft":
        case_id, _ = escalated_case(conn, reruns)
    else:
        case_id = add_case(conn, status)
    actor = add_user(conn, ROLE_FOR[action])
    before_version = case_state(conn, case_id)[1]
    target = ALLOWED.get((action, status))
    if target is None:
        with pytest.raises(InvalidTransition):
            act(conn, case_id, action, actor, reruns)
        assert case_state(conn, case_id) == (status, before_version)
        return
    case = act(conn, case_id, action, actor, reruns)
    assert (case.status, case.version) == (target, before_version + 1)
    assert case_state(conn, case_id) == (target, before_version + 1)
    decision = conn.execute(
        "SELECT actor, action FROM decisions WHERE case_id = %s ORDER BY id DESC LIMIT 1",
        [case_id]).fetchone()
    assert decision == (actor.id, action)
    audit = conn.execute(
        "SELECT actor, actor_kind, payload->>'from', payload->>'to' FROM audit_events"
        " WHERE entity = 'case' AND entity_id = %s AND action = %s",
        [str(case_id), f"case.{action}"]).fetchone()
    assert audit == (str(actor.id), "user", status, target)


def test_reject_can_close_instead_of_rerun(conn, reruns):
    case_id = add_case(conn)
    case = act(conn, case_id, "reject", add_user(conn, "analyst"), reruns, rerun=False)
    assert case.status == "closed"
    assert reruns == []


def test_reject_enqueues_a_rerun(conn, reruns):
    case_id = add_case(conn)
    act(conn, case_id, "reject", add_user(conn, "analyst"), reruns)
    assert reruns == [case_id]


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_close_requires_reason(conn, reruns, reason):
    case_id = add_case(conn)
    with pytest.raises(ReasonRequired):
        act(conn, case_id, "approve_close", add_user(conn, "analyst"), reruns, reason=reason)
    assert case_state(conn, case_id)[0] == "report_ready"


def test_wrong_role_is_forbidden(conn, reruns):
    case_id = add_case(conn)
    with pytest.raises(Forbidden):
        act(conn, case_id, "approve_escalate", add_user(conn, "reviewer"), reruns)


def test_four_eyes_blocks_same_user_sign_off(conn, reruns):
    case_id, analyst = escalated_case(conn, reruns)
    # The same person, later given the reviewer role, still cannot sign off their own STR.
    conn.execute("UPDATE app_users SET role = 'reviewer' WHERE id = %s", [analyst.id])
    same_person = User(id=analyst.id, email=analyst.email, role="reviewer")
    with pytest.raises(FourEyesViolation):
        act(conn, case_id, "sign_off", same_person, reruns)
    assert case_state(conn, case_id)[0] == "str_draft"
    case = act(conn, case_id, "sign_off", add_user(conn, "reviewer"), reruns)
    assert case.status == "str_signed_off"
    str_row = conn.execute("SELECT status, prepared_by, signed_off_by FROM strs"
                           " WHERE case_id = %s", [case_id]).fetchone()
    assert str_row[0] == "signed_off" and str_row[1] == analyst.id and str_row[2] != analyst.id


def test_concurrent_transition_conflicts(conn, reruns):
    case_id = add_case(conn)
    analyst = add_user(conn, "analyst")
    version = case_state(conn, case_id)[1]
    act(conn, case_id, "approve_close", analyst, reruns, expected_version=version)
    with pytest.raises(VersionConflict):
        act(conn, case_id, "approve_escalate", analyst, reruns, expected_version=version)
    assert case_state(conn, case_id) == ("closed", version + 1)
    assert conn.execute("SELECT count(*) FROM decisions WHERE case_id = %s",
                        [case_id]).fetchone()[0] == 1


def test_agent_actor_cannot_transition(conn, reruns):
    """Only a person in app_users can move a case; an agent or system identity cannot."""
    case_id = add_case(conn)
    agent = User(id=uuid.uuid4(), email="agent@fraudlens", role="analyst")
    with pytest.raises(Forbidden):
        act(conn, case_id, "approve_close", agent, reruns)
    assert case_state(conn, case_id)[0] == "report_ready"


def test_role_is_rechecked_against_app_users(conn, reruns):
    """A stale User object claiming a role the person no longer has is refused."""
    case_id = add_case(conn)
    analyst = add_user(conn, "analyst")
    conn.execute("UPDATE app_users SET role = 'reviewer' WHERE id = %s", [analyst.id])
    with pytest.raises(Forbidden):
        act(conn, case_id, "approve_close", analyst, reruns)


def test_return_then_re_escalate_rebuilds_str(conn, reruns):
    case_id, analyst = escalated_case(conn, reruns)
    act(conn, case_id, "return_str", add_user(conn, "reviewer"), reruns)
    assert conn.execute("SELECT status FROM strs WHERE case_id = %s",
                        [case_id]).fetchone()[0] == "returned"
    second = add_user(conn, "analyst")
    act(conn, case_id, "approve_escalate", second, reruns)
    row = conn.execute("SELECT status, prepared_by, signed_off_by FROM strs WHERE case_id = %s",
                       [case_id]).fetchone()
    assert row == ("draft", second.id, None)


def test_escalate_uses_the_analysts_edited_body(conn, reruns):
    from tests.p5_seed import report_body

    case_id = add_case(conn)
    edited = report_body()
    edited["summary"] = "Analyst rewrote the summary."
    act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns,
        edited_body=edited)
    body = conn.execute("SELECT body FROM strs WHERE case_id = %s", [case_id]).fetchone()[0]
    assert "Analyst rewrote the summary." in body["grounds_of_suspicion"]
    saved = conn.execute("SELECT edited_body FROM decisions WHERE case_id = %s",
                         [case_id]).fetchone()[0]
    assert saved["summary"] == "Analyst rewrote the summary."


def test_invalid_edited_body_is_rejected(conn, reruns):
    case_id = add_case(conn)
    with pytest.raises(InvalidTransition):
        act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns,
            edited_body={"summary": "missing everything else"})
    assert case_state(conn, case_id)[0] == "report_ready"


def test_edited_body_citations_are_checked(conn, reruns):
    """An analyst's edit cannot cite a clause the corpus does not hold (or a withdrawn one)."""
    from tests.p5_seed import report_body

    case_id = add_case(conn)
    edited = report_body()
    edited["citations"] = [{"clause_id": "RBI-KYC-MD-2016:38", "quote": "seven working days",
                            "supports": "timing"}]
    with pytest.raises(InvalidTransition, match="citation"):
        act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns,
            edited_body=edited)
    assert case_state(conn, case_id)[0] == "report_ready"


def test_edited_str_records_its_source(conn, reruns):
    from tests.p5_seed import report_body

    case_id = add_case(conn)
    act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns,
        edited_body=report_body())
    body = conn.execute("SELECT body FROM strs WHERE case_id = %s", [case_id]).fetchone()[0]
    assert body["source"] == "analyst_edit"


# --- re-investigation claims (review finding: double click started two runs)

def test_claim_rerun_bumps_version_and_enqueues_with_it(conn):
    case_id = add_case(conn)
    version = case_state(conn, case_id)[1]
    case = claim_rerun(conn, case_id, add_user(conn, "analyst"), expected_version=version)
    assert (case.status, case.version) == ("investigating", version + 1)


def test_claim_rerun_double_click_conflicts(conn):
    case_id = add_case(conn)
    analyst = add_user(conn, "analyst")
    version = case_state(conn, case_id)[1]
    claim_rerun(conn, case_id, analyst, expected_version=version)
    with pytest.raises(VersionConflict):
        claim_rerun(conn, case_id, analyst, expected_version=version)


def test_claim_rerun_refuses_live_investigation(conn):
    case_id = add_case(conn, "investigating")
    with pytest.raises(InvalidTransition):
        claim_rerun(conn, case_id, add_user(conn, "analyst"),
                    expected_version=case_state(conn, case_id)[1])


def test_claim_rerun_takes_over_a_stale_investigation(conn):
    case_id = add_case(conn, "investigating")
    conn.execute("UPDATE cases SET updated_at = now() - interval '2 days' WHERE id = %s",
                 [case_id])
    case = claim_rerun(conn, case_id, add_user(conn, "analyst"),
                       expected_version=case_state(conn, case_id)[1])
    assert case.status == "investigating"


@pytest.mark.parametrize("status", ["str_draft", "str_signed_off", "closed"])
def test_claim_rerun_refuses_decided_cases(conn, status):
    case_id = add_case(conn, status)
    with pytest.raises(InvalidTransition):
        claim_rerun(conn, case_id, add_user(conn, "analyst"),
                    expected_version=case_state(conn, case_id)[1])


def test_worker_rerun_does_not_steal_a_live_claim(conn):
    from fraudlens.worker.tasks import _claim_case

    case_id = add_case(conn, "investigating")
    version, reason = _claim_case(conn, case_id)
    assert version is None and "investigating" in reason


def test_finished_run_pins_its_report(conn):
    from fraudlens.worker.tasks import _finish_status

    case_id = add_case(conn, "investigating")
    report_id = conn.execute("SELECT id FROM reports WHERE case_id = %s",
                             [case_id]).fetchone()[0]
    version = case_state(conn, case_id)[1]
    assert _finish_status(conn, case_id, version, "report_ready", lambda e: None,
                          report_id=report_id)
    assert conn.execute("SELECT report_id FROM cases WHERE id = %s",
                        [case_id]).fetchone()[0] == report_id


def test_str_uses_the_pinned_report_not_a_later_one(conn, reruns):
    """A discarded run's late report must not become what the analyst approves."""
    import json

    from tests.p5_seed import report_body

    case_id = add_case(conn)
    pinned = conn.execute("SELECT id FROM reports WHERE case_id = %s", [case_id]).fetchone()[0]
    conn.execute("UPDATE cases SET report_id = %s WHERE id = %s", [pinned, case_id])
    late = report_body()
    late["summary"] = "LATE REPORT FROM A DISCARDED RUN"
    conn.execute("INSERT INTO reports (case_id, body, valid) VALUES (%s, %s::jsonb, true)",
                 [case_id, json.dumps(late)])
    act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns)
    body = conn.execute("SELECT body FROM strs WHERE case_id = %s", [case_id]).fetchone()[0]
    assert body["report_id"] == pinned
    assert "LATE REPORT" not in body["grounds_of_suspicion"]


# --- audit fixes (16 Dec 2026)

def test_escalating_an_invalid_report_is_refused(conn, reruns):
    """The loop's needs_more_info placeholder (valid=false) must not become an STR unedited."""
    case_id = add_case(conn)
    conn.execute("UPDATE reports SET valid = false WHERE case_id = %s", [case_id])
    with pytest.raises(InvalidTransition, match="not valid"):
        act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns)
    assert case_state(conn, case_id)[0] == "report_ready"


def test_an_edit_can_escalate_an_invalid_report(conn, reruns):
    from tests.p5_seed import report_body

    case_id = add_case(conn)
    conn.execute("UPDATE reports SET valid = false WHERE case_id = %s", [case_id])
    act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns,
        edited_body=report_body())
    assert case_state(conn, case_id)[0] == "str_draft"


def test_a_stored_body_that_fails_the_schema_is_a_workflow_error(conn, reruns):
    case_id = add_case(conn)
    conn.execute("UPDATE reports SET body = '{\"summary\": \"x\"}' WHERE case_id = %s",
                 [case_id])
    with pytest.raises(InvalidTransition):
        act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns)


def test_a_case_without_a_report_is_a_workflow_error(conn, reruns):
    case_id = add_case(conn)
    conn.execute("DELETE FROM reports WHERE case_id = %s", [case_id])
    with pytest.raises(InvalidTransition, match="no report"):
        act(conn, case_id, "approve_escalate", add_user(conn, "analyst"), reruns)


def test_edited_body_is_refused_outside_escalation(conn, reruns):
    from tests.p5_seed import report_body

    case_id = add_case(conn)
    with pytest.raises(InvalidTransition, match="edited_body"):
        act(conn, case_id, "approve_close", add_user(conn, "analyst"), reruns,
            edited_body=report_body())
    assert case_state(conn, case_id)[0] == "report_ready"
