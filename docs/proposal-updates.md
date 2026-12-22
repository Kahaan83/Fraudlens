# Proposal updates

Corrections to the original FraudLens project proposal, from the design spec §7
(`docs/architecture/2026-12-11-fraudlens-design.md`) and what was built. Where the proposal and the
India market research disagree, the build follows the research. The proposal itself is not in this
repository (it is on Kahaan's laptop), so each item says what to change, not the proposal's exact
wording.

Written 20 Dec 2026 (Hitaksh, Task 10.4).

## 1. Regulation: the 2016 KYC Master Direction is withdrawn

- **Change:** replace "RBI Master Direction – KYC, 2016" with the RBI KYC Directions of
  **28 Nov 2025** (entity-specific; the commercial-bank version is the one indexed). The 2016 Master
  Direction was repealed on 28 Nov 2025.
- **Add the documents the corpus actually holds** (`corpus/sources/manifest.yaml`): PMLA 2002; the
  PML (Maintenance of Records) Rules 2005 as amended; the RBI KYC Directions 2025 for commercial
  banks; the RBI mule-account debit-hold directions of 27 Nov 2026 (the KYC amendment directions for
  commercial banks and for payments banks); the RBI Fraud Risk Management Directions of
  31 Jul 2026 for commercial banks (they replaced the 15 Jul 2024 ones, kept as withdrawn); the FATF Recommendations. The SEBI AML circular (a stretch goal) is not indexed. The FIU-IND STR guidance was dropped (no usable public text);
  STR duties are cited from the PML Rules.
- **STR timing:** an STR is filed "promptly" under PML Rule 8(2), as amended by G.S.R. 745(E) of
  17 Oct 2023. Remove any "7 working days" wording.
- The withdrawn 2016 KYC and 2024 fraud directions stay in the index tagged `withdrawn`, so the citation checker can be
  shown rejecting it (1,724 clauses indexed, 568 of them withdrawn).

## 2. LLM: model-agnostic, not "Claude API"

- **Change:** replace "Claude API" with "a model-agnostic agent: Google Gemini (free tier) first,
  Groq (free tier) as fallback, with optional Anthropic Claude and local Ollama adapters".
- **Why:** the team has no API credits. Free tiers cost nothing, and being model-agnostic is the path
  to India-hosted or on-prem deployment (research recommendation 2).
- Claude appears in the demo through Claude Desktop, connected to the same MCP evidence tools, as a
  bonus (Task 10.3). It is not the app's backend.
- Current defaults: `gemini-3.5-flash-lite` and Groq `openai/gpt-oss-120b` (the earlier defaults were
  shut down).

## 3. Scope: mule debit-hold workflow and add-on positioning

- **Add the RBI mule-account debit-hold workflow** (directions of 27 Nov 2026): proposed, senior
  approval, hold placed and customer notified, explanation window, bank decision, NCRP referral with a
  generated referral pack, release or archive. Each deadline is a clock; an admin demo clock moves
  time forward.
- **Position FraudLens as an add-on** over a bank's existing transaction monitoring and core banking
  systems: it reads their alerts and history and writes draft STRs. It does not replace them.
- **Added after the proposal (18 Dec):** a landing page and phone screens for the decision steps (STR
  sign-off, holds), so a reviewer can sign off from a phone.

## 4. References: arXiv ids checked

Checked on arxiv.org on 20 Dec 2026. All three ids exist.

| Id | Points to | Submitted |
| --- | --- | --- |
| 2306.16424 | Altman et al., "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models" (the IBM AML dataset paper, NeurIPS 2023 Datasets and Benchmarks) | 22 Jun 2023 (v3 25 Jan 2024) |
| 2609.37155 | Shahbazi et al., "Explainable and Trustworthy AI for Anti-Money Laundering: A Graph-based Hybrid Framework for Real-World Financial Crime Detection" (cs.CE) | 29 Sep 2026 |
| 2503.24259 | Deprez et al., "Advances in Continual Graph Learning for Anti-Money Laundering Systems: A Comprehensive Review" (cs.LG) | 31 Mar 2025 |

**Compared with the proposal on 22 Dec 2026.** Its Data section cites the IBM dataset by the two later
ids, which are other papers. **Still to do (Kahaan):** change both links to
`https://arxiv.org/pdf/2306.16424`:

- "The core dataset is ... HI-Small variant" links to 2609.37155;
- "Pattern labels: it marks eight laundering patterns" links to 2503.24259.

## 5. Numbers to quote, and limitations to state

- Detection: selected model `fl-xgb-graph-9b5806c1` (XGBoost with graph features), primary_test
  PR-AUC 0.450 against 0.396 without graph features and 0.307 for the Phase 009 baseline; alert
  budget K = 400 a day.
- Agent evaluation numbers come from Task 9.4 and go in `docs/eval/results.md` once the run is done.
- Limitations (see README "Known limitations"): synthetic data; IBM patterns are not Indian UPI
  patterns; free-tier providers may keep inputs; small timed study; mule-hold holidays not modelled;
  detection catches no non-ACH laundering (0 of 122 on primary_test).
