---
name: FraudLens
description: AML investigation copilot for Indian banks, styled as a ledger read at night.
colors:
  bg: "#050506"
  paper: "#0f0f12"
  sunk: "#17171b"
  ink: "#ece8df"
  mute: "#a19d94"
  line: "#26252a"
  line-soft: "#1a1a1e"
  hi: "#f6f3ec"
  rail: "#08080a"
  rail-ink: "#a19d94"
  rail-on: "#1a1a1e"
  band: "#120f0d"
  band-ink: "#ece8df"
  action: "#ece8df"
  action-ink: "#050506"
  ember: "#f2a16a"
  ember-tint: "#2a1a10"
  ok: "#5fc2bc"
  red: "#f3806f"
  red-tint: "#2e1513"
  amber: "#e6c35a"
  amber-tint: "#29230f"
  green: "#8fd0a0"
typography:
  headline:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: "34px"
    fontWeight: 300
    letterSpacing: "-0.03em"
  case-number:
    fontFamily: "IBM Plex Mono, ui-monospace, monospace"
    fontSize: "26px"
    fontWeight: 600
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 700
  body:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 600
  identifier:
    fontFamily: "IBM Plex Mono, ui-monospace, monospace"
    fontSize: "13px"
    fontWeight: 500
    letterSpacing: "-0.01em"
rounded:
  tag: "4px"
  md: "10px"
  lg: "16px"
  full: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  xxl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.action}"
    textColor: "{colors.action-ink}"
    rounded: "{rounded.full}"
    padding: "10px 18px"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.full}"
    padding: "10px 18px"
  chip:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.mute}"
    rounded: "{rounded.full}"
    padding: "7px 14px"
  chip-pressed:
    backgroundColor: "{colors.ember-tint}"
    textColor: "{colors.ink}"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "10px 12px"
  table-card:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.lg}"
  table-row:
    height: "48px"
  case-band:
    backgroundColor: "{colors.band}"
    textColor: "{colors.band-ink}"
    padding: "22px 32px 16px"
  rail:
    backgroundColor: "{colors.rail}"
    textColor: "{colors.rail-ink}"
    width: "224px"
  rail-link-active:
    backgroundColor: "{colors.rail-on}"
    rounded: "{rounded.full}"
---

# Design System: FraudLens

The look for every FraudLens screen, public and signed in. On 21 Dec 2026 Kahaan asked for the
analyst app to match the public showcase site (P12), so the app's earlier "Clearing Cheque" look
(pale cheque tint, teal band, blue actions; picked 15 Dec) was replaced by this one. `PRODUCT.md`
covers who uses the screens and why. This file covers how they look. Token values live in
`frontend/src/styles/tokens.css` (the app) and the `.site` block of
`frontend/src/landing/site/site.css` (the public pages): change them there, never inside a component.

## Overview

**Creative North Star: "Night Ledger"**

A transaction network seen at night: accounts as points of light, money as faint lines, and the
one flagged cycle burning ember. The public site draws it live in 3D; the app draws one still
frame of the same network behind its panels. On top sit near-black panels, bone text and a single
warm accent that always means "flagged" or "a person acts here".

The app screens stay dense and calm. Analysts work a queue all day, so the background never
moves inside the app, panels carry the reading, and colour still says what state something is in.

**Key Characteristics:**
- Inky black ground with the still network and a faint warm glow; film grain over everything.
- Near-black panels with 1px rules, bone text, light-weight headlines.
- One action colour (bone, in pill buttons). Ember marks flagged and the current place.
- Red, amber and green carry state, as before.
- Mono type only for identifiers.

## Colors

Dark is the default (`data-theme="dark"` on `<html>`, set before first paint in `index.html`;
the analyst's choice is saved in `localStorage` under `fl-theme`). Light is a full variant on
warm bone paper; the rail and the case band stay ink in both themes.

The token names in `tokens.css` keep their old names so no component changed: `--blue` is the
action colour, `--teal` the case band surface, `--teal-mark` the "settled/ok" mark.

### Primary
- **Bone** (`blue`/`action`): the only action colour. Primary buttons, links, checked inputs.
  Light: ink `#15130f`. Because it is also the text colour, links to cases and STRs keep a resting
  underline in mute that turns to the text colour on hover.

### Accent
- **Ember** (`ember`, `ember-tint`): flagged (laundering label, high score), focus rings, the
  current rail item's marker, the selected tab, pressed chips. Light: `#d9763b` / `#f8e3d3`.
- **Settled Teal** (`teal-mark`): settled marks (report ready dots, meter fills, switches on). A cool teal, kept apart from Signed Green so "report ready" and "signed off" never look alike. Light: `#23847f`.

### State only
- **Escalation Red** (`red`, `red-tint`): escalate, overdue, errors. Light: `#b4321f`.
- **Warning Amber** (`amber`, `amber-tint`): mismatches, slow or fallback calls, "changed".
  Light: `#a2600b`.
- **Signed Green** (`green`): only for a signed-off STR. Light: `#2f7a4a`.

### Neutral
- **Ground** (`bg`, `--ground`): the page; `--ground` layers star points and glows on `bg`.
- **Paper** (`paper`): cards, tables, panels, inputs, at 86-92% opacity over the ground.
- **Sunk** (`sunk`): inset fact boxes, hovered table rows.
- **Ink** (`ink`), **Mute** (`mute`): text and secondary text.
- **Rule** (`line`, `line-soft`): borders and row dividers.
- **Hi** (`hi`): the brightest text, on the rail and the case band.

### Named Rules
**The State-Not-Decoration Rule.** Colour always means a state. Bone fills only things you can
press. Ember means flagged or "you are here". Red only means escalation, overdue or an error.
Amber only means a warning or a change.

**The Dot-Plus-Word Rule.** A status is always a dot and a word, never colour alone. A filled dot
means settled; a hollow dot means still moving.

## Typography

**Body Font:** Hanken Grotesk, weights 300 to 700 (fallback system-ui)
**Identifier Font:** IBM Plex Mono, weights 500 and 600 (fallback ui-monospace)

Both are self-hosted with `@fontsource` so the demo works offline.

### Hierarchy
- **Headline** (300, 34px, -0.03em): page titles, as on the public site. 28px on phones.
- **Case Number** (Plex Mono 600, 26px): the case number in the case band.
- **Title** (700, 20px): the agent's recommendation, status-screen headings.
- **Body** (400, 14px, 1.45 line height): everything else, tables included.
- **Label** (600, 12px, `mute`): section labels and table headers.
- **Identifier** (Plex Mono 500, 13px): case numbers, pseudonyms (`ACC-7F3A`), tool names, clause ids.

### Named Rules
**The Mono-Means-Identifier Rule.** Plex Mono is only for identifiers, never for headings or emphasis.

**The Tabular Rule.** Every number uses `font-variant-numeric: tabular-nums`, so columns line up.

## Layout

- **Shell:** a 224px rail on the left (ink, 84% opaque with a backdrop blur, 1px rule on its right)
  holds the brand mark, the pages, the signed-in user and role, and the theme switch. Content is
  padded 32px top and 40px sides, with 20px gaps.
- **Case view:** the case band on top. Below it, the report on the left (minimum 360px, 34% wide)
  and the evidence tabs on the right. A sticky decision bar sits at the foot.
- **Tables:** 48px rows. Columns never move or resize when data updates. Reading never happens
  in a modal.
- **Phones (max 760px):** slim top bar, bottom tab bar, no 3D background.

## Elevation & Depth

Depth comes from the ground showing between translucent panels, and from 1px rules. The rail and
decision bar blur what is behind them. Buttons lift 1px on hover and press 1px on click; the
primary button gets a soft bone shadow on hover. Nothing in the app animates on its own.

### Named Rules
**The Still-App Rule.** The public site may move (the live sky, the hero drum); the signed-in app
never does. Its network is one rendered frame (`NightSky` with `still`), dark theme and desktop only.

## Shapes

Pills (999px) for buttons, chips and rail items; 16px on cards and table containers; 10px on
inputs and small boxes; 4px on rule pills. Status dots are the only small circles.

**Security print** (`--guilloche`, a 1px repeating ember stripe) appears under a person's initials
in the file notes and along the top edge of a signed-off STR.

**The Signature Rule.** Security print marks only something a person has signed. It is never
decoration.

## Components

### Buttons
- **Shape:** pill, 10px by 18px padding, 500 weight at 14px.
- **Primary:** bone fill, ink text. **Secondary:** translucent paper, 1px rule border, ink text.
- **States:** hover lifts 1px, press nudges 1px down. Focus shows a 2px ember outline. Disabled is
  60% opacity. Every button has a text label.

### Chips
Pills in translucent paper with a rule border, 500 weight at 13px in mute. **Pressed:** ember
tint with an ember border and ink text.

### Cards / Containers
16px corners, paper at about 90% over the ground, 1px rule border, no shadow.

### Inputs / Fields
Paper fill, 1px rule border, 10px corners, 10px by 12px padding. Focus: ember outline.

### Navigation
- **Rail:** pill links in rail-ink; hover turns them `hi`. The current page gets the rail-on fill
  and a 2px ember marker at the rail's left edge. The brand is the site's mark (a ring holding a
  three-account cycle, one account ember) and the word.
- **Tabs:** text tabs in mute at 600 weight; the selected tab turns ink with a 2px ember underline.

### Case Band
The header of every case and STR: the band surface with a warm ember glow in its top right and
an ember hairline along its bottom edge. Case number in Plex Mono on top, then a grid of fixed
fields always in the same order. Labels in band-mute, values in `hi` at 600 weight.

### Status, File Notes, Tool Trace, Decision Bar
Unchanged in structure: dot plus word; a ruled case history with initials; a fixed-layout trace
table with latency bars (amber when slow or fallback); a sticky decision bar (translucent paper
with a blur) that always says the agent recommends and a person decides.

## Public site (`.site`)

The five public pages and sign-in share the live `NightSky` scene (three.js, one context, lazy,
static fallback, reduced motion respected), a warm glow layer and grain. The home hero's right
side is the transfer drum (`Drum.tsx`): twelve real transfers from the scored test split on a CSS
3D cylinder, turned by wheel or drag over it and by arrow keys when focused, eased by a critically
damped spring, never by page scroll. In the stacked layout (860px and under) and on touch screens the
drum lies on its side: a sideways swipe turns it one card at a time, both neighbours peek in at the
edges, and a vertical swipe always scrolls the page.

## Do's and Don'ts

### Do:
- **Do** change colours only in the token files, and define every app token for both themes.
- **Do** show a status as a dot plus a word.
- **Do** keep table columns fixed so only values change when data updates.
- **Do** put the agent's recommendation on every decision screen, in view.
- **Do** use Plex Mono for identifiers and tabular figures for numbers.

### Don't:
- **Don't** animate anything inside the signed-in app for its own sake.
- **Don't** show a status by colour alone, or use a button that is only an icon.
- **Don't** use ember for anything that isn't flagged or "you are here", or red and amber for
  anything that isn't a state.
- **Don't** use security print as decoration.
- **Don't** hide the agent's recommendation behind a click, or put reading content in a modal.
- **Don't** use violet; the palette is ink, bone and ember.
