"""Task 5.2: STR draft content and HTML rendering."""

from __future__ import annotations

import re

from fraudlens.workflow.str_draft import build_str, render_str_html
from tests.p5_seed import (
    COUNTERPARTY,
    COUNTERPARTY_ALIAS,
    SUBJECT,
    SUBJECT_ALIAS,
    add_case,
    add_user,
)

SEVEN_DAYS = re.compile(r"\b(7|seven)\s+(working\s+)?days?\b", re.IGNORECASE)


def test_str_contains_unmasked_accounts_and_promptly_wording(conn):
    case_id = add_case(conn)
    draft = build_str(conn, case_id, add_user(conn, "analyst"))
    text = draft.model_dump_json()
    html = render_str_html(draft)
    for out in (text, html):
        assert SUBJECT in out and COUNTERPARTY in out
        assert SUBJECT_ALIAS not in out and COUNTERPARTY_ALIAS not in out
        assert "promptly" in out
        assert "Rule 8(2)" in out
    assert [a.account_key for a in draft.subject_accounts][0] == SUBJECT
    assert draft.typology == "FAN-IN"
    assert [c.clause_id for c in draft.citations] == ["PMLR2005:R8(2)"]
    assert draft.transactions and draft.transactions[0].reference
    assert "[Principal Officer" in html


def test_str_never_says_seven_days(conn):
    case_id = add_case(conn)
    draft = build_str(conn, case_id, add_user(conn, "analyst"))
    assert not SEVEN_DAYS.search(draft.model_dump_json())
    assert not SEVEN_DAYS.search(render_str_html(draft))


def test_html_escapes_report_text(conn):
    from tests.p5_seed import report_body

    body = report_body()
    body["summary"] = "<script>alert(1)</script> moved funds"
    case_id = add_case(conn, body=body)
    html = render_str_html(build_str(conn, case_id, add_user(conn, "analyst")))
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_kyc_fields_are_unmasked(conn):
    from tests.p5_seed import report_body

    body = report_body()
    body["kyc_mismatch"]["observed"] = f"funds forwarded to {COUNTERPARTY_ALIAS}"
    case_id = add_case(conn, body=body)
    draft = build_str(conn, case_id, add_user(conn, "analyst"))
    assert COUNTERPARTY_ALIAS not in draft.grounds_of_suspicion
    assert COUNTERPARTY in draft.grounds_of_suspicion


def test_only_accounts_named_in_the_report_are_listed(conn):
    """Accounts the tools masked but the report never names are not reported to FIU-IND."""
    case_id = add_case(conn)
    conn.execute("INSERT INTO pseudonyms (case_id, alias, account_key)"
                 " VALUES (%s, 'ACC-ZZZZ', '0999:UNRELATED')", [case_id])
    draft = build_str(conn, case_id, add_user(conn, "analyst"))
    keys = [a.account_key for a in draft.subject_accounts]
    assert keys == [SUBJECT, COUNTERPARTY]
    assert "0999:UNRELATED" not in render_str_html(draft)
