# Getting Started — Anomaly Studio (English)

**S.T.A.L.K.E.R. Anomaly 1.5.3 Studio** is a local, build-step-free editor and RE toolkit for modding S.T.A.L.K.E.R. Anomaly 1.5.3 (64-bit Monolith Engine). It runs entirely on your machine through a Python backend (`backend/server.py`) and a browser frontend served from `frontend/`. No npm, no bundler, and no internet connection is required.

This guide describes existing behavior only. It does not describe features that are planned but not yet implemented.

## 1. Launch the studio

Run the backend server:

```bash
cd backend
python3 server.py
```

By default it listens on `http://127.0.0.1:8780`. You can change the port with `--port` or the `ANOMALY_STUDIO_PORT` environment variable.

Open that URL in a browser. The first page served is `frontend/index.html`, which is the single UI shell for all editor tabs. The backend also enforces loopback-only host access, origin checks, and a session token (`X-Studio-Token` or `Set-Cookie`) for API routes, so the studio only accepts local browser / native-app traffic.

## 2. UI shell and tabs

The header shows the app title **S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO** with the badge **Open-Source Map Editor & RE Toolkit**, plus the nav tabs:

| Tab | Label | Purpose (existing) |
|-----|-------|--------------------|
| `quests` | 1. Story, Dialog & Quest Builder | Create/edit quests and NPC dialogs in a visual node graph, edit conditions in the Inspector, pick 3D target coordinates from the map, run quest-graph validation, export quest mods. |
| `map` | 2. World | Browse levels, place and edit spawns, view AI nodes and logic zones, 3D viewport with gizmo tools, snap-to-ground, surface normal, AI-node snap, placed-object groups, undo/redo. |
| `ogf` | 3. 3D OGF Model Viewer | Browse `.ogf` meshes, toggle real `.DDS` textures / wireframe, inspect mesh/UV/bone details. |
| `ltx` | 4. LTX Config Editor | Browse LTX configs, edit project overrides, save LTX files, view validation conflicts and diffs. |
| `pack` | 5. .db0 Export & Spawn Check | Build and verify a `.db0` archive, run pre-flight checks, build a MO2-ready `.zip`. |
| `howto` | 6. Handbook & Shortcuts | In-app keyboard-shortcut overview and editor handbook. |
| `particles` | 7. Particle Editor | Particle preview (2D approximation, local only — not a `particles.xr` editor; nothing is written to the game). |
| `sdk07` | 8. Shaders, PPE & Engine Assets | Read-only preview of engine-asset indexes. The Validator sub-tab reports unavailability honestly (backend 503) instead of faking results. |

Only **English (EN)** is available as the UI language; the language switcher shows `EN` only. Game-data parsing (cp1251/Cyrillic `.xml`/`.ltx` for vanilla Anomaly 1.5.3) is unchanged — only Studio UI strings are English.

## 3. Addon / game profile

The header contains **Target Game Profile**, pre-filled with **S.T.A.L.K.E.R. Anomaly 1.5.3 (34 Levels)**. The backend reads mounted `.db0` archives and the configured Anomaly / MO2 installation on demand; it does not require an unpacked `gamedata/` folder to start.

## 4. Tab 1 — Story, Dialog & Quest Builder (existing behavior)

The quest/dialog editor lives in the shared editor shell served by `backend/server.py`. Its frontend code lives in plain ES modules under `frontend/modules/` (`quest_graph_workspace.js`, `quest_graph_state.js`, `quest_graph_overview.js`, `quest_graph_sidebar.js`, `quest_graph_persistence.js`, `quest_graph_validation.js`, `quest_graph_wire.js`, `quest_graph_render.js`, `quest_graph_inspector.js`, `quest_graph_events.js`, `quest_graph_bind.js`).

Graph canvas behavior:
- Nodes, conditions, and actions (New Node / + Condition / + Action groups in the Quest toolbar).
- Custom and resettable graphs.
- Graph validation with the quest-graph gate: duplicate ids, missing ids, self-loops, orphan nodes (warn vs info), no-entry softlock, condlist syntax errors, dangling edges, missing bound references, and give_task playthrough gating.
- 3D Map Target Picker integration: pick a level, position, GVID / LVID from the World tab and send it back to the story/dialog editor.
- Story / Campaign Presets.

Quest-Item-Cloner: item cloning goes through `quest_item_cloner_service`. It validates input, scopes items per project, and validates the gamedata target before bundling. If the service module is absent, the clone route returns an honest 503 instead of fabricating a result.

Export: quest export is served by `/api/quests/export_mod` via `backend/routes/quest_dialog.py`, delegated from `server.py`. On success it returns HTTP 200 with a `download_url`; on failure it returns the service's `http_status` or 400.

## 5. Tab 2 — World / 3D Map & Spawn Editor (existing behavior)

Left sidebar:
- **Levels** — searchable list of the mounted Anomaly levels. The current level badge shows the active level (default `l01_escape`).
- **Level Spawns** — searchable list of spawns on the active level, filterable by spawn / section / `.ogf`.
- **Placed Objects** — list of objects you have placed in this session.
- **Marker Categories** — toggle 3D markers/meshes per entity category (Transitions, Smart Terrains, Anomaly Zones, Logic / Restrictors, NPCs, Mutants, Items & Props, Props & Objects, Other).
- **Place Palette** — pick a preset (Quest Box, Stalker, Boar, Medkit, Stash, Anomaly, Smart Terrain) and click terrain to place it.

Viewport toolbar groups (top of the 3D view):
- **View / Layers** — Terrain & Roads, Buildings & Props, Water, Trees, Bushes, Fake-Walls, AI nodes (view only), Spawns, Clickable Logic Zones, 3D Spawn-OGFs, Patrol Paths, Wireframe (Alt+W), Plain (no textures).
- **Tools** — Move (W), Rotate (E), Scale (S), Add / Place (R).
- **Snap** — grid step (Off / 0.5 m / 1.0 m / 15°), Ground (G), Normal-Snap (N), AI-Node Snap (G), axis lock (XYZ / ZX / X / Y / Z), gizmo space (World / Local).
- **Camera** — Focus (F), Reset (Home), Bookmarks.
- **More** — Ruler (M) and Shortcuts (?).

Right sidebar — **Level & Spawn Inspector**:
- Auto-Save checkbox, Undo / Redo (Ctrl+Z / Ctrl+Y, up to 200 steps), Save.
- History panel (click an entry to undo/redo up to it).
- Active Level and level metadata.
- Universal Pick card — click an object in the viewport to see its type and coordinates.
- Inspector edit fields (shown when an object is selected): Entity Name, LTX Section Name, 3D Visual (.ogf) with an **Open mesh** button, Position (X/Y/Z), Rotation (X/Y/Z in degrees), GVID / LVID, Duplicate Spawn Here, Delete / Del.
- Empty state — **No selection** with a hint to click an object in the viewport.

## 6. Tab 3 — 3D OGF Model Viewer

- Searchable OGF model list, real `.DDS` textures toggle, wireframe toggle, 3D viewport, and an **OGF Mesh, UV & Bone Details** inspector on the right.

## 7. Tab 4 — LTX Config Editor

- Searchable LTX config list and a **Project Overrides** list with Refresh.
- Editor showing the current LTX path, **Save LTX File**, a validation panel (conflict warnings shown before save; save is blocked on plain-duplicate-section conflicts), and a diff panel.

## 8. Tab 5 — .db0 Export & Spawn Check

- Direct `.db0` Mod Archive Builder & TOC Verifier: Mod Package Name, Output `.db0` Archive Name, Deployment Target (Studio exports only / deploy to Anomaly `/mods/` / deploy to MO2 `/mods/<ModName>/db/` / both), MO2 Archive Version, Author.
- Buttons: **Build & Verify .db0 Archive Now**, **Run Pre-Flight Spawn & Load Check**, **Run Unified Pre-Flight Check**, **Build MO2-ready .zip (Pre-flight gated)**.
- Result log and Mounted `.db0` VFS & Game Profile Status.

## 9. Shortcuts (existing bindings)

| Shortcut | Action |
|----------|--------|
| W / 1 | Move / Select mode |
| E / 2 | Rotate mode |
| R / 3 | Place / Add mode |
| S / 4 | Scale mode |
| F | Focus selection in viewport |
| Home | Reset camera |
| G | Ground-snap selected object |
| N | Normal-align toggle |
| M | 3D Ruler |
| ? | Shortcuts handbook |
| Ctrl+Z / Ctrl+Y | Undo / Redo |
| Del / Backspace | Delete selected spawn |

There is no **Play Here** (F5) or **Play in Engine** button in the Studio UI. Engine launching is not a Studio tab feature.

## 10. What is NOT in this build

- Building / editing the level navmesh (xrAI) is view-only: AI nodes can be shown in the viewport, but the navmesh itself is not built or edited here. The studio is an editor and packager for Anomaly 1.5.3; it does not launch or modify the game engine itself.
- Panels without a working backend (particle/shader/landscape static-prop/navmesh builders) are disabled or marked preview-only and say so instead of faking results.
- The live engine smoke test (`cli/live_engine_smoke_test.py`) is a standalone harness, not part of the Studio UI. On 25 Dec 2026 it passed: exit code 0, a 17-second silent run on vanilla Anomaly 1.5.3 via Proton 10-28, all 4 Lua assertions true, and the vanilla SHA-256 manifest unchanged.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.

## 11. Safety notes

- The studio never writes into its own source tree or into `projects/`, `exports/`, `addons_input/`, or `.studio_cache/` except through the configured export/pack flow you trigger.
- Exports build in a temporary staging tree and only commit after the pre-flight / validation gate passes. A blocked export leaves existing archives byte-identical and produces no new archive.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.
