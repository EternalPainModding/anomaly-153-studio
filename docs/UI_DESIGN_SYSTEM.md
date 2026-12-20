# UI Design System — Anomaly Studio

Modulares, adaptives UI-System in Schwarz/Gelb (wie GitHub-Page und
`frontend/assets/anomaly_studio_banner_yellow_black.png`).
Datei: `frontend/studio_design_system.css`, als letztes Stylesheet
geladen. Nur Präsentation/Layout — keine Funktions- oder API-Änderung,
Tab-Ansicht bleibt.

## Schichten

1. **Tokens** (`:root`, Präfix `--ds-`): Farben, Abstände
   (`--ds-space-1..4`), Radien, Schatten, Typografie, Control-Höhe,
   Panel-Breiten (`--ds-sidebar-w`, `--ds-inspector-w` inkl. Min/Max),
   Toolbar-/Konsolen-Höhen. Legacy-Variablen (`--accent`, `--bg-panel`
   usw.) zeigen auf dieselben Tokens.
2. **App-Shell**: `body` als Flex-Spalte mit `100dvh`, Header fix,
   `.workspace` füllt den Rest (`min-height:0`), kein horizontales
   Scrollen im Hauptlayout.
3. **Layout-Primitive**: `.sidebar`, `.sidebar-right` (Breite per Token,
   Min/Max, `resize:horizontal`, Inhalt scrollt innen),
   `.viewport-container` (füllt Restplatz, Canvas flexibel),
   `.panel-header`, `.list-scroll`, `.inspector-body`.
4. **Komponenten**: `.btn` / `.btn.primary`, `.nav-tabs` / `.nav-btn`,
   `.badge`, `.stat-card`, Inputs/Selects/Textareas, `.list-item`,
   `.field-group`, `.xyz-row`, `.viewport-toolbar`, `.bp-node`/`.bp-pin`,
   Dialoge (`[id$="Modal"] > div` passt in den Viewport und scrollt
   innen), Konsole (`#studioConsolePanel`, höhenbegrenzt).
5. **Breakpoints** (siehe unten).

## Breakpoints (4K bis 720p)

| Bereich | Verhalten |
|---|---|
| ≥ 2560 px (QHD/4K 3840×2160) | Größere Schrift/Controls, Sidebars 400/460 px, mehr Abstand — UI wirkt nicht verloren |
| 1920–2559 px | Leicht größere Panels (330/380 px) |
| 1440–1919 px | Standard (310/350 px) |
| ≤ 1439 px | Kompakt (270/310 px), Badge ausgeblendet, Toolbar niedriger |
| ≤ 1024 px (720p-Klasse, 1280×720) | Panels 215/240 px, Tabs in eigener scrollbarer Zeile, Header kompakt, Konsole ≤ 30dvh, HUD aus, Toolbars umbrechen + scrollen |
| ≤ 760 px (Split-Screen/schmal) | Panels stapeln über der Arbeitsfläche (max. 30dvh, volle Breite), Viewport mind. 52dvh, Workspace scrollt vertikal |

Verifiziert per Playwright-Headless bei 3840×2160, 2560×1440,
1920×1080, 1600×900, 1280×720 und 640×800, alle Tabs,
Screenshots unter `~/workspace/your_files/ui-modular-2026-12-20/`.

## Erweiterungsregeln

- Neue Tabs/Panels als `.workspace` mit `.sidebar`,
  `.viewport-container`, `.sidebar-right` bauen — Sizing, Scrollen
  und Breakpoints kommen automatisch mit.
- Farben/Abstände nur über `--ds-*`-Tokens, keine neuen Inline-Farben.
- Primäraktion = `.btn.primary` (Gelb), alles andere neutral.
- Dialoge mit `…Modal`-ID bekommen Viewport-Fit und Innen-Scroll
  automatisch.
- Lange Inhalte scrollen im Panel, nie das Layout sprengen
  (`min-width:0`, `overflow-x:hidden` beachten).

## Redesign 20.12.2026 (ruhiger Editor)

Neue Schicht `frontend/studio_redesign.css` + `frontend/studio_redesign.js`
(als letzte geladen, per Entfernen der zwei Zeilen in `index.html`
rückrollbar). Graphit-Flächen, Gelb nur für aktive Auswahl, Fokus und
Primäraktion. Einzeilige Kopfzeile mit Text-Tabs und gelber Unterlinie,
gruppierte 3D-Toolbar (View/Tools/Snap/Camera/Play/More), Inspector in
einklappbaren Abschnitten (Selection/Placement/Transform & Details/
History/Landscape), Konsole standardmäßig als schlanke Statusleiste
eingeklappt. Die JS-Schicht verschiebt nur bestehende Knoten, keine IDs,
Handler oder APIs ändern sich. Plan und Quellen:
`~/workspace/your_files/ui-layout-plan-2026-12-20.md`.
