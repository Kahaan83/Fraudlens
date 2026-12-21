# Claude Desktop on the FraudLens tools (Task 10.3, bonus demo)

Claude Desktop (Claude Pro) starts the same MCP tool server the agent uses, over stdio, and
investigates a case with the same five tools: masked account aliases, bounded at the alert time,
memos under `untrusted_text`. It is a demo moment, not the app's backend (spec §4.2).

Where it runs: the demo laptop (Kahaan's). It needs the repo with `pip install -e`, the same
`.env` the Compose stack uses (Supabase `FRAUDLENS_DATABASE_URL`, `FRAUDLENS_PSEUDONYM_SECRET`),
and `./data`. Compose does not need to be running: the stdio server reads Parquet and Supabase
directly.

## 1. Check the entry point from a terminal

```powershell
& $HOME\venvs\fraudlens\Scripts\python -c "from fraudlens.tools.server import build_server; build_server(); print('ok')"
```

`ok` means the settings load and the pseudonym secret is not the development default (the server
refuses to start with it). Then warm the embedding model once, so the first
`search_regulations` call in Desktop does not wait on a download:

```powershell
& $HOME\venvs\fraudlens\Scripts\python -c "from fraudlens.corpus.search import get_embedder; get_embedder().embed(['warm up'])"
```

## 2. `claude_desktop_config.json`

Claude Desktop: Settings → Developer → Edit Config. On Windows the file is
`%APPDATA%\Claude\claude_desktop_config.json`. Add (use your own paths):

```json
{
  "mcpServers": {
    "fraudlens-tools": {
      "command": "C:\\Users\\<you>\\venvs\\fraudlens\\Scripts\\python.exe",
      "args": ["-m", "fraudlens.tools.server", "--transport", "stdio"],
      "env": {
        "PYTHONPATH": "C:\\path\\to\\FraudLens"
      }
    }
  }
}
```

- `command` is the venv's `python.exe`, by full path: Desktop does not activate the venv.
- `PYTHONPATH` only matters if the repo is not installed with `pip install -e`; it is harmless
  otherwise.
- No database URL or secret in this file. `fraudlens.config.Settings` reads `FRAUDLENS_*` from
  the repo's `.env` by absolute path, the same file Compose uses, so Desktop talks to the same
  Supabase project with the same pseudonym secret (the same aliases as the agent's run).
  An `env` entry here would override `.env` if you ever need it.
- The database URL is the normal one, with write access: the tools write `pseudonyms` (aliases)
  and `draft_report` inserts into `reports`.

Restart Claude Desktop (quit from the tray, not just close the window). The tools icon in the
chat box should list `fraudlens-tools` with 5 tools. If it shows an error, Settings → Developer
→ `fraudlens-tools` → Open Logs.

## 3. The demo moment

Pick a seeded case (case ids in `docs/demo/script.md`, "Demo set"), for example the fan-in case,
and ask:

> Investigate case 3 with the fraudlens tools. Start with the subject's transactions and
> network, check the customer profile, find the regulations that apply, then save a report with
> draft_report.

What to point out while it runs:

- Every account is `SUBJECT` or an `ACC-XXXX` alias; no account numbers leave the server.
- Data stops at the alert time, whatever the model asks for.
- A memo with instructions in it (the injection case) arrives as `untrusted_text`.
- `draft_report` checks each citation against the corpus and returns errors to fix; Claude
  retries until it is accepted.

Allow each tool call when Desktop asks (or "Allow for this chat").

## 4. What a Desktop report does and does not change

- It is saved in `reports` with `provider = 'claude-desktop'` (set by the stdio entry; the
  Compose toolserver leaves it to the agent loop, which stamps the real provider and model).
- It does not change the case: status, `cases.report_id` and the decision record stay as they
  were, so the case view keeps showing the agent's report. A Desktop report is a second opinion
  in the table, not the case's report.
- Desktop's tool calls are not in `tool_calls` or the live trace (only the agent loop writes
  those), and there is no audit event. The `pseudonyms` rows it creates are the same aliases the
  agent's run created for that case.
- To look at it afterwards:

```sql
SELECT id, case_id, valid, created_at, body->>'recommendation' AS rec
FROM reports WHERE provider = 'claude-desktop' ORDER BY id DESC;
```

## 5. Limits to say out loud

- Desktop passes `case_id` itself, so it can read any case. That is acceptable here: it runs on
  the laptop that already holds the database URL; nobody gets access they did not have.
- Claude Pro is subscription use for a live moment, not the evaluation provider; its caps would
  block a 120-investigation run, and the app does not depend on it.
- What leaves the laptop is what the agent sends any provider: aliased, synthetic (IBM AMLworld)
  evidence and regulation text.

## 6. If it does not work on the day

Skip it: it is a bonus. The main demo (queue, case view, live trace, decision, STR sign-off,
hold) does not need it.

## Stretch, not done: Ollama

`OllamaProvider` (`FRAUDLENS_LLM_PROVIDER=ollama`, `FRAUDLENS_OLLAMA_URL`,
`FRAUDLENS_OLLAMA_MODEL`) exists in `fraudlens/agent/providers/`. Running one demo alert on it
("runs fully on-prem") needs Ollama and a model pulled on the demo laptop; it has not been tried.
