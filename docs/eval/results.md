# Evaluation results

Numbers recorded by the task that produced them. Evaluation-only data (the patterns file) is used
here and in `fraudlens/eval/` only, never in features, rules, models or tools.

## Patterns matcher (Task 1.1), real HI-Small data, 12 Dec 2026

Command: `match_patterns(data/raw/HI-Small_Patterns.txt, data/processed/transactions.parquet, ...)`
(7.1 s on the i3-8130U laptop).

| Count | Value |
|---|---:|
| Attempts parsed | 370 |
| Pattern rows | 3,209 |
| Matched (exactly one candidate) | 3,209 |
| Ambiguous | 0 |
| Unmatched | 0 |

Per typology (rows, all matched): BIPARTITE 263, CYCLE 287, FAN-IN 318, FAN-OUT 342,
GATHER-SCATTER 716, RANDOM 191, SCATTER-GATHER 626, STACK 466.

Cross-checks (the code never reads labels; this check is done in analysis only):
- All 3,209 matched transactions have `is_laundering = 1`, and the 3,209 ids are distinct.
- The patterns file covers 3,209 of the 5,177 positives (62%). The other 1,968 positives belong to no listed
  attempt, so typology evaluation can only be reported on the listed share.
- Matched rows by split: train 1,641, validation 328, primary_test 585, tail_stress 655.
- The real file's headers carry suffixes (`FAN-OUT:  Max 16-degree Fan-Out`) and its bank ids are
  zero-padded (`021174`). Both are handled and covered by tests.

## Detection coverage by payment format (limitation), 18 Dec 2026

From `docs/ml/phase010/final_metrics.json` (selected model `fl-xgb-graph-9b5806c1`, threshold 0.133 chosen on
validation, primary_test scored once):

| Payment format | Positives | Alerts at threshold | True positives | Recall |
|---|---:|---:|---:|---:|
| ACH | 834 | 1,262 | 463 | 0.555 |
| Cheque | 60 | 0 | 0 | 0 |
| Credit Card | 33 | 0 | 0 | 0 |
| Cash | 19 | 0 | 0 | 0 |
| Bitcoin | 10 | 2 | 0 | 0 |

No detector catches non-ACH laundering: 0 of 122 non-ACH positives at the threshold. Rules R1-R3 add 7 primary_test
positives in total, and graph features didn't change the picture. tail_stress is all ACH (655 positives), so it can't
test this. The agent evaluation below inherits this: its alerts come from this detector, so its numbers describe
ACH-heavy alerts. Report it as a limitation; building a non-ACH detector is out of scope for the 24 Dec review.

## First live investigation (Task 4.3 Step 4), 15 Dec 2026

Compose on Kahaan's laptop against Supabase, `docker compose exec worker python -m fraudlens.worker.tasks investigate 1`.
Alert 1: primary_test transaction `5e11120e...3f6d`, 2022-09-10 19:49, score 0.9999, model `fl-xgb-graph-9b5806c1`.

| Measure | Value |
|---|---|
| Result | report_ready, valid, recommendation escalate, typology FAN-IN, confidence high |
| Citations | 2, both current and checked: PMLR2005:R8(2), RBI-KYC-CB-2025:P39 |
| Loop time / wall time | 153.6 s / 168 s (target: under 120 s) |
| LLM turns | 7 (Gemini 5, Groq 2), 8 HTTP requests (1 Gemini 503, then fallback to Groq) |
| Tokens | 52,200 input, 2,180 output (2.3k-10.7k input per turn, growing with the conversation) |
| LLM time | 92.2 s, of which 54.1 s was one Groq turn waiting on the 8,000 TPM limiter |
| Tool calls | get_transactions 8.1 s, get_network 4.4 s, get_customer_profile 2.6 s, search_regulations x3 (2.4-4.7 s), draft_report 2.8 s |

Sizing note: at about 52k input tokens per investigation, Groq's 8,000 TPM allows well under one Groq turn per minute once the
conversation grows, so the fallback is slow. Gemini's 250,000 TPM default would allow about 4 investigations a minute on tokens
alone; its 15 RPM limit (7 turns each) allows about 2.
