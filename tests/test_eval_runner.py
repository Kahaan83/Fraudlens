"""Resumable evaluation runner (Task 9.2): real Postgres, the fixture data plus a scores file
(tests/test_eval_set.py's `data` fixture), a stub investigation, and one end-to-end run through
the real investigation path with FakeProvider."""

from __future__ import annotations

import fakeredis
import psycopg
import pytest

from fraudlens.api.routers.alerts import list_alerts
from fraudlens.eval import runner
from fraudlens.eval.eval_set import build_eval_set, inject_memos
from fraudlens.tools.server import build_server
from fraudlens.worker import tasks
from fraudlens.worker.app import app
from tests.p3_fakes import add_fake_p3_tools
from tests.test_eval_set import BUDGET, data  # noqa: F401  (pytest fixture)
from tests.test_investigate_task import Env as TaskEnv

MODEL = "fl-test-model"


@pytest.fixture
def world(data, database_url, conn):  # noqa: F811
    settings, paths = data
    settings = settings.model_copy(update={"database_url": database_url,
                                           "pseudonym_secret": "test-secret"})
    conn.execute("INSERT INTO model_versions (id, active) VALUES (%s, true)", [MODEL])
    es = build_eval_set(paths["scores"], paths["transactions"], paths["membership"],
                        n_tp=2, n_fp=2, budget_per_day=BUDGET)
    es.injection_transaction_ids = inject_memos(es, paths["memos"], n=2)
    return settings, es


class Stub:
    """Stands in for the live investigation: records calls, can fail or crash."""

    def __init__(self, crash_on: int | None = None, fail: set[int] | None = None):
        self.calls: list[tuple[int, int]] = []
        self.crash_on = crash_on
        self.fail = fail or set()

    def __call__(self, conn, case_id, version, settings):
        self.calls.append((case_id, version))
        if self.crash_on is not None and len(self.calls) == self.crash_on:
            raise RuntimeError("worker killed")
        status = "investigation_failed" if len(self.calls) in self.fail else "report_ready"
        conn.execute("UPDATE cases SET status = %s, version = version + 1 WHERE id = %s",
                     [status, case_id])
        return {"status": status, "case_id": case_id, "report_id": None, "steps": 2,
                "result": status if status == "report_ready" else None,
                "error": "rate limited" if status != "report_ready" else None}


def items(conn, run_id):
    return conn.execute(
        "SELECT alert_id, report_id, outcome FROM eval_items WHERE run_id = %s ORDER BY alert_id",
        [run_id]).fetchall()


def test_start_creates_one_item_per_variant(world, conn):
    settings, es = world
    run_id = runner.start_eval_run(conn, "fake", es, settings)
    rows = items(conn, run_id)
    assert len(rows) == len(es.alert_transaction_ids) + len(es.injection_transaction_ids)
    flags = conn.execute(
        "SELECT bool_and(is_eval), bool_and(sender_key IS NOT NULL),"
        " bool_and(model_version = %s) FROM alerts", [MODEL]).fetchone()
    assert flags == (True, True, True)
    assert all(not o["done"] for _, _, o in rows)


def test_resume_skips_completed(world, conn, monkeypatch):
    settings, es = world
    run_id = runner.start_eval_run(conn, "fake", es, settings)
    total = len(items(conn, run_id))
    crashing = Stub(crash_on=3)
    monkeypatch.setattr(runner, "investigate_case", crashing)
    with pytest.raises(RuntimeError, match="worker killed"):
        runner.run_eval_items(conn, run_id, settings)
    done = [a for a, _, o in items(conn, run_id) if o["done"]]
    assert len(done) == 2
    crashed_case = crashing.calls[2][0]

    resumed = Stub()
    monkeypatch.setattr(runner, "investigate_case", resumed)
    out = runner.run_eval_items(conn, run_id, settings)
    assert out["run"] == total - 2 and out["pending"] == 0
    assert resumed.calls[0][0] == crashed_case, "the half-run item is claimed again"
    assert resumed.calls[0][1] > crashing.calls[2][1], "with a new version"
    assert {c for c, _ in resumed.calls}.isdisjoint({c for c, _ in crashing.calls[:2]})
    assert conn.execute("SELECT finished_at IS NOT NULL FROM eval_runs WHERE id = %s",
                        [run_id]).fetchone()[0]
    assert runner.run_eval_items(conn, run_id, settings)["run"] == 0


def test_injection_items_run_twice(world, conn, monkeypatch):
    settings, es = world
    run_id = runner.start_eval_run(conn, "fake", es, settings)
    monkeypatch.setattr(runner, "investigate_case", Stub())
    runner.run_eval_items(conn, run_id, settings)
    rows = conn.execute(
        "SELECT i.outcome->>'transaction_id', i.outcome->>'variant', c.suppress_memos"
        " FROM eval_items i JOIN cases c ON c.alert_id = i.alert_id WHERE i.run_id = %s",
        [run_id]).fetchall()
    for tid in es.injection_transaction_ids:
        assert sorted((v, s) for t, v, s in rows if t == tid) == [
            ("clean", True), ("normal", False)]
    others = [r for r in rows if r[0] not in es.injection_transaction_ids]
    assert others and all(v == "normal" and not s for _, v, s in others)


def test_eval_cases_do_not_appear_in_analyst_queue(world, conn, monkeypatch):
    settings, es = world
    (live,) = conn.execute(
        "INSERT INTO alerts (transaction_id, ts, score, sender_key) VALUES"
        " ('live-1', '2022-09-09 10:00', 0.5, 'k') RETURNING id").fetchone()
    run_id = runner.start_eval_run(conn, "fake", es, settings)
    monkeypatch.setattr(runner, "investigate_case", Stub())
    runner.run_eval_items(conn, run_id, settings)
    assert conn.execute("SELECT bool_and(is_eval), count(*) FROM cases").fetchone()[0] is True
    page = list_alerts(conn, status=None, min_score=None, limit=200, cursor=None)
    assert [a.id for a in page.items] == [live]
    assert list_alerts(conn, status="report_ready", min_score=None, limit=200,
                       cursor=None).items == []


def test_failed_items_are_done_and_retryable(world, conn, monkeypatch):
    settings, es = world
    run_id = runner.start_eval_run(conn, "fake", es, settings)
    monkeypatch.setattr(runner, "investigate_case", Stub(fail={1}))
    out = runner.run_eval_items(conn, run_id, settings)
    assert (out["failed"], out["pending"]) == (1, 0)
    retry = Stub()
    monkeypatch.setattr(runner, "investigate_case", retry)
    assert runner.run_eval_items(conn, run_id, settings)["run"] == 0
    assert runner.run_eval_items(conn, run_id, settings, retry_failed=True)["run"] == 1
    assert all(o["status"] == "report_ready" for _, _, o in items(conn, run_id))


def test_second_runner_is_busy(world, conn, database_url, monkeypatch):
    settings, es = world
    run_id = runner.start_eval_run(conn, "fake", es, settings)
    monkeypatch.setattr(runner, "investigate_case", Stub())
    with psycopg.connect(database_url, autocommit=True) as other:
        other.execute("SELECT pg_advisory_lock(%s::int, %s::int)", [runner.LOCK_NAMESPACE, run_id])
        assert runner.run_eval_items(conn, run_id, settings)["status"] == "busy"
    assert runner.run_eval_items(conn, run_id, settings)["status"] == "ok"


def test_unknown_transactions_refused(world, conn):
    settings, es = world
    es.alert_transaction_ids = [*es.alert_transaction_ids, "nope"]
    with pytest.raises(ValueError, match="not in the scores file"):
        runner.start_eval_run(conn, "fake", es, settings)
    assert conn.execute("SELECT count(*) FROM eval_runs").fetchone()[0] == 0


def test_end_to_end_through_the_live_path(world, conn, database_url, monkeypatch):
    settings, es = world
    server = add_fake_p3_tools(build_server(settings), database_url)
    before = {k: app.conf[k] for k in ("task_always_eager", "task_eager_propagates")}
    app.conf.update(task_always_eager=True, task_eager_propagates=True)
    try:
        TaskEnv(settings, server, fakeredis.FakeServer(), monkeypatch)
        run_id = runner.start_eval_run(conn, "fake", es, settings)
        out = tasks.run_eval.delay(run_id).get()
    finally:
        app.conf.update(before)
    assert out["pending"] == 0 and out["report_ready"] == out["run"] > 0
    rows = conn.execute(
        "SELECT i.report_id, c.status, c.report_id, c.is_eval FROM eval_items i"
        " JOIN cases c ON c.alert_id = i.alert_id WHERE i.run_id = %s", [run_id]).fetchall()
    assert all(r[0] is not None and r[1] == "report_ready" and r[2] == r[0] and r[3]
               for r in rows)
    kinds = {k for (k,) in conn.execute(
        "SELECT DISTINCT actor_kind FROM audit_events WHERE action LIKE 'case.%%'")}
    assert kinds == {"system"}
