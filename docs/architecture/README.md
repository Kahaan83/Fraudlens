# Architecture

[2026-12-11-fraudlens-design.md](2026-12-11-fraudlens-design.md) is the approved design (11 Dec 2026). Where to look:

| Topic | Section |
| --- | --- |
| Intent, goals, non-goals | 1, 2 |
| Constraints | 3 |
| Approaches considered (data overlay, model-agnostic LLM) | 4.1, 4.2 |
| Component map and repository layout | 5.1, 5.2 |
| Detection (ML), replay, MCP tool server | 5.3, 5.4, 5.5 |
| Regulatory corpus and retrieval | 5.6 |
| Agent | 5.7 |
| Backend (FastAPI) | 5.8 |
| Mule debit-hold workflow | 5.9 |
| Frontend | 5.10 |
| Guardrails | 5.11 |
| Evaluation, DevOps, demo safety | 5.12, 5.13, 5.14 |

Proposals, not yet planned:

- [2026-12-21-indian-data-design.md](2026-12-21-indian-data-design.md): synthetic Indian transaction data
  (UPI/IMPS/NEFT/RTGS, Indian thresholds and mule typologies) alongside IBM HI-Small, for after the 24 Dec review.

Code lives in `fraudlens/` (`agent`, `api`, `audit`, `corpus`, `detection`, `eval`, `replay`, `tools`, `worker`, `workflow`),
`frontend/`, `ml/` and `supabase/migrations/`.
