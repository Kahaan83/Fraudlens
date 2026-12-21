# FraudLens slides (outline)

For the 24 Dec 2026 final review. Task 10.4 asks for five parts: problem, architecture, live demo,
results, limitations. The whole talk, demo included, must fit 12 minutes, so keep the slides to
about 3 minutes and let the demo carry the rest. Use only numbers that are in the repo (sources
given on each slide).

## 1. Title (10 s)

FraudLens: an AML investigation copilot for Indian banks. Kahaan Shah, Hitaksh Thaker.

## 2. Problem (40 s)

- Transaction monitoring raises far more alerts than analysts can work; most are false positives,
  and each one needs a written, cited case before it can be closed or filed as an STR.
- Indian rules changed recently: new RBI KYC Directions (28 Nov 2025, the 2016 Master Direction is
  withdrawn), STRs "promptly" under PML Rule 8(2), and RBI mule-account debit-hold directions
  (27 Nov 2026) with hard deadlines.
- FraudLens is an add-on: it reads the bank's alerts and history and drafts the case; a person
  decides.

## 3. Architecture (45 s)

Use the diagram in `README.md` ("Architecture"). Say three things:

- Transactions stay in Parquet (the bank's core system); app state is in Supabase (Mumbai).
- The agent only sees five tools over MCP. Every tool is time-bounded to the alert, label-free,
  and masks account ids (`ACC-XXXX`) before anything reaches the LLM.
- The agent recommends, never decides: status changes need a signed-in person, and every step is in
  a hash-chained audit log.

## 4. Live demo (about 8 minutes)

Follow `docs/demo/script.md`: public site (1 min), alert queue, one investigation with its tool trace,
the report and citations, analyst approval, phone STR sign-off by a second person, mule hold with
its clocks, audit log verify. Fallback: cached run, then the screen capture.

## 5. Results (45 s)

- Detection (`docs/ml/model_card.md`): XGBoost with graph features, primary_test PR-AUC 0.450 vs
  0.396 without graph features and 0.307 for the earlier baseline; alert budget 400 a day.
- Agent (`docs/eval/results.md`, **fill in after Task 9.4**): decision agreement, typology accuracy,
  citation accuracy (automatic and 30-citation manual sample), injection flip rate, minutes per alert
  from the timed study.
- First live investigation: valid escalate report with 2 checked citations, 154 s on free tiers.

## 6. Limitations (30 s)

- Synthetic data (IBM AML HI-Small); its patterns are not Indian UPI patterns.
- Detection catches no non-ACH laundering: 0 of 122 on primary_test.
- Free-tier LLMs may keep inputs (only synthetic, pseudonymised data is sent) and are slow.
- Small timed study (20 alerts, two people).
- Mule-hold clocks skip weekends only; holidays are not modelled. Drafts, not real filings.

## 7. Thanks / questions

Repo, and the line: "The agent recommends; a person decides."
