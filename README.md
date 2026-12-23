# FraudLens

An AML investigation copilot for Indian banks. Detection flags suspicious transactions. An AI agent then
investigates each alert the way an L1/L2 analyst would and drafts a cited case report, and a person
decides. FraudLens is built as an **add-on** over a bank's existing systems: it reads alerts and
transaction history from them and writes FIU-IND-style drafts. It does not replace the monitoring
platform.

ISP project, final review 24 December 2026. Team: Kahaan Shah and Hitaksh Thaker.

Public site: <https://fraudlens-isp.vercel.app>. The landing pages and a recorded investigation
(`/demo`) work at any time; signing in to the app needs the API running on the demo laptop.

- Design spec: `docs/architecture/2026-12-11-fraudlens-design.md`
- Implementation plan and progress: `docs/planning/2026-12-11-fraudlens-implementation.md`
- Decisions log: `docs/decisions/decisions.md`
- Model card: `docs/ml/model_card.md`; evaluation results: `docs/eval/results.md`
- Demo script and deploy notes: `docs/demo/script.md`, `docs/demo/deploy.md`
- Claude Desktop setup: `docs/demo/claude_desktop.md`; timed study protocol: `docs/eval/timed_study.md`

## What it does

1. Transactions from the IBM AML HI-Small dataset replay in time order. Rules plus an XGBoost model
   with graph features score them, and a daily alert budget turns the top scores into alerts.
   A second, synthetic Indian dataset (UPI, IMPS, NEFT, RTGS, cash, card, wallet) replays on rules
   alone (`IN-R1`, `IN-R2`, `IN-M1`) and covers mule accounts and structuring. Its generator is
   adapted from [MuleScope](https://github.com/abdulraafaykhan/mulescope) (MIT).
2. The agent investigates an alert with five tools: transactions, network, KYC profile, regulation
   search and report drafting. Every tool call is shown and logged.
3. The report has a timeline, a network graph, a suspected typology, clause-level citations to
   current Indian regulation, a recommendation and a confidence level.
4. An analyst approves, edits or rejects it. An approved escalation becomes a draft STR, and a
   second person (a reviewer) signs it off (four-eyes rule).
5. For a suspected mule account, the RBI debit-hold workflow (27 Nov 2026 directions) runs with
   deadline clocks and an NCRP referral pack.
6. A hash-chained, append-only audit log records every step. Admin pages show users, rules, model
   versions and the log, and an evaluation page shows the numbers.

**The agent only recommends.** No tool it can call changes a case, STR or hold status: every
decision needs a signed-in person.

## Architecture

```
 Parquet (cleaned txns, features, scores)       Supabase (hosted, Mumbai ap-south-1)
   ^ read-only, label-free views (DuckDB)         Postgres 16 + pgvector + Auth
   |                                                ^                ^
 [toolserver: MCP evidence tools]  <-- MCP --  [agent: Celery, investigate queue]
   get_transactions    (time-bounded,               |  LLM provider adapter
   get_network          masked ACC-XXXX,            |  Gemini -> Groq fallback
   get_customer_profile capped output)              |  (Anthropic, Ollama optional)
   search_regulations  --- hybrid search ---------> Supabase (regulation clauses)
   draft_report        --- validated report ------> Supabase (cases, reports)
                                                    ^
 [replay producer] -- Redis --> [worker: score_batch] -- alerts --> Supabase
                                                    ^
 [beat: tick_holds every 60 s]               [api: FastAPI, JWT + roles, SSE]
                                                    ^
                                    [frontend: React + TypeScript + Vite]
                                    Vercel -> Tailscale Funnel -> laptop API
                                    public pages, app, phone screens (PWA)

 Claude Desktop (bonus demo) -- MCP stdio --> same toolserver entry point
```

Why it is split this way (spec §4.1): the 5M transactions stay in Parquet, playing the bank's core
system, and app state lives in Supabase. That fits Supabase's free tier and shows the add-on pitch.
Every evidence query is bounded by the alert's own timestamp and never reads labels, and account
keys reach the LLM only as case-scoped pseudonyms.

| Part | Where |
| --- | --- |
| Detection (rules, graph features, XGBoost, alert budget) | `fraudlens/detection/`, `ml/training/` |
| Replay and scoring | `fraudlens/replay/`, `fraudlens/worker/` |
| Evidence tools (MCP) and masking | `fraudlens/tools/` |
| Synthetic Indian data and its rules | `fraudlens/india/` |
| Regulatory corpus, search, citation checker | `fraudlens/corpus/`, `corpus/sources/` |
| Agent loop and providers | `fraudlens/agent/` |
| Case, STR and hold workflows | `fraudlens/workflow/` |
| API (FastAPI) | `fraudlens/api/` |
| Audit log | `fraudlens/audit/` |
| Evaluation | `fraudlens/eval/` |
| Database schema | `supabase/migrations/` |
| Frontend | `frontend/` |

## Results

The last held-out run (run 7, prompt v3, `gemini-3.5-flash-lite`, 50 alerts: 30 laundering, 20 false
positives) against the baseline of escalating every alert with a score of 0.1815 or more:

| | Escalate precision | Recall | False positives closed |
| --- | ---: | ---: | ---: |
| Agent | 89.3% | 83.3% | 85.0% |
| Score only | 87.9% | 96.7% | 80.0% |

The agent closes one more false positive and misses four more laundering cases, so it does not beat
the score on catching laundering. It named the right typology on 5 of 27. All 52 citations were valid
on re-check; an AI assistant read a sample of 30 and no person has. The sample is small (Wilson 95%
intervals: precision 73-96%, recall 66-93%) and 60% laundering; at the full queue's 17.5% these
rates give about 54% precision. 16 of the 20 false positives are rule-only alerts with near-zero
scores, and the agent closed all 16; of the 4 the model raised, it closed 1. Earlier runs, the Indian
data run and all caveats are in `docs/eval/results.md`.

## Running locally

Python 3.11. One-time setup (keep the virtualenv and work dir outside OneDrive):

```powershell
py -3.11 -m venv $HOME\venvs\fraudlens
& $HOME\venvs\fraudlens\Scripts\python -m pip install -e ".[ml,api,agent,dev]"
copy .env.example .env   # then fill in the values you need
```

Tests and lint: `python -m pytest -q` and `ruff check`. Database tests start a
`pgvector/pgvector:pg16` container through testcontainers and are skipped when Docker isn't running.
Without Docker (Hitaksh's laptop), confirm database tests in CI: see the plan's Global Constraints.

### `.env`

Every setting has the `FRAUDLENS_` prefix and is listed, without secrets, in `.env.example`. Never
commit `.env`. For the full stack you need at least:

- `FRAUDLENS_DATABASE_URL`: the Supabase Postgres connection string (inside Compose, `localhost`
  is the container itself).
- `FRAUDLENS_SUPABASE_URL` and `FRAUDLENS_SUPABASE_JWKS_URL` (auth mode `supabase`).
- `FRAUDLENS_GEMINI_API_KEY`, and `FRAUDLENS_GROQ_API_KEY` for the fallback. Both are free tiers.
- `FRAUDLENS_PSEUDONYM_SECRET`: the toolserver refuses to start with the default. Generate one with
  `python -c "import secrets; print(secrets.token_hex(32))"`.

The frontend has its own `frontend/.env.local` (copy `frontend/.env.example`): the Supabase URL and
its public anon key.

### Data

The three IBM HI-Small files (`HI-Small_Trans.csv`, `HI-Small_accounts.csv`, `HI-Small_Patterns.txt`)
go in `data/raw/`. The download is manual, from IBM's AML dataset on Kaggle (Altman et al., NeurIPS
2023 Datasets track, arXiv:2306.16424). Then:

```powershell
python ml/training/prepare_data.py
python ml/training/build_features.py --full
git show HEAD:docs/data/split_manifest.json > work/split_manifest.ref.json
python scripts/check_data.py --manifest work/split_manifest.ref.json
```

`build_features.py --full` rewrites `docs/data/split_manifest.json`, which is why the check uses the
committed copy (take it before the rebuild, or from any commit, since the rebuild only changes the
working tree). The check compares row counts, positives per split and SHA-256 values.

The model, score files (`scores_<split>.parquet`), synthetic KYC profiles and memos come from P1
(`docs/ml/p1_completion_report.md`). Splits are fixed: train `[2022-09-01, 09-08)`, validation
`[09-08, 09-09)`, primary_test `[09-09, 09-11)`, tail_stress `[09-11, 09-19)`.

The synthetic Indian data is generated, not downloaded:

```powershell
python -m fraudlens.india.build --out data/india
```

Compose reads it from `/data/india`. Outside Compose, set `FRAUDLENS_INDIA_DATA_DIR=data/india`.

### Database

Apply `supabase/migrations/` in filename order (`0001` to `0009`, then `9001_supabase_auth.sql`,
which is Supabase-only). Tests and CI apply the same files to plain Postgres + pgvector, skipping
`9xxx`. Then index the regulatory corpus (it re-embeds only clauses that changed):

```powershell
python -m fraudlens.corpus.index
```

In Supabase, turn off public sign-ups and create users in the dashboard; migration `9001` makes every
new user an analyst, and an admin sets roles with `PATCH /users/{id}`.

### Docker Compose

```powershell
docker compose up -d --build
curl http://localhost:8000/health
docker compose exec worker celery -A fraudlens.worker.app inspect ping
```

Services: `redis`, `api` (port 8000), `worker` (scoring), `agent` (investigations, one at a time so
the LLM rate limit holds), `beat` (the mule-hold deadline ticker), and `toolserver` (the MCP evidence
tools). `api`, `worker` and `toolserver` mount `./data` read-only at `/data`.

Replay an hour of primary_test, then investigate a case:

```powershell
docker compose exec worker python -m fraudlens.replay --from 2022-09-09T00:00 --to 2022-09-09T01:00 --speedup 360 --no-investigate
docker compose exec worker python -m fraudlens.worker.tasks investigate 1
```

Without `--no-investigate`, every alert in the replayed minutes is queued for the agent. For the
Indian data add `--dataset india` and pick times between 2026-11-17 and 2026-12-01.

CI runs the same stack with `docker-compose.ci.yml`, which adds a local Postgres and uses test auth,
a fake LLM and the fixture data in `tests/fixtures/small`. The end-to-end smoke test runs with
`$env:RUN_E2E=1; python -m pytest -q -rs -s tests/e2e`; stop the demo stack first, since it uses
port 8000.

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

The dev server forwards `/api` to `VITE_API_PROXY_TARGET` (default `http://localhost:8000`). Checks:
`npm test`, `npm run typecheck`, `npm run lint`, `npm run build`, `npm run check:chunks`.

Public pages: `/` (home, for signed-out visitors), `/how`, `/demo`, `/trust`, `/team`. The signed-in
app: `/alerts`, `/cases/:id`, `/str`, `/holds`, `/evaluation`, `/admin`, each limited by role.
Deploying to Vercel, with Tailscale Funnel to the laptop's API, is in `docs/demo/deploy.md`.

### Evaluation

```powershell
python -m fraudlens.eval.eval_set
python -m fraudlens.eval.runner start --provider gemini
python -m fraudlens.eval.metrics <run_id>
```

The runner is resumable (`runner run <id>`, and `--retry-failed` for rate-limited items). `metrics`
fills `docs/eval/results.md` and writes a 30-citation sample for manual marking.

## Known limitations

- **Detection only finds ACH laundering.** The selected model (`fl-xgb-graph-9b5806c1`) flags none of the 122 non-ACH laundering transactions on primary_test (Cheque 60, Credit Card 33, Cash 19, Bitcoin 10). Their mean score is 0.001-0.005, against 0.317 for ACH positives; at the threshold it raises 2 non-ACH alerts (both Bitcoin, both false). Rules R1-R3 fire on 7 primary_test positives in total, so they don't close the gap. Graph features raised overall AP but didn't change this. All 463 true positives at the threshold are ACH. So the IBM alerts the model raises, and the IBM evaluation's laundering cases, are ACH-heavy. A non-ACH detector (for example per-format models or format-specific rules) is not built. Details: `docs/ml/model_card.md` (Phase 010 findings) and `docs/eval/results.md`.
- **Synthetic data.** IBM HI-Small is synthetic, and the KYC profiles and memos are generated. Its
  laundering patterns are not Indian UPI patterns. For the Indian dataset we adapted
  the generator and wrote the rules and prompt, so its numbers partly measure our own consistency. Nothing here says how
  FraudLens would do on a real bank's alerts.
- **Free-tier LLMs.** Gemini and Groq free tiers may keep inputs for training, so only synthetic,
  pseudonymised data is ever sent. Their rate limits can make an investigation slow: the median in
  run 7 was 42 s, and the first live run took 154 s against a 2-minute target.
- **Drafts, not filings.** STR drafts and NCRP referral packs mirror the fields; they are not
  certified FIU-IND or NCRP formats, and nothing is filed.
- **Mule-hold clocks** skip weekends only; national and bank holidays are not modelled. The
  directions cover banks, not NBFCs.
- **Timed study not run.** The efficiency study is prepared (10 alerts, each worked by two people)
  but has no results, so we claim no time saving.
