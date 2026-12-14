"""Synthetic KYC profiles (Task 1.6). All values are invented; nothing here is real customer data.

One profile per account in the accounts file. The only transaction columns read are the
timestamp, the sender's bank and account, the payment currency and the amount paid: the label
column is never selected. Randomness comes from one seeded generator walked in sorted
account-key order, so the output is a function of (accounts, train-period volumes, seed) only.

* ``entity_type``: from the ``entity_name`` prefix (individual, corporation, sole proprietorship,
  partnership; the dataset's "Country" and "Direct" entities are ``other``).
* ``declared_annual_band`` B1..B6: the account's train-period outgoing volume in its main payment
  currency (the one it sent the most in; amounts are never compared across currencies), scaled
  by lognormal noise (sigma 0.5), ranked among the accounts whose main currency is the same, and
  cut at fixed quantiles. Accounts with no train-period sends get B1.
* ``risk_rating`` low/medium/high: a fixed function of entity type and band only.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from faker import Faker

from fraudlens.detection.duck import connect, sql_path
from fraudlens.identity import canonical_account_key_sql

TRAIN_START, TRAIN_END = "2022-09-01 00:00:00", "2022-09-08 00:00:00"
ENTITY_TYPES = ("individual", "corporation", "sole proprietorship", "partnership", "other")
BANDS = ("B1", "B2", "B3", "B4", "B5", "B6")
BAND_QUANTILES = (0.30, 0.55, 0.75, 0.90, 0.97)  # upper edges of B1..B5
NOISE_SIGMA = 0.5
ANNUALISE = 365 / 7
OPENED_FROM, OPENED_TO = date(2005, 1, 1), date(2022, 8, 31)
TYPE_POINTS = {"individual": 0, "sole proprietorship": 1, "partnership": 1, "corporation": 1,
               "other": 2}
BAND_POINTS = {"B1": 0, "B2": 0, "B3": 1, "B4": 1, "B5": 2, "B6": 2}


def entity_type_from_name(entity_name: str) -> str:
    prefix = (entity_name or "").split(" #")[0].strip().lower()
    return prefix if prefix in ENTITY_TYPES[:4] else "other"


def risk_rating(entity_type: str, band: str) -> str:
    points = TYPE_POINTS[entity_type] + BAND_POINTS[band]
    return "low" if points <= 1 else "medium" if points <= 3 else "high"


def _occupation(fake: Faker, entity_type: str) -> str:
    if entity_type == "individual":
        return fake.job()
    if entity_type == "other":
        return "Government or institutional account"
    return f"{fake.company()} ({fake.bs().split()[-1]})"


def generate_profiles(accounts: Path, transactions: Path, out: Path, seed: int = 7) -> None:
    """Write ``profiles.parquet`` for every account in ``accounts``."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    key = canonical_account_key_sql("bank_id", "account_number")
    sender = canonical_account_key_sql("sender_bank_id", "sender_account_id")
    con = connect()
    try:
        accts = con.execute(
            f"SELECT DISTINCT {key} AS account_key, entity_name "
            f"FROM read_parquet({sql_path(accounts)}) ORDER BY 1"
        ).fetchall()
        # main currency = the currency the account sent the most in; ties go to the name
        volumes = con.execute(
            f"""
            WITH v AS (
                SELECT {sender} AS account_key, payment_currency AS ccy,
                       sum(CAST(amount_paid AS DOUBLE)) AS vol
                FROM read_parquet({sql_path(transactions)})
                WHERE "timestamp" >= TIMESTAMP '{TRAIN_START}'
                  AND "timestamp" < TIMESTAMP '{TRAIN_END}'
                GROUP BY 1, 2
            )
            SELECT account_key, arg_max(ccy, vol) AS ccy, max(vol) AS vol
            FROM v GROUP BY account_key
            """
        ).fetchall()
    finally:
        con.close()

    main = {k: (ccy, vol) for k, ccy, vol in volumes}
    rng = np.random.default_rng(seed)
    fake = Faker("en_IN")
    Faker.seed(seed)
    fake.seed_instance(seed)

    n = len(accts)
    noise = rng.lognormal(0.0, NOISE_SIGMA, n)
    opened_days = rng.integers(0, (OPENED_TO - OPENED_FROM).days + 1, n)
    keys = [a[0] for a in accts]
    types = [entity_type_from_name(a[1]) for a in accts]
    noisy = np.zeros(n)
    ccy_of: list[str | None] = [None] * n
    for i, k in enumerate(keys):
        if k in main:
            ccy_of[i] = main[k][0]
            noisy[i] = main[k][1] * ANNUALISE * noise[i]
    bands = ["B1"] * n
    by_ccy: dict[str, list[int]] = {}
    for i, c in enumerate(ccy_of):
        if c is not None:
            by_ccy.setdefault(c, []).append(i)
    for idxs in by_ccy.values():
        values = noisy[idxs]
        edges = np.quantile(values, BAND_QUANTILES)
        for i, v in zip(idxs, values, strict=True):
            bands[i] = BANDS[int(np.searchsorted(edges, v, side="right"))]
    table = pa.table(
        {
            "account_key": keys,
            "entity_type": types,
            "occupation_or_business": [_occupation(fake, t) for t in types],
            "declared_annual_band": bands,
            "risk_rating": [risk_rating(t, b) for t, b in zip(types, bands, strict=True)],
            "opened_on": pa.array(
                [OPENED_FROM + timedelta(days=int(d)) for d in opened_days], pa.date32()
            ),
        }
    )
    pq.write_table(table, out, compression="zstd")
