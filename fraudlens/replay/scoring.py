"""Alerts for one simulated minute (Task 6.1): the body of the Celery task ``score_batch``.

A transaction in the minute becomes an alert when either
* it has a hit on an enabled rule (rule alerts never use the budget), or
* its score is at or above the day's threshold, the score of the day's K-th best transaction,
  and the day's budget of K score alerts is not used up yet.

The threshold reproduces the per-day top-K that Task 1.5 chose K for (K = 400/day on
validation), so a replay matches the model card's budget numbers. It reads the whole day's scores,
which a live system could not: there it would come from the previous day.

The running count of score alerts per day is the Redis counter ``budget:{day}``. A slot is taken
with INCR before the insert and given back when the insert finds the alert already stored, so
parallel workers and replays of the same minutes never pass K. When the counter is missing (a new
Redis), it starts from the score alerts already in Postgres for that day.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import duckdb
import psycopg

from fraudlens.config import Settings
from fraudlens.datasets import Dataset, processed_dir
from fraudlens.detection.duck import sql_path
from fraudlens.identity import canonical_account_key_sql
from fraudlens.india.rules import CASH_ACCOUNT

log = logging.getLogger(__name__)


def duckdb_rows(sql: str, params: dict) -> list[tuple]:
    """Rows of one DuckDB query on a throwaway in-memory connection."""
    with duckdb.connect() as con:
        return con.execute(sql, params).fetchall()

SCORES_FILE = "scores_primary_test.parquet"
# The Indian dataset's rules-only "model" (migration 0009 registers it, never active).
INDIA_MODEL = "fl-india-rules-v1"


def scores_path(settings: Settings, dataset: Dataset = "ibm") -> Path:
    return processed_dir(settings, dataset) / SCORES_FILE


@lru_cache(maxsize=64)
def _threshold(path: str, mtime_ns: int, day: date, budget: int) -> float:
    start = datetime.combine(day, datetime.min.time())
    row = duckdb_rows(
        f"SELECT score FROM read_parquet({sql_path(Path(path))})"
        " WHERE ts >= $start AND ts < $end ORDER BY score DESC LIMIT 1 OFFSET $skip",
        {"start": start, "end": start + timedelta(days=1), "skip": budget - 1},
    )
    row = row[0] if row else None
    return float("-inf") if row is None else float(row[0])


def day_threshold(path: Path, day: date, budget: int) -> float:
    """Score of the day's ``budget``-th best transaction; -inf when the day has fewer."""
    if budget < 1:
        raise ValueError("budget must be at least 1")
    return _threshold(str(path), path.stat().st_mtime_ns, day, budget)


def minute_rows(settings: Settings, minute: datetime, dataset: Dataset = "ibm") -> list[tuple]:
    """(transaction_id, ts, score, rule_ids, sender_key) of the minute, best score first.

    The alert's subject is the sender, except for an Indian cash-deposit rule hit, where the
    sender is the branch cash counter and the subject is the account paid in (the receiver)."""
    processed = processed_dir(settings, dataset)
    scores = sql_path(processed / SCORES_FILE)
    tx = sql_path(processed / "transactions.parquet")
    sender = canonical_account_key_sql("t.sender_bank_id", "t.sender_account_id")
    receiver = canonical_account_key_sql("t.receiver_bank_id", "t.receiver_account_id")
    subject = (f"CASE WHEN t.sender_account_id = '{CASH_ACCOUNT}' THEN {receiver} ELSE {sender} END"
               if dataset == "india" else sender)
    return duckdb_rows(
        f"SELECT s.transaction_id, s.ts, s.score, coalesce(s.rule_ids, []), {subject}"
        f" FROM read_parquet({scores}) s"
        f" LEFT JOIN (SELECT * FROM read_parquet({tx})"
        "            WHERE timestamp >= $start AND timestamp < $end) t"
        "   USING (transaction_id)"
        " WHERE s.ts >= $start AND s.ts < $end"
        " ORDER BY s.score DESC, s.transaction_id",
        {"start": minute, "end": minute + timedelta(minutes=1)},
    )


def active_model(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT id FROM model_versions WHERE active").fetchone()
    if row is None:
        raise RuntimeError("no active model in model_versions: register the scoring model first"
                           " (fraudlens.detection.score.register_model)")
    return row[0]


def enabled_rules(conn: psycopg.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM rules WHERE enabled")}


def _insert(conn, row: tuple, rule_ids: list[str], model: str,
            dataset: Dataset = "ibm") -> int | None:
    tx_id, ts, score, _, sender_key = row
    if sender_key is None:
        log.warning("transaction %s has no sender in transactions.parquet", tx_id)
    found = conn.execute(
        "INSERT INTO alerts (transaction_id, ts, score, rule_ids, model_version, sender_key,"
        " dataset) VALUES (%s, %s, %s, %s::text[], %s, %s, %s)"
        " ON CONFLICT (transaction_id) DO NOTHING RETURNING id",
        # The Indian dataset has no model score (its scores file counts rule hits), so its
        # alerts store none and sort after IBM's in the score-ordered queue.
        [tx_id, ts, float(score) if dataset == "ibm" else None, rule_ids, model, sender_key,
         dataset],
    ).fetchone()
    return None if found is None else found[0]


def _counter(redis, conn, day: date) -> str:
    key = f"budget:{day.isoformat()}"
    if not redis.exists(key):
        start = datetime.combine(day, datetime.min.time())
        (stored,) = conn.execute(
            "SELECT count(*) FROM alerts WHERE ts >= %s AND ts < %s AND rule_ids = '{}'",
            [start, start + timedelta(days=1)]).fetchone()
        redis.set(key, stored, nx=True)
    return key


def score_minute(conn: psycopg.Connection, redis, settings: Settings, minute: datetime,
                 budget_per_day: int, dataset: Dataset = "ibm") -> list[int]:
    """Insert the minute's alerts; returns the ids of alerts created now (not ones replayed).

    The Indian dataset is rules only: its scores file holds rule hits alone and its alerts carry
    the rules-only model version, so no score alert and no IBM budget slot is ever used."""
    minute = minute.replace(second=0, microsecond=0)
    model = active_model(conn) if dataset == "ibm" else INDIA_MODEL
    enabled = enabled_rules(conn)
    rows = minute_rows(settings, minute, dataset)
    created: list[int] = []
    for row in rows:
        hits = sorted(set(row[3]) & enabled)
        if hits and (alert_id := _insert(conn, row, hits, model, dataset)) is not None:
            created.append(alert_id)
    if dataset != "ibm":
        return sorted(created)
    threshold = day_threshold(scores_path(settings), minute.date(), budget_per_day)
    key = None
    for row in rows:  # best score first
        if set(row[3]) & enabled or row[2] < threshold:
            continue
        key = key or _counter(redis, conn, minute.date())
        if redis.incr(key) > budget_per_day:
            redis.decr(key)
            break
        try:
            alert_id = _insert(conn, row, [], model)
        except Exception:
            redis.decr(key)  # the slot was not used
            raise
        if alert_id is None:
            redis.decr(key)  # already stored by an earlier run: give the slot back
        else:
            created.append(alert_id)
    return sorted(created)


def alerts_without_case(conn: psycopg.Connection, minute: datetime) -> list[int]:
    """The minute's alerts with no case yet: new ones, and ones a crashed run stored but never
    queued. A queued alert that has not started yet is queued again; its second task skips."""
    start = minute.replace(second=0, microsecond=0)
    return [r[0] for r in conn.execute(
        "SELECT a.id FROM alerts a WHERE a.ts >= %s AND a.ts < %s"
        " AND NOT EXISTS (SELECT 1 FROM cases c WHERE c.alert_id = a.id) ORDER BY a.id",
        [start, start + timedelta(minutes=1)])]
