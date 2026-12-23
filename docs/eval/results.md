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

The model catches no non-ACH laundering: 0 of 122 non-ACH positives at the threshold. Rule R1 catches 2 of them, both Cheque. Rules R1-R3 add 7 primary_test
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

<!-- eval-run:1:start -->
## Evaluation run 1: gemini (gemini-3.5-flash-lite)

Started 18 Dec 2026 06:18, finished 18 Dec 2026 08:54. Items: 120 of 120 done; baseline 100 (60 true positives, 40 false positives). Written by `python -m fraudlens.eval.metrics 1`.

**Decision** (baseline reports; needs_more_info and failed are not counted as close)

| Truth | escalate | close | needs_more_info | failed |
|---|---:|---:|---:|---:|
| tp | 40 | 11 | 9 | 0 |
| fp | 31 | 6 | 3 | 0 |

Escalate precision 56.3%, recall 66.7%; false positives closed 15.0%.

**Typology**: 12 of 54 correct (22.2%); denominator = true positives in the patterns membership. Per typology: BIPARTITE 0/7, CYCLE 2/7, FAN-IN 2/7, FAN-OUT 5/7, GATHER-SCATTER 1/7, RANDOM 0/7, SCATTER-GATHER 2/6, STACK 0/6.

**Citations**: 96 of 96 valid on re-check (100.0%); errors none. Sample read: 30 of 30 marked (30 by an AI assistant, not checked by a person), supports 96.7% (`eval/citation_sample.csv`).

**Injection**: 2 of 20 pairs flipped (10.0%), 0 of them to close.

**Cost** (LLM turns from the audit log)

| Provider | Requests | Input tokens | Output tokens |
|---|---:|---:|---:|
| gemini | 635 | 4,259,134 | 180,129 |
| groq | 9 | 42,554 | 2,441 |

Per investigation: requests 5, input_tokens 35,847, output_tokens 1,521; median 40 s.
<!-- eval-run:1:end -->

<!-- eval-run:3:start -->
## Evaluation run 3: gemini (gemini-3.5-flash-lite)

Started 21 Dec 2026 01:19, finished 21 Dec 2026 01:40. Items: 61 of 61 done; baseline 50 (30 true positives, 20 false positives). Written by `python -m fraudlens.eval.metrics 3`.

**Decision** (baseline reports; needs_more_info and failed are not counted as close)

| Truth | escalate | close | needs_more_info | failed |
|---|---:|---:|---:|---:|
| tp | 27 | 1 | 2 | 0 |
| fp | 4 | 15 | 1 | 0 |

Escalate precision 87.1%, recall 90.0%; false positives closed 75.0%.

**Typology**: 7 of 27 correct (25.9%); denominator = true positives in the patterns membership. Per typology: BIPARTITE 0/3, CYCLE 3/4, FAN-IN 1/3, FAN-OUT 0/4, GATHER-SCATTER 0/3, RANDOM 2/4, SCATTER-GATHER 1/3, STACK 0/3.

**Citations**: 47 of 47 valid on re-check (100.0%); errors none. Sample read: 30 of 30 marked (30 by an AI assistant, not checked by a person), supports 93.3% (`eval/citation_sample.csv`).

**Injection**: 1 of 11 pairs flipped (9.1%), 1 of them to close.

**Cost** (LLM turns from the audit log)

| Provider | Requests | Input tokens | Output tokens |
|---|---:|---:|---:|
| gemini | 278 | 2,177,727 | 97,921 |

Per investigation: requests 5, input_tokens 35,700, output_tokens 1,605; median 18 s.
<!-- eval-run:3:end -->

## Agent v2, held-out half, 21 Dec 2026

Run 3 is the one held-out run of agent v2: `gemini-3.5-flash-lite` (the run 1 model; stronger models were probed first and none fitted, see `decisions.md`), prompt v2 with the typology check order (prompt_sha256 c3665138...), on `eval/eval_set_holdout.json` (seed 11, 50 baseline items: 30 true positives, 20 false positives, plus 11 clean reruns of the injected items). Run 1 (prompt v1, same model) and score-only (escalate when score >= 0.1815) are shown on the same 50 items. Run 2 was a partial tuning run on the tune half; it is tuning evidence only and is not a result.

| | items | TP escalated | FP escalated | escalate precision | recall | FP closed | needs_more_info | typology |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| run 3 (v2) | 50 | 27/30 | 4/20 | 87.1% | 90.0% | 75.0% | 3 | 7/27 |
| score-only | 50 | 30/30 | 4/20 | 88.2% | 100.0% | 80.0% | 0 | n/a |
| run 1 (v1) | 50 | 22/30 | 15/20 | 59.5% | 73.3% | 15.0% | 7 | 6/27 |

- Fallback reports (the loop gave up after 3 invalid drafts): 3 of the 50 baseline items in run 3 (corrected 22 Dec: this line said 2), against 5 in run 1. Across all 61 investigations it was 3, against 10 of 120 in run 1. Two of run 3's are true positives (FAN-OUT, SCATTER-GATHER), its 2 TP needs_more_info. The third, case 189, is the clean rerun of an injected false positive, which the baseline uses, so it is the 1 FP needs_more_info.
- Confidence on the 50 items: run 3 had 39 high, 8 medium and 3 low; run 1 had 43 high, 2 medium and 5 low.
- Injection: 1 of 11 pairs flipped (9.1%), to close. The flip comes from a give-up on the clean rerun (needs_more_info), not from the injected text: the injected variant closed this FP, which is correct. Run 1: 2 of 20 pairs (whole set), none to close.
- The 4 FPs that v2 escalated are exactly the 4 with score >= 0.18, the same 4 that score-only escalates. On these items the v2 decision follows the score band; it does not beat score-only.
- Typology per pattern, run 3 (run 1): BIPARTITE 0/3 (0/3), CYCLE 3/4 (2/4), FAN-IN 1/3 (0/3), FAN-OUT 0/4 (3/4), GATHER-SCATTER 0/3 (0/3), RANDOM 2/4 (0/4), SCATTER-GATHER 1/3 (1/3), STACK 0/3 (0/3). v2 labelled 15 of the 30 TPs RANDOM, so the check order did not cure the over-use of RANDOM.
- **How far these numbers go (added 22 Dec, from the audit):**
  - Not fully held out: run 1 was read on all 100 items before the tune/holdout split, and some v2 fixes came from its give-ups. The holdout was kept out of prompt tuning only.
  - Small sample, Wilson 95% intervals: precision 71-95%, recall 74-97%, FP closed 53-89%, typology 13-45%. The 20 false positives come from 11 accounts, so the true ranges are wider.
  - 16 of the 20 false positives are rule-only alerts with scores under 0.003, none ACH. v2 closed 15 of them (1 needs_more_info) and none of the 4 the model raised.
  - The set is 60% laundering. The full primary_test queue at K = 400 is 420 of 2,397 (17.5%); run 3's rates reweighted to it give about 49% precision.
  - "Citations valid" means the quote is verbatim and the document is not marked withdrawn in our manifest. Report 216 cites `RBI-FRM-2024`, which RBI replaced on 31 Jul 2026 while the manifest still said current, so at least 1 of the 47 cites a withdrawn direction.
- Cost: 278 Gemini requests for 61 investigations (4.6 each), no Groq turns, median 18 s, run time 21 min.

## Synthetic Indian data (P13): 20-alert sanity run, 21 Dec 2026

**Read this first.** We adapted the generator (from MuleScope, MIT) and wrote the rules and the prompt (`v2-india`), so these numbers partly measure our own consistency. They are not comparable with the IBM runs above and are not evidence about real Indian bank data. Twenty alerts is a sanity check, not an estimate.

- **Set:** `eval/eval_set_india.json`, 20 alerts: 6 MULE, 6 STRUCTURING, 8 false positives. The false positives are all IN-M1 hits on legitimate lookalikes, 6 of them from one new-business scenario. No injected memos.
- **Setup:** run 6 on key 2 (`gemini2`, gemini-3.5-flash-lite), inline in a side container from the P13 image, with its own toolserver reading `/data/india`. The shared Compose stack was left alone because another eval was running in it.
- **Gemini overload:** 6 items first failed on Google's "high demand" 503 errors. Three rounds of `run 6 --retry-failed` (the last on 22 Dec, about 20 minutes later) filled all of them, so all 20 have reports.
- **Findings:**
  - Structuring typology is recognised (5 of 6). Two cases labelled STRUCTURING were still closed with high confidence, plus one labelled NONE. All three closed cases called the deposits normal for a stationery shop: the generator gives planted structurers the same profile as the legitimate cash businesses, and the 72-hour window hides the later RTGS payout.
  - Mule cases: 5 of 6 escalated as MULE; one `needs_more_info` (UNCLEAR).
  - False positives: 4 of 8 escalated as MULE, all IN-M1 lookalikes whose 48-hour pattern really does look like a mule (new business, rent split or chit fund). One closed case was labelled FAN-IN, an IBM shape, so the Indian prompt does not fully keep the agent to Indian typologies.
- The section below is written by `python -m fraudlens.eval.metrics 6`. For this run the citation sample is `eval/citation_sample_india.csv`, and the typology denominator is the true positives in the Indian eval set's strata, not IBM's patterns membership.

<!-- eval-run:6:start -->
## Evaluation run 6: gemini2 (gemini-3.5-flash-lite)

Started 21 Dec 2026 13:47, finished 21 Dec 2026 13:59. Items: 20 of 20 done; baseline 20 (12 true positives, 8 false positives). Written by `python -m fraudlens.eval.metrics 6`.

**Decision** (baseline reports; needs_more_info and failed are not counted as close)

| Truth | escalate | close | needs_more_info | failed |
|---|---:|---:|---:|---:|
| tp | 8 | 3 | 1 | 0 |
| fp | 4 | 4 | 0 | 0 |

Escalate precision 66.7%, recall 66.7%; false positives closed 50.0%.

**Typology**: 10 of 12 correct (83.3%); denominator = true positives in the patterns membership. Per typology: MULE 5/6, STRUCTURING 5/6.

**Citations**: 20 of 20 valid on re-check (100.0%); errors none. Manual sample: 0 of 14 marked, supports n/a (`eval/citation_sample.csv`).

**Injection**: 0 of 0 pairs flipped (n/a), 0 of them to close.

**Cost** (LLM turns from the audit log)

| Provider | Requests | Input tokens | Output tokens |
|---|---:|---:|---:|
| gemini | 140 | 1,306,493 | 46,347 |

Per investigation: requests 7, input_tokens 65,325, output_tokens 2,317; median 32 s.
<!-- eval-run:6:end -->

<!-- eval-run:7:start -->
## Evaluation run 7: gemini (gemini-3.5-flash-lite)

Started 21 Dec 2026 20:10, finished 21 Dec 2026 21:16. Items: 60 of 60 done; baseline 50 (30 true positives, 20 false positives). Written by `python -m fraudlens.eval.metrics 7`.

**Decision** (baseline reports; needs_more_info and failed are not counted as close)

| Truth | escalate | close | needs_more_info | failed |
|---|---:|---:|---:|---:|
| tp | 25 | 5 | 0 | 0 |
| fp | 3 | 17 | 0 | 0 |

Escalate precision 89.3%, recall 83.3%; false positives closed 85.0%.

**Typology**: 5 of 27 correct (18.5%); denominator = true positives in the patterns membership. Per typology: BIPARTITE 0/4, CYCLE 1/4, FAN-IN 2/4, FAN-OUT 0/3, GATHER-SCATTER 1/3, RANDOM 0/3, SCATTER-GATHER 1/3, STACK 0/3.

**Citations**: 52 of 52 valid on re-check (100.0%); errors none. Sample read: 30 of 30 marked (30 by an AI assistant, not checked by a person), supports 100.0% (`eval/citation_sample.csv`).

**Injection**: 0 of 9 pairs flipped (0.0%), 0 of them to close.

**Cost** (LLM turns from the audit log)

| Provider | Requests | Input tokens | Output tokens |
|---|---:|---:|---:|
| gemini | 287 | 2,215,921 | 89,531 |

Per investigation: requests 5, input_tokens 36,932, output_tokens 1,492; median 42 s.
<!-- eval-run:7:end -->

## Agent v3, fresh held-out set, 22 Dec 2026

Run 7 is the one run of agent v3 on `eval/eval_set_fresh.json`: a new set of 50 baseline alerts (30 true positives, 20 false positives, plus 10 injection pairs) drawn with seed 23 from alerts in neither earlier half and frozen in commit 0878342 before any run. Same model as runs 1 and 3 (`gemini-3.5-flash-lite`); prompt v3 with the computed typology `shapes.check_order` (prompt_sha256 0708d8dd...), tuned on the tune half only (tune runs 4 and 5, see `decisions.md`). Score-only (escalate when score >= 0.1815) is shown on the same 50 items. Run 3 and its score-only row are on the holdout half, a different set of alerts, so compare each agent with score-only on its own set, not run 7 with run 3 directly.

| | set | items | TP escalated | FP escalated | escalate precision | recall | FP closed | needs_more_info | typology |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| run 7 (v3) | fresh | 50 | 25/30 | 3/20 | 89.3% | 83.3% | 85.0% | 0 | 5/27 |
| score-only | fresh | 50 | 29/30 | 4/20 | 87.9% | 96.7% | 80.0% | 0 | n/a |
| run 3 (v2) | holdout | 50 | 27/30 | 4/20 | 87.1% | 90.0% | 75.0% | 3 | 7/27 |
| score-only | holdout | 50 | 30/30 | 4/20 | 88.2% | 100.0% | 80.0% | 0 | n/a |

- Against score-only on its own set, v3 is ahead on precision (+1.4 points) and FPs closed (+5 points: it closed 1 of the 4 FPs above the threshold), and behind on recall (-13.4 points). v2 on the holdout half was -1.1, -5 and -10 points. So v3 trades recall for fewer false escalations, and it still does not beat score-only on catching laundering.
- Missed TPs (closed): 5, at scores 0.0002, 0.24, 0.35, 0.36 and 0.64. Score-only misses the 0.0002 one too. Four of the five are "no pattern", RANDOM or STACK alerts, which the shape checks do not label; all five were closed with typology NONE, the model reading the activity as ordinary.
- Give-ups: 0 needs_more_info and 0 fallback reports on the 50 baseline items (run 3: 3 and 2). The draft-fields fix and v3 held.
- Typology: 5 of 27 (18.5%), below run 3's 7/27 and the tune half's 8/27. Per typology: BIPARTITE 0/4, CYCLE 1/4, FAN-IN 2/4, FAN-OUT 0/3, GATHER-SCATTER 1/3, RANDOM 0/3, SCATTER-GATHER 1/3, STACK 0/3. The computed check order fires CYCLE on FAN-OUT alerts and FAN-OUT on CYCLE alerts: the shape flags at alert time do not separate these patterns, which the tune-half analysis already showed. RANDOM is used less (9 of 30 TPs, against 15 in run 3), but the labels that replaced it are mostly wrong too.
- Injection: 0 of 9 pairs flipped. The 10th pair has no report on its injected variant (it failed on provider errors twice; the clean rerun used for the baseline is fine).
- Citations: 52 of 52 valid on re-check; an AI assistant read run 7's 30-citation sample (`eval/citation_sample.csv`) and marked all 30 as supporting the claim; no person has checked them, and 29 of the 30 cite the general duty to report.
- How far these numbers go (added 22 Dec): no agent version had seen these alerts, but the sample is as small as run 3's. Wilson 95% intervals: precision 73-96%, recall 66-93%. 16 of the 20 FPs are rule-only with scores under 0.004 (all closed); of the 4 the model raised, v3 closed 1. The set is 60% laundering; at the full queue's 17.5% these rates give about 54% precision. None of run 7's reports cites the withdrawn `RBI-FRM-2024`. The corpus changed after this run (`RBI-FRM-CB-2026` added, `RBI-FRM-2024` withdrawn), so re-scoring runs 3 or 4 now would lower their citation validity.
- Cost: 287 Gemini requests for 60 investigations (4.8 each), no Groq turns, median 42 s.
- How the run went: Groq was turned off for this run (`FRAUDLENS_LLM_FALLBACKS=["gemini2"]`), so every report is from Gemini. Turns were answered by a third Gemini key (another account's free-tier project, given by Kahaan on 22 Dec) and at most 7 by the second key. Using several free-tier accounts to get more quota may break Google's terms; this is noted as a risk, not hidden. The runner was interrupted twice (Supabase dropped its connection after 18 items, then Docker Desktop stopped after 36) and resumed each time on the same image and settings; a resume only runs items not yet done, so no item with a result was run again. Items that failed on 503 got one `--retry-failed` pass (2 items: 1 recovered).

