# Timed study: by hand against with the agent

Task 9.4. Two people, 10 alerts, 20 timed sessions. **Status: prepared 22 Dec 2026, not run yet.** Until
it is run, nothing may quote a time saving from it.

## Design

| Person | By hand | With the agent |
| --- | --- | --- |
| Kahaan | Set A (5 alerts) | Set B (5 alerts) |
| Hitaksh | Set B (5 alerts) | Set A (5 alerts) |

Each alert is worked once each way, by different people, and nobody sees the same alert twice. Do them in
the order of `sheet.csv`, but swap between the two halves after every alert, so getting faster with practice
does not favour one side. Case numbers are in `sheet.csv`.

The alerts are drawn from evaluation run 7 with a fixed seed: 3 labelled laundering and 2 false alarms per
set. Whether the agent was right played no part in the draw. Knowing that mix, do not use it to guess.

## Setup

The app has no raw-data view: its Transactions tab is the agent's own timeline. So the by-hand half uses
evidence packs, built on the demo laptop (Git Bash, repo root, stack running; about a minute):

```bash
docker compose exec -T worker python - < scripts/timed_study.py > work/timed_study.json
python scripts/timed_study.py work/timed_study.json work/timed_study
```

`work/` is not committed. Send Hitaksh `set_B/` and `sheet.csv`, **not** `ANSWER_KEY.csv` or
`work/timed_study.json` (it contains the key). Kahaan: do not open either until the scoring is done.

## One session

- **By hand:** open the pack's `case.html`, `transactions.csv` and `counterparties.csv`. Look regulations up
  in `corpus/sources/`. Do not open the case in the app.
- **With the agent:** signed in, open `/cases/<case id>` and use the report and the evidence tabs. The
  report is already written, so this times the review, not the agent.

Start the clock when you open the evidence. Stop when you have written all four:

1. escalate or close;
2. the pattern, or none;
3. three to five sentences of reasons, naming the transactions you rely on;
4. one regulation clause.

Stop at 20 minutes by hand or 10 minutes with the agent, and write down what you have, marked "cap". That
is at most 2 h 30 min each, plus scoring.

**Write decisions on the sheet only. Never press Approve or Reject on these cases:** an approval creates a
draft STR in the demo's queue, and a rejection can start a new agent run.

## Scoring

Score each other's write-ups from 1 to 5, before opening the answer key.

| Score | Completeness | Accuracy | Clarity |
| --- | --- | --- | --- |
| 1 | one of the four parts | statements contradict the data | cannot be followed |
| 3 | all four, reasons thin | small errors, decision still follows | needs a second read |
| 5 | all four, with transactions named | every statement matches the data | a reviewer could act on it |

Then open `ANSWER_KEY.csv` (`tp` is laundering, `fp` a false alarm) and count correct decisions for each half.

## Reporting

Put this in `docs/eval/results.md`: median and range of minutes, mean scores and correct decisions for each
half, and how many sessions hit the cap. Say with it:

- 20 sessions by two people who built the tool: an indication, no significance test.
- The packs are already pulled together. A bank analyst gathers this first, so the by-hand time is low.
- Agent run time is not in the "with the agent" minutes; quote run 7's median beside it.
- Kahaan may have seen some run 7 cases while checking that run.
- The scorer can often tell which half a write-up came from, so the scores are not blind.
