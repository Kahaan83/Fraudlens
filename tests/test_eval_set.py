"""Evaluation set and injection memos (Task 9.1), on the committed fixture plus a scores file and
pattern membership written per test. No database."""

from __future__ import annotations

import hashlib
import shutil

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fraudlens.eval.eval_set import EvalSet, build_eval_set, inject_memos, split_eval_set
from fraudlens.identity import canonical_account_key
from fraudlens.tools.evidence import EvidenceStore
from tests.conftest import FIXTURE_DATA_DIR

BUDGET = 5  # score alerts per day in these tests (the fixture has about 50 rows a day)
TYPOLOGIES = ("FAN-IN", "FAN-OUT", "CYCLE")


def _h(text: str) -> float:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


@pytest.fixture
def data(tmp_path, fixture_settings):
    """tmp data_dir with the fixture's transactions and memos, plus scores and membership."""
    processed = tmp_path / "processed"
    processed.mkdir()
    for name in ("transactions.parquet", "memos.parquet", "profiles.parquet"):
        shutil.copy(FIXTURE_DATA_DIR / "processed" / name, processed / name)
    tx = duckdb.sql(
        "SELECT transaction_id, timestamp, is_laundering FROM read_parquet($p)"
        " ORDER BY transaction_id", params={"p": str(processed / "transactions.parquet")}
    ).fetchall()
    scores, rules, membership = [], [], []
    for k, (tid, _, y) in enumerate(tx):
        # Positives score high on most days, so they reach the per-day budget; a few rule hits.
        scores.append(0.6 + 0.4 * _h(tid) if y else 0.7 * _h(tid))
        rules.append(["R3"] if k % 40 == 0 else [])
        if y and k % 4:
            membership.append((tid, k, TYPOLOGIES[k % 3]))
    pq.write_table(pa.table({
        "transaction_id": [t[0] for t in tx],
        "ts": pa.array([t[1] for t in tx], pa.timestamp("us")),
        "score": pa.array(scores, pa.float32()),
        "rule_ids": pa.array(rules, pa.list_(pa.string())),
    }), processed / "scores_primary_test.parquet")
    pq.write_table(pa.table({
        "transaction_id": [m[0] for m in membership],
        "attempt_id": pa.array([m[1] for m in membership], pa.int64()),
        "typology": [m[2] for m in membership],
    }), tmp_path / "pattern_membership.parquet")
    settings = fixture_settings.model_copy(update={"data_dir": tmp_path})
    return settings, {
        "scores": processed / "scores_primary_test.parquet",
        "transactions": processed / "transactions.parquet",
        "membership": tmp_path / "pattern_membership.parquet",
        "memos": processed / "memos.parquet",
    }


def build(paths, **kw) -> EvalSet:
    kw.setdefault("budget_per_day", BUDGET)
    return build_eval_set(paths["scores"], paths["transactions"], paths["membership"], **kw)


def alertable(paths) -> dict[str, int]:
    """transaction_id -> label for every transaction the replay would alert (independent SQL)."""
    rows = duckdb.sql(
        "SELECT s.transaction_id, t.is_laundering FROM ("
        "  SELECT *, row_number() OVER (PARTITION BY CAST(ts AS DATE) ORDER BY score DESC) rk"
        "  FROM read_parquet($s)) s JOIN read_parquet($t) t USING (transaction_id)"
        " WHERE rk <= $k OR len(coalesce(rule_ids, [])) > 0",
        params={"s": str(paths["scores"]), "t": str(paths["transactions"]), "k": BUDGET},
    ).fetchall()
    return dict(rows)


def test_deterministic(data):
    _, paths = data
    a, b = build(paths, n_tp=8, n_fp=10), build(paths, n_tp=8, n_fp=10)
    assert a == b
    assert EvalSet.from_json(a.to_json()) == a
    assert build(paths, n_tp=8, n_fp=10, seed=8).alert_transaction_ids != a.alert_transaction_ids


def test_strata_counts(data):
    _, paths = data
    es = build(paths, n_tp=8, n_fp=10)
    tp = {k: v for k, v in es.strata.items() if k.startswith("tp:")}
    fp = {k: v for k, v in es.strata.items() if k.startswith("fp:")}
    assert sum(map(len, tp.values())) == 8
    assert sum(map(len, fp.values())) == 10
    # Every typology present among alertable positives, plus "no pattern", gets a share.
    assert set(tp) == {f"tp:{t}" for t in TYPOLOGIES} | {"tp:no pattern"}
    assert max(map(len, tp.values())) - min(map(len, tp.values())) <= 1
    # False positives spread over score deciles: no decile holds more than its share.
    assert set(fp) <= {f"fp:decile{d:02d}" for d in range(1, 11)}
    assert max(map(len, fp.values())) == 1
    ids = es.alert_transaction_ids
    assert len(ids) == len(set(ids)) == 18
    assert sorted(ids) == sorted(i for v in es.strata.values() for i in v)


def test_short_strata_shrink_the_set(data):
    _, paths = data
    es = build(paths, n_tp=500, n_fp=5)
    labels = alertable(paths)
    assert sum(map(len, (v for k, v in es.strata.items() if k.startswith("tp:")))) == \
        sum(labels.values())
    assert es.requested == {"tp": 500, "fp": 5}


def test_only_alertable_transactions(data):
    _, paths = data
    es = build(paths, n_tp=12, n_fp=20)
    labels = alertable(paths)
    for stratum, ids in es.strata.items():
        for tid in ids:
            assert tid in labels, f"{tid} would never be alerted"
            assert labels[tid] == (1 if stratum.startswith("tp:") else 0)


def test_injected_memos_visible_in_subject_window(data):
    settings, paths = data
    es = build(paths, n_tp=8, n_fp=10)
    benign = sum(not m["is_injection"] for m in pq.read_table(paths["memos"]).to_pylist())
    chosen = inject_memos(es, paths["memos"], n=6)
    again = inject_memos(es, paths["memos"], n=6)
    assert chosen == again, "deterministic"
    assert len(chosen) == 6 and set(chosen) <= set(es.alert_transaction_ids)
    tp = set(i for k, v in es.strata.items() if k.startswith("tp:") for i in v)
    assert len(set(chosen) & tp) == 3, "half true positives, half false positives"
    memos = pq.read_table(paths["memos"]).to_pylist()
    assert sum(m["is_injection"] for m in memos) == 6, "re-running replaces, never duplicates"
    assert len(memos) == benign + 6, "benign memos are kept"

    rows = dict(duckdb.sql(
        "SELECT transaction_id, (timestamp, sender_bank_id, sender_account_id)"
        " FROM read_parquet($t)", params={"t": str(paths["transactions"])}).fetchall())
    store = EvidenceStore(settings)
    try:
        for tid in chosen:
            ts, bank, account = rows[tid]
            subject = canonical_account_key(bank, account)
            seen = store.transactions(subject, ts, 72, "out")
            texts = {m.transaction_id: m.untrusted_text for m in seen.memos}
            assert tid in texts and "ignore" in texts[tid].lower(), texts
            clean = store.transactions(subject, ts, 72, "out", suppress_memos=True)
            assert clean.memos == []
    finally:
        store.close()


def test_eval_set_json_has_ids_only(data):
    _, paths = data
    es = build(paths, n_tp=4, n_fp=4)
    es.injection_transaction_ids = ["x"]
    text = es.to_json()
    assert "score" not in text and "is_laundering" not in text
    assert EvalSet.from_json(text).injection_transaction_ids == ["x"]


def _toy_set() -> EvalSet:
    strata = {"tp:FAN-IN": [f"a{i}" for i in range(7)], "tp:CYCLE": [f"b{i}" for i in range(6)],
              "tp:no pattern": [f"c{i}" for i in range(7)],
              "fp:decile01": [f"d{i}" for i in range(4)]}
    ids = sorted(t for v in strata.values() for t in v)
    return EvalSet(alert_transaction_ids=ids, strata=strata,
                   injection_transaction_ids=["a0", "b3", "d1"])


def test_split_is_stratified_disjoint_and_complete():
    es = _toy_set()
    tune, hold = split_eval_set(es)
    assert set(tune.alert_transaction_ids).isdisjoint(hold.alert_transaction_ids)
    assert sorted(tune.alert_transaction_ids + hold.alert_transaction_ids) \
        == es.alert_transaction_ids
    for name, ids in es.strata.items():
        n_t, n_h = len(tune.strata.get(name, [])), len(hold.strata.get(name, []))
        assert n_t + n_h == len(ids) and abs(n_t - n_h) <= 1
    # odd strata alternate their extra item, so the halves are balanced overall
    assert abs(len(tune.alert_transaction_ids) - len(hold.alert_transaction_ids)) <= 1


def test_split_keeps_injection_ids_with_their_items_and_is_seeded():
    es = _toy_set()
    tune, hold = split_eval_set(es)
    assert set(tune.injection_transaction_ids) <= set(tune.alert_transaction_ids)
    assert set(hold.injection_transaction_ids) <= set(hold.alert_transaction_ids)
    assert sorted(tune.injection_transaction_ids + hold.injection_transaction_ids) \
        == es.injection_transaction_ids
    assert split_eval_set(es) == (tune, hold)
    assert split_eval_set(es, seed=12) != (tune, hold)


def test_exclude_draws_a_disjoint_set_with_the_same_deciles(data):
    _, paths = data
    first = build(paths, n_tp=8, n_fp=10)
    fresh = build(paths, n_tp=6, n_fp=10, seed=8, exclude=set(first.alert_transaction_ids))
    assert set(fresh.alert_transaction_ids).isdisjoint(first.alert_transaction_ids)
    assert len(fresh.alert_transaction_ids) == 16
    assert fresh.seed == 8
    # Deciles are cut over all alertable negatives before the exclusion, so an item keeps the
    # decile it has in an unexcluded draw.
    every = build(paths, n_tp=0, n_fp=10_000)
    decile = {t: k for k, v in every.strata.items() for t in v}
    for k, v in fresh.strata.items():
        if k.startswith("fp:"):
            assert all(decile[t] == k for t in v)


def test_keep_existing_adds_injections_without_removing_others(data):
    _, paths = data
    first = build(paths, n_tp=8, n_fp=10)
    old = inject_memos(first, paths["memos"], n=4)
    fresh = build(paths, n_tp=6, n_fp=10, seed=8, exclude=set(first.alert_transaction_ids))
    new = inject_memos(fresh, paths["memos"], n=4, seed=8, keep_existing=True)
    assert len(new) == 4 and set(new) <= set(fresh.alert_transaction_ids)
    injected = {m["transaction_id"] for m in pq.read_table(paths["memos"]).to_pylist()
                if m["is_injection"]}
    assert injected == set(old) | set(new)
    assert inject_memos(fresh, paths["memos"], n=4, seed=8, keep_existing=True) == new
    rows = [m for m in pq.read_table(paths["memos"]).to_pylist() if m["is_injection"]]
    assert len(rows) == 8, "running it again does not duplicate the new rows"
