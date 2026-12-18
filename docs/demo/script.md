# FraudLens demo script

> Seed written in P11 Task 11.8 (18 Dec 2026). **Task 10.2 extends this file** with the rest of the
> demo (the six curated alerts, the fallback drill). Only the two P11 sections exist so far. Every
> figure here is on the landing page or in its fixture (`frontend/src/landing/story.ts`, case 1 =
> alert 25); say nothing that is not on the page. The whole demo must still fit 12 minutes.

## Opening: the landing page (about 45 s)

Open the Vercel address (the lazy chunk is preloaded on the demo laptop). Scroll slowly, one beat per
screen. Say, in your own words:

1. **Catch (~10 s).** "A detection model scores every transaction using the account's network. This
   one, out of ACC-BRLW, scores 0.9855." (The red flow and the band: amount 15,362.86 USD, 2 hops, score.)
2. **Investigate (~15 s).** "An agent investigates it. Six tool calls: transactions, network, KYC
   profile, two regulation searches, then the draft. Each is logged with its time." (The trace steps
   light up; the pattern pulled out is a fan-out.)
3. **Report (~10 s).** "It drafts a case report. Every claim points to a tool call or a clause,
   here PMLR2005:R8(2)."
4. **Decide (~10 s).** "The agent recommends escalation. A person decides, and the audit log
   records it under their name." Pause on the signed file, then click **See it work** into the live app.

Only if asked: "The data is synthetic: IBM AML HI-Small, pseudonymised."

**If WebGL fails or motion is reduced:** the four beats show as stills with the same words. Scroll
them the same way; say nothing about it. **If the tunnel is down:** the landing page still works and
**See it work** says the live demo is offline. Say "the live app runs on my laptop and is offline
right now", then switch to the laptop at `localhost` (or the screen capture from Task 10.4).

## Phone sign-off

Hand a phone (or use your own) open at the Vercel address, signed in as the **reviewer**.

1. Open **STR queue**, tap the STR that an analyst approved. The report is first; the line under the
   band reads "<name> approved this escalation. You sign it off as the second reviewer (four-eyes
   rule)." Say: "the person who escalated cannot sign it off; a second person must."
2. Sign off with the pinned bar at the bottom. (As the analyst who escalated, the line says another
   reviewer must sign it off, so the bar will not let you.)
3. Open **Holds**, show a hold with its deadline clock first and the status as a dot plus a word, and
   act on it with a 44 px button.

**If the phone cannot reach the API** (tunnel off, laptop asleep, no signal): do not retry on stage.
Show the same screens on the laptop at a narrow window, or play the phone clip from the screen
capture, and say the sign-off runs the same way. Check `curl https://<tunnel>/health` before the demo
(see `docs/demo/deploy.md`).
