# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Vite + React + TypeScript, Supabase Auth, FastAPI backend (fixed by the implementation plan, Task 8.1). Cytoscape.js for the network graph.

## Users

- **Analyst (L1/L2 AML investigator at an Indian bank):** works an alert queue, reads the agent's cited case report and its evidence, then approves, edits or rejects the recommendation.
- **Compliance reviewer:** signs off draft STRs (four-eyes: never the analyst who approved the escalation) and approves mule debit holds.
- **Admin:** manages users and roles, toggles rules, views model versions, verifies the audit chain, advances the demo clock.
- **Evaluators:** the ISP course mentors at the final review on 24 Dec 2026, watching a live demo on Kahaan's laptop.

## Product Purpose

FraudLens is an AML investigation copilot for Indian banks, pitched as an add-on over a bank's existing systems. Detection flags suspicious transactions, an AI agent investigates each alert the way an analyst would and drafts a cited case report, and a named human decides. Success: a working live demo of the full loop (alert, investigation with every tool call visible, cited report, human decision, STR draft and four-eyes sign-off, mule hold with deadline clocks, audit log, evaluation numbers).

## Positioning

The agent recommends, never decides. Every claim in a report traces to an evidence tool call or a clause-level citation of current Indian regulation (PMLA/PML Rules, RBI directions), and every human action lands in a tamper-evident audit chain.

## Operating Context

- Analysts read dense tabular evidence: transactions (amounts always per currency, never summed across currencies), account networks, KYC profiles, tool traces.
- Account keys appear to the model only as case-scoped pseudonyms (`ACC-7F3A`); the UI unmasks them for authorised users.
- Deadlines matter: mule-hold clocks (same/next working day, 7 days, day 31) shown coloured by time left; a demo clock advances simulated time.
- Live investigations stream their steps over SSE while a case is `investigating`.

## Capabilities and Constraints

- Seven pages: login, alert queue, case view (report left; tabs for transactions, network graph, KYC, tool trace), STR reviewer queue and sign-off, mule holds board, admin, evaluation.
- Three roles (analyst, reviewer, admin); the UI hides what a role cannot do and the backend enforces it.
- Concurrent edits fail with 409; the UI shows a "case changed, reload" banner.
- STR and NCRP outputs are drafts that mirror official fields, not certified formats. The mule-hold directions cover banks, not NBFCs, and the UI says so.
- Data is synthetic (IBM AML HI-Small); no real bank data.

## Brand Commitments

Name: FraudLens. No logo or brand colours exist yet.

## Evidence on Hand

Real evaluation numbers come from P9 (not yet run). Detection: primary_test AP 0.450 for `fl-xgb-graph-9b5806c1`. Never invent metrics, customers or bank names.

## Product Principles

1. A human decides; the interface makes the agent's recommendation easy to check, not easy to rubber-stamp.
2. Every claim shows its source (tool call or regulation clause).
3. Scan speed over decoration: an analyst should find the next case and its key evidence in seconds.
4. State is never ambiguous: case status, role permissions, deadlines and conflicts are always visible.

## Accessibility & Inclusion

WCAG AA contrast and full keyboard operation (analyst tools are keyboard-heavy). The demo is seen on the laptop screen itself (confirmed 15 Dec), so full analyst-tool density is fine.
