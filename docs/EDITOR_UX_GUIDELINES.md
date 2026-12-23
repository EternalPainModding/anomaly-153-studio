# Anomaly Studio — Editor UX & Feature Coherence Guidelines

**Status:** Implementation contract for M3.2–M3.6 and M5.1.  
**Audience:** Autonomous coding agents and human reviewers.  
**Language:** English only for UI, docs, logs, and this file.  
**Visual tokens:** `docs/UI_DESIGN_SYSTEM.md` and `--ds-*` in `frontend/studio_design_system.css`.  
**Scope:** Vanilla S.T.A.L.K.E.R. Anomaly 1.5.3 Studio. No Zona. No v0.3 features (M6.*) during v0.2.

This document is the UX law. If a later patch conflicts with it, this file wins until Nils changes it.

---

## 1. Design Philosophy & Core Principles

Anomaly Studio is a **3D level and mod editor** for Anomaly 1.5.3. It is not a toolkit of tabs. The user authors a world, binds story to that world, then exports one playable mod.

Distilled from Blender HIG, Godot’s 3-pane editor, and Arma 3 Eden / Unreal placement, adapted to a web app and X-Ray data:

1. **One workspace, three panes.** Left = Outliner + palettes. Center = the work surface (3D viewport, quest graph, LTX text, OGF preview). Right = Inspector for the current selection or tool only.
2. **The viewport is the editor.** Select, move, rotate, ground-snap, duplicate, delete, undo. Numeric fields confirm; they are not the primary loop.
3. **One selection.** The same entity is selected in 3D, Outliner, Inspector, and (when bound) Quest Graph. One store owns it: `window.studioStore`.
4. **One primary action per context.** Amber = the action that commits the current job (Export, Save LTX, Place). Olive = active tool / selection. Petrol = technical info. Never two Amber primaries on the same bar.
5. **Progressive disclosure.** Daily tools stay on one slim bar. Rare tools go to Inspector sections, popovers, or More. Lab / 503 features stay hidden unless Settings enables experimental labs, and then they are honestly disabled.
6. **Non-overlapping regions.** Header, toolbar, viewport, side panes, status bar. No floating drawers covering the canvas except a modal or a pick-mode banner.
7. **Honest state.** Loading, empty, error, and “not in this build” are visible and specific. Never fake success. Never auto-select the first spawn just to fill the Inspector.
8. **English, short labels, discoverable shortcuts.** Button text is the verb. Shortcut lives in `title` and the Handbook, not as a paragraph over the viewport.
9. **Anomaly-specific, not generic DCC.** Ground is CFORM / `level.ai`. Identity is section + name + LVID/GVID. Scale on placed objects is editor-only. Logic zones are invisible until the Logic layer is on. Vanilla spawns and Studio placements are different data, shown as two Outliner roots, selected through one contract.

---

## 2. Global Workspace Architecture & Viewport Budget

### 2.1 App shell

```
[ Header: brand | workspace tabs | Project · Undo · Redo · Export · Settings ]
[ Workspace: Left pane | Center surface | Right Inspector ]
[ Status bar: last action · selection summary · snap · FPS · console toggle ]
```

- Header height: one row ≥1400 px; two rows (brand+actions / tabs) below 1400 px. Follow existing `studio_redesign.css` grid.
- Console is the **status bar** when collapsed (≈34 px). Expanded console is diagnostics, not a fourth pane.
- Default tab after load: **Story** (`quests`) unless `?tab=` is set. 3D World is one click away and is the placement surface.

### 2.2 Canonical tabs (v0.2)

| Order | Tab id | Label | Role |
|---|---|---|---|
| 1 | `quests` | Story | Quest / dialog / tips graphs |
| 2 | `map` | World | 3D placement and spawn edit |
| 3 | `ogf` | Assets | OGF/DDS preview + Place in World |
| 4 | `ltx` | Config | LTX/DLTX read/edit/validate |
| 5 | `pack` | Export | Unified pre-flight + `.db0` + MO2 `.zip` |
| 6 | `howto` | Handbook | Shortcuts and short how-to |

Lab (hidden unless Settings → experimental labs): Particles, SDK 0.7. They never appear in the default tab strip.

Remove Core/Lab/All segment switcher from the default header. One tab strip. Lab tabs appear only when enabled.

### 2.3 Three-pane layout (every editing tab)

| Pane | Token | Contents |
|---|---|---|
| Left | `--ds-sidebar-w` | Context outliner / file list / asset list |
| Center | remaining | Viewport or editor. **≥65% of workspace width** at ≥1280 px; **≥70%** at ≥1920 px |
| Right | `--ds-inspector-w` | Inspector for current selection. Empty state if nothing selected |

Panes resize within `--ds-sidebar-min/max` and `--ds-inspector-min/max`. Content scrolls inside the pane. The page does not scroll horizontally.

**World tab left pane (required structure):**

1. Level picker (compact; current level name always visible).
2. Outliner with two roots: **Level spawns** (read/edit vanilla `all.spawn` entities) and **Placed objects** (Studio project placements). Search + category chips apply to the focused root.
3. Place palette (collapsed by default): NPC, Mutant, Item, Stash, Smart Terrain, Anomaly, Quest box. Choosing a palette item enters Place mode.

**World tab right pane:** Inspector only. No second outliner. No Lua compiler. No array/delta grids unless the Multi-edit section is expanded.

### 2.4 Viewport budget

Workspace width = window minus nothing (full bleed under header).

| Viewport | Left | Right | Center target |
|---|---|---|---|
| 1280×720 | 215 px | 240 px | ≥65% (≥832 px) |
| 1920×1080 | 330 px | 380 px | ≥70% (≥1344 px) |
| 2560×1440 | 400 px | 460 px | ≥70% |
| 3840×2160 | 400–460 px | 460–520 px | remainder; type scales per design system |
| 21:9 (`min-aspect-ratio: 21/10`) | clamp 320–430 | clamp 360–500 | remainder |
| 32:9 (`min-aspect-ratio: 3/1`) | clamp 340–460 | clamp 380–520 | remainder |
| ≤760 px | stacked, max 30 dvh | stacked, max 30 dvh | viewport ≥52 dvh |

If a new control would drop the center below these floors, it does not go on the toolbar.

### 2.5 Tokens and CSS law

- Colors, spacing, radii, control height: `--ds-*` only. No new inline hex except 3D gizmo RGB axes.
- One layout stylesheet is authoritative for structure: `studio_design_system.css`. `studio_redesign.css` may restyle, not invent a second layout model.
- New UI uses `.workspace` + `.sidebar` + `.viewport-container` + `.sidebar-right`.
- Primary action: `.btn.primary` (Amber). Active tool: Olive. Do not paint Play Here as a second global primary; Play is a World-tab action.

---

## 3. Feature-to-Surface Matrix

Every feature has **one primary surface**. Other surfaces may link to it. Selection always goes through `studioStore`.

**Selection contract (mandatory):**

```text
studioStore.select(ids, { active, mode, kind })
kind ∈ { spawn, placed, static, questNode, dialogPhrase, ltxFile, ogfAsset, none }
```

World ids: `spawn:<level>:<index>` and `placed:<objectId>`. Quest ids: `quest:<nodeId>`.  
Selecting in any surface updates Outliner highlight, viewport ring/gizmo, and Inspector. Clearing selection shows the Inspector empty state.

There is **no separate 2D map** in v0.2. The World viewport is the map. If a 2D overview is added later, it is a view of the same selection, not a second editor.

| Feature | Primary surface | Secondary link | Shared state |
|---|---|---|---|
| Project open/switch | Header Project button → Project modal | Settings paths | `studioStore` project + `project_state_sync.js` |
| Level load / cancel | World left: Level list | Status bar progress | `currentLevel`, load token |
| Level geometry layers (terrain, buildings, water, trees, bushes, fake walls, wireframe, plain) | World toolbar **View** popover | Shortcut V | Layer flags; editor-only |
| AI nodes (view only) | View popover + shortcut Z | Status bar “AI view” | `chkAI` |
| Entity category visibility (NPCs, Mutants, Smart Terrains, Anomalies, Stashes, Waypoints/Patrols, Triggers/Logic, Campfires, Items) | World left Outliner chips **and** View popover (same flags) | — | One visibility map per level |
| Vanilla spawn select / edit | World viewport + Outliner Level spawns | Inspector | `kind: spawn` |
| Placed object select / edit | World viewport + Outliner Placed objects | Inspector | `kind: placed` |
| Place new object | World Place mode (R) + ghost | Place palette; OGF “Place in World” | `mode: place` + active preset |
| Move / Rotate / Scale gizmo | World toolbar Tools + W/E/S | Inspector XYZ | `mode` |
| Ground snap / normal align / AI-node snap | World toolbar Snap + G / N | Inspector Snap section | Snap flags |
| Multi-select, duplicate, delete, copy/paste | Viewport (Shift-drag, Ctrl+D/C/V, Del) | Inspector Multi-edit (collapsed) | `ids[]` |
| Groups hide/lock | Outliner group row | Inspector when group selected | `placedGroupState` |
| Undo / redo / history list | Header Undo/Redo; History in status overflow | Ctrl+Z / Ctrl+Y | `studioHistory` (one stack) |
| Save spawns / placements | Header or World status (dirty dot) | Ctrl+S | dirty flag |
| Camera fly / orbit / focus / home | Viewport mouse + F / Home | Bookmarks in View popover | Camera only |
| Ruler | World toolbar Tools overflow | Shortcut M | Ruler tool |
| Play Here | World toolbar Play | F5 | Play mode |
| Play in Engine | World toolbar Play overflow | — | Settings paths |
| Quest / campaign graph | Story tab center canvas | Handbook | `kind: questNode` |
| Dialog graph | Story tab, Dialogs sub-list | — | `kind: dialogPhrase` |
| Loadscreen tips | Story tab, Tips sub-list | — | tip id |
| Quest 3D target pick | Story Inspector **Pick in World** → World pick banner | Returns to Story with LVID/GVID | `quest3DPickState` + selection |
| Bind quest ↔ spawn/placed | World Inspector Binding (selection only) | Story Inspector shows bound world id | Binding table |
| Quest item cloner | Story More | — | Project items |
| Quest validation / typecheck | Story toolbar Check | Export tab pre-flight | Validation result |
| OGF/DDS preview | Assets tab | World Inspector “Open mesh” | `kind: ogfAsset` |
| Place inspected OGF | Assets Inspector **Place in World** | Switches to World Place mode with that mesh | preset mesh + section if known |
| LTX/DLTX edit | Config tab | Export pre-flight; Reference Index | `kind: ltxFile` |
| Pre-flight spawn/load + typecheck | Export tab | Header Export runs pre-flight first | Last check result |
| `.db0` build | Export tab primary | Header Export opens Export tab | Project |
| MO2 `.zip` | Export tab | Story “Export this quest” is a scoped shortcut to the same pipeline | Project |
| Settings / paths / labs | Header Settings | First-run modal | Settings API |
| Diagnostics console | Status bar | — | Console module |
| Handbook | Handbook tab + `?` | — | — |
| Traders / loot / NPC loadouts | **v0.3 M6.3** — Config + future Inspector. Do not add a new tab in v0.2 | LTX `trade_*.ltx` today | — |
| Smart terrain / waypoint **editor** | **v0.3 M6.2**. v0.2: view patrols, place smart_terrain via palette | Outliner Smart Terrains | — |
| Landscape sculpt / DEM | **Not in v0.2.** Hidden. No toolbar button | — | — |
| Particles / SDK07 | Lab only, honest 503 | — | — |

---

## 4. 3D Viewer & Direct Placement Interaction Spec

### 4.1 Viewport chrome budget

World center column, top to bottom:

1. **One toolbar row**, height ≤ `--ds-control-h` + 12 px. No wrap on ≥1280 px. Horizontal scroll only below 1280 px.
2. **Canvas** fills the rest.
3. **No HUD paragraph.** Optional 1-line hint in the status bar: `RMB+WASD fly · W move · R place · ? shortcuts`.
4. FPS may sit in the status bar, not over the canvas.
5. Pick-mode banner is allowed, top-center, one line + Cancel.

Toolbar groups, left to right, **max 6 groups**, **max 5 controls per group**:

| Group | Controls |
|---|---|
| View | Layers popover (geometry + entity categories + wireframe + plain + AI view) |
| Tools | Select/Move · Rotate · Scale · Place |
| Snap | Snap popover: grid step, CFORM ground, normal align, AI-node snap, axis lock, world/local |
| Camera | Focus · Home · Bookmarks popover |
| Play | Play Here · overflow Play in Engine |
| More | Ruler · shortcut sheet |

Forbidden on this bar: bookmark name text field, preset `<select>`, Lua buttons, Landscape, grass lab toggles, Save, Undo.

Active tool = Olive pressed state. Place mode shows the ghost; Esc returns to Move.

### 4.2 Camera

- LMB drag orbit (when not dragging a gizmo or object).
- Ctrl/Cmd+LMB pan. Wheel zoom.
- RMB hold + WASD/QE fly; Shift fast. While flying, W/E/S/Q do **not** change tools.
- F focus selection. Home level overview.
- Bookmarks: popover list + Save current + Delete. Persist in this browser.
- No required Top/Front/Side CAD presets in v0.2. Home + Focus + bookmarks are enough.

### 4.3 Selection and gizmo

- Click selects. Shift-click / Shift-drag marquee adds. Click empty ground clears.
- Selection ring + gizmo on the active object. Multi-select: gizmo on active; others ringed.
- Move: gizmo or LMB-drag on terrain (existing Eden drag).
- Rotate: yaw is the gameplay axis; full XYZ remains available.
- Scale: allowed in editor; Inspector shows “Scale is editor-only; engine spawn uses 1.”
- Locked groups refuse transform and show a status-bar error.
- Ground snap G uses CFORM; if AI-node snap is on, G uses nearest `level.ai` node within 10 m or errors honestly.
- N toggles normal align and snaps.
- Duplicate Ctrl+D, delete Del, copy/paste placed objects Ctrl+C/V.
- After gizmo drag, Outliner, Inspector XYZ, and ring stay in sync (M1.4 invariants remain).

### 4.4 Place mode

- R or palette enters Place. Ghost follows cursor on CFORM. Q/E rotate ghost 15°. Click places. Shift+click places and stays in Place.
- Preset comes from palette or Assets handoff, not a toolbar dropdown.
- Quest pick mode reuses Place/click, writes LVID/GVID back to the quest node, then returns to Story.

### 4.5 Undo / redo

- One stack for spawns, placements, static visuals, quest/dialog graph.
- Header Undo/Redo always visible. Inspector does not repeat them.
- Each completed gizmo drag = one step. Inspector field edits coalesce per field focus.

### 4.6 Keyboard (World tab, not in text fields)

| Key | Action |
|---|---|
| W / E / R | Move / Rotate / Place |
| S | Scale (not while flying) |
| G / N | Ground snap / Normal align |
| F / Home | Focus / Overview |
| V | Layers popover |
| Z | AI nodes view |
| M | Ruler |
| Del | Delete selection |
| Ctrl+Z / Ctrl+Y | Undo / Redo |
| Ctrl+D / C / V / A | Duplicate / Copy / Paste / Select all placed (filtered) |
| Ctrl+S | Save |
| Esc | Cancel place, pick, popover, play |
| ? | Handbook shortcuts |
| F5 | Play Here |

**Reserved, do not bind in v0.2:** Q as Director (Director features fold into Place + Outliner). L as Landscape.

### 4.7 Empty / loading / error

- No level: canvas message “Load a level from the left.” Inspector empty.
- Loading: status bar + Cancel load. Save disabled. Do not auto-select spawn 0.
- Load fail: error in status bar and left list. Previous level is not silently kept as if loaded.
- Nothing selected: Inspector title “No selection”; body one sentence. Transform fields hidden.
- Backend 503: control disabled, title states the missing feature. No fake mesh.

### 4.8 Visual hierarchy

- Graphite canvas `#202326`. Selection Olive ring. Gizmo RGB axes unchanged.
- Markers only when OGF is not loaded. Logic zones hidden until Logic category is on.
- Plain / wireframe are view modes, not export modes.

---

## 5. Progressive Disclosure & Control Hygiene

### 5.1 Always visible

- Header: tabs, Project, Undo, Redo, Export, Settings.
- World: level name, Outliner, one toolbar, Inspector for selection, status bar.
- Story: campaign/dialog/tip list, graph toolbar (Nodes, Check, Layout, History, Export, More), node Inspector.

### 5.2 Contextual Inspector (World)

Show only what the selection needs:

| Selection | Inspector sections (open) |
|---|---|
| None | Empty state |
| Spawn | Identity, Transform, LVID/GVID, Duplicate/Delete, Binding, Open mesh |
| Placed object | Identity, Transform, Group, Binding, Duplicate/Delete, Open mesh |
| Multi placed | Count, Group, Multi-edit (collapsed): delta move/rotate, align, distribute, array, hide/solo |
| Static building/terrain pick | Read-only pick card + deep details collapsed |
| Place mode, no selection | Active preset + snap summary |

Deep engine dump stays collapsed. History list lives in header overflow, not the Inspector.

### 5.3 Drawers and popovers

- Layers, Snap, Bookmarks, More: popovers, close on outside click and Esc.
- No absolute panels over the canvas (`#edenToolbarBar`, `#landscapeDrawer` must not return).
- Modals: Project, Settings, Export confirm, Reset graph. Fit viewport, scroll inside.

### 5.4 Caps

- Toolbar group: ≤5 controls.
- Inspector section: ≤8 visible controls before a nested collapse.
- Outliner: category chips + grouped lists + Show more (keep current 100-row cap).
- One Amber primary per bar.

### 5.5 Story toolbar

Keep the current grouped pattern: Nodes, Check, Layout, History, Export, More. Do not add 3D placement buttons here. World pick is an Inspector action on the selected quest node.

### 5.6 Export tab

One page: last pre-flight result, package name, target (exports / Anomaly mods / MO2 / both), **Run Pre-Flight**, **Export**. Header Export navigates here and focuses Pre-Flight. Quest “Export this quest” is allowed as a scoped shortcut; it must call the same backend path.

---

## 6. Hard Anti-Patterns (“Never Do This”)

1. Never add a control to `#tab-map .viewport-toolbar` without removing or relocating another so the bar stays one row.
2. Never put a second outliner, Lua compiler, or array tools in the default-open Inspector.
3. Never keep `selectedSpawnIndex` and `selectedStudioObjectId` as independent truths. Write through `studioStore.select`.
4. Never auto-select the first spawn on level load.
5. Never overlay shortcut novels, FPS, or tool drawers on the canvas.
6. Never inject UI from a new classic script that appends buttons after load. New chrome is declared in the owning module and placed by the layout.
7. Never add a sixth CSS file. Fix the cascade; do not override it again.
8. Never show Lab, Landscape, Particles, or SDK07 in the default World toolbar.
9. Never use German or mixed-language UI strings.
10. Never create a new tab for a feature that belongs in Inspector, Outliner, or Export.
11. Never duplicate Undo, Save, Export, or Pre-Flight on three surfaces with three code paths.
12. Never bind Q/L/S/E without checking fly-mode and Place-mode conflicts.
13. Never fake a working Landscape, navmesh edit, or particle compile.
14. Never start M6 trader/smart-terrain editors during M3–M5.
15. Never change X-Ray parsers to satisfy a layout change.
16. Never leave `#placePresetSelect` hidden in CSS while Place mode still reads it. Delete or replace with the palette.
17. Never treat vanilla spawns and Studio placements as the same list without labels.
18. Never open a PR that “moves nodes with a MutationObserver” as the architecture. Layout is structural HTML/CSS.

---

## 7. Roadmap Integration Checklist (M3.2–M3.6 & M5.1)

Add these as acceptance bullets under the matching `FEATURE_ROADMAP.md` items. An item is not `[x]` until every bullet is true in the live UI.

### M3.2 — World & Placement coherence

- [ ] World tab uses Left Outliner (Level spawns + Placed objects) / Center viewport / Right Inspector. Placed-object list is not in the Inspector.
- [ ] One selection contract via `studioStore`; viewport, Outliner, Inspector stay in sync for spawn and placed.
- [ ] Level load does not auto-select spawn 0; Inspector empty state is shown.
- [ ] Toolbar is one row: View, Tools, Snap, Camera, Play, More. Bookmarks, snap details, and ruler name fields are not inline.
- [ ] Entity category visibility (NPCs, Mutants, Smart Terrains, Anomalies, Stashes, Patrols, Logic/Triggers, Campfires, Items) toggles 3D markers/meshes, not only the list.
- [ ] Place palette + R ghost is the place loop; CFORM snap, G, N, AI-node snap still work.
- [ ] Multi-select, duplicate, delete, undo/redo, group hide/lock still work; multi-edit numeric tools are in a collapsed Inspector section.
- [ ] Quest pick round-trip: Story → World banner → place/capture LVID/GVID → Story, selection preserved.
- [ ] `#mapHud` shortcut paragraph removed; status bar carries the one-line hint.
- [ ] `studio-browser-check` green; gizmo drag / undo / G / N still pass existing tests.

### M3.3 — Assets + Place handoff

- [ ] Assets tab keeps 3-pane: list / preview / mesh Inspector.
- [ ] Inspector primary action **Place in World** switches to World Place mode with that `.ogf` (and section when known).
- [ ] World Inspector **Open mesh** still opens Assets on the selected visual.
- [ ] Missing texture/mesh shows an honest fallback, not a silent cube without explanation.

### M3.4 — LTX / DLTX

- [ ] Config is a default (non-Lab) tab with 3-pane: file list + overrides / editor / validation Inspector (syntax, typecheck, conflict).
- [ ] Save is the single Amber primary on that tab.
- [ ] Overrides feed the shared Reference Index used by Story and Export.

### M3.5 — Pre-flight & Export

- [ ] Export tab is the only full export surface. Header Export opens it.
- [ ] One Pre-Flight runs quests, dialogs, spawns, LTX/DLTX, assets; result stays on the Export tab and in the console.
- [ ] `.db0` and MO2 `.zip` are two targets of the same page, not competing headers.
- [ ] Story “Export this quest” uses the same pipeline with a scoped payload.

### M3.6 — Polish, Handbook, shortcuts, console

- [ ] Default tab strip matches §2.2. No Core/Lab/All switcher unless labs are enabled.
- [ ] UI English only, including Loadscreen Tips heading.
- [ ] Shortcuts match §4.6; Handbook lists only implemented keys.
- [ ] Console collapsed as status bar; expand for diagnostics.
- [ ] `docs/UI_DESIGN_SYSTEM.md` states English-only and the real CSS load order.
- [ ] Experimental labs remain honestly disabled when shown.

### M5.1 — Playwright responsive matrix

- [ ] Resolutions: 1280×720, 1920×1080, 2560×1440, 3840×2160, 2560×1080, 3440×1440, 5120×1440.
- [ ] At each size: no overlap, no clip, no horizontal page overflow, live non-zero WebGL canvas, 0 console/page/HTTP errors.
- [ ] At ≥1280: World center width ≥65% (≥70% at ≥1920). Toolbar one row. Inspector empty state reachable.
- [ ] Flows: project switch, level load, place, gizmo drag, undo/redo, G/N, quest pick round-trip, OGF place handoff, LTX save, pre-flight, export.
- [ ] Screenshots reviewed for toolbar wrap, Inspector wall-of-buttons, and canvas occlusion.

---

## Appendix A — Current files this spec governs

- Shell: `frontend/index.html`
- World: `frontend/modules/map_viewport.js`, `frontend/modules/placement_3d_workspace.js`, `frontend/modules/pro_toolbar.js`, `frontend/modules/box_select.js`, `frontend/modules/ruler_tool.js`, `frontend/modules/camera_bookmarks.js`, `frontend/studio_play_mode.js`
- Story: `frontend/modules/quest_graph_workspace.js`, `frontend/modules/quest_inspector.js`
- Assets / Config / Export: `frontend/modules/ogf_viewer_tab.js`, `frontend/modules/ltx_editor_tab.js`, `frontend/modules/db0_packer_tab.js`
- State: `frontend/modules/store.js`, `frontend/studio_history.js`, `frontend/modules/project_state_sync.js`
- Chrome still injecting World UI (must stop growing): `frontend/studio_pro_tabs.js`, `frontend/studio_v010_alpha.js`, `frontend/studio_segment_nav.js`, `frontend/studio_redesign.js`
- CSS: `frontend/studio_design_system.css`, `frontend/studio_redesign.css`, `frontend/studio_responsive.css`, `frontend/studio_cleanup.css`, `frontend/studio_index.css`

## Appendix B — Implementation order (do not skip)

1. Selection contract + stop auto-select spawn 0.  
2. Move Placed Outliner to the left; slim Inspector.  
3. Rebuild World toolbar to §4.1; remove canvas overlays.  
4. Unify tab strip and Export surface.  
5. Assets Place-in-World handoff.  
6. LTX Inspector validation.  
7. M5.1 matrix.

Do not restyle first. Structure first, then tokens.
