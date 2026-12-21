"""Build the synthetic Indian dataset in FraudLens's own file layout.

    python -m fraudlens.india.build --out data/india [--seed 42] [--customers 1500]

Writes, under ``<out>/processed/`` (the same names the tools, replay and evaluation read for IBM):

* ``transactions.parquet``: one row per transfer, the cleaned IBM schema (``transaction_id``,
  ``timestamp``, ``sender_bank_id``, ``sender_account_id``, ``receiver_bank_id``,
  ``receiver_account_id``, ``amount_received``, ``receiving_currency``, ``amount_paid``,
  ``payment_currency``, ``payment_format``, ``is_laundering``). Times are IST wall-clock, naive,
  like IBM's. Currency is ``Rupee``. Formats are UPI, IMPS, NEFT, RTGS, Card, Cash, Wallet.
* ``accounts.parquet``: our bank's accounts and the outside parties they deal with.
* ``profiles.parquet``: synthetic KYC for our bank's accounts (keyed like IBM's profiles).
* ``memos.parquet``: the payment remarks (narration), which the tools treat as untrusted.
* ``scores_primary_test.parquet``: rule hits only, for the 14-day alert window (see
  ``fraudlens.india.rules``). Rows with no rule hit are left out on purpose: replay turns a
  score into an alert by daily rank, and a rules-only dataset has no model score to rank.

and, outside ``processed/`` so no tool can read them:

* ``labels/membership.parquet``: ``transaction_id, scenario_type, typology, label`` for every
  transfer a planted scenario made (evaluation only, like IBM's patterns file; ``typology`` is
  the expected report label: MULE, STRUCTURING or NONE).
* ``labels/truth.parquet``: one row per planted account (``account_key``, scenario, expected
  disposition, planted signals).

Labels: a transfer is laundering when a suspicious scenario planted it (``mule.*``,
``dormant.mule_like``, ``structuring.under_*``) and it falls inside the alert window. Background
activity and backstories are never labelled, and neither is anything a legitimate scenario made.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import yaml
from faker import Faker

import fraudlens.india.datagen.scenarios  # noqa: F401  (registers the scenario classes)
from fraudlens.identity import canonical_account_key
from fraudlens.india.datagen.context import GenContext
from fraudlens.india.datagen.factories.background import build_population
from fraudlens.india.datagen.factories.counterparties import build_counterparty_pools
from fraudlens.india.datagen.factories.names import OTHER_BANK_PREFIXES, OUR_BANK_PREFIX
from fraudlens.india.datagen.ledger import CREDIT, FinalLedger
from fraudlens.india.datagen.scenarios.base import registered_scenarios
from fraudlens.india.datagen.scenarios.mule_and_dormant import INJECTED_REMARKS
from fraudlens.india.datagen.timebase import IST_OFFSET_S, Timebase
from fraudlens.india.rules import CASH_ACCOUNT, score_window

CONFIG = Path(__file__).with_name("scenarios.yaml")
CURRENCY = "Rupee"
DEPOSIT_NAME = "Branch cash deposit"
SUSPICIOUS = ("mule.", "dormant.mule_like", "structuring.under_")

FORMATS = {
    "upi": "UPI",
    "imps": "IMPS",
    "neft": "NEFT",
    "rtgs": "RTGS",
    "card_pos": "Card",
    "atm": "Cash",
    "cash_deposit": "Cash",
    "wallet_load": "Wallet",
}

# Fictional bank names for the generator's fictional IFSC prefixes (no real bank is named).
BANK_NAMES = {OUR_BANK_PREFIX: "FraudLens Demo Bank"} | {
    p: f"Partner Bank {p}" for p in OTHER_BANK_PREFIXES
}
EXTERNAL_BANK = "EXTN0000000"  # merchants and wallets with no IFSC in the generator
# FraudLens account keys need numeric bank ids (IBM's convention), so each fictional IFSC
# prefix gets one; the IFSC itself is kept in accounts.parquet.
BANK_CODES = {OUR_BANK_PREFIX: "9001", "EXTN": "9900"} | {
    p: str(9002 + i) for i, p in enumerate(OTHER_BANK_PREFIXES)
}


def bank_code(ifsc: str) -> str:
    """Numeric bank id for an IFSC-style code (``DEMO0200666`` -> ``9001``)."""
    return BANK_CODES[ifsc[:4]]

# Declared annual income or turnover (rupees) -> the profile band shown to the agent.
BAND_EDGES = (200_000, 500_000, 1_000_000, 2_500_000, 10_000_000)
BANDS = ("B1", "B2", "B3", "B4", "B5", "B6")

TX_SCHEMA = pa.schema([
    ("transaction_id", pa.string()),
    ("timestamp", pa.timestamp("us")),
    ("sender_bank_id", pa.string()),
    ("sender_account_id", pa.string()),
    ("receiver_bank_id", pa.string()),
    ("receiver_account_id", pa.string()),
    ("amount_received", pa.decimal128(19, 6)),
    ("receiving_currency", pa.string()),
    ("amount_paid", pa.decimal128(19, 6)),
    ("payment_currency", pa.string()),
    ("payment_format", pa.string()),
    ("is_laundering", pa.int32()),
])


def load_params(path: Path = CONFIG) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def generate(seed: int, params: dict[str, Any], customers: int | None = None,
             count_scale: int | None = None) -> tuple[GenContext, FinalLedger]:
    """Build the whole dataset in memory. Deterministic for a given seed and config."""
    ds = params["dataset"]
    customers = int(customers if customers is not None else ds["customers"])
    scale = int(count_scale if count_scale is not None else ds.get("count_scale", 1))
    tb = Timebase.build(date.fromisoformat(ds["as_of"]), ds["dataset_days"], ds["window_days"],
                        ds["history_days"])
    rng = np.random.default_rng(seed)
    faker = Faker("en_IN")
    faker.seed_instance(int(rng.integers(0, 2**31 - 1)))
    ctx = GenContext(rng=rng, faker=faker, tb=tb, params=params)
    build_counterparty_pools(ctx)
    planted = scale * sum(v["count"] for s in params["scenarios"].values()
                          for v in s["variants"].values())
    build_population(ctx, max(customers - planted, 0))
    for name, cls in sorted(registered_scenarios().items()):
        scenario = cls(ctx, params["scenarios"][name])
        for variant, vcfg in params["scenarios"][name]["variants"].items():
            for i in range(int(vcfg["count"]) * scale):
                ctx.ledger.tag = f"{name}.{variant}"
                try:
                    scenario.build(variant, i)
                finally:
                    ctx.ledger.tag = None
    ledger = ctx.ledger.finalize(ctx.base_opening, ctx.opened_in_dataset(), DEPOSIT_NAME)
    return ctx, ledger


@dataclass(frozen=True)
class Party:
    bank_id: str
    account_id: str


def _ist(ts: int) -> datetime:
    """UTC epoch second -> naive IST wall-clock time (IBM's timestamps are naive too)."""
    return datetime(1970, 1, 1) + timedelta(seconds=int(ts) + IST_OFFSET_S)


def _tx_id(transfer_id: str) -> str:
    return hashlib.sha256(f"india:{transfer_id}".encode()).hexdigest()


def _party(ctx: GenContext, own: str, cp_type: str, cp_ref: str | None) -> Party:
    """The other side of a ledger row, as (bank id, account id)."""
    if cp_type == "account":
        acct = ctx.accounts[cp_ref]
        return Party(bank_code(acct.ifsc), acct.account_no)
    if cp_type in ("cash", "atm"):
        return Party(bank_code(ctx.accounts[own].ifsc), CASH_ACCOUNT)
    cp = ctx.counterparties[cp_ref]
    return Party(bank_code(cp.bank_ifsc or EXTERNAL_BANK), cp.id)


def is_suspicious(scenario_type: str | None) -> bool:
    return scenario_type is not None and scenario_type.startswith(SUSPICIOUS)


def expected_typology(scenario_type: str) -> str:
    """The report typology a planted scenario should get (the eval's typology ground truth)."""
    if scenario_type.startswith("structuring.under_"):
        return "STRUCTURING"
    if is_suspicious(scenario_type):
        return "MULE"
    return "NONE"


def transactions(ctx: GenContext, ledger: FinalLedger) -> tuple[pa.Table, pa.Table, pa.Table]:
    """(transactions, memos, membership): one transaction row per transfer group."""
    cols = ledger.cols
    order = np.lexsort((cols["sign"], cols["ts"], ledger.transfer_ids))
    tags = ctx.ledger.group_tags
    window = ctx.tb.window_start_ts
    rows: dict[str, list] = {f.name: [] for f in TX_SCHEMA}
    memo_ids, memo_text, memo_inj = [], [], []
    member_ids, member_type, member_label = [], [], []
    i, n = 0, len(order)
    while i < n:
        j = i
        tid = ledger.transfer_ids[order[i]]
        while j < n and ledger.transfer_ids[order[j]] == tid:
            j += 1
        side = [int(k) for k in order[i:j]]
        debit = next((k for k in side if cols["sign"][k] != CREDIT), None)
        credit = next((k for k in side if cols["sign"][k] == CREDIT), None)
        first = debit if debit is not None else credit
        acct_of = cols["account"][first]
        if debit is not None and credit is not None:  # both sides are our accounts
            s_acct = ctx.accounts[cols["account"][debit]]
            r_acct = ctx.accounts[cols["account"][credit]]
            sender = Party(bank_code(s_acct.ifsc), s_acct.account_no)
            receiver = Party(bank_code(r_acct.ifsc), r_acct.account_no)
        elif debit is not None:
            own = ctx.accounts[acct_of]
            sender = Party(bank_code(own.ifsc), own.account_no)
            receiver = _party(ctx, acct_of, cols["cp_type"][debit], cols["cp_ref"][debit])
        else:
            own = ctx.accounts[acct_of]
            receiver = Party(bank_code(own.ifsc), own.account_no)
            sender = _party(ctx, acct_of, cols["cp_type"][credit], cols["cp_ref"][credit])
        ts = int(cols["ts"][first])
        rupees = Decimal(int(cols["paise"][first])) / 100
        group = int(cols["group"][first])
        scenario = tags.get(group)
        label = int(is_suspicious(scenario) and ts >= window)
        tx_id = _tx_id(tid)
        for name, value in (
            ("transaction_id", tx_id), ("timestamp", _ist(ts)),
            ("sender_bank_id", sender.bank_id), ("sender_account_id", sender.account_id),
            ("receiver_bank_id", receiver.bank_id), ("receiver_account_id", receiver.account_id),
            ("amount_received", rupees), ("receiving_currency", CURRENCY),
            ("amount_paid", rupees), ("payment_currency", CURRENCY),
            ("payment_format", FORMATS.get(cols["channel"][first], "Other")),
            ("is_laundering", label),
        ):
            rows[name].append(value)
        remark = cols["remarks"][first]
        if remark:
            memo_ids.append(tx_id)
            memo_text.append(str(remark))
            memo_inj.append(any(text[:40] in str(remark) for text in INJECTED_REMARKS))
        if scenario is not None:
            member_ids.append(tx_id)
            member_type.append(scenario)
            member_label.append(label)
        i = j
    tx = pa.table(rows, schema=TX_SCHEMA).sort_by(
        [("timestamp", "ascending"), ("transaction_id", "ascending")])
    memos = pa.table({"transaction_id": memo_ids, "memo": memo_text, "is_injection": memo_inj})
    membership = pa.table({"transaction_id": member_ids, "scenario_type": member_type,
                           "typology": [expected_typology(t) for t in member_type],
                           "label": pa.array(member_label, pa.int32())})
    return tx, memos, membership


def _band(rupees_per_year: int) -> str:
    return BANDS[int(np.searchsorted(BAND_EDGES, rupees_per_year, side="right"))]


def accounts_and_profiles(ctx: GenContext) -> tuple[pa.Table, pa.Table]:
    acc = {k: [] for k in ("bank_name", "bank_id", "account_number", "entity_id", "entity_name")}
    prof = {k: [] for k in ("account_key", "entity_type", "occupation_or_business",
                            "declared_annual_band", "risk_rating", "opened_on")}
    for a in sorted(ctx.accounts.values(), key=lambda a: a.account_no):
        cust = ctx.customers[a.customer_id]
        for k, v in zip(acc, (f"{BANK_NAMES[OUR_BANK_PREFIX]} ({a.ifsc})", bank_code(a.ifsc),
                              a.account_no, cust.id, a.holder_name),
                        strict=True):
            acc[k].append(v)
        yearly = a.declared_turnover * 12 if a.declared_turnover else cust.declared_income
        business = a.type == "current" or a.persona in ("small_business", "treasurer")
        for k, v in zip(prof, (canonical_account_key(bank_code(a.ifsc), a.account_no),
                               "sole proprietorship" if business else "individual",
                               cust.occupation, _band(int(yearly)), cust.risk_rating,
                               _ist(a.opened_ts).date()), strict=True):
            prof[k].append(v)
    for cp in sorted(ctx.counterparties.values(), key=lambda c: c.id):
        bank = cp.bank_ifsc or EXTERNAL_BANK
        name = f"{BANK_NAMES.get(bank[:4], 'Outside party')} ({bank})"
        for k, v in zip(acc, (name, bank_code(bank), cp.id, cp.id,
                              cp.display_name), strict=True):
            acc[k].append(v)
    return pa.table(acc), pa.table(prof)


def truth_table(ctx: GenContext) -> pa.Table:
    out = {k: [] for k in ("account_key", "scenario_type", "label", "expected_disposition",
                           "planted_signals")}
    for t in ctx.truth:
        a = ctx.accounts[t["account_id"]]
        out["account_key"].append(canonical_account_key(bank_code(a.ifsc), a.account_no))
        out["scenario_type"].append(t["scenario_type"])
        out["label"].append(t["label"])
        out["expected_disposition"].append(t["expected_disposition"])
        out["planted_signals"].append(t["planted_signals"])
    return pa.table(out)


def write(out: Path, seed: int, params: dict[str, Any], customers: int | None = None,
          count_scale: int | None = None) -> dict[str, Any]:
    """Generate and write every file; returns a summary (also written as ``manifest.json``)."""
    ctx, ledger = generate(seed, params, customers, count_scale)
    tx, memos, membership = transactions(ctx, ledger)
    accounts, profiles = accounts_and_profiles(ctx)
    processed, labels = out / "processed", out / "labels"
    processed.mkdir(parents=True, exist_ok=True)
    labels.mkdir(parents=True, exist_ok=True)
    pq.write_table(tx, processed / "transactions.parquet")
    pq.write_table(memos, processed / "memos.parquet")
    pq.write_table(accounts, processed / "accounts.parquet")
    pq.write_table(profiles, processed / "profiles.parquet")
    pq.write_table(membership, labels / "membership.parquet")
    pq.write_table(truth_table(ctx), labels / "truth.parquet")
    window_start = _ist(ctx.tb.window_start_ts)
    window_end = _ist(ctx.tb.end_ts)
    scores = score_window(processed / "transactions.parquet", window_start, window_end)
    pq.write_table(scores, processed / "scores_primary_test.parquet")
    summary = {
        "seed": seed,
        "as_of": params["dataset"]["as_of"],
        "window": [window_start.isoformat(), window_end.isoformat()],
        "transactions": tx.num_rows,
        "laundering": int(pa.compute.sum(tx["is_laundering"]).as_py()),
        "our_accounts": len(ctx.accounts),
        "planted_accounts": len(ctx.truth),
        "rule_hits": scores.num_rows,
    }
    (out / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="fraudlens.india.build", description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--customers", type=int)
    p.add_argument("--count-scale", type=int)
    args = p.parse_args(argv)
    summary = write(args.out, args.seed, load_params(), args.customers, args.count_scale)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
