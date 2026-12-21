"""Case state machine for human decisions (spec §5.8).

    report_ready --approve_escalate--> str_draft --sign_off--> str_signed_off
                 --approve_close-----> closed      --return_str--> report_ready
                 --reject------------> investigating (rerun) | closed

Only people in ``app_users`` move a case, and their role is re-read from the table inside the
transaction. Every transition locks the case row, checks ``expected_version`` (so a double click or
a second tab gets ``VersionConflict``), writes a ``decisions`` row and an audit event, and bumps
``version``. Four-eyes: whoever prepared the STR cannot sign it off.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from fraudlens.agent.report_schema import CaseReport
from fraudlens.api.auth import User
from fraudlens.audit import log as audit
from fraudlens.corpus.citations import check_citations
from fraudlens.workflow.str_draft import build_str

log = logging.getLogger(__name__)

Action = Literal["approve_escalate", "approve_close", "reject", "sign_off", "return_str"]


@dataclass(frozen=True)
class Rule:
    role: str
    from_status: str
    to_status: str  # reject's target depends on `rerun`


ACTIONS: dict[str, Rule] = {
    "approve_escalate": Rule("analyst", "report_ready", "str_draft"),
    "approve_close": Rule("analyst", "report_ready", "closed"),
    "reject": Rule("analyst", "report_ready", "investigating"),
    "sign_off": Rule("reviewer", "str_draft", "str_signed_off"),
    "return_str": Rule("reviewer", "str_draft", "report_ready"),
}
REASON_REQUIRED = frozenset({"approve_close", "reject", "return_str"})


class WorkflowError(Exception):
    """Base class; the API maps each subclass to an HTTP status."""


class CaseNotFound(WorkflowError):
    pass


class Forbidden(WorkflowError):
    pass


class InvalidTransition(WorkflowError):
    pass


class ReasonRequired(InvalidTransition):
    pass


class FourEyesViolation(WorkflowError):
    pass


class VersionConflict(WorkflowError):
    pass


@dataclass(frozen=True)
class Case:
    id: int
    alert_id: int
    status: str
    version: int
    as_of: datetime | None
    subject_account_key: str | None
    updated_at: datetime
    report_id: int | None  # the report the status rests on; kept when a rerun fails


CASE_COLUMNS = "id, alert_id, status, version, as_of, subject_account_key, updated_at, report_id"


def get_case(conn: psycopg.Connection, case_id: int) -> Case | None:
    row = conn.execute(f"SELECT {CASE_COLUMNS} FROM cases WHERE id = %s", [case_id]).fetchone()
    return Case(*row) if row else None


EnqueueRun = Callable[[int, int], None]


def enqueue_claimed_run(case_id: int, version: int) -> None:
    """Ask the worker to investigate a case already claimed at `version`."""
    from fraudlens.worker.tasks import investigate_claimed

    investigate_claimed.delay(case_id, version)


def _enqueue_after_commit(enqueue: EnqueueRun | None, case: Case) -> None:
    try:
        (enqueue or enqueue_claimed_run)(case.id, case.version)
    except Exception:
        # The stale sweep marks it investigation_failed later, and the analyst can rerun it.
        log.exception("could not enqueue an investigation for case %s", case.id)


def claim_rerun(conn: psycopg.Connection, case_id: int, actor: User, *, expected_version: int,
                stale_after: int | None = None) -> Case:
    """Claim a case for a human-requested re-investigation (status -> investigating).

    The claim happens here, under the row lock and version check, so a double click gets
    VersionConflict instead of starting a second run. A live investigation is refused; one
    left stale by a dead worker may be taken over. The caller enqueues the run after this.
    """
    from fraudlens.config import get_settings
    from fraudlens.worker.tasks import RERUNNABLE, stale_after_s

    stale_s = stale_after if stale_after is not None else stale_after_s(get_settings())
    with conn.transaction():
        _check_actor(conn, actor, "analyst")
        row = conn.execute(
            "SELECT status, version, updated_at < now() - make_interval(secs => %s)"
            " FROM cases WHERE id = %s FOR UPDATE", [stale_s, case_id]).fetchone()
        if row is None:
            raise CaseNotFound(f"unknown case {case_id}")
        status, version, stale = row
        if version != expected_version:
            raise VersionConflict(
                f"case {case_id} is at version {version}, not {expected_version}")
        if status not in RERUNNABLE and not (status == "investigating" and stale):
            raise InvalidTransition(f"a case that is {status} cannot be re-investigated")
        case = Case(*conn.execute(
            "UPDATE cases SET status = 'investigating', version = version + 1,"
            f" updated_at = now() WHERE id = %s RETURNING {CASE_COLUMNS}",
            [case_id]).fetchone())
        audit.append(conn, actor=str(actor.id), actor_kind="user", action="case.rerun_requested",
                     entity="case", entity_id=str(case_id),
                     payload={"from": status, "to": "investigating", "version": case.version})
    return case


def _check_actor(conn: psycopg.Connection, actor: User, role: str) -> None:
    row = conn.execute("SELECT role FROM app_users WHERE id = %s", [actor.id]).fetchone()
    if row is None:
        raise Forbidden("only a FraudLens user can change a case")
    if row[0] != role:
        raise Forbidden(f"this action needs the {role} role")


def _escalate(conn: psycopg.Connection, case_id: int, actor: User,
              edited_body: dict | None) -> int:
    if edited_body is not None:
        try:
            edited = CaseReport.model_validate(edited_body)
        except ValidationError as e:
            raise InvalidTransition(f"edited report is invalid: {e.error_count()} errors") from e
        # Same guardrail as the agent's draft_report: current law, verbatim quotes only.
        if errors := check_citations(conn, edited.citations):
            kinds = ", ".join(f"{e.clause_id} ({e.kind})" for e in errors)
            raise InvalidTransition(f"edited report has bad citations: {kinds}")
    try:
        draft = build_str(conn, case_id, actor, report_body=edited_body)
    except (LookupError, ValueError) as e:  # no report, invalid report, or a stored body
        raise InvalidTransition(str(e)) from e  # that fails the schema (ValidationError)
    (str_id,) = conn.execute(
        "INSERT INTO strs (case_id, body, status, prepared_by) VALUES (%s, %s, 'draft', %s)"
        " ON CONFLICT (case_id) DO UPDATE SET body = EXCLUDED.body, status = 'draft',"
        " prepared_by = EXCLUDED.prepared_by, signed_off_by = NULL, created_at = now()"
        " RETURNING id",
        [case_id, Jsonb(draft.model_dump(mode="json")), actor.id]).fetchone()
    return str_id


def _str_for_review(conn: psycopg.Connection, case_id: int) -> tuple[int, UUID | None]:
    row = conn.execute("SELECT id, prepared_by FROM strs WHERE case_id = %s FOR UPDATE",
                       [case_id]).fetchone()
    if row is None:
        raise InvalidTransition("case has no STR draft")
    return row


def transition(
    conn: psycopg.Connection,
    case_id: int,
    action: Action,
    actor: User,
    *,
    reason: str | None = None,
    edited_body: dict | None = None,
    expected_version: int,
    rerun: bool = True,
    enqueue_rerun: EnqueueRun | None = None,
) -> Case:
    """Apply one human decision to a case and return the updated case."""
    rule = ACTIONS.get(action)
    if rule is None:
        raise InvalidTransition(f"unknown action {action!r}")
    reason = reason.strip() if reason else None
    with conn.transaction():
        _check_actor(conn, actor, rule.role)
        row = conn.execute("SELECT status, version FROM cases WHERE id = %s FOR UPDATE",
                           [case_id]).fetchone()
        if row is None:
            raise CaseNotFound(f"unknown case {case_id}")
        status, version = row
        if version != expected_version:
            raise VersionConflict(
                f"case {case_id} is at version {version}, not {expected_version}")
        if status != rule.from_status:
            raise InvalidTransition(f"cannot {action} a case that is {status}")
        if edited_body is not None and action != "approve_escalate":
            raise InvalidTransition("edited_body is only accepted with approve_escalate")
        if action in REASON_REQUIRED and not reason:
            raise ReasonRequired(f"{action} needs a reason")

        target = rule.to_status
        details: dict = {}
        if action == "reject" and not rerun:
            target = "closed"
        elif action == "approve_escalate":
            details["str_id"] = _escalate(conn, case_id, actor, edited_body)
        elif action in ("sign_off", "return_str"):
            str_id, prepared_by = _str_for_review(conn, case_id)
            details["str_id"] = str_id
            if action == "sign_off":
                if prepared_by == actor.id:
                    raise FourEyesViolation("the analyst who escalated cannot sign off the STR")
                conn.execute("UPDATE strs SET status = 'signed_off', signed_off_by = %s"
                             " WHERE id = %s", [actor.id, str_id])
            else:
                conn.execute("UPDATE strs SET status = 'returned' WHERE id = %s", [str_id])

        case = Case(*conn.execute(
            "UPDATE cases SET status = %s, version = version + 1, updated_at = now()"
            f" WHERE id = %s RETURNING {CASE_COLUMNS}", [target, case_id]).fetchone())
        (decision_id,) = conn.execute(
            "INSERT INTO decisions (case_id, actor, action, reason, edited_body)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            [case_id, actor.id, action, reason,
             Jsonb(edited_body) if edited_body is not None else None]).fetchone()
        audit.append(conn, actor=str(actor.id), actor_kind="user", action=f"case.{action}",
                     entity="case", entity_id=str(case_id),
                     payload={"from": status, "to": target, "decision_id": decision_id,
                              "version": case.version, "reason": reason,
                              "edited": edited_body is not None, **details})

    if target == "investigating":
        # This transaction made the claim (status investigating at case.version).
        _enqueue_after_commit(enqueue_rerun, case)
    return case
