# P1 Detection: completion report (13 Dec 2026, Hitaksh)

Branch `build/p1-detection`. Tasks 1.1-1.3 were finished earlier (patterns matcher, rules R1-R3, graph features; see `decisions.md`). This report covers what was completed in this session (1.4-1.6) and the state of P1 as a whole.

## Status
| Task | Status | Commit |
| --- | --- | --- |
| 1.4 XGBoost and graph candidates, select/final | Done, real data | `feat: XGBoost and graph-feature candidates under select/final protocol` |
| 1.5 Scores, alert budget, model card | Done except the DB registration (needs Docker) | `feat: split scoring, alert budget, model registry and card` |
| 1.6 Synthetic KYC profiles and memos | Done, real data | `feat: synthetic KYC profiles and memos` |

## Results
Selected model: `fl-xgb-graph-9b5806c1` (XGBoost, depth 4, `scale_pos_weight` 1, base + graph columns). Chosen on validation average precision only (27 candidates, `select` never opened a test file); `final` scored primary_test and tail_stress once.

| primary_test (956 positives) | AP | Recall @0.1% | @0.5% | @1% |
| --- | ---: | ---: | ---: | ---: |
| Phase 009 GBM | 0.307 | 0.380 | 0.531 | 0.594 |
| XGBoost, base columns | 0.396 | 0.399 | 0.578 | 0.656 |
| **XGBoost, base + graph (selected)** | **0.450** | **0.446** | **0.603** | **0.668** |

- Validation AP of the selection: 0.498 (best base-feature model 0.458). Graph features beat base in all 7 same-setting XGBoost pairs on validation and by +0.054 AP on primary_test.
- Daily budget chosen on validation: **K = 400 per day**. On primary_test that gives precision 0.523 and recall 0.437 (800 alerts over 2 days).
- tail_stress (label-shift stress test only, never pooled): AP 0.958, recall 0.792 at the threshold.
- Scores: `data/processed/scores_validation.parquet` (482,773 rows) and `scores_primary_test.parquet` (862,792 rows), one row per transaction, columns `transaction_id, ts, score, rule_ids`.
- KYC and memos: `profiles.parquet` (518,581 accounts, one each) and `memos.parquet` (101,507 benign memos, 0 injections).
- Full tables: `docs/ml/model_card.md` (Phase 010 section) and `docs/ml/phase010/`.

## Verification
- Full test suite on this machine: **171 passed, 64 skipped**, 0 failed. `ruff check` clean (CI scope).
- All 64 skips are Docker database tests (testcontainers) or live-provider tests (`RUN_LIVE`).
- Real-data checks: rebuilt `features_graph.parquet` matches the validated Task 1.3 run (5,078,345 rows, 42 columns, 5,177 positives); score files match the matrix id files row for row; profiles count equals the accounts file.

## Unresolved blockers and open items
1. **Docker is not installed here.** Not run: `tests/test_schema.py` (including the seeded R1-R3 rows), the DB cases in `test_audit`, `test_masking`, `test_evidence`, and `test_score.py::test_register_model_single_active`. `register_model` has therefore never run against Postgres, and `fl-xgb-graph-9b5806c1` is not yet in `model_versions`. Run these on a machine with Docker before merging.
2. **Library versions differ from the pins.** Models were trained with Python 3.13.17, scikit-learn 1.10.0, NumPy 2.5.5 and XGBoost 3.4.1, not 3.11 / 1.9.1 / 2.4.6 / 3.2.0. Rerun under the pins before the final evaluation. The saved model is git-ignored.
3. **Non-ACH laundering is still undetected.** The selected model flags none of the 122 non-ACH positives on primary_test. Rules R1-R3 fire on 7 positives in total. P9 must report ACH and non-ACH separately.
4. **Validation is one day** (539 positives), so the choice between close XGBoost settings and the K = 400 budget is noisy. The staged search is also smaller than the plan's full grid (recorded in `decisions.md`).
5. **No PR yet.** `gh` is not installed and the GitHub connector fails to authenticate; open the pull request in the browser. Nothing is merged to `master`.
6. The `.venv` was rebuilt on this PC (the old one is kept as `.venv_old`, git-ignored). Large outputs (matrices, `features_graph.parquet`, models) are in `C:\fl_work` and `models/`, all uncommitted by design.

## Hand-off
P2-P4 can now use `scores_primary_test.parquet`; P4's live Gemini/Groq check (Task 4.1 Step 3, 4.3 Step 4) is unblocked on the data side. P3 and P6 are next for Hitaksh.
