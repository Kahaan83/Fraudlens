# Log

## Session 1

- **Built:** team repository, README, ideas
- **Stuck on:** choosing a dataset for ReconAI and ClaimShield; keeping FraudLens's scope small enough to finish
- **Decided:** FraudLens is our main idea, with ReconAI and ClaimShield as other ideas we're considering; the team is Kahaan Shah and Hitaksh Thaker

## Session 2 (11 December 2026)

- **Built:** fixed the "Who does what" heading in README; competitor research notes (`docs/products/research.md`); vision draft with Competitors and Who pays (`docs/products/vision.md`); FraudLens design spec draft (`docs/architecture/2026-12-11-fraudlens-design.md`, not committed yet, for team approval)
- **Stuck on:** no source shows what a vendor charges for an India-hosted add-on, or what anyone would pay for FraudLens; how many smaller NBFCs and co-operative banks would buy
- **Decided:** FraudLens is an add-on over a bank's existing systems, not a replacement; where the proposal and the market research disagree, the design follows the research; the design uses split-overlay data (section 4.1) and a model-agnostic LLM on a free hosted model (section 4.2); the final review on 24 December 2026 is the target for a working demo

## Sessions 3 onward (12-20 December 2026): the build

- **Built:** P0 foundation (configurable paths, schema, hash-chained audit log, fixture data, Compose, CI); P1 detection (patterns matcher, rules R1-R3, leakage-safe graph features, XGBoost model `fl-xgb-graph-9b5806c1`, alert budget, synthetic KYC profiles and memos); P2 MCP evidence tools with masking and time bounds; P3 regulatory corpus (8 sources, 1,625 clauses, hybrid search, citation checker); P4 agent with Gemini/Groq fallback; P5 backend (auth and roles, case workflow, four-eyes STR, REST and SSE); P6 replay; P7 mule debit-hold workflow and NCRP pack; P8 frontend (7 pages); P9 evaluation harness; P11 landing page and phone screens. Supabase moved to Mumbai (16 Dec).
- **Stuck on:** free-tier rate limits (the first live investigation took 154 s against a 2-minute target); only Kahaan's laptop has Docker, so Hitaksh's database tests count only in CI; no detector catches non-ACH laundering (0 of 122 on primary_test).
- **Decided:** the agent only recommends; graph-feature XGBoost is the production model (primary_test PR-AUC 0.450); the non-ACH gap is reported as a limitation, not built; P11 goes in before the review (18 Dec gate change); the pinned-version re-run (18 Dec) is a reproduction check and the live model stays. Full rulings: `docs/decisions/decisions.md`.
- **Left for 21-23 Dec:** the evaluation run and timed study (Task 9.4), CI smoke test, demo set and cached runs, Claude Desktop demo, Vercel deploy, screen capture, slides and the 23 Dec rehearsal (P10).
