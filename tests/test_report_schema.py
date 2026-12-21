import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from fraudlens.agent.report_schema import CaseReport
from fraudlens.corpus.index import index_corpus
from fraudlens.corpus.search import FakeEmbedder
from fraudlens.tools.server import DESKTOP_PROVIDER, build_server
from tests.test_tool_server import _case, call, list_tools

FIXTURE_MANIFEST = Path(__file__).parent / "fixtures" / "corpus" / "manifest.yaml"
QUOTE = "furnish the information promptly"


def report(**overrides) -> dict:
    body = {
        "summary": "Twelve small credits from new senders, then one large debit.",
        "timeline": [{"ts": "2022-09-10T09:00:00", "event": "12 credits", "evidence_ref": "1"}],
        "network": {"nodes": ["SUBJECT", "ACC-1"], "edges": [["ACC-1", "SUBJECT"]],
                    "highlighted_patterns": ["fan_in"]},
        "typology": "FAN-IN",
        "typology_rationale": "Twelve senders into one account within a day.",
        "kyc_mismatch": {"observed": "INR 9 lakh a day", "declared": "salary INR 40,000",
                         "assessment": "mismatch"},
        "citations": [{"clause_id": "PMLR2005:R8(2)", "quote": QUOTE,
                       "supports": "STR must be furnished promptly"}],
        "recommendation": "escalate",
        "mule_hold_suggested": True,
        "confidence": "medium",
        "confidence_score": 0.7,
        "evidence_refs": ["1"],
    }
    body.update(overrides)
    return body


# --- no database -------------------------------------------------------------------------

def test_valid_report_parses():
    assert CaseReport.model_validate(report()).typology == "FAN-IN"


def test_network_accepts_get_network_shapes_and_stores_strings():
    """Run 1 lost drafts to nodes sent as [alias, hop] and edges with numeric count/total."""
    import jsonschema

    net = {"nodes": [["SUBJECT", 0], "ACC-1"],
           "edges": [["ACC-1", "SUBJECT", "Euro", 14, 2909.55]], "highlighted_patterns": []}
    schema = CaseReport.model_json_schema()
    jsonschema.validate(report(network=net), schema)  # the loop checks this schema first
    parsed = CaseReport.model_validate(report(network=net)).network
    assert parsed.nodes == ["SUBJECT", "ACC-1"]
    assert parsed.edges == [["ACC-1", "SUBJECT", "Euro", "14", "2909.55"]]
    text_edge = {**net, "edges": ["ACC-6WM7 -> ACC-N67W (US Dollar, count: 1)"]}
    jsonschema.validate(report(network=text_edge), schema)
    assert CaseReport.model_validate(report(network=text_edge)).network.edges == [
        ["ACC-6WM7", "ACC-N67W"]]
    with pytest.raises(ValidationError):
        CaseReport.model_validate(report(network={**net, "edges": ["no aliases here"]}))


def test_escalate_requires_citation():
    with pytest.raises(ValidationError, match="escalate requires at least one citation"):
        CaseReport.model_validate(report(citations=[]))
    # Closing or asking for more information needs no citation.
    CaseReport.model_validate(report(citations=[], recommendation="close"))
    CaseReport.model_validate(report(citations=[], recommendation="needs_more_info"))


def test_typology_enum_enforced():
    with pytest.raises(ValidationError):
        CaseReport.model_validate(report(typology="LAYERING"))
    with pytest.raises(ValidationError):
        CaseReport.model_validate(report(typology="fan-in"))


def test_other_constraints():
    for bad in ({"confidence_score": 1.5}, {"confidence": "certain"},
                {"recommendation": "freeze"}):
        with pytest.raises(ValidationError):
            CaseReport.model_validate(report(**bad))
    long_quote = [{"clause_id": "PMLR2005:R8(2)", "quote": "x" * 301, "supports": "s"}]
    with pytest.raises(ValidationError):
        CaseReport.model_validate(report(citations=long_quote))


def test_schema_lists_every_field():
    schema = CaseReport.model_json_schema()
    assert set(schema["required"]) == {
        "summary", "timeline", "network", "typology", "typology_rationale", "kyc_mismatch",
        "citations", "recommendation", "mule_hold_suggested", "confidence", "confidence_score",
        "evidence_refs"}
    assert len(schema["properties"]["typology"]["enum"]) == 12  # 10 IBM + MULE, STRUCTURING


# --- database ----------------------------------------------------------------------------

@pytest.fixture
def server(fixture_settings, database_url, conn):
    index_corpus(conn, FIXTURE_MANIFEST, FakeEmbedder())
    settings = fixture_settings.model_copy(update={"pseudonym_secret": "x" * 32,
                                                   "database_url": database_url})
    return build_server(settings, embedder=FakeEmbedder())


@pytest.fixture
def case_id(conn):
    return _case(conn, None, "SUBJECT-KEY")


def saved(conn, report_id):
    return conn.execute("SELECT case_id, body, valid, errors FROM reports WHERE id = %s",
                        [report_id]).fetchone()


def test_draft_report_schema_is_case_report(server):
    tool = next(t for t in list_tools(server) if t.name == "draft_report")
    assert list(tool.input_schema["properties"]) == ["case_id", "report"]
    assert set(tool.input_schema["required"]) == {"case_id", "report"}


def test_draft_report_saves_valid_report(server, conn, case_id):
    result = call(server, "draft_report", {"case_id": case_id, "report": report()})
    assert not result.is_error, result.content[0].text
    out = json.loads(result.content[0].text)
    assert set(out) == {"report_id"}
    row = saved(conn, out["report_id"])
    assert row[0] == case_id and row[2] is True and row[3] == []
    assert row[1]["citations"][0]["clause_id"] == "PMLR2005:R8(2)"


def test_draft_report_returns_citation_errors_and_saves_invalid(server, conn, case_id):
    citations = [
        {"clause_id": "PMLR2005:R8(2)", "quote": QUOTE, "supports": "ok"},
        {"clause_id": "PMLR2005:R8(2)", "quote": "within seven working days", "supports": "x"},
        {"clause_id": "PMLR2005:R99", "quote": QUOTE, "supports": "x"},
    ]
    result = call(server, "draft_report", {"case_id": case_id,
                                           "report": report(citations=citations)})
    assert not result.is_error  # the model gets the errors as data, to fix and retry
    out = json.loads(result.content[0].text)
    assert [(e["index"], e["kind"]) for e in out["errors"]] == [
        (1, "quote_not_found"), (2, "unknown_clause")]
    assert set(out) == {"errors", "hint"} and "contiguous" in out["hint"]
    (valid, errors) = conn.execute(
        "SELECT valid, errors FROM reports WHERE case_id = %s", [case_id]).fetchone()
    assert valid is False and errors == out["errors"]


def test_draft_report_rejects_schema_violation_without_saving(server, conn, case_id):
    result = call(server, "draft_report", {"case_id": case_id,
                                           "report": report(citations=[])})
    assert result.is_error
    assert conn.execute("SELECT count(*) FROM reports").fetchone()[0] == 0


def test_draft_report_unknown_case(server, conn):
    result = call(server, "draft_report", {"case_id": 999999, "report": report()})
    assert result.is_error and "case" in result.content[0].text.lower()


def test_draft_report_leaves_provider_to_the_agent_loop_by_default(server, conn, case_id):
    result = call(server, "draft_report", {"case_id": case_id, "report": report()})
    report_id = json.loads(result.content[0].text)["report_id"]
    assert conn.execute("SELECT provider FROM reports WHERE id = %s",
                        [report_id]).fetchone() == (None,)


def test_draft_report_tags_desktop_reports(fixture_settings, database_url, conn, case_id):
    index_corpus(conn, FIXTURE_MANIFEST, FakeEmbedder())
    settings = fixture_settings.model_copy(update={"pseudonym_secret": "x" * 32,
                                                   "database_url": database_url})
    desktop = build_server(settings, embedder=FakeEmbedder(), report_provider=DESKTOP_PROVIDER)
    result = call(desktop, "draft_report", {"case_id": case_id, "report": report()})
    report_id = json.loads(result.content[0].text)["report_id"]
    assert conn.execute("SELECT provider FROM reports WHERE id = %s",
                        [report_id]).fetchone() == ("claude-desktop",)
    # A Desktop report is stored next to the case's report, never as it.
    assert conn.execute("SELECT report_id FROM cases WHERE id = %s",
                        [case_id]).fetchone() == (None,)


def test_draft_report_cannot_change_case_status(server, conn, case_id):
    before = conn.execute("SELECT status, updated_at FROM cases WHERE id = %s",
                          [case_id]).fetchone()
    call(server, "draft_report", {"case_id": case_id, "report": report()})
    call(server, "draft_report", {"case_id": case_id,
                                  "report": report(recommendation="close", citations=[])})
    after = conn.execute("SELECT status, updated_at FROM cases WHERE id = %s",
                         [case_id]).fetchone()
    assert after == before


def test_lift_nested_fields_moves_only_missing_top_level_fields():
    from fraudlens.agent.report_schema import lift_nested_fields

    body = report()
    nested = {k: v for k, v in body.items() if k not in ("summary", "typology")}
    nested["network"] = {**body["network"], "summary": body["summary"], "typology": "FAN-IN",
                         "confidence": "low", "colour": "red"}
    lifted = lift_nested_fields(nested)
    assert lifted["summary"] == body["summary"] and lifted["typology"] == "FAN-IN"
    assert lifted["confidence"] == "medium", "a field already at the top level wins"
    assert lifted["network"] == {**body["network"], "confidence": "low", "colour": "red"}
    assert CaseReport.model_validate(lifted).typology == "FAN-IN"
    assert lift_nested_fields(body) == body and lift_nested_fields("x") == "x"
