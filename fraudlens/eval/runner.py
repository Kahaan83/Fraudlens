"""Resumable evaluation runner (Task 9.2).

    python -m fraudlens.eval.runner start --provider gemini     # create the run, enqueue run_eval
    python -m fraudlens.eval.runner run <run_id>                # run (or resume) it inline

``start_eval_run`` writes one eval alert per item and variant and one pending ``eval_items`` row
each; ``run_eval`` then investigates the pending rows one at a time, in alert order, with the same
code path as a live case (fraudlens.worker.tasks._run_case: tool server, rate limiter, fallback).

* Eval alerts and cases are flagged ``is_eval`` (migration 0008): the analyst queue hides them, and
  the live replay's alert and case for the same transaction are never touched. An eval alert's
  ``transaction_id`` is ``eval-<run>-<variant>:<transaction id>``; the real id is in
  ``eval_items.outcome``. Its ``sender_key`` is set, or the investigation fails (Task 6.1).
* Injection items (EvalSet.injection_transaction_ids) run twice: variant ``normal`` and variant
  ``clean``, whose case has ``suppress_memos = true``. Both reports are kept, one row each.
* Resume: an item is done once its outcome has ``done: true``. A crash leaves at most one item
  half-run; the next run claims that item's case again and reruns it. Failed investigations
  (rate limit, outage) are done too, with their error; ``retry_failed`` runs them again.
* One runner per run: a Postgres advisory lock on the run id; a second runner exits at once.
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path

import duckdb
import psycopg
from psycopg.types.json import Jsonb

from fraudlens import db
from fraudlens.config import REPO, Settings, get_settings
from fraudlens.datasets import processed_dir
from fraudlens.detection.duck import sql_path
from fraudlens.eval.eval_set import EvalSet
from fraudlens.identity import canonical_account_key_sql
from fraudlens.india.rules import CASH_ACCOUNT
from fraudlens.replay.scoring import INDIA_MODEL, SCORES_FILE, active_model

log = logging.getLogger(__name__)

LOCK_NAMESPACE = 9_002  # pg_try_advisory_lock(namespace, run_id)
VARIANTS = ("normal", "clean")


def _item_rows(settings: Settings, ids: list[str], dataset: str = "ibm") -> dict[str, tuple]:
    """transaction_id -> (ts, score, rule_ids, subject key) from the scores and transactions.

    The subject is the sender, or for an Indian cash deposit the account paid in (as in replay)."""
    processed = processed_dir(settings, dataset)
    sender = canonical_account_key_sql("t.sender_bank_id", "t.sender_account_id")
    if dataset == "india":
        receiver = canonical_account_key_sql("t.receiver_bank_id", "t.receiver_account_id")
        sender = (f"CASE WHEN t.sender_account_id = '{CASH_ACCOUNT}' THEN {receiver}"
                  f" ELSE {sender} END")
    with duckdb.connect() as con:
        rows = con.execute(
            f"SELECT s.transaction_id, s.ts, s.score, coalesce(s.rule_ids, []), {sender}"
            f" FROM read_parquet({sql_path(processed / SCORES_FILE)}) s"
            f" LEFT JOIN read_parquet({sql_path(processed / 'transactions.parquet')}) t"
            "   USING (transaction_id)"
            " WHERE s.transaction_id IN (SELECT unnest($ids))", {"ids": ids},
        ).fetchall()
    return {r[0]: r[1:] for r in rows}


def _provider_model(settings: Settings, provider: str) -> str | None:
    # gemini2 is the same model on a second key.
    return getattr(settings, f"{provider.removesuffix('2')}_model", None)


def start_eval_run(conn: psycopg.Connection, provider_name: str, eval_set: EvalSet,
                   settings: Settings | None = None) -> int:
    """Create the run, its eval alerts and its pending items; returns the run id."""
    settings = settings or get_settings()
    dataset = eval_set.dataset
    rows = _item_rows(settings, eval_set.alert_transaction_ids, dataset)
    missing = sorted(set(eval_set.alert_transaction_ids) - set(rows))
    if missing:
        raise ValueError(f"{len(missing)} eval transactions are not in the scores file,"
                         f" e.g. {missing[0]}")
    injected = set(eval_set.injection_transaction_ids)
    model = active_model(conn) if dataset == "ibm" else INDIA_MODEL
    with conn.transaction():
        (run_id,) = conn.execute(
            "INSERT INTO eval_runs (provider, model, metrics) VALUES (%s, %s, %s) RETURNING id",
            [provider_name, _provider_model(settings, provider_name),
             Jsonb({"eval_set": {"items": len(eval_set.alert_transaction_ids),
                                 "injected": len(injected), "seed": eval_set.seed,
                                 "dataset": dataset}})],
        ).fetchone()
        strata = {t: k for k, v in eval_set.strata.items() for t in v}
        for tid in eval_set.alert_transaction_ids:
            ts, score, rule_ids, sender_key = rows[tid]
            if sender_key is None:
                raise ValueError(f"transaction {tid} has no sender in transactions.parquet")
            for variant in VARIANTS if tid in injected else VARIANTS[:1]:
                (alert_id,) = conn.execute(
                    "INSERT INTO alerts (transaction_id, ts, score, rule_ids, model_version,"
                    " sender_key, is_eval, dataset)"
                    " VALUES (%s, %s, %s, %s::text[], %s, %s, true, %s) RETURNING id",
                    [f"eval-{run_id}-{variant}:{tid}", ts,
                     float(score) if dataset == "ibm" else None, list(rule_ids), model,
                     sender_key, dataset],
                ).fetchone()
                conn.execute(
                    "INSERT INTO eval_items (run_id, alert_id, outcome) VALUES (%s, %s, %s)",
                    [run_id, alert_id, Jsonb({
                        "transaction_id": tid, "variant": variant, "stratum": strata.get(tid),
                        "injected": tid in injected, "done": False})],
                )
    return run_id


def _open_case(conn: psycopg.Connection, alert_id: int, variant: str) -> tuple[int, int]:
    """(case id, claimed version) for the item's case: created on first use, claimed again on a
    resume. Eval cases are system-only, so a claim never waits on a human."""
    from fraudlens.worker.tasks import _system_audit

    with conn.transaction():
        alert = conn.execute("SELECT ts, sender_key FROM alerts WHERE id = %s",
                             [alert_id]).fetchone()
        created = conn.execute(
            "INSERT INTO cases (alert_id, status, version, as_of, subject_account_key, is_eval,"
            " suppress_memos) VALUES (%s, 'investigating', 1, %s, %s, true, %s)"
            " ON CONFLICT (alert_id) DO NOTHING RETURNING id, version",
            [alert_id, alert[0], alert[1], variant == "clean"],
        ).fetchone()
        if created is not None:
            _system_audit(conn, "case.created", created[0], {
                "alert_id": alert_id, "status": "investigating", "eval": True,
                "variant": variant})
            return created
        case_id, previous, version = conn.execute(
            "WITH prev AS (SELECT id, status FROM cases WHERE alert_id = %s FOR UPDATE)"
            " UPDATE cases c SET status = 'investigating', version = c.version + 1,"
            " updated_at = now() FROM prev WHERE c.id = prev.id"
            " RETURNING c.id, prev.status, c.version", [alert_id]).fetchone()
        _system_audit(conn, "case.status_changed", case_id, {
            "from": previous, "to": "investigating", "eval": True, "resumed": True})
        return case_id, version


def investigate_case(conn: psycopg.Connection, case_id: int, version: int,
                     settings: Settings) -> dict:
    """The live investigation path (a seam the tests replace)."""
    from fraudlens.worker.tasks import _run_case

    return _run_case(conn, case_id, version, settings)


def pending_items(conn: psycopg.Connection, run_id: int, retry_failed: bool = False
                  ) -> list[tuple[int, str]]:
    """(alert_id, variant) still to run, in alert order (normal before its clean rerun)."""
    done = "(outcome->>'done')::boolean AND (NOT %s OR outcome->>'status' = 'report_ready')"
    return [(a, v) for a, v in conn.execute(
        f"SELECT alert_id, outcome->>'variant' FROM eval_items WHERE run_id = %s"
        f" AND NOT coalesce({done}, false) ORDER BY alert_id", [run_id, retry_failed])]


def run_eval_items(conn: psycopg.Connection, run_id: int, settings: Settings | None = None,
                   *, retry_failed: bool = False, limit: int | None = None) -> dict:
    """Run (or resume) the run's pending items one at a time; returns counts."""
    settings = settings or get_settings()
    run = conn.execute("SELECT provider FROM eval_runs WHERE id = %s", [run_id]).fetchone()
    if run is None:
        raise ValueError(f"unknown eval run {run_id}")
    settings = settings.model_copy(update={"llm_provider": run[0]})
    (locked,) = conn.execute("SELECT pg_try_advisory_lock(%s::int, %s::int)",
                             [LOCK_NAMESPACE, run_id]).fetchone()
    if not locked:
        return {"status": "busy", "run_id": run_id}
    counts = {"run": 0, "report_ready": 0, "failed": 0}
    try:
        for alert_id, variant in pending_items(conn, run_id, retry_failed)[:limit]:
            case_id, version = _open_case(conn, alert_id, variant)
            conn.execute(
                "UPDATE eval_items SET outcome = outcome || %s WHERE run_id = %s AND alert_id = %s",
                [Jsonb({"case_id": case_id, "started_at": datetime.now().isoformat()}),
                 run_id, alert_id])
            result = investigate_case(conn, case_id, version, settings)
            status = result.get("status")
            counts["run"] += 1
            counts["report_ready" if status == "report_ready" else "failed"] += 1
            conn.execute(
                "UPDATE eval_items SET report_id = %s, outcome = outcome || %s"
                " WHERE run_id = %s AND alert_id = %s",
                [result.get("report_id"), Jsonb({
                    "done": True, "status": status, "result": result.get("result"),
                    "steps": result.get("steps"), "error": result.get("error"),
                    "finished_at": datetime.now().isoformat()}), run_id, alert_id])
        if not pending_items(conn, run_id):
            conn.execute("UPDATE eval_runs SET finished_at = coalesce(finished_at, now())"
                         " WHERE id = %s", [run_id])
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s::int, %s::int)", [LOCK_NAMESPACE, run_id])
    return {"status": "ok", "run_id": run_id, **counts,
            "pending": len(pending_items(conn, run_id))}


def load_eval_set(path: Path = REPO / "eval" / "eval_set.json") -> EvalSet:
    return EvalSet.from_json(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m fraudlens.eval.runner")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start", help="create a run and enqueue run_eval")
    start.add_argument("--provider", default=None, help="default: FRAUDLENS_LLM_PROVIDER")
    start.add_argument("--eval-set", type=Path, default=REPO / "eval" / "eval_set.json")
    start.add_argument("--inline", action="store_true", help="run here instead of enqueueing")
    run = sub.add_parser("run", help="run or resume a run inline")
    run.add_argument("run_id", type=int)
    run.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    with db.connect(settings.database_url, autocommit=True) as conn:
        if args.command == "start":
            run_id = start_eval_run(conn, args.provider or settings.llm_provider,
                                    load_eval_set(args.eval_set), settings)
            if args.inline:
                out = run_eval_items(conn, run_id, settings)
            else:
                from fraudlens.worker.tasks import run_eval

                run_eval.delay(run_id)
                out = {"status": "enqueued", "run_id": run_id}
        else:
            out = run_eval_items(conn, args.run_id, settings, retry_failed=args.retry_failed)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
