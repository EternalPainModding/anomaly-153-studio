# Changelog — S.T.A.L.K.E.R. Anomaly 1.5.3 Studio

All notable changes to this project are documented in this file.
**Author / Maintainer**: `EternalPain`

---

## [v0.2.0] — 2026-12-12 (3D Level and Quest Editor, dev)

### Changed
- Replaced the multi-tab editor with one three-pane workspace: Scene Outliner, 3D Viewport, and Assets / Inspector.
- The toolbar is Level, Translate / Rotate / Scale, Undo, Redo, Quests, and Export Mod.
- The quest drawer edits id, title, description, quest giver, objective type, a 3D trigger picked in the viewport, reward, and dialog text.
- Export Mod writes a vanilla S.T.A.L.K.E.R. Anomaly 1.5.3 zip with task LTX, English string table, and the placed-spawn script.
- `frontend/index.html` is a thin shell. Editor code lives in `frontend/styles.css` and `frontend/js/` modules.
- `backend/server.py` is a thin router for levels, geometry, collision, textures, spawns, the asset catalog, quests, projects, settings, and mod export.
- Placement undo/redo lives in `backend/placement_service.py`. Phase 1 geometry and VFS readers live in `backend/level_stream.py`.

### Removed
- Standalone OGF viewer, LTX editor, and addon packer tabs.
- Premature services for dialog linking, typechecking, smart terrains, quest-item cloning, campaign presets, and grass details.

---

## [v0.2.0-phase1] — 2026-12-12 (3D Viewer, dev)

### Fixed
- **Asset move duplication in the 3D Viewer (`frontend/index.html`, `frontend/studio_v010_alpha.js`)**:
  - Selecting a static level visual copied its triangles into a proxy and left the original `level.geom` triangles in place, so a move looked like a second copy.
  - Source triangles are now hidden, and the movable object is one canonical `THREE.Group` (mesh, helper, and id). A later click selects that same group.
  - Level spawns use one group per spawn (marker, OGF mesh, logic id). Moves, inspector edits, and undo/redo update that group in place and dispose any replaced representation.
  - The green static-selection wireframe hides when the selection changes, when the viewport background or Escape clears the selection, and when the level unloads. Placed-object selection cages hide the same way.
  - Placed objects update the existing group instead of rebuilding the scene. Stale OGF loads cannot attach a mesh to a group that has already been removed.
- **Offline Three.js**: `three.min.js` r128, `OrbitControls`, and `TransformControls` are served from `frontend/vendor/three/r128/` instead of cdnjs/jsDelivr.
- **Level switching**: `loadLevel3D` uses a monotonic generation plus `AbortController` for cform, geom, AI, spawns, level details, and smart terrains. Stale texture and grass callbacks are dropped.
- **WebGL cleanup**: level switches dispose geometries, materials, and level textures. `webglcontextlost` / `webglcontextrestored` show a notice and reload the current level.
- **Large map payloads (`backend/server.py`, `backend/viewer_payload.py`)**: `level.geom` and `level.cform` responses are gzip-encoded when the client sends `Accept-Encoding: gzip`, with an in-memory and on-disk LRU. Optional `?lod=2..8` drops triangles but keeps the original vertex coordinates. The default response stays full resolution.
- **Pillow**: terrain detail averages no longer call deprecated `Image.getdata`.
- **liblzo2 (`backend/db0_vfs.py`)**: the loader uses `ctypes.util.find_library("lzo2")` and falls back through Fedora `/usr/lib64` and Debian `/usr/lib/x86_64-linux-gnu` paths.

---

## [v0.1.1-alpha] — 2026-10-26 (Hotfix & Standalone Packaging Update)

### Fixed
- **3D Map & Level Loader Crash on Fresh Standalone Installs (`frontend/index.html` & `backend/server.py`)**:
  - Fixed a `TypeError` in `renderLevelList()` and `filterLevels()` when `overviewData.spawns_summary.levels` was undefined on freshly extracted installations, which previously prevented the 34 levels and the 3D viewport from initializing.
  - Bundled all 70 pre-indexed S.T.A.L.K.E.R. Anomaly 1.5.3 level spawn and patrol tables (`index/spawns_parsed/`) directly into the standalone Linux and Windows release packages so all 18,652 base-game spawns load out of the box.
  - Fixed `currentPatrols` normalization in `loadLevel3D()` so both dictionary and array patrol structures render cleanly without blocking spawn marker creation.
- **3D Viewport Streaming & `level.geom` Memory Optimization (`backend/server.py` & `frontend/index.html`)**:
  - Filtered redundant multi-LOD SpeedTree instances (`mtype 7/11`) out of the static building/prop `level.geom` payload (`load_level_geom_binary_payload()`), reducing `l01_escape` static geometry transfer size from `222 MB` to `57 MB` (`~800 ms`).
  - Converted 2048x2048 terrain splat (`terrain_splat`) and building texture atlas (`level_geom_atlas`) loading in `loadLevel3D()` to non-blocking asynchronous streaming so CFORM collision meshes, static buildings, AI NavMesh nodes, and level spawns appear immediately (`< 1.5s`).
  - Deferred initial background `.ogf` preview loading in `initApp()` so startup prioritizes the level list and active workspace.
- **Standalone Release Packaging & Local Config Isolation (`cli/build_releases.py`, `cli/release_gate_check.py`, `backend/settings_service.py`)**:
  - Replaced `git archive` packaging with deterministic release builder `cli/build_releases.py` + Stage 11 release archive verification (`verify_release_archives()`).
  - Linux (`Anomaly_Studio_v0.1.1-alpha_Linux_x86_64.tar.gz`) and Windows (`Anomaly_Studio_v0.1.1-alpha_Windows_x86_64.zip`) archives now include compiled native launchers (`./AnomalyStudio`, `start_studio.sh`, `AnomalyStudio.exe`, `AnomalyStudio.bat`) and the embedded Windows Python 3.11 + Pillow runtime (`python/`).
  - Separated runtime machine settings into git-ignored `config/studio_settings.local.json` so release archives always ship with a clean default `config/studio_settings.json` (`first_run_completed: false`).

---

## [v0.1.0-alpha] — 2026-10-26 (Early Alpha / Tech Demo)

> **Note**: `v0.1.0-alpha` is an **early Alpha and Technical Preview (Tech Demo)** for **S.T.A.L.K.E.R. Anomaly 1.5.3 (64-bit Monolith Engine)**.

### Added
- **Direct `.db0` Virtual File System (`backend/db0_vfs.py` & `cli/anomaly_db_tool.py`)**:
  - Mounts all 68 S.T.A.L.K.E.R. Anomaly 1.5.3 `.db0` archives directly from the game directory in read-only mode without requiring an unpacked `gamedata/` folder.
  - Standalone `.db0` archive packer and Mod Organizer 2 (`.zip`) exporter.
- **First-Launch Path Setup & Workspace Manager (`backend/settings_service.py` & `backend/project_service.py`)**:
  - Configures and remembers Anomaly 1.5.3 root path, Mod Organizer 2 directory, Addons Input folder, and Mods Output folder, plus `.anomaly` project files.
- **Tab 1 — Story, Dialog & Quest Builder**:
  - Visual node-graph editor with drag-and-drop wire connections, single-click wire disconnect, `24px` grid snap, and hierarchical auto-layout.
  - Resizable Quest/Dialog Inspector, pre-flight syntax & softlock checks, Quest Logic Guide, and 1-Click 3D Quest Target coordinate picker (`LVID` / `GVID`).
- **Tab 2 — 3D World & Object Placement Preview**:
  - Hardware-accelerated 3D level viewer with native C acceleration (`libfast_cform`) for `level.cform`, `level + level.geom`, 3D trees, `level.ai`, and `level.spawn`.
  - Progressive `.ogf` entity model loading and individual static 3D world object selection on `Left-Click`.
  - 3D Transform Gizmo (`Move`, `Rotate`, `Scale`, `Place`) with `Snap to Ground (G)`, `Surface Normal Alignment (N)`, `Grid Snap`, and automated `alife_create` Lua spawn script generation.
- **Tab 3 & Tab 4 — `.OGF` Viewer, Pre-Flight Check & `.db0` Packer**:
  - Direct `.db0` `.ogf` model browser with `.dds` texture decoding, pre-flight spawn/config validation, bottom diagnostic console, `Ctrl+Z` / `Ctrl+Y` Undo/Redo, and crash-recovery autosave.
