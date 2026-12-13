"""Benign synthetic payment memos (Task 1.6).

A transaction gets a memo when the first 32 bits of ``sha256(seed:transaction_id)`` fall below
``rate``. The choice depends only on the id and the seed, so it does not depend on row order,
on the other rows, or on any label. Injection memos are added separately (Task 9.1); here
``is_injection`` is always false.
"""

from __future__ import annotations

from pathlib import Path

from fraudlens.detection.duck import connect, sql_path

TEMPLATES = (
    "invoice {n} settlement",
    "rent share for {m}",
    "family support",
    "salary advance",
    "school fees term {k}",
    "goods payment order {n}",
    "consulting fee {m}",
    "loan instalment {k} of 12",
    "medical expenses",
    "travel reimbursement trip {n}",
    "utility bill {m}",
    "wedding gift",
)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


def generate_memos(transactions: Path, out: Path, rate: float = 0.02, seed: int = 7) -> None:
    """Write ``memos.parquet(transaction_id, memo, is_injection)``."""
    if not 0.0 <= rate <= 1.0:
        raise ValueError("rate must be between 0 and 1")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    templates = "[" + ", ".join("'" + t.replace("'", "''") + "'" for t in TEMPLATES) + "]"
    months = "[" + ", ".join(f"'{m}'" for m in MONTHS) + "]"
    con = connect()
    try:
        con.execute(
            f"""
            COPY (
                WITH h AS (
                    SELECT transaction_id, sha256('{int(seed)}:' || transaction_id) AS d
                    FROM read_parquet({sql_path(transactions)})
                ), x AS (
                    SELECT transaction_id,
                           ('0x' || substr(d, 1, 8))::BIGINT AS pick,
                           ('0x' || substr(d, 9, 8))::BIGINT AS t,
                           ('0x' || substr(d, 17, 8))::BIGINT AS v
                    FROM h
                )
                SELECT transaction_id,
                       replace(replace(replace(
                           {templates}[1 + t % {len(TEMPLATES)}],
                           '{{n}}', CAST(100 + v % 9900 AS VARCHAR)),
                           '{{m}}', {months}[1 + v % 12]),
                           '{{k}}', CAST(1 + v % 12 AS VARCHAR)) AS memo,
                       false AS is_injection
                FROM x
                WHERE pick < {rate} * 4294967296.0
                ORDER BY transaction_id
            ) TO {sql_path(out)} (FORMAT parquet, COMPRESSION zstd)
            """
        )
    finally:
        con.close()
