"""Task 1.6: synthetic KYC profiles and benign memos."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from fraudlens.identity import canonical_account_key
from fraudlens.synth.kyc import BANDS, ENTITY_TYPES, generate_profiles, risk_rating
from fraudlens.synth.memos import generate_memos
from tests.conftest import FIXTURE_DATA_DIR

ACCOUNTS = FIXTURE_DATA_DIR / "processed" / "accounts.parquet"
TX = FIXTURE_DATA_DIR / "processed" / "transactions.parquet"
DEC = pa.decimal128(19, 6)


def read(path):
    return pq.read_table(path).to_pylist()


def test_profiles_deterministic_by_seed(tmp_path):
    generate_profiles(ACCOUNTS, TX, tmp_path / "a.parquet", seed=7)
    generate_profiles(ACCOUNTS, TX, tmp_path / "b.parquet", seed=7)
    generate_profiles(ACCOUNTS, TX, tmp_path / "c.parquet", seed=8)
    assert read(tmp_path / "a.parquet") == read(tmp_path / "b.parquet")
    assert read(tmp_path / "a.parquet") != read(tmp_path / "c.parquet")


def test_profiles_independent_of_labels(tmp_path):
    con = duckdb.connect()
    flipped, dropped = tmp_path / "flipped.parquet", tmp_path / "dropped.parquet"
    src = TX.as_posix()
    con.execute(
        f"COPY (SELECT * REPLACE (1 - is_laundering AS is_laundering) FROM '{src}') "
        f"TO '{flipped.as_posix()}' (FORMAT parquet)"
    )
    con.execute(
        f"COPY (SELECT * EXCLUDE (is_laundering) FROM '{src}') "
        f"TO '{dropped.as_posix()}' (FORMAT parquet)"
    )
    for name, path in (("base", TX), ("flip", flipped), ("drop", dropped)):
        generate_profiles(ACCOUNTS, path, tmp_path / f"{name}.parquet")
    base = read(tmp_path / "base.parquet")
    assert base == read(tmp_path / "flip.parquet") == read(tmp_path / "drop.parquet")


def test_every_account_has_profile(tmp_path):
    generate_profiles(ACCOUNTS, TX, tmp_path / "p.parquet")
    rows = read(tmp_path / "p.parquet")
    accounts = pq.read_table(ACCOUNTS).to_pylist()
    expected = {canonical_account_key(a["bank_id"], a["account_number"]) for a in accounts}
    keys = [r["account_key"] for r in rows]
    assert set(keys) == expected and len(keys) == len(set(keys))
    for r in rows:
        assert r["entity_type"] in ENTITY_TYPES
        assert r["declared_annual_band"] in BANDS
        assert r["risk_rating"] in {"low", "medium", "high"}
        assert r["occupation_or_business"]
        assert r["opened_on"] < date(2022, 9, 1)
    assert pq.read_table(tmp_path / "p.parquet").column_names == [
        "account_key", "entity_type", "occupation_or_business", "declared_annual_band",
        "risk_rating", "opened_on",
    ]


def test_risk_depends_only_on_entity_type_and_band(tmp_path):
    generate_profiles(ACCOUNTS, TX, tmp_path / "p.parquet")
    seen: dict[tuple[str, str], set[str]] = {}
    for r in read(tmp_path / "p.parquet"):
        seen.setdefault((r["entity_type"], r["declared_annual_band"]), set()).add(r["risk_rating"])
        assert r["risk_rating"] == risk_rating(r["entity_type"], r["declared_annual_band"])
    assert all(len(v) == 1 for v in seen.values())
    assert risk_rating("individual", "B1") == "low" and risk_rating("other", "B6") == "high"


def test_bands_never_mix_currencies(tmp_path):
    """A huge amount in another currency must not move anyone's band in this currency."""
    def tx_file(name, extra):
        rows = [(f"u{i}", "US Dollar", 100 * (i + 1)) for i in range(10)] + extra
        table = pa.table({
            "timestamp": pa.array([date(2022, 9, 2)] * len(rows), pa.date32()).cast(
                pa.timestamp("us")),
            "sender_bank_id": ["010"] * len(rows),
            "sender_account_id": [r[0] for r in rows],
            "payment_currency": [r[1] for r in rows],
            "amount_paid": pa.array([Decimal(r[2]) for r in rows], DEC),
        })
        path = tmp_path / name
        pq.write_table(table, path)
        return path

    accounts = tmp_path / "accounts.parquet"
    ids = [f"u{i}" for i in range(10)] + ["whale"]
    pq.write_table(pa.table({
        "bank_name": ["B"] * 11, "bank_id": ["010"] * 11, "account_number": ids,
        "entity_id": ids, "entity_name": [f"Individual #{i}" for i in ids],
    }), accounts)
    small = tx_file("small.parquet", [])
    big = tx_file("big.parquet", [("whale", "Yen", 10**12)])
    generate_profiles(accounts, small, tmp_path / "p_small.parquet")
    generate_profiles(accounts, big, tmp_path / "p_big.parquet")
    by = {r["account_key"]: r["declared_annual_band"] for r in read(tmp_path / "p_small.parquet")}
    by_big = {r["account_key"]: r["declared_annual_band"] for r in read(tmp_path / "p_big.parquet")}
    usd = [canonical_account_key("010", f"u{i}") for i in range(10)]
    assert {k: by[k] for k in usd} == {k: by_big[k] for k in usd}
    assert by[canonical_account_key("010", "whale")] == "B1"  # no sends: lowest band


def ids_file(path, n=20000):
    ids = [hashlib.sha256(str(i).encode()).hexdigest() for i in range(n)]
    pq.write_table(pa.table({"transaction_id": ids}), path)
    return ids


def test_memo_rate(tmp_path):
    ids = ids_file(tmp_path / "tx.parquet")
    generate_memos(tmp_path / "tx.parquet", tmp_path / "m.parquet", rate=0.02, seed=7)
    rows = read(tmp_path / "m.parquet")
    assert 300 <= len(rows) <= 500  # 2% of 20,000 = 400
    assert {r["transaction_id"] for r in rows} <= set(ids)
    assert all(r["memo"] and "{" not in r["memo"] for r in rows)
    assert not any(r["is_injection"] for r in rows)
    assert len({r["memo"] for r in rows}) > 5


def test_memos_depend_only_on_id_and_seed(tmp_path):
    ids = ids_file(tmp_path / "tx.parquet", n=5000)
    pq.write_table(pa.table({"transaction_id": ids[::-1][:3000]}), tmp_path / "part.parquet")
    generate_memos(tmp_path / "tx.parquet", tmp_path / "a.parquet", rate=0.1, seed=7)
    generate_memos(tmp_path / "part.parquet", tmp_path / "b.parquet", rate=0.1, seed=7)
    generate_memos(tmp_path / "tx.parquet", tmp_path / "c.parquet", rate=0.1, seed=9)
    a = {r["transaction_id"]: r["memo"] for r in read(tmp_path / "a.parquet")}
    b = {r["transaction_id"]: r["memo"] for r in read(tmp_path / "b.parquet")}
    c = {r["transaction_id"]: r["memo"] for r in read(tmp_path / "c.parquet")}
    assert all(a[k] == v for k, v in b.items())  # the same ids get the same memos in a subset
    assert set(b) == {k for k in a if k in set(ids[::-1][:3000])}
    assert a != c


def test_memo_rate_extremes(tmp_path):
    ids_file(tmp_path / "tx.parquet", n=500)
    generate_memos(tmp_path / "tx.parquet", tmp_path / "none.parquet", rate=0.0)
    generate_memos(tmp_path / "tx.parquet", tmp_path / "all.parquet", rate=1.0)
    assert len(read(tmp_path / "none.parquet")) == 0
    assert len(read(tmp_path / "all.parquet")) == 500
