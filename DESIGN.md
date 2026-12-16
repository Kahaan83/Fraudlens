# FraudLens design: Clearing Cheque

The look for every FraudLens screen (P8 onward). Chosen 15 Dec 2026 by Kahaan from three
directions. `PRODUCT.md` says who uses the screens and why; this file says how they look.
The tokens live in `frontend/src/styles/tokens.css`. Change them there, not in components.

## The idea

Indian bank paper, made into a working screen. The CTS-2010 cheque gives the palette (pale
security tint, blue-black ink) and one structure: fixed fields that always sit in the same
place, like the MICR band along a cheque's bottom edge. From the case-file noting sheet comes
one more: the case history is a list of dated entries with the author's initials, so the
four-eyes rule shows as two different sets of initials.

## Colour

Light is the default; dark is a full variant, switched by `data-theme` on `<html>` and stored
in `localStorage`.

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--bg` | `#eef2ec` | `#0f1626` | Page ground (cheque tint) |
| `--paper` | `#fbfcf9` | `#152036` | Cards, tables, panels |
| `--sunk` | `#e4eae2` | `#1b2842` | Inset fact boxes |
| `--ink` | `#15233b` | `#e6ebf2` | Text |
| `--mute` | `#566275` | `#9aa7bb` | Labels, secondary text |
| `--line` | `#d5ddd3` | `#26334d` | Borders |
| `--rail` | `#15233b` | `#0a101d` | Left navigation rail |
| `--teal` | `#0f6e6a` | `#0d4f4c` | The clearing band (case header) |
| `--teal-mark` | `#2a9d96` | `#3fa59f` | Status dots (report ready, STR draft); `--teal` is too dark on dark paper |
| `--blue` | `#1c3faa` | `#7b98ff` | The one action colour: buttons, links, focus |
| `--red` | `#b42318` | `#f07068` | Escalate, overdue, errors |
| `--amber` | `#9a5a00` | `#e0a24a` | Mismatch, slow, fallback, "changed" |

Rules:
- Colour carries state, never decoration. Blue only on things you can press. Red only for
  escalation, overdue and errors. Amber only for warnings and changes.
- Status is a dot plus a word, never colour alone.

## Type

- **Hanken Grotesk** (400–700) for everything. Numbers use `font-variant-numeric: tabular-nums`.
- **IBM Plex Mono** (500–600) only for identifiers: case numbers (`FL-0909-0142`), pseudonyms
  (`ACC-7F3A`), tool names, clause ids.
- Fonts are self-hosted with `@fontsource` so the demo works offline.
- Page title 26px/700; section label 12px/600 in `--mute`; body 14px; tables 14px.

## Structure

- **Shell:** a 224px ink-blue rail on the left (brand, pages with counts, the signed-in user
  and role, the theme switch), content on the right.
- **Tables:** columns never move or resize when data updates; only values change. A focused
  queue row expands in place to show its key facts. No modals for reading.
- **Clearing band:** a case's header is a teal band of fixed fields (case no., account,
  amount, as-of, score, rules, status), always in the same order.
- **File notes:** the case history is a ruled list of dated entries with an author column
  (initials for people, "Agent" or "System" otherwise).
- **Security print:** the fine guilloche stripe (`--guilloche`) marks only things a person
  has signed: an initialled note, a signed-off STR. Never use it as decoration.
- **Tool trace:** each step's bar is as long as the call took; slow or fallback calls are amber.

## Never

- Gradients, glass, glow, drop shadows heavier than a 1px border.
- Colour-only status, icon-only buttons without a label.
- Hiding the agent's recommendation behind a click: "the agent recommends, you decide" is on
  every decision screen.
