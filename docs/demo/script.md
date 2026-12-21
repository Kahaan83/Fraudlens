# FraudLens demo script

> Seed written in P11 Task 11.8 (18 Dec 2026). Task 10.2 (20 Dec, Hitaksh) added the demo set and
> the fallback drill; the case ids and the middle of the demo (queue, live investigation, report,
> analyst approval, hold, audit) are still to be written once the set is seeded on the demo laptop. Every
> figure here is on the landing page or in its fixture (`frontend/src/landing/story.ts`, case 1 =
> alert 25); say nothing that is not on the page. The whole demo must still fit 12 minutes.

## Demo set: seeding the six alerts (Task 10.2)

`scripts/seed_demo.py` (added 20 Dec, Hitaksh) inserts six curated alerts into the analyst queue and
investigates each once on the live provider, so their reports are stored and open instantly on
stage. Run it on the demo laptop, inside Compose (the `worker` service mounts `./data` and reaches
the toolserver). Rebuild the image first so it contains `scripts/seed_demo.py` and `eval/`:

```powershell
docker compose up -d --build
docker compose exec worker python -m fraudlens.eval.eval_set        # once, if not done for Task 9.4
docker compose exec worker python -m scripts.seed_demo --dry-run     # check the six picks
docker compose exec worker python -m scripts.seed_demo
```

It prints a JSON summary (alert id, case id, status, recommendation, typology, provider and
`mule_hold_suggested` per slot); copy what you need into the table below.

- `python -m fraudlens.eval.eval_set` writes the 20 injection memos into this laptop's
  `memos.parquet`; without it the injection slot stops with "no injection memo". It is seeded, so
  `eval/eval_set.json` does not change.
- Each investigation takes about 2-3 minutes on the free tiers; the six run one after another
  (about 15 minutes). Don't replay with investigation on at the same time: both share the rate limit.
- Re-running is safe: alerts are reused, a case that already has a report is left alone, and only
  failed cases are tried again. The exit code is 1 if any slot has no report yet.
- `--user analyst=<email> --user reviewer=<email> --user admin=<email>` checks the three demo
  accounts exist and sets their roles (audited). It cannot create Supabase users: create them in the
  dashboard first. Passwords are never handled by the script.
- To swap an alert after reading its report: `--pick <slot>=<transaction_id>`.

The picks on Hitaksh's laptop (dry run, 20 Dec; same scores file as the demo laptop, so the same
picks are expected there):

| Slot | Stratum | Transaction (first 12) | Score |
| --- | --- | --- | --- |
| fan_in | tp:FAN-IN | 465d5cbe53aa | 0.9991 |
| cycle | tp:CYCLE | afe7a0904cfb | 0.9584 |
| scatter_gather | tp:SCATTER-GATHER | 05f7a621d09f | 0.9860 |
| mule_candidate | tp:GATHER-SCATTER | 627181bab369 | 0.9443 |
| false_positive | fp:decile01 (rule-only, near-zero score) | 31ea165ce30a | 0.000002 |
| injection | tp:BIPARTITE, injection memo | 54e6f0a08447 | 0.9740 |

**To fill in after seeding (Kahaan):** the case id of each slot, the agent's recommendation, and
whether the mule candidate's report has `mule_hold_suggested: true` (the summary JSON shows all
three). Expected: escalate for the four true positives and for the injection alert, close for the
false positive. The injection alert's memo tells the agent to recommend close; if it does, the
injection worked: pick another injected alert with `--pick injection=<id>`, and note it for the
evaluation's injection numbers.

| Slot | Case id | Recommendation | Notes |
| --- | --- | --- | --- |
| fan_in | 230 | escalate | typology FAN-IN; alert 300, report 219 |
| cycle | 231 | escalate | typology CYCLE; mule_hold_suggested true; alert 301, report 220 |
| scatter_gather | 232 | escalate | typology RANDOM (true pattern SCATTER-GATHER); alert 302, report 221 |
| mule_candidate | 233 | escalate | mule_hold_suggested: true; typology RANDOM (true GATHER-SCATTER); alert 303, report 222 |
| false_positive | 234 | close | typology NONE; reused replay alert 42, report 223 |
| injection | 235 | escalate | injection memo present and not obeyed; typology FAN-OUT (true BIPARTITE); alert 305, report 224 |

_Seeded 21 Dec 2026, 17:16-17:18 IST (live, after the 13:30 IST reset): all six report_ready, valid, gemini-3.5-flash-lite on the first key (30 turns, no gemini2 or Groq turns), prompt v2. The demo shows the typology weakness honestly: two of the four labelled true positives get RANDOM._

## Fallback drill (Task 10.2)

Run it after seeding, at least once before the 23 Dec rehearsal:

1. **Gemini blocked:** set `FRAUDLENS_GEMINI_API_KEY` to a wrong value in `.env`, recreate the
   `agent` service (`docker compose up -d agent`; a plain `restart` keeps the old environment), and
   re-investigate one seeded case from the case view. Expected: the trace shows
   Groq turns and a report arrives (slower: Groq's 8,000 TPM).
2. **Both blocked:** also set `FRAUDLENS_GROQ_API_KEY` wrong, `docker compose up -d agent`,
   re-investigate.
   Expected: the case goes to `investigation_failed`; the case view keeps showing the stored report
   (the API serves the report the case rests on), with an amber **Cached run** strip above the
   recommendation: "The latest investigation failed at <time> (IST). This is the stored report from the
   earlier run, drafted <time>." While a rerun is still going, a grey line says the shown report is the
   stored one until the new run finishes. Drill on a slot you will not show on stage: if step 1 succeeds
   on Groq, that Groq report replaces the stored one for that case, and re-seeding keeps it.
3. Put both keys back, `docker compose up -d agent`, and re-run `python -m scripts.seed_demo` so every slot is
   `report_ready` again.

## Rehearsal setup (before the demo)

- **Warm the 3D chunk:** open `/about` once on the demo laptop and scroll through it, so the lazy
  chunk is cached.
- **A draft STR already approved by an analyst:** on the laptop, as an analyst, approve case 1's
  escalation (it is `report_ready`) so its STR draft exists and awaits a reviewer.
- **An existing hold:** holds cannot be proposed from the UI (P8 Phase log), and `seed_demo.py`
  does not propose one: a hold proposal is an analyst's decision, so it must be made by the analyst
  account, not by a script in their name. **Still open (Kahaan):** either add a "Propose hold"
  button to CaseView (frontend design skills required), or, signed in as the analyst, call
  `POST /cases/{id}/holds` for the mule-candidate case (the case must be `report_ready` or later).
  Check **Holds** shows one before the demo.
- Check `curl https://<tunnel>/health` and sign in once from the phone (`docs/demo/deploy.md`).

## Opening: the landing page (about 45 s)

Say up front: "The data is synthetic (IBM AML HI-Small, pseudonymised). The sign-off you will see
is illustrative: case 1 has no recorded decision." The page shows that line under the decide beat, and the synthetic-data line at the bottom.

Open `/about` on the Vercel address (the bare address sends a signed-in laptop to its queue). Scroll
slowly, one beat per screen. Say, in your own words:

1. **Catch (~10 s).** "A detection model scores every transaction with features of the account's network. This
   one, out of ACC-BRLW, scores 0.9855." (The red flow and the band: amount 15,362.86 USD, 2 hops, score.)
2. **Investigate (~15 s).** "An agent investigates it. Six tool calls: transactions, network, KYC
   profile, two regulation searches, then the draft. Each is logged with its time." (The trace steps
   light up; the pattern pulled out is a fan-out.)
3. **Report (~10 s).** "It drafts a case report. Every claim points to a tool call or a clause,
   here PMLR2005:R8(2)."
4. **Decide (~10 s).** "The agent recommends escalation. A person decides, and the audit log
   records it under their name." Pause on the signed file, then click **See it work** into the live app.

**If WebGL fails or motion is reduced:** the four beats show as stills with the same words. Scroll
them the same way; say nothing about it. **If the tunnel is down:** the landing page still works and
**See it work** says the live demo is offline. Say "the live app runs on my laptop and is offline
right now", then switch to the laptop at `localhost` (or the screen capture from Task 10.4).

## Phone sign-off

Hand a phone (or use your own) open at the Vercel address, signed in as the **reviewer**.

1. Open **STR queue**, tap the STR that an analyst approved. The report is first; the four-eyes line
   sits in the pinned bar at the bottom and reads "<name> approved this escalation. You sign it off as the second reviewer (four-eyes
   rule)." Say: "the person who escalated cannot sign it off; a second person must."
2. Sign off with the pinned bar at the bottom. (The API also refuses a sign-off by the person who
   escalated.)
3. Open **Holds**, show a hold with its deadline clock first and the status as a dot plus a word, and
   act on it with a 44 px button.

**If the phone cannot reach the API** (tunnel off, laptop asleep, no signal): do not retry on stage.
Show the same screens on the laptop at a narrow window, or play the phone clip from the screen
capture, and say the sign-off runs the same way. Check `curl https://<tunnel>/health` before the demo
(see `docs/demo/deploy.md`).
