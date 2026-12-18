# FraudLens landing page and mobile decision screens: design

Status: draft for Kahaan's approval, 18 Dec 2026. Phase: P11, branch `build/p11-landing-mobile`.
Builds on `DESIGN.md` (Clearing Cheque), `PRODUCT.md` and the P8 frontend.

## 1. Intent

Two pieces of work, both to be built before the final review on **24 Dec 2026**:

1. **A public landing page with a live 3D hero** that shows, in the first scroll, three things
   (Kahaan's words, in his order):
   1. the agent catches fraud;
   2. it does so through a real multi-step agent investigation, not a single score;
   3. a human decides.
2. **A mobile version of the decision screens**, so a reviewer can sign off an STR or watch a hold
   deadline from a phone.

Audience: the ISP mentors first (live demo on Kahaan's laptop, 24 Dec), but the bar is **a pitch
to Indian banks**: a compliance head who has seen many vendor sites should find it credible and
impressive. It must look made for FraudLens, never like a template or "AI slop".

Inspiration: motionsites.ai. What we take from it is the **scroll-driven camera through one
scene**. What we deliberately do not take is its look (dark gradient grounds, glowing glass, giant
generic headlines over a hero object): that look is why those sites resemble each other.

## 2. Goals, non-goals, anti-goals

**Goals**
- A four-beat scroll story (catch, investigate, report, decide) rendered live in 3D, in the
  Clearing Cheque palette, readable in about ten seconds of scrolling.
- Bank-pitch sections after the story: how it works, the guardrails, results, a way into the demo.
- Phone layouts for the alert queue, case report with its decision, STR queue and sign-off, and
  the mule holds board; installable as a PWA.
- Nothing on the existing demo path gets slower or behaves differently on a laptop.

**Non-goals**
- Phone layouts for the network graph, tool trace, KYC and transaction tabs, admin, or evaluation.
  On a phone those show a short "best on a larger screen" note with the same data reachable on desktop.
- A native app, offline mode, or push notifications.
- A marketing site separate from the app (the landing page is part of the same deployed SPA).
- Hosting the API in the cloud: it stays on Kahaan's laptop behind a tunnel.

**Anti-goals (failure even if it works)**
- Looks like a motionsites/Spline template: neon glow, bloom, glass, purple gradients, floating
  orbs, stock "AI brain" imagery.
- Any invented number, customer, bank name or testimonial (`PRODUCT.md`: never invent metrics).
- The landing page or the mobile work breaks or slows the 24 Dec demo path.
- The scene implies the agent decides. Beat 4 must make the human decision unmistakable.

## 3. Constraints

- **Deadline 24 Dec.** Kahaan changed the plan's extra-feature gate on 18 Dec: this work is built
  before the review instead of after. Record that in `docs/decisions/decisions.md` and the plan's
  Progress section, and tell Hitaksh (the plan is shared). The rehearsal on 23 Dec still happens.
- **Stack is fixed:** Vite + React 19 + TypeScript in `frontend/`, React Router, tokens in
  `frontend/src/styles/tokens.css`. Self-hosted fonts (demo works offline).
- **`DESIGN.md` "Never" list applies to the landing page too**: no gradients, glass, glow, or
  shadows heavier than a 1px border; colour carries state, never decoration; blue only on what you
  can press; red only for escalation; the guilloche stripe only on something a person signed.
- **No data in git.** The landing page is public (no sign-in), so it cannot call the API. Its scene
  reads a small TypeScript fixture in `frontend/src` (like the existing `test/caseFixture.ts`),
  built from **the case the live demo opens next** (today case 1 on the Mumbai project, alert 25,
  investigated 16 Dec in 58 s, 6 steps), read from the API on Kahaan's laptop: its score,
  amount, typology, recommendation, citations and each tool call with its time. The scene's graph
  shape follows that case's typology. If it cannot be read, use alert 1's recorded run
  (`docs/eval/results.md`: score 0.9999, escalate, FAN-IN, `PMLR2005:R8(2)`,
  `RBI-KYC-CB-2025:P39`, get_transactions 8.1 s, get_network 4.4 s, get_customer_profile
  2.6 s, search_regulations ×3, draft_report 2.8 s); that report was lost in the 16 Dec rebuild.
  Account ids are case pseudonyms (`ACC-…`), the background field of accounts is drawn, not data.
  It is synthetic data, pseudonymised, a few KB, so it does not count as "data in git" *(Claude's
  call)*. The page says the data is synthetic (IBM AML HI-Small).
- **Real numbers only.** Figures on the page come from `docs/ml/model_card.md` (detection AP
  0.450 on primary_test) or from P9 results once they exist. A section with no real number yet is
  left out, not filled with a placeholder.
- **Demo laptop:** Ryzen 5 5600H, integrated graphics, Windows 11. The scene must hold 60 fps there.
- **Accessibility:** WCAG AA, full keyboard use, `prefers-reduced-motion` honoured.
- **Design skills:** the builder uses `design-taste-frontend` (copy rules, checks, finish gate;
  FraudLens is kind *software*, fintech, radius *sharp*, with the client's own colours from
  `tokens.css` instead of a dealt palette) and `impeccable` for the mobile screens.

## 4. Approaches considered

### 4.1 The 3D hero

| Approach | Trade-offs | Verdict |
| --- | --- | --- |
| **A. Live 3D with react-three-fiber + drei, GSAP ScrollTrigger driving the camera** | Uses real-shaped data, adapts to phones, full control of palette and timing, loads only on the landing route (about 250 KB gzipped). The look depends on careful materials and lighting done in code. | **Chosen** (Kahaan, 18 Dec) |
| B. Pre-rendered Blender film scrubbed by scroll | Most polished frames, but needs Blender time, megabytes of frames (bad on phones), no live data, and any story change means a re-render. | Rejected |
| C. Spline scene embed | Fastest to sketch, but a heavy runtime, weak scroll control, and a recognisable "Spline site" look. | Rejected |

### 4.2 Mobile

| Approach | Trade-offs | Verdict |
| --- | --- | --- |
| **A. Same components, real phone layouts for the four decision screens, bottom tab bar, PWA manifest** | One codebase and one set of tests. Each screen still needs its own small-screen design, not just squeezing. | **Chosen** (Kahaan, 18 Dec) |
| B. Separate `/m/...` pages | Free phone design but duplicated logic and tests. | Rejected |
| C. All seven screens responsive | Complete, but the graph and trace are poor on a phone, and it is about twice the work. | Rejected (Kahaan chose decision screens only) |

## 5. Decided design

### 5.1 Routing

- `/` shows the **landing page when nobody is signed in**. A signed-in user still goes straight to
  their role's home (`roleHome`), as today, so the demo path is unchanged.
- `/about` always shows the landing page, signed in or not, so it can be shown mid-demo.
- The landing page and everything it imports (three, r3f, drei, gsap) is a `React.lazy` chunk.
  No app route imports it; a test or build check confirms the main chunk does not grow.
- "See it work" → `/login`.

### 5.1a Hosting and the phone (Kahaan, 18 Dec: option B)

- The **frontend build is deployed to a static host (Vercel)**, giving a public HTTPS address for
  the landing page that can be sent to banks. It is the same SPA build, so the app's pages are there too.
- The **API stays on Kahaan's laptop** (Compose) and is reached through a Cloudflare tunnel over
  HTTPS. The deployed build's API base URL points at the tunnel. FastAPI allows the Vercel origin
  (CORS). Sign-in is email and password, so Supabase needs no redirect URL for it.
- When the laptop or tunnel is off, the landing page still works. "See it work" then shows a
  plain "the live demo is offline" note instead of a broken login.
- A stable tunnel address is preferred (a named tunnel on a domain Kahaan controls), so the deploy
  does not need a rebuild before every demo. If there is no domain, a quick tunnel is used and the
  build's API URL is set and redeployed before the demo *(builder's call which)*.
- With HTTPS on both, the phone can install the PWA from the Vercel address.
- Kahaan runs the deploy and the Supabase/Vercel settings himself (public publishing and account
  settings are his to do).
- Fallback if hosting slips: tunnel only (the phone opens the tunnel address), then the browser's
  phone view on the laptop.

### 5.2 The scroll story (one pinned section, about four screens of scroll)

The scene is drawn in the Clearing Cheque palette on the `--bg` cheque tint (light theme by
default; follows the app's `data-theme`). Rendering is flat and ink-like: unlit or softly lit
matte materials, thin ink lines, no bloom, no glow, no glossy surfaces. Account ids are in IBM Plex
Mono, text in Hanken Grotesk.

```
① CATCH        Wide view. A field of accounts (small paper discs with pseudonyms like ACC-7F3A),
               money moving along thin ink lines as small dots. One flow turns --red.
               A clearing-band label appears: amount · hops · score.
② INVESTIGATE  Camera dives toward the red flow. Down the left, the agent's steps light up one at
               a time, styled like the app's tool trace (bar length = call time):
               the demo case's real tool calls in order (e.g. get_transactions → get_network
               → get_customer_profile → search_regulations → draft_report), with real call times.
               With each step the graph reorganises; get_network pulls the case's pattern out
               of the field (its real typology: a fan-in if it is one, not an assumed ring).
③ REPORT       The pattern and evidence flatten onto a case file: teal clearing band on top (case no.,
               account, amount, score, status), claims below, each with its source marker
               (tool call or the case's real clause ids).
④ DECIDE       Camera stops square-on. "The agent recommends escalation. You decide."
               A person's initials go on the file ("Escalated · KS"), with the guilloche stripe,
               because only signed things carry it. No agent control is shown on the decision.
```

- Every figure on screen (score, amount, call times, clause ids) comes from the demo-case fixture,
  never invented round numbers.
- Under `prefers-reduced-motion`, without WebGL, or on a weak device, the four beats show as four
  stacked still frames (pre-rendered PNG/WebP of the same scene) with the same text.

### 5.3 After the story (bank-pitch sections)

Each one screen tall, in `DESIGN.md` style (paper cards, 1px lines, no decoration):

1. **How it works.** Detection flags, the agent investigates with every tool call visible, a named
   person decides. Shown with a real fragment of the app's own UI (the tool trace and decision
   bar) as live HTML, not a drawing.
2. **Guardrails a bank's compliance team asks about.** Recommends, never decides; every claim cited
   to a tool call or a current PMLA/RBI clause; hash-chained audit log; four-eyes STR sign-off;
   pseudonymised ids to the model.
3. **On your phone.** The mobile STR sign-off screen in a phone frame. This ties the two projects
   together.
4. **Results.** Only real figures: detection AP 0.450 (model card), and P9's evaluation numbers if
   they land before the build ends. If P9 has not run, this section shows the detection figure
   alone or is left out.
5. **Closing action.** "See it work" (to `/login`) and a one-line note that the data is synthetic.

### 5.4 Mobile decision screens (≤ 760 px wide)

- **Shell:** the left rail becomes a bottom tab bar with the same role-filtered pages, at least 44 px
  tap targets, the brand in a slim top bar, and theme and sign-out in a menu.
- **Alert queue:** rows become cards with the same facts in the same order (score, rule hits,
  status as dot + word). Filters collapse into a sheet.
- **Case view:** the teal clearing band wraps to two columns of fixed fields. The report comes first,
  then the decision bar pinned to the bottom. The evidence tabs (transactions, graph, KYC, trace) show
  "best on a larger screen" with what each holds.
- **STR queue and sign-off:** list as cards; sign-off form full width; the four-eyes rule
  (reviewer ≠ approving analyst) visible.
- **Mule holds board:** each hold a card with its deadline clock first, coloured by time left, plus
  the word.
- **Kept rules on every decision screen:** "the agent recommends, you decide" always visible; status
  is a dot plus a word; the 409 "case changed, reload" banner works the same.
- **Admin and evaluation** on a phone: a one-line "best on a larger screen" note.
- **PWA:** a web app manifest (name, icons in the cheque palette, `display: standalone`,
  theme-color). No service worker, so stale API data is never cached.

### 5.5 Schedule (tight; Kahaan builds)

| Day | Work |
| --- | --- |
| 18 Dec | This design approved; plan written; decisions log updated |
| 19–20 Dec | Landing: route, fixture, scene beats 1–4, fallbacks |
| 21 Dec | Landing: pitch sections, copy, taste checks; mobile shell + alert queue |
| 22 Dec | Mobile: case view, STR, holds; PWA manifest; tests; Vercel deploy, tunnel, and CORS (no Supabase redirect: email and password sign-in needs none); merge |
| 23 Dec | Rehearsal on the laptop and a phone, opening with the landing page |

**The landing page opens the 24 Dec demo** (Kahaan, 18 Dec): about 45 seconds scrolling the four
beats, then "See it work" into the live app. So the scene's frame rate on the demo laptop, the
lazy chunk's cold load (preload it on the demo laptop), and the fallback stills are demo-critical
and are checked in the 23 Dec rehearsal, which must still fit the plan's time limit with the
extra 45 seconds. The fallback stills are never cut.

**Cut order if it slips** (cut from the top): the results section; the "on your phone" section;
beat 3's flatten animation (cut to a still); holds board phone layout; PWA manifest; the Vercel
deploy (fall back to tunnel only). The scroll story's beats 1, 2 and 4, the fallback stills and
the mobile STR sign-off are the last to go.

## 6. Testing

- Vitest: `/` shows the landing page when signed out and redirects to the role home when signed
  in; `/about` always shows it; the fallback frames render when WebGL is unavailable (jsdom); the
  bottom tab bar shows only the role's pages; desktop-only tabs show the note on a phone width.
- Build check: the main chunk size does not grow by more than a few KB; three/r3f/gsap appear only
  in the landing chunk.
- In a browser, at 1440, 1024, 768 and 390: the scene draws, all four beats read, reduced motion
  shows the stills, no sideways scroll, taps ≥ 44 px. The `design-taste-frontend` checks run on
  the landing page.
- On the demo laptop: 60 fps through the scroll story; the existing click path is unchanged.
- On a real phone, from the Vercel address: the landing page plays (or shows stills), the PWA
  installs, sign-in works through the tunnel, and an STR can be signed off.

## 7. Left to the builder

- Exact copy (headline, beat captions, section text), within `design-taste-frontend`'s copy rules
  and `PRODUCT.md`'s claims rules.
- Scene geometry, camera path, and timing per beat; how the pattern forms.
- How the fixture's values are read from the demo case (from the API, on
  Kahaan's laptop) and how many drawn accounts fill the background field.
- Tab bar icons (with labels) and the phone breakpoints' fine detail.
- Whether still frames are rendered from the scene itself or drawn as SVG.
