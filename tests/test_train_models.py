"""Task 1.4: candidates and the select/final protocol, on small random matrices."""

from __future__ import annotations

import importlib.util
import json
import sys

import numpy as np
import pytest

from fraudlens.config import REPO


def _load_module(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # pickling of the custom model classes needs this
    spec.loader.exec_module(module)
    return module


tm = _load_module("train_models", "ml/training/train_models.py")
em = _load_module("fl_export_matrices", "ml/training/export_matrices.py")

SPLIT_ROWS = {"train": 3000, "validation": 1500, "primary_test": 1500, "tail_stress": 200}


def make_work(tmp_path, with_graph=True, seed=0):
    tmp_path.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    columns = list(em.COLUMNS) + (list(em.GRAPH_COLUMNS) if with_graph else [])
    cat = list(em.CATEGORICAL)
    vocab = {c: ["a", "b", "c", "d"] for c in cat}
    for split, n in SPLIT_ROWS.items():
        X = rng.exponential(1.0, size=(n, len(columns)))  # counts and amounts are >= 0
        for c in cat:
            X[:, columns.index(c)] = rng.integers(0, 4, n)
        X[rng.random(n) < 0.1, columns.index("sender_secs_since_prev_out")] = np.nan
        logit = -3.0 + 1.5 * X[:, columns.index("sender_out_count_1h")]
        if with_graph:
            logit = logit + 2.0 * (X[:, columns.index("sender_in_degree")] > 1.0)
        y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(np.int8)
        y[:5] = 1
        np.save(tmp_path / f"X_{split}.npy", X)
        np.save(tmp_path / f"y_{split}.npy", y)
    meta = {"columns": columns, "categorical": cat, "vocab_train_only": vocab,
            "source": "synthetic", "source_sha256": "ab" * 32}
    (tmp_path / "matrix_meta.json").write_text(json.dumps(meta))
    return tmp_path


@pytest.fixture(scope="module")
def selected(tmp_path_factory):
    work = make_work(tmp_path_factory.mktemp("work"))
    out = tmp_path_factory.mktemp("out")
    result = tm.stage_select(work, out, "quick")
    return work, out, result


def test_select_picks_highest_validation_ap(selected):
    _, out, result = selected
    table = result["candidates"]
    aps = {r["name"]: r["validation"]["average_precision"] for r in table}
    best = result["selected"]["best"]
    assert best["name"] == max(aps, key=aps.get)
    assert best["validation"]["average_precision"] == pytest.approx(max(aps.values()))
    assert {r["family"] for r in table} == {"prior", "sgd_linear", "hgb", "xgb"}
    assert {r["feature_set"] for r in table} >= {"base", "base_nocal", "graph", "graph_nocal"}
    for group in ("base", "graph"):
        pick = result["selected"][f"best_{group}"]
        in_group = [v for r in table if r["group"] == group
                    for v in [r["validation"]["average_precision"]]]
        assert pick["validation"]["average_precision"] == pytest.approx(max(in_group))
    assert json.loads((out / "selection.json").read_text())["model_version"] == (
        result["model_version"]
    )
    version = result["model_version"]
    assert version.startswith("fl-") and version.endswith("abababab")
    for info in result["selected"].values():
        assert (out / f"model_{info['name']}.joblib").exists()


def test_candidate_grid_follows_the_plan(selected):
    _, _, result = selected
    names = [r["name"] for r in result["candidates"]]
    assert "format_prior" in names
    assert sum(n.startswith("sgd_linear_") for n in names) == 4  # one config per feature set
    assert sum(n.startswith("hgb_") for n in names) == 4
    assert sum(n.startswith("xgb_") and n.endswith("d6_spwsqrt") for n in names) == 4
    xgb = [r for r in result["candidates"] if r["family"] == "xgb"]
    assert all("scale_pos_weight" in r["params"] and r["params"]["max_depth"] in (4, 6)
               for r in xgb)


def test_select_never_opens_test_files(tmp_path, monkeypatch):
    work = make_work(tmp_path / "w")
    out = tmp_path / "o"
    out.mkdir()
    real_load = np.load

    def guarded(file, *args, **kwargs):
        if any(s in str(file) for s in ("primary_test", "tail_stress")):
            raise AssertionError(f"select opened a held-out file: {file}")
        return real_load(file, *args, **kwargs)

    monkeypatch.setattr(np, "load", guarded)
    tm.stage_select(work, out, "quick")


def test_final_refuses_second_run(selected, tmp_path):
    work, out, result = selected
    models = tmp_path / "models"
    res = tm.stage_final(work, out, models)
    assert set(res) == {"primary_test", "tail_stress"}
    assert set(res["primary_test"]) == set(result["selected"])
    assert (out / "final_metrics.json").exists()
    suffix = ".json" if result["selected"]["best"]["family"] == "xgb" else ".joblib"
    assert (models / f"{result['model_version']}{suffix}").exists()
    with pytest.raises(SystemExit):
        tm.stage_final(work, out, models)
    assert json.loads((out / "final_metrics.json").read_text())["model_version"] == (
        result["model_version"]
    )


def test_feature_sets_split_graph_and_calendar_columns():
    columns = list(em.COLUMNS) + list(em.GRAPH_COLUMNS)
    sets = tm.feature_sets_v10(columns)
    assert set(sets) == {"base", "base_nocal", "graph", "graph_nocal"}
    names = {k: {columns[i] for i in v} for k, v in sets.items()}
    assert names["base"] == set(em.COLUMNS) and len(sets["base"]) == 24
    assert names["base_nocal"] == set(em.COLUMNS) - {"hour_of_day", "day_of_week"}
    assert names["graph"] == set(columns) and len(sets["graph"]) == 36
    assert names["graph_nocal"] == set(columns) - {"hour_of_day", "day_of_week"}
    assert set(tm.feature_sets_v10(list(em.COLUMNS))) == {"base", "base_nocal"}


def test_selection_without_graph_columns_has_base_candidates_only(tmp_path):
    work = make_work(tmp_path / "w", with_graph=False)
    out = tmp_path / "o"
    out.mkdir()
    result = tm.stage_select(work, out, "quick")
    assert {r["group"] for r in result["candidates"]} == {"base"}
    assert "best_graph" not in result["selected"]


def test_exporter_graph_columns_match_trainer():
    assert tm.GRAPH_COLS == em.GRAPH_COLUMNS
