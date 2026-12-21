"""Rules for the synthetic Indian dataset (label-free; thresholds come from the cited rules).

* ``IN-R1`` structuring below ₹50,000: a branch cash deposit of ₹45,000-49,999 into an account
  that has had at least 3 such deposits in the 7 days up to and including it. ₹50,000 is where
  RBI KYC Directions 2025 (commercial banks) para 21(5) requires identification of a walk-in
  customer, and para 21(6) names structuring below it.
* ``IN-R2`` cash just under the ₹10 lakh report: a cash deposit of at least ₹50,000 after which
  the account's cash deposits in the trailing 30 days number at least 3 and total ₹9-10 lakh.
  PML Rules 2005 Rule 3, clause (A) makes cash over ₹10 lakh a month (integrally connected)
  reportable.
* ``IN-M1`` mule fan-in then drain: a payment out of an account that, in the 48 hours up to it,
  was credited by at least 8 distinct senders with at least ₹50,000 in total, and whose payments
  out in those 48 hours (including this one) are at least 80% of those credits. This is the
  pattern the RBI mule-account directions of 27 Nov 2026 target.

Each rule fires at most once per account per day (the first qualifying transaction), so one mule
gives one alert a day, not one per sweep. Nothing here reads ``is_laundering``.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import duckdb
import pyarrow as pa

from fraudlens.identity import canonical_account_key_sql

CASH_ACCOUNT = "CASH"  # the branch cash counter (see fraudlens.india.build)

RULES = {
    "IN-R1": "Cash deposits just under Rs 50,000 (KYC identification threshold), 3+ in 7 days",
    "IN-R2": "Cash deposits in 30 days totalling Rs 9-10 lakh (just under the cash report)",
    "IN-M1": "Mule pattern: 8+ senders in 48h, 80%+ of the money out again within 48h",
}

R1_LOW, R1_HIGH, R1_COUNT, R1_DAYS = 45_000, 50_000, 3, 7
R2_MIN_DEPOSIT, R2_LOW, R2_HIGH, R2_COUNT, R2_DAYS = 50_000, 900_000, 1_000_000, 3, 30
M1_SENDERS, M1_MIN_IN, M1_DRAIN, M1_HOURS, M1_MIN_OUT = 8, 50_000, 0.8, 48, 5_000


def _sql(tx: str) -> str:
    receiver = canonical_account_key_sql("receiver_bank_id", "receiver_account_id")
    sender = canonical_account_key_sql("sender_bank_id", "sender_account_id")
    cash = f"sender_account_id = '{CASH_ACCOUNT}' AND payment_format = 'Cash'"
    return f"""
    WITH t AS (
        SELECT transaction_id, timestamp AS ts, CAST(amount_paid AS DOUBLE) AS amt,
               {sender} AS s_key, {receiver} AS r_key,
               sender_account_id, receiver_account_id, payment_format
        FROM read_parquet('{tx}')
    ),
    deposits AS (
        SELECT transaction_id, ts, amt, r_key AS acct,
               count(*) FILTER (WHERE amt >= {R1_LOW} AND amt < {R1_HIGH}) OVER w7 AS r1_n,
               count(*) OVER w30 AS r2_n, sum(amt) OVER w30 AS r2_sum
        FROM t WHERE {cash}
        WINDOW w7 AS (PARTITION BY r_key ORDER BY ts
                      RANGE BETWEEN INTERVAL {R1_DAYS} DAYS PRECEDING AND CURRENT ROW),
               w30 AS (PARTITION BY r_key ORDER BY ts
                       RANGE BETWEEN INTERVAL {R2_DAYS} DAYS PRECEDING AND CURRENT ROW)
    ),
    r1 AS (
        SELECT transaction_id, ts, acct, 'IN-R1' AS rule FROM deposits
        WHERE amt >= {R1_LOW} AND amt < {R1_HIGH} AND r1_n >= {R1_COUNT}
    ),
    r2 AS (
        SELECT transaction_id, ts, acct, 'IN-R2' AS rule FROM deposits
        WHERE amt >= {R2_MIN_DEPOSIT} AND r2_n >= {R2_COUNT}
          AND r2_sum >= {R2_LOW} AND r2_sum < {R2_HIGH}
    ),
    flows AS (  -- each transaction twice: as a credit to the receiver, a debit from the sender
        SELECT r_key AS acct, ts, amt AS credit, 0.0 AS debit, s_key AS other,
               NULL AS transaction_id FROM t WHERE receiver_account_id <> '{CASH_ACCOUNT}'
        UNION ALL
        SELECT s_key, ts, 0.0, amt, r_key, transaction_id FROM t
        WHERE sender_account_id <> '{CASH_ACCOUNT}'
    ),
    m AS (
        SELECT f.transaction_id, f.ts, f.acct, f.debit,
               (SELECT count(DISTINCT g.other) FROM flows g
                 WHERE g.acct = f.acct AND g.credit > 0
                   AND g.ts > f.ts - INTERVAL {M1_HOURS} HOURS AND g.ts <= f.ts) AS senders,
               (SELECT coalesce(sum(g.credit), 0) FROM flows g
                 WHERE g.acct = f.acct AND g.ts > f.ts - INTERVAL {M1_HOURS} HOURS
                   AND g.ts <= f.ts) AS money_in,
               (SELECT coalesce(sum(g.debit), 0) FROM flows g
                 WHERE g.acct = f.acct AND g.ts > f.ts - INTERVAL {M1_HOURS} HOURS
                   AND g.ts <= f.ts) AS money_out
        FROM flows f WHERE f.debit >= {M1_MIN_OUT} AND f.ts >= $start AND f.ts < $end
    ),
    m1 AS (
        SELECT transaction_id, ts, acct, 'IN-M1' AS rule FROM m
        WHERE senders >= {M1_SENDERS} AND money_in >= {M1_MIN_IN}
          AND money_out >= {M1_DRAIN} * money_in
    ),
    hits AS (
        SELECT * FROM r1 UNION ALL SELECT * FROM r2 UNION ALL SELECT * FROM m1
    ),
    first_per_day AS (
        SELECT transaction_id, ts, rule FROM hits
        WHERE ts >= $start AND ts < $end
        QUALIFY row_number() OVER (PARTITION BY acct, rule, CAST(ts AS DATE)
                                   ORDER BY ts, transaction_id) = 1
    )
    SELECT transaction_id, min(ts) AS ts, CAST(count(DISTINCT rule) AS FLOAT) AS score,
           list(DISTINCT rule ORDER BY rule) AS rule_ids
    FROM first_per_day GROUP BY transaction_id ORDER BY ts, transaction_id
    """


def score_window(transactions: Path, start: datetime, end: datetime) -> pa.Table:
    """``(transaction_id, ts, score, rule_ids)`` for every rule hit with ``start <= ts < end``.

    History before ``start`` is read for the trailing windows. ``score`` is the number of
    distinct rules hit (there is no model score for this dataset).
    """
    con = duckdb.connect()
    try:
        tx = str(transactions).replace("\\", "/").replace("'", "''")
        result = con.execute(_sql(tx), {"start": start, "end": end})
        if hasattr(result, "to_arrow_table"):  # duckdb 2.x
            return result.to_arrow_table()
        return result.fetch_arrow_table()
    finally:
        con.close()
