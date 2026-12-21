# Indian transaction data for FraudLens (proposal)

Date: 21 December 2026. Author: Kahaan Shah (with Claude).
Status: **proposal, for after the 24 Dec final review.** Nothing here is a plan task yet, and nothing here should
displace the open P10 work (live seed, fallback drill, mule hold, slides, rehearsal). Before 24 Dec the most it
should become is one roadmap slide.

Builds on: [2026-12-11-fraudlens-design.md](2026-12-11-fraudlens-design.md) (§3 data, §5.3 detection, §5.5 tools,
§5.6 corpus, §5.7 agent, §5.12 evaluation, §5.13 CI).

## 1. The gap

FraudLens is pitched at Indian banks, and most of it is already Indian:

| Part | Already Indian? |
| --- | --- |
| Regulatory corpus | Yes: PMLA 2002, PML Rules 2005, RBI KYC Directions 2025 (commercial banks), both RBI mule debit-hold directions (2026), RBI Fraud Risk Management 2024, plus FATF (`corpus/sources/manifest.yaml`, 1,625 clauses indexed) |
| Workflow | Yes: four-eyes STR draft, RBI mule debit-hold state machine with its deadlines, NCRP referral pack |
| Synthetic KYC | Partly: Faker `en_IN` occupations and names, but entity types and income bands come from IBM activity |
| **Transaction data** | **No.** IBM AML HI-Small is a generic synthetic world: USD/EUR-heavy, payment formats Cheque, Credit Card, ACH, Cash, Reinvestment, Wire, Bitcoin. No UPI, IMPS, NEFT or RTGS, no IFSC-style banks, no Indian typologies such as mule chains or structuring under Indian thresholds |
| Typology list | No: the agent's `typology` enum is IBM's eight patterns (`fraudlens/agent/prompts.py`) |

So the gap is the transaction data and the typology list built on it. The rest is in place.

One corpus gap remains: FIU-IND red-flag indicators. `FIU-STR-GUIDE` was dropped in P3 because no clean public text was
found; STR duties are cited from PMLR2005 instead.

## 2. What exists publicly (searched 21 Dec 2026)

No public, labelled AML dataset made from real Indian bank transactions was found. Real data is confidential under PMLA
and FIU-IND publishes only aggregates. Every row-level option is synthetic.

| Source | What it is | Fit | Verified? |
| --- | --- | --- | --- |
| IBM HI-Small, Rupee slice | Our own data: 190,202 transactions paid in Rupee, 167 laundering (counted 21 Dec from `data/processed/transactions.parquet`) | A zero-cost "Indian-currency" subset for the demo story. Only the currency is Indian; formats and behaviour are still IBM's | Counted |
| **Skipped (Kahaan, 21 Dec): 996 MB, CC BY-NC-SA 4.0 (non-commercial), UK-centred.** [SAML-D](https://www.kaggle.com/datasets/berkanoztas/synthetic-transaction-monitoring-dataset-aml) (Oztas et al., 2023) | 9.5M synthetic transactions, 12 columns, 28 typologies (17 suspicious), 13 currencies, 18 bank locations | Second benchmark with cross-border and currency-mismatch typologies. UK-centred | "Indian rupee" seen as a currency value in a sample row. **Unverified:** whether India is one of the 18 locations, and the licence. Check: download, count distinct `Receiver_bank_location`, read the Kaggle licence |
| [MuleScope](https://github.com/abdulraafaykhan/mulescope) | Open-source AML workspace for mule alerts on synthetic Indian banking data: UPI, IMPS, NEFT, RTGS, ATM, cards, wallets, ten personas | Best starting point for an Indian generator | **Unverified:** licence, and whether the generator is more than demo-grade. Check: read LICENSE and the generator code |
| [MuleTrace-India](https://github.com/jeetchoudharidev/MuleTrace-India) | IBM AML for offline tests, synthetic Indian multi-bank traffic for demos, FIU-IND-style STR XML (not checked against the official XSD) | Reference for an FIU-IND STR export | **Unverified:** licence and quality |
| [Synthetic UPI mule paper](https://scispace.com/pdf/detection-of-mule-accounts-and-fraudsters-in-upi-82skhvu6b0us.pdf) | About 2.8M UPI transactions, 450k accounts, 12 months, calibrated to public NPCI and RBI statistics | Method to copy for calibrating our generator | **Unverified:** whether the data can be downloaded |
| Kaggle / Hugging Face "UPI fraud" sets | Small simulated sets (e.g. 1,000 rows with a success/failed status), unknown provenance | UPI field names only. Fraud, not laundering. Not for evaluation | Seen in search results only |
| [Feedzai BAF](https://arxiv.org/abs/2211.13358) (NeurIPS 2022) | Account-opening fraud, six biased variants | Only if we add onboarding/KYC risk. Not Indian, not AML | Paper checked |
| PaySim, Elliptic | Mobile money (Africa), Bitcoin | Not a fit | n/a |

Context, not data: a secondary source reports that I4C shared 2.73M suspected mule accounts with financial institutions
between Sep 2024 and Jan 2026. **Unverified** (no primary source found); do not put it on a slide until it is.

## 3. Proposal

Keep IBM HI-Small as the benchmark: P1's model, P9's evaluation and every published number depend on its frozen splits.
Add a second, **synthetic Indian dataset that we generate**, run alongside it, selected by configuration.

### 3.1 Data

- A seeded generator, `fraudlens/data/india_gen/` (new), started from MuleScope's generator if its licence allows,
  otherwise written from scratch (or AMLSim configured for India).
- **Same schema** as the cleaned IBM `transactions.parquet` (`transaction_id`, `timestamp`, `sender_bank_id`,
  `sender_account_id`, `receiver_bank_id`, `receiver_account_id`, `amount_received`, `receiving_currency`,
  `amount_paid`, `payment_currency`, `payment_format`, `is_laundering`), so the DuckDB tools in `fraudlens/tools/` work
  unchanged. Values change:
  - currency `INR` (a small cross-border slice in USD/AED for hawala-style cases);
  - `payment_format` in UPI, IMPS, NEFT, RTGS, Cash, Cheque, Card;
  - bank ids shaped like IFSC prefixes, account types (savings, current, BSBD/small account) in `accounts.parquet`.
- **Labels apart.** Typology membership goes in a separate file, as the IBM patterns file does, read only by evaluation.
  `is_laundering` stays in the transactions file under the same label-free view rule (§5.5 rule 2).
- Calibration from public aggregates (NPCI UPI volumes and ticket sizes, RBI payment statistics), following the UPI
  mule paper's method. Note every figure used and its source in a generator README.
- A new `Settings` field, e.g. `FRAUDLENS_DATASET=ibm|india`, picks the data directory. No hard-coded paths.

**Typologies to generate**, each traced to a source:

| Typology | Source |
| --- | --- |
| Mule chain: many small UPI credits in, fast onward transfer out, new or dormant account | RBI mule debit-hold directions 2026 (indexed: RBI-MULE-CB-2026, RBI-MULE-PB-2026) |
| Cash structuring under ₹10 lakh (single or monthly aggregate) | PMLR2005 Rule 3, clause (A), indexed (`corpus/sources/PMLR2005.txt`) |
| Structuring under ₹50,000 to avoid CDD | RBI-KYC-CB-2025 para 21(6), indexed: "intentionally structuring a transaction into a series of transactions below the threshold of ₹50,000" |
| Small-account limits breached (credits over ₹1 lakh a year, withdrawals over ₹10,000 a month, balance over ₹50,000) | RBI-KYC-CB-2025 para 28(1)-(3), indexed |
| Hawala-style cross-border offsets, trade-based laundering, shell companies | FATF typologies; FATF mutual evaluation of India (2024), to be added to the corpus |
| IBM's eight patterns (fan-in, cycle, ...) | Kept, so results compare with IBM |

Exact `clause_id` strings come from the chunker; confirm them with `search_regulations` before quoting them anywhere.

### 3.2 Detection

The P1 XGBoost model (`fl-xgb-graph-9b5806c1`) is trained on IBM features and will not transfer. Two options:

1. **Rules only on the Indian data** (cheaper). Rewrite `R1` structuring with the Indian thresholds above; add a mule
   rule (fan-in of small UPI credits, then fast drain). The graph features still run, since they are label-free.
2. **Retrain** on the Indian training split with the same select/final protocol. Costs a fresh `final` run and a model card.

Recommendation: option 1 first, option 2 only if the generator is good enough that a model trained on it means
something.

### 3.3 Agent and report schema (breaking change)

The `typology` enum in `CaseReport` is IBM's list. Adding `MULE_CHAIN`, `STRUCTURING`, `HAWALA` (names to settle) is a
**breaking change** to:

- the Pydantic `CaseReport` and its `Typology` type (`fraudlens/agent/report_schema.py`), its JSON Schema, and
  `draft_report` validation;
- the system prompt's typology section (`fraudlens/agent/prompts.py`), which would become per dataset;
- the typology metric in `fraudlens/eval/`, which would need a per-dataset mapping;
- stored reports and the frontend's typology display.

Version the schema (`report_schema_version`) rather than editing it in place, so P9's stored runs stay valid.

### 3.4 Evaluation

- A **separate, pre-declared protocol** for the Indian data. It never touches IBM's frozen splits or P9's held-out half.
- Report it in its own section of `docs/eval/results.md`, never pooled with IBM numbers.
- **Circularity caveat:** if the generator's typologies and the agent's prompt come from the same list we write, the
  agent agreeing with the generator partly measures our own consistency, not real-world skill. State this next to every
  number, and keep the generator code out of the prompt-writing loop (different person if possible).

### 3.5 CI

A tiny Indian fixture (a few hundred rows) under `tests/fixtures/india/`, generated by the seeded generator and
committed, so the smoke test can run one Indian alert end to end with the `FakeProvider`.

### 3.6 Corpus

- Add the FIU-IND red-flag indicators if a public text can be obtained (the P3 gap).
- Add the FATF mutual evaluation of India (2024) for typology citations.
- Optional: an FIU-IND STR export shaped after the FINnet XML, still labelled a draft (design §2 non-goal stands).

### 3.7 Real data

Real Indian bank data stays a **non-goal**. The only route is a bank pilot or a regulatory sandbox under a
data-sharing agreement, with the bank's own data never leaving its environment (the on-prem/Ollama story in design
§4.2). Worth one line in the pitch, nothing more for now.

## 4. Order of work (after 24 Dec)

1. Cheap checks: licences checked 21 Dec (MuleScope MIT, AMLSim Apache-2.0, both cloned to `data/external/`; MuleTrace has none; SAML-D skipped); whether the UPI paper's data is
   downloadable; a primary source for the I4C figure.
2. Optional demo-story slice now: filter the replay to the IBM Rupee slice (190,202 rows). Honest wording: "IBM's
   synthetic data, rupee-denominated slice", not "Indian data".
3. Generator + Indian fixture + `FRAUDLENS_DATASET` setting.
4. Rules for Indian thresholds and mule chains.
5. Versioned report schema and per-dataset typology prompt.
6. Indian evaluation protocol and run.
7. Corpus additions (FIU-IND red flags, FATF India evaluation).

## 5. Open questions

- Generator: adapt MuleScope (licence permitting), configure AMLSim, or write our own?
- Rules-only or retrain on the Indian data (§3.2)?
- Typology names for the new values, and whether IBM's eight stay in the Indian prompt.
- Who owns this after 24 Dec, if the project continues past the ISP?
