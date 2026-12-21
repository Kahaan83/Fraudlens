"""P13: the synthetic Indian dataset (fraudlens.india) and how the rest of FraudLens reads it."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import pytest

pytest.importorskip("faker")
pytest.importorskip("yaml")

from fraudlens.agent import prompts  # noqa: E402
from fraudlens.agent.report_schema import Typology  # noqa: E402
from fraudlens.identity import canonical_account_key_sql  # noqa: E402
from fraudlens.india import build  # noqa: E402
from fraudlens.india.rules import CASH_ACCOUNT, R1_HIGH, R1_LOW  # noqa: E402

FIXTURE_IBM = Path(__file__).parent / "fixtures" / "small"
IBM_TX_COLUMNS = [
    "transaction_id", "timestamp", "sender_bank_id", "sender_account_id", "receiver_bank_id",
    "receiver_account_id", "amount_received", "receiving_currency", "amount_paid",
    "payment_currency", "payment_format", "is_laundering",
]


@pytest.fixture(scope="module")
def india(tmp_path_factory) -> Path:
    """A small Indian dataset: 200 customers, every planted variant once (seed 7)."""
    out = tmp_path_factory.mktemp("india")
    build.write(out, seed=7, params=build.load_params(), customers=200, count_scale=1)
    return out


def _sql(path: Path) -> str:
    return "'" + path.as_posix() + "'"


def test_transactions_match_ibm_schema(india):
    ours = pq.read_schema(india / "processed" / "transactions.parquet")
    ibm = pq.read_schema(FIXTURE_IBM / "processed" / "transactions.parquet")
    assert ours.names == IBM_TX_COLUMNS
    for name in IBM_TX_COLUMNS:
        assert ours.field(name).type == ibm.field(name).type, name


def test_values_are_indian(india):
    con = duckdb.connect()
    tx = _sql(india / "processed" / "transactions.parquet")
    def distinct(col: str) -> set:
        return {r[0] for r in con.execute(f"SELECT DISTINCT {col} FROM {tx}").fetchall()}

    currencies, formats = distinct("payment_currency"), distinct("payment_format")
    assert currencies == {"Rupee"}
    assert {"UPI", "IMPS", "NEFT", "Cash"} <= formats
    assert formats <= {"UPI", "IMPS", "NEFT", "RTGS", "Card", "Cash", "Wallet"}
    # Bank ids are numeric (the account-key function needs that) and in the 9001-9900 range.
    banks = {r[0] for r in con.execute(
        f"SELECT sender_bank_id FROM {tx} UNION SELECT receiver_bank_id FROM {tx}").fetchall()}
    assert all(b.isdigit() and 9001 <= int(b) <= 9900 for b in banks)
    first, last = con.execute(f"SELECT min(timestamp), max(timestamp) FROM {tx}").fetchone()
    # Dormant accounts carry one credit from a year before they wake up (MuleScope's backstory).
    assert first.year >= 2025 and last < datetime(2026, 12, 1)


def test_labels_live_outside_processed(india):
    processed = {p.name for p in (india / "processed").iterdir()}
    assert "membership.parquet" not in processed and "truth.parquet" not in processed
    assert (india / "labels" / "membership.parquet").is_file()


def test_laundering_only_from_suspicious_scenarios_in_window(india):
    con = duckdb.connect()
    tx = _sql(india / "processed" / "transactions.parquet")
    m = _sql(india / "labels" / "membership.parquet")
    window_start = datetime.fromisoformat(
        __import__("json").loads((india / "manifest.json").read_text())["window"][0])
    rows = con.execute(
        f"SELECT t.is_laundering, m.scenario_type, t.timestamp FROM {tx} t"
        f" LEFT JOIN {m} m USING (transaction_id) WHERE t.is_laundering = 1").fetchall()
    assert rows, "the planted mules must produce laundering transfers"
    for _, scenario, ts in rows:
        assert build.is_suspicious(scenario)
        assert ts >= window_start
    legit = con.execute(
        f"SELECT count(*) FROM {tx} t JOIN {m} m USING (transaction_id)"
        " WHERE t.is_laundering = 1 AND (m.scenario_type LIKE 'seller.%'"
        " OR m.scenario_type LIKE 'group.%' OR m.scenario_type = 'structuring.cash_business')"
    ).fetchone()[0]
    assert legit == 0


def test_profiles_keyed_like_transactions(india):
    con = duckdb.connect()
    tx = _sql(india / "processed" / "transactions.parquet")
    prof = _sql(india / "processed" / "profiles.parquet")
    key = canonical_account_key_sql("sender_bank_id", "sender_account_id")
    missing = con.execute(
        f"SELECT count(*) FROM (SELECT DISTINCT {key} k FROM {tx} WHERE sender_bank_id = '9001'"
        f" AND sender_account_id <> '{CASH_ACCOUNT}') s"
        f" WHERE k NOT IN (SELECT account_key FROM {prof})").fetchone()[0]
    assert missing == 0


def test_scores_hold_rule_hits_only(india):
    scores = pq.read_table(india / "processed" / "scores_primary_test.parquet").to_pylist()
    assert scores, "the planted mules and structurers must trip the rules"
    assert all(s["rule_ids"] for s in scores)
    assert all(set(s["rule_ids"]) <= {"IN-R1", "IN-R2", "IN-M1"} for s in scores)


def test_r1_hits_are_cash_just_under_50000(india):
    con = duckdb.connect()
    tx = _sql(india / "processed" / "transactions.parquet")
    s = _sql(india / "processed" / "scores_primary_test.parquet")
    rows = con.execute(
        f"SELECT CAST(t.amount_paid AS DOUBLE), t.sender_account_id FROM {s} s JOIN {tx} t"
        " USING (transaction_id) WHERE list_contains(s.rule_ids, 'IN-R1')").fetchall()
    assert rows
    assert all(R1_LOW <= amount < R1_HIGH and sender == CASH_ACCOUNT for amount, sender in rows)


def test_planted_structurers_are_caught_and_cash_shops_are_not(india):
    con = duckdb.connect()
    tx = _sql(india / "processed" / "transactions.parquet")
    s = _sql(india / "processed" / "scores_primary_test.parquet")
    truth = _sql(india / "labels" / "truth.parquet")
    receiver = canonical_account_key_sql("t.receiver_bank_id", "t.receiver_account_id")
    flagged = {r[0] for r in con.execute(
        f"SELECT {receiver} FROM {s} s JOIN {tx} t USING (transaction_id)"
        " WHERE list_contains(s.rule_ids, 'IN-R1') OR list_contains(s.rule_ids, 'IN-R2')"
    ).fetchall()}
    planted = dict(con.execute(f"SELECT account_key, scenario_type FROM {truth}").fetchall())
    structurers = {k for k, v in planted.items() if v.startswith("structuring.under_")}
    shops = {k for k, v in planted.items() if v == "structuring.cash_business"}
    assert structurers and structurers <= flagged
    assert not (shops & flagged)


def test_build_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for out in (a, b):
        build.write(out, seed=3, params=build.load_params(), customers=80, count_scale=1)
    ta = pq.read_table(a / "processed" / "transactions.parquet")
    tb = pq.read_table(b / "processed" / "transactions.parquet")
    assert ta.equals(tb)


def test_evidence_store_reads_both_datasets(india, monkeypatch):
    from fraudlens.config import get_settings
    from fraudlens.tools.evidence import EvidenceStore

    monkeypatch.setenv("FRAUDLENS_DATA_DIR", str(FIXTURE_IBM))
    monkeypatch.setenv("FRAUDLENS_INDIA_DATA_DIR", str(india))
    get_settings.cache_clear()
    try:
        store = EvidenceStore(get_settings())
        try:
            cols = [r[0] for r in store.sql("DESCRIBE txn")]
            assert "is_laundering" not in cols
            currencies = {r[0] for r in store.sql("SELECT DISTINCT payment_currency FROM txn")}
            assert "Rupee" in currencies and len(currencies) > 1  # IBM's currencies too
            n_india = store.sql("SELECT count(*) FROM txn WHERE sender_bank_id = '9001'")[0][0]
            assert n_india > 0
            assert store.sql("SELECT count(*) FROM profiles WHERE account_key LIKE '4:9001%'")[0][0]
        finally:
            store.close()
    finally:
        get_settings.cache_clear()


def test_evidence_store_without_india_is_unchanged(monkeypatch):
    from fraudlens.config import get_settings
    from fraudlens.tools.evidence import _parquet

    monkeypatch.setenv("FRAUDLENS_DATA_DIR", str(FIXTURE_IBM))
    monkeypatch.delenv("FRAUDLENS_INDIA_DATA_DIR", raising=False)
    get_settings.cache_clear()
    try:
        from fraudlens.datasets import processed_dirs

        dirs = processed_dirs(get_settings())
        assert dirs == [FIXTURE_IBM / "processed"]
        assert _parquet(dirs, "transactions.parquet").startswith("read_parquet('")
        assert "union_by_name" not in _parquet(dirs, "transactions.parquet")
    finally:
        get_settings.cache_clear()


def test_india_minute_rows_use_receiver_for_cash_deposits(india, monkeypatch):
    from fraudlens.config import get_settings
    from fraudlens.replay.scoring import minute_rows

    monkeypatch.setenv("FRAUDLENS_DATA_DIR", str(FIXTURE_IBM))
    monkeypatch.setenv("FRAUDLENS_INDIA_DATA_DIR", str(india))
    get_settings.cache_clear()
    try:
        settings = get_settings()
        hit = next(s for s in pq.read_table(
            india / "processed" / "scores_primary_test.parquet").to_pylist()
            if "IN-R1" in s["rule_ids"])
        rows = minute_rows(settings, hit["ts"].replace(second=0, microsecond=0), "india")
        row = next(r for r in rows if r[0] == hit["transaction_id"])
        assert row[4].startswith("4:9001") and not row[4].endswith(":" + CASH_ACCOUNT)
    finally:
        get_settings.cache_clear()


def test_ibm_prompt_is_unchanged_and_india_prompt_is_indian():
    # Run 3's prompt (v2, sha c3665138...) must stay byte-identical for IBM alerts.
    assert prompts.PROMPT_SHA256.startswith("c3665138")
    assert prompts.system_prompt("ibm") == (
        prompts.SYSTEM_PROMPT, prompts.PROMPT_VERSION, prompts.PROMPT_SHA256)
    text, version, _ = prompts.system_prompt("india")
    assert version == "v2-india"
    assert "IN-M1" in text and "MULE" in text and "STRUCTURING" in text
    assert "R1 structuring, R2 velocity" not in text and "IBM AML patterns" not in text
    assert "Regulations and citations" in text and "Untrusted data" in text


def test_new_typologies_are_allowed():
    assert {"MULE", "STRUCTURING"} <= set(Typology.__args__)


def test_india_eval_set_has_mule_and_structuring_strata(india):
    from fraudlens.eval.eval_set import EvalSet, build_eval_set

    p = india / "processed"
    es = build_eval_set(p / "scores_primary_test.parquet", p / "transactions.parquet",
                        india / "labels" / "membership.parquet", n_tp=12, n_fp=8, seed=7)
    es.dataset = "india"
    assert {k for k in es.strata if k.startswith("tp:")} <= {"tp:MULE", "tp:STRUCTURING"}
    assert "tp:MULE" in es.strata and "tp:STRUCTURING" in es.strata
    assert any(k.startswith("fp:") for k in es.strata)
    assert EvalSet.from_json(es.to_json()).dataset == "india"
    # An eval set written before P13 has no dataset field and still loads as IBM.
    old = es.to_json().replace('"dataset": "india",', "")
    assert EvalSet.from_json(old).dataset == "ibm"


def test_gemini2_eval_runs_record_the_gemini_model():
    from fraudlens.config import Settings
    from fraudlens.eval.runner import _provider_model

    s = Settings(gemini_model="gemini-x")
    assert _provider_model(s, "gemini2") == _provider_model(s, "gemini") == "gemini-x"
