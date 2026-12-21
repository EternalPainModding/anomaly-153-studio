# UI Design System — Anomaly Studio

Modulares, adaptives UI-System in Nils’ Zone-Palette
Graphit/Beton/Oliv/Petrol/Amber (20.12.2026).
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
- Primäraktion = `.btn.primary` (Amber), Auswahl/Aktiv = Oliv,
  Technik/Info/Links = Petrol, Flächen = Graphit, Ränder = Beton.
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


## Zone-Palette (Nils, 20.12.2026)

| Farbe | Hex | Rolle |
|---|---|---|
| Graphit | `#292D30` | Dunkle Grundfarbe, große Flächen, App-Shell |
| Beton | `#777873` | Betonoptik, Ränder, industrielle Elemente |
| Oliv | `#51583B` | Militärischer Zone-/Stalker-Charakter, Auswahl und aktive Werkzeuge |
| Petrol | `#174B50` | Technische Akzente, Info, Links, Blueprint-Pins |
| Amber | `#C58A3A` | Warmes Licht, Warnanzeigen, Primäraktion und Fokus |

Abstufungen sind aus diesen Ankern abgeleitet: Graphit-Töne für
Panels/Erhöhungen, warme Beton-Töne für Text, helles Oliv/Petrol/Amber
für Text auf dunklen Flächen. Kontraste: Haupttext `#E9E7DE` auf
Graphit 11,1:1, Sekundärtext `#BDBCB2` 7,0:1, Kleinsttext `#A3A49B`
5,0:1, Amber auf Graphit 4,7:1, helles Oliv/Petrol über 5,9:1 —
WCAG AA für Text. Beton selbst ist Fläche/Rand, nicht Kleinsttext.
Kein grelles Gelb und kein Blau/Grün/Türkis außerhalb der Palette;
3D-Gizmo-Achsen behalten ihre funktionalen RGB-Farben.

## Quest-Toolbar-Gruppen + Polish (20.12.2026)

Die Quest-/Story-Toolbar folgt jetzt demselben Muster wie die
3D-Toolbar: beschriftete Gruppen **Nodes** (+ New Node / + Condition /
+ Action), **Check** (Validation, Pre-Flight), **Layout**
(Auto-Layout), **History** (Undo/Redo), **Export** (Export Quest als
Amber-Primäraktion) und **More**-Overflow für seltene Aktionen
(Grid Snap, Align to Grid, Export All Custom, Quest Logic Guide,
Item Cloner, Auto-Start, Reset Graph). Status-Badge in Petrol,
aktive/ausgewählte Zustände in Oliv, Fokus/Warnung/Primäraktion in
Amber. Gruppenlabels und Status-Badge blenden unter 2100 px aus,
damit die Leiste bei 1920×1080 eine ruhige Zeile bleibt; bei
1280×720 scrollt sie horizontal wie die 3D-Toolbar. Die
Redesign-Schicht verschiebt nur bestehende Knoten (inkl.
nachträglich injizierter Controls), keine IDs, Handler oder APIs
ändern sich; das Overflow-Menü schließt per Außenklick, Esc und
nach Auswahl. Dazu Polish: Sub-Tab-Aktivzustand in Oliv,
Leerzustände für Listen/Inspector, Disabled-/Pressed-Zustände,
konsistente Abstände. Verifiziert per Playwright (alle Tabs,
1920×1080 + 1280×720, 0 Page-Errors), Screenshots unter
`~/workspace/your_files/ui-polish-2026-12-20/`.

## Header-Overlap, Listen-Navigation, Ultrawide (20.12.2026)

Header ist explizites Grid mit Areas (`brand nav actions`), unter
1400 px zwei Zeilen (`brand actions` / `nav nav`), Nav scrollt
horizontal, Project-Button mit Ellipsis, Export bleibt Amber-
Primäraktion. Top-left-Icon entfernt (Nils: wirkt billig), Brand
ist reiner Text. Ultrawide: ab 21:10 Panels per clamp begrenzt
(Sidebar 320–430 px, Inspector 360–500 px), ab 3:1 (32:9)
340–460 / 380–520 px; Viewport nimmt den Rest.

Lange Listen navigieren statt flach scrollen: Level Spawns mit
Kategorie-Chips + Counts (Anomaly Zones, Logic/Restrictors, Items
& Props, Smart Terrains, Transitions, NPCs, Mutants, Other),
Gruppen standardmäßig eingeklappt, Suche klappt Treffer auf,
100 Zeilen pro Gruppe + Show-more. Levels gruppiert Base/Addon/
Unavailable, OGF/LTX nach Ordner (Basename + Pfad-Meta), Quests
nach Tasks/Conditions/Actions, Dialoge nach ID-Präfix, Tips und
Partikel (nach Kategorie) mit Cap + Show-more. Platzierte Objekte
hatten bereits Suche + Gruppenfilter + optgroup-Counts. Item-
Layout überall: Name Ellipsis (kein Mid-Word-Break), kompakte
Meta-Zeile, rechtsbündiger Index/Count, Oliv-Selected.
