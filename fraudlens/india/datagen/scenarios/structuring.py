"""Cash structuring around Indian reporting thresholds (FraudLens addition, not in MuleScope).

Variants (``fraudlens/india/scenarios.yaml``):

* ``under_cdd``: repeated branch cash deposits just under ₹50,000, the amount at which the bank
  must identify a walk-in customer and collect PAN (RBI KYC Directions 2025 for commercial banks,
  paragraph 21(5)-(6), which names structuring below ₹50,000). The money then leaves by RTGS/NEFT
  to one or two parties within days. Expected: escalate.
* ``under_ctr``: cash deposits of ₹1.5-2.5 lakh spread over the month so the monthly total stays
  just under ₹10 lakh, the cash transaction report threshold (PML Rules 2005, Rule 3, clause (A)),
  then one large transfer out. Expected: escalate.
* ``cash_business``: a shop that banks its takings in cash every few days; some deposits fall
  under ₹50,000 by chance and the money pays suppliers over weeks. Expected: close.
"""

from __future__ import annotations

import numpy as np

from fraudlens.india.datagen.context import Account
from fraudlens.india.datagen.ledger import CREDIT
from fraudlens.india.datagen.scenarios.base import Scenario, register_scenario
from fraudlens.india.datagen.timebase import DAY_S, HOUR_S, MINUTE_S


@register_scenario
class StructuringScenario(Scenario):
    """Cash deposits shaped by the ₹50,000 and ₹10 lakh thresholds."""

    name = "structuring"

    def build(self, variant: str, ordinal: int) -> Account:
        p = self.vp(variant)
        persona = str(self.rng.choice(p["personas"]))
        acct = self.account(
            persona,
            opened_days_before_window=p["opened_days_before_window"],
            occupation=str(self.rng.choice(p["occupations"])) if "occupations" in p else None,
        )
        if "declared_turnover" in p:
            acct.declared_turnover = self.rint(p["declared_turnover"])
        self.backstory(acct, persona)
        if variant == "cash_business":
            self._cash_business(acct, p)
            label, expected = "legitimate", "close"
        else:
            self._structure(acct, p)
            label, expected = "suspicious", "escalate"
        self.ctx.add_truth(acct.id, f"structuring.{variant}", label, expected, list(p["planted_signals"]))
        return acct

    def _branch(self, acct: Account) -> str:
        city = self.ctx.customers[acct.customer_id].city
        return f"{city} {self.rng.choice(['Main', 'Market Road', 'Station Road', 'Civil Lines'])} branch"

    def _deposit(self, acct: Account, ts: int, rupees: int) -> None:
        self.ctx.ledger.add(
            acct.id, ts, CREDIT, rupees * 100, "cash_deposit", "cash", None, "Cash deposit",
            f"CASH DEP {self._branch(acct)}",
        )

    def _structure(self, acct: Account, p: dict) -> None:
        tb = self.ctx.tb
        n = self.rint(p["deposits"])
        start = tb.window_start_ts + self.rint([0, 1]) * DAY_S
        days = sorted(int(d) for d in self.rng.choice(max((tb.end_ts - start) // DAY_S - 2, n), size=n, replace=True))
        if "monthly_total" in p:
            # Split a total just under ₹10 lakh into uneven deposits, each under ₹10 lakh.
            target = self.rint(p["monthly_total"])
            weights = self.rng.dirichlet(np.full(n, 4.0))
            amounts = [int(target * w) // 100 * 100 for w in weights]
        else:
            low, high = p["deposit_rupees"]
            amounts = [self.rint([low, high]) // 100 * 100 for _ in range(n)]
        total = 0
        last = start
        for d, rupees in zip(days, amounts, strict=True):
            ts = start + d * DAY_S + self.rint([10, 15]) * HOUR_S + self.rint([0, 59]) * MINUTE_S
            self._deposit(acct, ts, rupees)
            total += rupees
            last = max(last, ts)
        bens = [self.ctx.new_individual(pool=None) for _ in range(self.rint(p["beneficiaries"]))]
        out_ts = min(last + self.rint(p["exit_hours"]) * HOUR_S, tb.end_ts - HOUR_S)
        share = self.runif([0.9, 0.97])
        for k, who in enumerate(bens):
            part = int(total * share / len(bens)) // 1000 * 1000
            channel = "rtgs" if part >= 200_000 else "neft"
            self.pay(acct, out_ts + k * 7 * MINUTE_S, part * 100, who, channel,
                     f"{channel.upper()}/{self.ref()}/{self.ctx.cp_name(who)}/business payment")

    def _cash_business(self, acct: Account, p: dict) -> None:
        tb = self.ctx.tb
        suppliers = self.ctx.pick("supplier", 3)
        start = tb.history_start_ts
        ts = start
        balance = 0
        while ts < tb.end_ts - DAY_S:
            ts += self.rint(p["every_days"]) * DAY_S
            rupees = int(self.amounts(1, p["median_deposit"], 0.45)[0] // 100) // 100 * 100
            when = ts + self.rint([17, 19]) * HOUR_S
            if when >= tb.end_ts:
                break
            self._deposit(acct, when, rupees)
            balance += rupees
            pay_at = when + self.rint([2, 5]) * DAY_S
            if balance > p["pay_supplier_over"] and pay_at < tb.end_ts:
                who = suppliers[int(self.rng.integers(len(suppliers)))]
                part = int(balance * self.runif([0.6, 0.8])) // 100 * 100
                self.pay(acct, pay_at, part * 100, who, "neft",
                         f"NEFT/{self.ref()}/{self.ctx.cp_name(who)}/stock purchase")
                balance -= part
