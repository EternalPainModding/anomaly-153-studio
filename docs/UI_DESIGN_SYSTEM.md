# UI Design System — Anomaly Studio

Modular, adaptive UI system in Nils' Zone Palette: Graphite/Concrete/Olive/Petrol/Amber (20 Dec 2026).
File: `frontend/studio_design_system.css`, loaded as the last stylesheet.
Presentation/layout only — no functionality or API changes; tab views remain.

## Layers

1. **Tokens** (`:root`, prefix `--ds-`): colors, spacing
   (`--ds-space-1..4`), radii, shadows, typography, control height,
   panel widths (`--ds-sidebar-w`, `--ds-inspector-w` incl. min/max),
   toolbar/console heights. Legacy variables (`--accent`, `--bg-panel`,
   etc.) point at the same tokens.
2. **App shell**: `body` as a flex column with `100dvh`, fixed header,
   `.workspace` fills the rest (`min-height:0`), no horizontal scrolling
   in the main layout.
3. **Layout primitives**: `.sidebar`, `.sidebar-right` (width per token,
   min/max, `resize:horizontal`, content scrolls inside),
   `.viewport-container` (fills remaining space, flexible canvas),
   `.panel-header`, `.list-scroll`, `.inspector-body`.
4. **Components**: `.btn` / `.btn.primary`, `.nav-tabs` / `.nav-btn`,
   `.badge`, `.stat-card`, inputs/selects/textareas, `.list-item`,
   `.field-group`, `.xyz-row`, `.viewport-toolbar`, `.bp-node`/`.bp-pin`,
   dialogs (`[id$="Modal"] > div` fit the viewport and scroll inside),
   console (`#studioConsolePanel`, height-capped).
5. **Breakpoints** (see below).

## Breakpoints (4K to 720p)

| Range | Behavior |
|---|---|
| ≥ 2560 px (QHD/4K 3840×2160) | Larger text/controls, sidebars 400/460 px, more spacing — UI does not feel lost |
| 1920–2559 px | Slightly larger panels (330/380 px) |
| 1440–1919 px | Standard (310/350 px) |
| ≤ 1439 px | Compact (270/310 px), badge hidden, toolbar lower |
| ≤ 1024 px (720p class, 1280×720) | Panels 215/240 px, tabs in their own scrollable row, compact header, console ≤ 30dvh, HUD off, toolbars wrap + scroll |
| ≤ 760 px (split-screen/narrow) | Panels stack above the work surface (max 30dvh, full width), viewport at least 52dvh, workspace scrolls vertically |

Verified with headless Playwright at 3840×2160, 2560×1440,
1920×1080, 1600×900, 1280×720 and 640×800, all tabs,
screenshots under `~/workspace/your_files/ui-modular-2026-12-20/`.

## Extension rules

- Build new tabs/panels as a `.workspace` with `.sidebar`,
  `.viewport-container`, `.sidebar-right` — sizing, scrolling and
  breakpoints come automatically.
- Colors/spacing only via `--ds-*` tokens; no new inline colors.
- Primary action = `.btn.primary` (Amber), selection/active = Olive,
  technical/info/links = Petrol, surfaces = Graphite, borders = Concrete.
- Dialogs with an `…Modal` ID get viewport-fit and inner scrolling
  automatically.
- Long content scrolls inside the panel, never breaks the layout
  (`min-width:0`, respect `overflow-x:hidden`).

## Redesign 20 Dec 2026 (calmer editor)

New layer `frontend/studio_redesign.css` + `frontend/studio_redesign.js`
(loaded last, reversible by removing the two lines in `index.html`).
Graphite surfaces, yellow only for active selection, focus and primary
action. Single-line header with text tabs and a yellow underline,
grouped 3D toolbar (View/Tools/Snap/Camera/Play/More), inspector in
collapsible sections (Selection/Placement/Transform & Details/
History/Landscape), console collapsed by default as a slim status bar.
The JS layer only moves existing nodes; no IDs, handlers or APIs change.
Plan and sources:
`~/workspace/your_files/ui-layout-plan-2026-12-20.md`.


## Zone Palette (Nils, 20 Dec 2026)

| Color | Hex | Role |
|---|---|---|
| Graphite | `#292D30` | Dark base color, large surfaces, app shell |
| Concrete | `#777873` | Concrete look, borders, industrial elements |
| Olive | `#51583B` | Military zone/stalker character, selection and active tools |
| Petrol | `#174B50` | Technical accents, info, links, blueprint pins |
| Amber | `#C58A3A` | Warm light, warnings, primary action and focus |

Shades are derived from these anchors: Graphite tints for
panels/elevations, warm Concrete tints for text, light Olive/Petrol/Amber
for text on dark surfaces. Contrast: main text `#E9E7DE` on Graphite
11.1:1, secondary text `#BDBCB2` 7.0:1, smallest text `#A3A49B` 5.0:1,
Amber on Graphite 4.7:1, light Olive/Petrol over 5.9:1 —
WCAG AA for text. Concrete itself is surface/border, not smallest text.
No glaring yellow and no blue/green/teal outside the palette;
3D gizmo axes keep their functional RGB colors.