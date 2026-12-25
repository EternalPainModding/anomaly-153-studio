# Anomaly Studio — Full Audit (Phase 1.5, 20 Dec 2026)

> Project principle (Nils): “Stacking crap on crap doesn’t work.” That is why
> before every new feature everything was reviewed thoroughly and fixed where
> it could be fixed seriously without Nils’ installation. This document is the
> complete result: areas reviewed, all findings by severity with file:line,
> status fixed/open, fix commits, test results, open checklist for Nils’
> installation, and residual risks. Nothing lives only in chat.

**Status:** Branch `refactor/phase1-5-audit` (based on `refactor/phase1-stability`,
preceded by Phase 0 security + Phase 1 stability). No push. Tab layout
unchanged, no new features, no game data in the repo.
Continuation: Phase 1.6 and night packages A–S are further down in this
document (branch `refactor/phase1-6-hardening`); historical sections remain
unchanged.

**Method:** Five parallel review teams (backend correctness, frontend/API
alignment, security + parser hardening, static analysis/test coverage,
3D editor usability), then four fix teams with disjoint file areas,
central integration with regression tests. “Verified” = evidenced in code
and/or reproduced via snippet/test; “suspected” = plausible but depends on
runtime/hardware. Line numbers refer to the state **before** fixes (audit
start) unless stated otherwise.

## Results in numbers

| | |
|---|---|
| Tests before | 109 green |
| Tests after | **226 green** (117 new regression tests), 0.75 s |
| Ruff (project config) | before 5 errors (CI fully red) → **all checks passed** |
| compileall / node --check (incl. inline script) | OK |
| Server smoke test 127.0.0.1 | Index 200, API without token 401, with cookie 200, foreign origin 403, QA 404, CSP/X-Frame-Options set; server stopped afterward |

### Fix commits (local, no push)

| Commit | Content |
|---|---|
| `a4723cc` | Backend: stopped data loss on import/switch/quest/placement |
| `58d914c` | Security/parser: caps, CLI zip-slip, native scheme, dead geom path |
| `a439647` | Frontend: level/LTX races, double undo, fake successes, honest 503 UI, 3D bugs |
| `25e99bb` | Server/CI: atomic writes, CSP, QA gate in-process, CI fixed |
| (this) | Audit documentation |

## Areas reviewed

1. **Backend correctness** — all 26 modules in `backend/` + `cli/`
   (~14,200 lines): data loss, silent errors, false successes,
   races/locks, caches, import side effects, GET writers, root paths,
   duplicate IDs, payload mismatches.
2. **Frontend** — all own JS files + inline script in
   `frontend/index.html` (~2,630 lines), CSS, vendor hashes; 74
   frontend route templates checked against backend routes (no missing
   route; problems were 503/QA-404/payload/response/ok checks).
3. **Security + parser** — auth/token/cookie/host/origin/CORS, paths,
   injection (Lua/XML/LTX/PowerShell), ZIP/.db0 import, VFS, XSS, secrets
   (none found), native binaries; parser DB0/LZO/LZHUF/OGF/CFORM/
   level.geom/level.ai/level.details/DDS/LTX/XML against broken input.
4. **Static analysis** — Ruff 0.17.8 (project config + broad rule set
   E,F,W,B,SIM,UP: 690 findings, 5 real bugs, rest style/hygiene),
   grep checks, test coverage (line coverage per module), CI, .gitignore,
   LICENSE/docs/pyproject.
5. **3D editor usability** — against Eden capabilities (not layout):
   camera, selection, gizmo, snap, texture modes, performance, layer, search,
   attributes, undo/redo, shortcuts, load feedback, placement; plus
   quest items and non-destructive level edits (see dedicated section below).

Open Phase 1 bugs B06/B17/B09/B19/B08/B20/B22/B23/B24/B25: all
confirmed and addressed in this audit (see findings; remainder listed under
“Open”).

---

## Findings: Critical

### K1. Mod import overwrote existing project, partial import without rollback — FIXED
`backend/settings_service.py:453-523` (before). `create_project()` result
was ignored; for an existing project (409) import still proceeded and
overwrote without backup. Format errors after project creation + active
switch. **Fix:** validate format before creation,
`switch_to=False`, check/abort on result, staging directory +
commit with backup/rollback, ZIP streamed with budget on real bytes.
Tests: `ImportSafetyTests` (7).

### K2. Level-switch race could save spawns from wrong level — FIXED
`frontend/index.html:1406,1806,2391` (before). No load token: slow
load A overwrote B’s scene/`currentSpawns` after B; save wrote A spawns as
level B. **Fix:** monotonic `levelLoadToken`, checks after every await,
response validation, save lock until load completes, autosave bound to
level+snapshot, OGF batch bound to token.

### K3. LTX load failure could subsequently empty the file — FIXED
`frontend/index.html:3173-3195` (before). Load failure → empty editor on
real file → save overwrote with empty content. **Fix:** path/editor
only after successful response, request token, visible save error.

## Findings: High (all FIXED unless noted)

### Backend / state
- **Project switch destroyed corrupt autosave** (`project_service.py:497`,
  `v010_core_service.py:165`): corrupt `state_latest.json` was quietly
  replaced by empty default. Fix: quarantine copy
  `state_latest.json.corrupt-<ts>`, warning, abort if backup fails.
- **No project lock / undo rebinding / autosave project mismatch**
  (`project_service.py:481`, `v010_core_service.py:224-527`): races on
  switch/placement/undo. Fix (partial): undo in-place instead of rebinding,
  autosave `project` checked against active project, validation before
  mutation. **Open:** cross-cutting project lock/generation token as a
  deliberate change to the locking model (Phase 2, see Open).
- **Quest ZIP export overwrote good export on error**
  (`quest_logic_service.py:758`): early return in `atomic_output_path`.
  Fix: validate before open, throw errors, honest warnings.
- **Quest save deleted `compiled_ltx`, strings not clearable, cache stale**
  (`quest_logic_service.py:549-654`). Fix: merge instead of replace, empty
  strings delete, cache after disk write, `TASKS_CACHE` invalidation.
- **Placement partial mutation + undo pollution + ID collisions**
  (`v010_core_service.py:298-527`): `x` mutated before `y` validated,
  IDs `obj_<ms>_<len+1>`. Fix: validate first, UUID IDs, autosave without
  change consumes no undo.
- **Spawn catalog: empty = “100% verified”, cached forever**
  (`spawn_catalog_service.py:1040`). Fix: empty → `ok:false`, no cache,
  source signature, `invalidate/rebuild/force_rebuild`.
- **Lua generation: wrong `entity_count`, gaps, duplicate IDs**
  (`project_service.py:243-377`). Fix: only valid entries compactly indexed,
  duplicate IDs unique + warning, snapshot names with ms+UUID.
- **Export without validation gate, deploy fake-ok**
  (`v010_core_service.py:740-880`). Fix: graph validation before export,
  errors block (except `force=true`), deploy without valid path →
  `ok:false` before export. **Open:** export still does not include
  spawn overrides/cloned quest items (see 3D section P0).
- **`save_spawns` not atomic; corrupt cache → spawns resurrected**
  (`server.py:647,1163`). Fix: atomic + lock + backup, corrupt cache =
  honest 500 instead of base fallback, patrol cache priority fixed.
  Likewise `save_ltx`/`save_particle`/OGF import atomic with backup;
  corrupt particle store is not overwritten.

### Security / parser
- **DB0 CLI extract zip-slip** (`cli/anomaly_db_tool.py:27`,
  `db0_vfs.py:284`): only extract path without containment. Fix:
  `safe_join`, skip+log, budgets (200k entries/4 GiB).
- **OGF parser DoS** (`ogf_geometry.py:22,55`): `vcnt=0xFFFFFFFF` →
  OOM/hang. Fix: vcnt against chunk length + cap 2M,
  file size cap 256 MiB, indices checked, honest errors.
- **level.ai native OOB read** (`ai_graph.py:131`,
  `smart_terrain_waypoint_service.py:195`, `fast_cform.c:377`): fix
  Python-side (count against buffer length, cell_size/AABB/row_length
  validated). C-side missing length handoff remains as residual risk.
- **level.geom `uv_off` OOB + amplification + dead path**
  (`level_geometry.py:87-228`, `_GeomDrawSpec` undefined →
  level geometry always returned `None`). Fix: class at module level +
  import, `uv_off+8<=stride`, caps total_v/total_i/draws, logging instead of
  print, mtype 7/11 tree code reachable.
- **LZO match OOM** (`db0_vfs.py:152`): length checked only after copy.
  Fix: reject before copy; truncation honest error; mount budgets;
  zero-byte files honest.
- **Native app scheme unhardened** (`native_desktop_app.py:64-161`):
  CORS enabled, no host check, no navigation policy, DevTools on,
  worker error → hanging request. Fix: CORS off, host `studio`,
  decide-policy, DevTools only via env, `finish_error`. QA gate now
  applies in-process too (`server.py`).
- **Stored XSS Eden inspector** (`studio_pro_tabs.js:3231`): numeric
  fields unescaped in innerHTML. Fix: `Number()` coercion.

### Frontend / 3D
- **Placed objects/Eden inconsistent across levels**
  (`studio_v010_alpha.js:1244`, `studio_pro_tabs.js:3134`): fix via
  level token/filter (details in frontend commit).
- **Settings load failure → paths overwritten with empty strings**
  (`studio_v010_alpha.js:708,872`): fix error state + save lock.
- **Project fake successes** (`studio_v010_alpha.js:999,1107`): fix ok/status
  checks, show backend message.
- **Three POSTs 415 + double undo** (`studio_v010_alpha.js:463,1244`,
  `index.html:1222`): fix JSON header, one central shortcut handler with
  tab/focus scope, Q/E conflict resolved, S = scale.
- **Quest presets race → TypeError; 3D pick fake success**
  (`studio_pro_tabs.js:1419,2298`): fix promise cache, success only on ok.
- **B22: active buttons for 503 features with fake numbers**
  (`studio_pro_tabs.js:3434ff`, `studio_segment_nav.js:639ff`): fix
  disabled/labeled, no invented numbers, honest errors.
- **Payload mismatches** typecheck/item cloner/console log
  (`studio_segment_nav.js:452,488`, `studio_pro_tabs.js:620`): fix.
- **Play mode wrong collision + ignored launch error**
  (`studio_play_mode.js:166,1409`): fix separate arrays, visible
  `launch_error`.
- **3D bugs**: toolbar presets placed default instead of selection (now
  mapped incl. clone selected), marquee was overlay only (now real
  multi-select marking; group move/delete intentionally not),
  wireframe only CFORM + loss on atlas load (now preserved),
  texture toggle fake (now honest label), `resetCamera` on
  level center, spawn list sync, rotation in degrees, snap defaults
  aligned, export-deploy default `exports` instead of `both`.

### Static / CI
- **Python version promise wrong** (`smart_terrain…:637,883`):
  3.12 syntax at “3.10+”, CI 3.11 red, Windows release with Python 3.11
  would have smart terrain permanently 503. Fix: f-strings 3.10-compatible,
  CI matrix 3.10/3.11/3.12.
- **CI fully red**: Ruff unpinned, Pillow missing (14 tests silently
  skipped), inline JS unchecked. Fix: `ruff==0.17.8`, Pillow step,
  inline script check, timeout/concurrency.
- **Server robustness**: daemon_threads + timeout, broken-pipe-safe
  `send_json`, token compare on bytes (non-ASCII → 401 not 500),
  CSP + `frame-ancestors 'none'`, service status on more POST routes,
  settings warnings passed through.

## Findings: Medium (fixed)

- **DDS decompression bomb / atlas traversal** (`texture_pipeline.py:140`,
  `level_geometry.py:300`): dimensions/product/pitch limited before Pillow `load()`
  (max 4096² pixels), `MAX_IMAGE_PIXELS`, atlas fallback
  contained, temp files via `mkstemp`, terrain cache no longer in
  predictable `/tmp`.
- **CFORM RAM multiplication** (`cform_service.py:98`): file/vertex/
  face caps, `rc<=facecount` validated. C NULL/NaN open (see below).
- **level.details div0/exceptions** (`level_details_grass_service.py:44`):
  length/grid/slot caps, honest errors, no more `[1e9,-1e9]`.
- **ZIP import RAM before budget** (`settings_service.py:466`): streamed
  (see K1). Windows ADS/reserved names remain residual risk.
- **DB0 VFS quotas/truncation** (`db0_vfs.py:40,321`): entry/mount
  budgets, truncation errors. CRC check and cache signature (ns-mtime/
  TOC hash) open.
- **`.gitignore` gaps**: `addons_input/` (user mods/game files!),
  `.ruff_cache/`, `.venv/`, `dist/`, `build/`, `*.egg-info/`, `.env`,
  `*.log`, `.DS_Store`, `Thumbs.db`, `node_modules/` added.
- **Doc consistency**: DISCLAIMER version, CREDITS (lupa/PyGObject),
  pyproject comments (Pillow location, `packages=[]` explained).
- **Autosave badge honest** (“Meta autosave (level/campaign)”),
  camera bookmarks defensive, OGF errors not cached permanently.

## Findings: Medium/Low (open, prioritized for Phase 2)

These items were deliberately **not** guessed-fixed because they need a
concept, migration, or Nils’ environment:

1. **Cache/mount invalidation as a concept (B17 core)**
   (`db0_vfs.py:718-850`, `studio_context.py:59-129`): VFS mount markers
   and materializations survive path changes; `OGF_FILES`/`LTX_FILES`/
   summaries are never refreshed; user edits in the mount shadow
   vanilla permanently. Needs: mount versioning per installation +
   central `invalidate_caches()` on settings save/hot-reload.
   Spawn catalog is already fixed as a single point (signature).
2. **Global stores instead of project scope**
   (`quest_logic_service.py:586,672,985`, `server.py:955`,
   `quest_item_cloner_service.py:37`): quest overrides, loadscreen,
   zone campaigns, particles, custom items live globally in `index/` and
   end up in every project export. Needs: migration to
   `projects/<id>/` or project-ID filter on export.
3. **Project lock/generation token** (remainder of B06/B19): switch is
   multi-step without cross-cutting lock; snapshots without project binding.
   Needs: one state lock or token check on every mutating
   request.
4. **Export completeness**: spawn overrides (cache JSON) and cloned
   quest items (DLTX/strings/mesh) missing from .db0; quest then points
   to non-existent section. Plus diff preview (completely missing).
5. **LTX/XML parser caps** (`spawn_catalog_service.py:286`,
   `xray_typechecker_service.py:341`, `quest_logic_service.py:121`):
   glob include scan unrestricted, recursion without depth limit,
   regex backtracking, no file caps. Harden incrementally.
6. **Authenticated API as write/start primitive**
   (`smart_terrain…:914`, `quest_item_cloner…:422`, `play_in_engine.py:54`):
   target directories from payload without allowlist. Design decision:
   validate roots/block system directories. Token model: every
   local process gets the token via `GET /` (protects against websites,
   not local processes) — token via 0600 file would be the
   hardening but changes the start flow.
7. **Import side effects (B09)** (`studio_context.py:33,59`,
   `v010_core_service.py:883`, duplicate native lib): lazy-init is a
   larger refactor; at minimum make index loading fault-tolerant.
8. **Root path split-brain (B23)** (`db0_vfs.py:34`,
   `quest_item_cloner…:31`, `smart_terrain…:41`, `spawn_catalog…:37`,
   `story_campaign…:28`, `xray…:44`, `dialog…:49`, `cli/`): 7 modules
   ignore `ANOMALY_STUDIO_ROOT`/frozen. Needs: one
   `get_studio_root()` source. Clean up phantom paths (`tools/_unpacked` etc.).
9. **Dead code**: `dialog_dxml_linker_service.py` (1,066 lines, never
   imported, 0% coverage), `load_level_terrain_dds` always `None`,
   mirror=original path, QA automation in production frontend.
   Decide: wire up or remove.
10. **Release builder** (`cli/build_releases.py:68`): packs full
    `index/` tree incl. untracked user data, deletes `~/Desktop/
    AnomalyStudio` recursively, not atomic, “deterministic” incorrect.
    Release gate (`cli/release_gate_check.py:87`) without token → 401,
    mutates live data. Fix before first release.
11. **LICENSE was not MIT** (extra terms credits/AI disclosure/
    free-of-charge). Decided and fixed 20 Dec 2026: real
    standard MIT in `LICENSE`, credits/AI transparency/project intent
    in `NOTICE` and `CREDITS.md`.
12. **Native binaries without provenance** (`fast_cform.dll/.so`,
    `libxr_unpack.so` without source, no build recipe/hash docs like
    `frontend/vendor/`). Hash docs + build script needed; source for
    `xr_unpack` from author.
13. **Test coverage**: core good (path_security 97%, project 78%), but
    `dialog_dxml` 0%, `cli/` 0%, `play_in_engine` 5%, `ogf_geometry`
    7%, only 20/83 routes mentioned in tests. Frontend tests are
    string assertions. Recommendation: route smoke test (each route with
    invalid params → no 500/fake-ok), release builder test.
    Flaky: fixed port 18780 in `test_api_security.py`, DEVNULL diagnosis,
    mtime sleep in texture test.
14. **Broad exception swallowing**: 81× `except Exception`, 14× `pass`.
    Add `logger.exception` at module boundaries (partly done).
    Extend Ruff config incrementally with F401/F811/F841/F541/B (23
    small findings), UP/E501 deliberately not (416+193 lines churn).
15. **Minor**: `atomic_io` backup suffix collision
    (`file.json`/`file.txt` → same `file.bak`), symlink/TOCTOU leftovers,
    launcher `system()`/port env/`fuser -k`, Lua simulation without
    sandbox limits, GET side effects (cache materialization is ok,
    but document), error responses with path leaks.

---

## 3D editor usability (dedicated section)

Assessment against Eden capabilities; tab view unchanged. Short verdict: The
editor is functionally far along (orbit, gizmo, ghost placement, snap, layer,
undo, quest pick), but three systemic weaknesses hit Nils’ goal
(“actually usable”, “without everything blowing up”): UI promises not wired,
three parallel edit worlds without shared truth
(level spawns / placed objects / static visuals), validation without
export gate. Clear bugs are fixed (see High/Frontend); gaps below are the
prioritized Phase 2 list.

| Criterion | Status after audit |
|---|---|
| Camera orbit/pan/zoom/fly | present; no WASD fly, near plane 1 m clips close inspection, focus fixed offset not BBox, reset now level center |
| Selection/hover | click ok; marquee now real multi marking, group transform missing; no hover highlight for objects/buildings |
| Transform gizmo | move/rotate/scale + axes; spawn scale not persisted, rotation now degrees, no local/world toggle |
| Snap ground/grid/angle | real; “vertex/AI snap” is 0.7 m grid fake (nearest-node API already exists), defaults now aligned |
| Texture modes plain/texture/wireframe | no plain mode; toggle only changes grass+tint (now honestly labeled); wireframe now broader + state-preserving |
| Performance | binary geometry good; no LOD/chunking, up to ~256 draw calls buildings, spawn OGFs without distance culling, caches unbounded, dispose gaps |
| Layer/visibility | category toggles; no user layers/groups/solo/per-object hide |
| Search/filter | substring; cap 350 without hint, no type filters/tree view |
| Attribute panel | spawn/object basics; GVID/LVID stale after move, scale/category/story-ID missing, static visuals not persisted |
| Undo/redo | double undo fixed; three separate histories, no history panel, not persisted |
| Shortcuts | documented; conflicts fixed, scope now map tab/focus |
| Load times/feedback | race/errors now honest; progress/cancel missing |
| Placement | ghost/Q/E/Shift/Esc; presets now wired; no drag from list, no array/copy-paste |

### Quest items & non-destructive level changes (Nils’ acceptance criteria)

| Criterion | Current state |
|---|---|
| Place quest items by click/drag + quest/dialog link | partial: pick mode + cloner present, but cloner UI uses `window.prompt()` dialogs, cloned item appears nowhere (event without listener), no `quest_id` on object, no badge/line in 3D |
| Non-destructive overrides instead of originals | partial: spawn cache override yes; LTX/OGF write to cache mount (not project, not export); no unified override concept; static edits not persisted at all |
| Validation before export, blocking | **now**: graph validation as gate (force override); spawn check/typechecker not yet coupled to gate |
| Backup/undo | snapshots/autosave/atomic writes partly; spawn/LTX paths now atomic+backup; autosave without rotation, undo memory-only |
| Diff preview | completely missing |
| Isolated mod (.db0/MO2) | present but incomplete (spawn overrides + quest items missing); deploy default now `exports` |
| Protection from broken references | partial: identifier/Lua escaping yes; reference integrity as gate only graph, deleting referenced objects does not warn |
| Without config hand work | guided builder good; cloner prompts, raw condlist fields, LTX tab raw remain |
| Quest logic like UE5 Blueprints (Nils) | graph editor present; blueprint capabilities (typed pins, live validation, link to 3D objects) as Phase 2 goal |

### Phase 2 priorities (3D/editor)

- **P0:** Complete export (spawn overrides + quest items) + extend gate with
  spawn check/typechecker; one undo system with history;
  group transform for marquee selection (Promzone base).
- **P1:** Load pipeline with progress/cancel; real texture modes
  (plain/texture/wireframe for all classes); quest item flow without
  prompts with `quest_id`/badge; GVID/LVID recalculation, persist
  scale; real AI snap; camera (near plane, BBox focus,
  WASD fly with RMB hold like Eden).
- **P2:** Performance (chunking/LOD/distance culling/instancing/
  OGF binary/dispose); user layers/groups/filter/tree; diff preview +
  override overview per level; backup rotation; attribute panel expansion;
  UE5 blueprint quest logic.

---

## Open checklist for Nils’ installation

Not verifiable here (no game data/Windows/GTK, Nils in rehab) —
please check at home when possible and record results here:

1. **Server start on Nobara** without liblzo2: runs through, warning under
   Settings/VFS visible? `curl http://127.0.0.1:8780/api/projects`
   must return 401 without cookie.
2. **Texture toggle with real maps** (New Levels/Promzone): building
   atlas fresh without disk cache, grass toggle, terrain orientation,
   alpha heuristic samples (bark/fences), “looks wrong” A/B:
   color LUT/sRGB, CFORM normal bias, camera near/far, fog/background.
3. **mtype 7/11 tree geometry** active for first time: look/performance/dedup
   with real levels (Jupiter = stress test).
4. **Native GTK app**: start, navigation only `anomaly://studio`,
   DevTools only with `ANOMALY_STUDIO_DEVTOOLS=1`, no hanging request
   on errors.
5. **Windows**: PowerShell folder dialog, `fast_cform.dll` load path,
   LZHUF archives (on Windows/macOS without native lib still unreadable —
   pure-Python LZHUF needs fixture from Nils’ installation or
   Windows DLL build, effort 0.5–1 day).
6. **Real Anomaly installation**: load level (Cordon/Promzone),
   spawn edit → save → reload, clone/place/export quest item,
   test export in MO2 profile, play-in-engine launch.
7. **Cap limits**: legitimate mod assets above DDS 4096² pixels / OGF
   256 MiB / CFORM 4M verts would be rejected — report, then raise caps
   selectively.
8. **CI on GitHub** after first push: all jobs (3.10/3.11/3.12 ×
   Linux/Windows) green? Ruff pinned, Pillow installed.
## Residual risks (honest)

- **Threat model:** Token protects against foreign websites/CSRF/DNS
  rebinding, not local processes/users. Authenticated API
  can write to arbitrary directories and start the game —
  intended for a local editor, but without allowlist.
- **Native binaries** without source/hash docs (`libxr_unpack.so`) and
  C code without NULL/NaN hardening (`fast_cform.c`); Python validation
  beforehand does not replace a C audit.
- **Three edit worlds** without shared truth remain the biggest
  architecture risk for “everything blows up”: spawn overrides, placed
  objects, and static visuals have separate undo/export/validation
  paths. Phase 2 must unify them before stacking new features
  on top.
- **Not tested:** GTK, Windows dialog, real game data, 3D visuals/
  FPS on Nils’ PC, LZHUF.
- **Fuzz repros** of parser DoS paths are statically verified and regression-tested with
  synthetic fixtures; load/limit measurements
  with real archives pending.

## Recommendation: foundation viable for Phase 2?

**Yes, with clear ordering.** Data-loss paths, parser DoS,
fake successes, and broken CI are fixed and backed by 226 tests;
the foundation holds. Phase 2 should not start with new
features, but with the P0 items above: export completeness
+ gate, one undo system, cache/mount invalidation, and
project scope of global stores. Only then build Eden capabilities and
UE5 blueprint quest logic on top — otherwise we stack
crap on crap again.

---

## Real-data test Promzone (Phase 1.6)

**Setup:** New Levels 0.53 as test installation outside the repo
(`db/mods/*.db0/.db1` + loose `gamedata/`), server only on 127.0.0.1,
no game data in repo (mount/texture caches are gitignored and
were deleted after the test). No headless browser available, therefore
API/data evidence instead of screenshots; 3D look/FPS remain Nils’ check
on the Nobara PC (Ryzen 5 5600G, 32 GB, APU).

**Download integrity (honest):** file 1,688,295,222 bytes (exactly as
stated), file MD5 `9ffc692e…` differs from ModDB figure
`9ffc7c3e…`. Safely unpacked with path validation (381 entries,
no zip-slip paths, no symlinks); CRC test (`zipfile.testzip`)
over all entries: **no error**. The discrepancy is therefore not
explained by a broken download (internally consistent ZIP,
exact size) — likely outdated/divergent hash listing or
different build; content was still used only as test data.

### Bugs found — FIXED (with regression tests)

1. **Promzone did not load at all (core bug):** New Levels archives contain
   explicit directory entries in the TOC (`levels/promzona/`). The VFS
   materialized them as a 0-byte *file* named `promzona`; afterward
   every real level file failed with NotADirectory, the error
   was swallowed quietly in `resolve_level_dir` → geom/CFORM/atlas
   404. Fix: skip directory entries in `parse_toc_bytes` and when loading
   old index caches (0-byte files remain real),
   repair broken mount blockers in managed cache, log mount errors
   instead of swallowing.
2. **Addon level invisible:** level list was the static
   34-level index; Promzone & co. could not be selected.
   Fix: `discover_levels()` (packed + loose) and merge in
   `/api/overview` incl. honest `available` flag. Result here:
   34 base levels (`available:false`, no base assets) + bunker_a1
   (loose), collaider/grimwood/poselok_ug/promzona (db0).
3. **Loose `gamedata/` ignored:** bunker_a1 exists only loose,
   textures/configs partly loose — invisible to Studio. Fix:
   contained loose fallback in `ensure_vfs_level`/`ensure_vfs_file`
   (symlink escapes rejected, budgets like packed).
4. **SHORT2 UVs discarded:** guard `uv_off+8<=stride` dropped all
   vertex buffers with SHORT2 UV at offset 28/stride 32 (Promzone:
   12 of 64 VBs = missing geometry). The C extractor reads two
   int16. Fix: check declared UV size. Effect Promzone geom:
   3,632,889 → **4,316,032 verts**, 12,516,540 → **14,229,843
   indices** (4.74M tris, 6,208 draws, 256 texture groups).
5. **Fake oks on missing data:** `level_ai` error with HTTP 200
   (now 404), terrain splat delivered concrete PNG for non-
   existent level (now 404, ground fallback only for real
   levels), `level_details` claimed `ok:true/underground` for every
   missing file (now `ok:false`), `level_spawns` empty list without
   hint (now `spawns_source:"none"` + warning, stays 200 so
   geometry loads).
6. **AI sampling over limit:** 25,525 instead of max 25,000 nodes
   (floor not ceil step). Now 24,816, payload 690,128 →
   670,988 bytes.

### Performance (dedicated measurement; Nils: “pay some attention to performance”)

Measured on test VM (4 cores, 8 GB), server 127.0.0.1, Promzone.
Cold = mount/texture cache cleared; warm = same server run afterward.

| Step | Cold | Warm | Payload / result |
|---|---|---|---|
| Server start until `/api/settings` 200 | 0.53 s | — | RSS 34 MB |
| VFS index (6 archives, 2,425 files) | 10–55 ms scan | 3–8 ms (cache) | TOCs of all archives readable |
| `/api/overview` | <0.01 s | <0.01 s | 22,641 B, 39 levels (34+5) |
| CFORM Promzone (incl. mount 323 MB level files) | 4.85 s | 0.71 s | 111,345,164 B; 2,148,734 verts, 3,735,968 faces, BBox ±600 m |
| Level geom Promzone | 1.82 s (mount already there) / 5.87 s fully cold | 0.30 s (MEM cache, transfer only) | 230,059,740 B; 4,316,032 verts, 14,229,843 indices |
| AI graph (max_nodes=25,000) | 0.08 s | 0.06 s | 670,988 B; 893,360 nodes total, 24,816 sampled |
| Terrain splat 2048² | 1.70 s | ~0 s (disk cache) | 3,685,848 B PNG |
| Geom atlas 2048² (256 tiles) | 3.56 s | ~0 s (disk cache) | 2,508,927 B PNG |
| Level details (grass) | 0.20 s | — | 1,127,793 B; 22,000 instances |
| Single texture DDS→PNG 1024² | 0.23 s | ~0 s | 1,817,114 B |
| RSS after Promzone complete | — | **502 MB** | geom payload alone 230 MB in MEM cache |
| Cold sum load sequence (sequential) | ≈12.2 s | ≈1.1 s | frontend loads CFORM/geom/AI/spawns in parallel |

Further levels (warm, geom/CFORM/AI): bunker_a1 0.42/0.01/0.01 s
(264,600 verts), collaider 1.47/0.12/0.05 s (1,717,746),
grimwood 1.66/0.18/0.07 s (2,100,105), poselok_ug 7.84/0.95/0.08 s
(5,536,174 verts, 305,755,060 B payload). After all five levels:
RSS 753 MB — geom MEM cache holds up to 4 payloads without
byte limit (see Open).

**Optimized (behavior-neutral, with tests):** `ensure_vfs_level` and
the texture fallback scanned all VFS entries per call. New
generation-bound index (level→entries, texture suffix→entry,
first-wins like old scan). Before at vanilla scale (~100k
entries, synthetic): level scan 6.3 ms/call, texture miss
19.0 ms/call → atlas with 256 textures ≈5 s pure scanning.
After: ~1 µs/lookup (1,000 lookups in 1 ms, real data).

### Open / limits (honest)

- **No base Anomaly assets in test:** Of 604 textures in
  Promzone shaders only 195 are in the New Levels package; 409 are
  base game textures. In the atlas 173 of 256 tiles are
  uniform gray (missing) — plain gray instead of texture until Nils’
  real installation is mounted. Missing textures are honest
  404, not fake.
- **Atlas cap 256 textures:** Promzone has 604; draws beyond the
  256 largest texture groups drop entirely from geometry
  (not just untextured). Multi-atlas/larger grid is a
  design decision (payload/performance), not a quick fix.
- **Spawns:** `all.spawn` (loose, ~120 MB) and `level.spawn` are
  not parsed by the spawn endpoint → 0 spawns with warning.
  `ogf_list`/`ltx_list` empty (only packed `meshes/`/`configs/`
  in boot index; loose configs/meshes not listed, boot lists
  go stale on path change — cache concept, other worker).
- **Memory:** geom MEM cache without byte cap (up to 4 payloads,
  here 753 MB RSS after 5 levels); CFORM without cache (0.5–0.8 s
  recompute per call, therefore no RAM). Byte cap/LRU is
  cache design decision.
- **Tree culling hardcoded:** mtype 7/11 outside three
  Cordon coordinate boxes is thinned by hash to 1/6 — also applies
  to Promzone. Deliberately unchanged (look/performance
  decision with Nils on real image).
- **Mount cache priority:** already materialized packed
  files win over loose overrides; atlas disk cache can be stale after
  geom changes (key without source signature).
- Not verified: 3D look (plain↔texture toggle in browser,
  atlas UVs, splat orientation), FPS on 5600G APU, Windows,
  real base installation (Cordon), spawn edit/export with Promzone.

Tests: 226 → **236 green** (10 new regression tests in
`tests/test_phase16_real_data.py`, synthetic fixtures).

---

## Phase 1.6 hardening: integration (backend/frontend/performance)

Branch `refactor/phase1-6-hardening`, no new features, no push.
Three sub-areas (real data above, backend P0, frontend/parser/CLI)
were integrated; merge conflicts in `db0_vfs.py`/`server.py` and
parser files were merged semantically (mount repair +
mount versioning, honest spawn warning + response cache,
parser caps + project scope/allowlist).

### P0 status

- **Export completeness: done.** Spawn overrides as
  Lua `alife_create` delta and cloned quest items (LTX/DLTX/
  strings/mesh) land in .db0 and MO2 ZIP; gate checks quest graph,
  corrupt stores, typechecker references, and spawn/load check.
  Blocked export leaves old archive untouched, `force`
  remains the honest escape. Limit: vanilla spawn deletions/
  changes without all.spawn compiler are warnings only.
- **One undo system: done.** Shared history for spawns,
  graph, placed objects, and static visuals with labels,
  busy guard, dedupe/coalesce, and 32 MiB byte budget.
- **Cache/mount invalidation (B17): done.** Central
  `invalidate_caches()` on settings/path/mount/project/
  level change without archive rescan; mount versioning with
  backup of differing files before refresh.
- **Project scope + lock: done.** Global stores are
  project-tagged/filtered, legacy migration with `.pre-scope.bak`,
  generation token against writing to wrong project (409);
  frontend sends generation on mutating JSON requests and
  exports active instead of hardcoded `default`.
- **Further audit items:** LTX/XML/Lua parser caps, write
  allowlist, one `get_studio_root()` source, release builder only
  with allowlist of tracked files (no user data, no
  desktop delete, deterministic/atomic), `fast_cform.c`
  NULL/NaN guards, fault-tolerant index loading, dialog linker marked
  NOT WIRED + tested, fuzz/stress (440 mutations,
  50 save cycles, 64 parallel placements + 128 reads).
- **LICENSE:** decided and fixed 20 Dec 2026 — real
  standard MIT, credits/AI transparency in `NOTICE`.

### Performance (backend/frontend, before → after)

| Measurement | Before | After |
|---|---|---|
| `load_settings` ×100 | 10.1 ms | 0.5 ms |
| `get_global_vfs` ×100 | 10.1 ms | 0.6 ms |
| `GET /api/level_spawns` (5000 spawns) | 12.8 ms | 0.5 ms |
| Pack 50 MB peak RAM | 100 MB | 1.5 MB (streaming, byte-identical) |
| Cache invalidation | — | 0.09 ms, no rescan |
| Marker highlight (N=3000, 20 runs) | 206 ms | 4.3 ms (~48×) |
| Texture/OGF caches | unbounded | LRU 256/128 with dispose |
| Undo history worst case | ~208 MB | 32 MiB byte budget |

Draw calls remain architecture-dependent on objects (picking/
gizmo); instancing would be a Phase 2 concept, not a hardening fix.
Geom MEM cache without byte cap and atlas cap 256 remain open
(see real-data test).

### Tests

226 → **304 tests green** (real data +12, backend +25,
frontend/parser/CLI/fuzz +40), `compileall` and `node --check`
for all frontend files OK. Ruff: backend subset with
Ruff 0.17.8 clean; not installed on integration VM,
CI checks on first push.

---

## QA fixes 20 Dec 2026 (Package A, browser playtest)

Source: QA report 20 Dec 2026 (New Levels test data, no base
Anomaly). No push/tag, tab layout unchanged, nothing taken from
experimental/dev/Cursor.

- **B-08 (HIGH, blocker):** toolbar preset defaulted to
  `clone` and overwrote inspector preset (quest box), so
  placing without selection failed. Default is now
  “Preset: Inspector (right)” (`value=""`); clone only on
  explicit selection, otherwise right preset applies. Clone without
  selection reports clearly what to do.
- **B-09/B-10:** placed objects list and inspector now update
  synchronously on click (optimistic place with
  pending entry + rollback on error; move/rotate applied locally,
  inspector/list sync immediately, rollback on backend error).
  Backend `objects` array is level-filtered; edited
  object is never quietly dropped from list via upsert.
  Undo/redo sync inspector/list and clear stale
  selection.
- **B-11:** “Undo applied” 3× per click was not triple undo,
  but `pollConsoleLogs` without in-flight guard: interval,
  undo, and autosave poll fetched with same `since_id` and
  appended entries multiple times. Now single-flight with
  one queued follow-up, dedupe by log ID and generation
  counter against clear races. Verified: one backend undo = one
  step = one log entry (unit test + live smoke).
- **B-03:** quest badge showed hardcoded 611/1,016/103 while
  campaign select and dialog list were empty without base configs.
  Badge now shows real backend counters; campaign select
  disabled in empty state with explanation, story/dialog/tips lists
  have honest empty states (“No dialogs found” + hint on
  settings/base path), dialog `preview` field used,
  truncation (250 of N) shown. `/api/quests/overview`
  also returns `base_data_available`, `dialogs_returned`, and
  `message_en`. Without base installation lists stay empty —
  correct, but now explained.
- **B-12:** at 1024×700 old breakpoint stacked sidebar/
  viewport/inspector in one column (viewport strip, absolute
  toolbar over map). Now row layout remains until
  760 px: narrower sidebars, toolbar from 1280 px in flow
  (scrollable, no overlay), HUD hidden, viewport with
  `min-width: 0`. Tab layout unchanged.
- **B-01:** start no longer blindly loads `l01_escape`. Level
  summary `available` flag decides: `l01_escape`
  if mounted, else first available level, else honest
  empty state without load attempt/404 toast. Unavailable levels
  marked in list as “not in mounted data”.
- **B-02:** LTX endpoint distinguishes `INVALID_LTX_PATH` (400,
  traversal) from `LTX_NOT_FOUND` (404, file missing in
  mounted data). Startup load attempt (`w_ak74.ltx`) is
  silent and shows honest status instead of error toast.
- **B-05:** OGF viewer shows empty state with path, reason, and next action instead of blank area;
  startup load attempt without error toast.
- **B-06:** mod import no longer offers cache/helper folders
  (`[MO2]_tex_cache`, `*_cache`, `overwrite`, separators) and
  no folders without game content; import endpoint rejects
  cache folders with `NOT_A_MOD`. Scan reduced from four
  `rglob` passes to one.
- **B-07:** grass label is “3D Grass (level.details): ON/OFF”;
  explanation (terrain splat does not change) in tooltip
  instead of contradictory button text.

Tests: 304 → **324 green** (20 new regression tests in
`tests/test_qa_fixes_20261220.py`), `node --check` for all
frontend files OK. Live smoke against New Levels test data
(127.0.0.1, server stopped afterward): overview reports only five
New Levels as `available`, quests overview honest
`base_data_available: false`, LTX `LTX_NOT_FOUND`, placement
place/move/rotate/undo/redo/delete on Promzone OK with exactly
one undo/redo log entry.

Open (deliberate, needs Nils/base installation): browser
verification of UI fixes on real image (default place,
1024×700 layout, inspector sync), base textures/FPS on
5600G APU, MO2 export and play-in-engine. B-04 from QA report
was not part of Package A.

## Package B: all.spawn / level.spawn read parser (20 Dec 2026, night)

Goal per night plan: make spawns, GVIDs, and transitions visible so
Promzone station base is not built blindly next to existing population.
**Read/display only — no spawn compiler, no
writing all.spawn in this package.** Tab layout unchanged,
no game data in repo, no push.

### Starting point (research in own code)

- There was **no** all.spawn/level.spawn parser: `/api/all_spawn/inspect`
  was a 503 stub (`all_spawn_compiler` in `UNAVAILABLE_FEATURES`),
  `/api/level_spawns/<level>` read only JSON caches and reported honestly
  “all.spawn/level.spawn are not parsed by this endpoint yet”.
- Present and reused: `spawn_catalog` (LTX section catalog,
  no spawn files), `index/game_graph_gvids.json` (GVID table only
  for 34 base levels, without New Levels), `ai_graph` (level.ai/LVID),
  db0 VFS (loose + packed files), spawn list/3D markers/patrol lines
  in UI.
- Test data New Levels 0.53 (outside repo, read-only):
  loose `gamedata/spawns/all.spawn` (119,963,756 bytes, full
  Anomaly 1.5.3 spawn file incl. New Levels), loose
  `levels/bunker_a1/level.spawn`, `level.spawn` for promzona/grimwood/
  poselok_ug/collaider packed in respective `*_levels.db0`.

### Format (empirically verified, details in module docstring)

`backend/spawn_parser.py` documents the format fully. Short form:
chunk stream (`u32 id, u32 size`, compression flag rejected instead of
guessed). all.spawn: chunk 0 header (version 10, spawn/graph GUID,
entity/level counters), chunk 1 ALife objects (21,623 records,
CSE serialization with section/name/position/angles, object_id,
spawn_id, game_vertex_id, level_vertex_id, flags, custom_data,
story_id), chunk 2 position records (146,624 × position+LVID+float,
**semantics unconfirmed** — only shape/counters checked, not interpreted),
chunk 3 patrols (16,633 paths, 31,354 points with name/position/LVID),
chunk 4 game graph (39 levels incl. promzona/grimwood/poselok_ug/
bunker_a1/collaider, 6,114 vertices with level assignment, LVID, local/
global position; edges/death points measured behind but
**not decoded**). level.spawn is a flat entity chunk stream;
`graph_point` entities have no ALife header there (they are
game graph vertices: Promzone 215 graph_points = 215 graph vertices) and
are reported honestly instead of invented GVIDs.
Level-changer destinations (dest_level, dest_graph_point, dest GVID/LVID,
position/angles) are decoded and validated against game graph:
**144/144 changers** in test data resolve to a target whose GVID
really belongs to named destination level. Unclear fields remain documented as
`*_raw`/unnamed instead of guessed (incl. chunk 2 semantics,
some wrapper/shape bytes, graph tail).

### Security / honesty

Spawn files are untrusted mod input: bounded reader,
file/entity/patrol/vertex/string caps, exact chunk consumption
(no silent partial parse), counter reconciliation header↔chunk↔records,
finite-float check. Every structural error is a `SpawnParseError`
with stable code + byte offset; API returns honest errors
(e.g. `ALL_SPAWN_NOT_FOUND` 404, parser codes 400) instead of empty
fake successes. No writes to originals, no materializing
into mount cache; loose `gamedata/` wins over `.db0` like in-game.

### API + UI

- `GET /api/all_spawn/inspect` (optional `?patrol_query=&patrol_limit=`):
  header/chunks, entities per level, section counters, changer counters,
  patrols, graph levels with GVID ranges, warnings, parse time.
- `GET /api/parsed_spawns/<level>`: level entities from all.spawn
  (level resolved via GVID→graph vertex) plus level.spawn-only
  entities (esp. graph_points), clearly tagged by `source`,
  incl. level changers, section counters, and patrols referenced by
  entities via `custom_data` (`path = …`) — no
  name-prefix guessing.
- `GET /api/level_transitions/<level>`: outgoing/incoming
  level changers with target GVID/LVID/position plus graph vertices of level.
- `GET /api/level_spawns/<level>` falls back to parsed data
  when no user/project spawn cache exists; existing cache
  (even empty, B01) always wins, `?source=parsed` forces
  parsed view. Existing save/cache semantics unchanged.
- UI (tab layout unchanged): spawn list shows GVID/LVID, changer target
  (`→ level`) and source; inspector/pick card show GVID/LVID or
  transition target; meta line names spawn source (“parsed
  all.spawn/level.spawn, read-only”) and transition count. Null GVID/LVID
  no longer falsified to 0.

### Real numbers (New Levels 0.53, read-only)

| Level | all.spawn entities | level.spawn total | thereof additional | Changers (all.spawn) | Graph vertices (GVID) |
|---|---:|---:|---:|---:|---|
| promzona | 759 | 971 | 216 | 4 | 215 (5345–5559) |
| grimwood | 597 | 617 | 246 | 3 | 164 |
| poselok_ug | 1,026 | 734 | 440 | 4 | 311 |
| bunker_a1 | 88 | 69 | 8 | 2 | 10 |
| collaider | 491 | 533 | 96 | 2 | 69 |

Promzone transitions: → l07_military (`mil_actor_start_from_tc`),
→ k02_trucks_cemetery (`tc_actor_start_from_military`), → collaider,
→ bunker_a1; incoming e.g. from collaider/bunker_a1. Largest
section groups in Promzone: lights_hanging_lamp 95,
zone_field_radioactive_average 74, breakable_object 55,
zone_mine_electric_average 53, inventory_box 35; plus 15 smart_terrain
and 11 campfire as existing population/infrastructure for the base.
Notable: grimwood/poselok_ug/collaider have **no** level changers in their level.spawn
(only in compiled all.spawn) — reading level.spawn only, their transitions are invisible.

### Performance (measured, this VM)

Parse all.spawn cold ≈ 0.74–0.82 s (120 MB, 21,623 entities,
16,633 patrols, 6,114 vertices); level.spawn 1–13 ms per level;
warm level payload ≈ 60–90 ms (summary build), warm inspect
≈ 10 ms. Result cache per file identity (path/mtime/size or
archive/offset/CRC); raw bytes > 16 MB not held alongside
parsed form.

### Tests

`tests/test_spawn_parser.py`: 19 new tests — synthetic fixtures
(all.spawn/level.spawn/graph_point/changer/patrols), broken
input (empty, garbage, chunk overrun, compressed chunk, counter
mismatch, unterminated strings, inf position, record ID mismatch),
deterministic mutation fuzzing (300 cases: only parse or
`SpawnParseError`, never crash/hang), service behavior (loose before
db0, missing/corrupt files, level.spawn-only fallback, invalid
level names), server route `?source=parsed` against response cache
(live smoke finding) and env-gated real-data test
(`ANOMALY_STUDIO_SPAWN_TESTDATA`, read-only; passed with New Levels).
Full suite: 324 → **343 green** (1 env-gated skip without test data).
Live smoke against 127.0.0.1 (server stopped afterward): inspect 200
(21,623 entities), parsed Promzone 975 spawns/4 changers, Grimwood
via level_spawns fallback 843 spawns, transitions Promzone 4 out/
4 in/215 vertices, Promzone cache (empty) wins without
`?source=parsed` as intended.

### Limits / open points

- No write/compile of all.spawn or level.spawn (deliberately
  not part of Package B); parsed spawns marked read-only in UI,
  editing still via project cache.
- Class-specific CSE tails (except level changer) remain opaque:
  smart terrain/zone/NPC details only via custom_data/section,
  not field-decoded.
- Chunk 2 (146,624 position records) and graph tail (edges/
  death points, ~107.6 MB) measured but not interpreted.
- Patrols have no GVID; level assignment only via
  custom_data references from entities, not via names.
- Browser verification of UI display on real image still pending
  (like Package A; headless limit), likewise test on Nils’ base installation
  (all.spawn may be packed not loose — VFS path tested,
  but not on real base archives).

### What is possible now for base/quests

Existing population is visible: smart terrains, campfires,
zones, changers, and graph vertices per level with real GVIDs/LVIDs and
positions — Promzone station base can be planned against 759
existing entities, 15 smart terrains, and 4 transitions instead of
blindly. Quest/dialog validators can check GVID/LVID and
changer targets against real graph. Next step
toward base: evaluate Promzone station surroundings from parsed data
(smart terrains/campfires/patrols in station area,
free GVIDs/LVIDs for new spawns), then build base showcase
with Studio (Package C).
## Package C: Promzone station base as showcase (20 Dec 2026, night)

Full docs: `docs/promzone-base.md`. Summary: The station is
`prom_9` (“Yuzhniy train station”, -154.1/-28.5/22.1, GVID 5401,
LVID 165511) and already had Freedom simulation, 3 campfires,
5 animpoints, 2 camp zones, surge hide, and guard/surge patrols.
The base adds a Loner occupation (trader, mechanic,
3 camp stalkers, 2 guards on existing guard points,
1 patrol; 7 objects incl. new east-yard campfire, personal
crate, 3 sleep spots, workbench), 4 repeatable daily quests
(artifact, mutant hunt, supply run, bounty) + 1 main quest
(arrival/trader crate), dialogs EN+RU, simulation hook via
DLTX (`stalker_sim_squad_novice` additionally in prom_9), task/
dialog/profile registration via DLTX pattern from New Levels.
Built via placement/project/dialog bundle/smart terrain/
validator APIs (`backend/promzone_base_service.py`,
`tools/build_promzone_base.py`), project `prom_station_base`,
validated export outside repo (`/tmp/promzone-base-export`,
17 files, gate green, no game data). No all.spawn writing,
no push/tag, tab layout unchanged.

Gate fixes with tests: `gvid_check` fake-passed unknown levels
(fallback range 0–65535) — now honest “unverifiable” warning,
errors only when GVID of another known level; quest ZIP export
checked references against `l01_escape` instead of active level;
Lua spawn generator keys storage now by story_id not
placement UUID (rebuild otherwise duplicated base in savegame).
Tests: 343 → 359 green (16 new in `tests/test_promzone_base.py`).

Open/honest: not tested in engine (DLTX registration,
tm scan, simulation merge, beh routines, ordered task binding,
sleep spot use, trader inventory are pattern-copied);
no new patrol paths/smart terrain entity without all.spawn
compiler; trader/mechanic without respawn; mechanic repair
dialog ID not verifiable and therefore not registered;
escort quest omitted without verified pattern.
Next step: playtest on Nils’ installation (New Levels +
base export), then balancing and possibly simulation squads for
trader/mechanic instead of Lua spawns.

## Package D: Browser retest, performance, export hardening (20 Dec 2026, night)

### Browser retest of Package A fixes (headless Chromium, SwiftShader)

Screenshots: `~/workspace/your_files/playtest-2026-12-20/retest/`
(01-start-b01 … 09-layout-1024x700-b12). Server only 127.0.0.1,
stopped afterward. SwiftShader is slow (screenshots ~50 s,
Promzone load wait in browser 92 s incl. software rendering;
not comparable to Nils’ 5600G APU).

| Bug | Result |
|---|---|
| B-08 default place without selection | **PASS**: “Place on Terrain” with toolbar preset “Inspector (right)” places quest box `quest_case_01_d419ea77` (05), no clone toast |
| B-09 list after place/move | **PASS with new finding N-01**: list immediately “Placed Objects (1)”, after move in sync (2/−22.928/−22). But: one old QA object (`medkit_31d23b23`, backend state from Package A) appeared in list only after first place — on level load it showed (0) although object existed server-side. Not fixed, documented |
| B-10 inspector after move/rotate | **PASS**: position immediately 2/−22.928/−22, rotation immediately 0/45/0 (06/07) |
| B-11 undo exactly 1× | **PASS**: console log API shows exactly one entry “Undo applied: Transform 3D object …” (id 5); UI read delayed only by SwiftShader async (08/09) |
| B-03 quest/dialog empty states | **PASS**: “No campaigns — base-game configs not mounted”, “No dialogs found.”, honest “0 Quests \| 0 Dialogs \| 1 Tips” (02/03). Note: QA run saw 611/1016 because base configs were mounted then; with pure New Levels data 0 is honest |
| B-12 layout 1024×700 | **PASS**: no horizontal overflow (scrollWidth=1024), toolbar wraps above canvas (599×272), no overlap (09). Canvas stays small — usable, not comfortable |
| B-01 start without 404 toast | **PASS after remainder fix**: previously silent 404 on `weapons/w_ak74.ltx` + console error on start; now default OGF/LTX load only when in mounted lists, else honest empty state without fetch. Retest: 0 responses ≥400, 0 page errors, no toast (01) |

Cleanup: test object removed via delete (log id 6); old
QA medkit left untouched.

### Performance (measured, this VM, New Levels 0.53, Promzone)

Payloads of one level load: geometry **230,059,740 B**
(4,316,032 verts, 14,229,843 indices, 4,743,281 tris, 256 groups),
CFORM **111,345,164 B**, atlas PNG 2,508,927 B, terrain splat
3,685,848 B, AI (25k nodes) 670,988 B — total ≈ **348 MB** per
level change through browser+GPU upload. That is the real
load-time driver, not API latency.

| Endpoint | cold | warm before | warm after |
|---|---:|---:|---:|
| `/api/level_geom/promzona` | 11.8 s (HTTP) / 4.7 s (build in-process) | 287 ms | 211 ms (transfer) |
| `/api/level_cform_bin/promzona` | 1.44 s | 1,044–1,320 ms | **111 ms** |
| `/api/level_ai/promzona` | 787 ms | 602–891 ms | **62 ms** |
| Atlas | 1.61 s build, 30 ms disk cache | 1–4 ms | 2–3 ms |
| `/api/parsed_spawns/promzona` | 935 ms (incl. all.spawn parse) | 63 ms | 67 ms |
| `/api/level_transitions/promzona` | 57 ms | 55 ms | 58–66 ms |
| `/api/overview`, quests, settings, projects | 3–23 ms | 0–2 ms | 1–2 ms |

Memory: server RSS 36 MB start → 483 MB after geometry+spawns →
**900 MB** with geometry (230 MB) + CFORM cache (111 MB) +
all.spawn parse. Honest cache trade-off; budgets limit it.

Causes/fixes (no behavior change, with tests):

1. **`resolve_level_dir` rescanned every call** (~0.57 s):
   mount fast path required a `terrain/` directory that
   addon levels like Promzone lack (`terrain_*.dds` files).
   Every geom/CFORM/texture/AI request paid the rescan.
   Fix: in-process memo of mounted levels, key incl.
   mount version, invalidation on VFS reload; level change
   no longer clears memo (`invalidate_caches(exclude=…)`).
   Warm: 0.57 s → ~0 ms.
2. **CFORM payload never cached** (111 MB, >1 s rebuild per
   request). Fix: LRU cache with 256 MB byte budget, key =
   file identity (path/mtime/size).
3. **Geometry cache**: “max 4 entries then clear all” could
   pin ~1 GB and evicted warm levels. Fix: 512 MB byte budget
   + LRU; oversized payloads served uncached + logged.
4. **Atlas cap was silent**: Promzone has **575 textures, only 256
   fit in 16×16 atlas; 319 textures (398,100 indices,
   ≈132,700 tris) missing including geometry** in view. Now
   honest: server log, `MEM_LEVEL_GEOM_TEX_STATS`,
   `X-Studio-Geom-Textures` header and toast+console warning in UI.
   Cap itself remains (larger atlas = separate package).

Not done, documented as plan:

- **Draw calls**: 1 mesh with 256 material groups = 256 draw calls
  + 256 individual 128 px canvas textures. The `aTile` attribute
  (8 B/vertex, 34.5 MB of payload) is already sent but
  unused: one atlas shader with `aTile` would yield 1 draw call
  and 1 texture. Shader risk → separate package with visual check.
- **Payload reduction**: normals (51.8 MB) as Snorm8, `aTile`
  as Uint16 pair, index compression or binary streaming would
  change format (magic versioning needed).
- **`level_change` invalidation** still clears geometry/
  texture/CFORM caches (B17 protection): switching back to a level
  rebuilds (~5–12 s cold). Caches are level-keyed; excluding them from
  level change needs audit of all texture cache keys first.
- Transitions/parsed spawn summaries rebuild per request
  (~60 ms warm) — response cache with file identity would be
  next small step.

### Export hardening (MO2, base project `prom_station_base`)

- Gated export to test folder outside repo
  (`~/workspace/your_files/promzone-base-mo2-test/`, with
  `--all-spawn` read-only): **ok, 17 files, 84 KB**, gate errors
  none; warnings honest (GVIDs 5396/5397/5402/5403 not verifiable against
  bundled graph, smart terrain GVID 0 →
  parser GVIDs). Graph validation 22 nodes/30 edges, 0 errors;
  reference gate 5/5 checks. Result byte-identical to
  Package C export (`promzone-base-export/`).
- MO2 zip from that (`promzone-station-base-mo2-test.zip`, 13,719 B,
  18 entries): `gamedata/` at zip root + `meta.ini`, `testzip`
  ok, no game data binaries (.ogf/.dds/.db0/.spawn/.geom).
- Write target gate honest: `/etc/…`, `/` and `$HOME` refused with
  reason.
- Not tested: import into real MO2 / engine (Nils’ installation).

### Tests

`tests/test_level_geometry_cache.py`: 17 new tests (byte budget/
LRU, oversized, file identity, ensured memo incl. miss on
missing files, selective invalidation, atlas cap honesty,
start without 404). Full suite: 359 → **376 green** (1 env-gated skip).
One parallel stress test flaked once under browser load, green
alone and on rerun.

### Open points / next step

N-01 (stale placed objects visible only after first place),
atlas cap 256 (319 Promzone textures missing), payload 348 MB per
level, draw call/shader package, `level_change` cache audit,
playtest on Nils’ installation (base textures, FPS on 5600G,
MO2 import, engine). Next step: fix N-01 (load placed objects
on level load from backend) or atlas/draw-call package —
foundation is honestly measured after Package D.

## Package E: N-01 fix + multi-page atlas/aTile shader (20 Dec 2026, night)

### N-01: placed objects on level load

Cause: Init fetch of placement list used default level
(`l01_escape`), and `loadLevel3DInner` never refetched the list for loaded
level — backend objects (e.g. old QA medkit on
Promzone) appeared only after first place because that response
brought the real list. Fix: level load calls
`refreshPlacedObjectsForLevel(levelName)`; refresh has
stale guard (late response from abandoned level does not
overwrite current list) and clears selection absent in new level; init uses same path.
Live verified (headless): list shows right after Promzone load
“Placed Objects (1)” with `medkit_31d23b23`, without place.

### Atlas: options and decision

Starting point (Package D): Promzone 575 textures, 256 in 16×16 atlas
(2048², 128 px tiles), 319 textures with 398,100 indices
(≈132,700 tris) missing including geometry; frontend split atlas
into 256 canvas textures/material groups = 256 draw calls.

Weighed: (a) 32×32 grid with 64 px tiles in 2048² — complete,
but half tile resolution = visible quality loss, rejected.
(b) One 4096² atlas (32×32×128 px) — same tile quality but
89 MB GPU texture, `aTile` grid in C extractor hardwired to 16×16/8 bit
(C change + DLL rebuild needed), weaker GPU
compatibility. (c) Texture array — three r128 has no
`DataArrayTexture`. (d) **Chosen: multi-page atlas** — each page
is the previous 2048² atlas (256 textures), levels with more
textures get more pages (`?page=N`, cap 8 pages = 2,048
textures; above that still honestly dropped/reported). C
extractor unchanged: it gets page-local
tile index and emits page-local `aTile`. Frontend: one
`MeshLambertMaterial` per page (Promzone: 3) instead of per texture,
shader via `onBeforeCompile`: `fract(uv)` in tile,
`textureGrad` with derivatives of unfolded UV (no
seam explosion), gradient clamped to ~LOD 5 against
neighbor tile bleeding, half-texel inset. Alpha flag of groups
unified on same heuristic that picks RGBA vs RGB in atlas —
so `alphaTest 0.35` per page is exact
(opaque tiles alpha 255, cutout tiles keep mask).
Picking (`faceIndex` → group meta) unchanged; group meta
now also carries `page`.

### Numbers before/after (Promzone, this VM)

| Size | before | after |
|---|---:|---:|
| Textures kept | 256/575 | **575/575** (3 pages) |
| Missing tris | ≈132,700 | **0** |
| Geometry payload | 230,059,740 B | 239,462,848 B (+4.1%) |
| Verts / indices | 4,316,032 / 14,229,843 | 4,507,812 / 14,627,943 |
| Atlas PNG total | 2,508,927 B (1 page) | 5,598,072 B (2.51+2.48+0.61 MB) |
| Draw calls (browser, overview) | 261 | **8** |
| GPU textures (`renderer.info`) | 257 | **4** |
| Rendered tris (overview) | 4,900,022 | 5,032,722 (+132,700) |
| Geometry build cold (in-process) | 2.68 s | ≈3.8 s |
| Server RSS (measurement process) | ≈1,041 MB | ≈1,069 MB |

All five New Levels levels now complete (0 dropped):
grimwood 181 textures/1 page, poselok_ug 678/3, bunker_a1 105/1,
collaider 469/2, promzona 575/3. Honest cost: payload +9.4 MB,
atlas transfer +3.1 MB, GPU texture memory est. ~67 MB
(3 pages with mips) vs ~44 MB (atlas + 256 tiles), cold
geometry build ~1.1 s slower (more buckets/group JSON),
atlas cold build per page ~0.3–4 s (then disk cache `v10`).
Browser load time headless (SwiftShader, single values, noisy):
12.5–19.4 s before, 24.8 s after — not claimed as regression
but no load-time win either; win is
completeness + draw calls/textures. `aTile` (8 B/vertex) now
used instead of only shipped.

### Visual check

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-e/`
(before/after × overview/station/rookie, same cameras, server
only 127.0.0.1, stopped afterward; 0 page errors, 0 responses ≥400).
After: visibly more trees/structures (incl. radar area in
overview, tree groups at station and rookie area), station
and foliage without holes, no obvious bleeding discoloration;
canvas pixel diff 6.4–8.3% (new geometry + LOD clamp).
Existing white rectangles in rookie image were already there
(not Package E artifact). SwiftShader ≠ Nils’ 5600G: FPS and
bleeding/shimmering on real GPU remain playtest items.

### Tests

`tests/test_paket_e_atlas.py`: 9 new tests (N-01 wiring +
backend list behavior, page constants, page-local tile index,
atlas page slicing/limits, server `?page=`/header, shader
wiring, no canvas slicing); Package D cap test updated for
page semantics. Full suite: 376 → **385 green**
(1 env-gated skip).

### Open points / next step

Payload remains load-time driver (~348 MB per level change
now rather ~360 MB): normals as Snorm8, `aTile` as
Uint16 pair or index compression need format versioning.
LOD clamp may shimmer on real GPU from distance —
possibly tune value (currently ~5) on playtest. Next step:
playtest on Nils’ installation (FPS/image on 5600G, base textures
with possibly >2,048 textures per level) or payload format
package.

## Package F: Payload format GEO3/CFR2 + load time (20 Dec 2026, night)

### Measurement before (Promzone, New Levels 0.53, this VM)

Geometry GEO2 **239,462,848 B** (4,507,812 verts, 14,627,943
indices, 575 groups, 7,515 draws): positions Float32×3 54.1 MB,
normals Float32×3 54.1 MB, UVs Float32×2 36.1 MB, `aTile`
Float32×2 36.1 MB, indices Uint32 58.5 MB, group JSON 0.64 MB.
CFORM CFRM **111,345,164 B** (2,148,734 verts, 3,735,968 faces):
positions 25.8 MB, colors Float32×3 25.8 MB, indices 44.8 MB,
materials/sectors each Uint16 14.9 MB. Together 350.8 MB, with
atlas (5.6 MB), splat (3.7 MB) and AI (0.67 MB) ≈ 360 MB per
level change. Waste, honestly measured: no
unreferenced vertices (both payloads 100% referenced);
normals are unit vectors, `aTile` only 16 values 0–15,
CFORM colors in 0.10–0.94, UVs are SHORT2 at source
(range −32…33), and each draw has at most 12,308 vertices
(all five New Levels levels ≤ 12,308) — global Uint32 indices are
oversized for that. zlib-1 would squeeze GEO2 to 82.1 MB,
but costs ~2.9 s CPU per build and saves neither GPU upload nor
browser memory; therefore format quantization instead of transport
compression.

### New format (versioning + backward compatibility)

**GEO3** (magic `0x334F4547`, 20 B header with flags): positions
Float32×3 (picking precision kept), UVs Int16×2 scale 512
(error ≤ 1/1024 ≈ 0.125 px in 128 px tile, shader rescales),
normals Int8×3 normalized (error ≤ 1/254), `aTile` Uint8×2
(exact), indices per draw local Uint16 (flag bit 0; frontend
expands via draw metadata) with Uint32 fallback when a
draw has > 65,536 vertices or extractor discarded indices
(metadata ranges then not exact). **CFR2** (magic
`0x32524643`, same 60 B header): colors Uint8×3 normalized
(error ≤ 1/510), rest unchanged. Packed in C
(`pack_f32_s8/u8/s16`, `pack_indices_local_u16` in `fast_cform.c`,
new symbols; `.so` rebuilt) — pure Python would need many seconds for ~50M
values and backend is stdlib-only. Old
`fast_cform.dll`/`.so` without symbols still serves GEO2/CFRM;
`frontend/payload_decode.js` decodes both generations by magic,
validates every length against header (caps like backend) and
throws clear error on broken payloads instead of rendering garbage
(geom error → honest toast + CFORM building fallback,
CFORM error → load error as before). Note: `fast_cform.dll`
(Windows) not rebuilt yet — legacy
fallback until someone compiles DLL with new symbols.

### Numbers before/after (Promzone)

| Size | before | after |
|---|---:|---:|
| Geometry payload | 239.5 MB | **124.6 MB** (−48%) |
| CFORM payload | 111.3 MB | **92.0 MB** (−17%) |
| Geom + CFORM | 350.8 MB | **216.6 MB** (−38%) |
| incl. atlas/splat/AI | ≈ 360 MB | **≈ 227 MB** |
| Build cold (geom+CFORM, in-process) | 2.5–2.7 s | 2.3–2.7 s (same) |
| Peak RSS measurement process | 1,069 MB | **910 MB** |
| Draw calls / tris (browser) | 8 / 5,032,722 | 8 / 5,032,722 |

All five levels: geometry grimwood 107.8→56.2 MB, poselok_ug
317.7→165.1 MB, bunker_a1 12.9→6.8 MB, collaider 87.4→45.6 MB;
CFORM 37.9→30.8 / 149.5→123.6 / 5.6→4.6 / 38.2→31.5 MB. Cache
budgets (512/256 MB) now hold correspondingly more warm
levels. Browser load time headless (SwiftShader, single values, noisy):
15.7 s before, 21.9 s after — no load-time win claimed,
SwiftShader software rendering dominates and swings heavily
(Package E measured 12.5–24.8 s for same level). Actual
decode work is small: geom 86 ms incl. expansion of 14.6M
local indices, CFORM 31 ms (`window.__payloadDecodeMs`); saved
are 134 MB transfer + GPU upload per level change, to be shown on
real GPU/hardware.

### Visual check

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-f/`
(before/after × overview/station/rookie, same cameras as
Package E, server only 127.0.0.1, stopped afterward; 0 page errors,
0 responses ≥ 400). Payload sizes confirmed in browser
(geom 124,558,538 B, CFORM 92,006,560 B). Canvas pixel diff: mean |Δ| 0.03–0.07, only 0.05–0.08% of
pixels > 8 (overview/station/rookie) — quantization not visible;
station/foliage/textures unchanged, no holes, no
color shift.

### Tests

`tests/test_paket_f_payload.py` + `tests/payload_decode_node_test.js`:
12 new tests — GEO3/CFR2 header/flags/sizes, local indices,
Uint32 fallbacks (large draw, discarded indices), clamp/NaN of
packers, legacy layouts without packers, Python encode → Node decode
roundtrip both generations with error budgets (normals 1/254,
UV 1/1024, colors 1/510, `aTile`/indices exact), broken payloads
(wrong magic, absurd counts, wrong category sum, truncation)
rejected by frontend decoder, wiring in `index.html`.
Full suite: 385 → **397 green** (1 env-gated skip).

### Open points / next step

Positions remain Float32 (geom 54.1 MB + CFORM 25.8 MB):
Int16 quantization against BBox would give ~1.8 cm step and
−40 MB, but affects picking/terrain snap — separate package with
playtest. CFORM indices (44.8 MB) would need delta/varint encoding
with decode cost in browser. Group JSON (0.64 MB, 85 B/draw)
is negligible. Rebuild `fast_cform.dll` for Windows so
GEO3/CFR2 is served there too. Next step:
playtest on Nils’ installation (load time/FPS on 5600G, image) or
position quantization.
## Package G: Quest blueprint logic + editor capabilities (20 Dec 2026, night)

### Current state (honestly measured)

Quest graph today: node cards with exactly one IN and one
OUT pin (no typed event/condition/action pins like UE5),
drag or two-click wiring, auto-layout (tree/flow), 24 px grid
snap, undo/redo via the one Studio history. Connecting writes
`+<id>_done` in `on_complete` of source node and `{+<id>_done}` in
`cond_0` of target node. Inspector: templates, guided builder
(archetype/giver/smart terrain/item/reward with datalists),
quest item via XYZ or 3D pick, manual
target/condlist/on-complete fields. Compilation: LTX block +
string tables (EN/RU) on save, export as MO2 zip; no
Lua quest code, no info portion producer check.

Validator (`validate_quest_or_dialog_graph`) could until now:
dangling edges, dialog orphans from `phr_0`, softlock cycles without
terminal, unbalanced `{}`/`%%` — but only in fields
`target_functor/cond_0/on_complete/precondition/action`, while
campaign nodes use `target/cond` (half the graph unchecked).
Crucially: it ran only from debug console/selftest
(`quest.validate`), never live in the graph — errors invisible when
wiring. No reference check against placed
objects/NPCs/places, no simulation (the “quest runtime simulator”
is only a state string per quest ID in console).

3D editor today (screenshot `04-editor-tab-overview.png`):
TransformControls gizmo (move/rotate/scale, axis lock, grid/
angle snap 0.5 m/15°, normal/vertex AI snap, ground snap),
layer menu (terrain/buildings/water/trees/bushes/fake walls/AI/
spawns/logic zones/patrols/wireframe), level and spawn search/
filter, spawn list + inspector attributes (name/section/visual/
position/rotation/GVID/LVID), quick spawn presets, multi-select,
clone, undo/redo, zone 3D director for trigger/waypoints. Missing
vs Eden: own layers/groups for placed objects,
search/filter over placed objects (spawns only), trigger/
zone attributes in inspector, quest binding from 3D tab.

### Implemented step: live validation + object binding + simulation

Backend (`backend/v010_core_service.py`):
- `extract_quest_references`: world references from condlist functors
  (`actor_has_item`, `talking_to_actor`, `dist_to_smart_terrain_le`,
  `squad_exist`, `create_squad` incl. target smart, `actor_on_level`,
  `remove_item` …), plain target tokens (`{=…} giver, smart`) and
  guided fields (`target_smart/giver_id/item_section`).
- Validator new: duplicate/missing node IDs, self-loop warning,
  isolated nodes (custom = WARN, base side task = INFO so
  vanilla campaigns are not flooded with warnings),
  condlist syntax in all field spellings incl. `()`.
- Binding integrity: `bound_object_id`/`bound_ref` of a node
  checked against sent register (`placed_objects` +
  `spawn_refs` + `known_refs`); deleted object =
  `MISSING_BOUND_REFERENCE` (ERROR). Functor references reported with
  `resolved` flag and only become errors when `refs_complete` —
  partial register (only placed objects + current level) must not
  report missing base NPCs.
- Simulation preview in result: deterministic play order
  (Kahn from roots, declaration order as tiebreak), roots,
  terminals, cycle nodes appended and marked instead of
  dropped; per step the node’s references.

Frontend (`frontend/studio_pro_tabs.js`, tab layout unchanged):
- Validation badge in quest toolbar + expandable panel:
  errors/warnings visible immediately, click entry
  selects node, simulation order below.
  Re-validation debounced (500 ms) after every graph change
  (connect/disconnect, new node, inspector typing in guided
  and manual fields), signature-guarded against render loops.
  Error/warn nodes get red/amber border + marking.
- Inspector: “Bind to Placed Object / NPC / Place” picker
  (placed objects + level spawns). Binding fills by type
  giver/smart terrain/item, regenerates target/condlist, shows
  “🔗 Bound: …” on node card, undoable and persisted on save
  (`bound_object_id/bound_ref` + guided
  fields; backend saves payload keys, empty values delete).
- Honest limit: spawn binding references spawn name of
  current level; level change may flag as missing —
  intentionally visible instead of silently wrong, but a
  cross-level register (all.spawn) would be cleaner.

### Visual check

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-g/`
(headless Chromium/SwiftShader, server only 127.0.0.1:8791, stopped
afterward; 0 page errors, 0 responses ≥ 400). Without base installation
no campaigns — two custom nodes created locally (not
saved), connected, bound to browser-seeded placed object
`prom_trader` (no persistence, visual check only):
`01` validation OK + bound chip + simulation order,
`02` broken condlist → immediately 1 error, red node, panel entry,
`03` bound object removed → `MISSING_BOUND_REFERENCE`,
`04` 3D editor tab (gizmo/layer/snap/search/inspector) unchanged.

### Tests

`tests/test_paket_g_quest_blueprint.py`: 14 new tests —
reference extraction (functors, plain targets, `create_squad`,
guided fields), duplicate/missing IDs, self-loop, isolated
custom vs base nodes, `target/cond` syntax check,
binding present/deleted, functor references only when
`refs_complete`, simulation order/cycle, broken payloads,
frontend wiring. Full suite: 397 → **411 green**
(1 env-gated skip; flakes this night: one parallel
stress test once ConnectionReset, one full run segfault in
native part — reruns all green).

### Open points / next step

Typed pins (event/condition/action separate, connection only
between compatible types) is the real UE5 step —
needs node schema with pin definitions and migration of
existing IN/OUT edges. Then: info portion producer check
(`{+info}` without producer), cross-level reference register
from all.spawn (then `refs_complete` honestly settable), search/filter/
groups for placed objects in 3D tab, binding from
3D inspector (“bind quest to this object”). Simulation
is still order+references, no playthrough with
info portion state.

## Package H: Typed quest pins + reference register (20 Dec 2026, night)

### Schema v2 (UE5 step, backward compatible)

New module `backend/quest_pin_schema.py`: three pin types for the
three signal kinds X-Ray quest logic actually has — **Event**
(amber, info portion: `+<id>_done` / `{+<id>_done}`, exactly what
old IN/OUT wiring always compiled), **Condition**
(green, condlist gate `{=functor(...)}`) and **Action** (purple,
effect: `%=give_task(...)%`). Each node exposes 6 pins
(`event/condition/action` × in/out) with `active` flag from
fields; dialog phrases show only event pins in UI because
dialog XML has no condlist/on-complete fields to compile.
Compatibility: only same type connects (one info portion
is not a predicate, an effect is not a boolean).

Migration (`migrate_edge`/`migrate_graph`, lossless, input not
mutated, all original keys kept): untyped legacy
edges → event, `label: give_task` → action, `story_flow`/`next`
→ event, old pin names `IN`/`OUT` → `event_in`/`event_out`,
half-typed edges supplemented from existing side,
unknown labels kept and flagged in migration report
(fallback event instead of data loss). Campaign and
dialog graphs (`quest_logic_service`) now served as schema v2;
validator migrates before every check so
base campaigns, custom quests, and Promzone base (22 nodes,
30 edges) load/validate unchanged. Validator result carries
`pin_schema`, `pin_migration`, `migrated_edges`, `node_pins`.

Validator new: `INCOMPATIBLE_PIN_CONNECTION`, `UNKNOWN_PIN`,
`PIN_DIRECTION_MISMATCH`, `PIN_TYPE_MISMATCH` (ERROR),
`DUPLICATE_TYPED_EDGE` (WARN; event+action parallel between
same nodes allowed). Plus info portion producer check
(`INFO_WITHOUT_PRODUCER`): `{+info}` without producer in graph is
WARN on custom nodes, INFO on base nodes (their infos
legitimately come from dialogs/scripts outside graph);
producers/consumers in `info_portions`.

### UI (tab layout unchanged)

Node cards carry Ev/Co/Ac chips left (IN) and right (OUT) in
type color (event chips keep legacy classes
`bp-pin-hit-in/out` for QA/selftest). Edges are type-colored,
parallel typed edges get Y-offset per type
so they do not overpaint. Incompatible connections are
**prevented**, not only warned: while dragging only
same-type counterpart pins light up, incompatible dim, live line turns
red over wrong pin, drop/two-click on wrong
pin aborts with toast (“Incompatible pins: Action output cannot
connect to Condition input …”). Compilation per type: event as
before (info tokens), action writes `%=give_task(<target>)%` in
`on_complete`, condition copies `{...}` groups from source into
target condlist — without source condition connection is
honestly refused instead of drawing fake line. Inspector:
pin type choice when linking, typed unlink pills,
right-click chip disconnects only that type. Honest limit:
disconnect still removes only edge, not compiled
tokens in condlist/on-complete (old behavior, now same for all three
types) — token rollback is a separate step.

### Cross-level reference register from all.spawn

`spawn_data_service.reference_registry()`: all entity names/
sections, smart terrain names, game graph levels, patrol names and
story IDs across **all** levels (New Levels test data: 21,623
entities, 18,724 names, 554 smart terrains, 39 levels, 16,633
patrols, parse ~0.8 s, cached). `validate_graph` enriches
payload server-side (caller registry/`use_spawn_registry:false`
always wins); `GET /api/all_spawn/reference_registry` returns
summary. Thus bindings to spawns on other
levels resolve instead of counting as deleted.

Crucial honesty fix: `refs_complete` is now
**per reference kind** (`refs_complete_kinds`). all.spawn proves
only `smart_terrain` and `level` — NPC character IDs
(`esc_2_12_stalker_wolf` provably not in all.spawn),
item and squad sections live in configs/simulation. Missing smart terrain is therefore a real
`MISSING_REFERENCE` ERROR, missing NPC ID stays
“unresolved, not error”. Completeness applies only on clean
parse: parser warnings (GUID/level count mismatch, unknown
chunks, missing graph) or entities without resolved level
downgrade register to incomplete, with reasons in
`incomplete_reasons`. Validation panel shows register status
and migration line. Side fix: parallel
`validate_graph` requests parsed 115 MB all.spawn simultaneously
and hit timeouts — cold parses now serialized per
lock (parallel stress test green again).

### Visual check

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-h/`
(headless Chromium/SwiftShader, server only 127.0.0.1:8792, stopped
afterward; 0 page errors, 0 responses ≥ 400). Three custom nodes
created locally (not saved): `01` Ev/Co/Ac chips, event
(amber) + action wire (purple), validation OK, register line
(21,623 entities/39 levels, complete only for smart_terrain+level),
`02` action OUT → condition IN prevented by two-click (red
toast, no edge created), `03` condition wire (green,
parallel to event/action with offset) plus missing smart terrain
→ immediately `MISSING_REFERENCE` ERROR on node.

### Tests

`tests/test_paket_h_typed_pins.py`: 22 new tests — schema/
compatibility matrix, active pins, migration (legacy/labels/
unknown label/typed/half-typed/no mutation),
Promzone graph (22 nodes) still validates, campaign/dialog
labels, incompatible/unknown/wrong pins, parallel typed
edges + duplicate warning, info producers (custom WARN vs base
INFO), register completeness per kind (missing smart = ERROR,
missing NPC ID ≠ ERROR), downgrade on warnings/unresolved
entities, honest “unavailable”, caller registry wins,
cross-level binding, frontend wiring. Full suite:
411 → **433 green** (1 env-gated skip). Flakes in this package:
two full runs segfault in native Package F part (single test
green, rerun all green), one parallel timeout before
parse lock fix.

### Open points / next step

Disconnect does not roll back compiled tokens (see above). Pins are
derived, not persisted as own node definitions —
real condition/action nodes as own node types (instead of
pins on quest nodes) would be next UE5 step but needs
compile model for standalone logic nodes. Register
proves NPC/item/squad only with config index (character/item/
squad sections from LTX configs) — then those kinds can join
`refs_complete_kinds`. Search/groups for
placed objects and binding from 3D inspector remain open
(Package G). Simulation is still order+references, no
playthrough with info portion state (producer data now
in `info_portions`).

## Package I: Editor search/groups + 3D binding + simulation playthrough (20 Dec 2026, night)

### Search/filter + groups for placed objects

3D tab (placement bar right, tab layout unchanged): multi-token
search over name/ID/section/type (category)/group/mesh/story ID/
level, group filter dropdown with counters (incl. “Ungrouped”),
list grouped with `optgroup` headers and
“(filtered of total)” counter. “Hide non-matching in 3D” is the
layer filter: non-matches hidden in viewport (not
deleted). Groups persistable: new `group` field on
placed object (backend `handle_placement_action`, place +
update, validated: string, max 64 chars, rejection without mutation/
undo consumption; autosave/project state carries it). “Set Group”
assigns group to selected object (undoable via
placed history), new placements take field value.
Spawn search left now also multi-token (name/section/visual/
story ID/source). Honest limit: groups are flat label
per object, no nested layers with own visibility/
lock; layer filter is session-scoped, not persisted.

### Quest binding from 3D inspector

“Quest Binding” box in placement bar: for selected
placed object (or selected level spawn) shows bound
quest nodes (click opens node in quest tab) and binds chosen
node directly to selection. Shared binding core
(`applyQuestBinding`) for quest inspector picker and 3D box: sets
`bound_object_id/bound_ref` and fills by type
giver/smart terrain/item, undoable, live validation runs immediately.
Honest limit: target/condlist regenerated by guided builder
in quest inspector — toast says explicitly (“open the
quest inspector to regenerate target/condlist, then Save”),
instead of claiming matching condlist. Without loaded graph
box says so instead of looking empty.

### Simulation playthrough with info portion state

Validator (`validate_quest_or_dialog_graph`) now plays graph
through: fixpoint over declaration order, a node
fires when all `{+info}` gates from already fired nodes
are granted and no `{-info}` gate violated; firing grants
own `+info` portions. `{-info}` nodes planned preferentially each round
(they may legitimately run before producer,
otherwise order reported false blockage). Result in
`simulation.playthrough`: step sequence with waits/grants, blocked
nodes with `waiting_for`, producers (`waiting_producers`) or
`blocked_external` for infos without producers in graph. External
infos block strictly; `simulation_assume_external` (checkbox in
panel) counts them as granted and is labeled as assumption
(“assumed, not proven”), never silently. Panel shows
▶ steps/⛔/🌐 blocks clickable, badge counts “Sim: N blocked”.
Side fix: `info_portion_flow` missed consumers after
first in a group (`{+a_done +b_done}` — only first info
had `{`); now parsed group-wise, incl. `{-info}`.
Limits: one possible order, no interleavings; action
wires (`give_task`) and functor conditions (`{=actor_has_item}`)
not simulated — info portion state only.

### Disconnect rolls back compiled tokens

New pure module `frontend/studio_quest_wire.js` (Node-tested
like `studio_history.js`): connect compiles as before but records
provenance on edge (`edge.compiled`: which tokens the wire *added*).
Disconnect (wire click, unlink pill,
right-click pin chip) removes edge + exactly those tokens in
one undo step: event `+<id>_done`/`{+<id>_done}`, action
`%=give_task(<id>)%`, condition copied `{...}` groups;
empty condlist falls back to `complete`, `next/prev_quest_id`
cleared. Shared tokens survive while another wire
needs them, provenance moves to remaining wire
(otherwise token never retractable on last disconnect —
Node test found that). Hand-typed tokens merged into larger groups
and legacy edges without provenance stay
untouched; toast says what was retracted or that
it was legacy wire. Reconnecting existing wire merges
provenance (hand-deleted tokens retractable again).

### Visual check

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-i/`
(headless Chromium/SwiftShader, server only 127.0.0.1:8793, stopped
afterward; 0 page errors, 0 responses ≥ 400; objects/nodes only
browser-seeded, nothing persisted): `01` search “prom npc” →
1 of 3, group field “Promzone Base”, binding box; `02`
simulation: 2 fire (with grants), `custom_quest_3` 🌐 blocked
on external `+promzone_gate_open`, assume checkbox; `03` after
disconnect toast “retracted compiled token(s):
{+custom_quest_1_done}" (`+custom_quest_1_done` correctly
stayed because guided builder wrote it before wire —
no provenance, no change), simulation shows node
2 now without wait; `04` binding from 3D inspector:
`prom_trader` 🔗 `custom_quest_1`, toast with honest
regenerate hint.

### Tests

`tests/test_paket_i_editor_sim.py` (18 tests) +
`tests/quest_wire_node_test.js` (12 Node checks): simulation
chain/grants, external block strict vs assume,
info cycle with producers, `{-info}` before producer and blocked
with assumed external info, self-wait, multi-info groups,
legacy simulation keys unchanged, group persistence
(place/update/list/ungrouped) and rejection without mutation,
frontend wiring; Node: compile provenance, retract all three
pin types, shared tokens + provenance transfer, hand-typed/
legacy/merged tokens untouched, search/groups/bound lookup.
Full suite: 433 → **451 green** (1 env-gated skip).

### Open points / next step

Groups are flat and layer filter session-scoped (no
persisted visibility/lock per group, no multi-select
group assign). Binding from 3D does not regenerate condlist until
quest inspector. Simulation knows no `give_task` start conditions
and no functor truths; external infos remain assumption or
blockade until dialog/script producer index exists.
Legacy wires without provenance keep tokens on disconnect
(deliberate). Next step: playtest on Nils’ installation
(groups/binding/simulation in real project) or config index
for NPC/item/squad references (Package H).

## Package J: Config index for NPC/item/squad + base quest polish (20 Dec 2026, night)

### Config index (`backend/config_index_service.py`, new)

Indexes mounted data in game priority: active
Studio project (`gamedata/configs/**`, what export packs) >
loose `<anomaly_path>/gamedata/configs/**` > packed `.db0` VFS
(`configs/**`); higher priority shadows same relative path.
Plus `scripts/*.script` for `give_task(...)` targets. Kinds: LTX
`section` (all), `npc` (character sections with
`character_profile`/`community`+`spec_rank`/inheritance from
`stalker` roots + `specific_character` IDs), `profile`
(`character_profile` values + `npc_profile` character IDs), `item`
(`items/`/`weapons/` paths, `inv_name`, `kind = i_*`, item
roots), `squad` (`squad_descr`/`:online_offline_group`/
`npc`+`target_smart`), `task` (`misc/task/tm_*.ltx`), `dialog`
(`<dialog id>`), `string` (string tables), plus info portion
producers/consumers (`%+info%`, bare `+info` in tm style,
`<give_info>` / `{+info}`, `<has_info>`) and simulation squad
references (`simulation`/`mod_simulation_*`, but not
`simulation_objects*` — their faction keys are not squads;
`default_base` parents do not make smart terrain an item).
DLTX `![...]` headers are not section definitions, XML/
LTX comments not indexed. Caps: 20,000 files,
8 MB/file, 256 MB total, 500,000 IDs/kind; skipped files
downgrade completeness instead of silent truncation.
Cache per mount/VFS generation, hot reload clears it.
`GET /api/config_index` returns summary.

Honest completeness per kind: a kind is `complete` only
if mount carries core vanilla anchors (`system.ltx` +
`game.ltx` plus kind-specific anchors, e.g.
`gameplay/character_desc_general.xml` for `npc`,
`items/items.ltx` for `item`,
`misc/squad_descr/squad_descr.ltx` for `squad`,
`misc/task/tm_general.ltx` for `task`) and no file
was skipped. New Levels test mount is addon tree
(no core anchors) and therefore still proves **nothing**
complete — missing vanilla references stay “unresolved,
not error”, no vanilla flood. Only real
Anomaly installation extends `refs_complete_kinds` with
`npc/item/squad/task/dialog/string/profile/section` (synthetically
tested).

Measured (New Levels 0.53, loose): 198 config/script files in
~72 ms, 0 skipped; 277 sections, 33 NPC, 33 profiles,
19 items, 33 squads, 12 tasks, 144 dialogs, 649 strings,
90 info producers, 165 consumers, 6 `give_task` targets
(`redemption_task_1..6`, all present as task sections).
New Levels `.db0` archives contain only level/textures —
0 config files from VFS (VFS path synthetically
tested, untested on real full install). 12 of 21
simulation squad references are vanilla squads and correctly
unresolved in addon;
all `actor_dialog` references resolve.
With active default project: 206 files (198 loose + 8 project).

### Validator uses index

`combined_reference_registry()` merges all.spawn register
(`smart_terrain`/`level` complete) with config index;
`enrich_validation_payload` attaches both to `validate_graph`
(caller registry/opt-out still win). Resolution is now
**per kind** not flat: an item name no longer resolves a
`talking_to_actor(...)` NPC reference and vice versa
(`target` stays deliberately broad, `bound_object` may hit any kind,
placed objects/spawn refs stay generic).
`give_task(x)` is a `task` reference (graph node IDs also
resolve). Finding: tm `target_functor` values like
`general_fetch_task` are function names, not world references
— no longer reported as `target`. External infos with
producer in config index are now `INFO_EXTERNAL_PRODUCER`
(INFO) instead of `INFO_WITHOUT_PRODUCER` WARN. Panel shows
config index counters + honest addon hint.

### Promzone base validated against index

`promzone_base_service.validate_against_config_index()`: own
IDs indexed from rendered base files and must
resolve there (error = definition bug, blocks export);
external references resolve against combined register,
unresolved are warnings while their kind is not completely
proven (then error). Result: 92 references, 66 own
(8 NPC sections, 2 profiles, 5 tasks, 4 dialogs, 34 strings),
10 external resolved (incl. `prom_9`, `dm_init_trader`,
`dm_ordered_task_dialog`, `buy_route`, `actor_break_dialog`,
`campfire`, `inventory_box`, `box_wood_01`), 16 unresolved =
11 unique vanilla references (`sim_default_stalker_*` parents,
`itm_sleepbag`, `itm_gunsmith_toolkit`,
`stalker_sim_squad_novice`, `stalker_terrain`, `wpn_fort`,
`ammo_9x18_fmj`) — all cross-checked in bundled vanilla LTX index as
real sections (counterproof, not mount proof),
no definition bug, nothing to fix. Export gate includes
check now; repeat gated export to
`~/workspace/your_files/playtest-2026-12-20/paket-j/export/`
(17 files, gate OK, byte-identical to Package C export,
graph 22 nodes/30 edges without errors/warnings).

### Simulation: give_task start conditions + functor honesty

A node whose task is started via `give_task(...)` in
`on_complete`/`action`/`on_init` or action wire
fires only after at least one giver fired (OR with
multiple givers; in-game task does not exist before).
Blocked targets show `waiting_task_givers`. `give_task` targets
outside graph in `external_task_starts` with
`resolved` flag against register. Functor gates
`{=actor_has_item(...)}` listed per node
(`functor_gates`, `functor_truth: not_evaluated`) and a
playthrough that had to ignore them is never
`proven_complete` — UI says “complete on info-portions only”
plus ⚙ hint. Limit remains: functor truths, interleavings
and dialog/script producers outside mounted configs
not simulated; external infos block strictly or are
labeled assumption (now with “granted by mounted
config/dialog” label when index knows producer).

### Visual check

Screenshot: `~/workspace/your_files/playtest-2026-12-20/paket-j/`
(`01-config-index-validation.png`, headless Chromium, server only
127.0.0.1:8794, stopped afterward; nodes only API-seeded,
nothing persisted): register line “complete for level +
smart_terrain. Config index: 206 files, 33 NPC / 21 item /
33 squad / 12 task / 144 dialog / 652 string ids (addon/partial
mount …)”, simulation with ⚙ functor gates, external info with
config producer and `custom_quest_2 blocked waiting for
give_task from custom_quest_1`; item/NPC/smart references
resolve via index. 0 responses ≥ 400; 1 page error from
`three.min.js`/`initMap3D` (WebGL headless, pre-existing, not
from this package).

### Tests

`tests/test_paket_j_config_index.py`: 20 new tests —
classification of all kinds (incl. DLTX header,
`simulation_objects` trap, comments), addon proves nothing /
full mount proves config kinds / skip downgrades,
per-kind resolution (item ≠ NPC), `give_task` as task reference,
simulation (giver order, blocked giver, action wire,
external task starts, functor gates/`proven_complete`, external
producer), combined register (config-only without all.spawn,
complete extension), Promzone (own references resolve,
vanilla warnings, complete kind makes error), frontend
wiring. Package H test “unavailable” updated to new semantics
(nothing available = all.spawn **and** configs gone).
Full suite: 451 → **471 green** (1 env-gated skip; one run with
one non-reproducible error, two reruns
all green).

### Open points / next step

Completeness proof for `npc/item/squad/...` needs Nils’
real Anomaly installation (anchor heuristic then cross-check,
incl. VFS config path and build time on full mount). Index
knows no mesh/visual files, no faction/fetch
categories and no script functions; `target` references
stay deliberately broad. Groups still flat, simulation without
functor truths. Next step: playtest on Nils’
installation (config index completeness + base in game)
or real condition/action nodes as own node types.
### Promzone base validated against the index

`promzone_base_service.validate_against_config_index()`: own
IDs are indexed from the rendered base files and must resolve
there (error = definition bug, blocks export); external
references resolve against the combined registry, unresolved ones
are warnings until their kind is fully proven (then error).
Result: 92 references, 66 own
(8 NPC sections, 2 profiles, 5 tasks, 4 dialogs, 34 strings),
10 external resolved (including `prom_9`, `dm_init_trader`,
`dm_ordered_task_dialog`, `buy_route`, `actor_break_dialog`,
`campfire`, `inventory_box`, `box_wood_01`), 16 unresolved =
11 distinct vanilla references (`sim_default_stalker_*` parents,
`itm_sleepbag`, `itm_gunsmith_toolkit`,
`stalker_sim_squad_novice`, `stalker_terrain`, `wpn_fort`,
`ammo_9x18_fmj`) — all cross-checked in the bundled vanilla LTX
index as real sections (counter-check, not mount proof),
no definition error, nothing to fix. Export gate now includes the
check; repeat gated export to
`~/workspace/your_files/playtest-2026-12-20/paket-j/export/`
(17 files, gate OK, byte-identical to Package C export,
graph 22 nodes/30 edges with no errors/warnings).

### Simulation: give_task start conditions + functor honesty

A node whose task is started via `give_task(...)` in
`on_complete`/`action`/`on_init` or an action wire only fires
once at least one giver has fired (OR across multiple givers; in
game the task does not exist before that).
Blocked targets show `waiting_task_givers`. `give_task` targets
outside the graph are listed in `external_task_starts` with a
`resolved` flag against the registry. Functor gates
`{=actor_has_item(...)}` are listed per node
(`functor_gates`, `functor_truth: not_evaluated`) and any
playthrough that had to ignore them is never
`proven_complete` — the UI says “complete on info-portions only"
plus a ⚙ hint. Boundary remains: functor truths, interleavings,
and dialog/script producers outside mounted configs are not
simulated; external infos block strictly or are labeled
assumptions (now with a “granted by mounted
config/dialog" label when the index knows a producer).

### Visual verification

Screenshot: `~/workspace/your_files/playtest-2026-12-20/paket-j/`
(`01-config-index-validation.png`, headless Chromium, server only
127.0.0.1:8794, then stopped; nodes seeded via API only,
nothing persisted): registry line “complete for level +
smart_terrain. Config index: 206 files, 33 NPC / 21 item /
33 squad / 12 task / 144 dialog / 652 string ids (addon/partial
mount …)", simulation with ⚙ functor gates, external info with
config producer and `custom_quest_2 blocked waiting for
give_task from custom_quest_1`; item/NPC/smart references
resolve via the index. 0 responses ≥ 400; 1 page error from
`three.min.js`/`initMap3D` (WebGL headless, pre-existing, not
from this package).

### Tests

`tests/test_paket_j_config_index.py`: 20 new tests —
classification of all kinds (including DLTX headers,
`simulation_objects` trap, comments), addon proves nothing /
full mount proves config kinds / skip downgrades,
per-kind resolution (item ≠ NPC), `give_task` as task reference,
simulation (giver order, blocked giver, action wire,
external task starts, functor gates/`proven_complete`, external
producer), combined registry (config-only without all.spawn,
complete extension), Promzone (own references resolve,
vanilla warnings, complete kind makes error), frontend
wiring. Package H test “unavailable" adapted to new semantics
(nothing available = all.spawn **and** configs gone).
Full suite: 451 → **471 green** (1 env-gated skip; one run with
a non-reproducible error, two rerun passes fully green).

### Open items / next step

Completeness proof for `npc/item/squad/...` needs Nils'
real Anomaly installation (anchor heuristic then cross-check,
including VFS config path and build time on full mount). The index
does not know mesh/visual files, faction/fetch
categories, or script functions; `target` references
remain deliberately broad. Groups still flat, simulation without
functor truths. Next step: playtest on Nils'
installation (config-index completeness + base in-game)
or real Condition/Action nodes as their own node kinds.

## Package K: Real Condition/Action nodes + full QA regression (20 Dec 2026, night)

### Node kinds (`node_kind`, `backend/quest_pin_schema.py`)

Condition and Action are now their own persisted node kinds
in the quest graph instead of only derived pins on quest nodes:
`node_kind: "condition"` with `condition_expr` (condlist gate,
`{=actor_has_item(medkit)}`, `{+info}`, `{-info}`; bare
`=functor(args)`/`+info` is canonicalized) and
`node_kind: "action"` with `action_expr` (effect list,
`%=give_task(x)%`, `+info`; bare `give_task(x)` becomes
`%=give_task(x)%` canonicalized). Missing `node_kind` still means
quest/task, `phr_*` remains dialog phrase — existing
graphs (campaigns, base with 22 nodes/30 edges) remain
valid unchanged (base still validates 0 errors/0 warnings). Grammar
is checked honestly: effects in a condition, condlist groups
in an action, bare words and empty expressions are errors
(`CONDITION_EXPR_EMPTY/INVALID`, `ACTION_EXPR_EMPTY/INVALID`),
unknown kind is `UNKNOWN_NODE_KIND`. Pins per kind: quest all
six (unchanged), condition event in/out + condition OUT,
action event in/out + action in/out, dialog event only; wires on
pins a kind does not have are `PIN_NOT_ON_NODE_KIND` and
are not offered/wired in the UI. Create via
“+ Condition"/“+ Action" in the quest toolbar (same
collision-free placement and undo snapshot as “+ New Node"),
cards with CONDITION/ACTION badge, expression as card body,
dedicated inspector (edit expression with live status,
compile targets, wires, linking, save).

### Compilation (no fake task)

Kind nodes are author nodes and are **never** turned into LTX task
sections (no PDA fake quest, no `+<kind>_done` that nobody
grants). `desired_kind_compiles` (backend, single source of truth) and
`syncKindCompiles` (`frontend/studio_quest_wire.js`, mirror)
derive from wiring the tokens that must appear in neighbor quest
fields and reconcile them via provenance
(`compiled_into` on the source node) — order-independent,
disconnect/expr edit retracts exactly its own tokens,
hand-typed identical tokens stay:

- Event chain quest A → [condition/action chain] → quest B:
  B.`cond_0` waits for `{+A_done}` plus all condition groups of the
  chain; action effects go into A.`on_complete` (run on
  A completion), without quest predecessor in B.`on_init`; A grants
  `+A_done` like any quest event wire.
- Condition OUT → quest condition IN: group(s) in quest `cond_0`.
- Quest action OUT → action IN: effects in quest `on_complete`;
  action OUT → quest action IN: effects in quest `on_init`.
- Terminal action (quest predecessor, no event out) compiles
  into its `on_complete`.
- Guided-builder rebuild of a quest re-syncs afterward so
  compiled kind tokens do not silently disappear. If a desired
  token is missing from the quest field (hand edit), the
  validator reports `KIND_NODE_COMPILE_STALE` as an error instead of
  pretending the wire still means something. Kind nodes that gate
  nothing / run nowhere warn (`CONDITION_NODE_NO_CONSUMER`,
  `ACTION_NODE_NO_TARGET`); binding to placed objects belongs
  on quest nodes (`KIND_NODE_BOUND_OBJECT`, 3D binding rejects
  kind nodes, single-object export likewise).

Validator/simulation know the kinds: references from
`condition_expr`/`action_expr` (item/NPC/task per kind like Package J),
info flow (condition consumes, action produces), functor gates
from the condition (simulation stays “complete on info-portions
only", never `proven_complete`), `give_task` from `action_expr` as
start condition, event flow through kind chains as node
dependency (`waiting_for_nodes` when blocked). Result carries
`node_kinds` counts + `kind_compiles`; the panel shows both.
Persistence: saving a kind node stores `node_kind` +
canonical expression in `quests_custom_overrides.json`,
discards a sent `compiled_ltx` with warning and
removes an old task section when converting a quest;
export skips kind entries without warning (their tokens live
in quest fields) and the export gate validates
kind expressions from quest edits too. Undo/redo uses the
existing graph snapshot (nodes incl. `compiled_into` and
quest fields together); expr edit pushes a snapshot on
focus. Honest boundary: the graph as a whole is still not
persisted as a file (as with custom quests before) —
kind nodes survive save in the overrides store, their compiled
tokens in saved quest fields; reload that
puts kind nodes from the store back into the graph is still
missing (next step, together with graph persistence in general).

### Full QA regression (sample from qa-bericht-2026-12-20)

Headless Chromium (Playwright, SwiftShader), server only
127.0.0.1:8795, then stopped; nodes only in browser, nothing
saved; placed test object removed via undo.
Screenshots + `qa-results*.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-k/`.

- Kind chain in browser: quest/condition/action/quest via buttons
  created (`custom_quest_1`, `custom_condition_2`,
  `custom_action_3`, `custom_quest_4`), event chain wired →
  A.`on_complete` contains `+custom_quest_1_done` +
  `%=reward_random_money(1000:2000)%`, B.`cond_0` contains
  `{=actor_has_item(medkit)} {+custom_quest_1_done}`; validation
  OK (0/0), simulation fires all four in order,
  functor gates marked not evaluated (`01`, `02`).
  Undo removes wire+tokens, redo restores both; expr edit
  to `{+gate_open}` re-syncs B.`cond_0` (`03`); disconnect
  retracts `{+custom_quest_1_done}`/`{+gate_open}`.
  API via browser session: `validate_graph` chain OK
  (2 quest/1 condition/1 action, 5 compile tokens, simulation
  a→c→x→b, not proven), stale variant only
  `KIND_NODE_COMPILE_STALE`. Direct API without session token
  honestly 401.
- QA-11/B-08 default place: **PASS** — preset “Inspector
  (right)" (empty), “Place on Terrain" places `quest_case_01`
  on promzona (placed 1→2), undo back to 1 (`06`). No
  clone toast.
- QA-08 Promzone load: **PASS** — promzona loads, 3736.0k tris
  (terrain 156.1k, props 4876.0k), geometry visible (`04`).
- QA-09 texture/wireframe: **PARTIAL** — wireframe toggle works
  visibly (`05`); texture atlas/splat return 404 in this environment
  because optional Pillow dependency is not
  installed here (terrain flat green instead of textured). No
  code finding, environment limit; re-check on Nils' installation or with
  Pillow.
- QA-04 dialog save: **PASS (invalid)** — `POST /api/quests/save`
  with empty payload → 400 `BAD_REQUEST` with clear message.
  Valid save was not persisted again (would touch repo store
  ); valid saves are covered by unit tests.
- QA-16 export gate: **PASS** — Promzone base gated
  export again to `paket-k/export/` (17 files, gate OK, graph
  22/30 with no errors/warnings, config references like Package J:
  92 total, 66 own, 10 external resolved, 16 vanilla
  unresolved as warning); byte-identical to Package J export except
  one header character in spawn script (encoding on read,
  no content difference). Empty spawn Lua still
  honestly blocked by gate (nothing written). Side finding:
  `/api/export_db0` with nonexistent project creates the
  project and exports empty instead of blocking
  (existing behavior, QA artifact removed again) — noted as
  open item, not changed in this package.
- Console/network: 0 page errors; responses ≥400 only expected
  texture 404 (Pillow) plus intentional 400 save test.
  Overview on addon mount honestly 0 quests/0 dialogs (no
  base configs in test data).

### Tests

`tests/test_paket_k_kind_nodes.py` (28 tests): schema/pins per
kind, expr grammar, desired compiles (chain, provider wires,
terminal, no predecessor, legacy empty), validator (clean chain,
stale, empty/invalid, pin-not-on-kind, dead-end warnings,
references, Promzone 22/30 unchanged), simulation
(order, blocked chain + assume, info gate/producer),
persistence (save without task section + canonicalization, invalid
rejected, convert removes old LTX, quest save unchanged),
export gate, frontend wiring. Node suite
`tests/quest_wire_node_test.js` extended with 8 kind checks
(20 total): pins, normalization, compile-through, retract,
provider wires, hand-token protection, expr-edit resync,
compileWire rejection for kind nodes.
Full suite: 471 → **499 green** (1 env-gated skip).

### Open items / next step

Whole-graph persistence still missing (kind nodes from the
overrides store back into the graph on load, wires
incl. provenance) — that is the next honest step before
kind nodes live permanently in real campaigns. Condition chains
via condition IN are deliberately unsupported (condition has no
condition IN pin; multiple gates = multiple groups in the expression
or event chain). Groups still flat, index completeness
needs real installation, texture atlas not verifiable here without Pillow,
`/api/export_db0` still silently creates unknown projects.
Next step: playtest on Nils' installation (kind nodes +
base + textures) or graph persistence.

## Package L: Whole-graph persistence + export project gate (20 Dec 2026, night)

### Persistence design (`backend/graph_persistence.py`, new)

The graph as a whole is now persisted per project instead of
living only in the browser: `projects/<project>/autosave/
state_latest.json` also carries `graphs` with entries per
`"<kind>:<graph_id>"` — `quest:<campaign file>`, `quest:custom`
(no campaign mounted/loaded) or `dialog:<dialog id>`.
One entry (schema v1) contains all nodes incl. `node_kind`,
`condition_expr`/`action_expr`, positions, fields and
`compiled_into` provenance, all typed wires incl.
edge `compiled` provenance, layout mode, selection, project and
timestamp. Derived node `pins` are not stored
(recomputed on load), legacy wires migrate losslessly to typed pins on
save (Package H). API:
`GET /api/quests/graph?kind=&graph_id=` (reads from disk, not
only from memory) and `POST /api/quests/graph` (project-
generation-guarded like other mutations). Written via
the existing autosave path, now atomically **with**
`state_latest.bak` backup of the previous state. Backward-
compatible: states before Package L have no `graphs` and load
unchanged (`found: false`); campaign/dialog graphs from
mounted configs are replaced only by a persisted entry of the
same identity in the same project; base graph
(22 nodes/30 edges) and campaigns remain valid unchanged.

Frontend (`studio_pro_tabs.js`): identity + baseline logic —
persistence arms only after load/restore so
opening a campaign/dialog never overwrites the saved graph with
the fresh one; afterward every change
(render, drag end, inspector edit, undo/redo restore) debounced
(500 ms) and signature-checked, serialized against stale writers,
`sendBeacon` on tab close, flush before graph/project switch.
Project switch discards the old project's canvas graph
(no persist into the new one), QA harness never persists.
Node rename moves wires + provenance with it (previously dangling) and
rejects duplicate IDs. Restore shows a toast with node kinds/
wires/save time; without campaigns (addon mount) the
`quest:custom` graph returns after reload instead of empty canvas.

Corruption is honest instead of silent: structurally broken entries
(duplicate/missing node IDs, dangling wires, unknown
`node_kind`/pins, incompatible pin pairs, non-finite
positions, broken `compiled_into` provenance, oversize,
schema/identity mismatch, broken state JSON) return
`CORRUPT_GRAPH_STATE` (409) with all problems; the file stays
untouched, the UI reports it and falls back to the fresh graph
— only a real edit replaces the entry, then with
warning and `.bak` backup. Invalid payloads rejected with
`INVALID_GRAPH` (400), nothing written.
Semantic author errors (invalid condition/action expr,
self-loop) are not corruption: they round-trip verbatim and
the validator still flags them. Undo/redo intact:
graph history as before, restores persist the
restored state; backend snapshots include `graphs`.

### Export project gate (`/api/export_db0`)

Unknown projects are no longer silently created and exported empty
(finding from Package K): no `project.anomaly` manifest
and not the active project → `PROJECT_NOT_FOUND` (404) with
reason and next step, no directory, no archive;
`force=true` overrides validation, not this gate.
Traversal names sanitize on unknown projects and are
denied likewise. Existing non-active projects export
their own autosave state; the active project may export before
first manifest save (first-run default,
manifest materializes on export). Frontend toast now shows
the error cause (`error`) instead of generic “Export failed".

### Visual verification (reload proof)

Headless Chromium (Playwright, SwiftShader), isolated studio
copy in `/tmp` (repo state untouched), test data mount
`new-levels-053` (0 campaigns/dialogs), server only
127.0.0.1:8796, then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-l/`.

- Graph built (`custom_quest_1 → custom_condition_2 →
  custom_action_3 → custom_quest_4`, event chain), debounced
  saved (`dirty: false`), API summary 2 quest/1 condition/
  1 action, 3 wires (`01`).
- **Reload:** graph identically back — nodes (kinds,
  positions, `cond_0`/`on_complete` tokens, `compiled_into`)
  and wires byte-equal to pre-reload state, 4 DOM cards,
  sidebar with kind labels, condition inspector with provenance,
  validation OK (0/0), simulation fires all four (`02`).
- Edit after restore (disconnect action→quest) persists
  too: after second reload 2 wires, compiled tokens
  retracted (`03`).
- Export gate via browser session: unknown project →
  404 `PROJECT_NOT_FOUND` with reason, no directory created.
  Direct API without session token honestly 401.
- 0 page errors; responses ≥400 only texture 404 (Pillow in
  QA environment, like Package K, no code finding).

### Tests

`tests/test_paket_l_graph_persistence.py` (17 tests): kind chain
roundtrip (kinds/positions/typed wires/provenance, pins
stripped, validator clean), reload after simulated restart +
`.bak` backup, dialog graph + legacy wire migration, invalid
expr as WIP roundtrip, Promzone base 22 nodes unchanged
(0 errors/0 warnings), pre-Package L state, corruption honest
+ file untouched (entry + JSON), save-over-corrupt with
warning/backup, invalid payloads (dangling/duplicate/unknown
kind/pin pair/NaN/provenance) write nothing, autosave payload
gate, project isolation + mismatch, export gate (unknown,
`force`, traversal, existing foreign project with own state,
active project without manifest), frontend wiring.
`tests/test_export_security.py` adapted to new gate
(traversal project denied + nothing created, active export
with malicious archive name still contained). Full suite:
499 → **516 green** (1 env-gated skip).

### Open items / next step

No UI to reset a persisted campaign graph
to fresh config state (removing entry in `state_latest.json`
works, `.bak` beside it); a `quest:custom` graph
is auto-restored only without campaigns (with
mounted base the first campaign loads, custom graph stays
saved but unreachable without selection UI). Groups still
flat, index completeness + textures need Nils' real
installation. Next step: playtest on Nils' installation
(graph persistence in real campaign + base + textures) or
graph reset/custom selection UI.

## Package M: Graph reset/custom selection + release readiness v0.2.0-alpha (20 Dec 2026, night)

### Graph reset + custom selection (open items from Package L)

**Reset Graph…** (quest toolbar) honestly resets a persisted graph
to fresh config state instead of requiring hand-editing
`state_latest.json`. Flow: pending edits
flushed first (they belong to reset and backup), backend reports
actual state (saved with nodes/wires/time,
corrupt with problems, or none), and exactly that appears in the
confirmation — incl. honest limit that only this one graph
is removed and individually saved quest/dialog edits
(overrides store) stay untouched. Only then `confirm: true` to
`POST /api/quests/graph/reset` (project-generation-guarded like
other mutations) removes the entry for the active identity
(`quest:<campaign>`, `quest:custom`, `dialog:<ID>`) in the active
project. Safety net doubled: previous autosave state remains
as `state_latest.bak`, backend undo snapshot pushed, and
Ctrl+Z right after reset restores the canvas and
persists again (graph history entry). Before removal
persistence is disarmed so no debounced save resurrects the old
canvas over the reset; afterward load fresh from
configs (campaign/dialog) or empty (custom has no
config state). Corrupt entries are the recovery case: reset
removes them with warning instead of blocking, corrupt message on
load now points at the reset button. An entry only
on disk (state file changed after process start) is
found too; a wholly unreadable state file is
honestly refused and left untouched (`.bak` holds the
prior state). No saved graph = honest no-op
(`reset: false`, nothing written), UI only loads fresh.
Without confirmation (`CONFIRM_REQUIRED`), invalid identity
or foreign project — nothing touched.

**Custom graph selection:** `quest:custom` is now a real
entry (“Custom graph (your own nodes, no campaign)“) in the
campaign selector — with mounted base it was saved but
unreachable because only campaigns were listed and the first
auto-loaded. Selection loads/restores the custom graph (or empty
canvas), campaign switch flushes first as before, selector
always shows loaded identity. Without campaigns the
custom entry sits active beside disabled
hint why no campaigns exist; empty
custom graph has its own empty state instead of “No campaign
loaded“.

### Visual verification

Headless Chromium (Playwright, SwiftShader), isolated
studio copy in `/tmp` (repo state untouched), test data mount
`new-levels-053` (0 campaigns/dialogs), server only
127.0.0.1:8797, then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-m/`.

- Selector shows custom active + disabled no-campaigns
  hint, honest empty state, reset button in toolbar
  (`01`). Quest+condition built, debounced saved
  (API summary 1 quest/1 condition, `dirty: false`, `02`), after
  reload identically restored, selection still `custom` (`03`).
- Reset modal names actual state (2 nodes, 0 wires, save time,
  project), scope and safety net (`04`); cancel leaves everything
  untouched. Confirm → empty canvas, API `found: false`, `.bak`
  contains removed graph (`05`). Ctrl+Z restores both
  nodes and re-persists (API `found: true`, `06`).
  Second reset + reload stays empty — no resurrect (`07`).
  Handbook with corrected tab labels (`08`).
- 0 page errors, 0 responses ≥400. Honest limit: without
  base configs only the custom path is browser-verifiable here;
  campaign/dialog reset is unit-tested and needs
  playtest on Nils' installation (see blockers).

### Tests

`tests/test_paket_m_graph_reset.py` (12 tests): confirm required
(missing/false/string, nothing removed, no undo consumed),
reset removes only target (custom graph + `quest_edits` remain,
`.bak` with removed graph, backend undo restores),
no-op without entry (no file invented), corrupt entry as
recovery (warning, then clean `found: false`), disk-only
entry, corrupt state file refused + untouched, invalid
identity/project guard, custom+campaign coexist, dialog
reset, frontend wiring (button/modal/endpoint/`confirm: true`,
custom option, persistence disarm before POST + fresh instead of
restore load). Full suite: 516 → **528 green** (1 env-gated skip).

### Release readiness audit v0.2.0-alpha

Checked against actual state (95 commits since tag `v0.1.1-alpha`, no
push/tag in this package, version strings deliberately **not**
bumped — that is release time, otherwise README downloads point at
nonexistent assets):

- **README/INSTALL/handbook:** visible tab bar is
  1 Story/Quest, 2 3D World, 3 OGF, 4 db0 Export, 5 Handbook
  (segment nav renames internal IDs — internal numbering in
  docs would be wrong). README now names these labels, separates
  honestly “download = v0.1.1-alpha“ from “unreleased development“
  and marks particle/shader/LTX panels as previews with
  partly missing backends. Handbook: wrong tab references,
  unverified “120 maps“/“< 2 ms“ and F5 confusion (Play Here
  vs. play-in-engine) corrected, reset/custom documented.
  INSTALL was already honest (points to README).
- **CHANGELOG:** had no unreleased state; new section
  `[Unreleased]` summarizes security, graph (pins/kind nodes/
  validation/simulation/index/persistence/reset/custom), export
  gate, shared history, Promzone showcase and offline vendor
  without claiming a release.
- **Version strings:** consistent `v0.1.1-alpha` at audit time (UI, backend,
  `sdk_version`, builder, release gate, pyproject `0.1.1a0`);
  lone outlier `launch_anomaly_studio.sh` (`v0.1.0-alpha`)
  corrected. Bump list for v0.2.0-alpha is below.
- **CI:** Linux/Windows × Python 3.10–3.12, compile, Pillow for
  texture tests, frontend syntax incl. inline script, narrow Ruff
  — solid. New: static release gate in CI. It was locally
  **red** (emoji/symbols in frontend against own gate rule);
  replaced with text markers, gate now green (132 tracked
  files). No release workflow: archive build stays manual.
- **LICENSE/NOTICE/CREDITS:** MIT present and consistent,
  NOTICE with fan-tool/non-affiliation, credits for Three.js
  (vendored, MIT text + hashes), lupa, PyGObject, Pillow. No
  game data in repo (gate checks asset extensions/symlinks).
- **Release builder:** packs only git-tracked files +
  launcher/runtime, clean default settings, deterministic.
  Verify required lists did not know new modules; extended with
  `graph_persistence`, `quest_pin_schema`, `config_index_service`,
  `studio_quest_wire.js`, `payload_decode.js`, vendor LICENSE,
  `LICENSE`, `NOTICE` (otherwise a non-startable archive would have
  “verified“ passed).

### Open blockers for v0.2.0-alpha (honest, go/no-go)

**No-go for tag/release that day; go for release prep after
playtest.** Code, tests and docs are ready, but:

1. **Playtest on Nils' real Anomaly installation** (here only
   addon test data, 0 campaigns/dialogs): campaign graph
   persist + reset to fresh config state, dialog reset,
   custom beside real campaign, textures with Pillow,
   index completeness against real configs, Promzone base
   in-game, export install/load in MO2/game.
2. **Version bump everywhere** (UI title/badge/handbook,
   backend strings + `sdk_version`, `cli/build_releases.py`
   VERSION + asset names, release-gate assert, pyproject
   `0.2.0a0`, README title/download links, DISCLAIMER, CHANGELOG
   unreleased → `[v0.2.0-alpha]` with date).
3. **Build + verify archives:** Windows needs
   `AnomalyStudio.exe` + `tools/win_runtime/` (gitignored, only on
   Nils' machine), Linux the gcc launcher; then
   `cli/build_releases.py` (incl. verify) and
   `cli/release_gate_check.py --full-qa` against an isolated
   instance. Not buildable/verifiable here.
4. **GitHub CI green** (push branch/PR): locally only
   Python 3.12/Linux verified, Windows/3.10/3.11 matrix not.
5. **Scope decision for release notes:** particle/shader/
   landscape previews (`FEATURE_UNAVAILABLE`) either hide
   or — as now in README — honestly mark as preview.

Not blockers for an alpha: flat groups, functor gates only
marked not evaluated, RU experimental. Next step:
playtest on Nils' installation (blocker 1), then bump + build
(blockers 2–4) in one release package.

## Package N: Group depth + preview scope + robustness (20 Dec 2026, night)

### Groups: multi-select + persisted visibility/lock

Groups were flat (only `group` string per object, single
assignment, visibility only as volatile layer filter). Now:

- **Multi-select assignment:** the placed-objects list is a
  real multi-selection (Ctrl/Cmd or Shift click, primary
  selection = last added object for inspector).
  `Set Group (N)` calls new backend op `group_assign`:
  atomic (all IDs exist, same level, no locked
  source/target group — otherwise whole assignment refused with reason
  and nothing changed), one undo step, cap 1,000
  IDs. Move/rotate/delete/inspector/gizmo honestly refuse on
  multi-select instead of silently hitting only the primary object.
- **Persisted visibility/lock per level+group:**
  `placed_group_state` in project autosave
  (`{level: {group: {visible, locked}}}`, only non-defaults
  stored, “ungrouped“ can carry state too). New op
  `group_state` (only groups with objects on the level, bool-
  validated, caps 256 levels × 512 groups, undo-capable). UI:
  pick group in group filter, then “Hide group in 3D“ /
  “Lock group“; without group choice checkboxes disabled
  and reason shown beside. Hidden groups leave the
  3D viewport (stay in list + export, `[hidden]`/`[locked]`
  markers in list/filter/optgroup, gray rings when locked, no
  gizmo on lock/multi).
- **Lock enforced in backend**, not only UI:
  move/rotate/update (incl. rename + reassign), delete,
  clear (with count + group names), place into locked group
  and `group_assign` from/into locked groups respond
  `GROUP_LOCKED` without mutation and without undo consumption;
  unlock always works, no-op updates stay honestly ok.
  Everywhere labeled: editor-only, objects still export.
  Promzone rebuild (clear + place) propagates lock error
  honestly instead of half-building.
- **State hygiene:** group state sanitized entry-wise on load
  (broken entries fall back to defaults, no
  quarantine of whole autosave), empty groups
  pruned (no resurrection of old flags on name reuse),
  pre-Package N states load unchanged, missing
  state keys no longer leak from previous project (objects/edits/
  graphs/group state reset to empty). Autosave payloads
  validate group state strictly and cap `placed_objects`
  (10,000) and `graphs` (512 entries).

Honest limits: groups stay flat (no hierarchy, no
group transform/multi-move), lock does not protect against undo/redo
or hand-editing the state file, and autosave payload
can still replace objects wholesale (state sync, not an
editor path).

### Preview panels: inventory + scope recommendation for v0.2

Inventory of all preview/503 surfaces (UI + backend routes):

| Surface | Backend | State after Package N |
|---|---|---|
| Tab 1 quest/dialog, tab 2 3D/Eden/zone director, tab 3 OGF, tab 4 export, tab 5 handbook | present | real, visible (core) |
| AI nodes layer (Z) | read `level.ai` | real, now labeled “view only“ |
| Smart terrain/waypoints, spawn catalog (map buttons) | present | real (lists/counts) |
| LTX editor (lab, hidden) | real read/save | hardcoded “1,148“ count removed, real hit count + empty state; export path for saved files needs playtest |
| Particle tab (lab, hidden) | no catalog in repo (`particles_index.json` missing), save = local JSON note | “2D approximation“, fabricated “37 categories/2,370 effects“ + “live WebGL“ removed, empty state without catalog, save labeled “local only, no in-game effect“, canvas empty without effect |
| Shader/PPE/SDK07 tab (lab, hidden) | overview only with index file (missing in repo), inspect/validate/compile 503 | preview badge + warning, fabricated counts (397/325) removed, controls disabled at 503, validator button disabled |
| Landscape drawer + 5-layer patcher | 503 (`landscape`, `level_5layer_patcher`) | was already honestly disabled, stays |
| xrAI navmesh builder, ActorEditor OGF patch, DDS/THM pipeline, PPE/.xr compiler | 503 | were already disabled, stay |
| “Bake static 3D prop + CFORM“ | 503 (`static_prop_placer`) | **finding:** was active and promised baking; now disabled + labeled like the others |
| Backend 503 only, no UI | `hom_snd_env`, `all_spawn_compiler` (inspect is real), `alao_lua_optimizer`, navmesh edit/verify | honest 503 responses, no fake success |
| Service-not-loaded 503 | smart terrain/item cloner/grass/typechecker/presets (modules in repo) | only on import error, honest |

**v0.2 recommendation (Nils' decision, nothing deleted):**
In/visible: core tabs 1–5 as now. Keep LTX editor in lab
hidden until export path proven in playtest.
Out of visible UI (keep code): particle and
SDK07 tabs, landscape drawer and all disabled 503 buttons
— honestly labeled but cost trust and
support questions; as hidden lab surfaces they do not harm.
Thus blocker 5 from Package M is decision-ready: scope =
core + honestly hidden lab.

### Robustness: fuzz/stress on new APIs

- **Graph validation was quadratic:** one entry with 2,000
  nodes × 200 `compiled_into` records hanging on missing nodes took
  > 10 s (rescan all nodes per record + unlimited
  problem list). Now O(1) set lookups, cap 512 records/node,
  token/label caps, problem list capped at 100 (with
  omission note): same fuzz runs in ~0.13 s.
  `selected_id` as list crashed with unhashable TypeError;
  wrong types (kind/label/graph ID with whitespace) are
  now reported as problems instead of crashing.
- **Config index:** reference sets (info/dialog/squad/give-task),
  section table, parents per section and skipped list
  were unbounded. Now caps (500k sections/refs, 64 parents,
  1,000 stored skipped names at exact count); every
  cap hit appears in `cap_reasons` and downgrades
  completeness honestly. Non-text entries and broken
  VFS entries (size not int, negative size, non-bytes)
  skipped instead of crashing.
- **Persistence/groups:** see state hygiene above; plus
  fuzz payloads for graph reset/save (wrong types, string
  confirm, overlength) and `group_assign`/`group_state`
  (missing/foreign IDs, over cap, non-bool) — all honest
  errors without mutation.

### Visual verification

Headless Chromium (Playwright, SwiftShader), isolated studio
copy in `/tmp` (repo state untouched), test data mount
`new-levels-053`, server only 127.0.0.1:8798, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-n/`.

- 3 objects placed, 2 selected via list multi-select
  (“Set Group (2)“, selection label honest), group `Base`
  assigned (`01`).
- Filter `Base` → hide: 3D children 3 → 1, list shows
  `[hidden]`; lock: move/delete refused with toast, positions
  unchanged, console logs “editor-only, still exported“ (`02`).
- **Reload:** group state restored (`Base (2) [hidden]
  [locked]` in filter, still 1 3D child) (`03`); unlock/unhide
  via checkboxes → state empty, 3 3D children.
- Particle tab: “no catalog in this build“, save “local only“,
  preview note (`04`). SDK07: preview badge, all controls
  disabled, honest 503 text (`05`). Landscape drawer
  disabled with reason (`06`); static-prop/navmesh/5-layer
  buttons disabled (API check in QA result).
- 0 page errors; responses ≥400 only texture 404 (Pillow missing in
  QA environment, like packages K/L) and expected SDK07 503.

### Tests

`tests/test_paket_n_groups_preview_robust.py` (17 tests):
multi-assign atomic + undo/redo + no-op, batch refusal
(missing/foreign level/empty/wrong type/over cap) without
mutation, hide/lock persisted + reload + level independence
+ default removal, lock refuses move/rotate/update/
delete/clear/place/assign without mutation/undo, group state
validation + pruning + ungrouped, corrupt group state
sanitized/pruned, autosave payload gate, preview wiring
(no fake claims, disabled 503 buttons), graph fuzz
(unhashable/wrong types, compiled_into explosion bounded,
reset/save fuzz), config index fuzz (non-text, cap downgrade,
skipped count, VFS guards), node suite incl. new
group state helpers. Full suite: 528 → **545 green**
(1 env-gated skip).

### Open items / next step

Group hierarchy and multi-move/transform deliberately not
built (flat stays, but now depth on selection/
visibility/lock). Preview scope is decision-ready,
but the decision (keep lab hidden vs. remove 503 buttons from
UI) is Nils'. Index completeness, LTX
export path and textures still need real installation.
Next step unchanged: playtest on Nils' installation
(blocker 1 from Package M), then release package (bump + build).

## Package O: Position quantization + load time + doc consistency (20 Dec 2026, night)

### Decision: block quantization instead of global int16 grid

Open from Package F: positions Float32 (geom 54.1 MB + CFORM
25.8 MB Promzone), int16 against level BBox = −40 MB at
~1.8 cm step. Measured on all five New Levels levels
(real payloads, simulation before build):

- **Global uint16 grid rejected:** step 16.5–20.8 mm
  (poselok_ug largest), error up to ~10 mm/axis. Picking,
  terrain snap and placement read exactly these surfaces —
  1 cm offset is invisible for an editor with 0.5 m grid snap but
  unnecessarily imprecise as a foundation.
- **Per-draw (geom) rejected:** mean step 0.34 mm,
  but map-spanning foliage draws up to 16.4 mm; CFORM has
  no partition (sectors are 0 throughout on all five levels).
- **Large fixed blocks rejected:** vertex order is grouped by
  texture, not spatially — blocks from 1,024 verts are
  barely better than global.
- **24-bit global rejected:** error 0.04 mm, but only −20 MB
  (Promzone) at higher decode cost.
- **Built: uint16 per 64-vertex block** against block origin/
  scale (24-byte parameter table per block). Blocks whose
  step would exceed 2 mm (extent > 131 m)
  or contain a non-finite coordinate are stored raw
  as Float32 (scale marker −1,−1,−1) — the error bound holds for **every** vertex: **≤ 1 mm/axis**
  (simulation: max. 0.88–1.00 mm on all five levels, raw
  blocks 0–9.9% of verts). Decoded in frontend back
  to Float32; picking/snap/placement see the same
  surfaces as before, shifted by at most 1 mm.

### Format GEO4/CFR3 + fallbacks

**GEO4** (magic `0x344F4547`, flag bit 1) = GEO3 layout with
position parameter table + block data instead of Float32
positions; **CFR3** (magic `0x33524643`) analogously after
60-byte header. New C packer `pack_positions_u16_blocks` in
`fast_cform.c` (`.so` rebuilt and committed like Package F).
Generations: GEO4/CFR3 (both packer sets), GEO3/CFR2 (only
Package F packers, e.g. old `fast_cform.dll` — Windows DLL still
not rebuilt), GEO2/CFRM (no packers).
`payload_decode.js` decodes all three generations by magic,
validates block table (finite origin, scale 0–0.1 m or
raw marker) and all lengths before first TypedArray view;
corrupt tables/missing flag/truncation throw clear errors as before
instead of rendering garbage.

| Size (Promzone) | GEO3/CFR2 | GEO4/CFR3 |
|---|---:|---:|
| Geometry payload | 124,558,538 B | **100,607,762 B** (−19%) |
| CFORM payload | 92,006,560 B | **80,879,932 B** (−12%) |
| Geom + CFORM | 216.6 MB | **181.5 MB** (−16%) |
| Geom + CFORM, all 5 levels | 680.7 MB | **569.2 MB** (−111.5 MB) |
| CFORM cache all 5 levels | 282 MB (> 256 MB budget, thrash) | **248 MB (fits)** |
| Decode in browser (SwiftShader) | geom 86 ms / CFORM 31 ms (Package F) | geom 162 ms / CFORM 27 ms |

Honestly: position decode costs ~70 ms extra in browser
(4.5M verts Promzone); saved are 35 MB transfer
+ cache RAM per level switch and cache thrashing when
touring all five levels. GPU upload stays Float32.

CFORM indices (44.8 MB Promzone) stay uint32: delta/varint
would measure ~13.7 MB but costs decode + index validation
in browser — documented as next candidate, not built.

### Cold/warm load time, all five levels (this VM, isolated copy)

Method: sequential requests like frontend (CFORM, geom,
AI, spawns, splat, atlas pages), server only 127.0.0.1.
Cold = fresh server + cleared mount/texture cache,
warm = same server afterward. Frontend loads CFORM/geom/AI/
spawns in parallel, atlas/splat async after — totals
are upper bounds, not perceived load time.

| Level | Bytes before → after | cold before → after | warm before → after |
|---|---:|---:|---:|
| bunker_a1 | 11.7 → 9.6 MB | 1.76 → 1.70 s | 0.20 → 0.12 s |
| collaider | 87.4 → 73.4 MB | 17.95 → 18.21 s | 0.50 → 0.17 s |
| grimwood | 94.7 → 79.1 MB | 7.11 → 5.79 s | 0.28 → 0.19 s |
| poselok_ug | 301.7 → 257.0 MB | 20.83 → 20.54 s | 1.27 → 0.43 s |
| promzona | 227.0 → 192.0 MB | 14.36 → 12.36 s | 1.08 → 0.25 s |

Bottlenecks named honestly: **cold** dominated by first
materialization of textures/level files from `.db0`
(collaider atlas 2 pages ≈ 16 s because textures
really live in that package; promzona atlas ≈ 4.4 s, many
base textures missing), splat build 1.7–1.9 s, CFORM build
incl. mount (poselok_ug ≈ 6 s, promzona ≈ 4.6–6.6 s,
measurement noise), first spawn parse ≈ 0.9 s. Quantization
changes cold little materially. **Warm** bottleneck was
transfer + cache eviction (CFORM of all five levels did not fit
256 MB budget → rebuilds 0.63–0.95 s); afterward
0.12–0.43 s sequential server-side, plus browser decode
(see above) and GPU upload.

**Finding + fix (load time):** addon-only installs without
`db/configs` (exactly the New Levels test mount) never got
a mount version marker — `ensure_core_configs_mounted`
returned early before. `_mount_is_current()` stayed
false forever, so **every**
`ensure_vfs_file`/`ensure_vfs_level` access re-extracted and byte-compared already
materialized files (atlas repeat build
collaider page 0: 4.7 s in profile, 2.4 s re-extract
of 207 textures). Marker is now written even without core
archives (`core_archives: false` so stale `system.ltx` from a prior install does not count as
mounted core configs); repeat build afterward
1.70 s + 1.07 s for both collaider pages. On Nils'
full install (with `db/configs`) nothing changes.
Rejected: lowering PNG `compress_level` saves ~0.1 s per
atlas/splat at +15% file size — not worth it.

### Doc consistency

Checked: `docs/AUDIT.md`, README, handbook (tab 5),
CHANGELOG, INSTALL, `docs/promzone-base.md`, server docstring,
UI header. Found + fixed:

- **Hardcoded fake counts in UI:** “Levels (34)“ (with
  addon levels it's 39) and “OGF 3D Models (12,186)“ fixed in
  header and never updated — counts removed
  (EN/RU), lists show real entries.
- **Handbook:** “all 103 loadscreen strings (ls_tip_1 to
  ls_tip_100)“ contradicted itself and depends on
  mounted configs — now without fabricated count, pointing to
  real badge. Same fix in tips panel description.
- **CHANGELOG:** unreleased section did not know
  performance work (packages D/E/F) — new section
  “Performance & level loading“ incl. GEO4/CFR3 and
  error bound. README unreleased paragraph updated likewise.
- **Server docstring:** stale counts (34 levels, 4,093
  spawns, 1,148 LTX, 12,186 OGF) replaced with installation-dependent
  wording.
- AUDIT header: status line now names continuation in
  packages A–O on `refactor/phase1-6-hardening` (historical
  sections unchanged). INSTALL/DISCLAIMER/promzone-base
  were consistent (v0.1.1 download vs. unreleased separated).

### Visual verification

Headless Chromium (Playwright, SwiftShader), isolated
studio copy outside repo, test data mount
`new-levels-053`, server only 127.0.0.1:8799, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-o/`.

- Promzone loads with GEO4/CFR3 (`geomPosPacked/cformPosPacked:
  true`, raw blocks 3,661/2,500 as simulated, bytes exactly as
  measured), 3,736.0k tris, overview + station textured
  (`01`/`02`): no holes, no cracks, no color shift
  vs. Package F. “Levels“ header without fake count.
- Object at station placed (y=30 entered → on
  CFORM surface y=−13.587 set), snap-to-ground afterward
  stable at −13.587 (`03`, run 1), cleanup deleted.
- 0 page errors. Responses ≥400 only atlas/splat 404 on
  first run (server Python without Pillow, like packages K/L/N);
  second run with Pillow textured. Honest limit:
  SwiftShader software rendering, no FPS claim for
  5600G APU; base textures still missing in test mount.

### Tests

`tests/test_paket_o_positions.py` (10 tests): block packer
(raw marker for wide/NaN blocks, 1 mm bound via
Python decode, flat block, single vertex, packer missing →
None, error budget constants), GEO4/CFR3 header/flags/sizes,
fallback generations GEO3/CFR2 + GEO2/CFRM, Python encode →
node decode roundtrip incl. NaN exactness and corrupt
block table/flag/truncation (`payload_decode_node_test.js`
extended), frontend wiring, addon mount marker
(extract counter: second access is fast path).
`tests/fast_cform_test.c`: NULL/NaN/capacity guards of new
packer under ASan/UBSan. Package F tests now pin
GEO3/CFR2 generation explicitly. Full suite: 545 → **555 green**
(1 env-gated skip; two load flakes under parallel
SwiftShader — parallel stress connection reset and
parser cap timing 6.2 s > 5 s — single and rerun
green, pattern like Package D).

### Open items / next step

`fast_cform.dll` (Windows) rebuild so GEO4/CFR3 instead of GEO3/CFR2 is served there too (release package).
CFORM index varint (−31 MB Promzone measured) as next
payload candidate with decode/validation cost weighed
honestly. Cold load time stays mount/atlas I/O; honest
texture materialization progress in UI would beat
further format compression. Next step unchanged:
playtest on Nils' installation (blocker 1 from Package M —
there also load time/FPS on 5600G and picture with
base textures), then release package (bump + build + DLL).

## Package P: CFORM index varint (CFR4) + cold start + full regression (20 Dec 2026, night)

### Decision: tri-delta varint built (lossless)

Open from Package O: CFORM indices 44.8 MB (Promzone, uint32),
varint estimate ~13.7 MB. Before build measured on all five
New Levels levels (real CFR3 payloads) and
JS decode cost benchmarked in Node on real Promzone index stream
(best-of-5, incl. range validation per index):

| Schema | Promzone indices | Decode (Node) |
|---|---:|---:|
| Uint32 raw (CFR3) | 44.83 MB | view, ~0 ms (copy 20–23 ms) |
| Stream delta zigzag/LEB128 | 13.67 MB | ~127 ms |
| **Tri-delta (built)** | **13.48 MB** | **~104 ms** |
| Block-local uint16 (512 tris) | 23.76 MB | — (rejected) |
| zlib-6 on raw indices (reference) | 13.96 MB | — (no HTTP gzip on server) |

Tri-delta: per category (predictor reset at each of 6
category boundaries) `d0 = i0 − prev_i0`, `d1 = i1 − i0`,
`d2 = i2 − i0`, zigzag + unsigned LEB128. Lossless — decoder
restores exact uint32 indices (verified byte-exact on real
Promzone stream), so visual verification/picking/snap
see the same surfaces; price is ~104 ms decode
vs. zero-copy view, gain 31.4 MB less payload and
cache RAM per level.

**CFR4** (magic `0x34524643`) = CFR3 layout but instead of
uint32 indices: uint32 section length + varint stream + padding
to 2-byte boundary before materials/sectors. New C packer
`pack_indices_delta_varint` in `fast_cform.c` (`.so` rebuilt
and committed like packages F/O; Windows DLL still not rebuilt).
Generations: CFR4 (all packers), CFR3 (no
varint packer, e.g. old DLL), CFR2, CFRM — `payload_decode.js`
decodes all by magic, validates section length
(3–15 B/index), varint length (≤ 5 B), every index in
`[0, verts)` and exact stream end; corruption throws clear
error instead of rendering garbage. If packer rejects
(index ≥ verts, category sum ≠ faces), encoder
honestly serves CFR3 with warning instead of a stream the decoder
would reject.

| CFORM payload | CFR3 | CFR4 |
|---|---:|---:|
| promzona | 80.88 MB | **49.52 MB** (−39%) |
| poselok_ug | ~109.1 MB | **66.75 MB** |
| collaider | ~27.3 MB | **16.45 MB** |
| grimwood | ~26.6 MB | **16.37 MB** |
| bunker_a1 | ~4.0 MB | **2.39 MB** |
| all 5 (cache footprint) | ~248 MB | **~151 MB** |

Geom+CFORM Promzone thus 181.5 → ~150.1 MB (before Package F:
350.8 MB). Full CFR4 decode in Node (positions + varint):
~124 ms.

### Cold start: atlas/splat/materialization measured + fixed

Method like Package O (isolated copy, fresh caches, requests
like frontend parallel: CFORM/geom/AI/spawns, then
splat+atlas pages parallel; server only 127.0.0.1):

| Cold | before | after |
|---|---:|---:|
| collaider textures (splat+2 atlas pages) | 13.93 s | **7.46 s** |
| promzona textures (splat+3 atlas pages) | 5.38 s | **3.28 s** |
| promzona splat alone | 1.83 s | 1.08–1.13 s |
| atlas page materialized, no disk cache | 1.85–1.95 s | 1.0–1.25 s |
| splat build materialized | 1.99 s | 0.96 s |
| warm (same server) | 0.2–0.3 s main | unchanged |

Four causes, four fixes:

1. **Materialization was globally serialized.** The
   `_MOUNT_LOCK` also held archive extraction of
   *different* files — the real cold bottleneck
   (parallel tile prep alone changed collaider cold
   not at all: 13.9 → 14.0 s). Extraction is thread-safe
   (own file handles/buffers), so
   `_materialize_entry` now serializes per target over 64 striped
   locks: same file = same stripe (no
   double extract/backup race, counted in test),
   different files extract in parallel. Mount repair and
   batch mounts (core configs/whole level) stay under
   global lock; lock order mount → stripe, never reversed.
2. **Atlas tiles sequential.** Prep (resolve +
   materialize + DDS decode + resize) now parallel with
   hard cap `min(4, CPUs)`, global semaphore across parallel
   page requests; paste stays sequential in
   tile order — atlas PNGs byte-identical to sequential
   build (sizes/hash checked). One tile error now only
   grays its tile instead of killing the whole page.
3. **`resolve_dds_path` discarded ensure returns** and
   re-derived every candidate via `_contained()`/
   `Path.resolve()` (~0.47 s of a 1.9 s atlas page in
   profile). Fast path over already materialized targets
   in same priority order — lowercase names only so
   original-case loose file still wins;
   miss falls through to full scan unchanged.
4. **Splat PNG with default `compress_level=6`** was 1.08 s of
   1.99 s splat build (2048², profiled; Package O only
   estimated atlas/splat ~0.1 s). Now level 2 like
   atlas: 0.25 s encode, +18% bytes (3.69 → 4.35 MB),
   once cold, then disk cache, pixels identical.

Frontend: splat fetch/build now starts parallel to main
payloads instead of after CFORM decode+normals+UV loop;
geom decode + atlas page loads start before winding fix/
`computeVertexNormals`/UV loop instead of only in
category loop — server build latency now overlaps
main-thread work instead of serial append.
**Honest progress:** meta line names phase
(level data → build meshes), elapsed seconds and count of
pending textures (“loading textures (N pending,
Xs)…“ on final meta) until last atlas/splat
texture arrives or honestly failed; no fake percent
(“Loading 100% …“ removed). Timer stops on success
and error paths.

Still honest: cold still dominated by first materialization
from `.db0` (collaider atlas page cold ~7.5 s); main-wall
cold (level files + payload builds) varies with measurement
(promzona 5.6–7.4 s) and was not touched.

### Full regression (sample)

Full suite: **570 green** (1 env-gated skip), was 555.
Sample explicit: QA cases (`test_qa_fixes_20261220`),
base export gate (`test_promzone_base` + `test_export_security`),
graph persistence/reset (packages L/M), groups (Package N),
typed pins (Package H), quest blueprint (Package G):
119 tests green.

### Visual verification

Headless Chromium (Playwright, SwiftShader), isolated
studio copy outside repo, test data mount
`new-levels-053`, server only 127.0.0.1, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-p/`.

- collaider cold: progress meta visible (“Loading
  collaider: level data (CFORM, geometry, AI, spawns) (0.5s,
  1 texture(s) pending)…“, `01`), then textured with
  final meta without pending note (`02`).
- promzona CFR4: overview textured, no holes/cracks/
  color shift vs. Package O (`03`); object at station
  placed → console “Placed … at (-154.0, -13.587, 22.0)“ —
  exactly Package O snap height, picking/snap on
  varint indices identical (`04`).
- Honest limits: first QA run with Python without Pillow
  (atlas 404, gray) discarded; place/snap needed
  paused render loop or SwiftShader starved
  evaluates; final cleanup delete hit
  SwiftShader timeout and is **not** confirmed (only
  scratch copy affected, repo untouched). No FPS claim
  for 5600G APU.

### Tests

`tests/test_paket_p_cform_varint_coldstart.py` (15 tests):
varint roundtrip exact incl. category reset (Python
reference decoder), rejection at index ≥ verts/wrong
category sum/0 faces, packer missing → None, CFR4 magic +
smaller than CFR3, fallback generations CFR3/CFR2/CFRM,
out-of-range → CFR3 fallback, Python encode → node decode
roundtrip incl. corruption (absurd section length, trailing
byte, out-of-range delta, 6-byte varint, truncation;
`payload_decode_node_test.js` extended), frontend wiring
(index stats, splat prefetch before main fetch, atlas start before
`computeVertexNormals`, pending display, no fake 100%),
atlas worker cap, parallel tiles in order (dominant
color per slot, missing tile gray), resolve fast path without
candidate scan, mixed case keeps full scan,
parallel materialization (24 files × 2 simultaneous =
24 extracts, contents exact), splat PNG level.
`tests/fast_cform_test.c`: NULL/zero/category sum/OOB/
capacity guards + zigzag bytes of new packer under
ASan/UBSan. Package O tests now pin
CFR3 generation explicitly. Full suite: 555 → **570 green**
(1 env-gated skip).

### Open items / next step

`fast_cform.dll` (Windows) rebuild so GEO4/CFR4 instead of GEO3/CFR2 is served there too (release package) —
fallbacks tested but Windows gets savings only with new DLL. Cold-start remainder: batch mounts
(core configs/whole level) still serial under
mount lock; geom payload (100.6 MB Promzone) is now the
largest single item. Next step unchanged: playtest
on Nils' installation (blocker 1 from Package M — there also
load time/FPS on 5600G and picture with base textures),
then release package (bump + build + DLL).

## Package Q: Geom payload (GEO5) + batch mounts + final checkpoint (20 Dec 2026, night)

### Geom payload measured and reduced losslessly (GEO5)

Open from Package P: geom payload 100.6 MB (Promzone) largest
single item. Before build all five New Levels levels measured
(real GEO4 payloads, isolated copy): Promzone 4,507,812
verts, 14,627,943 indices, 7,515 draws; sections positions
30.1 MB (table 1.7 + data 28.5), indices local uint16
29.3 MB, UV 18.0 MB, normals 13.5 MB, aTile 9.0 MB, groups
JSON 0.6 MB.

Two lossless candidates built, rest rejected:

- **aTile section stripped.** aTile is constant per draw (extractor
  derives it only from tile index) and on all
  five levels byte-identical to what `groupsMeta` implies
  (`tile_idx & 255` → column, 15−row). Encoder verifies
  this identity byte-exact before stripping;
  if it diverges (or `tile_idx` missing), stays GEO4. Decoder
  rebuilds aTile from meta exactly.
- **Indices delta/varint per draw** (Package P packer reused,
  categories = draws, predictor reset per draw,
  global indices): Promzone 29.3 → 16.9 MB. No new
  C symbol, so no new DLL requirement. Local
  uint16 packer runs first as validator (every index in
  its draw range, draw ≤ 65,536 verts) — varint packer
  only knows face counts and could not check that; without
  this proof decoder would rightly
  reject payload. GEO5 only if payload actually
  shrinks, else GEO4.

**GEO5** (magic `0x354F4547`, flags positions+varint) = GEO4
without aTile section, indices as uint32 section length +
varint stream. Generations: GEO5 (all packers + verified
aTile), GEO4 (no varint packer / aTile diverges / no
shrink), GEO3, GEO2 — decoder by magic, strict
flag sets per generation, section length (1–5 B/index),
varint length (≤ 5 B), every index in its draw range,
exact stream end; corruption throws instead of rendering garbage.

| Geom payload | GEO4 | GEO5 |
|---|---:|---:|
| promzona | 100.61 MB | **79.25 MB** (−21%) |
| poselok_ug | 134.96 MB | **105.80 MB** |
| collaider | 35.69 MB | **28.44 MB** |
| grimwood | 44.79 MB | **35.57 MB** |
| bunker_a1 | 5.27 MB | **4.24 MB** |
| all 5 | 321.3 MB | **253.3 MB** (−68 MB) |

Geom+CFORM Promzone thus ~150.1 → ~128.8 MB (before Package F:
350.8 MB). Honest price: Node decode of real Promzone
payload best-of-5 152 ms vs. 109 ms GEO4 (+43 ms; varint
stream alone ~127 ms incl. range validation, GEO4
expands 14.6M local indices). Decoded
indices, aTile, positions, UVs and normals GEO5 vs. GEO4
byte/value verified identical — visual verification, picking and
snap see the same surfaces.

Rejected with measurement: octahedron normals (−4.5 MB, but
angle error + shader change for smallest gain);
zlib sections (UV 18.0 → 4.8 MB, normals 13.5 → 4.5 MB,
indices 29.3 → 9.7 MB reference — much smaller, but
decoder is synchronous and `DecompressionStream` would make it
async; bigger change than a
checkpoint package should carry, candidate after v0.2);
draw merge (groups already merge per texture/page, draws
carry picking meta, JSON only 0.6 MB); finer UV/normal
quantization (changes image without need, small gain vs. GEO5).

**Windows DLL finding (corrected packages O/P):** checked-in
`fast_cform.dll` (v0.1.0) exports only
`build_cform_multilayer`, `extract_level_geom_draws` and
`find_nearest_ai_node` — no packers. Windows therefore
serves GEO2/CFRM currently, not GEO3/CFR2 as packages O/P
stated. Fallbacks tested; full
payload savings (GEO5/CFR4) on Windows only with newly
built DLL (blocker 2 in release checklist).

### Batch mounts parallelized

Core configs and level mount extracted strictly serial
under mount lock. Extraction/copy within the batch now parallel (`_MountBatch` in
`db0_vfs.py`): worker cap `min(4, CPUs)`, global semaphore
across parallel batch mounts. Planning stays serial
under mount lock — budget accounting (still counts
bytes actually written, chunk by chunk with
128 jobs so historical budget semantics and
archive override order across chunk boundaries preserved),
mount repair, target dedupe (without refresh first archive wins,
with refresh last, as serial), marker/
memo semantics unchanged. Packed level files on disk before
loose phase (packed wins as before).
Errors honest: per file logged, first error after
chunk propagates, no success marker/memo on failure,
already written files remain (as on serial
abort).

Measured cold (isolated copy, test data mount, incl.
VFS index on first level): promzona level mount
4.36 → 3.08 s, poselok_ug 5.9 → 4.33 s, collaider
1.1 → 1.09 s (few files, IO-bound); mounted trees
byte-identical to serial state. Core mount not
measurable here (test data without `db/configs`) but covered by integration test
with packed fake archive; on Nils' installation
with thousands of config files gain expected and
to note in playtest.

### Final checkpoint prep

- **New release checklist:** `docs/RELEASE_CHECKLIST.md` —
  open blockers (playtest on Nils' installation,
  DLL rebuild incl. export list, version bump with
  file list, archives + gate, CI matrix), concrete
  playtest steps, bump/build/publish
  checklists. Status honestly **no-go for tag/release** until
  blockers cleared; scope blocker from Package M done since
  Package N.
- **Final doc consistency:** CHANGELOG unreleased extended with GEO5 +
  batch mounts (geom+CFORM ~129 MB), README
  unreleased paragraph corrected to delta/varint indices in general,
  AUDIT header names packages A–Q. Version strings
  still `v0.2.0-alpha` / `0.2.0a0` on the experimental branch (bump list
  in checklist). Static
  release gate green (136 tracked files before this package;
  with checklist + tests correspondingly more).

### Visual verification

Headless Chromium (Playwright, SwiftShader), isolated
studio copy outside repo, test data mount
`new-levels-053`, server only 127.0.0.1, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-q/`.

- Promzone loads with GEO5 (`geomBytes: 79247169`,
  `geomIndexPacked/geomTileFromMeta: true`,
  `geomIndexBytes: 16910913`, decode 194 ms in browser),
  overview textured (`01`): no holes, no cracks,
  no color shift vs. Package P — aTile reconstructed from
  meta sits correctly.
- Object at station placed → console “Placed … at
  (-154.0, -13.587, 22.0)“ (`02`), exactly Package O/P
  snap height; cleanup deleted (3 → 2, the 2 were leftover
  from hung run in scratch copy).
- 0 page errors; only response ≥400 `/api/qa_hold` 404
  (QA probe). Honest limits: two earlier runs hung
  under SwiftShader (screenshot timeout or place evaluate
  without paused render loop) and were discarded; camera
  move for station shot did not apply, `02` is overview with placed console line. No FPS claim for
  5600G APU; base textures still missing in test mount.

### Tests

`tests/test_paket_q_geom_batch_checkpoint.py` (21 tests):
GEO5 header/flags/size vs. GEO4, fallbacks (aTile
mismatch, missing `tile_idx` keeps uint16, no varint
packer → GEO4, no position packer → GEO3, inactive draws
→ GEO4 uint32, cross-draw index → GEO4, no shrink →
GEO4), varint packer with draw categories (roundtrip +
sum rejection), Python encode → node decode roundtrip
incl. corruption (absurd section length, trailing byte,
out-of-draw delta, 6-byte varint, wrong flags,
renamed `tile_idx`, truncation;
`payload_decode_node_test.js` extended), frontend wiring;
batch worker cap + real parallelism, error honesty
(other jobs run, error propagates, bytes written
counted), dedupe first/last wins, budget semantics
(planned vs. written), core mount integration
(contents + marker, error → no marker), level mount
(packed wins before loose, error → no ensured memo),
doc consistency (checklist/CHANGELOG/AUDIT). Package O tests
now pin GEO4 generation explicitly. Full suite:
570 → **591 green** (1 env-gated skip).

### Open items / next step

Still playtest on Nils' installation (blocker 1,
steps in `docs/RELEASE_CHECKLIST.md` — there also
load time/FPS on 5600G, picture with base textures and
core mount time), then release package (DLL rebuild, bump,
archives, CI). Payload remainder after v0.2: zlib sections
with async decoder. Cold-start remainder stays first
materialization from `.db0`.

## Package R: zlib rejected (measurement) + DLL build prep + security audit (20 Dec 2026, night)

### zlib payload sections: measured and rejected

Open from Package Q: zlib sections would be much smaller but
decoder is synchronous; `DecompressionStream` would make it
async. Package R measured end-to-end on real
Promzone payloads (GEO5 79.2 MB + CFR4 49.5 MB =
128.8 MB) instead of estimating:

- Size: zlib level 1 → 59.2 MB (45.9%/46.1%), level 6 →
  55.9 MB. Server compression cold +2.1 s (level 1, both
  payloads; level 6 +3.7 s), Python decompression 0.61 s.
- Browser (headless Chromium, loopback, both payloads parallel,
  `fetch` + `arrayBuffer`, median of 5): identity **219 ms**,
  HTTP-gzip level 1 **494 ms**, manual
  `DecompressionStream('deflate')` **612 ms**. Individually: geom
  136/330/407 ms, CFORM 93/202/234 ms.

Decision: **no GEO6/CFR5, no async decoder.**
Studio server binds only 127.0.0.1 (native zero-socket), there is
no network path where compression could win back time —
decompression on loopback costs more than
saved transfer, and per-section zlib would decompress the same
bytes with more stream overhead and cannot beat
whole-payload numbers. Format stays
GEO5/CFR4 with legacy fallbacks GEO2/CFRM (old DLL); tests
pin that no `DecompressionStream`/`Content-Encoding`
silently applies and server stays loopback-only.
Reproducible: `tools/bench_payload_compression.py`
(size/server cost; browser numbers above). Revisit only if
payloads are ever served over a real network.

### DLL build preparation

New: `tools/build_fast_cform.py` — documented build path
for blocker 2 of release checklist. Builds
`backend/fast_cform.dll` (MSVC `/LD` from x64 Native Tools or
MinGW `x86_64-w64-mingw32-gcc`, also cross from Linux) or
`libfast_cform.so`, pins exports via generated `.def`
to exactly nine entry points (3 originals + 6 packers;
old MinGW DLL exported whole CRT, 51 exports),
builds to temp file and replaces target only after
passing verification. Verification is pure Python
(PE export table incl. x86-64 machine check, ELF `.dynsym`),
runs on Windows without objdump and for a
cross-built DLL not loadable here; `--verify`
checks existing libraries, `--dry-run` shows command.

Honestly checked on this machine: **no Windows toolchain
present** (no MinGW/MSVC; Clang present but without
Windows headers — `stdlib.h` missing), DLL was **not**
rebuilt here and script reports that with exit 2 instead of
faking a build. Verified: `--verify` on checked-in
DLL fails correctly (PE x64, 51 exports, all
6 packers missing), on `.so` passes (9/9); real
Linux build via script to scratch target verifies
9/9 exports and loads via ctypes. Still open: build on
Windows/MinGW + smoke test (load level, payload stats
GEO5/CFR4), then commit DLL — steps in
`docs/RELEASE_CHECKLIST.md` (blocker 2 updated).

### Security audit of new APIs (graph, config index, groups, export)

Checked: auth (all `/api` routes token + host allowlist;
POST additionally origin + JSON content-type; QA endpoints
gated), traversal (`safe_join`/`sanitize_component` on
export/download/project paths, symlink containment),
caps, injection (Lua/XML/LTX escaping in export bundle and
quest export, identifier validation), honest errors
(status codes, no fake success). Group APIs
(`group_assign`/`group_state`/autosave) were already
fully capped (objects, IDs, groups, name length,
lock semantics atomic). Four findings fixed, all with tests:

1. **Unlimited graph count via graph API.** Autosave
   payload caps `graphs` at 512 but
   `save_graph_payload` did not — arbitrary many `graph_id`s
   could grow autosave state (rewritten entirely on each save)
   without bound. Now shared
   `MAX_GRAPHS_PER_PROJECT = 512` for both
   write paths; updating existing graph still allowed at
   cap, new graph over → 400 `GRAPH_LIMIT`,
   nothing written.
2. **Deeply nested graph fields → 500.** Node/edge
   fields persisted verbatim; thousands of
   nesting levels blew recursion limit in
   `json.dumps`/`deepcopy`. Iterative depth/container
   walk in `validate_graph_entry` (depth ≤ 32, ≤ 250,000
   containers) → clean 400 `INVALID_GRAPH`.
3. **Config index IDs without length cap.** Crafted
   config entry became multi-MB index ID (section name,
   dialog/string IDs, reference sets). Now
   `MAX_ID_CHARS = 256`; skipped entries land honestly in
   `cap_reasons` and degrade completeness instead of
   silently disappearing.
4. **Export `mod_name` unlimited → 500.** Became
   >255-byte filename (`tm_<mod>.ltx`, ZIP name, MO2 folder)
   and uncaught `OSError`. Now honest rejection over
   128 characters (`INVALID_MOD_NAME` db0 / `INVALID_EXPORT_FIELD`
   ZIP, there also `author`/`description` ≤ 4096) instead of silent
   truncation. Browser QA also found: ZIP export responded
   HTTP 200 with `ok:false` and frontend stayed silent on
   failure — now honest status (400) + error toast.

### Visual verification

Headless Chromium (Playwright, SwiftShader), isolated
studio copy outside repo, test data mount
`new-levels-053`, server only 127.0.0.1, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-r/`.

- Promzone loads unchanged GEO5/CFR4 (`geomBytes: 79247169`,
  `cformBytes: 49524154`, decode 181/269 ms in browser),
  overview textured (`01`), no holes/cracks vs.
  Package Q; meta identical (3736.0k tris, 975 spawns).
- Security probes live: `/api/config_index` and
  `/api/quests/graph` without token → 401; with session:
  export `mod_name` 300 chars → 400 `INVALID_MOD_NAME`
  (db0) or 400 `INVALID_EXPORT_FIELD` (ZIP), deeply
  nested graph → 400 `INVALID_GRAPH`,
  config index 200 (206 files, honest counts).
  0 page errors; only responses ≥400 are three
  intentional 400 probes.
- Honest limits: two QA runs hung under SwiftShader
  (tab click/screenshot without paused render loop) and
  were discarded; no FPS claim for 5600G APU;
  base textures still missing in test mount.

### Tests

`tests/test_paket_r_zlib_dll_security.py` (19 tests):
graph cap (new over rejected, update allowed),
depth cap (validation + API 400, nothing saved),
normal graph stays valid, config index oversize section/IDs
skipped with cap reason + degraded completeness,
export field caps db0/ZIP, ZIP export HTTP status + toast
(source pin), DLL export list == C definitions ==
ctypes bindings, checked-in DLL fails honestly
(6 packers missing), `.so` passes, garbage/truncated PE
rejected, `.def` pinning, build commands MinGW/MSVC/Linux,
missing toolchain → exit 2 without build, checklist doc,
zlib bench tool roundtrip/ratio + verdict both directions,
no zlib format/no `Content-Encoding` in tree,
loopback-only pin. Full suite: 591 → **610 green**
(1 env-gated skip; one run had flaky timeout in
parallel fuzz test, rerun + single test green).
Ruff (CI scope + tools) clean.

### Open items / next step

Still playtest on Nils' installation (blocker 1) and
DLL rebuild on Windows/MinGW with new script incl.
smoke test (blocker 2, now documented executable),
then release package (bump, archives, CI). zlib done/rejected until
real network transport, no
open payload candidate before v0.2.

## Package S: Full QA sign-off QA-01–QA-18 + Promzone sign-off + backup update prep (20 Dec 2026, night)

Method: all test cases QA-01 through QA-18 from QA report
(`qa-bericht-2026-12-20.md`) re-checked, headless Chromium
(Playwright, SwiftShader) + API, isolated studio copy outside
repo, test data mount `new-levels-053`, server only 127.0.0.1,
then stopped. Screenshots + `qa-results-merged.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-s/`.
Honest run limits: three runs hung under SwiftShader
(wireframe screenshot 3.7M tris, camera drag with render loop running) and were discarded; sign-off ran in
parts (QA-01–08, QA-09 + fix retest, QA-10–18 with render pause
like Package Q, QA-10 additionally with real mouse). No FPS claim
for 5600G APU, base textures still missing in test mount.

### Sign-off table

| ID | Result | Evidence (short) |
|---|---|---|
| QA-01 start/smoke | PASS | UI loads, map tab active, start level `bunker_a1` (available instead of blind `l01_escape`, B-01), 183.1k tris/96 spawns, no error toast, 0 page errors (`01`) |
| QA-02 tabs | PASS | All 8 tabs render (original QA had 5; particles/SDK07 honestly marked preview/not in build) (`02`) |
| QA-03 quest logic | PASS | Dialogs subtab: honestly “0 Quests \| 0 Dialogs \| 1 Tips“, “No dialogs found.“ with explanation, campaign select with custom graph + “No campaigns — base-game configs not mounted“ (B-03); + new node 1→2 nodes, inspector shows fields, validation OK/2 warnings; pre-flight typecheck API 0/7 honestly FAIL without export gamedata (`03`–`03c`) |
| QA-04 dialog save | PASS | Invalid: 400 `BAD_REQUEST` with clear message; valid: 200, strings saved |
| QA-05 asset/OGF | PASS after fix S-01 | Viewer empty state honest (B-05), but list empty without explanation + error toast on tab open → fixed, retest `05b`: empty-state text, no toast, API `total: 0` on addon mount |
| QA-06 export + spawn check | PASS after fix S-02 | Spawn check honestly 2 PASS/2 WARN/1 FAIL on `bunker_a1` (HTTP 400), 3/2/0 on Promzone; pack log stayed on “Ready…“ → fixed, retest `06c` shows all check lines in log |
| QA-07 settings | PASS | “Valid (6 packed .db0 archives detected)“, no `[MO2]_tex_cache` in import list (B-06); only real mod-shaped folder `projects` offered in scratch input (`07`) |
| QA-08 Promzone load | PASS | Search + click loads Promzone: 3736.0k tris, 893,360 AI, 975 spawns, 4 transitions, GEO5 79,247,169 B / CFR4 49,524,154 B, decode 197/147 ms (`08`, `08b`) |
| QA-09 texture/grass/wireframe | PASS | Grass label OFF→ON (“3D Grass (level.details): ON“, B-07), textures visible (`09`); wireframe flag toggles synchronously on/off, screenshot times out under SwiftShader (headless limit, not proven product bug) |
| QA-10 camera | PASS | Real mouse: drag orbit (0,153,240)→(−153,231,8,52,6), wheel zoom →(−126,1,236,2,−5,4) (`10`) |
| QA-11 place default | PASS | B-08 stays fixed: preset “Inspector (right)“, quest box placed (−153.5/−22.374/23), list immediately “Placed Objects (1)“, inspector current (`11`) |
| QA-12 medkit place | PASS | Medkit immediately in list (2) + inspector, already after 600 ms (B-09) (`12`) |
| QA-13 move/rotate/snap | PASS | Move →(−151.5/−22.374/25), rotate 45°/scale 1.15, snap Y −22.368; inspector follows every step (B-10) (`13`) |
| QA-14 undo/redo | PASS | Undo takes exactly snap step back, redo restores it; console log API: exactly 1× “Undo applied“/“Redo applied“ (B-11) (`14`) |
| QA-15 save | PASS | “975 Spawns saved for promzona!“; API: save 1 spawn → reload 1, empty list → count 0, reload empty (B01 regression) |
| QA-16 export gate | PASS | `POST /api/export_db0` honestly blocks: 400 `EXPORT_VALIDATION_FAILED`, warnings with reasons (incl. missing medkit mesh in mount), no archive written (exports folder empty) |
| QA-17 layout 1024×700 | PASS | No horizontal overflow (scrollWidth 1024), canvas 599×274, toolbar wraps without overlap (B-12) (`17`); usable, not comfortable |
| QA-18 console/network | PASS | 0 page errors in all runs; responses ≥400 only expected probes: QA-hold 404, SDK07 overview 503 (honestly “not in this build“), intentional 400s (QA-04/06/16) |

New findings, both small and fixed in Package S (with tests):
**S-01 (QA-05, low):** OGF list without empty-state explanation
and error toast for default model on mere tab open
(B-05 remainder) — now silent default load + honest
list empty state, search reruns on tab reopen.
**S-02 (QA-06, low):** spawn & load check did not write its
result to pack tab log — now summary +
check lines (`code`/`msg_en`) there too. No further new
bugs; B-01 through B-12 remain fixed (B-04 was not a Package A item).

### Promzone base sign-off

Built reproducibly in isolated copy
(`tools/build_promzone_base.py --all-spawn <New-Levels>/gamedata/spawns/all.spawn --zip …`,
export + zip outside repo): location analysis confirms
prom_9 (−154.1/−28.5/22.1, GVID 5401, 759 level entities,
32 in 90 m radius, 3 campfires, 5 animpoints); 15 placements
(7 objects, 8 NPCs: trader, mechanic, 3 camp stalkers,
2 guards, patrol) via placement API, spawn Lua with
15 stable story_ids; definition 4 repeatable quests +
1 main quest, quest/dialog graph 22 nodes/30 edges/0 errors
(softlock validator), 4 verified dialogs, smart design
3 jobs/4 chains. Export gate passed: 17 files only
`gamedata/` text, reference gate 5/5 checks, config references
92 (66 own + 10 external resolved; rest honest warnings
for base sections not provable in addon mount,
plus GVID warning 5396/5397/5402/5403 checked against all.spawn and
smart-terrain GVID 0). New in Package S: **MO2 zip** as
reproducible step (`write_mo2_zip`, `--zip` in build tool,
only after passed gate): 18 entries (`meta.ini` +
17 `gamedata/` files), 13,844 B, sha256
`0b455fe9…53bbc`, CRC ok, rebuild with same filename
byte-identical; game data extensions (`.ogf`/`.spawn`/`.db0`/…)
honestly rejected instead of packed. Still open and
unchanged: no in-engine test (DLTX registration, tm scan,
simulation merge, `beh` routines, trader inventory,
mechanic repair dialog) — playtest on Nils' installation.

### Backup update preparation

Night backup `~/workspace/backups/anomaly-studio-20261220-012654/`
is state from 01:26 (before packages B–S) and thus outdated.
Prep for final backup (steps in
`docs/RELEASE_CHECKLIST.md`): new directory with timestamp
(do not overwrite old), git bundle of all local branches,
docs (AUDIT, QA report, night plan, release checklist),
`SHA256SUMS`, bundle verification + restore probe to disposable
target, no game data/test data. Run after
last commit of the night so bundle HEAD is
final state; no push/tag.

### Tests

`tests/test_paket_s_qa.py` (6 tests): OGF empty state +
silent default load + re-search on tab reopen,
spawn check pack log with real backend fields, MO2 zip
layout/meta.ini/determinism and rejection of game data/
missing tree (nothing written). Full suite:
610 → **616 green** (1 env-gated skip).

### Open items / next step

Still blockers 1 (playtest on Nils' installation, incl.
Promzone base + MO2 zip in-game, FPS on 5600G APU) and
2 (DLL rebuild Windows/MinGW), then release package
(bump, archives, CI) — see `docs/RELEASE_CHECKLIST.md`
(Package S status). Go/no-go: **GO for alpha preparation**,
still **no-go for tag/release** until blockers cleared.
Next step: final backup per checklist,
then Nils' playtest.

## Package T: Playtest package + Linux archive + CI simulation (20 Dec 2026, night)

### Playtest package for Nils

New: `docs/PLAYTEST.md` — step-by-step for Nobara + real
installation (backup/MO2 profile copy/test save, requirements
Python ≥ 3.10 + Pillow incl. venv path, start from archive `--web` or
repo, paths via “Paths & Settings“ → “Save & Validate All Paths“,
base level + Promzone with texture check, place/snap/undo,
FPS table, cold start by renaming cache, Promzone base as
MO2 zip build/import/in-game quests, error report template with
log paths, results table). Honestly marked: base never
tested in engine, version display targets **`v0.2.0-alpha`** on the experimental branch (until published release), start tab is quest builder (browser finding,
guide corrected). Guide is required file in
release gate and both archives.

**FPS display in editor** (required for FPS step, there was
none): overlay bottom-right on map tab, real frame count over
500 ms window (`FPS: N (X ms)`, `window.__editorFps`), vsync cap
named in tooltip. Browser finding + fix: count runs only while
map tab renders — otherwise value inflated on other tabs
(`__editorFps` is `null` there, QA proven).

### Hardening: archive build + CI matrix locally

Largest risk solvable without real installation from
release checklist (blockers 4/5): Linux archive could not
be built while Windows launcher + embedded runtime were missing
(`build_archives` required both), and verification faked
GTK self-test with guessed `DISPLAY=:0`. Now:

- `cli/build_releases.py --linux-only|--windows-only|--verify-only
  --out-dir <path> --no-smoke`; both archives still atomic
  (temp + rename, no half archive on error), Windows build
  refuses without runtime honestly.
- Verification per archive: required files incl. `docs/PLAYTEST.md`,
  clean default settings, no local settings/`spawns_parsed`,
  **no game asset extensions** (`.db0/.dds/.ogf/.spawn/…`, new),
  OPSEC scan, launcher `+x`, plus honest smoke test: start unpacked
  server on `127.0.0.1` (free port) and fetch UI;
  native GTK self-test only with real `DISPLAY`/`WAYLAND_DISPLAY`,
  else reported skipped instead of faked.
- CI matrix simulated locally as far as possible here (only Python
  3.12/Linux installed): `compileall`, static release gate,
  node syntax check all `frontend/*.js` + inline script, Ruff
  exactly CI version 0.17.8 (`backend cli tests tools` clean),
  Pillow present (texture tests run instead of skip). For
  3.10/3.11 legs newly pinned as test: all Python sources parse
  with 3.10 grammar (`ast.parse(feature_version=(3,10))`).
  Honest limit: real 3.10/3.11 interpreters and Windows run
  only in GitHub CI (blocker 5 remains).

### Linux archive built and verified

`Anomaly_Studio_v0.2.0-alpha_Linux_x86_64.tar.gz` outside
repo (`~/workspace/your_files/playtest-2026-12-20/paket-t/`),
1.53 MB, 144 files / 9.65 MiB unpacked, deterministic (rebuild
byte-identical, SHA256 in Package T report), 0 game assets, 0
symlinks, no local settings. Honest contents: allowlist = all
tracked files, so also `tests/` (48 files), `.github/` and
`.bat` — harmless and useful for Nils' test run, but not
a slim end-user package; index JSONs are largest items.
Archive name matches **`v0.2.0-alpha`** target (blocker 3 bump on experimental branch).

### Visual verification (from unpacked archive)

Headless Chromium (Playwright, SwiftShader), archive unpacked outside
repo, test data mount `new-levels-053`, server only
127.0.0.1:8799, then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-t/`.

- Start in quest tab (`01`), map tab with FPS overlay (`02`,
  `bunker_a1` 183.1k tris/96 spawns), Promzone textured (`03`,
  3736.0k tris, 893,360 AI, 975 spawns, 4 transitions — exactly
  Package S values), 0 page errors, 0 responses ≥ 400 on final run.
- Honest run findings: Promzone CFORM 404 because `/tmp` tmpfs
  (512 MB) filled from materialization caches (`Errno 28` in
  server log; guide now names disk space as requirement);
  texture 404s in one run because QA server used Python
  environment without Pillow; SwiftShader FPS (0–4) is no claim
  for 5600G APU — section 5 of guide covers that.

### Tests

`tests/test_paket_t_playtest_archive.py` (9 tests): Linux build without
Windows runtime (contents, no untracked/game data, no
temp leftovers), Windows refusal, game asset rejection in
verification, PLAYTEST required in both archives + gate,
CLI flag conflict, guide contents/honesty, FPS wiring,
Python 3.10 grammar on all sources. Full suite: 616 → **625 green**
(1 env-gated skip). Ruff 0.17.8 + release gate + node checks clean.

### Open items / next step

Still blocker 1 (playtest on Nils' installation — now with
`docs/PLAYTEST.md` + Linux archive prepared runnable), blocker 2
(DLL rebuild Windows/MinGW), blocker 3 (version bump, largely done on experimental), blocker 5
(GitHub CI). Blocker 4 done for Linux (archive built +
verified + smoke), Windows archive still needs Nils' machine.
Go/no-go unchanged: **GO for alpha preparation, no-go for
tag/release.** Next step: final backup, then Nils'
playtest per `docs/PLAYTEST.md`.

## Package U: LTX export path + slim archive + native guard (20 Dec 2026, night)

### Prioritization (honest)

From `docs/AUDIT.md`/`docs/RELEASE_CHECKLIST.md` solvable without Nils' real
installation, sorted by harm × safety:
(1) **LTX editor export path** — silent data loss (see below),
(2) **slim end-user archive** — explicit Package T remainder,
(3) **native segfault** found during test run (see below).
Deliberately deferred: group hierarchy/multi-move (flat groups are
not an alpha blocker per checklist; multi-move needs
gizmo/undo concept and browser QA on real picture), dialog editor
depth and spawn catalog (not honestly
validatable without base configs), performance remainder (payload done, zlib rejected,
FPS measurable only on Nils' APU).

### LTX editor: save never reached export (FIXED)

`POST /api/save_ltx` wrote only to VFS mount cache
(`.studio_cache/vfs_mount/configs/<rel>`). Export bundle
(spawn overrides + quest items) did not know these files: editing
LTX then exporting yielded an archive **without** the
change, without warning; mount refresh also moved the edit
into a backup directory. That was the open “export path for saved files“ from Package N.

Now: durable storage is a project override
`projects/<id>/ltx_overrides/configs/<rel>.ltx`
(`backend/export_bundle.py`: `save/load/collect_ltx_overrides`),
mount copy remains for editor/config index. Bundle copies
overrides into both export paths (.db0 and MO2 zip) as
`gamedata/configs/<rel>`; report fields `ltx_override_count/files`
in export validation. Collision with generated file at same path: explicit edit wins with loud
warning `LTX_OVERRIDE_OVERWRITES_GENERATED` (never silent, re-bundle
idempotent). Caps: 16 MiB/file, 512 files, 64 MiB total —
exceeding is export error, no silent truncation.
`GET /api/ltx/<rel>` prefers project override and names
source (`source: project_override|mounted`); new
`GET /api/ltx_overrides` lists active project
overrides. Save response names project + export path, UI shows
persistent honest receipt (“Saved to project … — exportsas gamedata/configs/…", previously a 3.5 s toast with no destination).
Honest limit: There is still no UI to list/delete overrides (API list
exists); an override remains until the file is removed from the project
folder. The LTX tab stays in the lab until playtest confirms the path
against real configs.

### Lean end-user archive (Package T remainder done)

`cli/build_releases.py` no longer packs dev files:
`tests/`, `.github/`, `docs/AUDIT.md`, `docs/RELEASE_CHECKLIST.md`,
the builder/gate itself, bench/DLL build tools, and the other platform
(Linux: no `.bat`/`fast_cform.dll`; Windows: no `.sh`/`.so`). Kept on
purpose: `docs/PLAYTEST.md`, `docs/promzone-base.md`,
`tools/build_promzone_base.py` (playtest step), `cli/anomaly_db_tool.py`,
launcher sources (origin of binaries). Archive verification now actively
rejects dev files. README/PLAYTEST state honestly that AUDIT/tests/
checklist live only in the source repo. Measured (Linux):
1.60 MB / 166 entries (Package T) → **1.32 MB / 106 entries**,
deterministic rebuild byte-identical (SHA256 in package U report),
verification including unpacked server smoke PASS,
0 game assets/dev files.

### Finding during test run: native packer segfault (FIXED)

The full suite segfaulted in `test_geom3_u32_index_fallbacks`:
The fixture claimed `vert_count=70000` over 7-vertex buffers,
and the native packers trust the count — out-of-bounds read
in C, previously “green” only via heap layout. All packer wrappers
(`pack_floats`, `pack_positions_blocks`,
`pack_indices_local_u16`, `pack_indices_varint`) now reject
counts the ctypes buffer cannot cover, and both encoders
(`encode_geom_payload`, `encode_cform_payload`) honestly throw
`ValueError` instead of building a legacy payload with a lying header.
The fixture now uses real 70,000-vertex buffers.
Production callers (buffer ≥ count) are unchanged.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated studio
copy outside the repo, test data mount `new-levels-053`,
server only 127.0.0.1:8797, then stopped. Screenshots +
`qa-results.json`: `~/workspace/your_files/playtest-2026-12-20/paket-u/`
(including lean Linux archive).

- LTX save via API + reload: status “Project override (project
  'default') — exports as gamedata/configs/paket_u_qa/
  test_override.ltx" (`02`); edit in editor + real Save button:
  “Saved to project 'default' (23 Bytes) — exports as …" (`03`).
- `GET /api/ltx_overrides`: 1 file with export path.
- `.db0` export (force, isolated copy): `ltx_override_count: 1`,
  file present in verified TOC
  (`configs/paket_u_qa/test_override.ltx`).
- 0 page errors, 0 responses ≥ 400. Honest: LTX list empty
  (“LTX CONFIGS (0)", no core mount in the copy) — override path
  is proven; real base configs remain playtest.

### Tests

`tests/test_paket_u_ltx_archive.py` (11 tests): LTX roundtrip
save/load/collect/bundle + project isolation, collision with
warning + idempotence, traversal/non-LTX/oversize rejection,
cap error instead of truncation, server/frontend wiring,
packer guards + encoder `ValueError`, lean Linux archive
(no dev files, playtest/promzone tool kept), Windows
exclusions, verification rejects dev files, README honesty.
Full suite: 625 → **636 green** (1 env-gated skip), Node checks
clean, release gate PASS. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, including
LTX override on real configs), Blocker 2 (DLL rebuild), Blocker 3
(v0.2.0-alpha version bump, pending), Blocker 5 (GitHub CI); Windows
archive still needs Nils' machine (will be lean as well). Newly open,
small: override list/delete in the UI. Go/No-Go unchanged:
**GO for alpha prep, No-Go for tag/release.**

## Package V: LTX override UI (list/delete/undo) + .bak hardening (20.12.2026, night)

### Manage LTX overrides instead of folder hand work

Package U left as a small open item: overrides were listable via
`GET /api/ltx_overrides`, but neither visible nor removable in the UI —
anyone wanting to undo an edit had to delete files in the project folder
by hand. Now in the LTX tab
(bottom sidebar, tab layout unchanged):

- **List** “Project Overrides (N) — <project>” with path, bytes,
  export path and Delete button per entry; click opens the
  file in the editor. Refresh on tab open, after save/delete/undo
  and via button, so a project switch does not leave a stale list (with
  stale delete buttons). Export-blocking errors
  from the API are shown in the list instead of hidden.
- **Delete is soft-delete**: `POST /api/ltx_overrides/delete`
  moves override + `.bak` to
  `projects/<id>/ltx_overrides_trash/<token>/configs/<rel>`
  (nothing is unlinked) and returns the token as an undo handle.
  `POST /api/ltx_overrides/restore` (Undo button in the
  status bar) moves back and **honestly refuses (409)**,
  if a newer override at the same path was saved in the meantime —
  undo never silently overwrites. Missing override → 404
  `LTX_OVERRIDE_NOT_FOUND`, broken token/traversal → 400.
  Both routes are behind the project generation guard.
- **Honest confirmation** before delete: export impact,
  trash instead of erase, cache behavior and (if the file is open)
  editor reload including loss of unsaved edits.
- **Mount cache coherence**: On first save of a path
  the server snapshots pre-edit mount-cache content to
  `projects/<id>/ltx_override_originals/configs/<rel>` (first
  snapshot wins, outside the export tree). Delete restores
  the cache exactly to that original, undo writes override
  content back into the cache. Legacy overrides from Package
  U without snapshot are marked “no pre-edit snapshot (legacy)”; the delete
  response then honestly says the cache keeps showing the edit until the
  next remount, instead of pretending it vanished.
- **Finding in our own test**: `safe_join` resolves symlinks that stay
  in the base directory — a hand-set `link.ltx -> x.ltx`
  would have made delete/restore act on `x.ltx`. New
  `_ltx_file_path` helper refuses any symlink component under
  the base directory (also in `load_ltx_override/original`).

### Hardening: .bak name collision (audit minor item 15)

`atomic_io.backup_path_for` replaced the suffix: `state.json` and
`state.txt` shared `state.bak` and overwrote each other's
backups. Now `.bak` is appended (`state.json.bak`);
the only exception remains game archives (`mod.db0` → `mod.bak`),
because `mod.db0.bak` would still match the game's `*.db*` glob.
Visible effect: autosave backup is now
`state_latest.json.bak` (backend messages, frontend hints and
tests adjusted; an old `state_latest.bak` is left in place and
not deleted). Deliberately untouched: the other open audit items need
concept/migration (cache invalidation, global stores, project lock) or Nils' machine
(playtest, DLL, CI) — see release checklist.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated studio
copy outside the repo, one real test-data LTX
(`environment/ambients/bunker_a1.ltx` from `new-levels-053`) placed in the
copy's mount cache (no core mount), server only
127.0.0.1:8796, then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-v/`.

- Empty state with honest hint (`01`), edit + real
  Save button → override listed with export path (`02`),
  delete via real button including confirmation dialog (wording in
  `qa-results.json`) → list empty, editor shows original
  again without edit, Undo button visible (`03`), undo → override
  back, editor shows edit with source “Project override" (`04`).
- API: `has_original: true` after save; delete of missing
  override → honest 404. 0 page errors, 0 unexpected
  responses ≥ 400. Honest: LTX list still empty (no
  core mount in the copy) — real base configs remain playtest.
  One first QA run failed honestly (file not in
  mount, save blocked) and is noted in the Package V report.

### Tests

`tests/test_paket_v_ltx_overrides_ui.py` (7 tests): soft-delete +
undo roundtrip including snapshot “first wins", honest
404/400 cases, undo conflict without clobber, project isolation +
symlink refusal, server/frontend wiring, .bak collision
and .db0 glob exception. Full suite: 636 → **643 green**
(1 env-gated skip), Node syntax checks (all `frontend/*.js` +
inline scripts) clean, release gate PASS.

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including override list/delete on real configs), Blocker 2
(DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5 (GitHub CI).
Small open: trash/originals folders grow without rotation
(by design: nothing deleted without Nils' decision); diff view
override vs. original still missing. Go/No-Go unchanged:
**GO for alpha prep, No-Go for tag/release.**

## Package W: LTX diff view + storage visibility (20.12.2026, night)

### Prioritization (honest)

Package V left exactly two small items open: the missing
diff view override vs. original and trash/originals folders growing without rotation.
Both are solvable without Nils' real
installation and were tackled here. The other open items still need Nils' machine (playtest, DLL,
CI) or a concept decision (rotation = deletion, which
remains Nils' decision; group hierarchy/multi-move,
zlib decoder, atlas/payload remainders). Deliberately untouched.

### Diff view override vs. original

- **Backend:** `ltx_override_diff` in `backend/export_bundle.py`
  + `GET /api/ltx_overrides/diff?path=<rel>`: unified diff
  (3 context lines, cp1251 like the editor load path) of the
  project override against the pre-edit snapshot from Package V,
  with exact `added_lines`/`removed_lines`, byte/line
  counters and `identical` flag.
- **Honest for legacy:** Overrides without snapshot (saved before Package V)
  return `diff_available: false` with reason
  instead of a diff against the mount cache — the cache may already contain
  the edit; a diff against it would lie about the
  change. Missing override → 404
  `LTX_OVERRIDE_NOT_FOUND`, missing/broken path → 400.
- **Caps instead of render bomb:** Display max. 2,000 diff lines
  (counts stay exact, truncation is reported);
  inputs over 50,000 lines or with NUL bytes (not plain-text LTX) are refused with reason instead of
  pathological comparison. Identical override honestly says
  “no differences" instead of an empty panel.
- **UI:** Diff button per override in the list (tooltip names
  missing snapshot case for legacy), diff panel under the
  editor in the LTX tab (tab layout unchanged), +/-/hunk coloring,
  lines rendered via `textContent` (file content is never parsed as
  HTML), race token against stale responses, panel closes
  on save/delete/undo instead of leaving a stale diff
  visible. Finding in our own visual check: the
  legacy reason ran as `pre` text horizontally out of the
  panel — prose now wraps, diff lines stay `pre`.

### Hardening: trash/originals growth visible

Rotation would mean deletion and remains Nils' decision — but
invisible growth was the real gap.
`GET /api/ltx_overrides` now returns `storage` (files/bytes
for trash and pre-edit snapshots, scan without following symlinks,
capped at 10,000 files and honestly marked as capped),
the override sidebar shows the line permanently including “nothing
is auto-deleted; no rotation yet".

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated studio
copy from `git archive HEAD` outside the repo, one real
test-data LTX (`environment/ambients/bunker_a1.ltx` from
`new-levels-053`) placed in the copy's mount cache (no
core mount), server only 127.0.0.1:8795, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-w/`.

- Empty state with storage line 0/0 (`01`), edit + real
  Save button → override listed, snapshots 1 file/74 bytes
  (`02`), real Diff button → panel “+4 / -1 line(s) vs.
  pre-edit original" with colored unified diff (`03`),
  legacy override (save without mount file, thus without snapshot)
  → “Diff unavailable" with honest reason instead of fake diff
  (`04`).
- API: diff 200 with exact counts, legacy 200
  `diff_available: false`, missing override honest 404,
  missing path parameter 400 (the only two responses
  ≥ 400, both intentional probes). 0 page errors. Honest:
  first QA run failed on first-launch setup wizard of the
  fresh archive copy (modal blocked Save button);
  second run closed it via real Close button. LTX list
  still empty (no core mount) — real base configs remain
  playtest.

### Tests

`tests/test_paket_w_ltx_diff.py` (10 tests): diff against
snapshot including counts, identical override, legacy without
fake diff, honest 404/400 cases, binary/huge input
refusal, display truncation with exact counts,
project isolation, storage counters + symlink refusal,
server/frontend wiring. Full suite: 643 → **653 green**
(1 env-gated skip), Node syntax checks (all `frontend/*.js` +
inline scripts) clean, release gate PASS (146 tracked
files). Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including diff view on real configs), Blocker 2 (DLL rebuild),
Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5 (GitHub CI). Small open:
trash/originals rotation remains Nils' decision (growth
is visible now, nothing is auto-deleted).
Go/No-Go unchanged: **GO for alpha prep, No-Go for
tag/release.** Next step: update final backup
(checklist below), then Nils' playtest per `docs/PLAYTEST.md`.

## Package X: Group multi-move + cache/guard gaps (20.12.2026, night)

### Prioritization (honest)

Candidates were group multi-move, dialog editor depth,
spawn catalog, cache invalidation and project lock. Review
first: cache registry (B17) and project generation guard
exist since Phase 1.6 — but with real remaining gaps (below).
Dialog depth and spawn catalog remain not honestly validatable without Nils' base configs
(0 campaigns/dialogs in test data)
and were deliberately untouched. Largest solvable feature:
multi-move — multi-select + Set Group existed since Package N,
move worked only one object at a time.

### Group multi-move (`group_move`)

- **Backend:** new placement op `group_move` (ids + dx/dy/dz in
  meters, cap ±10,000 m/axis, max. 1,000 IDs): atomic like
  `group_assign` — every ID is validated before mutation/undo
  (exists, same level, numeric position, no
  locked group), otherwise the whole move is refused without
  partial move. One undo step for all, zero delta is
  honest no-op without undo consumption (even when locked),
  LVID/GVID rebind per object outside the state lock with
  honest `ai_rebound` counter instead of silent assumption.
  Rotation/scale remain single-object (no pivot concept —
  labeled honestly, no group hierarchy).
- **UI:** ΔX/ΔY/ΔZ row + “Move Selected (N)" in the existing
  placement panel (tab layout unchanged), selection label and
  help text updated (“Set Group and Move Selected apply to
  all; rotate/delete need a single selection"). No
  optimistic local move: on refusal the
  viewport shows the unmoved truth. Finding in
  visual check: number inputs clipped values via the
  spinner — now text+`inputmode=decimal`, parsing stays
  strictly numeric.

### Cache invalidation: two registry gaps + blind index

- `config_index` and `spawn_data` were **not** in the
  central cache registry (B17): only hot-reload cleared the
  config index; a project switch to a project without
  `gamedata/` (same cache key) served the old index
  until restart. Both are now registered;
  level switch clears them (not level-scoped, otherwise
  config rescan/`all.spawn` reparse per level switch),
  project/path switch and hot-reload drop them.
- **Larger finding:** The config index did not read LTX editor overrides
  at all (only project/gamedata > loose > VFS; the
  mount cache is also not read by the index, contrary
  to what a server comment claimed). Reference validation
  thus judged the pre-edit state although the override
  wins in export. Now: overrides first (origin
  `project_override`, mirrors export priority), and
  LTX save/delete/restore clear the index. Honest limit:
  hand-edits in the override folder are invisible to the index until
  hot-reload/project switch (no file watcher).

### Project lock: guard gaps closed

The generation guard did not know two project-writing routes:
`/api/settings/import_mod` (imports into the active
project) and `/api/export_db0` (exports the active project).
A request composed before a project switch could have imported into
the new project or exported it. Both are now in the
guard (payloads without project/generation fields still pass,
backwards compatible). No new locking model —
the guard remains the concept, only complete.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
from `git archive HEAD` outside the repo, no mount
(level geom/texture 404 honest), server only 127.0.0.1:8794,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-x/`.

- 3 objects placed via API, reload, all 3 in the real
  list multi-selected (“Move Selected (3)", label honest,
  `01`), Δ (10, 1.5, -2) entered, real button click →
  positions exact (10/12/14, 1.5, -2), toast “Moved 3
  object(s) … AI ids rebound for 0" (no AI graph without mount,
  honest 0) (`02`).
- Group locked via API, move clicked again → 400,
  positions unchanged (`03`).
- LTX override saved via API → `GET /api/config_index`:
  `origins: {project_override: 1}`, source names the new
  priority. 0 page errors; responses ≥400 only the
  mount 404s + intentional lock 400. Honest: first
  QA run failed because the start tab was not Map
  (panel invisible) — second run with `switchTab('map')`.

### Tests

`tests/test_paket_x_multimove_cache_guard.py` (10 tests):
multi-move atomic + one undo + redo, zero-delta no-op,
10 refusal cases without mutation/undo (missing, wrong
level, empty/wrong type, NaN/Inf/bool, delta/ID cap),
lock refuses entirely, corrupt position refused,
AI rebind counted honestly (0 on error, 2 on success),
override shadows project in index, registry contains and
clears both caches, frontend/server wiring including guard.
Full suite: 653 → **663 green** (1 env-gated skip),
Node syntax checks clean. Ruff not installed here
(CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including multi-move + LTX override in config index), Blocker 2
(DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5
(GitHub CI). Still open, by design: group hierarchy/
rotation about pivot, dialog editor depth + spawn catalog
(need base configs), trash/originals rotation (Nils'
decision), global stores (migration). Go/No-Go
unchanged: **GO for alpha prep, No-Go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package Y: Group multi-delete/duplicate (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Dialog editor depth and spawn catalog remain not honestly validatable without base
configs, trash rotation is Nils'
delete decision, group hierarchy/pivot rotation is a
concept topic. Largest solvable gap after Package X (multi-move):
multi-select could group and move, but neither
delete nor duplicate — for promzone base construction that meant
still one-object-at-a-time work. Exactly that was closed.

### Multi-delete + multi-duplicate (`group_delete`/`group_duplicate`)

- **Backend:** two new placement ops, atomic like
  `group_move`: every ID validated before mutation/undo
  (exists, same level, no locked group; for
  duplicate additionally numeric position, Δ cap
  ±10,000 m/axis like multi-move, placed-objects cap for the
  whole copy instead of partial copy), otherwise the whole op
  is refused without partial change and without undo consumption. One undo step
  for all, redo restores end state. Shared
  validation helpers (`_placement_ids/_targets/_locked`)
  instead of a third copy of ID checks.
- **Copy identity:** fresh UUID id and unique
  name (`<name>_copy_<uid8>`), all other fields (group,
  rotation, scale, mesh, section) are copied — but
  **`story_id` is cleared on copies** and counted as
  `story_ids_cleared` and shown: it must stay unique,
  a copy with the same story ID would produce two objects with one identity in export.
  Originals unchanged.
- **UI:** “Duplicate Selected (N)" / “Delete Selected (N)"
  under the move-Δ row in the existing placement panel
  (tab layout unchanged). Duplicate uses the Δ fields as
  copy offset (0/0/0 = copy at same place); copies become
  the new selection so Move Selected can move them
  immediately. Delete asks first with names (max. 10 +
  remainder count) and undo hint. No optimistic local
  change: on refusal the list shows unchanged
  truth. Selection label/tooltips updated honestly
  (“Set Group, Move, Duplicate and Delete Selected apply to
  all; rotate/scale need a single selection").

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
from `git archive HEAD` outside the repo, no mount
(level geom/texture 404 honest), server only 127.0.0.1:8793,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-y/`.

- 3 objects placed via API (group “Base", one with
  `story_id`), reload, all 3 in the real list
  multi-selected (“Duplicate/Delete Selected (3)", label
  honest, `01`), ΔX=10 entered, real Duplicate button
  → 6 objects, copies exactly at x=10/12/14 with
  `_copy_` names, copy's `story_id` empty (original
  keeps it), copies are the selection, toast names
  cleared story ID (`02`).
- Real Delete button → confirmation dialog with the three
  copy names (wording in `qa-results.json`) → only the 3
  originals remain, selection empty (`03`). Group locked via API,
  delete clicked again → 400, all 3 objects
  unchanged (`04`).
- 0 page errors; responses ≥400 only mount 404s + intentional
  lock 400. Honest: first QA run failed
  on first-launch setup wizard that reappeared after reload
  and blocked the Duplicate button; second run
  closed it via real Close button.

### Tests

`tests/test_paket_y_multidelete_duplicate.py` (7 tests):
multi-delete atomic + one undo + redo, 9 delete and 9
duplicate refusal cases without mutation/undo (missing,
wrong level, empty/wrong type, ID cap, lock, corrupt
position, NaN/bool/Δ cap), duplicate offset + fresh
identity + `story_id` clearing + original unchanged,
null-offset copy, placed cap refuses whole copy,
frontend wiring. Full suite: 663 → **670 green**
(1 env-gated skip), Node syntax checks (all `frontend/*.js`)
clean. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including multi-delete/duplicate), Blocker 2 (DLL rebuild),
Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5 (GitHub CI). Still
open, by design: group hierarchy/pivot rotation,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration). Go/No-Go unchanged: **GO for
alpha prep, No-Go for tag/release.** Next step:
update final backup, then Nils' playtest per
`docs/PLAYTEST.md`.

## Package Z: Pivot rotation for multi-select + hardening remainders (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Dialog editor depth and spawn catalog remain not honestly validatable without base
configs, trash rotation is Nils'
delete decision, group hierarchy is a concept topic.
Largest solvable gap after Package Y (multi-delete/duplicate):
multi-select could group, move, copy and
delete, but could not rotate a built base (e.g. promzone station)
as a whole. Exactly that was closed.
Deliberately **not** built: multi-scale about pivot — `scale`
is not part of Lua spawn export; selection scaling would
promise an in-game effect that does not exist.
Scale remains single-object and is labeled accordingly.

### Pivot rotation (`group_rotate`)

- **Backend:** new placement op `group_rotate` (ids +
  `angle_deg`, cap ±3,600°, normalized to (−180, 180]):
  each object rotates about the selection center (mean
  X/Z of deduped selection, height unchanged), own
  yaw (`rot_y`) turns by the same angle and is normalized to
  (−180, 180]. Atomic like `group_move`: every ID
  validated before mutation/undo (exists, same
  level, numeric position **and** numeric yaw, no
  locked group), otherwise the whole rotation
  is refused without partial change and without undo consumption. One
  undo step for all, redo restores end state.
  Full turn or an angle that changes no rounded
  value is honest no-op without undo consumption
  (even when locked, like zero delta for `group_move`).
  LVID/GVID rebind only for objects whose position actually
  moved (single object rotates in place,
  no rebind call), outside state lock, with
  honest `ai_rebound` counter. Response names pivot and
  normalized angle.
- **Sign convention (verified, not guessed):** The
  viewport renders `rotation.y = rot_y` degrees at position
  `(x, y, z)` (Three.js), so for offset
  `dx' = dx·cos + dz·sin`, `dz' = −dx·sin + dz·cos`
  (+90°: `(dx, dz) → (dz, −dx)`). Export writes
  `yaw_rad = radians(rot_y)` — the same magnitude the
  viewport shows. Whether the engine interprets yaw sign the same
  is a longstanding question for all rotation in the
  studio and remains playtest matter (Blocker 1); Package Z
  introduces no new divergence between display and export.
- **UI:** “Rotate Δ°" row + “Rotate Selected (N)" between
  move-Δ and duplicate/delete rows in the existing
  placement panel (tab layout unchanged), default 45°.
  No optimistic local rotate: on refusal
  the viewport shows unrotated truth. Toast names
  angle, selection center and AI rebind count.

### Hardening remainders (small but real)

- **Stale honesty text:** Selection label,
  list tooltip, single-selection guard and handbook
  still claimed “rotate/delete need a single selection"
  or “multi-select applies to Set Group and Move Selected
  only" — wrong since Package Y. All text now names
  Set Group/Move/Rotate/Duplicate/Delete; only scale needs
  single selection.
- **Empty Δ field is not silent 0:** Move/duplicate
  parsed with `Number("") === 0`; an emptied field
  moved/copied by a never-typed delta. Now
  shared strict parser (`placedDeltaValues`), empty
  field = honest error toast; same behavior for
  rotation angle.
- **`group_move` uses shared validation helpers**
  (`_placement_ids/_targets/_locked` from Package Y) instead of a
  second copy of ID/lock checks that
  delete/duplicate/rotate could have drifted from.
  Messages and order (zero-delta no-op before lock)
  unchanged, Package X tests cover it.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
from `git archive HEAD` outside the repo, no mount
(level geom/texture 404 honest), server only 127.0.0.1:8792,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-z/`.

- 3 objects placed via API ((0,2,0) rot 0, (4,2,0) rot 10,
  (2,2,4) rot −20, group “Base"), reload, all 3 in the
  real list multi-selected (“Rotate Selected (3)",
  label honest including Rotate, `01`), angle 90 entered,
  real button click → positions exact (0.667, 3.333),
  (0.667, −0.667), (4.667, 1.333) about pivot (2, 1.333),
  yaws 90/100/70, height unchanged, toast names pivot and
  “AI ids rebound for 0" (no AI graph without mount, honest
  0) (`02`).
- Group locked via API, rotate clicked again → 400,
  positions/yaws unchanged (`03`). Angle field cleared,
  rotate clicked → honest toast “angle must be a number
  (degrees, empty is not 0)", no change (`04`).
- 0 page errors; responses ≥400 only mount 404s + intentional
  lock 400.

### Tests

`tests/test_paket_z_pivot_rotate.py` (8 tests): 90° rotation
about center including ID dedupe (no double pivot
weight), yaw normalization, one undo + redo; centroid-
 and distance preservation at 37°; angle normalization
(270°→−90°, ±180° half-turn) + single object in place;
full turn/tiny angle as no-op without undo
(even when locked); 12 refusal cases without mutation/undo
(missing, wrong level, empty/wrong type, ID cap, lock,
NaN/Inf/bool/angle cap); corrupt position/yaw refused;
AI rebind counted honestly (2 on success, 0 on error, no
call for single object); frontend/handbook wiring including
absence of stale text. Full suite: 670 →
**678 green** (1 env-gated skip), Node syntax checks (all
`frontend/*.js`) clean. Ruff not installed here
(CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including pivot rotation and yaw sign question in the
engine), Blocker 2 (DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending),
Blocker 5 (GitHub CI). Still open, by design:
group hierarchy, multi-scale (only sensible when
`scale` enters export), dialog editor depth +
spawn catalog (need base configs), trash/originals
rotation (Nils' decision), global stores (migration).
Go/No-Go unchanged: **GO for alpha prep, No-Go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AA: Scale honesty instead of fake export + hardening (20.12.2026, night)

### Review: can `scale` honestly land in export/Lua? No.

Verified, not guessed:

- The engine spawn record carries only position + angle
  (`backend/spawn_parser.py`: `position`, `angle`, LVID/GVID,
  section/name — no scale field in `all.spawn`/`level.spawn`).
- The Lua spawn pattern is complete
  `alife_create(section, pos, lvid, gvid)` + `se_obj.angle`
  (placed objects and spawn overrides). No scale parameter
  or setter exists therein.
- In addon test data (`~/workspace/testdata/new-levels-053/`,
  read only, nothing committed: 167 LTX, 6 scripts) and in the
  whole repo: **0 hits** for `set_scale`, `visual_scale`
  or `scale_factor`. There is no proven engine pattern
  an export could honestly build on.
- An invented Lua field `scale = …` in the spawn table would be
  fake (the engine never reads it), a scaled OGF clone
  procedure would be its own unvalidated large project.
  **Decision: no scale export, no multi-scale.** Scale
  remains single-object editor factor — but silent loss
  is closed (below).

### Silent loss closed

Before: scale was persisted, shown in viewport and changed via
rotate/scale button/gizmo, but dropped in export
without comment — and `lua_gen` warnings were not adopted in the
export gate at all. Now:

- **Lua generation** (`project_service.generate_lua_spawn_script`):
  every object with `scale != 1` (including invalid legacy scale
  like `"huge"`/bool/NaN) is named in `warnings`
  (max. 10 + remainder count), returned structurally as `scale_not_exported_count`/
  `scale_not_exported` (cap 50) and written as `-- WARNING:` comment in the script header.
  The spawn table still contains **no** scale field.
  `simulate_lua_spawn_script` passes warnings through (also on
  lupa-missing path).
- **Export gate** (`export_project_to_db0`): `lua_gen` warnings
  now land in gate warnings, scale as
  `PLACED_SCALE_NOT_EXPORTABLE`, rest as `PLACED_LUA_WARNING`.
  Export remains possible (warning, not blocker), but reports
  honestly that scaled objects spawn in-game at scale 1.
- **UI warning:** yellow warning box in placement panel with exact
  count (“Warning: N placed object(s) here have editor scale
  != 1 … they spawn at scale 1 in-game (export warns too)"),
  updated on every list render; selection label,
  rotate/scale button tooltip, scale gizmo tooltip, handbook
  and toast after rotate/scale (“Scale is now X (editor-only
  …)") say the same. Lua placer simulation and
  “Generate Lua" show backend warnings in badge/toast.
- **Scale bounds:** `place`/`update`/`rotate_scale` refuse
  scale outside 0.05–20 before mutation/undo (0/negative/huge
  was previously silently persisted and made objects invisible
  or viewport-breaking). Rotation does not apply half-way when
  scale is refused. Legacy scale outside
  bounds in old states stays readable and is named by the
  export warning instead of discarded.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
from `git archive HEAD` outside the repo, no mount
(level geom/texture 404 honest), server only 127.0.0.1:8791,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-aa/`.
Honest: first QA run failed on session token (401 on
API calls without cookie); second run via browser fetch.

- 2 objects placed via API (`paket_aa_big` scale 2,
  `paket_aa_normal` scale 1), place with scale 0 → 400 with
  honest message, Lua generation →
  `scale_not_exported_count: 1`, warning names `paket_aa_big
  (scale 2.0)`, HEADER-WARNING in script, no `scale =` in
  spawn table.
- Reload, Map tab: yellow warning box visible with exact count
  (`01`), scaled object selected in real list,
  real rotate/scale click → scale 2.3, rot 45°, toast
  “Scale is now 2.3 (editor-only … spawns at scale 1
  in-game)", warning box remains (`02`).
- 0 page errors; responses ≥400 only mount 404s + intentional
  scale 400.

### Tests

`tests/test_paket_aa_scale_honesty.py` (7 tests): bounds on
place (0/negative/0.01/20.5/1000 refused without undo,
0.05/1/1.15/20 ok), update atomic (refused scale does not rotate
half-way, one undo restores scale), Lua names
scaled + invalid objects and does not invent scale field,
scale 1 stays silent, .db0 export (subprocess, isolated
root) carries `PLACED_SCALE_NOT_EXPORTABLE` with names,
frontend/handbook wiring including absence of
`group_scale` op. Full suite: 678 → **685 green**
(1 env-gated skip), Node syntax checks (all `frontend/*.js`)
clean. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including scale warning: export scaled object and verify
in-game scale 1 + export warning), Blocker 2
(DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5
(GitHub CI). Scale export/multi-scale remain deliberately
unbuilt until a proven engine pattern exists (e.g.
from Nils' base configs/scripts) — then it would be its own
package with in-game validation. Still open, by design:
group hierarchy, dialog editor depth + spawn catalog
(need base configs), trash/originals rotation (Nils'
decision), global stores (migration). Go/No-Go
unchanged: **GO for alpha prep, No-Go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AB: Real AI node snap instead of 0.7 m grid fake (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy is a concept topic, dialog editor depth +
spawn catalog need base configs, trash rotation is Nils'
delete decision, global stores a migration. Largest
solvable honesty finding from the audit usability table
(P1 “real AI snap"): The “Vertex/AI-Snap" checkbox promised
“snaps to the nearest AI NavMesh node or CFORM vertex while
dragging", but only rounded X/Z to a 0.7 m grid — for
placed objects and spawns even with two different
formulas (`round(sx*0.7)/0.7` vs. `round(sx/0.7)*0.7`), entirely
without AI data. The nearest-node API already existed and
returns `node_pos`/`distance`/`level_vertex_id`.

### Implemented

- **Real AI node snap:** Checkbox is now “AI-Node Snap
  (G)". With **Ground (G)** the selection (placed
  object or level spawn) moves exactly onto the nearest real
  `level.ai` node (X/Z = `node_pos`, height = ground raycast,
  without ground hit honestly navmesh height with note in
  toast). The AI node beats the grid (grid rounding would push the
  object off the node again). Toast names node ID and
  distance. During gizmo drag the checkbox still only snaps
  height to ground — as stated now in tooltip
  and handbook, instead of promising “while dragging".
- **Honest refusals instead of fake:** no mounted
  `level.ai` (404), nearest node > 10 m away (off-
  navmesh, snap would be a teleport), broken API response or
  selection/level change during fetch → error toast,
  **nothing moves** (fetch runs before every mutation).
  Static visuals: notice “applies to placed
  objects/spawns, not static visuals — ground snap only"
  instead of silent grid under AI label. No ground hit without
  AI snap is now also an honest toast instead of
  silent no-op.
- **Backend findings when wiring:** The Python fallback
  scanner in `ai_graph.find_nearest_ai_node` (machines without
  native lib) read `rec_size`-25 records (`level.ai` v13)
  wrongly: XZ truncated to 3 bytes, Y one byte too early —
  wrong nodes/heights. Now same layout as C scanner
  and point cloud. Also missing in fallback:
  `game_vertex_id`, which the native path provides; placement
  rebinds silently kept a stale GVID there. No readable
  record yields an error instead of invented node 0.
- **QA finding:** After snap the list label still showed
  old coordinates; the list is now re-rendered.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
outside the repo with synthetic `level.ai` (v13, 2
nodes) as mount substitute — **no** real game data, no
testdata commit. Server only 127.0.0.1:8790, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ab/`.
Honest: two QA attempts failed on QA errors (Map tab
not active, wrong placement endpoint in QA), third
run clean.

- Object placed via API at (2.2, 5, 2.8), selected in real
  list, “AI-Node Snap (G)" checked (`01`), real
  Ground (G) click → object exactly on node 0 at (2, 3.098, 3),
  LVID 0, toast “Snapped … onto AI node 0 (0.28m away)",
  list label shows new coordinates (`02`).
- Object moved via API to (100, 5, 100) (off-navmesh),
  reload, selected, Ground (G) → red toast “nearest AI
  node is 130.1m away (limit 10m) -- selection is off the
  navmesh, nothing moved", position unchanged (`03`).
- 0 page errors; responses ≥400 only honest
  texture 404s without mount (terrain splat/atlas).

### Tests

`tests/test_paket_ab_ai_snap.py` (8 tests): synthetic
`level.ai` v13/rec25 (node position + Y, old fallback
would have delivered Y=0) and rec23, GVID in fallback like native,
missing `level.ai` = error instead of node 0, native vs.
Python agreement (ID/position/distance) for both
record sizes, frontend wiring including absence of
0.7 m formulas and old label, handbook entry.
Full suite: 685 → **693 green** (1 env-gated skip),
Node syntax checks (all `frontend/*.js` + inline script)
clean. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including AI node snap on a real level: node distance/toast
plausible, NPC spawns cleanly on node), Blocker 2
(DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), hover highlight and align/distribute for
multi-select (next solvable editor candidates). Go/No-Go
unchanged: **GO for alpha prep, No-Go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AC: Align/distribute + hover highlight + hardening (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy is a concept topic, dialog editor depth +
spawn catalog need base configs, trash rotation is Nils'
delete decision, global stores a migration. Largest
solvable editor candidates from Package AB: align/distribute for
multi-select and hover highlight. Both built, plus two
hardening findings from the same area (below).

### Implemented

- **Align/distribute (backend `group_align`/`group_distribute`,
  atomic like move/rotate):** Align (≥ 2 objects) sets the
  axis coordinate (X/Y/Z) of all selected to minimum,
  mean or maximum of the selection; distribute (≥ 3) spaces evenly
  between current extremes (endpoints
  stay, order along axis preserved, ties per ID
  deterministic). Honest: alignment uses **object origin**,
  not mesh edge — the backend has
  no mesh bounding boxes, so the UI does not promise
  edge alignment (“object origin" in tooltip/toast/
  handbook). All IDs validated before mutation/undo
  (exists, same level, numeric position, not in
  locked group); one undo step; already
  aligned/even or span 0 is honest
  no-op without undo consumption (even when locked, like rotate's full
  turn); `changed_count` counts only actually moved;
  AI IDs rebound only for moved objects and counted
  honestly. Too few objects, wrong axis/mode, missing/
  foreign/locked objects and corrupt positions refuse
  entirely, without mutation.
- **UI:** Axis (X/Y/Z) and mode (Min/Centre/Max)
  plus “Align Selected (N)"/“Distribute Selected (N)" in the
  placement panel, honest toasts (“Aligned 4 of 4 object(s)
  to X=5 (mean, object origin)", “step 3.333m, endpoints
  stayed", no-op and minimum-count messages), selection label,
  list tooltip and handbook updated. No optimistic
  local move: on refusal the viewport shows
  unmoved truth.
- **Hover highlight:** `onMapPointerMove` raycast placed
  objects all along, but only handled spawn/patrol hits —
  placed objects had neither tooltip nor cursor nor
  highlight and covered the spawn behind (only `hits[0]`
  was checked). Now the first resolvable hit
  wins (nearest first); placed objects and spawns show
  tooltip (name/section/group/position or selection status)
  plus amber hover ring (separate from green
  selection ring, no pick IDs, cannot select itself);
  patrol lines are now really in the
  raycast targets (their tooltip was dead code). Hover is
  cleared centrally (`clearStudioHover`): no hit,
  pointer leave, place/quest pick mode and gizmo drag (there
  the ring would chase the dragged object).
  `window.studioHover` makes state inspectable.
- **Hardening findings:** (1) Non-primary multi-selected looked
  unselected in 3D (only primary green) — now purple
  rings/cages, primary stays green with gizmo. (2) `F` (focus)
  destroyed multi-selection (reset to `[primary]`) and
  flew only to primary — now selection stays
  and camera frames the whole selection (distance grows with
  span, capped).

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
from `git archive HEAD` outside the repo, no mount
(level geom/texture 404 honest), server only 127.0.0.1:8792,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ac/`.
Honest: first QA run failed on `networkidle` (polling
never reaches it), second run clean; console shows
a pre-existing `QA_AUTO_ERROR` from the `qa_auto` path
(`studio_pro_tabs.js`), 0 page errors.

- 4 objects placed via API (X 0/1/9/10), real
  multi-selection in list, label + buttons show
  “Align/Distribute Selected (4)", purple + green rings
  (`01`). Real Align click (X, Centre) → all X=5, undo
  restores 0/1/9/10 (`02`). Real Distribute click
  → 0 / 3.333 / 6.667 / 10, toast “Distributed 2 of 4 …
  step 3.333m, endpoints stayed" (`03`).
- Mouse on projected position of `paket_ac_b`: tooltip
  “paket_ac_b / Section: quest_case_01 / Pos: 3.333, 2, 0 /
  In multi-selection", amber ring visible,
  `studioHover = {kind: "placed", id: …}` (`04`); mouse away →
  hover `null`.
- Responses ≥400 only mount/QA 404s without game data.

### Tests

`tests/test_paket_ac_align_distribute_hover.py` (11 tests):
align mean including ID dedupe (no double mean weight),
one undo + redo, other axes untouched; min/max/Y axis
with honest `changed_count`/`moved_ids`; no-op even when
locked; 11 refusal cases without mutation/undo (too
few, missing, wrong level, lock, dedupe < 2, ID cap,
wrong/missing axis, wrong mode); corrupt position;
distribute evenly with endpoints/order, Z axis +
ties, no-ops (span 0, already even) and
refusals; AI rebind only for moved (1 of 3) and 0
on no-op; frontend/handbook wiring including hover and
F `keepMulti`. Full suite: 693 → **704 green**
(1 env-gated skip), Node syntax checks (all `frontend/*.js` +
inline scripts) clean. Ruff not installed here
(CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including align/distribute on a real base, hover ring/
tooltip and F framing of multi-selection), Blocker 2
(DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh-edge align (would need
bounding boxes in backend). Go/No-Go unchanged: **GO for
alpha prep, No-Go for tag/release.** Next
step: update final backup, then Nils' playtest
per `docs/PLAYTEST.md`.

## Package AD: Array placement + duplicate AI rebind + honest truncation + dynamic near plane (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy is a concept topic, dialog editor depth +
spawn catalog need base configs, trash rotation is Nils'
delete decision, global stores a migration,
mesh-edge align would need bounding boxes in backend.
Largest solvable editor candidate from the audit usability
table (“placement: no array/copy-paste"): array
placement for rows (fence posts, lamps, crates) instead of
N duplicate+move rounds. While wiring a real bug
surfaced (duplicate AI IDs, below); plus two silent
truncations and the fixed 1 m near plane from the same
table (“near plane 1 m clips close inspection").

### Implemented

- **Array (backend `group_array`, atomic like move/rotate/
  align):** N additional copies (1–100) per selected
  object, each one move-Δ step further; copies keep
  group/rotation/scale, fresh IDs/names (`_array<i>_`),
  `story_id` cleared and counted, copies become the
  selection, one undo step. All IDs/positions/lock/
  count/step validated before mutation/undo;
  count must be a real integer (no `"3"`, no
  2.5, no bool), step 0/0/0 refused (copies
  would stack on originals), total span per
  axis ≤ 10,000 m (typo protection like `group_move`),
  placed-object limit refuses the whole array.
- **Duplicate bug fixed:** Duplicate copies inherited LVID/GVID
  of the source, even at 50 m offset — Lua export
  (`alife_create(section, pos, lvid, gvid)`) spawned them with
  AI IDs of the source position. Duplicate and array now rebind
  AI IDs per copy at its position
  (`_rebind_placed_ai`, callback never under state lock)
  and report `ai_rebound` honestly in API, toast and log;
  without `level.ai` inherited IDs remain and the count
  says 0 instead of claiming success.
- **UI:** “Array copies" field + “Array Selected (N)" in the
  placement panel (step = move-Δ fields), honest
  toasts/refusals (empty fields are not silent 0),
  selection label, list tooltip and handbook updated.
  No optimistic local copy.
- **Honest truncation:** The spawn list silently rendered
  only the first 350 entries (promzone: 975 spawns, list
  ended without comment at 350) and patrols silently only
  400 lines. Now footnote “Showing first 350 of N spawns
  — filter … all spawns are in the 3D view", honest
  empty state (“No spawns match") and meta line
  “Patrols shown 400/N" when capped.
- **Dynamic near plane:** fixed 1 m near plane clipped
  close inspection; fixed 0.05 m would z-fight over a whole level.
  Near now follows orbit distance
  (`clamp(dist/200, 0.05, 1.0)`, update only when >20%
  deviation): overview ~1 m as before, close 0.05 m.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files outside the repo, no mount
(level geom/texture 404 honest), server only 127.0.0.1:8793,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ad/`.
Honest: first QA run failed on first-launch setup
modal (blocked fields) and wrong tab click;
second run clean, third only for an honest
truncation screenshot.

- 2 objects placed via API (`paket_ad_post` x=0,
  `paket_ad_lamp` x=10, group “Package AD", with story_id),
  real multi-selection, label + “Array Selected (2)"
  (`01`). Step Δ=(2,0,1), Copies=3, real Array click →
  6 copies exactly at x/z 2/1, 4/2, 6/3 and 12/1, 14/2,
  16/3, story_ids cleared (6), copies selected, toast +
  log name `ai_rebound 0` honestly (no mount) (`02`).
- Step set to 0/0/0, real click → red refusal
  “copies would stack on the originals", object count stays
  8 (`03`).
- Spawn list with 400 synthetic entries: 350 items +
  footnote “Showing first 350 of 400 spawns" visible
  (`04`, DOM + screenshot).
- Near plane measured: overview 1.0 → camera 3 m before
  target 0.05 → overview again 1.0.
- 0 page errors; responses ≥400 only mount 404s without
  game data (geom/CFORM/AI/terrain splat).

### Tests

`tests/test_paket_ad_array_honesty.py` (7 tests): array
2 sources × 3 steps (positions, group/rotation
preserved, story_id cleared+counted, one undo/redo),
AI rebind per copy + honest 0 on callback error,
duplicate rebind regression (50 m copy gets fresh
LVID/GVID instead of inherited), 13 refusal cases without
mutation/undo (count 0/101/2.5/"3"/bool/missing, null
step, span, lock, missing, wrong level), placed
limit + corrupt position, frontend/handbook wiring including
truncation and near-plane tokens. Full suite:
704 → **711 green** (1 env-gated skip), Node syntax checks
(all `frontend/*.js` + inline scripts) clean. Ruff here
not installed (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including array row on a real base, duplicate/array
AI rebind with mounted `level.ai`, spawn list footnote
on promzone with 975 spawns, close inspection without clipping/
z-fighting), Blocker 2 (DLL rebuild), Blocker 3
(v0.2.0-alpha version bump, pending), Blocker 5 (GitHub CI). Still open,
by design: group hierarchy, dialog editor depth +
spawn catalog (need base configs), trash/originals
rotation (Nils' decision), global stores (migration),
mesh-edge align (would need bounding boxes in backend),
drag from list / copy-paste across levels (array covers
the row case; cross-level paste would be its own
concept with GVID/LVID question). Go/No-Go unchanged:
**GO for alpha prep, No-Go for tag/release.**
Next step: update final backup, then
Nils' playtest per `docs/PLAYTEST.md`.

## Package AE: Copy/paste (including cross-level) + Select All + last silent truncations (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy is a concept topic, dialog editor depth +
spawn catalog need base configs, trash rotation is Nils'
delete decision, global stores a migration,
mesh-edge align would need bounding boxes in backend.
Largest solvable editor candidate: the second half of the
audit usability line “placement: no array/copy-paste" —
Package AD closed array, copy/paste remained open, including the
explicitly open GVID/LVID question for cross-level
paste. That is answered honestly here
instead of worked around. Plus Select All (completely missing)
and the last silent truncations from the same area.

### Implemented

- **Copy/paste (backend `group_paste`, atomic like move/rotate/
  align/array):** The frontend holds a clipboard snapshot
  of the selection (`window.studioPlacedClipboard`), surviving
  level switch; paste inserts it into the current level,
  offset = move-Δ fields. Every clipboard row is strictly validated before
  mutation/undo (section not empty,
  string caps, positions/yaw/scale real finite numbers —
  no `"1"`, no bool, no NaN/Inf; scale bounds
  0.05–20; max. 1,000 objects; offset ±10,000 m;
  placed limit and locked target group refuse the whole
  paste). Fresh IDs/names (`_paste_…`), group/rotation/
  scale/mesh/category kept, one undo step, pasted
  objects become the selection.
- **GVID/LVID solved honestly:** Clipboard AI IDs are
  **never read** (they belong to source position/
  source level). Pasted objects start at LVID/GVID 0
  and are rebound at paste position
  (`_rebind_placed_ai`, callback never under state lock);
  `ai_ids_missing` reports exactly how many stayed without fresh IDs
  (no `level.ai` mounted) — API, toast (warning
  instead of success green) and log say that, instead of claiming export IDs
  that do not exist. `story_id` is never
  pasted, only cleared and counted. `cross_level`/
  `source_level` make level switch visible in toast.
- **UI:** “Copy Selected (N)"/“Paste (N)"/“Select All" in the
  placement panel (tab layout unchanged), Ctrl+C/Ctrl+V/
  Ctrl+A on Map tab (text fields keep native
  copy/paste, a real text selection keeps native
  Ctrl+C; Ctrl+V only when clipboard filled).
  Selection label, list tooltip, single-selection guard,
  shortcut line and handbook updated. No
  optimistic local paste.
- **Select All:** selects objects the search/
  group filter shows on the level, and toast names
  filtered vs. total (“Selected 2 of 5 … filter active")
  instead of selling a filtered selection as the whole level;
  honest empty state.
- **Last silent truncations:** Particle list silently rendered
  only 300, SDK 0.7 list silently only 250 entries —
  now footnote with exact numbers plus honest
  empty state. Worse: graph validation silently sent
  only the first 2,000 spawns to the backend; a
  reference to spawn 2,001+ looked unresolved; now all
  spawns on the level go (name/section/story-id only).

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
from `git archive HEAD` outside the repo, no mount,
server only 127.0.0.1:8794, then stopped. Screenshots +
`qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ae/`.

- 2 objects placed via API (`paket_ae_a` with story_id,
  `paket_ae_b`, group “Package AE"), real Select All click
  → both selected, label names Copy, “Copy Selected (2)"
  (`01`). Real Copy click → clipboard 2 objects,
  “Paste (2)". Move Δ = 3/0/4, real Paste click → copies
  exactly at (3,2,4) and (9,2,4), story_id cleared,
  LVID/GVID 0/0, copies selected, toast honest “AI ids
  rebound for 0, 2 without fresh AI ids (no level.ai
  mounted …); story_id cleared on 1" (`02`). Ctrl+V via
  keyboard → 6 objects (`03`).
- 0 page errors, 0 responses ≥ 400 (no level loaded,
  so no mount 404s in this run).

### Tests

`tests/test_paket_ae_copy_paste.py` (8 tests): paste with
offset/fresh IDs/story_id clearing/AI-honest-0, one undo
+ redo; cross-level paste rebinds AI IDs and ignores
clipboard IDs (111/222 → 777/888 from callback);
locked target group refuses entirely without mutation/undo;
16 refusal cases (empty/no list/cap/empty section+type/
name/group cap/string/bool/NaN/Inf position/
scale bounds/string yaw/missing X) plus offset and
source-level errors, all without mutation/undo; placed limit;
defaults for optional fields; frontend/handbook wiring
including absence of 2,000 slice and new
truncation footnotes. Full suite: 711 → **719 green**
(1 env-gated skip), Node syntax checks (all `frontend/*.js`)
clean. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including copy/paste of a base into another level with
mounted `level.ai`: toast must report full AI rebind count
and objects must spawn in-game at paste location),
Blocker 2 (DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need
base configs), trash/originals rotation (Nils'
decision), global stores (migration), mesh-edge align
(would need bounding boxes in backend), drag from list
(copy/paste covers transfer; drag would be pure
UX variant), clipboard persistence over
browser restart (deliberately in-memory; persistent
clipboard would need its own concept with
project/level binding). Go/No-Go unchanged: **GO for
alpha prep, No-Go for tag/release.** Next
step: update final backup, then Nils'
playtest per `docs/PLAYTEST.md`.

## Package AF: History panel with jump + Eden RMB-WASD fly (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy is a concept topic, dialog editor depth +
spawn catalog need base configs, trash rotation is Nils'
delete decision, global stores a migration,
mesh-edge align would need bounding boxes in backend. The
largest solvable items from the audit usability table were
two P1 lines: “no history panel" (history existed
since Phase 1.6, but was invisible — you had to blind Ctrl+Z
press) and “no WASD fly" (only arrow keys; audit explicitly demanded
“WASD fly with RMB hold like Eden").

### Implemented

- **History panel** (right inspector on Map tab, collapsible,
  tab layout unchanged): lists the one history with kind
  (placed/spawn/graph/visual) + label, undo newest first,
  redo next first, summary names counts + next undo.
  Click on an entry jumps there (undo/redo all
  steps through that entry inclusive). Rendering only
  via `textContent` (labels contain user object names, no
  `innerHTML` in history module), max. 30 lines per direction
  with honest footnote (“Ctrl+Z/Y reaches all of them"),
  honest empty state, buttons disabled during running undo.
- **Jump in history core** (`jump(direction, steps)` in
  `studio_history.js`, DOM-free and really tested under Node):
  steps run strictly sequentially over the same
  `applyDirection` path as Ctrl+Z/Y (same order,
  busy guard, per-entry refusal). First refusal
  stops the jump — later entries are not skipped —
  and toast/result honestly name `applied/requested` instead of
  fake success. Wrong direction/step count (0, negative, 1.5,
  string) rejected without mutation.
- **Eden RMB fly:** Right mouse button held on Map canvas
  = mouse look (yaw/pitch, pitch clamped ±89°, no
  camera flip), WASD flies, Q/E down/up, Shift fast
  (same speeds as arrow keys). Only while held: without RMB
  W/E/S/Q keep gizmo/director
  meaning. Release or window blur clears fly keys
  (no drift from stuck key), context menu suppressed,
  play mode untouched. Honest tradeoff: RMB is now fly
  instead of OrbitControls pan; pan remains via Ctrl/Cmd+LMB drag —
  HUD, handbook and shortcut window say so explicitly
  (previously said “right-click pan").

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
from `git archive HEAD` outside the repo, no mount
(level 404 honest), server only 127.0.0.1:8795, then
stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-af/`.
Honest: two QA runs failed on test errors (wrong
start tab or first-launch settings modal blocked
click), third run clean.

- 3 objects placed via real UI function, history panel
  shows “3 undo / 0 redo" + 3 `placed` lines newest first
  (`01`). Real click on oldest line → jump undo
  3 steps, 0 objects, toast “Undo: 3 steps", panel shows
  0/3 with redo lines in next-first order (`02`).
  Click on last redo line → jump redo 3 steps,
  3 objects back, toast “Redo: 3 steps" (`03`).
- RMB held on canvas (`studioRmbFlyActive() === true`),
  mouse moved + W held 0.9 s → camera moved exactly 28.8 m
  (position + target measured), after release `false` (`04`).
  Then E → gizmo “rotate", W without RMB → gizmo “translate" and
  camera moved 0.0 m (W is not fly without hold).
- 0 page errors; responses ≥400 only the 4 mount 404s without
  game data (CFORM/geom/AI/terrain splat).

### Tests

`tests/history_node_test.js` extended by 3 real Node checks
(jump undo/redo in order including label/counts; jump stops
at first refusal, skips nothing, reports partial
1/3; wrong direction/step counts without mutation, jump past
stack end honestly partial). New
`tests/test_paket_af_history_fly.py` (10 tests): panel element,
textContent-only rendering, honest cap footnote, jump toast,
RMB=fly instead of pan + pan on Ctrl+LMB, WASD only while held,
release/blur clears keys, pitch clamp/context menu,
HUD/handbook honesty. Full suite: 719 → **729 green**
(1 env-gated skip), Node syntax checks (all `frontend/*.js`)
clean. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including history panel jump on a real base and
RMB-WASD fly feel: look sensitivity 0.0035 rad/px and
pan change to Ctrl+LMB are Nils' acceptance), Blocker 2
(DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh-edge align (would need
bounding boxes in backend), drag from list,
clipboard persistence, plain texture mode for all classes,
history persistence over browser restart (panel shows
in-memory history; placed objects still seeded from
backend after reload as before). Go/No-Go unchanged:
**GO for alpha prep, No-Go for tag/release.**
Next step: update final backup, then Nils'
playtest per `docs/PLAYTEST.md`.

## Package AG: Plain texture mode + gizmo world/local + clipboard persistence (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh-edge align
would need bounding boxes in backend, history persistence its own
restore concept, drag from list a larger
interaction overhaul. The largest solvable remainders here were:
(1) P1 “real texture modes (plain/texture/wireframe for all
classes)" — wireframe existed, plain was completely missing;
(2) audit table “no local/world toggle" on gizmo;
(3) open AF item “clipboard persistence" (clipboard died
on browser restart).

### Implemented

- **Plain mode** (layers menu, “Plain (no textures)"):
  hides textures on level geometry (CFORM classes including
  atlas pages and terrain splat), spawn OGFs and placed
  objects. Per material `map`/`color`/`vertexColors`
  are stashed and restored exactly when turned off
  (WeakMap, no leak across level switch). White-tinted
  texture materials fall back to fallback gray `0xb8c2cc`
  instead of blowing out, other tints stay; terrain
  shows vertex colors again in plain. Materials without
  map (markers, rings, cages, fallbacks) are never touched —
  selection colors cannot be accidentally flattened;
  tooltip/handbook name this limit (ghost stays
  textured). Late-arriving materials (atlas pages,
  splat, spawn/placed OGFs) run through
  `toggleMapLayers()` again and join current mode instead of
  popping in textured — also fixes late-loaded placed OGFs ignoring wireframe.
- **Gizmo world/local** (toolbar select): world = map axes,
  local = axes of selected (rotated) object, via
  `TransformControls.setSpace`. Choice remembered in browser
  (`localStorage`), corrupt values honestly fall back to world.
  Scale stays always local in TransformControls —
  select tooltip and handbook say so, instead of promising local for scale.
- **Clipboard persistence:** Copy also saves placed clipboard
  to `localStorage` (this browser only, nothing
  leaves the machine), `story_id` is never persisted.
  Restore only after passing validation with same
  caps as backend (≤1000 objects, string caps, finite
  numbers, scale 0.05–20, section not empty) — corrupt/
  oversized ignored, never half restored. Storage
  blocked/full: copy still works for session, toast
  says honestly it was not persisted.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of working tree outside the repo, no mount (level 404
honest), server only 127.0.0.1:8796, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ag/`.
Honest: first QA run failed on start tab (handbook instead of
Map, like AF), second run clean. Without mount there is no
real level texture, so a synthetic textured
box was hung as CFORM mesh — what is verified is the real
material stash/restore path in the page, not optics on
real atlas textures (that remains Nils' playtest).

- Textured box (`01`) → plain via real checkbox on: box
  gray, `map === null`, color `b8c2cc` (`02`) → plain off:
  exact same texture back (`map === tex`), color white
  again (`03`).
- Gizmo select to Local: `transformControl.space === 'local'`,
  stored in `localStorage` (`04`).
- 2 objects placed, Select All + Copy (427 byte storage,
  no `story_id` therein), page reloaded: clipboard
  restored (2 objects, source `l01_escape`), gizmo still
  Local (select + control), Paste with Δ10/0/0 → 4 objects,
  toast honest “AI ids rebound for 0, 2 without fresh AI ids
  (no level.ai mounted …)" (`05`).
- 0 page errors; responses ≥400 only mount 404s without
  game data (CFORM/geom/AI/terrain splat, 2× each due to reload).

### Tests

New `tests/test_paket_ag_plain_gizmo_clipboard.py` (7 tests):
the three logic cores are extracted from shipped frontend
files and run under Node (plain
stash/restore including tint/marker protection and idempotence;
gizmo local/world/corrupt value; clipboard restore valid
including `story_id` drop plus 10 corrupt/oversized cases, all
returning `null`), plus wiring/handbook pins.
`test_wireframe_state_reapplied_after_atlas` now checks the
whole `toggleMapLayers` function instead of a 1200-character
window (function grew due to plain).
Full suite: 729 → **736 green** (1 env-gated skip),
Node syntax checks of all `frontend/*.js` clean. Ruff here
not installed (CI checks).
Honest environment finding: first suite run had 1 error
(`No space left on device` in streaming pack test), because
512 MB `/tmp` tmpfs was full of old package scratch copies
(3.1 MB free). Nothing foreign deleted; suite rerun with
`TMPDIR` in workspace → green. Old
`/tmp/paket-*` scratch copies can be cleaned when convenient
(decision/action outside this package).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including plain mode on real atlas/splat texture, gizmo local
feel on rotated objects and clipboard after real
browser restart), Blocker 2 (DLL rebuild), Blocker 3
(v0.2.0-alpha version bump, pending), Blocker 5 (GitHub CI). Still open, by design:
group hierarchy, dialog editor depth + spawn catalog
(need base configs), trash/originals rotation (Nils'
decision), global stores (migration), mesh-edge align
(bounding boxes in backend), drag from list,
history persistence over browser restart (its own
restore concept). Go/No-Go unchanged: **GO for
alpha prep, No-Go for tag/release.** Next step:
update final backup, then Nils' playtest per
`docs/PLAYTEST.md`.

## Package AH: Per-object hide/solo + cancel level load + cloner panel (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh-edge align
would need bounding boxes in backend, history persistence its own
restore concept, drag from list a larger
interaction overhaul. The largest solvable remainders here were two
P1 lines from the audit tables plus one P2 line:
(1) “load pipeline with progress/cancel" — progress exists
since Package P, cancel was completely missing (a cold-start load
ran to end or error no matter what you did);
(2) “quest item flow without prompts" — the cloner was three
stacked `window.prompt()` dialogs without preview of what
would be written; (3) layer line “no per-object hide/solo" —
hide worked only per group.

### Implemented

- **Per-object hide/solo/show-all** (backend op
  `object_visibility`, modes hide/show/solo/show_all, atomic like
  other group ops): `hidden=true` on the object
  (missing = visible), persisted in autosave, one
  undo step restores visibility for the whole level.
  Editor-only like group hide: hidden objects stay
  in the list (suffix `[hidden]`, exact counter line
  in panel) and in every export. Visibility is a
  view setting, locked groups do not refuse it
  (group hide can already hide a locked group).
  All IDs validated before mutation/undo (exists,
  same level, valid mode); no-op without undo consumption with
  honest `changed_count 0`; solo never touches other levels.
  Copies start visible (duplicate/array drop `hidden`,
  paste/copy snapshot does not carry the field) — a fresh
  copy must not be invisible because the source
  was hidden. Load sanitize: only `hidden=true` survives,
  junk degrades to visible instead of hiding an unfound object;
  autosave payload with non-bool refused.
  UI: **Hide Selected / Solo Selected / Show All**
  in placement panel with selection counters, no
  optimistic hiding (viewport changes only after
  backend confirmation), toast names changed/hidden exactly.
- **Cancel level load:** **Cancel load** button on the
  level meta line, visible only during a load.
  `AbortController` stops the four level data fetches
  (CFORM/geom/AI/spawns including body download); abort
  mid-body is reported as abort, not as broken
  spawn list. Honest limit in tooltip/handbook: already
  started texture builds (TextureLoader has no abort)
  may still finish server-side and are discarded via
  load token; viewport was already cleared for the new level,
  Save stays blocked until a level
  loads successfully — meta line and toast say exactly that,
  instead of claiming a half-loaded level.
- **Cloner panel instead of prompts:** template select, section ID,
  display name, live preview of the exact section
  and string ID written (`inv_name = st_<section>_name`, sanitizing
  announced), empty section refused instead of silently
  replaced by backend default, result line names
  section/template/`inv_name` and says honestly when an
  existing custom item was replaced (`replaced`).
  **Bug found:** old prompt flow sent display
  name as `inv_name` — it landed verbatim in
  LTX (`inv_name = Quest-Item (foo)`) and as XML string ID
  where a string ID belongs. Panel now sends only
  `name_en`; backend default `st_<section>_name` applies.
  No `window.prompt` left in `studio_segment_nav.js`
  (other prompt sites — camera bookmark,
  mod archive name in `studio_pro_tabs.js` — remain deliberately
  open, smaller benefit).

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files outside the repo, no mount
(level 404 honest), server only 127.0.0.1:8797, then
stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ah/`.
Honest: QA run 1 failed on cancel part because
Playwright route hold did not hold CFORM fetch (load
failed earlier with honest 404, button already gone);
run 2 held fetch via in-page stub (never resolving,
reject on abort like slow request) and ran clean;
in run 2 solo was still no-op (selected object was
already the only visible one), so run 3 with solo on a
hidden object — only that proves the transition.

- 3 objects placed via API, a+b selected in real list,
  real Hide click → a+b `[hidden]` in list,
  counter line “2 placed object(s) hidden…", only 1 object in
  3D, toast exact (`01`). Solo on hidden a → a
  visible, b+c hidden, 1 in 3D (`02`). Show All → 0
  hidden, 3 in 3D, counter line gone (`03`).
- Item cloner via real button: panel with template select,
  section “My QA Case!" → preview “Will write [my_qa_case] …
  inv_name = st_my_qa_case_name (section ID was sanitized…)"
  (`04`), clone → status names section + `inv_name` (`05`),
  second clone → “Replaced the existing custom item with
  this section ID."
- Load with held CFORM fetch: Cancel button visible
  (`06`), real click → meta “Level load cancelled
  (l01_escape) — viewport cleared, Save is blocked…", toast,
  `__levelLoading === false`, button gone (`07`).
- 0 page errors; responses ≥400 only mount 404s without
  game data (CFORM/geom/AI/terrain splat).

### Tests

New `tests/test_paket_ah_visibility_cancel_cloner.py`
(10 tests): hide/show/solo/show-all including no-op without undo,
solo leaves other levels alone, one undo restores
visibility; 6 refusals without mutation/undo
(wrong/missing mode, empty IDs, missing, wrong level,
non-string ID); duplicate copy starts visible;
load sanitize (only `true` survives) + payload refusal;
quest wire logic under Node (per-object + group hide,
junk value stays visible); cloner validation under
Node (sanitize like backend, `inv_name` derivation, empty
section/missing template refused) including absence of
`window.prompt(` and old `inv_name` payload;
wiring pins for buttons/cancel (all four fetches carry
signal) and handbook. Full suite: 736 → **746 green**
(1 env-gated skip), Node syntax checks of all `frontend/*.js`
clean. Ruff not installed here (CI checks). Suite run with
`TMPDIR` in workspace (`/tmp` tmpfs still full,
see Package AG; nothing foreign deleted).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
including hide/solo on a real base, cancel on a
real cold-start load with atlas build and cloner panel with
real template — verify in-game cloned item shows
name with `st_<section>_name`), Blocker 2
(DLL rebuild), Blocker 3 (v0.2.0-alpha version bump, pending), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh-edge align (bounding boxes in
backend), drag from list, history persistence over
browser restart (its own restore concept), remaining
`prompt()` sites (camera bookmark, mod archive name).
Go/No-Go unchanged: **GO for alpha prep, No-Go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AI: Last prompt() flows gone — mod archive panel + camera bookmarks (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; v0.2.0-alpha version bump deferred until release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh-edge align
would need bounding boxes in backend, history persistence its own
restore concept, drag from list a larger
interaction overhaul. The largest solvable remainder was the pair
Package AH explicitly left open: the last two
`window.prompt()` flows (camera bookmark, mod archive name).
While reviewing, real hardening gaps surfaced instead of just
dialog cosmetics: version/author were hardcoded, exact
zip filename (including sanitizing) was nowhere visible, double-click
ran two exports to the same file, network error was unhandled rejection without any
feedback, backend warnings were hidden in success toast,
bookmarks could never be deleted (list
only grew), duplicate names stacked indistinguishably,
and a `localStorage` error threw only after
in-memory push (bookmark seemed saved, was not).

### Implemented

- **Mod archive panel instead of prompt:** **Export All Custom
  (.zip)** opens a panel (name/version/author editable,
  previously hardcoded `1.0.0`/`EternalPain`), live preview of
  exact written `exports/<safe>_v<version>.zip`
  (sanitizing announced; JS cores mirror
  `build_moddb_addon_zip` + `sanitize_component` exactly and
  are tested against backend implementation),
  empty/too long name refused before every request instead of silently
  replaced by backend default, empty
  author/version announced as backend defaults.
  Export button disabled during run
  (double-click race), network/JSON errors land in
  status line (“Nothing was downloaded"), result line names
  file/size/file count and shows backend warnings
  (previously hidden). Same filename replaces old
  archive — stated in panel.
- **Bug found:** Single-quest export
  (`exportSingleQuestMo2Zip`) on `ok:false` returned silently
  and threw unhandled on network/JSON errors —
  a failed export looked exactly like a
  successful one that had not downloaded yet.
  Now honest error toast + inspector line, warnings
  shown there too. Version/author remain derived/hardcoded there
  (name comes from quest ID); only error honesty is fixed.
- **Camera bookmarks without prompt:** name field in
  map toolbar (Enter saves, “View N" prefilled),
  **Save view**/**Delete view** (delete did not exist
  before), duplicate names refused case-insensitively instead of overwritten/stacked, cap 100 bookmarks / 80
  chars per name, load sanitize discards junk/duplicates
  and caps list, `localStorage` error reported honestly
  (“kept for this session only … gone after a
  reload" or on delete “may reappear").
- No `prompt(` left in the whole frontend
  (test pins it; the two `confirm()` for destructive
  actions — multi-delete, LTX override delete — remain
  deliberately). Handbook extended for both flows.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files outside the repo, no mount
(level 404 honest), server only 127.0.0.1:8798, then
stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ai/`.
Honest: QA run 1 failed because
first-launch settings modal (no mount in isolated
copy) intercepted click; run 2 closed via real
Close button and ran clean.

- Real click on **Export All Custom (.zip)** → panel,
  name “My QA Mod!" + version “2.0 beta" → preview “Will
  write exports/My_QA_Mod_v2.0_beta.zip (name/version
  sanitized to this form)" (`01`). Export → download
  `My_QA_Mod_v2.0_beta.zip`, status “Created … (6110 bytes,
  11 included file(s)). Warnings: Quest item mesh(es) not
  copied …" — the warnings (missing OGF without mount)
  the panel shows now, the old toast hid them  (`02`). Empty name → preview and status refuse
  honestly, no request (`03`).
- Single-quest export with export request aborted via route → `{ok:false, error:"Failed to fetch"}` +
  error toast instead of silence (`04`).
- Map tab: “QA Bahnhof” in the field, real **Save view** click
  → camera pos (1), toast, localStorage contains position/
  target (`05`). Same name in different casing →
  refused, still 1 entry (`06`). Select entry
  (jump), **Delete view** → camera pos (0),
  localStorage `[]` (`07`).
- 0 page errors; responses ≥400 only the mount 404s without
  game data (CFORM/Geom/AI/Terrain-Splat).

### Tests

New `tests/test_paket_ai_prompt_panels.py` (11 tests): no
`prompt(` calls left anywhere in the frontend; mod archive core
real under Node, preview filename checked against the
backend sanitizers (`sanitize_component` imported,
`safe_name` regex mirrored) for 6 cases incl.
path/special characters; sanitized flag, empty/overlength
refusals, default messaging; bookmark validation
(trim/whitespace collapse, empty, duplicate case-insensitive,
80 characters, 100 cap) and load sanitize (junk/duplicates/
NaN/overlength discarded, cap) real under Node;
wiring pins for panel/buttons/disabled/warnings,
single-quest error honesty and handbook. Full suite:
746 → **757 green** (1 env-gated skip), Node syntax checks
for all `frontend/*.js` clean. Ruff not installed here
(CI checks). Suite run with `TMPDIR` in the workspace.

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. mod archive panel with real export/warnings and
bookmark save/delete on a real base), Blocker 2
(DLL rebuild), Blocker 3 (version bump), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh edge align (bounding boxes in the
backend), drag from the list, history persistence across
browser restart (separate restore concept),
make single-quest export version/author editable
(needs panel reuse with quest context).
Go/no-go unchanged: **GO for alpha preparation, no-go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AJ — Single-Quest Export Panel (2026-12-20)

Single-quest export now uses the same mod archive panel as
export-all: name, version and author editable, live preview of the
exact zip filename incl. sanitizing notice, validation before
request, double-click guard, warnings visible. Previously hardcoded
`1.0.0`/`EternalPain`. QA automation (`qa_auto`) keeps the
direct path with the old defaults. 4 new tests, suite 761 green.
Open unchanged: Blocker 1 playtest, 2 DLL, 3 version bump, 5 CI.

## Package AK: Honest Errors Instead of Fake Success (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh edge align
would need bounding boxes in the backend, drag from the list is a
larger interaction rework, history persistence is its own
restore concept. Scanning for the largest solvable
remnants here turned up real errors instead of cosmetics — four
fake-success/silent-death paths plus a test/cache bug:

### Implemented

- **Graph autosave died silently forever:** A network throw
  in `persistGraphNow` rejected the save chain itself; the
  debounce caller swallows rejections, so after that no
  autosave ran anymore, without any message. Now the throw is
  caught, toasted honestly once per graph state
  (“Graph not saved … autosave will retry on the next edit”),
  the signature stays dirty (next edit/flush retries) and
  the chain stays alive. Restoring a saved
  graph now reports a network error via toast instead of
  only in the console (fresh graph with no hint that a
  saved one could not be loaded).
- **Validation badge said “OK”:** If live
  validation failed (network/JSON/HTTP), the old
  “Validation: OK” stayed and the pre-set signature
  blocked every retry of the same graph. Now:
  badge “Validation: unavailable”, panel says “The graph was
  not checked — this is not an OK result”, signature is
  cleared (retry on next edit/schedule), callers
  get honest `{ok:false}` instead of a stale result.
- **Copy buttons claimed “Copied”:** Launch command
  (play-in-engine), quest snippets, console log and Lua script
  toasted success regardless of clipboard outcome (missing
  API or reject = silent fake success, partly unhandled
  rejection). New shared helper `studioCopyText` in
  `studio_utils.js`: success only after successful write,
  empty text is refused (would clear the user's
  clipboard), errors land in toast with manual alternative.
- **Last native `confirm()` dialogs gone:** Multi-delete and
  LTX override delete now ask in the in-app dialog
  (`studioConfirm`, shared utils): title/message only via
  `textContent` (object/file names are never parsed as HTML),
  Cancel is focused, Esc/backdrop = Cancel,
  focus returns to trigger, parallel calls queue
  instead of stacking, without DOM never auto-confirmed. The
  frontend now has neither `prompt(` nor
  `window.confirm(`/`window.alert(`.
- **Cache registry + AJ test isolation (found during suite run):**
  The full suite (`unittest discover`) was red
  (`test_invalidation_clears_real_module_caches`), isolated
  green. Cause: The AJ test imported
  `backend.quest_logic_service` — a second module instance
  whose cache invalidator replaced the first instance's
  registration (`register_cache_invalidator` = replace),
  so the first instance's `STRING_CACHE` was never invalidated again.
  Also the AJ test wrote into the real repo
  (`qa_aj_quest` in `index/quests_custom_overrides.json`,
  zip in `exports/`). Fixes: Registry now keeps all
  distinct invalidators per name (double-clear is
  harmless, skipping one is not); AJ test imports the
  top-level module like all other suites and writes only
  into a temp directory.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files outside the repo, no mount
(level 404 honest), server only 127.0.0.1:8799, then
stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ak/`.
Honest: first QA run tested the Lua copy button, which without
an open project panel is not in the DOM (click into void,
no fake pass — result was `false`/`null`); second run
used the real console copy button and ran clean.

- Validate request aborted via route →
  `{ok:false, error:"Failed to fetch"}`, badge
  “Validation: unavailable”, panel honest (`01`); route
  free again → retry delivers `error_count 0`, badge
  “Validation: OK” (`02`).
- Confirm dialog with HTML in title/message: rendered literally as text,
  no `<img>` injected, no `onerror` fired,
  Cancel focused (`03`), Esc → `false`, overlay gone.
- Real delete-selected flow (2 objects selected): dialog
  names count + names (HTML in name as text, `04`), Cancel →
  `{ok:false, cancelled:true}`, both objects remain.
- Clipboard write rejected (“denied by QA”) → toast
  “Copy failed (denied by QA) …”, no “copied” fake (`05`);
  write ok → log content really passed + success toast
  (`06`).
- 0 page errors; responses ≥400 only the mount 404s without
  game data (CFORM/Geom/AI/Terrain-Splat).

### Tests

New `tests/test_paket_ak_honest_failures.py` (10 tests):
copy core real under Node (empty/null/no API/reject/ok,
confirm without DOM = `false`); no `window.confirm(`/`alert(`
left in frontend, confirm core text-only + Cancel focus +
Esc; autosave core extracted from shipped file and
real under Node (fetch throw → honest `ok:false`, dirty,
retry of same graph saves, later edit still saves,
exactly one error toast); validation core real under
Node (throw + HTTP 500 → badge unavailable, panel honest,
signature free, then OK); registry keeps both
invalidators. Full suite: 761 → **771 green**
(1 env-gated skip, `unittest discover`, `TMPDIR` in
workspace; discover was red before due to AJ/registry bug),
Node syntax checks for all `frontend/*.js` clean, no
index/exports junk in working tree after suite. Ruff
not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. delete-selected/LTX-delete dialog feel, copy buttons
and — if the backend goes away — autosave/validation
error messages), Blocker 2 (DLL rebuild), Blocker 3
(version bump), Blocker 5 (GitHub CI). Still open,
by design: group hierarchy, dialog editor depth +
spawn catalog (need base configs), trash/originals
rotation (Nils' decision), global stores (migration),
mesh edge align (bounding boxes in backend), drag from the
list, history persistence across browser restart (own
restore concept). Go/no-go unchanged: **GO for
alpha preparation, no-go for tag/release.** Next step:
update final backup, then Nils' playtest per
`docs/PLAYTEST.md`.

## Package AL: Honest Loads/Saves, No Invented AI IDs (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh edge align
would need bounding boxes in the backend, drag from the list is a
larger interaction rework, history persistence is its own
restore concept. Scan for the largest solvable
remnants after Package AK found the next layer of the same
error class — silent deaths and one fake:

### Implemented

- **Graph load treated `ok:false` as empty graph:**
  `loadFreshCampaignGraph`/`loadFreshDialogGraph` checked
  neither HTTP status nor `ok` — a missing
  campaign/missing dialog became an empty
  canvas, armed as persistence baseline:
  a reset claimed success, and the next edit
  would have overwritten the real saved graph with the empty one.
  Now the load throws (via existing
  `studioFetchJson` + nodes/edges shape check) before
  history/canvas are touched. Campaign load on
  network error was console only: old graph under new name,
  autosave disarmed, edits never saved silently. Dialog
  click was an unhandled rejection. Both now restore
  previous identity/baseline (select
  included) and toast “previous graph kept, nothing was
  overwritten”.
- **Silent saves:** Quest template save, quest item spawn,
  quest node save (only bare “Error” without reason),
  loadscreen tip save, particle preset and zone director
  save were silent on `ok:false` and unhandled rejections on network error.
  All now go through
  `studioFetchJson`, status line/toast names the
  backend reason (“Template NOT saved: …” etc.), nothing is
  claimed as saved. Along the way the last native
  `alert()` fallback in the frontend (Eden save success).
- **Eden invented AI IDs:** If nearest-AI-node
  query failed (no `level.ai` mounted), the new
  director entity got LVID/GVID **1** — a real node somewhere
  else on the map. Now 0/0 (placement convention
  “no AI IDs”) plus toast. Eden level sync swallowed
  errors silently: entities from the previous level stayed as
  supposedly current and `lastCheckedLevel`
  blocked every retry. Now shape check, toast and
  retry on next sync.
- **Landscape/SDK07:** The four landscape steps left
  “Loading…” on network throw (unhandled
  rejection), compile without height did nothing, the
  heightmap FileReader had no `onerror`. Everything now reports
  in the status line. Honest note: landscape
  controls are disabled as preview (Package N), handlers are
  currently unreachable — hardened for when
  the backend arrives. SDK07 kept rendering after network error
  on `null` data; now honest text + retry
  by reopening. Handbook extended with the new
  honesty guarantees.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) outside the repo,
no mount, server only 127.0.0.1:8801, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-al/`.

- Campaign select switched to an injected nonexistent
  campaign (real change event, real backend
  responds 404/`ok:false`) → toast “Campaign
  'qa_missing_campaign.ltx' could not be loaded (Campaign
  not found …) -- previous graph kept”, identity stays
  `quest:custom`, persistence `ready:true`, select jumps
  back to “Custom graph” (`01`).
- **Compile & Save Campaign** with `/api/eden/save` aborted via route → toast “was NOT saved: Failed to fetch”
  instead of silence (`02`).
- Landscape compile button is honestly `disabled`
  (preview) — the new empty-compile text is thus not
  reachable in the browser and only proven via test pin.
- SDK07 tab with aborted overview request → “SDK 0.7
  preview index could not be loaded (Failed to fetch).
  Nothing is shown; reopen the tab to retry.” (`03`).
- 0 page errors; responses ≥400 only the honest
  campaign 404 plus mount 404s without game data
  (CFORM/Geom/AI/Terrain-Splat).

### Tests

New `tests/test_paket_al_honest_saves_loads.py` (9 tests):
graph-load cores extracted from shipped file and
real under Node with real `studioFetchJson`
(`ok:false` body, network throw and malformed response
all throw, canvas/layout/history/baseline untouched);
wiring pins for identity restore, all
save error messages, no `|| alert)` left in frontend,
no invented AI IDs, Eden sync retry, landscape/SDK07
texts and handbook. Full suite: 771 → **780 green**
(1 env-gated skip, `unittest discover`, `TMPDIR` in
workspace), Node syntax checks for all `frontend/*.js` clean.
Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. campaign switch with backend stopped — old graph
stays, toast honest —, director entity without `level.ai`
with LVID/GVID 0 and save error messages), Blocker 2
(DLL rebuild), Blocker 3 (version bump), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh edge align (bounding boxes in
backend), drag from the list, history persistence across
browser restart (own restore concept). Go/no-go
unchanged: **GO for alpha preparation, no-go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AM: Honest Overview/List/Check/Export/Settings Errors (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh edge align
would need bounding boxes in the backend, drag from the list is a
larger interaction rework, history persistence is its own
restore concept. Scan after Package AL found the next layer of the same
error class — backend errors disguised as empty state, null counts
or PASS:

### Implemented

- **Level overview said “no installation”:** If
  `/api/overview` failed (network/`ok:false`), it was console only,
  and the UI then said “No levels found — set the Anomaly
  path in Settings”. Now toast + meta line name the
  backend error (“do not change paths for this”); the
  empty-state text appears only with a truly empty loaded
  overview. OGF/LTX list search likewise: `ok:false`/network
  was “no models/files in the mounted data” or an
  unhandled rejection on start; now honest
  error line with reason, LTX header names truncation
  exactly “N of M shown” (backend already delivered `total`/`truncated`,
  the UI guessed 250).
- **Fake PASS:** Spawn & Load Check toasted on `ok:false`
  “complete: undefined PASS, undefined WARN, undefined FAIL”
  as success (`fail_count` undefined is not > 0) and left
  the pack log on “Ready…”. Lua placer simulation
  wrote “PASS: undefined/undefined” into the badge before the
  ok check ran. Lua regeneration was silent on `ok:false` and
  an unhandled rejection on network error — the
  old preview looked freshly generated. All three now name
  the reason, badge/log explicitly say “not a PASS”/
  “NOT regenerated”.
- **DB0 export hung/silent:** Pack-tab export left
  “Compiling & packing…” forever on network error
  (unhandled rejection, reads as “still working”),
  top bar/project export did nothing visible. Both now report
  “export failed … Nothing was packed” in
  log/toast.
- **Settings paths silent:** Folder picker did not open on
  `list_dirs` error (or showed the previous
  folder as current) — now error panel with Retry/Close;
  native browse dialog failed silently — now toast +
  in-app picker as fallback; importable-mods error looked like
  “no mods, save path first” — now the error is in the option; language save was silent (UI switched,
  backend old, next start reverted) — now toast;
  project badge kept the old
  project name as supposedly current on backend error — now “Project: ?
  (backend error)” with tooltip. Plus: picker silently capped
  subfolders at 250 — backend now reports
  `total_subdirs`/`truncated`, UI shows footnote with
  exact numbers.
- **Quest/particle loads:** Quest overview `ok:false`
  rendered “0 Quests | 0 Dialogs | 0 Tips” like an
  unmounted base; quest presets failed silently (empty
  template/NPC/item dropdowns like “does not exist”);
  particle catalog read an `ok:false` body (e.g. corrupt
  `particles_index.json` → backend 500) as “no catalog in
  this build”. Everything now names the backend reason and
  retries on reopen. Handbook honesty section
  extended accordingly.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files plus Package AM changes outside the
repo, no mount, server only 127.0.0.1:8803, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-am/`.
Note: `/tmp` was full (512M tmpfs), QA copy lived in
workspace scratch.

- `/api/overview` aborted via route → toast “Level
  overview could not be loaded (Failed to fetch) — no levels
  are shown; this is a backend error, not an empty
  installation”, meta “…do not change paths for this” (`01`,
  settings first-run modal on top, toast visible).
- Spawn check aborted → pack log “Spawn & Load Check
  failed: Failed to fetch. No result — this is not a PASS.”
  (`02`); DB0 export aborted → “ERROR: .db0 export failed
  (Failed to fetch). Nothing was packed.” instead of stuck
  “Compiling…” (`03`).
- Particles aborted → title “catalog failed to load”,
  list names reason (`04`).
- `list_dirs` aborted → error panel “Folder list could
  not be loaded … No folder was selected” with Retry/Close
  (`05`); `/api/projects` aborted → badge “Project: ?
  (backend error)”.
- 0 page errors, 0 responses ≥400 (all errors injected via
  route abort).

### Tests

New `tests/test_paket_am_honest_loads_actions.py` (8 tests):
OGF/LTX search and DB0 export extracted from shipped
`index.html` and real under Node (`ok:false` body,
network throw and real empty state/truncation/SUCCESS as
control); backend `list_filesystem_dirs` reports cap
(260 folders → 250 + `total_subdirs` 260 + `truncated`);
wiring pins for overview text, fake-PASS order
(ok check before PASS line), all settings texts, quest/
particle loads and handbook. Full suite: 780 → **788 green**
(1 env-gated skip, `unittest discover`, `TMPDIR` in
workspace), Node syntax checks for all `frontend/*.js` clean.
Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. overview/list/check/export/settings error pictures
with backend stopped), Blocker 2 (DLL rebuild), Blocker 3
(version bump), Blocker 5 (GitHub CI). Still open,
by design: group hierarchy, dialog editor depth +
spawn catalog (need base configs), trash/originals
rotation (Nils' decision), global stores (migration),
mesh edge align (bounding boxes in backend), drag from the
list, history persistence across browser restart (own
restore concept). Go/no-go unchanged: **GO for
alpha preparation, no-go for tag/release.** Next step:
update final backup, then Nils' playtest per
`docs/PLAYTEST.md`.

## Package AN: Honest Stale/Silent State (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh edge align
would need bounding boxes in the backend, drag from the list is a
larger interaction rework, history persistence is its own
restore concept. Scan after Package AM found the next layer of the same
error class — stale state passing as current, and
silent deaths without fake success in the narrow sense:

### Implemented

- **First-run wizard said “not configured”:** The
  startup settings check read an `ok:false` body as
  “`first_run_completed` missing” and opened the setup wizard
  as if nothing was set up; network errors were silent
  (`.catch(() => {})`). Now the wizard opens only with
  valid settings payload, else toast “setup state
  unknown, wizard not opened”.
- **Custom OGF import died silently:** File read, network
  or non-JSON errors were unhandled rejections — the
  click did nothing visible, button stayed active. Now
  try/catch/finally: button disabled during import,
  toast “nothing was imported” with reason, `r.ok` is
  checked instead of only `d.ok`.
- **SDK07 inspect left old item:** Network error was an
  unhandled rejection, previous content stayed as
  supposedly clicked item. Now loading line
  plus “inspect unavailable … click it again to retry”.
- **Console logs stale/silent:** Polling was silent with dead
  backend (old logs read as current), `appendStudioLog`
  never checked `ok` and swallowed errors — entries vanished
  silently. Now toast once per outage (“shown logs may be
  stale; polling continues”), recovery toast, and entries not
  recorded are named (return `false`).
- **Play HUD showed stale AI node:** If nearest-AI
  query failed or there was no node, old
  ID/distance stayed in the HUD; slow old responses could overwrite newer
  ones. Now `r.ok`/`error` check, HUD clears to
  “—”/0 and a sequence guard discards old responses.
- **Atlas/splat texture errors only in browser console:**
  Failed level textures left geometry plain/gray
  without any signal to the user. Now one toast per load
  (first error, further ones console only — no spam with many
  atlas pages).
- **Undo history seed silent:** If `/api/undo_state`
  failed, Ctrl+Z only covered new edits, without hint. Now toast
  with reason. Handbook honesty section extended
  accordingly.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) outside the repo,
no mount, server only 127.0.0.1:8805, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-an/`.
Honest: In the first run the settings toast overwrote the
console outage toast (one toast slot) — second run only for
poll outage proves it (`02`).

- `/api/settings` + console routes aborted via route →
  toast “Settings could not be loaded (Failed to fetch) --
  setup state unknown, wizard not opened”, wizard stays closed
  (`01`); poll outage after load → “Console logs
  unavailable … may be stale” (`02`).
- `appendStudioLog` with aborted route → return
  `false`, toast “Console log entry was NOT recorded” (`02b`).
- SDK07 inspect aborted (injected file item, real
  handler) → “SDK07 inspect unavailable: Failed to fetch.
  Nothing is shown for qa/test.ppe; click it again to retry.”
  (`03`).
- Custom OGF import (dummy file, route aborted) →
  toast “nothing was imported”, button active again after
  (`04`).
- 0 page errors; responses ≥400 only the honest SDK07
  preview 503 without index (2×).

### Tests

New `tests/test_paket_an_honest_stale_state.py` (7 tests):
play-AI-node core extracted from shipped file and
real under Node (error body clears stale node, success sets,
no node clears, slow old response does not overwrite newer);
console poll/append core real under Node (outage
toasts exactly once, append `false` + “NOT recorded”,
recovery toast, append then `true`); wiring pins for
wizard gate, OGF import button/toast, SDK07 inspect text,
seed/texture toasts (incl. one-toast gate) and handbook.
Full suite: 788 → **795 green** (1 env-gated skip,
`unittest discover`, `TMPDIR` in workspace), Node syntax checks
for all `frontend/*.js` clean. Ruff not installed here
(CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. stale-state error pictures with backend stopped),
Blocker 2 (DLL rebuild), Blocker 3 (version bump), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh edge align (bounding boxes in
backend), drag from the list, history persistence across
browser restart (own restore concept). Go/no-go
unchanged: **GO for alpha preparation, no-go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AO: Honest Placed/Pick/Grass/Model Errors (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh edge align
would need bounding boxes in the backend, drag from the list is a
larger interaction rework, history persistence is its own
restore concept. Scan of remaining raw fetch sites
after Package AN found the next layer of the same error class —
stale/divergent state and silent deaths for placed objects,
quest pick, grass toggle and spawn models:
### Implemented

- **Placed-objects refresh silent:** `refreshPlacedObjectsForLevel`
  swallowed network errors (`.catch(() => {})`) and ignored
  `ok:false` bodies — previous level's objects stayed as
  supposedly current. Now shape check
  (`ok` + `objects` array), toast “shown objects may be stale;
  reload the level to retry”, return `true`/`false`; an
  error for an already left level does not toast over
  the current one (stale guard applies on error path too).
- **Gizmo commit diverged:** `syncStudioObjectGizmoLive`
  mutates the local object before backend confirmation; on
  network/non-JSON error the commit died as unhandled
  rejection — viewport/list showed new position, the
  backend the old. Now pre-drag snapshot, rollback +
  re-render + inspector sync + toast “restored to its previous
  position”.
- **Delete/quest-pick silent deaths:** Placed-object delete and
  quest 3D pick were unhandled rejections on network error
  (click did nothing visible or banner still said
  “click terrain”). Both now name the reason;
  pick stays active, next terrain click retries
  (as in the existing `ok:false` path), nothing claimed as
  placed.
- **Grass toggle reverted silently:** Missing `level.details`
  or backend, toggle only went back via `console.warn`
  to OFF. Now toast with reason (“toggle is OFF again;
  click it to retry”, incl. map-not-initialized case and
  HTTP status on non-JSON).
- **Spawn models/textures console only:** Failed
  spawn 3D models vanished silently (batch counter already
  moved on, no retry in that load), model textures showed
  gray checker placeholder silently. Now one toast
  per level resp. per session instead of spam per model/texture.
- **Wire/QA logs bypassed honest append:** Blueprint
  connect/disconnect and the QA harness wrote via silent
  raw fetch into console logs, bypassing Package AN's
  `appendStudioLog`. All four sites now go through it;
  a lost entry is named. Old audit pin
  (`msg_en:` in `studio_pro_tabs.js`) updated to the new
  routing truth. Handbook honesty section extended
  accordingly.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) plus Package AO changes
outside the repo, no mount, server only 127.0.0.1:8807,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ao/`.

- `/api/placement/action` aborted via route, refresh →
  return `false`, toast “Placed objects … may be stale” (`01`).
- Injected placed object, delete with aborted route →
  “Delete failed” toast, object remains (count 1) (`02`);
  gizmo commit (fake group to 99/99/99) → return
  `[false, x=1]`, toast “Transform failed: Failed to fetch --
  object restored to its previous position” (`03`, visible
  in screenshot).
- Quest 3D pick with aborted route → banner “Pick failed:
  Failed to fetch — nothing was placed; click terrain to
  retry”, pick stays active (`04`).
- Grass toggle with aborted `level_details` → toggle
  `false` again, “Not enabled” toast (`05`).
- 0 page errors, 0 responses ≥400 (all errors via
  route abort).

### Tests

New `tests/test_paket_ao_honest_placed_pick_grass.py` (6 tests):
refresh/delete/gizmo cores extracted from shipped file and
real under Node (network throw and `ok:false`/
non-JSON 500 → rollback to x=1/rot=10, object remains, list
untouched + stale toast, success replaces list, stale-level
error does not toast); wiring pins for quest-pick banner/retry,
no raw-append fetch left in `studio_pro_tabs.js`,
grass revert texts, one-toast gates for spawn models/textures
and handbook. Full suite: 795 → **801 green** (1 env-gated
skip, `unittest discover`, `TMPDIR` in workspace),
Node syntax checks for all `frontend/*.js` clean. Ruff
not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. placed refresh/gizmo rollback/delete/quest pick/
grass error pictures with backend stopped), Blocker 2
(DLL rebuild), Blocker 3 (version bump), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh edge align (bounding boxes in
backend), drag from the list, history persistence across
browser restart (own restore concept). Go/no-go
unchanged: **GO for alpha preparation, no-go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AP: Honest Partial Loads, Preset Warning, Storage, Caps (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh edge align
would need bounding boxes in the backend, drag from the list is a
larger interaction rework, history persistence is its own
restore concept. Scan of remaining `catch(() => null)`/
`except: pass` and cap sites after Package AO found the next
layer of the same error class — partial failures passing as missing
data/empty state, and silent caps:

### Implemented

- **Level partial loads said “no data”:** `level.geom` and
  `level.ai` fetches were `.catch(() => null)` — a dead
  backend looked exactly like a level without those files
  (plain buildings, “0 AI”, no reason; sampled AI points
  uncounted). Now the load classifies honestly: HTTP 404 =
  truly missing (only meta note “no level.geom (plain CFORM
  buildings)” / “no level.ai (AI overlay empty)”), network/
  5xx/empty/truncated/invalid response = meta note + toast
  “Level partially loaded: … Reload the level to retry”;
  corrupt geom payload now also in meta line
  instead of only transient toast; AI sampling is counted
  (“AI points sampled 25,000/893,360”). Pure helper
  `describeLevelPartialLoad` (Node-tested); cancel signal
  remains on all four fetches (AH pin updated to new
  `_optionalFetch` truth).
- **Corrupt particle presets vanished silently:** The
  backend handler swallowed a broken/non-object
  `particles_custom.json` via `except: pass` — saved
  preview presets were simply gone, catalog looked plain.
  New helper `_particles_catalog_payload`: catalog
  still loads, payload carries `custom_overrides_warning`
  (reason + “preset file was not changed”), UI toasts and
  shows warning in list. Save already refused overwrite before.
- **Meta autosave hung on browser backup:** The
  `localStorage` backup was written before the backend fetch
  — if it threw (full/blocked), the error landed in the
  autosave catch, badge “error”, and nothing was saved anywhere.
  Now backend save always runs, backup error toasts once per session (“saved to the
  backend, but the browser backup could not be written”).
  Autosave toggle died on throwing `setItem` (state
  flipped, no toast, nothing persisted) — now
  “session only” toast; init `getItem` is also
  guarded.
- **Silent caps named:** Quest bind dropdown silently capped
  level spawns at 400 — a bound spawn behind it
  vanished from the select (looked “not bound”). Now
  cap note (“Showing first 400 of N …”) and bound
  spawn stays as extra selectable option. Typecheck toast
  silently capped error lines at 5 — now “… +N more
  error(s)”. Handbook honesty section extended.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) plus Package AP changes
outside the repo, no mount, server only 127.0.0.1:8809,
then stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ap/`.
Honest: Without mount no real level loads here (CFORM missing),
partial-load helper + toast were executed in real page context,
not via a real level load.

- Helper: missing → meta notes only, no toast; error →
  toast “Level partially loaded: level.geom unavailable:
  Failed to fetch …; level.ai unavailable: HTTP 500 …
  Reload the level to retry” (`01`); sampled →
  “AI points sampled 25,000/893,360”.
- Corrupt `particles_custom.json` in QA copy →
  warning in list + toast, catalog (`qa_fire`) loads (`02`).
- `Storage.setItem` for backup key made throwing →
  `runStudioAutosaveNow()` returns `true` (backend save
  ran), toast names backup error (`03`).
- 0 page errors, 0 responses ≥400.

### Tests

New `tests/test_paket_ap_honest_partial_loads.py` (11 tests):
partial-load helper and autosave cores extracted from shipped
file and real under Node (missing without toast,
error with toast, sampling count; backup throw does not block
backend save, toast exactly once, toggle session-only);
particles helper against real backend in temp dirs (corrupt/
non-object → warning + catalog, valid overrides merge
without warning); wiring pins for 404 classification, bind cap/
extra option, typecheck cap and handbook. Full suite:
801 → **812 green** (1 env-gated skip, `unittest discover`,
`TMPDIR` in workspace), Node syntax checks for all
`frontend/*.js` clean. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. partial-load meta/toast on a level without
`level.geom`/`level.ai` and with backend stopped),
Blocker 2 (DLL rebuild), Blocker 3 (version bump), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh edge align (bounding boxes in
backend), drag from the list, history persistence across
browser restart (own restore concept). Go/no-go
unchanged: **GO for alpha preparation, no-go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AQ: Storage-Safe Prefs, Counted OGF Cap, Logged Silence (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision. Scan of
remaining unguarded `localStorage` accesses and
`except: pass` sites after Package AP found the next layer:
storage that can kill the UI, and backend errors without any
trace.

### Implemented

- **Blocked/full browser storage could kill the UI:**
  `localStorage` throws in blocked/private contexts and
  when quota is full. Unguarded were language init in
  inline script (`index.html`) and at top level in
  `studio_v010_alpha.js` (one throw aborts the whole script),
  inspector width (read + drag write), language save
  and all play-in-engine prefs (launch mode/MO2 profile/path,
  modal init + change handlers + launch buttons + fallback
  reads). New shared helpers `studioStorageGet/Set` in
  `studio_utils.js` (loads before most else): fallback/`false`
  instead of throw, exactly one toast per session (“preferences apply
  to this session only”); if the first error happens before the
  toast system (language init), toast is delivered shortly after
  instead of lost. Already honestly guarded
  sites (autosave AP, bookmarks AI, clipboard AG, gizmo AG)
  unchanged. Handbook honesty section extended.
- **OGF texture list silently capped at 30:** Payload now carries
  `textures_total`/`textures_truncated`, a model with more
  submesh textures no longer looks complete.
- **Corrupt spawn summary silently counted 0:** Non-list and
  unreadable `*_spawns.json` in `_load_spawns_summary` now
  log a warning with filename instead of silently passing as level with
  0 spawns.
- **`except: pass` → log at six sites:** VFS texture lookup,
  texture disk cache write, texture decode (missing/
  plain texture without reason), terrain mask ensure (splat without
  mask), atlas disk cache write (seconds rebuild on
  every cold load), quest item template list in export gate
  (vanilla visuals blocked as “missing”), config index
  clear on hot reload (success message with stale index) and
  `ensure_vfs_file` in OGF loader (“model missing” instead of
  VFS error). Behavior otherwise unchanged, only the trace is
  there now.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) outside the repo,
no mount, server only 127.0.0.1:8810, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-aq/`.
Honest: `/tmp` was full (leftovers from earlier packages, nothing
deleted), scratch therefore in workspace.

- Normal: helper roundtrip `set/get = true/"1"`, language `en`
  (`01`).
- Storage throws from first access (`localStorage` getter
  replaced via init script): UI loads completely (wizard without
  mount expected), language falls back to `en`,
  helper delivers fallback/`false`, session-only toast bottom
  right visible (`02`).
- 0 page errors, 0 responses ≥400 in both runs.

### Tests

New `tests/test_paket_aq_storage_honest_logs.py` (5 tests):
storage helper real under Node from shipped file
(roundtrip, throwing storage → fallback/`false`, exactly one
toast), wiring pins for all switched sites (play mode
without direct `localStorage.` access), OGF cap counters,
corrupt/non-list spawn summary against real
backend in temp dir (log warnings + honest counting),
log pins of former `except: pass` sites. Full suite:
812 → **817 green** (1 env-gated skip, `unittest discover`,
`TMPDIR` in workspace), Node syntax checks for all
`frontend/*.js` clean. Ruff not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. blocked browser storage: UI must load, toast
“session only”), Blocker 2 (DLL rebuild), Blocker 3
(version bump), Blocker 5 (GitHub CI). Still open,
by design: group hierarchy, dialog editor depth +
spawn catalog (need base configs), trash/originals
rotation (Nils' decision), global stores (migration),
mesh edge align (bounding boxes in backend), drag from the
list, history persistence across browser restart (own
restore concept). Go/no-go unchanged: **GO for
alpha preparation, no-go for tag/release.** Next step:
update final backup, then Nils' playtest per
`docs/PLAYTEST.md`.

## Package AR: Honest MO2 PIE Sync, Model/Pointer-Lock Errors (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release).
Group hierarchy/global stores are concept/migration,
dialog depth + spawn catalog need base configs,
trash rotation is Nils' delete decision, mesh edge align
would need bounding boxes in the backend, drag from the list is a
larger interaction rework, history persistence is its own
restore concept. Scan of remaining `except: pass` and
empty catch sites after Package AQ found the next layer —
and the largest was fake success with in-game impact:

### Implemented

- **Play-in-engine said “synchronized”:** MO2 live-mod sync
  in `backend/play_in_engine.py` (write teleport LTX/Lua/meta.ini
  + `+ZZZ_Anomaly_Studio_Live_PIE` into
  `modlist.txt`) ended in `except Exception: pass`; missing
  `modlist.txt`, mod was silently not enabled. Payload
  and UI still claimed “Teleport hook synchronized” —
  the game would start with stale/missing teleport hook.
  Now payload carries `mo2_synced`/
  `mo2_sync_error` (incl. “modlist.txt not found … mod is not
  enabled”), error is logged, modal meta says
  “teleport hook NOT synchronized” + toast, and launch on
  failed sync is refused (“Not launched …
  launching would use a stale teleport hook”) instead of wrong
  teleport.
- **Placed/ghost models stayed silent placeholders:**
  Failed OGFs of placed objects left only the
  wireframe cage, placement ghost only ring/arrow
  (spawn models toast since Package AO). Now one toast per
  level (placed) resp. per mesh (ghost, name named); a
  throw during model build is also caught instead of
  unhandled rejection.
- **Pointer-lock errors swallowed:** Play mode swallowed
  sync throw and (Chrome) promise rejection from
  `requestPointerLock` — no mouse look, no explanation.
  New helper `requestStudioPointerLock`: one toast per
  session (“hold and drag the mouse to look around”), the
  drag-look fallback remains.
- **Gizmo space bypassed storage helper:** World/local pref
  in `index.html` still used raw `localStorage` with silent
  session-only fallback (overlooked in AQ). Now via
  `studioStorageGet/Set` incl. session-only toast; old
  AG test updated to new routing truth.
  Handbook honesty section extended.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) outside the repo,
no mount (first-run wizard expected), fake MO2 in scratch,
server only 127.0.0.1:8811, then stopped. Screenshots +
`qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ar/`.
Honest: PIE modal was behind wizard; meta text checked via
DOM, toasts visible in screenshots.

- Fake MO2 without `modlist.txt`, real `triggerPlayInEngine` →
  `mo2_synced=false`, meta “MO2 live-mod sync failed …
  teleport hook NOT synchronized”, toast visible (`02`).
- `modlist.txt` created, again → `mo2_synced=true`, meta
  “Teleport hook synchronized”, `+ZZZ_Anomaly_Studio_Live_PIE`
  in modlist (`03`).
- Pointer-lock rejection + sync throw → exactly one toast with
  drag fallback (`04`); injected placed object with
  aborted OGF route → cage toast, gate per level (`05`).
- Gizmo `local` persists (storage + select); blocked
  storage → UI loads, gizmo falls back to `world`, session-only
  toast (`06`).
- 0 page errors, 0 responses ≥400 in both runs.

### Tests

New `tests/test_paket_ar_honest_pie_models.py` (5 tests):
MO2 sync against real backend in temp dirs (success incl.
modlist entry + live files, missing modlist named,
write error logged + launch refused), pointer-lock
helper real under Node (rejection + sync throw → exactly one
toast), wiring pins for modal meta, placed/ghost toasts,
gizmo storage routing and handbook. Full suite: 817 →
**822 green** (1 env-gated skip, `unittest discover`,
`TMPDIR` in workspace), Node syntax checks for all
`frontend/*.js` clean. Ruff not installed here
(CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. PIE against real MO2: sync success, missing
`modlist.txt`/read-only MO2 folder → named
error + launch refusal; placed/ghost model errors;
pointer-lock denial in play mode), Blocker 2
(DLL rebuild), Blocker 3 (version bump), Blocker 5
(GitHub CI). Still open, by design: group hierarchy,
dialog editor depth + spawn catalog (need base configs),
trash/originals rotation (Nils' decision), global
stores (migration), mesh edge align (bounding boxes in
backend), drag from the list, history persistence across
browser restart (own restore concept). Go/no-go
unchanged: **GO for alpha preparation, no-go for
tag/release.** Next step: update final backup,
then Nils' playtest per `docs/PLAYTEST.md`.

## Package AS: Corrupt Index/Meta Files Honest (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release). Scan
for the next layer of silent errors found this time
corrupt index/meta files that degraded silently — the
largest with export impact: a corrupt legacy spawn claim
file counted as “unclaimed” and landed in the active
project's export even when it belonged to another project.

### Implemented

- **Corrupt spawn claim file ≠ unclaimed:**
  `collect_spawn_overrides` (`backend/export_bundle.py`) caught
  every meta read error as `claim = None` and took the
  legacy file into the active project's export via migration assumption.
  Now: corrupt/non-object meta →
  warning `SPAWN_OVERRIDE_LEGACY_META_CORRUPT`, file
  excluded (owner unknown); missing meta keeps documented legacy assumption with warning; another project's claim stays silently excluded.
- **Corrupt GVID index = silent GVID 0:**
  `lookup_exact_game_vertex_id` (`backend/ai_graph.py`) swallowed
  every read error as empty cache — every placement got
  GVID 0, indistinguishable from “level without game vertices”;
  bad entries crashed lookup. Now log warning,
  payload carries `gvid_index_status`
  (`ok`/`missing`/`corrupt: …`/`ok (N malformed entries
  skipped)`) and at GVID 0 `gvid_unavailable_reason`;
  bad entries are counted skipped instead of
  crashing.
- **Export gate validated silently against wrong level:** If
  active level was unreadable,
  `backend/quest_logic_service.py` fell back without comment to
  `l01_escape` — GVID errors could pass as pass
  (or vice versa). Now log warning + export warning “export
  validation ran against l01_escape”.
- **Silent caps/counts:** Spawns summary
  (`backend/studio_context.py`) dropped `*_spawns.json` above
  512 cap silently — now log + `truncated_files`
  in summary. Project summary
  (`backend/project_service.py`): corrupt autosave read as
  “0 objects/0 quests” (debug log only) — now
  `stats_warning` in payload + yellow warning line in project
  list; snapshot list names its 15 cap
  (`snapshots_returned`/`snapshots_truncated`).
- **Corrupt VFS mount marker** (`backend/db0_vfs.py`) forced
  full remount silently — now log warning, once per
  marker version (cache key mtime+size), no spam.
- **Frontend:** Play-mode audio errors (no AudioContext,
  constructor throw, `resume()` rejection, beep/click throw)
  were empty catches — Geiger/flashlight click stayed
  silent without explanation. Now one toast per session
  (“Play-mode sound unavailable …”). Tab-switch handler errors
  (`studio_pro_tabs.js` empty catch, `studio_segment_nav.js`
  console only) toast once that fallback navigation
  was used. Handbook honesty section extended.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) outside the repo,
no mount (first-run wizard expected), corrupt fixtures only
in scratch (GVID index, legacy claim meta, project autosave,
17 snapshots), server only 127.0.0.1:8812, then stopped.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-as/`.

- Corrupt GVID index → `gvid_index_status: "corrupt:
  JSONDecodeError …"` + `gvid_unavailable_reason` instead of plain 0.
- Corrupt claim meta → `levels: {}`, warning
  `SPAWN_OVERRIDE_LEGACY_META_CORRUPT` (no unclaimed import).
- `/api/projects` in browser: `projqa` with `stats_warning`
  (“autosave unreadable … counts … not the real project
  size”), `snapshots_returned: 15`, `snapshots_truncated: true`.
- Audio helper twice → one toast, visible in screenshot
  (`02`); handbook text present (`03`).
- 0 page errors, 0 responses ≥400. Honest: tab fallback toast
  and project warning line checked via test pin/Node, not
  in screenshot (wizard covers project list).

### Tests

New `tests/test_paket_as_corrupt_indexes.py` (10 tests):
GVID index corrupt/missing/bad entries against real
backend in temp dirs, legacy claim corrupt/missing/foreign,
summary 512 cap with 513 files, mount marker log once,
project autosave/snapshot cap, audio helper real under Node
(two calls → one toast), wiring pins. Full suite:
822 → **832 green** (1 env-gated skip, `unittest discover`,
`TMPDIR` in workspace, `/tmp` was full — nothing deleted),
Node syntax checks for all `frontend/*.js` clean. Ruff
not installed here (CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. corrupt index/claim/autosave files on real
installation), Blocker 2 (DLL rebuild), Blocker 3
(version bump), Blocker 5 (GitHub CI). Still open,
by design: group hierarchy, dialog editor depth +
spawn catalog (need base configs), trash/originals
rotation (Nils' decision), global stores (migration),
mesh edge align (bounding boxes in backend), drag from the
list, history persistence across browser restart (own
restore concept). Go/no-go unchanged: **GO for
alpha preparation, no-go for tag/release.** Next
step: update final backup, then Nils' playtest
per `docs/PLAYTEST.md`.

## Package AT: Corrupt Stores Honest, No Overwrite (20.12.2026, night)

### Prioritization (honest)

Release blockers still need Nils' machine (playtest,
Windows DLL, GitHub CI; version bump only at release). Scan
for the next layer of silent errors found the
data-loss class behind Package AS: corrupt store files read as
empty/defaults and overwritten on next save —
plus a real cross-project leak on the read path.

### Implemented

- **Corrupt spawn claim file leaked on read path:** Package
  AS only excluded it from export; `GET /api/level_spawns`
  (`backend/server.py`) still counted it as “unclaimed” and
  served the legacy cache to the active project. Now:
  `_legacy_spawn_claim` returns `(claim, corrupt_reason)`, only
  missing meta (or meta without claim) keeps legacy assumption,
  corrupt/non-object excludes + log +
  `legacy_spawn_claim_warning`/`warning` in payload (meta
  line shows warning now on parsed path too), and
  claim meta stat is part of response cache key (repair
  invalidates). **QA finding:** Without `index/spawns_parsed`
  `SPAWNS_PARSED_DIR` falls back to cache folder — the
  “base” candidate was then the same legacy file and bypassed
  claim check completely (even with valid foreign claim). Base
  candidate is now appended only if it is not the same
  file.
- **Corrupt custom quest template store:** read as “no
  custom templates” (log only), next save overwrote it
  with only the new template. Now `custom_templates_warning`
  in payload + toast on preset load, non-list form is
  also corrupt, save refuses
  (`CUSTOM_TEMPLATES_CORRUPT`, file untouched).
- **Corrupt custom quest item store:** same pattern —
  clone/delete overwrote it, bundle wrote empty LTX.
  Now `store_warning` in list/clone result, readable mirror
  recovery named (“recovered N item(s) from …”), without readable
  copy refuse clone/delete/bundle
  (`CUSTOM_QUEST_ITEMS_CORRUPT`, file untouched).
- **Corrupt project manifest:** read silently as defaults
  (fake title/version/entry points in project list), next
  `save_manifest` overwrote with defaults. Now
  `manifest_warning` in project summary + warning line in
  project list, non-object manifest logs, `save_manifest`
  refuses with named reason (POST reports honest 500 instead of
  fake success; file untouched).
- **Fake-ok fallbacks:** Missing services for custom items/
  campaign templates/spawn catalog answered `ok:true` with
  empty list — now honest 503 like item template
  endpoint. Handbook honesty section extended.

### Visual inspection

Headless Chromium (Playwright, SwiftShader), isolated copy
of tracked files (`git archive`) outside the repo,
no mount (first-run wizard expected), corrupt fixtures only
in scratch (legacy claim + legacy spawns, template/item
store, project manifest), server only 127.0.0.1:8813, then
stopped. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-at/`.

- First QA run caught same-dir bypass: `foreign_spawn`
  was served despite warning → fixed, second run
  `spawn_names: []` + `legacy_spawn_claim_warning` named.
- Campaign templates: 4 builtins + `custom_templates_warning`,
  toast visible in screenshot (`02`); custom items `count: 0`
  + `store_warning`, clone refused
  (`CUSTOM_QUEST_ITEMS_CORRUPT`); `/api/projects`: `projqa` with
  `manifest_warning`, other projects `null`.
- All four corrupt fixtures byte-identical after
  (nothing overwritten), handbook text present.
- 0 page errors, 0 responses ≥400. Honest: project warning line
  checked via test pin, not in screenshot (wizard
  covers project list); toast fired via same
  `showStudioToast` path preset load uses.

### Tests

New `tests/test_paket_at_corrupt_stores.py` (14 tests):
claim missing/corrupt/non-object/valid/without claim against
real backend, same-dir bypass as integration test via
`dispatch_inprocess_request` (corrupt + foreign claim serve
no spawns), template/item store corrupt (warning, save/
clone/delete refusal, file untouched), mirror recovery
named, manifest corrupt (summary warning, save refusal,
file untouched) + missing manifest unchanged, wiring pins
(frontend warnings, no fake-ok fallbacks). Full suite:
832 → **846 green** (1 env-gated skip, `unittest discover`,
`TMPDIR` in workspace), Node syntax checks for all
`frontend/*.js` clean. Ruff not installed here
(CI checks).

### Open items / next step

Unchanged Blocker 1 (playtest on Nils' installation, now
incl. corrupt claim/template/item/manifest files on
real installation), Blocker 2 (DLL rebuild), Blocker 3
(version bump), Blocker 5 (GitHub CI). Still open, by design:
group hierarchy, dialog editor depth + spawn catalog
(need base configs), trash/originals rotation (Nils'
decision), global stores (migration), mesh edge align
(bounding boxes in backend), drag from the list,
history persistence across browser restart (own
restore concept). Go/no-go unchanged: **GO for
alpha preparation, no-go for tag/release.** Next step:
update final backup, then Nils' playtest per
`docs/PLAYTEST.md`.
## UI Cleanup Black/Yellow (20.12.2026)

Nils' requirement: clean up UI, black/yellow like the GitHub page,
template `frontend/assets/anomaly_studio_banner_yellow_black.png`.
Tab view, language, features and APIs unchanged.

- New presentation layer `frontend/studio_cleanup.css`
  (loaded last): near-black surfaces
  (`#050505`/`#0a0a0a`/`#111111`), signal yellow `#f7c500` only for
  active tabs, primary actions, selection, focus and important
  status; neutral grays for everything else. Blue/green/
  violet action surfaces in header, 3D toolbar and
  inspector rolled back to black/yellow/gray.
- Banner reused: crop of yellow-black banner
  as brand mark in header, subtle hazard line under header like in the banner.
- Hierarchy: tabs as one grouped bar, export as sole
  yellow primary action in header, secondary actions neutral,
  badges/status toned down, focus rings in yellow,
  consistent radii/spacing/scrollbars.
- 3D toolbar now in layout flow instead of over the map
  (no more clipped third row), scrolls when needed.
- Console reduced from 185 px to 132 px (collapse and
  drag unchanged), gives workspace height back.
- Small windows: at 1024×700 narrower sidebars, tabs in
  own scrollable row, tech-demo badge hidden,
  toolbar limited and scrollable; desktop layout unchanged
  in structure.
- Verification: Playwright headless, all five tabs plus
  1024×700 before/after under
  `~/workspace/your_files/ui-cleanup-2026-12-20/`, 0 page errors.
  Full suite: **846 tests green** (1 env-gated skip),
  `node --check` for all `frontend/*.js` clean.
- Open: some inline colors in rare dialogs/modals
  still blue/green; duplicate undo/redo (header + inspector)
  intentionally not removed because both workflows are used.
  No push, no tag.

## Modular Responsive UI System (20.12.2026)

Nils' requirement: window and sizes must fit, complete
adapted modular system for later extensions,
responsive from 4K to 720p. Tab view, features, language
and APIs unchanged, black/yellow design.

State (Playwright, 3840×2160 down to 640×800, all tabs):
- At 4K font and panels felt lost (fixed 310/350 px,
  13 px font on 3840 px width).
- At 1280×720 only 438 px workspace height remained (header wrap
  plus console), inspector buttons ran off to the right.
- At 640 px width sidebars were not full width and the
  story viewport 2882 px tall; asset tab had overflowing
  code element at 720p.

Implementation: new layer `frontend/studio_design_system.css`
(loaded last), docs `docs/UI_DESIGN_SYSTEM.md`.
- Tokens (`--ds-*`): colors, spacing, radii, shadows,
  typography, control height, panel widths with min/max.
- Layout primitives: app shell (100dvh), sidebar/inspector
  (token width, resizable, inner scroll), viewport fills remainder.
- Components: buttons, tabs, badges, inputs, lists, toolbars
  (wrap + scroll), blueprint nodes, dialogs (viewport fit,
  inner scroll), console height-limited.
- Breakpoints: ≥2560 (QHD/4K, larger font/panels),
  1920–2559, 1440–1919 standard, ≤1439 compact,
  ≤1024 720p class (panels 215/240 px, tabs scrollable row,
  console ≤30dvh), ≤760 stacked (panels full width,
  viewport 52dvh).
- Extension rules in UI docs: new panels inherit sizing,
  scrolling and breakpoints; colors only via tokens.

Verification: Playwright headless all tabs at 3840×2160,
2560×1440, 1920×1080, 1600×900, 1280×720, 640×800 plus
settings dialog at 4K/720p, 0 page errors, no horizontal
scroll in main layout (scrollWidth == viewport width),
screenshots `~/workspace/your_files/ui-modular-2026-12-20/`
(before/after). Full suite: **851 tests green** (1 env-gated
skip, +5 new design-system tests), `node --check` clean.
No push, no tag. Open: some inline colors in rare
JS dialogs are overridden by token rules but not removed from
JS.

## UI Redesign (20.12.2026)

After Nils' criticism (“still doesn't look good”, design requirement not too
strict) a layout plan was created first then implemented:
`frontend/studio_redesign.css`/`studio_redesign.js` as new, rollback-capable
layer. Calm graphite, yellow sparingly, single-line header, grouped
toolbar, inspector sections, console as status bar. Tabs, features
and APIs unchanged. Verification: Playwright screenshots of all tabs at
1920×1080 and 1280×720 (`~/workspace/your_files/ui-redesign-2026-12-20/`),
0 page errors, full suite 851 tests green (1 skip), `node --check` clean.
Open: quest toolbar not yet grouped, some
inline colors in rare dialogs remain overridden instead of removed.


## UI Color Palette Graphite/Concrete/Olive/Petrol/Amber (20.12.2026)

Nils set the palette: graphite `#292D30` (base surfaces),
concrete `#777873` (concrete look/edges), olive `#51583B` (zone/selection),
petrol `#174B50` (tech/info), amber `#C58A3A` (primary action,
focus, warning). All design tokens and legacy inline colors in
HTML/JS/CSS switched to these anchors and derived shades;
no garish yellow, no blue/green/teal outside the
palette (3D gizmo axes excepted). Text contrast WCAG AA
(body text 11.1:1, secondary 7.0:1, smallest text 5.0:1 on graphite).
Tabs, features, APIs, EternalPainModding icon and responsive
4K–720p unchanged. Verification: Playwright screenshots of all tabs
at 1920×1080 and 1280×720
(`~/workspace/your_files/ui-palette-2026-12-20/`), 0 page errors,
full suite and `node --check` see commit. No push, no tag.

## Quest Toolbar Groups + UI Polish (20.12.2026)

Quest/story toolbar grouped like the 3D toolbar:
Nodes, Check (validation/pre-flight), Layout (auto-layout),
History (undo/redo), Export (export quest, amber primary) and
More overflow (grid snap, align to grid, export all custom, quest
logic guide, item cloner, auto-start, reset graph). One calm
row at 1920×1080 (labels/badge hidden below 2100 px),
horizontal scroll at 1280×720 like the 3D toolbar. Active
states olive, status petrol, primary/focus amber. Only
existing nodes moved, no IDs/handlers/APIs changed,
no feature removed. Polish: sub-tab active state,
empty states, disabled/pressed states, spacing.
Verification: Playwright all tabs 1920×1080 + 1280×720 incl.
open More menu, 0 page errors, screenshots
`~/workspace/your_files/ui-polish-2026-12-20/`; tests and
`node --check` see commit. No push, no tag.
Open: some inline colors in rare dialogs remain
overridden instead of removed from code; quest toolbar scrolls horizontally at
720p (export/More then reachable via scroll).

## EXE/Linux Launcher Review (20.12.2026)

Reviewed: `launch_anomaly_studio.sh/.bat`, native launcher sources
(`tools/native_launcher_linux64.c`, `tools/native_launcher_win64.c`),
release builder (`cli/build_releases.py`), `backend/fast_cform.dll`,
`backend/libfast_cform.so`, `backend/native/libxr_unpack.so`.

Findings:
- **No `AnomalyStudio.exe` and no `tools/win_runtime/` in repo**
  (gitignored, only on Nils' machine). A fresh clone cannot build
  the Windows archive; the builder reports that honestly.
  The EXE itself could not be analyzed or run here.
- **`backend/fast_cform.dll` is outdated**: PE32+ x86-64, 150 KB,
  but 6 packer exports missing (`pack_f32_s8/u8/s16`,
  `pack_indices_local_u16`, `pack_positions_u16_blocks`,
  `pack_indices_delta_varint`); `tools/build_fast_cform.py --verify`
  fails. Consequence: Windows uses slower legacy payloads.
  Rebuild on Windows before 0.2. Linux `.so` verified OK.
- **Linux archive builds and starts**: 3.11 MB, unpacked server
  smoke test PASS, native launcher `--web` returns HTTP 200,
  shell launcher returns HTTP 200. GTK self-test without display
  honestly skipped.
- **Linux launcher left orphan server behind** and always reported
  exit 0; `system("xdg-open ...")` replaced. Fixed: signal handler
  terminates and waits on child, server exit code propagated.
- **Shell launcher killed foreign processes** via `fuser -k` on the
  port and reported success even on health timeout. Fixed: port
  in use = honest error, timeout/start abort = exit 1,
  python3/curl check, stale version string removed.
- **Windows launcher source**: no error dialog, browser opened
  even with dead server, port was forcibly overwritten. Fixed:
  MessageBox on start failure, process alive check before browser,
  existing port kept. Still open (verifiable only on Windows):
  ANSI paths (`GetModuleFileNameA`, Unicode paths break),
  fixed 1.2 s sleep instead of health check, server runs as orphan after
  launcher exits, no signing.
- **Batch launcher** started missing EXE silently.
  Fixed: existence check with error message, CRLF.
- Native binaries: `libxr_unpack.so` still without source/hash docs
  (known); SHA256 on 20.12.2026: fast_cform.dll
  `9a5c3ef7…ba8f`, libfast_cform.so `26cee8f9…0df3`,
  libxr_unpack.so `264d911c…eb22`.

Recommendation release builds: build Windows EXE + embedded runtime in CI
instead of only on Nils' machine, rebuild DLL and export-verify
as gate, sign launcher, health check instead of sleep, Unicode API
in Windows launcher. No push, no tag.

## SDK Viewer Fix (20.12.2026, Nils: “the SDK gets it right”)

Implemented per `sdk-viewer-analyse-2026-12-20.md` and
`viewer-regression-011-2026-12-20.md`:

- **P0 color:** Atlas LUT ×1.38 and detail/building LUTs removed,
  sRGB output + ACES tonemapping, editor lights reduced.
- **P0 honesty:** Missing atlas textures are amber/concrete
  checker instead of beige camouflage, counted in `X-Studio-Atlas`
  header and reported via toast. FPS below 1 means `<1 FPS (ms)`.
- **P0 plain:** Real view mode with category colors, no
  neon vertex colors; terrain shader material is swapped.
- **P1 terrain shader:** Color map × RGBA mask × four detail
  textures in GPU shader with normalized weights instead of
  splat PNG baking (splat remains fallback without terrain set).
  Detail mapping is fallback default; `shaders.xr` not
  parsed yet — honestly open.
- **P1 alpha truth:** `.thm` sidecar (chunk 0x0812,
  flBinaryAlpha/flHasAlpha, detail/bump names) beats
  filename heuristic, which is fallback only without `.thm`.
- **P1 atlas:** 256 px tiles (4096 px pages) instead of 128 px,
  cap accounting still honest.
- **P2 vegetation/LOD:** Tree thinning via hardcoded regions
  and hash removed — all trees. MT_LOD (mtype 6) included with
  transform instead of silently dropped. Distance LOD
  stages and wind shader remain open.

Open / verifiable only with Nils' real installation:
color appearance with full base textures, detail textures
from base Anomaly (missing in New-Levels test data, substitute
colors apply), tower/tree textures, FPS on the APU.

## NPC/Item Meshes in Viewer (2026-12-20)

- Finding: Promzone base mesh paths were correct, but base OGFs
  missing in New-Levels test data; fallback was only a pale
  wire cage, base looked empty. Campfire had no mesh path
  and fell back to wrong default box.
- Fix: Visible role placeholders (humanoid silhouette for NPCs,
  crate/sleeping bag/workbench/campfire for items) with role label,
  immediately visible and replaced by real OGF once it loads.
  Missing meshes keep silhouette + label instead of invisibility.
  Campfire now uses `dynamics/campfires/fireplace_1.ogf`.
- Verification: screenshots `npc-item-meshes-2026-12-20/`, 878 tests green.
- Open: Real base meshes verifiable only with Anomaly installation/download;
  placeholders are editor markers, not game assets.

## Real-Data Test Against Anomaly 1.5.3 (2026-12-20)

Setup: real installation (17 GB unpacked, MD5-verified) plus
New-Levels addon via symlink combination as `anomaly_path`,
server only 127.0.0.1:8780, project `prom_station_base`.
Screenshots: `real-data-test-2026-12-20/` (11 images).

- **Texture coverage:** Promzone atlas missing=0 (589 textures,
  3 pages; before 409/604 missing without base data). Garbage
  (l02_garbage) missing=0 (274 textures, 2 pages). No
  checkerboard in level atlases anymore.
- **Viewer:** Trees green textured instead of gray, terrain pale beige
  instead of neon, plain clearly distinguishable. Garbage trees white first,
  green after texture load time (screenshot too early = loading state).
  Station area stays very dark/black (real texture, not
  checker). Terrain details still fallback defaults
  (`shaders.xr` unparsed).
- **Base meshes:** NPC OGFs load for real (stalker_neutral variants
  1.5–1.8 MB payload), figures visible instead of placeholders;
  item OGFs (box, instrument, equipment case, sleepbag) return
  200. Campfire still shows checker box in close-up —
  open to verify. Placed objects small from distance; rings
  visible.
- **Performance (headless/SwiftShader, not APU):** server start
  ~45 s (indexing 17 GB), Promzone geom payload 65 MB in
  12.2 s cold, Garbage 47 MB in 4.5 s, atlas pages 2.7–28.6 MB,
  level load in browser ~47–49 s, RSS server up to ~1.8 GB after
  two levels. No page errors.
- **Bug found+fixed:** Test
  `test_missing_smart_errors_missing_npc_does_not` was not isolated from
  local settings — with real installation the
  config index resolved the NPC correctly and the test failed. Config index
  mocked in test.
- Open: FPS/colors on Nils' APU, campfire checker, black
  station area, base never run in engine.

## Black Station Area + Campfire Checker (2026-12-20)

- **Black area = hole, not material:** Pixels exactly
  scene background (0x202326), textured and plain identical.
  Cause: geometry budget. Textures were sorted by index count
  descending; tree/LOD meshes (mtype 6/7/11) ate the
  24M index cap alone (Promzone total 35.4M indices), small
  building textures (roof/floor/walls) dropped entirely, terrain
  under building cut out engine-side → background.
  Fix: static (mtype 0/2) budgeted first, vegetation/LOD
  fills remainder; within class small textures first.
  Cap-discarded draws/indices now counted in stats/header
  instead of only logged (atlas missing=0 masked the hole).
- **Campfire:** Two bugs. (1) Placed campfire carried ecolog NPC mesh in state:
  empty `mesh` silently became
  `stalker_ecolog.ogf` via placement default.
  Fix: explicitly empty mesh stays
  empty (placeholder), only missing key keeps NPC default. Base
  reapplied under combined mount, state now carries
  `dynamics/campfires/fireplace_1.ogf`. (2) Amber checker box was
  level geometry from stale atlas disk cache (addon data) without
  mount binding, stats still reported missing=0. Fix: atlas
  cache key includes mount version (v13), missing stats as sidecar
  honest on cache hit too.
- **Side finding flora alpha:** Some flora `.thm` without alpha flags
  despite bimodal DDS cutout rendered as black cards
  (acacia 69% black pixels). Flora name hint now sets
  missing flag, bark/trunk stay opaque.
- Tests: `tests/test_station_campfire_fix.py` (7 new).
  Screenshots: `station-campfire-fix-2026-12-20/`.
- Open: cap still discards vegetation geometry on large
  levels (now counted honestly); FPS/APU and engine run of
  base unverified.

## UI Overlap + List Navigation (20.12.2026)

- **Header overlap cause:** Iteration-2 grid (`auto 1fr auto`)
  overrode ≤1024 px wrap rules; right auto column kept
  min-content width and overlapped scrolling nav
  (1024×700: Project/Core/Export/EN/tabs collided).
- **Fix:** grid areas, ≤1400 px two rows, project ellipsis,
  export amber primary, icon top left removed. Ultrawide
  breakpoints 21:10 and 3:1 with panel clamps.
- **Lists:** Spawns (Promzone 975) default 7 groups collapsed
  + 8 chips, 0 flat rows; levels Base/Addon/Unavailable;
  OGF/LTX folder groups; quests tasks/conditions/actions;
  dialogs ID prefix; tips/particles cap 100 + show-more.
  Placed objects already search/groups/optgroup.
- **Verification:** Playwright 1024×700, 1280×720, 1920×1080,
  2560×1440 all tabs + 3440×1440, 0 page errors, no
  horizontal scroll (scrollWidth = viewport). Headless
  screenshot timeouts at map canvas/5120 documented, layout
  checked via rect measurement. Screenshots:
  `ui-overlap-fix-2026-12-20/`.
- Building hide/floors (Nils question, not built):
  feasible via Three.js clipping plane (Y cut + slider) or
  visibility per draw group (mtype static); roof-only needs
  geometry classification that does not exist yet.

## Tutorial Shot Fixes: Ghost Mesh, F Framing, Zoom (20.12.2026)

- **Personal box invisible:** `equipment_box_01_case.ogf` is an
  intentionally invisible ghost mesh (`glow/glow_ghost`, alpha 0
  on 100% of pixels, `models\model_aref`). Editor discarded with
  blanket `alphaTest: 0.1` all fragments and removed role
  placeholder after “successful” load. Fix: flag ghost visuals
  (`invisibleVisual`), keep placeholder, do not hide spawn marker,
  OGF viewer/ghost show amber wireframe,
  `alphaTest` only for aref shader. Engine mesh/section unchanged
  (in-game interaction proxy; visible prop possibly separate).
- **F framing:** Distance from rendered object bounds + FOV instead of
  fixed ~20 m; single NPC/item now frames at ~4 m, view direction
  unchanged, minimum elevation against ground-level shots.
- **Zoom:** Wheel dolly damped (`zoomSpeed 0.9`), min 0.4 m /
  max 2500 m, dynamic near plane (Package AD) keeps close-ups
  unclipped. Verified: 288.4 m → 275.4 m per wheel step.
- **Selection:** Cage as clean amber edges (LineSegments) instead of
  wireframe triangles, ring amber, gizmo size 0.85 → 1.15,
  OGF material without metalness (NPCs less dark).
- Tests: `tests/test_tutorial_shot_fixes.py` (5 new).
- Tutorial screenshots retaken (shot plan), PDF only after
  Nils' approval. Open: NPC T-pose (no bone posing), base never
  run in engine, FPS/APU unverified.

## Merc Base + Living Promzone Ecosystem (20.12.2026)

- Location prom_12 “Gas station” (-17.5,-28.7,-334.5), 381.8 m
  south of station base. Collision check against New Levels
  0.53: Redemption uses prom_1/5/6/7/8/10/15, prom_12 referenced by
  no quest/dialog/script; 35 own
  `prom_merc_*` IDs against 8,401 external IDs, 0 collisions.
  Registration additive DLTX, no file overwritten.
- Base: commander/medic/trader/guards/fighter/patrol
  (route gas station → wagon camp → center → station outpost),
  4 repeatable quests, dialogs EN/RU, faction killer.
- Ecosystem garbage density (normal PC, not APU-optimized):
  simulation squads prom_11 (bandit vs loner, hangar pattern),
  prom_12 (merc), prom_13/14 (radar, contested), roaming props
  killer=1, mutant lairs unchanged. Respawn via simulation.
- Export gate green (88 references, 0 unresolved), 18 files,
  MO2 zip deterministic. Docs `docs/promzone-merc-base.md`.
- Open honestly: never run in engine, DLTX merge/beh long route/
  faction relations/balancing unverified, playtest from 25.12.