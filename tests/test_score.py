"""Task 1.5: split scoring, alert budget and model registry."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fraudlens.detection.score import (
    DEFAULT_BUDGET,
    budget_table,
    choose_budget,
    load_model_bundle,
    register_model,
    score_split,
)
from tests.test_train_models import SPLIT_ROWS, make_work, tm


def write_ids(work):
    """ids_<split>.parquet in matrix-row order, like the exporter writes them."""
    all_ids = {}
    for split, n in SPLIT_ROWS.items():
        ids = [f"{split}-{i:05d}" for i in range(n)]
        ts = [datetime(2022, 9, 9) + timedelta(minutes=i) for i in range(n)]
        pq.write_table(pa.table({"transaction_id": ids,
                                 "timestamp": pa.array(ts, pa.timestamp("us"))}),
                       work / f"ids_{split}.parquet")
        all_ids[split] = ids
    return all_ids


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    """A trained XGBoost bundle on small random matrices, saved the way `final` saves it."""
    work = make_work(tmp_path_factory.mktemp("work"))
    ids = write_ids(work)
    meta = json.loads((work / "matrix_meta.json").read_text())
    columns = meta["columns"]
    fsets = tm.feature_sets_v10(columns)
    Xtr, ytr = tm.load(work, "train")
    Xva, yva = tm.load(work, "validation")
    clf, _ = tm.fit_xgb(Xtr, ytr, Xva, yva, fsets["graph_nocal"], columns, meta["categorical"],
                        4, "10", 20)
    models = tmp_path_factory.mktemp("models")
    tm.save_model_bundle(models, "fl-xgb-test", "xgb", clf, "graph_nocal", columns, 0.3, "ab" * 32)
    hits = tmp_path_factory.mktemp("hits") / "rule_hits.parquet"
    flagged = ids["validation"][::100]
    pq.write_table(pa.table({"transaction_id": flagged, "rule_ids": [["R3"]] * len(flagged)}), hits)
    return work, models, hits, ids, clf, fsets["graph_nocal"]


def test_scores_cover_every_transaction_once(bundle, tmp_path):
    work, models, hits, ids, _, _ = bundle
    for split in ("validation", "primary_test"):
        path = score_split(split, "fl-xgb-test", matrices=work, models_dir=models,
                           rule_hits=hits, out_dir=tmp_path)
        table = pq.read_table(path)
        assert table.column_names == ["transaction_id", "ts", "score", "rule_ids"]
        got = table.column("transaction_id").to_pylist()
        assert sorted(got) == sorted(ids[split]) and len(got) == len(set(got))
        scores = np.asarray(table.column("score"))
        assert np.isfinite(scores).all() and scores.min() >= 0 and scores.max() <= 1
        stamps = table.column("ts").to_pylist()
        assert stamps == sorted(stamps)


def test_scores_match_the_model_and_carry_rule_ids(bundle, tmp_path):
    work, models, hits, ids, clf, idx = bundle
    path = score_split("validation", "fl-xgb-test", matrices=work, models_dir=models,
                       rule_hits=hits, out_dir=tmp_path)
    table = pq.read_table(path).to_pylist()
    by_id = {r["transaction_id"]: r for r in table}
    X = np.load(work / "X_validation.npy")
    expected = clf.predict_proba(X[:, idx].astype(np.float32))[:, 1]
    for i in (0, 7, 500, 1499):
        assert by_id[ids["validation"][i]]["score"] == pytest.approx(expected[i], abs=1e-5)
    assert by_id[ids["validation"][100]]["rule_ids"] == ["R3"]
    assert by_id[ids["validation"][101]]["rule_ids"] == []


def test_scoring_without_a_rule_hits_file_gives_empty_lists(bundle, tmp_path):
    work, models, _, _, _, _ = bundle
    path = score_split("validation", "fl-xgb-test", matrices=work, models_dir=models,
                       rule_hits=tmp_path / "missing.parquet", out_dir=tmp_path)
    assert all(r == [] for r in pq.read_table(path).column("rule_ids").to_pylist())


def test_bundle_sidecar_names_the_columns(bundle):
    _, models, _, _, _, idx = bundle
    sidecar, _ = load_model_bundle(models, "fl-xgb-test")
    assert sidecar["family"] == "xgb" and sidecar["feature_set"] == "graph_nocal"
    assert len(sidecar["columns"]) == len(idx)
    assert "hour_of_day" not in sidecar["columns"] and "sender_scc_size" in sidecar["columns"]


def test_score_refuses_mismatched_matrix_columns(bundle, tmp_path):
    work, models, hits, _, _, _ = bundle
    other = tmp_path / "other"
    other.mkdir()
    for f in work.iterdir():
        (other / f.name).write_bytes(f.read_bytes())
    meta = json.loads((other / "matrix_meta.json").read_text())
    meta["columns"] = meta["columns"][::-1]
    (other / "matrix_meta.json").write_text(json.dumps(meta))
    with pytest.raises(ValueError):
        score_split("validation", "fl-xgb-test", matrices=other, models_dir=models,
                    rule_hits=hits, out_dir=tmp_path)


def test_choose_budget_respects_precision_floor():
    y = np.zeros(1000, dtype=int)
    y[:5] = 1  # prevalence 0.5%, so the floor is 5%
    scores = np.linspace(1, 0, 1000)  # the five positives are the five top scores
    # K=100 -> precision 5/100 = 5% (meets the floor), K=200 -> 2.5%, K=400 -> 1.25%
    assert choose_budget(scores, y) == 100
    # nothing reaches 5% precision when the positives are ranked last: fall back to the default
    assert choose_budget(-scores, y) == DEFAULT_BUDGET


def test_choose_budget_prefers_more_recall_and_is_daily():
    rng = np.random.default_rng(0)
    n = 4000
    days = np.repeat([0, 1], n // 2)
    y = (rng.random(n) < 0.01).astype(int)
    scores = y + rng.random(n) * 0.9  # strong signal: positives always above 0.9 noise ceiling
    k = choose_budget(scores, y, days=days)
    assert k in (100, 200, 400)
    # top-K per day with K larger than a day's size takes the whole day
    assert choose_budget(scores, y, candidates=(5000,), days=days) in (5000, DEFAULT_BUDGET)
    assert choose_budget(scores, np.zeros(n, dtype=int)) == DEFAULT_BUDGET


def test_budget_table_counts_per_day_top_k():
    y = np.array([1, 0, 0, 1, 0, 0])
    s = np.array([0.9, 0.8, 0.1, 0.7, 0.6, 0.2])
    days = np.array([0, 0, 0, 1, 1, 1])
    row = budget_table(s, y, days, candidates=(1,))[0]
    assert row == {"k_per_day": 1, "alerts": 2, "true_positives": 2, "precision": 1.0,
                   "recall": 1.0}


class FakeConn:
    """Records SQL; a stand-in for psycopg when Docker is unavailable."""

    def __init__(self):
        self.calls, self.in_tx = [], False

    def transaction(self):
        conn = self

        class Tx:
            def __enter__(self):
                conn.in_tx = True
                conn.calls.append("BEGIN")

            def __exit__(self, *exc):
                conn.calls.append("COMMIT")
                conn.in_tx = False

        return Tx()

    def execute(self, sql, params=None):
        assert self.in_tx, "register_model must run inside one transaction"
        self.calls.append(" ".join(sql.split()))


def test_register_model_runs_deactivate_then_insert_in_one_transaction():
    conn = FakeConn()
    register_model(conn, "v1", {"ap": 0.3}, {"depth": 4}, "hash")
    assert conn.calls[0] == "BEGIN" and conn.calls[-1] == "COMMIT"
    assert conn.calls[1].startswith("UPDATE model_versions SET active = false")
    assert conn.calls[2].startswith("INSERT INTO model_versions")


def test_register_model_single_active(conn):
    """Needs Docker (pgvector testcontainer); skipped without it."""
    register_model(conn, "v1", {"ap": 0.1}, {"a": 1}, "h1")
    register_model(conn, "v2", {"ap": 0.2}, {"a": 2}, "h2")
    ibm_only = "WHERE id <> 'fl-india-rules-v1'"  # migration 0009 seeds the Indian rules model
    rows = conn.execute(f"SELECT id, active FROM model_versions {ibm_only} ORDER BY id").fetchall()
    assert rows == [("v1", False), ("v2", True)]
    register_model(conn, "v1", {"ap": 0.15}, {"a": 3}, "h3")  # re-registering reactivates it
    rows = conn.execute(
        f"SELECT id, active, metrics FROM model_versions {ibm_only} ORDER BY id").fetchall()
    assert [(r[0], r[1]) for r in rows] == [("v1", True), ("v2", False)]
    assert rows[0][2] == {"ap": 0.15}
