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
| `ogf` | 3. 3D Asset & OGF Viewer | Browse `.ogf` meshes, toggle real `.DDS` textures / wireframe, inspect mesh/UV/bone details. |
| `ltx` | 4. LTX Config Editor | Browse LTX configs, edit project overrides, save LTX files, view validation conflicts and diffs. |
| `pack` | 5. .db0 Export & Spawn Check | Build and verify a `.db0` archive, run pre-flight checks, build a MO2-ready `.zip`. |
| `howto` | 6. Handbook & Shortcuts | In-app keyboard-shortcut overview and editor handbook. |

The default header shows these **six** tabs. Optional **Experimental Labs** tabs — **7. Particle Editor** and **8. Shaders, PPE & Engine Assets** — appear only when you enable *Show experimental / unavailable lab controls* in **Paths & Settings** (off by default). They are preview/local-only (unbacked panels are honest 503 stubs) and are not part of the default workflow.

Only **English (EN)** is available as the UI language; the language switcher shows `EN` only. Game-data parsing (cp1251/Cyrillic `.xml`/`.ltx` for vanilla Anomaly 1.5.3) is unchanged — only Studio UI strings are English.

### 2.1 Studio Console & Diagnostic Log

A fixed **Console Log** panel is docked at the bottom of every tab. It shows the live Studio log stream with a count badge, filter buttons **All / Info / Warn / Error / Spawn Check**, and **Clear**, **Copy** and a collapse toggle. The **Hot-Reload VFS** button re-reads the mounted `.db0` VFS and project state on demand.

Below the log is an `SDK>` command bar. Interactive command execution is **disabled by default**: the panel then reports "Command execution: read-only (server QA disabled)." and the input stays locked until the Studio server is started with `ANOMALY_STUDIO_QA=1`. With QA mode on, commands such as `quest.validate`, `quest.complete <id>`, `quest.reset <id>`, `quest.abandon <id>`, `vfs.reload`, `project.list`, `project.info`, `project.lua` and `help` can be executed. Log reading, filtering, copy, clear and **Hot-Reload VFS** stay available in every session.

## 3. Addon / game profile and project

### 3.1 Addon / game profile

The header contains **Target Game Profile**, pre-filled with **S.T.A.L.K.E.R. Anomaly 1.5.3 (34 Levels)**. The backend reads mounted `.db0` archives and the configured Anomaly / MO2 installation on demand; it does not require an unpacked `gamedata/` folder to start.

### 3.2 Project Workspace Manager — create, switch, import and load

Open the header **Project** button (it shows `Project: <id>` once the active project is known; the tooltip is "Godot-Style Project Manager (project.anomaly) & In-Game Lua Spawn Script Generator"). Each isolated workspace lives in `projects/<id>/`, and its manifest is `projects/<id>/project.anomaly`.

1. **Inspect the active project.** The left pane shows the active manifest — Project ID, Title, Version, Output .db0 and Mod Description — plus the available-projects list with counts (3D Objects, Quests, Snapshots) and an `ACTIVE` badge.
2. **Load an existing project.** Find it in Available Projects and click **Switch**. The studio persists the pre-switch autosave, resets the in-memory state, loads that project's `autosave/state_latest.json`, invalidates project-scoped caches and regenerates the in-game Lua spawn script. The header badge and the project-aware editors then show the switched project. A missing id returns `PROJECT_NOT_FOUND`; a corrupt autosave is backed up before defaults are loaded and reported as a warning.
3. **Create a new project.** In **Create New Isolated Mod Project**, enter a unique `project_id` (for example `cordon_story`; only letters, digits, `_` and `-` are accepted, max 64 chars), a Mod Title, and optionally a Version and Description. Click **+ Create**. The studio creates `projects/<id>/project.anomaly` plus the initial autosave and switches to it. It never overwrites an existing project (`PROJECT_EXISTS`), rejects case-insensitive id collisions (`PROJECT_ID_COLLISION`), and rejects ids that would be sanitized or truncated (`INVALID_PROJECT_ID`).
4. **Edit the manifest.** Change Title / Version / Output .db0 / Mod Description, then click **Save project.anomaly & Generate Lua**. This saves the manifest, persists the autosave, regenerates the Lua spawn script and (via **Save Snapshot**) writes a snapshot when requested. Only the active project can be saved; switch to it first (`PROJECT_NOT_ACTIVE` otherwise).
5. **Load an existing mod.** Open **Paths & Settings** and go to **Import Mod from Mod Organizer 2 (MO2) or Addons Input Folder**. Pick a mod from the list (folder, `.zip` or `.db0`), keep **Create as new Studio project** checked for a new workspace or uncheck it to import into the current project, and click **Import Selected Mod**. The importer validates the format before creating anything, stages files, backs up overwritten files and commits them into the project's `gamedata/`. It never switches the active project, so after an import open the Project Workspace Manager and **Switch** to the new project (or back to the current one).
6. **Quick export.** The project manager also has **Build & Export .db0** for the active project. The full pre-flight-gated export workflow, including the MO2-ready `.zip`, is in `pre_flight_and_export.md`.

### 3.3 Paths & Settings — first-launch setup

Open the header **Paths & Settings** button. The modal ("Workspace Paths, Input/Output Folders & MO2 Mod Importer") is where you point the studio at your game and mod folders; a **First-Launch Setup Wizard** banner appears until the Anomaly path validates.

1. **S.T.A.L.K.E.R. Anomaly 1.5.3 Installation Path (Required).** Pick the folder containing `db/*.db0`; the status line turns green ("Valid (N packed .db0 archives detected)") once the installation is detected. Every path field has **Browse (OS)** and **Navigator** buttons.
2. **Mod Organizer 2 (MO2) Path (Optional).** Needed for the MO2 mod import and for direct `.db0` deployment targets (see `pre_flight_and_export.md`).
3. **Addons / Mods Input Folder** — the source folder for external addons and unpacked mods. It is created automatically on save if missing, and its contents feed the mod importer (step 5 above).
4. **Mods Output Folder** — the target directory for built `.db0` archives and mod packages; also created automatically on save.
5. **Auto-Detect Paths** tries to locate your installation automatically.
6. Click **Save & Validate All Paths** to store the settings. The button stays disabled ("Blocked: settings not loaded") until the settings fetch succeeds — saving is blocked so empty fields cannot overwrite stored paths.
7. Under **Editor UI**, the checkbox **Show experimental / unavailable lab controls** (off by default) reveals the two lab tabs and preview-only lab controls (honest 503 stubs such as the landscape patcher, NavMesh builder, static prop baker and texture pipeline).

## 4. Tab 1 — Story, Dialog & Quest Builder (existing behavior)

The quest/dialog editor lives in the shared editor shell served by `backend/server.py`. Its frontend code lives in plain ES modules under `frontend/modules/` (`quest_graph_workspace.js`, `quest_graph_state.js`, `quest_graph_overview.js`, `quest_graph_sidebar.js`, `quest_graph_persistence.js`, `quest_graph_validation.js`, `quest_graph_wire.js`, `quest_graph_render.js`, `quest_graph_inspector.js`, `quest_graph_events.js`, `quest_graph_bind.js`).

Graph canvas behavior:
- Nodes, conditions, and actions (+ New Node / + Condition / + Action groups in the Quest toolbar).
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

## 6. Tab 3 — 3D Asset & OGF Viewer

- Searchable OGF model list, real `.DDS` textures toggle, wireframe toggle, 3D viewport, and an **OGF Mesh, UV & Bone Details** inspector on the right.

## 7. Tab 4 — LTX Config Editor

- Searchable LTX config list and a **Project Overrides** list with Refresh.
- Editor showing the current LTX path, **Save LTX File**, a validation panel (conflict warnings shown before save; save is blocked on plain-duplicate-section conflicts), and a diff panel.

## 8. Tab 5 — .db0 Export & Spawn Check

- Direct `.db0` Mod Archive Builder & TOC Verifier: **Mod package name**, **Output .db0 archive name**, **Deployment target (.db0)** (Studio `exports/` folder only / Deploy directly to Anomaly 1.5.3 `/mods/` / Deploy directly to Mod Organizer 2 (MO2) `/mods/<ModName>/db/` / Deploy to both Anomaly `/mods/` and MO2), **MO2 archive version**, **Author (meta.ini)**.
- Buttons: **Build & verify .db0**, **Spawn & Load Check**, **Run Unified Pre-Flight Check**, **Build MO2-ready .zip (pre-flight gated)**.
- Result log and Mounted `.db0` VFS & Game Profile Status.

## 9. Shortcuts (existing bindings)

All shortcuts work outside text fields; the in-app **6. Handbook & Shortcuts** tab lists the same verified set.

| Shortcut | Action |
|----------|--------|
| W / 1 | Move mode |
| E / 2 | Rotate mode |
| R / 3 | Place / Add mode |
| S / 4 | Scale mode |
| Q / E (place mode) | Rotate the placement ghost by 15 degrees |
| Shift + Click (place mode) | Place and stay in place mode |
| Esc | Leave place mode / detach gizmo / close menus |
| F | Focus camera on the selection |
| Home | Reset camera to level overview |
| G | Ground-snap selected object (onto the nearest AI node when AI-Node Snap is on) |
| N | Normal-align toggle + ground snap |
| V | Toggle the Layers & Visibility menu |
| Z | Toggle the AI-NavMesh layer |
| Alt + W | Toggle wireframe |
| M | Toggle the 3D Ruler |
| H or ? | Open / close the shortcuts handbook |
| PgUp / PgDn | Raise / lower the camera |
| Arrow keys | Move camera forward / back / sideways (Shift: fast) |
| Ctrl+Z | Undo |
| Ctrl+Y / Ctrl+Shift+Z | Redo |
| Ctrl+D | Clone the selected spawn |
| Ctrl+C / Ctrl+V | Copy / paste placed objects |
| Ctrl+A | Select all placed objects (current filter) |
| Ctrl+S | Save spawns |
| Del / Backspace | Delete selected spawn |
| Hold Right Mouse + W A S D | Fly (mouse looks around); Q / E sink / rise; Shift fast-fly |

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

## 12. Other guides in this folder

- `quest_and_dialog_editor.md` — Tab 1 quest/dialog graph, API endpoints, export.
- `world_spawn_editor.md` — Tab 2 World & Spawn editor step by step.
- `ogf_viewer.md` — Tab 3 3D Asset & OGF Viewer step by step.
- `ltx_dltx_editor.md` — Tab 4 LTX editor and DLTX override rules.
- `pre_flight_and_export.md` — Tab 5 pre-flight, `.db0` and MO2 `.zip` export.
- `developer_guide.md` — repository layout, test suites, release gates.
- `screenshot_test_harness.md` — M5.1 screenshot harness usage.

The chapter-by-chapter beginner tutorial is `docs/TUTORIAL.md`.
