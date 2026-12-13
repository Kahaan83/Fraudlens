"""Scoring, alert budget and model registry (Task 1.5).

* ``score_split`` scores one split with a saved model bundle (see ``save_model_bundle`` in
  ml/training/train_models.py) and writes ``scores_<split>.parquet``.
* ``choose_budget`` picks the daily alert count K from validation only.
* ``register_model`` records a model version and makes it the single active one.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from fraudlens.config import REPO, get_settings
from fraudlens.detection.duck import connect, sql_path

CHUNK = 250_000
BUDGET_CANDIDATES = (100, 200, 400)
DEFAULT_BUDGET = 200
PRECISION_FLOOR_MULTIPLE = 10


def _train_models():
    """ml/training/train_models.py, registered as ``train_models`` so pickled models load."""
    if "train_models" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "train_models", REPO / "ml" / "training" / "train_models.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["train_models"] = module
        spec.loader.exec_module(module)
    return sys.modules["train_models"]


def load_model_bundle(models_dir: Path, model_version: str):
    """Return (sidecar dict, model) for a saved model version."""
    sidecar = json.loads((Path(models_dir) / f"{model_version}.meta.json").read_text())
    path = Path(models_dir) / sidecar["model_file"]
    if sidecar["family"] == "xgb":
        import xgboost

        model = xgboost.XGBClassifier(enable_categorical=True)
        model.load_model(path)
    else:
        _train_models()
        import joblib

        model = joblib.load(path)
    return sidecar, model


def _predict(sidecar: dict, model, X: np.ndarray, idx: list[int]) -> np.ndarray:
    family = sidecar["family"]
    if family in ("prior", "sgd_linear"):
        # these two read named columns of the full matrix: rebuild with the trainer's scorer
        tm = _train_models()
        return tm.score_model(family, model, X)
    parts = []
    for i in range(0, len(X), CHUNK):
        block = np.asarray(X[i : i + CHUNK])[:, idx].astype(np.float32)
        parts.append(model.predict_proba(block)[:, 1])
    return np.concatenate(parts) if parts else np.zeros(0)


def score_split(
    split: str,
    model_version: str,
    *,
    matrices: Path | None = None,
    models_dir: Path | None = None,
    rule_hits: Path | None = None,
    out_dir: Path | None = None,
) -> Path:
    """Write ``scores_<split>.parquet(transaction_id, ts, score, rule_ids)``; every transaction
    of the split appears exactly once, in (timestamp, transaction_id) order."""
    settings = get_settings()
    matrices = Path(matrices or settings.work_dir / "phase010_matrices")
    models_dir = Path(models_dir or settings.models_dir)
    rule_hits = Path(rule_hits or settings.work_dir / "rule_hits.parquet")
    out_dir = Path(out_dir or settings.data_dir / "processed")
    out_dir.mkdir(parents=True, exist_ok=True)

    sidecar, model = load_model_bundle(models_dir, model_version)
    meta = json.loads((matrices / "matrix_meta.json").read_text())
    if meta["columns"] != sidecar["all_columns"]:
        raise ValueError("matrix columns differ from the ones the model was trained on")
    idx = [meta["columns"].index(c) for c in sidecar["columns"]]
    X = np.load(matrices / f"X_{split}.npy", mmap_mode="r")
    ids = pq.read_table(matrices / f"ids_{split}.parquet")
    if ids.num_rows != len(X):
        raise ValueError(f"{split}: {ids.num_rows} ids but {len(X)} matrix rows")
    score = _predict(sidecar, model, X, idx).astype(np.float32)

    con = connect()
    try:
        con.register(
            "scored",
            pa.table({"transaction_id": ids.column("transaction_id"),
                      "ts": ids.column("timestamp"), "score": pa.array(score, pa.float32())}),
        )
        if rule_hits.is_file():
            hits = f"read_parquet({sql_path(rule_hits)})"
        else:
            hits = "(SELECT NULL::VARCHAR AS transaction_id, []::VARCHAR[] AS rule_ids WHERE false)"
        table = con.sql(
            f"""
            SELECT s.transaction_id, s.ts, s.score,
                   COALESCE(h.rule_ids, []::VARCHAR[]) AS rule_ids
            FROM scored s LEFT JOIN {hits} h ON h.transaction_id = s.transaction_id
            ORDER BY s.ts, s.transaction_id
            """
        ).to_arrow_table()
    finally:
        con.close()
    if table.num_rows != ids.num_rows:
        raise ValueError(f"{split}: join changed the row count")
    path = out_dir / f"scores_{split}.parquet"
    pq.write_table(table, path, compression="zstd")
    return path


def choose_budget(
    validation_scores,
    labels,
    candidates: tuple[int, ...] = BUDGET_CANDIDATES,
    days=None,
) -> int:
    """Daily alert count K that maximises recall subject to precision >= 10 x prevalence.

    Computed on validation only. ``days`` (one label per row) makes K a per-day top-K; without it
    every row is one day. Ties go to the smaller K; with no qualifying K the default is 200.
    """
    scores = np.asarray(validation_scores, dtype=float)
    y = np.asarray(labels, dtype=int)
    if len(scores) != len(y):
        raise ValueError("scores and labels differ in length")
    positives = int(y.sum())
    if positives == 0 or len(y) == 0:
        return DEFAULT_BUDGET
    floor = PRECISION_FLOOR_MULTIPLE * positives / len(y)
    groups = [np.arange(len(y))] if days is None else [
        np.nonzero(np.asarray(days) == d)[0] for d in np.unique(np.asarray(days))
    ]
    best_k, best_recall = None, -1.0
    for k in sorted(candidates):
        picked = 0
        hits = 0
        for g in groups:
            top = g[np.argsort(-scores[g], kind="stable")[:k]]
            picked += len(top)
            hits += int(y[top].sum())
        if picked == 0 or hits / picked < floor:
            continue
        recall = hits / positives
        if recall > best_recall:
            best_k, best_recall = k, recall
    return DEFAULT_BUDGET if best_k is None else best_k


def budget_table(scores, labels, days, candidates: tuple[int, ...] = BUDGET_CANDIDATES) -> list:
    """Per-day top-K precision and recall for each candidate K (for the model card)."""
    s, y, d = np.asarray(scores, float), np.asarray(labels, int), np.asarray(days)
    out = []
    for k in candidates:
        tp = picked = 0
        for day in np.unique(d):
            g = np.nonzero(d == day)[0]
            top = g[np.argsort(-s[g], kind="stable")[:k]]
            picked += len(top)
            tp += int(y[top].sum())
        out.append({"k_per_day": k, "alerts": picked, "true_positives": tp,
                    "precision": tp / picked if picked else 0.0,
                    "recall": tp / max(1, int(y.sum()))})
    return out


def register_model(conn, model_version: str, metrics: dict, params: dict, data_hash: str) -> None:
    """Insert (or refresh) a model version and make it the only active one, atomically."""
    from psycopg.types.json import Jsonb

    with conn.transaction():
        conn.execute("UPDATE model_versions SET active = false WHERE active AND id <> %s",
                     [model_version])
        conn.execute(
            """
            INSERT INTO model_versions (id, metrics, params, data_hash, active)
            VALUES (%s, %s, %s, %s, true)
            ON CONFLICT (id) DO UPDATE
               SET metrics = EXCLUDED.metrics, params = EXCLUDED.params,
                   data_hash = EXCLUDED.data_hash, active = true
            """,
            [model_version, Jsonb(metrics), Jsonb(params), data_hash],
        )
