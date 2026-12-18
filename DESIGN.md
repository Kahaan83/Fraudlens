---
name: FraudLens
description: AML investigation copilot for Indian banks, styled as Indian bank paper.
colors:
  ink: "#15233b"
  mute: "#566275"
  bg: "#eef2ec"
  paper: "#fbfcf9"
  sunk: "#e4eae2"
  line: "#d5ddd3"
  line-soft: "#e6ebe4"
  rail: "#15233b"
  rail-ink: "#c9d3e3"
  rail-on: "#24365a"
  teal: "#0f6e6a"
  teal-ink: "#e8f4f2"
  teal-mute: "#a9d6d2"
  teal-tint: "#e2efec"
  teal-mark: "#2a9d96"
  blue: "#1c3faa"
  blue-ink: "#ffffff"
  red: "#b42318"
  red-tint: "#fbe7e5"
  amber: "#9a5a00"
  amber-tint: "#fbefd9"
  green: "#1d7a4a"
typography:
  headline:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 700
    letterSpacing: "-0.02em"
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
  nav: "6px"
  md: "8px"
  lg: "12px"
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
    backgroundColor: "{colors.blue}"
    textColor: "{colors.blue-ink}"
    rounded: "{rounded.md}"
    padding: "10px 16px"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "10px 16px"
  chip:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.mute}"
    rounded: "{rounded.md}"
    padding: "7px 12px"
  chip-pressed:
    backgroundColor: "{colors.teal-tint}"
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
  clearing-band:
    backgroundColor: "{colors.teal}"
    textColor: "{colors.teal-ink}"
    padding: "18px 32px 14px"
  rail:
    backgroundColor: "{colors.rail}"
    textColor: "{colors.rail-ink}"
    width: "224px"
  rail-link-active:
    backgroundColor: "{colors.rail-on}"
    rounded: "{rounded.nav}"
---

# Design System: FraudLens

The look for every FraudLens screen from P8 onward. Kahaan picked it on 15 Dec 2026 out of three
directions. `PRODUCT.md` covers who uses the screens and why. This file covers how they look.
Token values live in `frontend/src/styles/tokens.css`: change them there, never inside a component.

## Overview

**Creative North Star: "Clearing Cheque"**

FraudLens borrows from Indian bank paper and turns it into a working screen. The CTS-2010 cheque
supplies the palette (a pale green security tint and blue-black ink) and one structure: fixed
fields that never move, like the MICR band along a cheque's bottom edge. The case-file noting
sheet supplies the other: case history is a list of dated entries, each with the author's
initials, so the four-eyes rule shows up as two different sets of initials.

The screens are dense and calm. Analysts work a queue all day, so nothing shifts, glows or
animates for its own sake. Colour says what state something is in. Security print marks what a
person has signed.

**Key Characteristics:**
- Pale cheque-tint ground, near-white paper panels, blue-black ink.
- A teal clearing band of fixed fields heads every case.
- One action colour (blue). Red, amber and teal carry state.
- Flat surfaces separated by 1px rules, no shadows.
- Mono type only for identifiers.

## Colors

The palette is cheque paper and ink, with a few state colours used sparingly. Light is the
default. Dark is a full variant: `data-theme="dark"` on `<html>`, saved in `localStorage`.

### Primary
- **Clearing Blue** (`blue`): the only action colour. Buttons, links, focus rings, checked
  inputs. Dark: `#7b98ff`.

### Secondary
- **Clearing Band Teal** (`teal`): the case header band and selected tabs. Dark: `#0d4f4c`.
- **Teal Mark** (`teal-mark`): status dots (report ready, STR draft), the latency bars in the tool
  trace, meter fills and switches that are on. `teal` is too dark to read on dark paper, so
  marks use this. Dark: `#3fa59f`.
- **Teal Tint** (`teal-tint`): pressed chips, hovered table rows. Dark: `#123a3c`.

### Tertiary (state only)
- **Escalation Red** (`red`, `red-tint`): escalate, overdue, errors. Dark: `#f07068` / `#3a1d22`.
- **Warning Amber** (`amber`, `amber-tint`): mismatches, slow or fallback calls, "changed".
  Dark: `#e0a24a` / `#33281a`.
- **Signed Green** (`green`): only for a signed-off STR. Dark: `#5cc28c`.

### Neutral
- **Cheque Tint** (`bg`): the page ground. Dark: `#0f1626`.
- **Paper** (`paper`): cards, tables, panels, inputs. Dark: `#152036`.
- **Sunk** (`sunk`): inset fact boxes, confidence pills. Dark: `#1b2842`.
- **Ink** (`ink`): text. Dark: `#e6ebf2`.
- **Mute** (`mute`): labels and secondary text. Dark: `#9aa7bb`.
- **Rule** (`line`, `line-soft`): borders, and the dividers between table rows. Dark: `#26334d` / `#1f2b44`.
- **Rail Ink-Blue** (`rail`, `rail-ink`, `rail-on`): the left navigation rail. Dark: `#0a101d`.

### Named Rules
**The State-Not-Decoration Rule.** Colour always means a state. Blue goes only on things you can
press. Red only means escalation, overdue or an error. Amber only means a warning or a change.

**The Dot-Plus-Word Rule.** A status is always a dot and a word, never colour alone. A filled dot
means settled; a hollow dot means still moving.

## Typography

**Body Font:** Hanken Grotesk, weights 400 to 700 (fallback system-ui)
**Identifier Font:** IBM Plex Mono, weights 500 and 600 (fallback ui-monospace)

**Character:** a plain, sturdy grotesk for reading, plus a mono that makes every identifier look
like it was typed onto the form. Both are self-hosted with `@fontsource` so the demo works offline.

### Hierarchy
- **Headline** (700, 26px, -0.02em): page titles.
- **Case Number** (Plex Mono 600, 26px): the case number in the clearing band.
- **Title** (700, 20px): login and status-screen headings, and the agent's recommendation.
- **Body** (400, 14px, 1.45 line height): everything else, tables included. Report text stops
  at 65ch and STR text at 70ch.
- **Label** (600, 12px, `mute`): section labels and table headers.
- **Identifier** (Plex Mono 500, 13px): case numbers (`FL-0909-0142`), pseudonyms (`ACC-7F3A`),
  tool names and clause ids.

### Named Rules
**The Mono-Means-Identifier Rule.** Plex Mono is only for identifiers, never for headings or emphasis.

**The Tabular Rule.** Every number uses `font-variant-numeric: tabular-nums`, so columns line up.

## Layout

- **Shell:** a 224px ink-blue rail on the left holds the brand, the pages with counts, the
  signed-in user and role, and the theme switch. Content sits on the right, padded 24px top
  and 32px sides, with 16px gaps.
- **Case view:** the clearing band on top. Below it, the report on the left (minimum 360px,
  34% wide) and the evidence tabs on the right. A sticky decision bar sits at the foot.
- **Spacing:** steps of 4, 8, 12, 16, 24 and 32px.
- **Tables:** 48px rows. Columns never move or resize when data updates; only the values change.
  Clicking a queue row opens the case. Reading never happens in a modal.
- **Card grids:** holds and evaluation meters use `auto-fill` grids with 320px and 280px minimum
  card widths.

## Elevation & Depth

FraudLens is flat. Depth comes from tone (cheque tint, then paper, then sunk) and from 1px rules.
The only `box-shadow` is the 1px blue focus ring on inputs. Pressing a button or chip nudges it
1px down; the admin switch slides in 120ms with ease-out. Nothing else moves.

### Named Rules
**The One-Pixel Rule.** Nothing stands out more than a 1px border would. No drop shadows, glows or
glass.

## Shapes

Rounded rectangles, but not soft: 8px on controls and small boxes, 12px on cards and table
containers, 6px on rail items, 4px on rule pills. The only full circles are status dots and
confidence pills.

**Security print** (`--guilloche`, a 1px repeating teal stripe) is the system's one ornament. It
appears under a person's initials in the file notes, along the top edge of a signed-off STR, and
under the brand word.

**The Signature Rule.** Security print marks only something a person has signed. It is never
decoration.

## Components

### Buttons
Square-shouldered and plain.
- **Shape:** 8px corners, 10px by 16px padding, 600 weight at 14px.
- **Primary:** Clearing Blue fill, white text. On hover it brightens slightly.
- **Secondary:** paper fill, 1px rule border, ink text. On hover the border darkens to mute.
- **States:** pressing nudges it 1px down. Focus shows a 2px blue outline with a 2px offset.
  Disabled is 60% opacity. Compact buttons in cards and banners use 6–7px by 12px padding.
- Every button has a text label. Icon-only buttons are not allowed.

### Chips
A row of filter toggles.
- **Style:** paper fill, 1px rule border, 8px corners, 500 weight at 13px in mute.
- **Pressed** (`aria-pressed`): teal tint with a teal border and ink text.

### Cards / Containers
- **Corner Style:** 12px.
- **Background:** paper on the cheque-tint ground.
- **Border:** 1px rule. No shadow.
- **Internal Padding:** 12–16px for hold cards and meters, 14px by 20px for the demo clock.

### Inputs / Fields
- **Style:** paper fill, 1px rule border, 8px corners, 10px by 12px padding, 14px text.
- **Focus:** the border turns blue and a 1px blue ring is added.
- **Error:** a red-tint box with red text under the form.

### Navigation
- **Rail:** links in rail-ink at 500 weight, 9px by 8px padding, 6px corners. Hover turns the text
  white. The current page gets the rail-on fill.
- **Tabs:** text tabs in mute at 600 weight. The selected tab turns ink and gets a 2px teal
  underline. Counts sit beside the label in 12px mute.

### Clearing Band
The header of every case and STR. A teal band with the case number in Plex Mono on top, then a
rule, then a grid of fixed fields: case number, account, amount, as-of, score, rules and status,
always in that order. Labels are 12px teal-mute and values are 14px white at 600 weight.

### Status
An 8px dot followed by a word. A hollow dot means still moving (new, investigating, STR draft); a
filled dot means settled (report ready, signed off). Failed investigations are red text and a red dot.

### File Notes
The case history, kept as a ruled list. A 76px left column holds the date and the author: a
person's initials (with security print under them), or "Agent" or "System".

### Tool Trace
A fixed-layout table of the agent's tool calls. Each row's 6px bar is as long as the call took.
Slow or fallback rows turn amber.

### Decision Bar
Sticky at the foot of the case view, on paper with a 1px rule above. It always shows "The agent
recommends. You decide." next to the actions.

## Do's and Don'ts

### Do:
- **Do** change colours only in `frontend/src/styles/tokens.css`, and define every token for both
  light and dark.
- **Do** show a status as a dot plus a word.
- **Do** keep table columns fixed so only values change when data updates.
- **Do** put the agent's recommendation on every decision screen, in view, with "The agent
  recommends. You decide."
- **Do** use Plex Mono for identifiers and tabular figures for numbers.

### Don't:
- **Don't** use gradients, glass, glow, or any shadow heavier than a 1px border.
- **Don't** show a status by colour alone, or use a button that is only an icon.
- **Don't** put blue on anything that can't be pressed, or red and amber on anything that isn't
  a state.
- **Don't** use security print as decoration.
- **Don't** hide the agent's recommendation behind a click, or put reading content in a modal.
