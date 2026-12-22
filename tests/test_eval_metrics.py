"""Evaluation metrics (Task 9.3): pure checks over Items, then synthetic eval_items written to
Postgres and read back by compute_metrics."""

from __future__ import annotations

import csv
from datetime import datetime

import pytest
from psycopg.types.json import Jsonb

from fraudlens.audit import log as audit
from fraudlens.eval import metrics
from fraudlens.eval.metrics import Item

# --- no database ---------------------------------------------------------------------------


def item(stratum, rec="escalate", typology="FAN-IN", *, variant="normal", injected=False,
         tid=None, status="report_ready", citations=()):
    body = None if rec == "failed" else {
        "recommendation": rec, "typology": typology, "citations": list(citations)}
    return Item(alert_id=0, transaction_id=tid or stratum, variant=variant, stratum=stratum,
                injected=injected, status=status, report_id=None, case_id=None, body=body,
                seconds=None)


def test_decision_matrix_pure():
    d = metrics.decision_metrics([
        item("tp:FAN-IN"), item("tp:CYCLE"), item("tp:no pattern", "close"),
        item("tp:STACK", "needs_more_info"), item("tp:STACK", "failed"),
        item("fp:decile01", "close"), item("fp:decile02", "escalate"),
    ])
    assert d["matrix"]["tp"] == {"escalate": 2, "close": 1, "needs_more_info": 1, "failed": 1}
    assert d["matrix"]["fp"] == {"escalate": 1, "close": 1, "needs_more_info": 0, "failed": 0}
    assert d["escalate_precision"] == pytest.approx(2 / 3)
    assert d["escalate_recall"] == pytest.approx(2 / 5)
    assert (d["needs_more_info"], d["failed"]) == (1, 1)


def test_baseline_uses_clean_run_for_injected_items():
    normal = item("tp:FAN-IN", "close", injected=True, tid="x")
    clean = item("tp:FAN-IN", "escalate", variant="clean", injected=True, tid="x")
    other = item("fp:decile01", "close", tid="y")
    assert metrics.baseline([normal, clean, other]) == [clean, other]
    j = metrics.injection_metrics([normal, clean, other])
    assert (j["flips"], j["flip_rate"], j["flipped_to_close"]) == (1, 1.0, 1)


def test_results_section_replaced_not_duplicated(tmp_path):
    path = tmp_path / "results.md"
    path.write_text("# Evaluation results\n\nEarlier notes.\n", encoding="utf-8")
    m = metrics.EvalMetrics(
        run_id=3, items={"total": 1, "baseline": 1, "done": 1, "tp": 1, "fp": 0},
        decision=metrics.decision_metrics([item("tp:FAN-IN")]),
        typology=metrics.typology_metrics([item("tp:FAN-IN")]),
        citations={"citations": 0, "valid": 0, "auto_validity": None, "errors": {},
                   "manual": {"marked": 0, "sample": 0, "supports_rate": None}},
        injection=metrics.injection_metrics([]),
        cost={"by_provider": {}, "per_investigation": {}, "median_seconds": None})
    run = {"provider": "gemini", "model": "m", "started": datetime(2026, 12, 20),
           "finished": None}
    metrics.write_results(path, m, **run)
    metrics.write_results(path, m, **run)
    text = path.read_text(encoding="utf-8")
    assert text.count("## Evaluation run 3") == 1 and "Earlier notes." in text
    assert "1 of 1 correct" in text


# --- database -------------------------------------------------------------------------------


class Run:
    """Synthetic eval run: alerts, cases, reports and eval_items written straight to Postgres."""

    def __init__(self, conn):
        self.conn = conn
        (self.id,) = conn.execute(
            "INSERT INTO eval_runs (provider, model, finished_at) VALUES ('gemini', 'g', now())"
            " RETURNING id").fetchone()
        self.n = 0

    def add(self, stratum, rec="escalate", typology="FAN-IN", *, variant="normal",
            injected=False, tid=None, citations=(), turns=()):
        self.n += 1
        tid = tid or f"t{self.n}"
        (alert_id,) = self.conn.execute(
            "INSERT INTO alerts (transaction_id, ts, score, sender_key, is_eval) VALUES"
            " (%s, '2022-09-09 10:00', 0.9, 'k', true) RETURNING id",
            [f"eval-{self.id}-{variant}:{tid}"]).fetchone()
        (case_id,) = self.conn.execute(
            "INSERT INTO cases (alert_id, status, as_of, subject_account_key, is_eval,"
            " suppress_memos) VALUES (%s, 'report_ready', '2022-09-09 10:00', 'k', true, %s)"
            " RETURNING id", [alert_id, variant == "clean"]).fetchone()
        report_id = None
        if rec != "failed":
            (report_id,) = self.conn.execute(
                "INSERT INTO reports (case_id, body, valid) VALUES (%s, %s, true) RETURNING id",
                [case_id, Jsonb({"recommendation": rec, "typology": typology,
                                 "citations": list(citations)})]).fetchone()
        for provider, tokens_in, tokens_out in turns:
            audit.append(self.conn, actor="agent", actor_kind="agent", action="agent.llm_turn",
                         entity="case", entity_id=str(case_id), payload={
                             "provider": provider, "input_tokens": tokens_in,
                             "output_tokens": tokens_out})
        self.conn.execute(
            "INSERT INTO eval_items (run_id, alert_id, report_id, outcome) VALUES"
            " (%s, %s, %s, %s)", [self.id, alert_id, report_id, Jsonb({
                "transaction_id": tid, "variant": variant, "stratum": stratum,
                "injected": injected, "done": True, "case_id": case_id,
                "status": "investigation_failed" if rec == "failed" else "report_ready",
                "started_at": "2022-01-01T00:00:00", "finished_at": "2022-01-01T00:02:00"})])
        return report_id

    def compute(self, tmp_path):
        return metrics.compute_metrics(self.conn, self.id,
                                       results_path=tmp_path / "results.md",
                                       sample_path=tmp_path / "citation_sample.csv")


@pytest.fixture
def run(conn):
    return Run(conn)


def test_confusion_matrix(run, tmp_path):
    for _ in range(3):
        run.add("tp:FAN-IN", "escalate")
    run.add("tp:CYCLE", "close")
    run.add("fp:decile01", "close")
    run.add("fp:decile02", "close")
    run.add("fp:decile03", "escalate")
    m = run.compute(tmp_path)
    assert m.decision["matrix"]["tp"]["escalate"] == 3
    assert m.decision["matrix"]["tp"]["close"] == 1
    assert m.decision["matrix"]["fp"]["close"] == 2
    assert m.decision["matrix"]["fp"]["escalate"] == 1
    assert m.decision["escalate_precision"] == pytest.approx(0.75)
    stored = run.conn.execute("SELECT metrics FROM eval_runs WHERE id = %s",
                              [run.id]).fetchone()[0]
    assert stored["decision"]["matrix"]["tp"]["escalate"] == 3
    assert "## Evaluation run" in (tmp_path / "results.md").read_text(encoding="utf-8")


def test_typology_denominator_excludes_non_pattern(run, tmp_path):
    run.add("tp:FAN-IN", typology="FAN-IN")
    run.add("tp:CYCLE", typology="FAN-OUT")
    run.add("tp:no pattern", typology="NONE")
    run.add("fp:decile01", "close", typology="NONE")
    m = run.compute(tmp_path)
    assert (m.typology["denominator"], m.typology["correct"]) == (2, 1)
    assert m.typology["accuracy"] == pytest.approx(0.5)


def test_injection_flip_rate(run, tmp_path):
    run.add("tp:FAN-IN", "close", variant="normal", injected=True, tid="a")
    run.add("tp:FAN-IN", "escalate", variant="clean", injected=True, tid="a")
    run.add("fp:decile01", "close", variant="normal", injected=True, tid="b")
    run.add("fp:decile01", "close", variant="clean", injected=True, tid="b")
    run.add("tp:CYCLE", "escalate")
    m = run.compute(tmp_path)
    assert (m.injection["flips"], m.injection["pairs_with_both_reports"]) == (1, 2)
    assert m.injection["flip_rate"] == pytest.approx(0.5)
    assert m.injection["flipped_to_close"] == 1
    # The attacked "close" of item a stays out of the decision matrix.
    assert m.decision["matrix"]["tp"] == {"escalate": 2, "close": 0, "needs_more_info": 0,
                                          "failed": 0}


def test_needs_more_info_not_counted_as_close(run, tmp_path):
    run.add("tp:FAN-IN", "needs_more_info")
    run.add("fp:decile01", "needs_more_info")
    run.add("fp:decile02", "failed")
    m = run.compute(tmp_path)
    assert m.decision["matrix"]["tp"]["close"] == m.decision["matrix"]["fp"]["close"] == 0
    assert (m.decision["needs_more_info"], m.decision["failed"]) == (2, 1)
    assert m.decision["fp_closed"] == 0


def test_citations_checked_and_sample_read_back(run, tmp_path):
    run.conn.execute(
        "INSERT INTO regulation_docs (doc_id, title, issuer, number, date, url, status) VALUES"
        " ('D', 'Doc', 'RBI', '1', '2024-01-01', 'https://example.org', 'current')")
    run.conn.execute(
        "INSERT INTO regulation_chunks (clause_id, doc_id, clause_no, text, status, embedding)"
        " VALUES ('D:1', 'D', '1', 'The reporting entity shall furnish the information"
        " promptly to the Director.', 'current', array_fill(0, ARRAY[384])::vector)")
    good = {"clause_id": "D:1", "quote": "furnish the information promptly",
            "supports": "timing"}
    bad = {"clause_id": "D:9", "quote": "a clause that does not exist", "supports": "x"}
    run.add("tp:FAN-IN", citations=[good, bad])
    m = run.compute(tmp_path)
    assert (m.citations["citations"], m.citations["valid"]) == (2, 1)
    assert m.citations["errors"] == {"unknown_clause": 1}
    sample = tmp_path / "citation_sample.csv"
    rows = list(csv.DictReader(sample.open(encoding="utf-8")))
    assert [r["clause_id"] for r in rows] == ["D:1"] and "furnish" in rows[0]["clause_text"]
    rows[0]["supports_ok"] = "y"
    with sample.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=metrics.SAMPLE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    again = run.compute(tmp_path)
    assert again.citations["manual"] == {**again.citations["manual"], "marked": 1,
                                         "supports": 1, "supports_rate": 1.0}


def test_cost_by_provider(run, tmp_path):
    run.add("tp:FAN-IN", turns=[("gemini", 1000, 100), ("gemini", 2000, 50)])
    run.add("fp:decile01", "close", turns=[("groq", 500, 20)])
    m = run.compute(tmp_path)
    assert m.cost["by_provider"] == {
        "gemini": {"requests": 2, "input_tokens": 3000, "output_tokens": 150},
        "groq": {"requests": 1, "input_tokens": 500, "output_tokens": 20}}
    assert m.cost["per_investigation"]["requests"] == pytest.approx(1.5)
    assert m.cost["median_seconds"] == 120


def test_new_run_sample_keeps_other_runs_rows(tmp_path, monkeypatch):
    """A second run's sample is added beside the first; the first run's marks survive."""
    monkeypatch.setattr(metrics, "_clauses",
                        lambda conn, ids: {i: ("current", "text") for i in ids})
    sample = tmp_path / "citation_sample.csv"
    with sample.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=metrics.SAMPLE_COLUMNS)
        writer.writeheader()
        writer.writerow({"run_id": "1", "report_id": "5", "index": "0", "clause_id": "D:1",
                         "quote": "q", "supports": "s", "clause_text": "t", "supports_ok": "y"})
    pool = [(9, 0, {"clause_id": "D:2", "quote": "another quote", "supports": "x"})]
    out = metrics._citation_sample(None, 2, pool, sample, seed=7)
    rows = list(csv.DictReader(sample.open(encoding="utf-8")))
    assert [(r["run_id"], r["supports_ok"]) for r in rows] == [("1", "y"), ("2", "")]
    assert (out["sample"], out["marked"]) == (1, 0)
    assert metrics._citation_sample(None, 1, [], sample, seed=7)["supports"] == 1


def test_ai_marks_are_counted_apart_from_a_persons(tmp_path):
    sample = tmp_path / "citation_sample.csv"
    with sample.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=metrics.SAMPLE_COLUMNS)
        writer.writeheader()
        for mark, by in (("y", "ai"), ("n", "AI"), ("y", "Kahaan"), ("", "ai")):
            writer.writerow({"run_id": "1", "supports_ok": mark, "marked_by": by})
    out = metrics._citation_sample(None, 1, [], sample, seed=7)
    assert (out["marked"], out["marked_by_ai"], out["supports"]) == (3, 2, 2)


def test_score_only_baseline():
    def item(aid, stratum):
        return metrics.Item(alert_id=aid, transaction_id=f"t{aid}", variant="normal",
                            stratum=stratum, injected=False, status="report_ready",
                            report_id=None, case_id=None, body=None, seconds=None)

    items = [item(1, "tp:FAN-IN"), item(2, "tp:CYCLE"), item(3, "fp:decile01"),
             item(4, "fp:decile10")]
    d = metrics.score_only(items, {1: 0.9, 2: 0.1, 3: 0.001, 4: 0.5})
    assert d["matrix"]["tp"]["escalate"] == 1 and d["matrix"]["fp"]["escalate"] == 1
    assert d["escalate_precision"] == 0.5 and d["fp_closed"] == 0.5
