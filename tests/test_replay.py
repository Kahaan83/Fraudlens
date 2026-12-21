"""Replay producer and score_batch (Task 6.1): eager Celery, fakeredis, a small scores file
written per test, real Postgres for the alert tests."""

from __future__ import annotations

from datetime import datetime, timedelta

import fakeredis
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fraudlens.identity import canonical_account_key
from fraudlens.replay import producer, scoring
from fraudlens.worker import tasks
from fraudlens.worker.app import app

DAY1 = datetime(2022, 9, 9)
DAY2 = datetime(2022, 9, 10)
MODEL = "fl-test-model"

# (transaction_id, ts, score, rule_ids, sender bank, sender account)
ROWS = [
    ("d1-a", DAY1 + timedelta(minutes=5), 0.95, [], "010", "A1"),
    ("d1-b", DAY1 + timedelta(minutes=5), 0.10, ["R2"], "020", "B1"),
    ("d1-c", DAY1 + timedelta(minutes=5), 0.30, [], "030", "C1"),
    ("d1-d", DAY1 + timedelta(minutes=7), 0.90, [], "010", "A1"),
    ("d1-e", DAY1 + timedelta(minutes=7), 0.05, ["R1"], "040", "D1"),
    ("d1-f", DAY1 + timedelta(minutes=9), 0.85, [], "050", "E1"),
    ("d1-g", DAY1 + timedelta(minutes=9), 0.80, [], "060", "F1"),  # 4th best: over budget 3
    ("d1-h", DAY1 + timedelta(minutes=11), 0.02, ["R1", "R3"], "070", "G1"),
    ("d1-i", DAY1 + timedelta(hours=5), 0.20, [], "080", "H1"),
    ("d2-a", DAY2 + timedelta(minutes=1), 0.40, [], "010", "A1"),
    ("d2-b", DAY2 + timedelta(minutes=2), 0.70, [], "090", "I1"),
    ("d2-c", DAY2 + timedelta(minutes=3), 0.60, [], "100", "J1"),
    ("d2-d", DAY2 + timedelta(minutes=3), 0.50, [], "110", "K1"),
    ("d2-e", DAY2 + timedelta(minutes=4), 0.01, ["R2"], "120", "L1"),
]
BUDGET = 3


def write_data(data_dir, rows=ROWS):
    processed = data_dir / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({
        "transaction_id": [r[0] for r in rows],
        "ts": pa.array([r[1] for r in rows], pa.timestamp("us")),
        "score": pa.array([r[2] for r in rows], pa.float32()),
        "rule_ids": pa.array([r[3] for r in rows], pa.list_(pa.string())),
    }), processed / "scores_primary_test.parquet")
    pq.write_table(pa.table({
        "transaction_id": [r[0] for r in rows],
        "timestamp": pa.array([r[1] for r in rows], pa.timestamp("us")),
        "sender_bank_id": [r[4] for r in rows],
        "sender_account_id": [r[5] for r in rows],
        "receiver_bank_id": ["999"] * len(rows),
        "receiver_account_id": ["Z9"] * len(rows),
    }), processed / "transactions.parquet")


@pytest.fixture
def data_settings(fixture_settings, tmp_path):
    write_data(tmp_path)
    return fixture_settings.model_copy(update={"data_dir": tmp_path})


# --- no database ---------------------------------------------------------------------------


def test_day_threshold_is_kth_best_score_of_the_day(data_settings):
    path = scoring.scores_path(data_settings)
    assert scoring.day_threshold(path, DAY1.date(), 3) == pytest.approx(0.85)
    assert scoring.day_threshold(path, DAY2.date(), 1) == pytest.approx(0.70)
    # Fewer rows than the budget: every row qualifies on score.
    assert scoring.day_threshold(path, DAY2.date(), 50) == float("-inf")


def test_minute_groups_in_time_order_within_window(data_settings):
    groups = producer.minute_groups(scoring.scores_path(data_settings),
                                    DAY1, DAY1 + timedelta(hours=1))
    assert [m for m, _ in groups] == [DAY1 + timedelta(minutes=k) for k in (5, 7, 9, 11)]
    assert [n for _, n in groups] == [3, 2, 2, 1]


def test_replay_paces_by_speedup_and_enqueues_each_minute(data_settings, monkeypatch):
    sent, slept = [], []
    monkeypatch.setattr(producer, "enqueue", lambda m, b, i: sent.append((m, b, i)))
    stats = producer.replay(DAY1, DAY1 + timedelta(hours=1), 60.0, BUDGET, investigate=False,
                            settings=data_settings, sleep=slept.append,
                            monotonic=lambda: 0.0)
    assert [m for m, _, _ in sent] == [
        (DAY1 + timedelta(minutes=k)).isoformat() for k in (5, 7, 9, 11)]
    assert all(b == BUDGET and i is False for _, b, i in sent)
    # 60x: a simulated minute is a real second, measured from --from.
    assert slept == [5.0, 7.0, 9.0, 11.0]
    assert (stats.minutes, stats.transactions, stats.alerts) == (4, 8, None)


def test_replay_rejects_bad_arguments(data_settings):
    with pytest.raises(ValueError):
        producer.replay(DAY2, DAY1, 60.0, BUDGET, settings=data_settings)
    with pytest.raises(ValueError):
        producer.replay(DAY1, DAY2, 60.0, 0, settings=data_settings)


def test_cli_parses_window(monkeypatch):
    seen = {}

    def fake_replay(start, end, speedup, budget, *, investigate, dataset="ibm"):
        seen.update(start=start, end=end, speedup=speedup, budget=budget, investigate=investigate)
        return producer.ReplayStats(minutes=0, transactions=0, alerts=None)

    monkeypatch.setattr(producer, "replay", fake_replay)
    producer.main(["--from", "2022-09-09T00:00", "--to", "2022-09-09T06:00",
                   "--speedup", "360", "--no-investigate"])
    assert seen == {"start": DAY1, "end": DAY1 + timedelta(hours=6), "speedup": 360.0,
                    "budget": producer.DEFAULT_BUDGET_PER_DAY, "investigate": False}


# --- database -------------------------------------------------------------------------------


class Env:
    def __init__(self, settings, conn, monkeypatch):
        self.settings = settings
        self.conn = conn
        self.redis_server = fakeredis.FakeServer()
        self.investigated: list[int] = []
        monkeypatch.setattr(tasks, "get_settings", lambda: settings)
        monkeypatch.setattr(tasks, "get_redis",
                            lambda s: fakeredis.FakeRedis(server=self.redis_server))
        monkeypatch.setattr(tasks.investigate_alert, "delay", self.investigated.append)

    def replay(self, start=DAY1, end=DAY2 + timedelta(days=1), *, investigate=False):
        return producer.replay(start, end, 0.0, BUDGET, investigate=investigate,
                               settings=self.settings)

    def alerts(self):
        return self.conn.execute(
            "SELECT id, transaction_id, ts, rule_ids, sender_key, model_version FROM alerts"
            " ORDER BY id").fetchall()


@pytest.fixture
def env(data_settings, database_url, conn, monkeypatch):
    settings = data_settings.model_copy(update={"database_url": database_url})
    conn.execute("INSERT INTO model_versions (id, active) VALUES (%s, true)", [MODEL])
    before = {k: app.conf[k] for k in ("task_always_eager", "task_eager_propagates")}
    app.conf.update(task_always_eager=True, task_eager_propagates=True)
    yield Env(settings, conn, monkeypatch)
    app.conf.update(before)


def test_alerts_never_exceed_daily_budget_excluding_rule_hits(env):
    stats = env.replay()
    rows = env.alerts()
    by_day: dict = {}
    for _, tx, ts, rule_ids, _, _ in rows:
        if not rule_ids:
            by_day.setdefault(ts.date(), []).append(tx)
    assert all(len(v) <= BUDGET for v in by_day.values())
    assert sorted(by_day[DAY1.date()]) == ["d1-a", "d1-d", "d1-f"]
    assert sorted(by_day[DAY2.date()]) == ["d2-b", "d2-c", "d2-d"]
    # Rule hits are alerted whatever their score and do not use the budget.
    rule_hits = sorted(tx for _, tx, _, r, _, _ in rows if r)
    assert rule_hits == ["d1-b", "d1-e", "d1-h", "d2-e"]
    assert stats.alerts == len(rows) == 10


def test_minutes_processed_in_order(env):
    env.replay()
    ts = [r[2] for r in env.alerts()]
    assert ts == sorted(ts)


def test_replay_is_idempotent(env):
    first = env.replay()
    before = env.alerts()
    second = env.replay()
    assert env.alerts() == before
    assert (first.alerts, second.alerts) == (10, 0)
    # A lost Redis counter is rebuilt from the alerts already stored, so the budget holds.
    env.redis_server = fakeredis.FakeServer()
    env.replay()
    assert env.alerts() == before


def test_disabled_rule_hits_ignored(env):
    env.conn.execute("UPDATE rules SET enabled = false WHERE id = 'R1'")
    env.replay()
    rows = {tx: rule_ids for _, tx, _, rule_ids, _, _ in env.alerts()}
    assert "d1-e" not in rows, "an R1-only hit with a low score is not an alert"
    assert rows["d1-h"] == ["R3"], "only enabled rules are recorded"


def test_alert_rows_carry_sender_key_and_active_model(env):
    env.replay()
    rows = {tx: (key, model) for _, tx, _, _, key, model in env.alerts()}
    assert rows["d1-a"] == (canonical_account_key("010", "A1"), MODEL)
    assert rows["d2-e"] == (canonical_account_key("120", "L1"), MODEL)


def test_investigation_enqueued_once_per_new_alert(env):
    env.replay(investigate=True)
    ids = [r[0] for r in env.alerts()]
    assert env.investigated == ids
    for alert_id in ids:  # what investigate_alert does first: give the alert a case
        env.conn.execute("INSERT INTO cases (alert_id, status) VALUES (%s, 'investigating')",
                         [alert_id])
    env.replay(investigate=True)
    assert env.investigated == ids, "a replayed minute does not re-investigate"


def test_replay_requeues_alerts_a_crash_left_without_a_case(env):
    """Alerts stored by a run that died before queuing them are queued when the minute replays."""
    env.replay()  # stored, never queued (as if the worker died after the inserts)
    ids = [r[0] for r in env.alerts()]
    env.replay(investigate=True)
    assert env.investigated == ids


def test_failed_insert_gives_its_budget_slot_back(env, monkeypatch):
    real_insert = scoring._insert

    def flaky(conn, row, rule_ids, model, dataset="ibm"):
        if row[0] == "d1-a":
            raise RuntimeError("database blip")
        return real_insert(conn, row, rule_ids, model)

    monkeypatch.setattr(scoring, "_insert", flaky)
    redis = fakeredis.FakeRedis(server=env.redis_server)
    with pytest.raises(RuntimeError):
        scoring.score_minute(env.conn, redis, env.settings, DAY1 + timedelta(minutes=5), BUDGET)
    assert int(redis.get(f"budget:{DAY1.date().isoformat()}")) == 0


def test_window_end_is_exclusive(env):
    env.replay(DAY1, DAY1 + timedelta(minutes=7))
    assert sorted(r[1] for r in env.alerts()) == ["d1-a", "d1-b"]


def test_no_active_model_refuses(env):
    env.conn.execute("UPDATE model_versions SET active = false")
    with pytest.raises(RuntimeError, match="active model"):
        env.replay()
    assert env.alerts() == []
