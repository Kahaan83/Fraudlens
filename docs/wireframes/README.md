# Wireframes

Static HTML mocks with PNG screenshots (1440 px wide), copied from `.impeccable/mocks/` (15 Dec 2026).
Open the `.html` files in a browser; the PNGs are the same screens.

## Chosen: Clearing Cheque (`screens/`)
The look in [DESIGN.md](../../DESIGN.md).
- [queue.html](screens/queue.html) / [queue.png](screens/queue.png): alert queue with the case preview on the right
- [case.html](screens/case.html) / [case.png](screens/case.png): case view with the report, evidence and decision bar
- `cheque.css`: shared styles for both

## Other options we made (`other-options/`)
Directions that were shown on the alert queue and not chosen. Each file is standalone.

| Option | Round | Idea | Files |
| --- | --- | --- | --- |
| Platform Board | 1 | Indian Railways departure boards, dark default | [html](other-options/platform-board.html), [png](other-options/platform-board.png) |
| Noting Sheet | 1 | Bank case file: buff cover, ruled noting sheet | [html](other-options/noting-sheet.html), [png](other-options/noting-sheet.png) |
| Audit Working Papers | 2 | A chartered accountant's ruled sheets with tick marks | [html](other-options/audit-working-papers.html), [png](other-options/audit-working-papers.png) |
| Category standard | 2 | The plain analyst-tool baseline | [html](other-options/category-standard.html), [png](other-options/category-standard.png) |

The Noting Sheet idea survives in the chosen look: the case history is a list of dated entries with initials.

## Pages in the built site (no wireframe yet)
Login, STR queue and detail, Mule holds, Evaluation, Admin. Routes: `frontend/src/App.tsx`;
page list: design spec section 5.10 in [architecture/](../architecture/README.md).
