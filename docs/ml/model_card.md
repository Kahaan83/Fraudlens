# FraudLens model card

Owner: Hitaksh. Phases that change the model add a section here; the newest model is listed first once Phase 010 lands.

## Rules layer (Task 1.2)

Three transparent rules, fitted on the train split without labels (`fraudlens/detection/rules.py`;
parameters in `docs/ml/rule_params.json` and seeded into the `rules` table). Each looks only at
events strictly before the scored transaction. The fit aims for at most 0.2% of train rows per
rule (`fit_rule_params`).

| Rule | Definition | Fitted parameters |
|---|---|---|
| R1 structuring | the amount is in the 10% band just below a per-currency threshold, and the sender made at least 3 earlier sends in that currency within 24h, all in the same band | per-currency thresholds (USD 250, Euro 250, Yen 250,000, Rupee 100,000, Ruble 100,000, Mexican Peso 20,000, Canadian/Australian Dollar 2,500, Yuan, Shekel, Saudi Riyal 2,000, Brazil Real, Swiss Franc, UK Pound 1,000, Bitcoin 500; default 10,000) |
| R2 velocity | `sender_out_count_1h` is at least `k1` and at least `ratio` times the sender's 24h hourly average | `k1` = 662, `ratio` = 3 |
| R3 round trip | the receiver sent the sender, within 24h, an amount within `tolerance` in the same currency (self-transfers never fire) | `tolerance` = 5%, window 24h |

Fire counts and overlap with laundering (positives are read only to produce this table):

| Rule | Train fires (rate) | Validation fires / positives | primary_test fires / positives |
|---|---|---|---|
| R1 | 6,179 (0.166%), 10 positives | 1,080 / 4 | 1,591 / 2 |
| R2 | 7,422 (0.199%), 12 positives | 0 / 0 | 0 / 0 |
| R3 | 35 (0.001%), 10 positives | 5 / 2 | 11 / 5 |
| Any rule | 13,539 (0.363%) | 1,085 / 6 | 1,602 / 7 |

What this means:
- **R3 is the only informative rule**: 5 of 11 firings on primary_test are laundering (precision 0.45),
  but it covers 5 of 956 positives. All of its hits are ACH-adjacent small volume; none is a non-ACH positive.
- **R1 is near chance**: precision 0.13% on primary_test (base rate 0.11%). The label-free fit picks round
  numbers where small amounts cluster (USD 250), not a regulatory threshold, so treat R1 as a monitoring
  signal that feeds the rule-hit flag and the graph feature, not as a detector.
- **R2 is inert out of sample**: the cap forced `k1` to 662, which only the single 168,672-send account
  exceeds in train. It never fires on validation or primary_test. Lowering `k1` would breach the 0.2% cap
  on train; this is recorded for Task 1.4's ablation instead of being tuned on validation.
- Together the rules cover 7 of 956 primary_test positives (0.7%). They add context for analysts; the
  model, not the rules, carries recall.

## Graph features (Task 1.3)

Daily leakage-safe snapshots: for each day d from 2022-09-02 to 09-18, edges with timestamp in [d-7, d), self-loops dropped. A transaction on day d reads the snapshot for day d, so same-day and later edges never reach it. Six columns per side (`sender_*`, `receiver_*`): `in_degree`, `out_degree`, `fan_ratio` (in/(in+out)), `in_short_cycle` (account on a directed cycle of length <= 4), `scc_size`, `cp_rule_share` (share of counterparties that sent a rule-hit transaction before day d). Accounts missing from a snapshot get 0/false. No label or split column is read.

Real-data run (i3-8130U, 8 GB, DuckDB 1500 MB / 2 threads, temp on D:):

| Step | Wall time | Peak process memory |
| --- | --- | --- |
| `build_daily_snapshots` (17 days, 5,820,986 account-day rows) | 68.5 s | 1,441 MB |
| `attach_graph_features` (5,078,345 rows, 30 -> 42 columns) | 204.0 s | no increase over the snapshot peak |

Short cycles use the diagonals of A^2, A^3, A^4 on scipy sparse row blocks (20,000 rows); `networkx.simple_cycles(length_bound=4)` is the test oracle (6 random graphs agree). The giant strongly connected component peaks at 8,441 accounts (validation-period snapshots) and was handled without fallback.

Validation on the real output: row count and ids equal `features.parquet`; 0 nulls in the 12 new columns; degrees recomputed independently in SQL for 400 random transactions (4 values each) match exactly (0 mismatches). Test-split snapshots are far smaller than train/validation ones (max SCC 18 vs 5,016 / 8,441) because the data thins out after 09-10, so graph features are not distributed like train; Task 1.4's ablation (base vs base+graph) is where that is judged.

## Phase 009 baseline (12 Dec 2026)

The first models trained on the Phase 008 features (`data/processed/features.parquet`), under the select/final protocol in `ml/training/train_models.py`. Phase 010 (plan Task 1.4) must beat these numbers.

### Data and protocol
- **Splits** (frozen, half-open; `docs/data/split_manifest.json`):

  | Split | Rows | Positives | Prevalence |
  |---|---:|---:|---:|
  | train `[09-01, 09-08)` | 3,731,672 | 3,027 | 0.081% |
  | validation `[09-08, 09-09)` | 482,773 | 539 | 0.112% |
  | primary_test `[09-09, 09-11)` | 862,792 | 956 | 0.111% |
  | tail_stress `[09-11, 09-19)` | 1,108 | 655 | 59.1% (all ACH) |

- **Matrices:** `ml/training/export_matrices.py` writes 24 columns as memory-mapped float64. Categorical codes come from the train vocabulary only, and no category is unseen in any split. Raw amounts are dropped in favour of `log1p_` (identical tree splits). Row counts, positives and per-column nulls match Phase 008 exactly.
- **select:** every candidate is fitted on train and scored on validation. The best candidate per family is chosen by validation average precision (AP). Its operating threshold is the best-F1 cut on validation. Test files are never opened.
- **final:** scores `primary_test` and `tail_stress` once with the selected models and thresholds. A second run is refused. This was run exactly once.
- No resampling (no SMOTE, no undersampling). Imbalance is handled only through the linear model's positive-class weight grid. The gradient-boosted model (GBM) is unweighted.
- **Environment:** system Python 3.13.0, scikit-learn 1.9.0, NumPy 2.4.4, 2 threads, seed 0. The project pins scikit-learn 1.9.1 and NumPy 2.4.6 (see decisions). Selection took 1,483 s on an i3-8130U with 8 GB RAM.

### Candidates (validation)
| Candidate | Feature set | AP | ROC-AUC | Recall @0.1% | @0.5% | @1% | Fit (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| format prior (train rate per `payment_format`) | format only | 0.0072 | 0.880 | 0.006 | 0.022 | 0.045 | 4 |
| **linear** SGD log-loss, α=1e-5, pos weight 1 | full | **0.1450** | 0.954 | 0.206 | 0.393 | 0.488 | 51 |
| linear α=1e-4, pos weight 20 | full | 0.1302 | 0.966 | 0.224 | 0.416 | 0.542 | 47 |
| linear α=1e-4, pos weight 20 | no calendar | 0.1071 | 0.962 | 0.184 | 0.432 | 0.545 | 98 |
| (5 other linear configs) | | 0.037–0.089 | | | | | |
| GBM 31 leaves, lr 0.1 | full | 0.3949 | 0.973 | 0.401 | 0.594 | 0.688 | 316 |
| GBM 31 leaves, lr 0.1 | no calendar | 0.4219 | 0.975 | 0.436 | 0.599 | 0.692 | 201 |
| **GBM 63 leaves, lr 0.1** (169 iterations) | **no calendar** | **0.4415** | 0.980 | 0.442 | 0.610 | 0.696 | 175 |
| GBM 127 leaves, lr 0.05 | no calendar | 0.4388 | 0.982 | 0.430 | 0.605 | 0.703 | 245 |

The "Recall @x%" columns give recall when the top x% of transactions by score are flagged. All candidates are in `ml/artifacts/phase009/candidates_validation.json` (git-ignored).

**Calendar ablation:** dropping `hour_of_day` and `day_of_week` raised GBM validation AP from 0.395 to 0.422, so the selected GBM excludes them. This confirms the feature dictionary's caution: with only 18 days of data, these columns encode calendar position rather than behaviour.

GBM settings: `HistGradientBoostingClassifier`, `min_samples_leaf=200`, `l2_regularization=1.0`, native categorical handling, and early stopping on validation loss with patience 20.

### Held-out results (run once)
Thresholds come from validation: GBM 0.1891 (probability), linear 0.6436 (decision function), prior 0.0060.

**primary_test** (956 positives):

| Model | AP | ROC-AUC | Recall @0.1% (863 alerts) | @0.5% | @1% | At threshold: alerts / TP / precision / recall |
|---|---:|---:|---:|---:|---:|---|
| format prior | 0.0064 | 0.876 | 0.001 | 0.010 | 0.023 | 119,195 / 834 / 0.007 / 0.872 |
| linear | 0.1123 | 0.949 | 0.197 | 0.335 | 0.399 | 12,188 / 408 / 0.033 / 0.427 |
| **GBM** | **0.3069** | **0.970** | **0.380** (precision 0.421) | **0.531** | **0.594** | **985 / 378 / 0.384 / 0.395** |

**tail_stress** (1,108 rows, 655 positives, all ACH; a label-shift stress test, never pooled with primary_test):

| Model | AP | ROC-AUC | At threshold: alerts / TP / precision / recall |
|---|---:|---:|---|
| format prior | 0.591 | 0.500 | 1,108 / 655 / 0.591 / 1.000 |
| linear | 0.914 | 0.927 | 315 / 282 / 0.895 / 0.431 |
| **GBM** | **0.967** | **0.962** | **412 / 395 / 0.959 / 0.603** |

### Findings that matter for Phase 010
1. **The GBM is effectively an ACH detector.** On primary_test, 834 of 956 positives are ACH. At the threshold the GBM catches 378 of them (recall 0.453). It flags none of the 122 non-ACH positives: Cheque 60, Credit Card 33, Cash 19, Bitcoin 10. Their mean score is 0.001–0.005, against 0.317 for ACH positives. The same pattern holds on validation. Rules (Task 1.2) and graph features (Task 1.3) should target non-ACH laundering.
2. **Validation-to-test drop:** GBM AP fell from 0.442 to 0.307, and precision at the threshold from 0.62 to 0.38. The validation window is a single day (539 positives), so the AP estimate is noisy. Re-check the threshold against an alert budget in Task 1.5.
3. **The linear threshold does not transfer.** The cut flagged 313 validation rows but 12,188 test rows, and precision collapsed to 0.033. Its raw decision function drifts between days. Use the linear model only as a ranking baseline (its budget metrics are stable), or calibrate it.
4. **Budgets:** at a 0.1% alert budget (863 alerts over 2 days), the GBM reaches precision 0.42 and recall 0.38 on primary_test.
5. **tail_stress** confirms that the ACH ranking holds under heavy label shift: AP 0.967 against a prevalence of 0.591.

### Limitations
- Trained on train only. Validation was used for both early stopping and model choice, and there is no refit on train+validation.
- Same-timestamp exclusion and dataset-start truncation from Phase 008 apply (`docs/data/feature_dictionary.md`).
- No calibration. GBM probabilities come from an unweighted model at 0.08% prevalence, so treat them as scores.
- The artifacts (`ml/artifacts/phase009/*.joblib`, score `.npy` files) are git-ignored and were pickled with scikit-learn 1.9.0. Load them with the same version or retrain.

### Reproduce
```
.venv\Scripts\python.exe ml\training\export_matrices.py --out D:\FraudLens_ml_work
python ml\training\train_models.py select --work D:\FraudLens_ml_work
python ml\training\train_models.py final  --work D:\FraudLens_ml_work
```
On other machines, omit `--out`/`--work` to use `FRAUDLENS_WORK_DIR`/`FraudLens_ml_work`.


## Phase 010: XGBoost and graph candidates, scores and alert budget (Tasks 1.4, 1.5; 13 Dec 2026)

Model version `fl-xgb-graph-9b5806c1`: XGBoost (`hist`, depth 4, `scale_pos_weight` 1, `learning_rate` 0.1, subsample 0.8, colsample 0.8, early stopping on validation AP), on the 36 base + graph columns including calendar columns. The version suffix is the first 8 hex digits of the SHA-256 of `features_graph.parquet`. Full tables: `docs/ml/phase010/selection.json`, `final_metrics.json`, `score_report.json`, `select.log`.

### Protocol
- `features_graph.parquet` (5,078,345 rows, 42 columns, 5,177 positives) was rebuilt on 13 Dec from the committed Task 1.3 code and the 12 Dec snapshots. Its row count and column count match the validated Task 1.3 run.
- **select** fitted every candidate on train and scored validation only (test files not opened). It took 5,863 s on a 15.5 GB laptop, 4 threads.
- **final** scored primary_test and tail_stress once, with the three selected models (best overall, best base-feature, best graph-feature). A second run is refused.
- Staged search (deviation from the plan's full grid): every feature set (base, base_nocal, graph, graph_nocal) is screened with XGBoost at depth 6 / `scale_pos_weight` sqrt(neg/pos); then the grid depth {4, 6} x `scale_pos_weight` {1, 10, sqrt} runs on the better calendar choice of each group (the screen chose base with calendar columns over base_nocal, and graph with calendar over graph_nocal). 27 candidates in total.

### Candidates (validation, 539 positives)
| Candidate | AP | ROC-AUC | Recall @0.5% |
|---|---:|---:|---:|
| format prior | 0.0072 | 0.880 | 0.022 |
| best linear, base columns (alpha 1e-5, weight 1) | 0.1450 | 0.954 | 0.393 |
| best linear, graph columns (alpha 1e-4, weight 20) | 0.1024 | 0.956 | 0.332 |
| HistGB base, no calendar | 0.4415 | 0.980 | 0.610 |
| HistGB graph, no calendar | 0.4273 | 0.977 | 0.622 |
| XGB base, depth 4, weight 1 (best base) | 0.4584 | 0.984 | 0.614 |
| XGB base, depth 6, weight sqrt | 0.4366 | 0.983 | 0.616 |
| **XGB graph, depth 4, weight 1 (selected)** | **0.4981** | 0.984 | 0.660 |
| XGB graph, depth 6, weight 1 | 0.4885 | 0.984 | 0.659 |
| XGB graph, depth 4, weight 10 | 0.4802 | 0.985 | 0.646 |
| XGB graph, depth 6, weight sqrt | 0.4588 | 0.984 | 0.644 |

Validation AP differences of 0.01-0.04 between XGBoost settings are within the noise of a single validation day (539 positives); the base-vs-graph gap (0.498 vs 0.458 at the best of each) is the largest consistent one, and graph beats base for XGBoost in all 7 same-setting pairs (2 screening and 5 grid settings). Dropping calendar columns helped HistGB base (0.402 -> 0.442) but not XGBoost (0.437 vs 0.434 at depth 6), so the selected model keeps them.

### Held-out results (run once; thresholds from validation)
**primary_test** (956 positives, ablation base vs base+graph):

| Model | AP | ROC-AUC | Recall @0.1% | @0.5% | @1% | At threshold: alerts / TP / precision / recall |
|---|---:|---:|---:|---:|---:|---|
| Phase 009 GBM (baseline) | 0.3069 | 0.970 | 0.380 | 0.531 | 0.594 | 985 / 378 / 0.384 / 0.395 |
| XGB base (`xgb_base_d4_spw1`) | 0.3958 | 0.973 | 0.399 | 0.578 | 0.656 | 1,550 / 445 / 0.287 / 0.466 |
| **XGB base+graph (selected)** | **0.4498** | **0.975** | **0.446** | **0.603** | **0.668** | 1,264 / 463 / 0.366 / 0.484 |

PR-AUC (AP) on primary_test: base 0.396, base+graph 0.450, so graph features add about 0.054 AP on the held-out days, in the same direction as on validation (+0.040), even though the graph columns are distributed differently across periods (Task 1.3 finding). The selected model also beats the Phase 009 baseline by 0.143 AP.

**tail_stress** (1,108 rows, 655 positives, all ACH). Label-shift stress test only; never pooled with primary_test: selected model AP 0.958, ROC-AUC 0.961, at threshold 550 alerts / 519 TP / precision 0.944 / recall 0.792 (base: AP 0.961, recall 0.736).

### Daily alert budget (Task 1.5)
`choose_budget` on validation (one day) picks the largest daily K whose precision is at least 10 x validation prevalence (0.0112) and maximises recall: **K = 400 per day** (candidates 100, 200, 400). Recall at K per day:

| K per day | Validation (1 day): alerts / precision / recall | primary_test (2 days): alerts / precision / recall |
|---|---|---|
| 100 | 100 / 0.960 / 0.178 | 200 / 0.945 / 0.198 |
| 200 | 200 / 0.875 / 0.325 | 400 / 0.795 / 0.333 |
| **400** | 400 / 0.605 / 0.449 | 800 / 0.523 / 0.437 |

The budget is chosen on validation only; primary_test is reported, not used to tune. Precision on primary_test at K = 400 (0.52) is well above the 0.011 floor.

### Scores
`data/processed/scores_validation.parquet` (482,773 rows) and `scores_primary_test.parquet` (862,792 rows): `transaction_id, ts, score, rule_ids`, one row per transaction in (ts, transaction_id) order. `rule_ids` comes from `work/rule_hits.parquet` (1,085 validation and 1,602 primary_test rows with a rule hit). No label column is in these files.

### Findings
1. **Non-ACH laundering is still missed.** On primary_test the selected model flags 463 ACH positives at its threshold and 0 of the 122 non-ACH positives (Bitcoin 2 alerts, 0 true). The graph features did not fix the Phase 009 finding. Rules R1-R3 fire on 7 primary_test positives in total. Evaluation (P9) must report ACH and non-ACH separately.
2. **Validation-to-test drop remains** (AP 0.498 -> 0.450), smaller than Phase 009 (0.442 -> 0.307).
3. The threshold (0.133) gives 1,264 alerts over 2 days on primary_test, against 338 on validation's single day; use the per-day budget K for operations, not the threshold.

### Limitations
- Trained on train only; validation was used for early stopping and model choice, and there is no refit on train+validation.
- The environment is Python 3.13.17, scikit-learn 1.10.0, NumPy 2.5.5, XGBoost 3.4.1, not the pyproject pins (3.11, 1.9.1, 2.4.6, 3.2.0). Rerun under the pins on 18 Dec: same model chosen, results within noise (see "Reproduction under the pinned versions" below). The live model stays the original run.
- Validation is a single day, so model choice among close XGBoost settings is noisy.
- No calibration: scores are not probabilities at 0.1% prevalence.
- The saved model `models/fl-xgb-graph-9b5806c1.json` and its `.meta.json` are git-ignored.

### Reproduce
```
.venv\Scripts\python.exe ml\training\export_matrices.py --features <work>\features_graph.parquet
.venv\Scripts\python.exe ml\training\train_models.py select
.venv\Scripts\python.exe ml\training\train_models.py final
```
then `fraudlens.detection.score.score_split("validation"|"primary_test", "fl-xgb-graph-9b5806c1")`.

### Reproduction under the pinned versions (18 Dec 2026)
A reproduction check of `select` and `final` under the pyproject pins: Python 3.11.9, scikit-learn 1.9.1, NumPy 2.4.6, XGBoost 3.2.0, 2 threads, seed 0. It used the same matrices (`features_graph` sha256 9b5806c1...) on the same i3-8130U laptop, and `select` took 10,365 s. Outputs went to a separate folder and model directory, and nothing live was replaced. The metrics are in `docs/ml/phase010_pinned/`. The held-out splits were scored a second time only to check this, and no choice was made from those numbers.

- **Deterministic parts are identical.** The format prior, all 8 linear candidates and all 4 HistGB candidates give the same validation AP (to 4 decimals) and the same iteration counts. So the data and pipeline reproduce exactly.
- **XGBoost differs between 3.4.1 and 3.2.0.** Validation AP moves by up to 0.012 and the early-stopping round counts change, which is consistent with a change in XGBoost's row and column sampling. This flipped one close screening call: base_nocal (0.437) beat base (0.425), so the base-group grid ran on base_nocal, and the best base model is now `xgb_base_nocal_d6_spw1`.
- **The same model is selected**: `xgb_graph_d4_spw1`, with validation AP 0.4928 (original 0.4981) and threshold 0.162 (original 0.133).

| primary_test | Original (3.13 / XGB 3.4.1) | Pinned (3.11 / XGB 3.2.0) |
|---|---:|---:|
| Selected model AP | 0.4498 | 0.4388 |
| Recall @0.1% / 0.5% / 1% | 0.446 / 0.603 / 0.668 | 0.441 / 0.592 / 0.660 |
| At threshold: alerts / TP / precision / recall | 1,264 / 463 / 0.366 / 0.484 | 1,167 / 455 / 0.390 / 0.476 |
| Best base-feature model AP | 0.3958 (`xgb_base_d4_spw1`) | 0.3521 (`xgb_base_nocal_d6_spw1`) |
| Graph minus base AP | +0.054 | +0.087 |
| Non-ACH positives caught at threshold | 0 of 122 | 0 of 122 (4 false alerts: Bitcoin 3, Cheque 1) |

tail_stress: selected model AP 0.959 (original 0.958), recall 0.785 at the threshold (original 0.792).

**Conclusion.** The findings hold under the pins: graph features help, the selected configuration is the same, and non-ACH laundering is still missed. The headline AP moves by about 0.01, which is within the noise of library-level randomness. The registered model `fl-xgb-graph-9b5806c1` (original run), its score files and its Supabase row are unchanged. Reported numbers stay those of the original run, and this section gives their spread.

