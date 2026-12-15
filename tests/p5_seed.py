"""Seed rows for P5 workflow and API tests: users, an alert, a case with a report and aliases."""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from fraudlens.api.auth import User

SUBJECT = "0011:8000ABCD1"
COUNTERPARTY = "0222:8000EF012"
SUBJECT_ALIAS = "ACC-7F3A"
COUNTERPARTY_ALIAS = "ACC-QW2E"
AS_OF = datetime(2022, 9, 9, 10, 15)


def report_body(recommendation: str = "escalate") -> dict:
    return {
        "summary": f"{SUBJECT_ALIAS} received 14 small credits and forwarded them to "
        f"{COUNTERPARTY_ALIAS} within an hour.",
        "timeline": [
            {"ts": "2022-09-09T09:05:00", "event": f"14 credits into {SUBJECT_ALIAS}",
             "evidence_ref": "tx:summary"},
            {"ts": "2022-09-09T10:15:00",
             "event": f"{SUBJECT_ALIAS} sends 9,800 US Dollar to {COUNTERPARTY_ALIAS}",
             "evidence_ref": "tx:T-1"},
        ],
        "network": {"nodes": [SUBJECT_ALIAS, COUNTERPARTY_ALIAS],
                    "edges": [[SUBJECT_ALIAS, COUNTERPARTY_ALIAS]],
                    "highlighted_patterns": ["FAN-IN"]},
        "typology": "FAN-IN",
        "typology_rationale": "Many small inbound credits gathered then moved on.",
        "kyc_mismatch": {"observed": "turnover 40x declared", "declared": "B1 band",
                         "assessment": "inconsistent with profile"},
        "citations": [{"clause_id": "PMLR2005:R8(2)",
                       "quote": "furnish the information promptly",
                       "supports": "STR timing"}],
        "recommendation": recommendation,
        "mule_hold_suggested": False,
        "confidence": "high",
        "confidence_score": 0.8,
        "evidence_refs": ["tx:T-1"],
    }


def add_user(conn, role: str) -> User:
    user_id = uuid.uuid4()
    email = f"{role}-{user_id.hex[:6]}@example.test"
    conn.execute("INSERT INTO app_users (id, email, role) VALUES (%s, %s, %s)",
                 [user_id, email, role])
    return User(id=user_id, email=email, role=role)


def seed_corpus(conn) -> None:
    """The one clause the seed report cites, so citation checks pass."""
    conn.execute(
        "INSERT INTO regulation_docs (doc_id, title, issuer, number, date, url, status)"
        " VALUES ('PMLR2005', 'PML (Maintenance of Records) Rules, 2005', 'MoF', 'GSR 444(E)',"
        " '2005-07-01', 'https://example.test/pmlr', 'current') ON CONFLICT DO NOTHING")
    conn.execute(
        "INSERT INTO regulation_chunks (clause_id, doc_id, clause_no, text, status, embedding)"
        " VALUES ('PMLR2005:R8(2)', 'PMLR2005', '8(2)', 'The reporting entity shall furnish"
        " the information promptly to the Director.', 'current',"
        " array_fill(0::real, ARRAY[384])::vector) ON CONFLICT DO NOTHING")


def add_case(conn, status: str = "report_ready", *, version: int = 3,
             body: dict | None = None) -> int:
    """An alert plus its case in `status`, one valid report and the subject's aliases."""
    seed_corpus(conn)
    tx = f"T-{uuid.uuid4().hex[:8]}"
    (alert_id,) = conn.execute(
        "INSERT INTO alerts (transaction_id, ts, score, rule_ids, sender_key)"
        " VALUES (%s, %s, 0.93, '{R1}', %s) RETURNING id", [tx, AS_OF, SUBJECT]).fetchone()
    (case_id,) = conn.execute(
        "INSERT INTO cases (alert_id, status, version, as_of, subject_account_key)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING id",
        [alert_id, status, version, AS_OF, SUBJECT]).fetchone()
    conn.execute(
        "INSERT INTO reports (case_id, body, prompt_version, provider, model, valid)"
        " VALUES (%s, %s::jsonb, 'v1', 'fake', 'fake-1', true)",
        [case_id, json.dumps(body or report_body())])
    conn.execute(
        "INSERT INTO pseudonyms (case_id, alias, account_key) VALUES (%s, %s, %s), (%s, %s, %s)",
        [case_id, SUBJECT_ALIAS, SUBJECT, case_id, COUNTERPARTY_ALIAS, COUNTERPARTY])
    return case_id


def case_state(conn, case_id: int) -> tuple[str, int]:
    return conn.execute("SELECT status, version FROM cases WHERE id = %s", [case_id]).fetchone()
