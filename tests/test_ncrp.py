"""Task 7.2: NCRP referral pack (simulated) for a referred hold."""

from __future__ import annotations

import pytest

from fraudlens.workflow.holds import HoldNotFound
from fraudlens.workflow.ncrp import (
    HEADER,
    NotReferred,
    build_ncrp_pack,
    load_profile,
    render_ncrp_html,
)
from tests.p5_seed import COUNTERPARTY, COUNTERPARTY_ALIAS, SUBJECT, SUBJECT_ALIAS, add_user
from tests.p7_seed import MONDAY, FixedClock, placed_hold, referred_hold

SECTIONS = {"header", "scope_note", "hold_id", "case_id", "state", "generated_at", "account",
            "suspicious_transactions", "hold_timeline", "customer_explanation", "bank_decision",
            "report"}


def _pack(**overrides) -> dict:
    pack = {
        "header": HEADER, "scope_note": "banks only", "hold_id": 1, "case_id": 2,
        "state": "referred_ncrp", "generated_at": "2026-12-21T10:00:00+00:00",
        "account": {"account_key": "<script>alert(1)</script>", "holder_profile": None,
                    "hold_placed_at": None, "customer_notified_at": None},
        "suspicious_transactions": {
            "alerted": {"alert_id": 1, "transaction_id": "T-1", "ts": "2022-09-09T10:15:00",
                        "score": 0.9, "rule_ids": ["R1"]},
            "summary": "a & b", "events": [{"ts": "t", "event": "<b>x</b>",
                                            "evidence_ref": None}]},
        "hold_timeline": [{"ts": "t", "event": "propose", "by": "a@x", "details": {"reason": "r"}}],
        "customer_explanation": {"text": None, "due": None, "received_at": None},
        "bank_decision": {"decision": "refer", "reason": "<i>", "referred_at": "t",
                          "earliest_release": "t"},
        "report": {"report_id": 1, "summary": "s", "typology": "FAN-IN",
                   "typology_rationale": "r", "citations": [
                       {"clause_id": "C:1", "quote": "q", "supports": "<s>"}]},
    }
    pack.update(overrides)
    return pack


def test_render_escapes_every_value():
    page = render_ncrp_html(_pack())
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert "<b>x</b>" not in page and "<i>" not in page
    assert "SIMULATED referral for NCRP-CFCFRMS" in page
    assert "No explanation received" in page
    assert "No KYC profile on file" in page


def test_load_profile_reads_fixture(fixture_settings):
    assert load_profile("2:212:C1")["occupation_or_business"] == "Textile exporter"
    assert load_profile("no-such-account") is None


# ---------------------------------------------------------------------------------- DB tests


@pytest.fixture
def people(conn):
    return {role: add_user(conn, role) for role in ("analyst", "reviewer", "admin")}


def test_pack_has_required_sections(conn, people):
    clock = FixedClock(MONDAY)
    hold = referred_hold(conn, people, clock)
    profile = {"account_key": SUBJECT, "entity_type": "individual",
               "occupation_or_business": "Student", "declared_annual_band": "B1",
               "risk_rating": "low", "opened_on": "2021-01-01"}
    pack = build_ncrp_pack(conn, hold.id, profile_lookup=lambda key: profile
                           if key == SUBJECT else None)

    assert set(pack) == SECTIONS
    assert pack["header"] == HEADER and "SIMULATED" in pack["header"]
    assert pack["account"]["account_key"] == SUBJECT  # unmasked
    assert pack["account"]["holder_profile"] == profile
    tx = pack["suspicious_transactions"]
    assert tx["alerted"]["rule_ids"] == ["R1"]
    assert SUBJECT in tx["summary"] and COUNTERPARTY in tx["summary"]
    assert SUBJECT_ALIAS not in tx["summary"] and COUNTERPARTY_ALIAS not in str(tx["events"])
    assert [e["event"] for e in pack["hold_timeline"]] == [
        "propose", "approve", "place_and_notify", "record_explanation", "decide_refer"]
    assert pack["hold_timeline"][0]["by"] == people["analyst"].email
    assert pack["customer_explanation"]["text"] == "Money was from my cousin."
    decision = pack["bank_decision"]
    assert decision["decision"] == "refer"
    assert decision["reason"] == "explanation does not match the inflows"
    assert decision["earliest_release"] is not None
    assert pack["report"]["typology"] == "FAN-IN"
    assert pack["report"]["citations"][0]["clause_id"] == "PMLR2005:R8(2)"

    page = render_ncrp_html(pack)
    assert SUBJECT in page and "Student" in page and "Money was from my cousin." in page


def test_pack_only_after_refer(conn, people):
    clock = FixedClock(MONDAY)
    hold = placed_hold(conn, people, clock)
    with pytest.raises(NotReferred):
        build_ncrp_pack(conn, hold.id, profile_lookup=lambda key: None)
    with pytest.raises(HoldNotFound):
        build_ncrp_pack(conn, hold.id + 999, profile_lookup=lambda key: None)
