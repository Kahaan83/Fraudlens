# Citation sample: first pass, to be confirmed by a person

22 Dec 2026. **An AI assistant read the 90 rows; this is not the manual check.** At Kahaan's
request its marks are now in `eval/citation_sample.csv`, with `marked_by` set to `ai`: 29 of 30 support the claim
in run 1, 28 in run 3 and 30 in run 7. To confirm a row, check it, correct `supports_ok` if needed and put your
name in `marked_by`.

The question for each row: does the clause say what the `supports` text claims?

## Mostly one clause

| Clause | Run 1 | Run 3 | Run 7 |
| --- | --- | --- | --- |
| `PMLR2005:R8(2)`, report suspicious transactions promptly | 24 | 25 | 26 |
| `FATF-RECS:R20`, the same duty in the FATF standard | 2 | 1 | 3 |
| Other | 4 | 4 | 1 |

In run 7, 29 of the 30 sampled citations are the general duty to report. A high support rate would show that
the agent quotes that duty correctly, not that it finds the rule specific to each case. Say so with the number.

## Rows that need a decision

| Run | Report, index | Clause | Why |
| --- | --- | --- | --- |
| 7 | 400, 1 | `RBI-MULE-CB-2026:P4(2)` | The claim is about placing a debit hold. The quote stops before those words; the full clause has them. `y` if you judge by the clause, as the question asks. |
| 1 | 68, 1 | `RBI-MULE-CB-2026:P4(2)` | Same as above. |
| 1 | 12, 1 | `RBI-MULE-CB-2026:P4(2)` | Same; it also claims "handling", and the clause only defines the term. |
| 1 | 88, 0 | `PMLR2005:R8(2)` | The claim describes this alert ("warrants investigation"), not the reporting duty. Leans `n`. |
| 1 | 94, 0 | `RBI-KYC-CB-2025:P54` | The quote is about late reporting being a violation. "Without operational restrictions" is only in the full clause. |
| 3 | 202, 0 | `RBI-KYC-CB-2025:P40(1)` | The clause fits; the claim adds "volume", which it does not mention. |
| 3 | 169, 0 | `RBI-KYC-CB-2025:P55` | The clause tells banks to run alert software. The claim says this alert was raised for a risk-profile mismatch. Leans `n`. |
| 3 | 161, 0 | `RBI-KYC-CB-2025:P55` | Same problem: it describes the case, not the clause. Leans `n`. |
| 3 | 216, 0 | `RBI-FRM-2024:P3.3.2` | The clause supports the claim, but these directions have since been withdrawn. |

I saw no problem in the other 81 rows: each is a short restatement of the duty to report, or of the
definition it quotes.

## After confirming

From the repo root, with the database URL in `.env`: `python -m fraudlens.eval.metrics 7` (then 1)
rewrites the run's section of `docs/eval/results.md` and the numbers on the Evaluation page. Do not rescore run 3:
its citation count belongs to the corpus of its day (see `decisions.md`, 22 Dec); edit its sentence by hand.
