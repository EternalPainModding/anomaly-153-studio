# Changelog — S.T.A.L.K.E.R. Anomaly 1.5.3 Studio

All notable changes to this project are documented in this file.
**Author / Maintainer**: `EternalPain`

---

## [Unreleased] — next alpha in preparation (not released, no tag)

> Everything below is on the development branch after `v0.1.1-alpha`
> and is **not** part of any downloadable release yet. The planned
> version is `v0.2.0-alpha`; version strings, archives and the tag
> are only bumped/created at release time. Full audit, evidence and
> open blockers: [`docs/AUDIT.md`](docs/AUDIT.md).

### Experimental branch fixes (2026-12-21)
- **3D Map:** static level visual selection no longer z-fights (proxy
  surface hidden until drag, stronger polygon offset on drag, camera
  near floor 0.1); spawn undo/redo keeps loaded OGF models; gizmo drag
  rollback, lock/multi guards, deferred re-attach after late OGF load;
  spawn rotation persisted during Move with normal align; placed-object
  ring/list refresh; gizmo `change` only while dragging; uniform placed
  scale from all axes.
- **Play-in-engine:** PortProton Flatpak data path uses `Path.is_dir()`
  on a path object (fixes `test_missing_modlist_is_named_not_synchronized`).
- **Docs:** [`docs/BUG_REPORT_EXPERIMENTAL.md`](docs/BUG_REPORT_EXPERIMENTAL.md);
  README clarifies `v0.1.1-alpha` release vs `experimental` → `v0.2.0-alpha`.

### Security & stability
- Honest corrupt stores, no silent overwrite (Paket AT): a
  corrupt legacy spawn-claim file no longer leaks the legacy
  cache into the active project on level load either
  (`legacy_spawn_claim_warning`, excluded -- and the same-dir
  parsed fallback that bypassed the claim check entirely is
  fixed); corrupt custom quest-template / quest-item stores
  and a corrupt project manifest are named
  (`custom_templates_warning` / `store_warning` /
  `manifest_warning`) and save/clone/delete/bundle refuse
  instead of overwriting them with an empty/default state;
  missing-service fallbacks answer an honest 503 instead of a
  fake-ok empty list.
- Honest corrupt index/meta files (Paket AS): a corrupt legacy
  spawn-claim file no longer counts as "unclaimed" and ships
  into the active project's export (warning
  `SPAWN_OVERRIDE_LEGACY_META_CORRUPT`, excluded -- owner
  unknown); a corrupt game-graph GVID index reports
  `gvid_index_status`/`gvid_unavailable_reason` instead of
  silently giving every placement GVID 0, and malformed index
  entries are skipped+counted instead of crashing; the export
  gate names its `l01_escape` fallback when the active level is
  unreadable; the spawns summary names its 512-file cap
  (`truncated_files`); a corrupt project autosave flags the
  project-list counts (`stats_warning`) instead of showing 0,
  and the snapshot list names its 15-entry cap; a corrupt VFS
  mount marker logs the forced remount once; Play-mode audio
  failures and tab-switch handler failures toast once instead
  of staying silent.
- Honest Play-in-Engine MO2 sync / model failures (Paket AR):
  the MO2 live-mod sync no longer swallows write failures or a
  missing `modlist.txt` (`except: pass`) while the UI claimed
  "Teleport hook synchronized" -- the payload reports
  `mo2_synced`/`mo2_sync_error`, the modal says "NOT
  synchronized" with the reason, and launching after a failed
  sync is refused instead of starting into a stale teleport
  hook; failed placed-object/placement-ghost models toast once
  instead of silently staying wireframe cage/ring placeholders;
  a refused pointer lock in Play mode names the drag-look
  fallback; the gizmo world/local preference goes through the
  shared storage helper (session-only toast instead of silent
  forgetting).
- Storage-proof preferences / logged silent failures (Paket
  AQ): blocked/full browser storage no longer aborts the UI
  (language init, inspector width and Play-in-Engine launch
  preferences go through a shared `studioStorageGet/Set`
  helper: fallback instead of a throw, one "session only"
  toast per session); the OGF texture list names its
  30-entry cap (`textures_total`/`textures_truncated`);
  corrupt spawn-summary files log a warning instead of
  silently counting as 0 spawns; formerly silent backend
  failures (VFS texture lookup/decode, texture/atlas cache
  writes, terrain mask, export-gate template list,
  hot-reload config clear, OGF VFS ensure) now log their
  reason.
- Honest partial loads / caps / storage (Paket AP): a level
  whose `level.geom`/`level.ai` overlay fails to load now says
  so in the meta line (404 = genuinely missing, plain CFORM
  buildings / empty AI overlay; backend/network/invalid =
  meta note + "Level partially loaded" toast) instead of
  reading as a level without those files, and sampled AI
  points are counted; a corrupt saved particle-preset file is
  named (`custom_overrides_warning`) instead of silently
  vanishing; meta-autosave still saves to the backend when the
  browser backup cannot be written (toast once) and the
  autosave toggle reports "session only" when storage is
  unavailable; the quest bind dropdown names its 400-spawn cap
  and always keeps the bound spawn selectable, and the
  typecheck toast counts error lines past its 5-line cap.
- Honest placed-object/pick/grass/model failures (Paket AO):
  a failed placed-object list refresh toasts "shown objects may
  be stale" instead of silently keeping the previous level's
  objects; a failed gizmo transform commit rolls the object back
  to its previous position (network/non-JSON failures were
  unhandled rejections leaving the viewport diverged from the
  backend); placed-object delete and quest 3D pick name network
  failures (pick stays active for retry) instead of dying
  silently; the 3D-grass toggle names why it turned itself back
  off; failed spawn 3D models and model textures toast once
  instead of only logging to the browser console; blueprint
  wire/QA console entries go through the honest append (Paket
  AN) instead of a silent raw fetch.
- Honest stale/silent state (Paket AN): a failed startup
  settings check no longer opens the first-run wizard as if
  nothing were configured (and is no longer silent on network
  failure); custom-OGF import failures (file read, network,
  non-JSON) toast "nothing was imported" with the button
  disabled during the import instead of an unhandled rejection;
  SDK07 inspect shows a loading line and names network failures
  instead of leaving the previous item on screen; console-log
  polling toasts once per outage ("shown logs may be stale")
  plus a recovery note, and unrecorded log entries are named;
  the Play-mode HUD clears its AI node on failure/no-node
  instead of keeping a stale id (out-of-order responses can no
  longer overwrite newer ones); failed level atlas/splat
  textures toast once per load instead of only logging to the
  browser console; a failed undo-history seed is toasted.
- Honest overview/list/check/export/settings failures
  (Paket AM): a failed level overview no longer reads as
  "no levels -- set the Anomaly path", OGF/LTX lists, quest
  overview/presets and the particle catalog no longer dress
  backend errors up as empty mounts, zero counts or "no
  catalog in this build", Spawn & Load Check and the Lua
  placer simulation no longer report "undefined PASS",
  Lua regeneration and both .db0 export paths report
  failures instead of staying silent or leaving
  "Compiling..." standing, and the settings folder picker
  (with an exact "first 250 of N" footnote), native browse
  fallback, importable-mods list, language save and project
  badge ("Project: ?" instead of a stale name) all speak up.
- Honest loads/saves (Paket AL): a failed campaign/dialog
  graph load no longer becomes an empty canvas armed as the
  persistence baseline (a reset claimed success and the next
  edit would have saved the empty graph over the real one);
  the previous graph and its identity are kept and the toast
  names the backend error.  Quest template/node/tip saves,
  quest-item spawn, particle preset and Zone Director save
  report failures with the backend reason instead of failing
  silently (last native `alert()` fallback gone).  Zone
  Director entities placed without a mounted `level.ai` get
  LVID/GVID 0 -- they used to invent node 1.  Landscape
  steps and the SDK07 preview no longer leave "Loading..."
  or a null render standing after a network failure.
- Honest failures (Paket AK): a network hiccup during graph
  autosave no longer kills every later autosave silently --
  the failure is toasted once and the save retries on the
  next edit; a failed live validation shows
  **Validation: unavailable** instead of leaving a stale
  "Validation: OK" badge standing (and retries instead of
  being blocked by its own signature); copy buttons (launch
  command, quest snippets, console log, Lua script) only
  claim "copied" after the clipboard write really succeeded;
  the last native `confirm()` dialogs (multi-delete, LTX
  override delete) are in-app dialogs now (Cancel focused,
  Esc cancels, names rendered as text).  Also fixed: the
  cache registry keeps every invalidator instead of letting
  a doubly-loaded module instance steal the registration,
  and a test that wrote into the real `index/`/`exports/`
  is isolated.  Single-quest export (Paket AJ) uses the same
  name/version/author panel as Export All.
- Last prompt dialogs gone (Paket AI): **Export All Custom
  (.zip)** opens a panel -- mod archive name, version and
  author are editable (they were hardcoded), the preview
  shows the exact `exports/<name>_v<version>.zip` filename
  including sanitizing, an empty name is refused, the export
  button is disabled while running (a double-click used to
  race two exports onto the same file), and failures plus
  backend warnings land in the status line instead of being
  silent.  The single-quest export now reports failures too
  (it used to fail silently).  Camera bookmarks get a name
  field with **Save view** / **Delete view** in the map
  toolbar (deleting was impossible before, duplicate names
  are refused, storage failures are reported honestly).
  No `prompt()` dialogs remain in the frontend.
- Per-object hide/solo, load cancel, cloner panel (Paket AH):
  **Hide Selected** / **Solo Selected** / **Show All** in the
  placement panel hide placed objects in 3D per object (not
  just per group) -- persisted, one undo step, hidden objects
  are marked `[hidden]` in the list with an exact count and
  still export; copies start visible.  While a level loads,
  **Cancel load** stops the level-data download (texture
  builds already started on the server may finish in the
  background and are discarded; Save stays blocked until a
  level loads successfully, and the meta line says so).  The
  **Quest Item Cloner** is a real panel now instead of three
  stacked `prompt()` dialogs: template picker, section ID and
  display name with a preview of the exact section and
  `inv_name = st_<section>_name` string id that will be
  written, empty sections are refused, and replacing an
  existing custom item is reported.  Bug found on the way:
  the old prompt flow sent the display name as `inv_name`,
  which landed verbatim in the LTX and as the XML string id.
- Plain mode, gizmo axes, clipboard persistence (Paket AG):
  **Layers & Visibility** gains **Plain (no textures)** --
  level geometry, spawn OGFs and placed objects render flat
  (terrain shows its vertex colours again) so shapes stay
  readable, and switching back restores the exact textures;
  markers, rings and the placement ghost keep their colours,
  as the tooltip and handbook state.  The new **Gizmo:
  World/Local** select switches the transform gizmo between
  map axes and the selected object's own rotated axes (scale
  is always local, and is labelled so); the choice is
  remembered in the browser.  The placed-object clipboard
  now also survives a browser restart (stored in this
  browser only, `story_id` never stored, restored only after
  validation against the backend caps; if browser storage
  is blocked/full the copy toast says it is session-only).
- History panel + Eden fly (Paket AF): the one undo history
  is now visible in the map inspector (kind + label per entry,
  newest undo / next redo first); clicking an entry jumps
  straight there, and if a step in between refuses, the toast
  honestly reports how many of the requested steps were
  applied.  Camera: hold the right mouse button to look
  around Eden-style while WASD flies and Q/E sink/rise
  (Shift = fast); without RMB held, W/E/S/Q keep their
  gizmo/director meanings.  Right-drag is fly now instead of
  pan -- pan stays on Ctrl/Cmd+left-drag, as HUD and handbook
  state.
- Copy/paste placed objects + select all (Paket AE):
  **Copy Selected** (Ctrl+C) snapshots the selection into a
  clipboard that survives a level switch; **Paste** (Ctrl+V)
  inserts it into the current level offset by the Move-delta
  values -- a built base can move between levels.  Atomic,
  one undo step, locked target groups refuse the whole
  paste.  `story_id` is cleared on pasted objects and
  clipboard LVID/GVID are never reused (they belong to the
  source position/level): pasted objects start at 0 and are
  rebound at the paste position, with the toast honestly
  reporting how many got no fresh AI ids without a mounted
  `level.ai`.  **Select All** (Ctrl+A) selects the placed
  objects matching the search/group filter and says
  filtered-vs-total.  Last silent truncations fixed:
  particle list (300) and SDK-0.7 list (250) show exact
  counts, and graph validation no longer silently sees only
  the first 2000 spawns of a level.
- Array placement + copy AI rebind (Paket AD): **Array
  Selected** creates N additional copies (1-100) of every
  selected placed object, each one Move-delta step further
  along -- rows of fence posts/lamps/crates in one atomic
  undo step (locked groups refuse, zero step / overspan /
  bad counts refuse honestly, `story_id` cleared on copies,
  copies become the selection).  Duplicate and array copies
  now rebind their LVID/GVID at the copy position instead
  of inheriting the source object's AI ids (the Lua export
  spawned offset copies with the source's AI ids); the
  rebound count is reported honestly.  The spawn list
  (350) and patrol lines (400) no longer truncate silently
  -- exact counts are shown.  The map camera near plane
  follows the orbit distance (overview ~1 m, close-up
  0.05 m) instead of clipping close inspection at a fixed
  1 m.
- Align/distribute + hover highlight (Paket AC): a
  multi-selection can now be aligned to the same X/Y/Z
  coordinate (selection min/mean/max, at least 2 objects) or
  distributed evenly along an axis between its current
  extremes (at least 3, endpoints stay) -- atomically, one
  undo step, locked groups refuse, already-aligned is an
  honest no-op.  Alignment is by object origin, not mesh
  edge (the backend has no mesh bounding boxes), and the UI
  says so.  Hovering a placed object or spawn in 3D now
  shows a tooltip and an amber ring (placed objects were
  raycast but never resolved, and blocked the spawn behind
  them; the patrol tooltip was dead code and works now);
  hover clears on leave, place mode and gizmo drag.
  Non-primary multi-selected objects are violet instead of
  looking unselected, and F frames the whole selection
  instead of collapsing it to the primary object.
- Real AI-node snap (Paket AB): the old "Vertex/AI-Snap"
  checkbox only rounded X/Z to a 0.7m grid (two different
  formulas, no AI data) while claiming to snap to the
  nearest navmesh node. It is now "AI-Node Snap (G)":
  Ground (G) moves the selected placed object/spawn onto
  the nearest real `level.ai` node (max 10m, toast names
  node id + distance); without a mounted `level.ai` or off
  the navmesh it refuses honestly and moves nothing. Also
  fixed: the Python fallback AI scanner read v13
  (rec_size 25) records wrong and omitted the
  `game_vertex_id` the native path returns.
- Honest editor-only scale (Paket AA): checked against the
  spawn record (position+angle only), the Lua spawn pattern
  (`alife_create` + `se_obj.angle`) and the addon test data
  (no `set_scale`/`visual_scale` anywhere) -- the engine has
  no scale to export to, so no fake Lua scale field and no
  multi-scale were built.  Instead the silent loss is closed:
  the placement panel warns with the exact count of scaled
  objects, Lua generation names them (warning + script
  header), the .db0/MO2 export gate carries
  `PLACED_SCALE_NOT_EXPORTABLE` instead of dropping the
  warning, and scale is bounded to 0.05-20 (refused before
  mutation/undo).
- Pivot rotation for multi-select (Paket Z): "Rotate
  Selected" turns a whole selection around its centre
  (mean X/Z, height unchanged) by a Δ° angle, atomically
  with one undo step; each object's yaw turns along and
  is normalised to (-180, 180], locked groups refuse the
  whole rotation, and AI ids are rebound (and counted)
  only for objects that actually moved. Scale stays
  single-object on purpose -- it is not part of the Lua
  spawn export. Also fixed: stale multi-select help texts
  ("rotate/delete need a single selection"), and empty
  Δ/angle fields no longer parse as a silent 0.
- Group multi-delete/duplicate (Paket Y): a multi-selection can
  now be deleted (confirm dialog, one undo step) or duplicated
  with the Move Δ values as copy offset, both atomically --
  one locked/missing/wrong-level object refuses the whole op.
  Copies get fresh ids/names and their `story_id` is cleared
  (it must stay unique), and become the new selection so they
  can be moved right away.
- Group multi-move (Paket X): a multi-selection can now be
  shifted by a ΔX/ΔY/ΔZ delta atomically (one undo step, locked
  groups refuse the whole move, AI ids rebound and counted
  honestly); rotate/scale stay single-object. The config index
  now reads LTX-editor overrides at the highest priority --
  before, reference validation judged the pre-edit configs even
  though the override ships in the export -- and LTX
  save/delete/restore invalidate it. `config_index` and
  `spawn_data` joined the central cache-invalidation registry,
  and the project-generation guard now also covers
  `import_mod` and `export_db0`.
- LTX override diff view (Paket W): every project override in
  the LTX tab has a Diff button showing a unified diff against
  its pre-edit snapshot (+/- counts, capped display, exact
  totals); legacy overrides saved before snapshots existed say
  "Diff unavailable" with the reason instead of diffing against
  the mount cache, which may already contain the edit. Trash
  and snapshot sizes are now shown in the override sidebar
  (nothing is auto-deleted; no rotation yet).
- LTX overrides are manageable in the editor (Paket V): the LTX
  tab lists the active project's overrides with their export
  paths; deleting one is a soft-delete into the project trash
  with Undo (never an unlink, Undo refuses to clobber a newer
  override), and the mount cache is restored from the pre-edit
  snapshot taken on the first save. Atomic-write backups now
  append `.bak` (`state_latest.json.bak`) instead of replacing
  the suffix, so same-stem files no longer share one backup.
- LTX editor export path (Paket U): saves are now project
  overrides (`projects/<id>/ltx_overrides/`) bundled into both
  the .db0 and MO2-zip exports at `gamedata/configs/<rel>` with
  collision warnings and caps; before, they only reached the VFS
  mount cache and exports silently shipped without the edit.
  The release archive is now a slim end-user package (no
  `tests/`, `.github/`, internal audit/checklist, builder/gate
  or the other platform's launcher/libs; verification rejects
  dev files). Native payload packers refuse buffer counts they
  cannot back (out-of-bounds read / segfault guard).
- Local API hardened: `127.0.0.1` bind, per-start session token,
  path-traversal/injection fixes, parser caps, atomic writes with
  `.bak` backups, project-generation guards against cross-project
  writes, honest `FEATURE_UNAVAILABLE` (503) for modules that are
  not in the build instead of fake success.
- Native library build is scripted and verified:
  `tools/build_fast_cform.py` builds `fast_cform.dll` /
  `libfast_cform.so` with the export list pinned to the nine
  entry points and refuses to replace the library unless the
  export table (incl. all payload packers) verifies. The
  checked-in Windows DLL still predates the packers and must be
  rebuilt before release (see `docs/RELEASE_CHECKLIST.md`).
- Security audit of the graph/config-index/group/export APIs:
  graph count and nesting caps, config-id length cap, export
  field caps, and honest HTTP status on zip-export failure.
- Test suite grown to 600+ unit tests (stdlib `unittest`, no game
  files needed); CI runs Linux/Windows × Python 3.10–3.12 plus
  frontend syntax checks, narrow Ruff, and the static release gate.
- Playtest package (Paket T): step-by-step `docs/PLAYTEST.md` for a
  real installation (incl. MO2 zip import, quest checks, report
  template), a measured FPS overlay in the map tab, Linux-only
  release archive build/verify (`--linux-only`, extracted-server
  smoke test, no game assets) and a Python-3.10 grammar guard for
  the CI matrix.
- Final QA acceptance (Paket S): all QA-01–QA-18 browser/API cases
  re-run and passing, including honest OGF empty states and the
  spawn-check result in the pack-tab log; the Promzone station
  base export now also packages as a deterministic MO2 zip
  (`tools/build_promzone_base.py --zip`, gate-passed trees only,
  no game data).

### Quest/dialog graph
- Typed pins (event/condition/action), Condition/Action node kinds
  that compile into quest `cond_0`/`on_init`/`on_complete` with
  provenance and stale-compile detection.
- Live validation + info-portion simulation playthrough in the
  editor (softlocks, orphans, broken condlists, missing bound
  objects; functor gates are labelled not-evaluated, never proven).
- Config-reference index (NPC/item/squad/task/dialog/string) for
  per-kind reference checks; unresolved vanilla references warn
  instead of silently passing.
- Whole-graph persistence per project (kinds, positions, wires,
  provenance) with honest corruption errors, **Reset Graph…** back
  to the fresh config state (confirmation, `.bak` backup, undo),
  and a selectable **Custom graph** next to the campaigns.
- Export gate: unknown projects are refused instead of created and
  exported empty; kind-node expressions are validated on export.

### Editor & content
- One shared Undo/Redo history across spawns, placed objects,
  visuals and the quest graph.
- Placed-object groups: multi-select assignment (atomic), persisted
  per-level+group hide-in-3D and lock (editor-only, still exported;
  the backend refuses edits to locked groups).
- Preview panels audited and labelled honestly: particle/shader/
  landscape/static-prop/navmesh-builder controls without a backend
  are disabled or marked preview-only with no invented counts; the
  LTX editor is real. See the preview inventory in `docs/AUDIT.md`
  (Paket N) for the v0.2 scope recommendation.
- Promzone station base showcase (smart terrain, squads, quests,
  dialog) built and validated through the studio APIs; see
  `docs/promzone-base.md`. In-game verification is still open.
- Three.js vendored locally (offline UI, no CDN), hashes documented
  in `frontend/vendor/README.md`.

### Performance & level loading
- Packed binary level payloads with format versioning and legacy
  fallback (old native library keeps serving the old layout):
  geometry/CFORM attributes quantised (normals, UVs, colours,
  per-draw local indices), then positions block-quantised per
  64-vertex block with raw float32 fallback blocks — decode error
  <= 1 mm per axis, so picking/terrain-snap surfaces stay put.
  Measured on Promzone (New Levels test data): geometry + CFORM
  payload 350.8 MB -> 216.6 MB -> 181.5 MB.
- CFORM indices delta/varint-coded (CFR4, lossless, decoded back
  to the exact uint32 indices with per-index range validation):
  Promzone CFORM 80.9 MB -> 49.5 MB, geometry + CFORM ~150 MB.
- Geometry indices delta/varint-coded per draw and the per-vertex
  atlas-tile section dropped (GEO5, both lossless: the tile is
  constant per draw and rebuilt from the group metadata, verified
  byte-identical by the encoder before dropping): Promzone
  geometry 100.6 MB -> 79.3 MB, geometry + CFORM ~129 MB.
  Older native libraries keep serving GEO4/GEO3/GEO2.
- Multi-page texture atlas (no more dropped geometry past 256
  textures), byte-budget LRU caches for geometry/CFORM payloads,
  spawn/AI response caches, and a mount-version marker for
  addon-only installations (no more re-extracting materialised
  files on every access).
- Cold level load: atlas tiles prepared in parallel (capped),
  texture materialisation serialises per file instead of
  globally, splat/atlas builds overlap the main payload load,
  and the level header honestly shows load phase, elapsed time
  and pending textures instead of a static "Loading..." line.
  Measured cold (New Levels test data): collaider textures
  13.9 s -> 7.5 s, promzona textures 5.4 s -> 3.3 s.
- Batch mounts (core configs, whole level) extract in parallel
  under a worker cap with honest per-file errors (a failed mount
  writes no success marker): cold level mount promzona
  4.4 s -> 3.1 s, poselok_ug 5.9 s -> 4.3 s, mounted files
  byte-identical.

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
