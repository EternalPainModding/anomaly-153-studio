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
| `map` | 1. 3D Map & Spawn Editor | Browse levels, place and edit spawns, view AI nodes and logic zones, use the 3D viewport with gizmo tools. |
| `ogf` | 2. 3D OGF Model Viewer | Browse `.ogf` meshes, toggle real `.DDS` textures / wireframe, inspect mesh/UV/bone details. |
| `ltx` | 3. LTX Config Editor | Browse LTX configs, edit project overrides, save LTX files, view validation conflicts and diffs. |
| `pack` | 4. Addons & DB0 Packer | Build and verify a `.db0` archive, run pre-flight checks, build a MO2-ready `.zip`. |

Only **English (EN)** is available as the UI language; the language switcher shows `EN` only. Game-data parsing (cp1251/Cyrillic `.xml`/`.ltx` for vanilla Anomaly 1.5.3) is unchanged — only Studio UI strings are English.

## 3. Addon / game profile

The header contains **Target Game Profile**, pre-filled with **S.T.A.L.K.E.R. Anomaly 1.5.3 (34 Levels)**. The backend reads mounted `.db0` archives and the configured Anomaly / MO2 installation on demand; it does not require an unpacked `gamedata/` folder to start.

## 4. Tab 1 — 3D Map & Spawn Editor (existing behavior)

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
- **Play** — Play Here (F5) and Play in Engine.
- **More** — Ruler (M) and Shortcuts (?).

Right sidebar — **Level & Spawn Inspector**:
- Auto-Save checkbox, Undo / Redo (Ctrl+Z / Ctrl+Y, up to 200 steps), Save.
- History panel (click an entry to undo/redo up to it).
- Active Level and level metadata.
- Universal Pick card — click an object in the viewport to see its type and coordinates.
- Inspector edit fields (shown when an object is selected): Entity Name, LTX Section Name, 3D Visual (.ogf) with an **Open mesh** button, Position (X/Y/Z), Rotation (X/Y/Z in degrees), GVID / LVID, Duplicate Spawn Here, Delete / Del.
- Empty state — **No selection** with a hint to click an object in the viewport.

## 5. Tab 2 — 3D OGF Model Viewer

- Searchable OGF model list, real `.DDS` textures toggle, wireframe toggle, 3D viewport, and an **OGF Mesh, UV & Bone Details** inspector on the right.

## 6. Tab 3 — LTX Config Editor

- Searchable LTX config list and a **Project Overrides** list with Refresh.
- Editor showing the current LTX path, **Save LTX File**, a validation panel (conflict warnings shown before save; save is blocked on plain-duplicate-section conflicts), and a diff panel.

## 7. Tab 4 — Addons & DB0 Packer

- Direct `.db0` Mod Archive Builder & TOC Verifier: Mod Package Name, Output `.db0` Archive Name, Deployment Target (Studio exports only / deploy to Anomaly `/mods/` / deploy to MO2 `/mods/<ModName>/db/` / both), MO2 Archive Version, Author.
- Buttons: **Build & Verify .db0 Archive Now**, **Run Pre-Flight Spawn & Load Check**, **Run Unified Pre-Flight Check**, **Build MO2-ready .zip (Pre-flight gated)**.
- Result log and Mounted `.db0` VFS & Game Profile Status.

## 8. Shortcuts (existing bindings)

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
| F5 | Play Here |
| Ctrl+Z / Ctrl+Y | Undo / Redo |
| Del / Backspace | Delete selected spawn |

## 9. What is NOT in this build

Building / editing the level navmesh (xrAI) is view-only: AI nodes can be shown in the viewport, but the navmesh itself is not built or edited here. The studio is an editor and packager for Anomaly 1.5.3; it does not launch or modify the game engine itself unless you explicitly use **Play in Engine** with a configured Anomaly/MO2 path.

## 10. Safety notes

- The studio never writes into its own source tree or into `projects/`, `exports/`, `addons_input/`, or `.studio_cache/` except through the configured export/pack flow you trigger.
- Exports build in a temporary staging tree and only commit after the pre-flight / validation gate passes. A blocked export leaves existing archives byte-identical and produces no new archive.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.
