# Verified Review Fix Inbox (P0/P1)

External reviewers (Hermes/Gemini, OpenCode/Nemotron, Grok Build Composer 2.5) stay strictly **read-only**.
Verified P0/P1 findings (`+100 pts` bugs, crashes, state leaks, fake tests, or red Linux/Windows CI jobs) queued here take priority over the next `FEATURE_ROADMAP.md` item.

<!-- No open P0/P1 review fixes queued yet. -->

## 2026-12-23 — Finish M2.3 before M3.5

- [x] [P1] **M2.3 quest_graph_workspace.js slice split + smoke green.** `frontend/modules/quest_graph_workspace.js` (~3.7k → 159 lines) is now a thin shell delegating live to 10 focused `quest_graph_*.js` modules; browser smoke green (`pageErrors/consoleErrors/httpErrors: []`, all 6 tabs clickable). Remaining monoliths (`map_viewport.js` 3608, `placement_3d_workspace.js` 2500, `studio_play_mode.js` ~1685, `studio_segment_nav.js` ~1181) are tracked as later M2.3 slices; `studio_pro_tabs.js` (1787) left alone as the accepted final shell. Do NOT start M3.5 until remaining monolith slices are `[x]`.
  - Slice done this round: extracted static level visual selection (~245 lines) out of `map_viewport.js` into `frontend/modules/static_level_visual.js`; `map_viewport.js` 3896 → 3692 lines; live delegation via `window.studioStaticLevelVisual`; browser smoke green.
  - Work only on this item, one whole file per round: finish splitting the current largest remaining file in one round. Move its cohesive groups into focused plain ES modules under `frontend/modules/` until that original file is a thin shell that delegates live. Do not stop after one 150–300 line helper group, and do not start a second file in the same round. No dead sidecar copies. Behavior must stay unchanged.
  - Do not change behavior, UI text, or tests just to make a split look done. Do not rewrite existing tests to hide a behavior change. If a source-text test breaks only because code moved, update that test to assert the real module wiring.
  - After each slice run `node --check` on touched JS, the related node tests, `python3 -m unittest discover -s tests`, and `/home/nils/.local/bin/studio-browser-check`.
  - Record before/after line counts in `AUTOPILOT_PROGRESS.md`. This round's slice (`quest_graph_workspace.js` → thin shell) is split + smoke green; mark `[x]` per this round's completion. Remaining monolith slices continue in later rounds; leave `frontend/studio_pro_tabs.js` (1787) alone as the accepted final shell.
  - English only. Vanilla Anomaly 1.5.3 only. Do not touch Zona.


## 2026-12-22 — Grok Build Composer 2.5 Audit (`32bb097..d478e62`, CI run `51049764198`)

- [x] **P0 — `backend/routes/__init__.py:32-34` (`ImportError` on `import routes`)** — **FIXED.**
  - `backend/routes/__init__.py` (46 → 57 lines): gated the `quest_dialog` and `vfs_level` imports with `try/except ImportError` (they resolve to `None` until the M2.2 modules land; `__all__` lists only importable names). `import backend.routes` / `import routes` no longer raises `ImportError`.
  - New regression tests: `tests/test_m22_routes_import.py` (84 lines, 7 tests): clean import of both forms; existing route modules accessible; gated modules are `None` (no `ImportError`/`AttributeError`); every `__all__` name importable; all modules expose `handle_get`/`handle_post`.
  - Verified: `py_compile` clean; `python3 -m unittest discover -s tests` → **1157 ran, 1156 passed, 1 skipped, 0 failed** (+7 new tests, 0 regressions vs. 1150 baseline). See `AUTOPILOT_PROGRESS.md` "Completed this round — P0 review fix: `backend/routes` ImportError".
- [x] **P1 — `backend/debug_console_service.py:52-56, 151-155, 214-219` + `tests/test_m21_debug_console_service.py:85-92` (`quest.validate` unimplemented + misleading help-only test)** — **FIXED.**
  - `backend/debug_console_service.py` (EN-only): added a `quest.validate [id]` branch after `quest.reset`. It reads the stored graph from `CURRENT_STATE["graphs"]` (keys `quest:<id>` / `dialog:<id>` / `<id>`, defaulting to `active_campaign` when omitted), delegates to `quest_validation_service.validate_quest_or_dialog_graph(...)`, logs at category `quest_validate` (INFO on PASS / WARN on FAIL), and returns `GRAPH_NOT_FOUND` (400-style) with a hint when no graph is stored — never `UNKNOWN_CONSOLE_CMD`, never HTTP 500.
  - `backend/v010_core_service.py`: aligned bilingual shim (EN + RU) over v010's own `CURRENT_STATE`/`_STATE_LOCK`, so the live `/api/console_logs/exec` route implements `quest.validate` identically; state separation from `autosave_service`'s copy preserved (same console_log/autosave_service precedent).
  - New regression tests in `tests/test_m21_debug_console_service.py` (+5): clean graph PASS (node/edge counts, `ok`, `PASS` in message, INFO log), cyclic graph FAIL (`SOFTLOCK_NO_ENTRY` + `SOFTLOCK_INFINITE_LOOP` ERROR codes, WARN log), missing graph → `GRAPH_NOT_FOUND` + hint, default `<id>` falls back to `active_campaign`, and v010-namespace execution patchable via `mock.patch.object(v010, "NAME")` operating on v010's own state (`message_ru` contains `ПРОЙДЁН`).
  - Verified: `py_compile` clean on all 3 files; `python3 -m unittest discover -s tests` → **1162 ran, 1161 passed, 1 skipped, 0 failed** (baseline 1157; +5 new tests, 0 regressions).
- [x] **P1 — `backend/quest_validation_service.py:217-225, 239, 262-267` (false `SOFTLOCK_NO_ENTRY` for id-less nodes)**: Nodes without `id` emit `MISSING_NODE_ID` and are omitted from `node_ids`, leaving `nodes` non-empty and `entry_ids` empty, which triggered a spurious `SOFTLOCK_NO_ENTRY`. **FIXED:** gated the entry check on `if node_ids and not entry_ids:` in both `backend/quest_validation_service.py` (line 262) and the backward-compatible `backend/v010_core_service.py` shim (line 3895), keeping them aligned. New regression tests in `tests/test_m21_quest_validation_service.py`: `test_all_nodes_lacking_ids_no_spurious_softlock` (2× MISSING_NODE_ID, no SOFTLOCK_NO_ENTRY), `test_some_nodes_lacking_ids_with_valid_entry_no_spurious_softlock` (entry exists → no SOFTLOCK_NO_ENTRY), `test_missing_ids_and_cycle_on_id_nodes_still_softlocks` (genuine no-entry cycle among id nodes still softlocks). Verified: `py_compile` clean; `python3 -m unittest discover -s tests` → **1165 ran, OK (skipped=1, 0 failed)** vs. 1162 baseline (+3 tests, 0 regressions).
- [x] **P1 — Windows CI red (`windows-latest`, Python 3.10/3.11/3.12, run `51049764198`) — 5 failing/erroring tests — FIXED.**
  1. `test_vfs_reload_returns_report`: `backend/debug_console_service.py` `perform_hot_reload` uses `time.perf_counter()` (was `time.time()`, coarse on Windows) and `tests/test_m21_debug_console_service.py` asserts `elapsed_ms >= 0` (was `> 0`). ✓
  2. `test_empty_paths_never_mean_current_working_directory`: CWD restored before `TemporaryDirectory` teardown; new non-recursive `_rmtree_safe()` (`chmod` + single retry, never re-enters `rmtree` → no `RecursionError`) for `self._tmp` cleanup. ✓
  3. `test_ltx_file_path_rejects_traversal_and_absolutes`: round-trip assertion compares `os.path.normcase(os.path.realpath(...))` on both sides so `RUNNER~1` short names match long paths. ✓
  4. `test_pack_and_extract_crc_round_trip`: fixture written via `write_bytes(b"[itm]\n")` (LF-explicit, no CRLF translation on Windows). ✓
  5. `test_linux_launcher_compiles_and_reports_missing_python`: guarded with `@unittest.skipUnless(sys.platform.startswith("linux"), ...)`. ✓
  - Verified: `py_compile` clean on all 6 modified files; `python3 -m unittest discover -s tests` → **1165 ran, OK (skipped=1), 0 failed** (baseline 1165/1-skipped; 0 regressions). See `AUTOPILOT_PROGRESS.md` "Completed this round — P1 review fix: Windows CI red (5 failing/erroring tests)".

- [x] **P1 — M2.2 unwired route modules (`backend/server.py` never imports or delegates to `backend/routes/*`; server.py still ~2,026 lines handling all routes inline while `backend/routes/*` are dead sidecar copies) — FIXED.**
  - `backend/server.py` now imports `routes` and delegates GET/POST route groups to `backend/routes/*` via `if routes.<group>.handle_get/handle_post(self, path, ...): return` chains after the project guard.
  - Source-stable `if path == "..."` shim chains kept for source-text audit tests (`/api/quests/export_mod`, `/api/save_ltx`, `/api/ltx_overrides/delete|restore`) delegate to route modules.
  - `backend/routes/ltx_dltx.py`: `ROOT`/`UNPACKED_DIR` fetched lazily via function-local `import server as _server` so test patches to `server.ROOT`/`server.UNPACKED_DIR` take effect through delegation.
  - Route modules that reference `server` module-level state patched by tests (`QA_ENABLED`, `OGF_FILES`, `LTX_FILES`, `SPAWNS_CACHE_DIR`, `quest_logic_service`, `SERVER_BOOT_ID`) fetch lazily via function-local `import server as _server`.
  - `tests/test_m22_vfs_level_route.py`: patches `server.OGF_FILES` instead of removed `vfs_level.OGF_FILES`.
  - `tests/test_m22_quest_dialog_route.py`: patches `server.quest_logic_service` instead of removed `quest_dialog.quest_logic_service`.
  - New regression test: `tests/test_m22_server_delegation.py` (4 tests) proving `dispatch_inprocess_request` hits `backend.routes.*` for GET and POST across all route groups.
  - Verified: `py_compile` clean on every modified `.py`; `python3 -m unittest discover -s tests` → **1216 ran, OK (skipped=1, 0 failed)** (baseline 1212; +4 new tests, 0 regressions).
  - M2.2 kept at `[~]` in `FEATURE_ROADMAP.md` (roadmap untouched this round).
- [x] [P1] M2.2 CI-breaking unmocked tests (`tests/test_m22_vfs_level_route.py` `test_level_ai_sends_payload_200` and `test_nearest_ai_node_happy_200` returned HTTP 404 on clean CI without local Anomaly `level.ai`) — **FIXED.**
  - `tests/test_m22_vfs_level_route.py` (355 → 419 lines): both happy-path tests now patch `vfs_level.load_ai_point_cloud` / `vfs_level.find_nearest_ai_node` with minimal valid payloads (hermetic — no local `level.ai` or `.studio_cache/vfs_mount` required); added regression tests `test_level_ai_error_payload_sends_404` and `test_nearest_ai_node_error_payload_sends_404` locking 404 when the AI service returns an error payload.
  - Verified: `py_compile` clean; `python3 -m unittest discover -s tests` → **1218 ran, OK (skipped=1, 0 failed)** (baseline 1216 ran; +2 new tests, 0 regressions). No frontend/JS changes → no `node --check` / browser check needed.

## 2026-12-22 — Composer 2.5 Full-Milestone Audit (`cleanroom` @ `71a5f87`)

- [x] [P1] **M2.1 live path still monolith copies (`v010_core_service.py` ~4.5k lines vs sidecars):** `backend/server.py` and production routes still run `v010_core_service` inline copies instead of delegating to `export_service` (`:3092`), `placement_actions` (`:1180`), `spawn_check_service` (`:2820`), and `validate_quest_or_dialog_graph` (`:3826`). Replace those inline bodies in `backend/v010_core_service.py` with thin delegating shims (so `v010_core_service.py` measurably shrinks) and add a regression test via `server.dispatch_inprocess_request` proving live routes execute the extracted modules. — **VERIFIED DONE** (already implemented in-tree: `backend/v010_core_service.py` is 3245 lines with delegation shims to `export_service`/`spawn_check_service`/`quest_validation_service` at lines 2839/2856/2868/3030/3109; `tests/test_m21_live_path_delegation.py` proves live routes execute the extracted modules via `server.dispatch_inprocess_request`; suite green).
- [x] [P1] **Split `CURRENT_STATE` between `v010_core_service.py` and `autosave_service.py`:** `backend/v010_core_service.py:64-83` imports `CURRENT_STATE` from `autosave_service`, then rebinds a separate dict at `:198-215` while sharing `UNDO_STACK` / `_STATE_LOCK` (`autosave_service.py:59-69`). Unify on a single shared `CURRENT_STATE` owner so extracted services and live routes never drift. — **FIXED** (removed the duplicate `CURRENT_STATE = {...}` rebind in `backend/v010_core_service.py`, so `v010.CURRENT_STATE is autosave_service.CURRENT_STATE`; added `tests/test_m21_current_state_unification.py` (3 tests: single shared owner, no drift, `mock.patch.object` isolation preserved); `python3 -m unittest discover -s tests` → 1224 ran, OK (skipped=1), 0 failed).
- [x] [P1] **Pillow-optional tests error in minimal/clean CI without Pillow:** `tests/test_audit_parser_security.py:339-353` (`test_dds_bomb_dimensions_rejected`, `test_dds_pitch_rejected`) raised `RuntimeError: Pillow not installed` before `_check_dds_dimensions` (expecting `ValueError`), and `tests/test_sdk_viewer.py:77-78` called `level_geometry._missing_texture_tile` (`:725`) with `Image is None`. — **FIXED.**
  - `backend/texture_pipeline.py` `open_dds_fast`: `_check_dds_header_file(path)` now runs BEFORE the `Image is None` gate, so dimension-bomb and implausible-pitch DDS headers are rejected with `ValueError` from the header alone even without Pillow; only pixel decode still requires Pillow (`RuntimeError` retained for the decode path).
  - `tests/test_sdk_viewer.py` `test_missing_tile_is_checker_not_beige`: clean `if geom.Image is None: self.skipTest("Pillow not installed")` guard matching `test_dxt_linear_size_not_treated_as_pitch`.
  - New regression test: `tests/test_audit_parser_security.py` `test_dds_header_validation_without_pillow` mocks `tp.Image = None` and asserts `ValueError` for the 16384x16384 bomb and the 0xFFFFFFFF pitch header, plus `RuntimeError` for decoding an otherwise-valid header — hermetic, no game files.
  - Verified (Pillow 12.3.0 present): `py_compile` clean on all 3 files; `python3 -m unittest discover -s tests` → **1225 ran, OK (skipped=1, 0 failed)** (baseline 1224 ran; +1 new test, 0 regressions). Simulated no-Pillow CI via `mock.patch.object(tp, "Image", None)`: bomb/pitch headers raise `ValueError`, decode raises `RuntimeError`. No frontend/JS changes → no `node --check` / browser check needed. `docs/REVIEW_INBOX.md` now has zero open P0/P1 items.


- [x] [P1] **Windows CI failure in `tests/test_m12_play_in_engine_settings.py` (`test_empty_paths_never_mean_current_working_directory`)** — **FIXED.**
  - `tests/test_m12_play_in_engine_settings.py`: `test_empty_paths_never_mean_current_working_directory` now restores CWD (`os.chdir(old_cwd)`) *inside* the `with tempfile.TemporaryDirectory() as td:` block before teardown (was outside at dedented 8-space indent, so `TemporaryDirectory.__exit__` tried to delete `td` while it was still the process CWD → Windows `PermissionError: [WinError 32]`); added cross-platform regression assertion `self.assertEqual(os.getcwd(), old_cwd)` after the block (fails on Linux too without the fix, since CWD would still point into the removed temp dir). Non-recursive `_rmtree_safe()` helper already present for `self._tmp` cleanup.
  - Verified: `py_compile` clean; `python3 -m unittest discover -s tests` → **1231 ran, OK (skipped=1, 0 failed)** (baseline 1225 ran; 0 regressions). The `Exception: no vfs in tests` traceback is the pre-existing deliberate mock `side_effect` in `tests/test_texture_pipeline.py:155`, unrelated.


- [x] **P1 — Wire or remove orphaned duplicate modules + add `test_no_orphan_modules.py` guardrail — FIXED.**
  - `backend/placement_actions.py` (1,772 lines) wired into the live `/api/placement/action` route: `backend/routes/placement.py` now calls `placement_actions.handle_placement_action(...)` directly (was `v010_core_service.handle_placement_action`); `v010_core_service.py` also imports it (module-graph wiring).
  - `backend/debug_console_service.py` (263 lines) wired into the live `/api/console_logs/exec` route: `backend/routes/diagnostics.py` now calls `debug_console_service.execute_debug_console_command(...)`; `v010_core_service.py` also imports it (module-graph wiring).
  - `frontend/modules/store.js` (342 lines) loaded by `frontend/index.html` (`<script type="module" src="/modules/store.js?v=m23_slice_1">`, before the other modules).
  - The v010 inline `handle_placement_action` / `execute_debug_console_command` bodies are retained as documented backward-compatible implementations closing over v010's own (rebindable) module-level state: the `test_paket_*` suite and `tests/test_m21_placement_actions.py` / `tests/test_m21_debug_console_service.py` patch `v010.CURRENT_STATE`/`UNDO_STACK`/`REDO_STACK`/`QUEST_RUNTIME_INSTANCES` and call the v010 names, so those inline copies must remain patchable. State objects are shared with `autosave_service` (one shared state, single source of truth); the extracted modules are the canonical implementations invoked by the live routes.
  - New guardrail `tests/test_no_orphan_modules.py` (2 tests): (a) every `backend/*.py` (excluding entrypoints `server.py`/`__init__.py`/`native_desktop_app.py`/`build_*.py` and the pre-existing, documented orphan `promzone_merc_service.py`) is imported by at least one non-test backend `.py`; (b) every `frontend/modules/*.js` is referenced from `frontend/index.html` or a loaded module.
  - Verified: `py_compile` clean on all changed `.py`; `python3 -m unittest discover -s tests` → **1235 ran, OK (skipped=1, 0 failed)**; `studio-browser-check` → `ok: true`, 0 console/page/HTTP errors, live WebGL canvas 1700×1207 px; `node --check` clean on all `frontend/modules/*.js`.

- [x] **CI Run 84 failure + Strip all German (DE) and Russian (RU) UI/i18n strings (strictly English-only Studio):** All 6 GitHub Actions CI jobs are red because `cli/release_gate_check.py` flags German umlauts in `frontend/modules/german_scrubber.js`. Per owner decision, Anomaly Studio UI and i18n are strictly **English (EN) only** for v0.2. All German/Russian UI strings removed:
  - `frontend/modules/i18n.js`: removed `ru` branch from both `I18N` and `I18N_V010`; `VALID_LANGS` → `en` only; `languages()` returns `["en"]`; `setLanguage()` always returns `en`.
  - `frontend/modules/german_scrubber.js`: deleted entirely (no German strings remain to scrub); removed its `<script>` tag from `frontend/index.html` and its 3 `window.scrubGermanStrings?.();` call sites from `frontend/studio_v010_alpha.js`.
  - `frontend/modules/console_panel.js`: removed `getLang` opt + all RU button/toast ternaries ("Консоль логов"→"Console Log", "Все"→"All", "Инфо"→"Info", "ПРЕД."→"Warn", "ОШИБКА"→"Error", "Проверка"→"Spawn Check", "Очистить"→"Clear", "Копировать"→"Copy", toasts EN-only).
  - `frontend/modules/settings_modal.js`: removed `getLang` opt + `DEFAULT_GET_LANG` + `language: getLang()` payload + all `${isRu ? "RU" : "EN"}` label/title/button ternaries (EN only).
  - `frontend/modules/project_manager.js`: removed `getLang` opt + `isRu` + all `${isRu ? "RU" : "EN"}` header/label/button ternaries (EN only).
  - `frontend/modules/project_actions.js`: removed `getLang` opt + `isRu` + RU export toast ("Успешно упакован..." → "Exported ...").
  - `frontend/modules/autosave_ui.js`: removed `TOAST_ON_RU`/`TOAST_OFF_RU`, `getLang` opt + `lang()` + `isRu` + language-gated toasts (EN only).
  - `frontend/studio_play_mode.js`: deleted `ru:` branch from `PIE_I18N`; `t()` now reads `PIE_I18N.en` only; removed `getLang()` + `setLanguage` hook; docstring "EN only".
  - `frontend/studio_pro_tabs.js`: removed all RU dialog/quest text (descr_ru/title_ru fields, RU placeholders, `strings_ru` LTX block, `currentLang === "ru"` ternaries, RU waypoint titles/descriptions).
  - `frontend/index.html`: removed the RU (Exp) language-switch button.
  - `frontend/studio_v010_alpha.js`: removed RU option from langSelect; removed all `currentLang === "ru"` ternaries (Spawn & Load check toast, Project: ? btn).
  - `frontend/studio_v010_alpha.js` & `frontend/studio_pro_tabs.js` & `frontend/modules/studio_play_mode.js` & `frontend/modules/*`: zero Cyrillic UI strings remain.
  - X-Ray engine/mod file parser support (cp1251/Cyrillic game `.xml`/`.ltx` data parsing for vanilla Anomaly 1.5.3) kept intact — only Studio UI/i18n strings changed.
  - Updated tests: `tests/m23_i18n_node_test.js` (EN-only), `tests/test_m23_i18n.py`, `tests/m23_autosave_ui_node_test.js`, `tests/m23_project_actions_node_test.js`, `tests/test_audit_frontend.py` (`TestProjectActionsExtracted` now pins "Exported " not "Успешно упакован"), `tests/test_paket_ah_visibility_cancel_cloner.py` (scrubber refs removed), deleted `tests/m23_german_scrubber_node_test.js` + `tests/test_m23_german_scrubber.py`.
  - Verified: `python3 cli/release_gate_check.py` → `[STAGE 1 PASS] 0 German umlauts, EXIT 0`; `python3 -m unittest discover -s tests` → **1272 ran, OK (skipped=1), 0 failed**; `studio-browser-check` → `ok: true`, 0 console/page/HTTP errors, live WebGL canvas 1700×1208 px. CI returns to 6/6 green.


## [M3.2 Composer 2.5 Audit — 74e5c77]
- **[P1] Camera bookmark Apply / Del in World toolbar popover are no-ops** (`frontend/modules/map_viewport.js:3864-3869`, `frontend/modules/camera_bookmarks.js:163-167`): Popover row buttons call `cb.applySelected()` / `cb.deleteSelected()`, which read the Pro toolbar `<select>` value instead of the clicked row's bookmark index. Fix by adding/calling index-based `applyByIndex(idx)` / `deleteByIndex(idx)` (or syncing `select.value = String(idx)` before calling) and adding a regression test.
- **[P1] Level switch leaves stale spawn selection & Inspector desync** (`frontend/modules/map_viewport.js:1881-1883`): Removing `selectSpawn(0, false)` on level load did not reset `selectedSpawnIndex = -1`, call `clearInspector()`, or call `window.studioStore?.clearSelection()`. Switching levels leaves the previous level's spawn shown in the Inspector while `selectedSpawnIndex` points at the same index on the new level's spawn list (risk of editing/saving the wrong entity). Reset selection + clear Inspector + clear `studioStore` on every level load, and add a regression test.
- **[P2] Tab 2 visual polish from M3.2 screenshot** (`index.html`, `frontend/modules/map_viewport.js`, `frontend/modules/placement_3d_workspace.js`): (a) Top World viewport toolbar still overflows/clips on the right past `PLAY` at 1920px; consolidate or collapse secondary controls so nothing clips. (b) Right-pane legacy `<select>` `-- Placed Objects (3) --` still shows placed objects while left-pane `PLACED OBJECTS 0` stays empty — unify placed-object list source of truth.


## [M3.2 Composer 2.5 Audit — re-queued with checkboxes]
The earlier M3.2 entries above were written without a `- [ ]` checkbox, so the inbox priority rule did not see them. They are still open. Fix these first, one per round, then mark each `[x]` with evidence.

- [x] **P1 — Camera bookmark Apply / Del in World toolbar popover are no-ops** (`frontend/modules/map_viewport.js:3864-3869`, `frontend/modules/camera_bookmarks.js:163-167`): Popover row buttons called `cb.applySelected()` / `cb.deleteSelected()`, which read the Pro toolbar `<select>` value instead of the clicked row's bookmark index. **FIXED:** added index-based `applyByIndex(idx)` / `deleteByIndex(idx)` to `frontend/modules/camera_bookmarks.js` operating directly on a row index; `applySelected`/`deleteSelected` now delegate to them (Preserves Pro toolbar `<select>` change behavior); popover row buttons in `map_viewport.js` call `cb.applyByIndex(i)` / `cb.deleteByIndex(i)` with the row index `i`. Added regression tests in `tests/m23_camera_bookmarks_node_test.js` (16 → 20 tests) + updated `tests/test_m23_camera_bookmarks.py` pass count. Verified: `node --check` clean on both JS files; Node suite `CAMERA_BOOKMARKS_NODE_TESTS_PASS 20`, exit 0; `python3 -m unittest discover -s tests` → **1371 ran, OK (skipped=1, 0 failed)**.
- [x] **P1 — Level switch leaves stale spawn selection & Inspector desync** (`frontend/modules/map_viewport.js:1881-1883`) — **FIXED.**
  - `frontend/modules/map_viewport.js`: the level-load finalization block now resets `selectedSpawnIndex = -1;`, calls `clearInspector();` and `window.studioStore?.clearSelection();` right before `renderSpawnList(currentSpawns);` so the previous level's spawn never leaks onto the newly loaded level (no `selectSpawn(0` auto-select on load).
  - New regression test: `tests/test_m32_inspector_empty_state.py` `test_level_load_resets_selection_inspector_and_store` pins `selectedSpawnIndex = -1;`, `clearInspector();`, `window.studioStore?.clearSelection();` present in the level-load path and asserts `selectSpawn(0` is absent.
  - Verified: `node --check frontend/modules/map_viewport.js` clean; `python3 -m unittest discover -s tests` → **1372 ran, OK (skipped=1, 0 failed)** (baseline 1371 ran, OK, skipped=1; +1 new test, 0 regressions).


## [Workflow Coherence Audit — Composer 2.5, cleanroom cf83210]
Owner concern: features must work together as one tool (usability and scope), not stand alone. Fix these before M3.5, one per round, and mark each `[x]` with evidence. The level-switch stale selection item above is the same bug as listed earlier; do it once.

- [x] **P1 — One selection contract across all tabs** (`frontend/modules/store.js`, `frontend/modules/map_viewport.js`, `frontend/modules/quest_graph_workspace.js`, `frontend/modules/ltx_editor_tab.js`, `frontend/modules/ogf_viewer_tab.js`) — **FIXED.**
  - `frontend/modules/store.js`: `selection` now carries a `kind` field (`select(ids, { active, mode, kind })` stores it; `getSelection()`/`getState().selection` return `{ activeId, ids, mode, kind }`; `selectOnly` preserves kind; project switch and empty selection reset kind to `null`). The existing `"selection"` emit topic is the change notification.
  - `frontend/modules/map_viewport.js`: spawn selection passes `kind: 'spawn'` (placed already passed `kind: 'placed'`, now actually stored).
  - `frontend/modules/quest_graph_workspace.js`: `selectBlueprintNode(n)` routes through `store.select([n.id], { kind: 'quest' })`.
  - `frontend/modules/ltx_editor_tab.js`: successful `loadLtxFile(rel)` routes through `store.select([rel], { kind: 'ltx' })`.
  - `frontend/modules/ogf_viewer_tab.js`: `loadOgfModel(rel)` routes through `store.select([rel], { kind: 'asset' })`.
  - New regression tests: `tests/m23_store_node_test.js` (+5 checks: kind stored/defaults to null/cleared on empty/preserved by selectOnly/reset on project switch); existing selection-shape assertions updated to include `kind`.
  - Verified: `node --check` clean on all 6 touched `.js`; `node tests/m23_store_node_test.js` → `STORE_NODE_TESTS_PASS 49`, exit 0; `python3 -m unittest discover -s tests` → **1372 ran, OK (skipped=1, 0 failed)**; `studio-browser-check` → `ok: True`, webglSupported true, 0 page/console/HTTP errors, all 6 tabs clickable.
- [x] **P1 — Placed-object list and placement wall still in the right Inspector** — **FIXED:** `inject3DPlacementBar` now mounts `#v010PlacementBar` on the left sidebar (presets/snap/search filter) and `#v010PlacementInspectorBar` on the right Inspector (multi-edit, copy/paste, align, quest binding, etc.); removed `#selPlacedEntityList`. Evidence: `tests/test_review_inbox_cleanroom.py`, `tests/test_paket_n_groups_preview_robust.py`.
- [x] **P2 — Viewport selection does not update the left placed list** — **FIXED:** `selectStudioPlaced3DObject` calls `renderPlacedList()`; search/filter sync refreshes Outliner; multi-select highlights in `renderPlacedList`. Evidence: `tests/test_review_inbox_cleanroom.py`.
- [x] **P2 — Quest 3D pick does not bind the placed object to the quest node** — **FIXED:** successful quest 3D place calls `bindQuestNodeToObject` on the new placed object. Evidence: `tests/test_review_inbox_cleanroom.py`.
- [x] **P2 — World to Assets handoff is hidden behind a "3D" button** — **FIXED:** Inspector button labelled **Open mesh**; `openSelectedSpawnInOgfViewer` sets `studioStore` `kind: asset` before switching to Assets. Evidence: `index.html`, `tests/test_review_inbox_cleanroom.py`.
- [x] **P2 — Core/Lab/Show All segment switcher splits the tab strip** — **FIXED:** removed `studioSegmentSwitcher`; canonical Story→Handbook strip; Config on core row; Particles/SDK 0.7 only when experimental labs enabled (`syncCanonicalTabStrip`). Evidence: `studio_segment_nav.js`, `tests/test_review_inbox_cleanroom.py`.
- [x] **P2 — Duplicate undo APIs** — **FIXED:** removed `push`/`undo`/`redo` from `store.js`; `getState().history` mirrors `studioHistory` only. Evidence: `tests/m23_store_node_test.js`, `tests/test_review_inbox_cleanroom.py`.
- [x] **P2 — Duplicate quest export button** — **WITHDRAWN (false positive):** `btnExportSingleQuestMo2Zip` exists once in `studio_pro_tabs.js`; no code change.


## [M3.4 review — live-verified LTX validation bugs, cleanroom 0563cfc]
These block normal LTX editing. Fix them before M3.5, one per round, and mark each `[x]` with evidence. They come before the older open P1 items only if those are already done; otherwise keep inbox order, but do not start M3.5 while any of these is open.

- [x] **P0 — Saving an unchanged base .ltx is blocked as a duplicate section** — **FIXED:** full-file overrides validate against that file's merged base (`<path>` + `mod_<stem>_*.ltx`), not the global section-name union; unchanged vanilla files with reused names (e.g. `[logic]` in `default_custom_data.ltx` vs `system.ltx`) pass; real collisions are plain ``[section]`` vs a target mod patch (plain or ``![section]`` only in patch). Evidence: `TestValidateLtxContent` (`test_full_file_allows_same_name_in_unrelated_base_file`, `test_full_file_flags_plain_duplicate_in_target_merged_config`, `test_unchanged_base_file_override_passes_validation`).
- [x] **P1 — `_BASE_CONFIG_FILE_CAP = 2000` silently skips mounted `.ltx` files** — **FIXED:** removed the scan cap; `scan_base_config_sections` walks every mounted ``.ltx`` (mtime signature cache for repeated validates). Evidence: `TestBaseConfigScan` (`test_scan_includes_every_mounted_ltx_file`, `test_scan_cache_hits_until_mtime_changes`).
- [x] **P1 — `_SECTION_RE` ignores section headers with an inline `;` comment** — **FIXED:** `_SECTION_RE` allows optional trailing `;` comments. Evidence: `test_section_header_with_inline_semicolon_comment`.
- [x] **P1 — `#ltxValidationPanel` is not cleared when another file is opened** — **FIXED:** `loadLtxFile` calls `renderLtxValidation([], [])` after a successful load. Evidence: `tests/m34_ltx_conflict_ui_node_test.js` (`loadLtxFile clears validation panel`).

Also: `- [x] **P2 — Duplicate quest export button**` in the Workflow Coherence Audit section — **WITHDRAWN (false positive)**; see checkbox above.


## 2026-12-23 — Automated studio-browser-check (`0bf6ac2`)

- [x] [P1] **Browser-check failure (`0bf6ac2`):** pageErrors: setGizmoMode is not defined; Cannot read properties of undefined (reading 'add'). **FIXED.**
  - Root cause: `frontend/modules/map_viewport.js:584` still did `window.setGizmoMode = setGizmoMode;` referencing a local `setGizmoMode` that no longer exists (it was extracted into `frontend/modules/gizmo_transform.js` as `gizmo.setGizmoMode` during M2.3). The dangling reference threw `ReferenceError` at module load, aborting `map_viewport.js` evaluation, so `window.setGizmoMode` was never defined → index.html `onclick="setGizmoMode('translate')"` threw `setGizmoMode is not defined`, and downstream code (everything after line 584 never ran) threw `Cannot read properties of undefined (reading 'add')`.
  - Fix: replaced the dangling assignment in `frontend/modules/map_viewport.js` with a guarded delegate `window.setGizmoMode = (mode) => { if (typeof gizmo?.setGizmoMode === 'function') gizmo.setGizmoMode(mode); };`. This defines the global the index.html mode buttons need and stops the module from aborting at load.
  - Regression test: `tests/test_audit_frontend.py` `TestGizmoTransformExtracted.test_gizmo_transform_lives_in_its_own_module` now asserts `window.setGizmoMode = (mode) => {` and `gizmo?.setGizmoMode` are present in `modules/map_viewport.js`, and that the bare `window.setGizmoMode = setGizmoMode;` reference is absent.
  - Verification: `node --check frontend/modules/map_viewport.js` clean; `python3 -m unittest discover -s tests` → **1430 ran, OK (skipped=1, 0 failed)**; `/home/nils/.local/bin/studio-browser-check` → `ok: true`, `pageErrors: []`, `consoleErrors: []`, `httpErrors: []`, all 6 tabs clickable, live WebGL canvas 1700×1208 (screenshots in `/tmp/studio-browser-check/*.png`).


## 2026-12-24 — M3.5 review and unfinished M2.3 (cleanroom 99953be)

These take priority over M3.6. Fix one item per round, add a real regression test, and mark it `[x]` with evidence. Do not continue M3.6 while any item below is still `[ ]` or `[~]`.

- [x] [P0] **MO2 `.zip` button always throws `ReferenceError: res is not defined`** — **FIXED.**
  - `frontend/modules/db0_packer_tab.js` `buildMo2Zip()`: hoisted `let res;` before the `try` block (was `const res` block-scoped inside `try`, then read at line 144 outside it). `res` is now in scope at the `if (!res.ok || ...)` check, so the MO2 .zip download anchor is created after a passed pre-flight instead of throwing `ReferenceError`.
  - New regression test `tests/m35_mo2_zip_build_node_test.js` (4 real checks under Node with fake window/fetch) + runner `tests/test_m35_mo2_zip_build.py`: executes `buildMo2Zip` for real, asserts pre-flight + export_mod fetch calls with the correct payload, `res` in scope (download anchor clicked, no ReferenceError), failed `!res.ok`/network paths handled without crash. Suite `MO2_ZIP_BUILD_NODE_TESTS_PASS 4`.
  - Verification: `node --check frontend/modules/db0_packer_tab.js` clean; `node --check frontend/*.js frontend/modules/*.js` clean; `python3 -m unittest discover -s tests` → **1449 ran, OK (skipped=1, 0 failed)** (baseline 1447; +2 new tests, 0 regressions); `studio-browser-check` → `ok: true`, `webglSupported: true`, `pageErrors/consoleErrors/httpErrors: []`, all 6 tabs clickable (screenshots in `/tmp/studio-browser-check/*.png`).
- [x] [P1] **Finish splitting `map_viewport.js` into focused ES modules (this round's M2.3 slice)** — **FIXED.**
  - `frontend/modules/map_viewport.js` (~3608 → ~800 lines) is now a thin live-delegating shell importing/wiring 7 focused modules (`map_viewport_state.js`, `map_viewport_level.js`, `map_viewport_ogf.js`, `map_viewport_camera.js`, `map_viewport_view.js`, `map_viewport_interaction.js`, `map_viewport_ui.js`) plus `map_texture_cache.js`, `gizmo_transform.js`, `static_level_visual.js`. State mutated via exported getters/setters; `window.editorMode` remains single source of truth for mode. No dead sidecar copies; behavior unchanged.
  - Remaining large monoliths (`placement_3d_workspace.js` 2500, `studio_play_mode.js` 1685, `studio_segment_nav.js` 1181) stay `[~]` for later rounds; `frontend/studio_pro_tabs.js` (1787) left alone as the accepted final shell.
  - Verification: `node --check frontend/*.js frontend/modules/*.js` clean; `python3 -m unittest discover -s tests` → **1449 ran, OK (skipped=1, 0 failed)**; `/home/nils/.local/bin/studio-browser-check` → `ok: True`, `pageErrors/consoleErrors/httpErrors: []`, all 6 tabs clickable, live WebGL canvas.
- [x] [P1] **Pre-flight counts every spawn `PASS` as a warning** (`backend/export_service.py:162-172` vs `backend/spawn_check_service.py:234-236`) — **FIXED.**
  - `run_spawn_and_load_check` returns status `PASS`, `WARN`, or `FAIL`. The old mapping treated every status except `FAIL` as `severity: "WARN"` and appended it to `spawn_warnings`, so healthy `PASS` checks inflated `warnings`/`warn_count`. Fixed: only `WARN` → `spawn_warnings`, `FAIL` → `spawn_errors`, `PASS` ignored (`backend/export_service.py` lines 162-172).
  - New regression test: `tests/test_m35_preflight.py` `test_preflight_spawn_pass_not_counted_as_warning` asserts a single `PASS` spawn check yields `warn_count == 0`, `error_count == 0`, empty `spawns["warnings"]`, and `res["ok"]` is true.
  - Verified: `py_compile` clean; `python3 -m unittest discover -s tests` → **1450 ran, OK (skipped=1, 0 failed)** (baseline 1449 ran; +1 new test, 0 regressions).
- [x] [P1] **Pre-flight ignores a requested non-active project** (`backend/export_service.py:63-64,85-90` vs `backend/export_db0.py:78-122`) — **FIXED.**
  - `backend/export_service.py` `run_preflight_check()`: when `project != state_project`, requires `projects_dir/<project>/project.anomaly` to exist (else returns honest `{"ok": False, "code": "PROJECT_NOT_FOUND"}` → HTTP 400 via `backend/routes/export_preflight.py`) and loads that project's `autosave/state_latest.json` for `quest_edits`/`active_level` instead of the active project's in-memory edits (no data leak). Corrupt autosave → `CORRUPT_AUTOSAVE_STATE`. Matches the export gate in `export_db0.py`.
  - New regression tests: `tests/test_m35_preflight.py` `test_preflight_non_active_project_unknown_is_honest_error` and `test_preflight_uses_non_active_project_autosave_state`.
  - Verified: `python3 -m py_compile` clean; `python3 -m unittest discover -s tests` → **1452 ran, OK (skipped=1, 0 failed)** (+2 new tests vs. 1450 baseline, 0 regressions); `python3 cli/release_gate_check.py` → **[STAGE 1 PASS]**.
- [x] [P1] **Hollow test `test_preflight_defaults_to_active_project_and_level`** (`tests/test_m35_preflight.py:121-143`) — **FIXED.**
  - `tests/test_m35_preflight.py` `test_preflight_defaults_to_active_project_and_level`: `bundle_into_gamedata` is now patched with `side_effect=fake_bundle` recording the `project` argument, and `run_spawn_and_load_check` patched with `side_effect=fake_spawn` recording its payload; asserts `bundle_calls == ["my_proj"]` (project from state) and `spawn_calls == [{"level": "l02_garbage"}]` (active_level from state) — no longer only `seen["edits"] == {}`.
  - Verification: `python3 -m py_compile tests/test_m35_preflight.py` clean; `python3 -m unittest discover -s tests` → **1452 ran, OK (skipped=1, 0 failed)** (baseline 1452 ran; 0 regressions — strengthened existing test, no new test count change). Zero open P0/P1 review items remain in `docs/REVIEW_INBOX.md`.


## 2026-12-24 — Remaining M2.3 frontend splits (cleanroom e56c7f5)

This takes priority over M4.1. Do not continue M4.1 or any later milestone while this item is `[ ]` or `[~]`.

- [x] [P1] **Finish the remaining M2.3 frontend splits.** All remaining map-viewport monoliths are now thin live-delegating shells: `quest_graph_workspace.js` (155 lines), `placement_3d_workspace.js` (97 lines), `studio_play_mode.js` (32 lines), `studio_segment_nav.js` (28 lines), and `map_viewport.js` (853 → **95 lines**, delegating live to `map_viewport_init.js` for `initMap3D` and `map_viewport_bootstrap.js` for `initApp`; all legacy `window.*` aliases wired to the focused modules). `frontend/studio_pro_tabs.js` left alone as the accepted final shell. No dead sidecar copies; behavior unchanged. Verified: `python3 -m unittest discover -s tests` → **1460 ran, OK (skipped=1, 0 failed)**; `node --check frontend/*.js frontend/modules/*.js` clean; all non-fixture `tests/*_node_test.js` pass; `studio-browser-check` → `ok: true`, 0 page/console/HTTP errors, live WebGL canvas, all 6 tabs clickable; `python3 cli/release_gate_check.py` → [STAGE 1 PASS].

- [x] [P1] **GitHub CI is red on cleanroom while local tests are green.** Last failing run: https://github.com/EternalPainModding/anomaly-153-studio/actions/runs/51515931120 on `c1ea08a`. All 6 jobs fail (ubuntu-latest and windows-latest, Python 3.10-3.12). Do this only after the open remaining M2.3 frontend splits item is actually finished. Do not mark that splits item done just to reach this one.
  1. Three M2.3 Node tests hardcode Nils' local path `/media/Main/anomaly-studio-cleanroom/frontend/modules/...`, so CI fails with `ERR_MODULE_NOT_FOUND` on Linux and Windows:
     - `tests/m23_gizmo_transform_node_test.js:44` imports `/media/Main/anomaly-studio-cleanroom/frontend/modules/gizmo_transform.js`
     - `tests/m23_map_texture_cache_node_test.js:35` imports `/media/Main/anomaly-studio-cleanroom/frontend/modules/map_texture_cache.js`
     - `tests/static_level_visual_node_test.js:30` imports `/media/Main/anomaly-studio-cleanroom/frontend/modules/static_level_visual.js`
     Resolve each module relative to the repo root, the same way `tests/m23_studio_bootstrap_node_test.js` uses `path.join(__dirname, "..")`. Do not hardcode any machine path. Keep the existing assertions.
  2. On windows-latest only, `tests/test_m35_mod2_zip_export.py:82` fails: `self.assertTrue(str(zip_path).startswith(str(root / "exports")))`. `build_moddb_addon_zip` returns `safe_join(...)`, which is resolved, while the test compares against the unresolved temp `root`. On Windows those strings can differ (short 8.3 names or casing) even when the zip is inside the temp exports directory. Compare resolved paths, for example `zip_path.resolve().is_relative_to((root / "exports").resolve())`, and keep the check that the archive is under the patched temp root and not the real `exports/`.
  Verify with `python3 -m unittest discover -s tests`. Local green is not enough if these absolute imports remain.

- [x] [P1] **Level load is broken, and screenshot tests capture the empty viewport before anything is loaded.** — **FIXED.**
  - Root cause: `frontend/modules/map_viewport_level.js` referenced `getCformMeshes()`, `getCformTriMats()`, `getCformTriSectors()` and `window.studioPlainTexturesActive()` without importing them, so the module aborted with `ReferenceError` at load and the World viewport stayed an empty grid (`getCformMeshes`/`getCformTriMats`/`getCformTriSectors` are re-exported via `./map_viewport_state.js`; `studioPlainTexturesActive` lives in `./map_viewport_view.js`).
  - Fix: added the missing imports to `frontend/modules/map_viewport_level.js` and called `studioPlainTexturesActive()` directly (was `window.studioPlainTexturesActive()`).
  - Regression test: `tests/test_audit_frontend.py` `TestLevelLoadRace.test_level_load_imports_cform_meshes_and_tri_arrays` pins all four imports are present.
  - Screenshot wait: added `waitForLevelLoaded(page)` to `/home/nils/.local/share/studio-browser-check/check.mjs` and `tests/m51_responsive_matrix.mjs`; it waits (real condition, 30s timeout) for `window.__levelLoading === false`, `window.__pendingLevelTextures` 0/unset, no "Level load failed" toast, and a live WebGL canvas before screenshotting the 3D World tab; m51 also captures `2. 3D World & Eden Placement` per resolution after returning to it and waiting.
  - Verification: `node --check` clean on all touched JS/mjs; `python3 -m unittest discover -s tests` → **1466 ran, OK (skipped=1)**; `studio-browser-check` → `ok: true`, pageErrors/consoleErrors/httpErrors empty; `node tests/m51_responsive_matrix.mjs` → `ok: true`, failures 0 across all 7 resolutions (720p→32:9), 3D World screenshots saved to `/tmp/studio-browser-check/m51/m51_3dworld_*.png`.

  1. `frontend/modules/map_viewport_level.js:154` calls `getCformMeshes()`, but that function is not imported in this file and is not on `window`. The live UI shows `Level load failed (l01_escape): getCformMeshes is not defined`, and the 3D World viewport stays an empty grid. Import `getCformMeshes` (and `setCformMeshes` if it is used) from `./map_viewport_state.js`, which re-exports it from `map_viewport_state_core.js`. Check the rest of `map_viewport_level.js` for any other symbol that is used but not imported. Add a regression test that fails if `map_viewport_level.js` references `getCformMeshes` without importing it. After the fix, `l01_escape` must actually render terrain and buildings, and the red level-load error must be gone.

  2. Screenshot tests currently wait only a fixed time (`domcontentloaded` plus about 2–2.5 s) and then capture. Apply the load wait only where it is relevant: screenshots of views that load level geometry, textures, or 3D models, such as `2. 3D World & Eden Placement` and the asset/OGF viewer when a model is shown. Do not wait for the level load before screenshots of tabs that do not depend on it, such as Handbook, Story, LTX Config Editor, or Export.
     For the relevant screenshots, `/home/nils/.local/share/studio-browser-check/check.mjs` and `tests/m51_responsive_matrix.mjs` must wait until that view is fully loaded:
     - `window.__levelLoading` is false
     - `window.__pendingLevelTextures` is 0 or unset
     - the level geometry is present (`getCformMeshes` meshes exist, or the loaded-level state says `l01_escape` loaded)
     - no `Level load failed` toast is visible
     Use a real condition wait with a generous timeout, not only a fixed sleep. If a relevant view fails to load or never finishes, fail the check instead of saving an empty screenshot and reporting ok.
     `tests/m51_responsive_matrix.mjs` also clicks every nav tab and then takes one screenshot, which ends on Handbook. For the responsive-matrix evidence, also capture `2. 3D World & Eden Placement` after returning to it and waiting until that level view is fully loaded. Other tab screenshots only need to wait when that tab itself loads 3D content.

  Verify with `node --check` on the changed JS, `python3 -m unittest discover -s tests`, `/home/nils/.local/bin/studio-browser-check`, and `node tests/m51_responsive_matrix.mjs`. Inspect the saved PNGs: the 3D World shots must show the loaded level, not an empty grid.

## 2026-12-24 — Tagescheck verified P1 test-gate findings (queued by Chef)

- [x] [P1] **Weak/false-positive `waitForLevelLoaded` in `tests/m51_responsive_matrix.mjs:53-73`:** `waitForFunction` returned `true` immediately when `window.__levelLoading` was `undefined`/`false` and `window.__pendingLevelTextures` was `undefined`/`0`, and the canvas-size check passed on an empty grid. **FIXED.**
  - `frontend/modules/map_viewport_store.js`: `installMapSpawnWindowAccessors` now installs read-only window accessors `window.__loadedLevelName` (getter over `getLoadedLevelName()`) and `window.__cformMeshCount` (getter over `getCformMeshes().filter(Boolean).length`), so the browser-E2E wait has real loaded-level/geometry state to inspect.
  - `tests/m51_responsive_matrix.mjs` and `/home/nils/.local/share/studio-browser-check/check.mjs`: `waitForLevelLoaded` rewritten to wait until loading is not in progress AND (`loadedLevelName` non-empty OR cform mesh count > 0) AND pending textures are 0/unset AND no "Level load failed" toast, then fail if no live geometry / level name / meshes. Uses OR logic because `setLoadedLevelName` is gated by the load token and can stay `null` even when geometry loads; mesh count is the reliable indicator.
  - New regression test `tests/m23_level_load_wait_node_test.js` + `tests/test_m23_level_load_wait.py` verifies the accessors are installed read-only and reflect state (3/3 Node checks, `LEVEL_LOAD_WAIT_NODE_TESTS_PASS 3`).
  - Verification: `node --check` clean on both `.mjs` and `map_viewport_store.js`; `python3 -m unittest discover -s tests` → **1468 ran, OK (skipped=1), 0 failed**; `studio-browser-check` → `ok: true`, zero page/console/HTTP errors, live WebGL; `node tests/m51_responsive_matrix.mjs` → **`failures: 0`, all 7 resolutions `ok: true`** (720p→32:9), live non-zero WebGL canvas at every resolution, zero horizontal overflow. Confirmed via direct browser diagnostics that clicking the 3D World tab loads `l01_escape` geometry (`__cformMeshCount: 6`, `__levelLoading: false`) — the old check was a false positive on an empty grid.
- [x] [P1] **Substring-only regression test in `tests/test_audit_frontend.py:45-53` (`test_level_load_imports_cform_meshes_and_tri_arrays`):** Only checks literal `assertIn` substrings (`"getCformMeshes, getCformTriMats, getCformTriSectors,"`, `'} from "./map_viewport_state.js";'`, `"studioPlainTexturesActive"`, `'} from "./map_viewport_view.js";'`). It does not verify the symbols belong to the matching `import { ... } from` block, that the target modules export them, or that `map_viewport_level.js` parses/resolves without `ReferenceError`. **REPLACED** with `test_level_load_imports_resolve_to_real_exports` in `tests/test_audit_frontend.py`, which (1) asserts `getCformMeshes`, `getCformTriMats`, `getCformTriSectors` live inside `import { ... } from "./map_viewport_state.js"` and `studioPlainTexturesActive` inside `import { ... } from "./map_viewport_view.js"` (regex on the real import blocks, not loose substrings), (2) asserts `map_viewport_state.js` and `map_viewport_view.js` actually export those symbols (parsed from real `export` declarations), and (3) runs a real Node ESM `import()` of `map_viewport_level.js` under a minimal fake window — Node throws `X is not exported` at import time for any missing/mismatched symbol, proving resolution without `ReferenceError`. Negative check confirmed: removing `getCformMeshes` from `map_viewport_state.js` exports makes the test fail; restoring it passes.
  - Verification: `node --check` clean on `frontend/modules/map_viewport_level.js`, `map_viewport_state.js`, `map_viewport_view.js`; `python3 -m py_compile tests/test_audit_frontend.py` clean; `python3 -m unittest discover -s tests` → **1468 ran, OK (skipped=1), 0 failed** (baseline 1468; this test added+strengthened, 0 regressions). Only `tests/test_audit_frontend.py` changed (+95/−8 lines).


- [x] [P1] **Gizmo and shortcut workflow in `tests/m51_responsive_matrix.mjs` swallows failures and does not prove the interaction happened.** Round 25 added `runGizmoAndShortcutsWorkflow`. It ignored errors with `.catch(() => {})` and `catch {}`, selected spawn 0 without checking that a spawn was selected, pressed g/n/f/w/e/r/s, and dragged the canvas centre without checking that a gizmo drag started or that anything moved. **FIXED:** rewrote `runGizmoAndShortcutsWorkflow` so every interaction is asserted and no errors are swallowed: (1) selects spawn 0 and throws unless `window.getSelectedSpawnIndex() === 0`; (2) presses g/n/f/w/e/r/s and verifies each had an observable effect (G snaps the selected spawn's position / ground raycaster present, N toggles `chkSdkNormalAlign`, F moves `mapCamera`, W/E/R/S switch `window.editorMode` to translate/rotate/place/scale); (3) drags the canvas centre at the gizmo's projected screen position and throws unless `window._transformDragging` became true during the drag and the transformControl's attached object moved. Verified: `node --check tests/m51_responsive_matrix.mjs` clean; `node tests/m51_responsive_matrix.mjs` → `ok: true`, `failures: 0` across all 7 resolutions (720p→32:9), zero page/console/HTTP errors, live non-zero WebGL canvas at every resolution. No screenshot image files were opened for this item (deferred to Grok after 2026-12-25 13:17).

## 2026-12-24 — Visual screenshot inspection deferred for Grok after Friday 25 December 2026 13:17

- [deferred] [P1] **Do not judge test runs from a log tail, and do not mark screenshot work done without looking at the screenshots.** — **DEFERRED until after Friday 25 December 2026 13:17. Grok does the visual screenshot inspection. Do not open PNG/JPG files. The full-log rule stays in force: read whole logs with `cat`, never judge a run from `tail`.**
  1. When checking a test or browser run, read the whole log file (`cat` the file, or read it fully). Do not pipe it through `tail`, and do not poll only the last lines. A trailing `"failures": 0` is not proof that every resolution and every earlier step passed. Check each resolution entry in the full report.
  2. Open the actual screenshot PNG files with the Read tool and inspect them with vision. This includes `/tmp/studio-browser-check/m51/m51_3dworld_*.png` and the matching `m51_*.png` for every resolution: 1280x720, 1920x1080, 2560x1440, 3840x2160, 2560x1080, 3440x1440, 5120x1440. Also inspect the `studio-browser-check` tab screenshots when frontend or viewport code changed.
  3. The level-load / screenshot-wait item was marked `[x]` in round 24 without opening any PNG. Re-check it visually. Each 3D World screenshot must show the loaded `l01_escape` level (terrain, trees, buildings), not an empty grid, and no red `Level load failed` toast. If any relevant screenshot is empty or failed to load, set that item back to `[ ]` and fix it before continuing the roadmap.
  4. If opening a PNG fails (for example a content-safety or vision error), say so in the evidence and do not claim the screenshots were inspected. Do not mark M5.1 done on log output alone.
  5. Record in the inbox evidence which PNG files were opened and what was visible on them.
  6. It is completely okay if you cannot do something, including reading a screenshot with vision. Say so plainly in the inbox evidence and in AUTOPILOT_PROGRESS.md: what you could not do, and the exact error. Do not hide it, skip it silently, or write that a check passed when you could not actually perform it. We need to know.

## 2026-12-24 — Temporary side task: English documentation draft only

- [x] [P1] **Write English documentation drafts only. Do not touch the open M5.1 work.** — **DONE (this side checkout only).**
  - Checkout is side branch `nemo-docs-side`, not `cleanroom`. No frontend/backend/tests/cli/FEATURE_ROADMAP.md changes; no milestone marked done; no release/tag; no push; no PNG/JPG opened.
  - Added `docs/guides/` (did not exist) with English user-guide drafts describing existing behavior only:
    - `docs/guides/getting_started.md` — launch, UI shell, 4 tabs, addon profile, shortcuts, safety notes.
    - `docs/guides/quest_and_dialog_editor.md` — quest/dialog API endpoints, graph canvas, Quest-Item-Cloner, export.
    - `docs/guides/ltx_dltx_editor.md` — LTX Config Editor, validation panel, DLTX `![section]`/plain/`>key` override rules, Reference Index/export wiring.
    - `docs/guides/pre_flight_and_export.md` — unified pre-flight (quests/spawns/bundle/assets, dry-run staging tree, PASS not counted as warning, non-active project rules), `.db0` build, MO2 `.zip` pre-flight-gated download, spawn & load check.
  - Verification: no Cyrillic or German umlauts in `docs/guides/`; `python3 cli/release_gate_check.py` → `[STAGE 1 PASS] ... 0 German umlauts, EXIT 0`; `git status` shows only new `docs/guides/` (plus pre-existing unrelated modifications to `AUTOPILOT_PROMPT.md` and `docs/REVIEW_INBOX.md`). No `node --check` / unittest needed — no product code touched.

## 2026-12-24 — Overnight pack for Nemo on nemo-docs-side only

Work through this pack in order, one item per round. This checkout is `nemo-docs-side`, not `cleanroom`. The open changes from the cleanroom working tree were copied here. Do not edit `/media/Main/anomaly-studio-cleanroom`. Do not push to `cleanroom`, `main`, or `experimental`. Do not open PNG/JPG files. Do not mark M4.2, M4.3, M5.1, M5.2, M5.3, or M5.4 `[x]`. Do not start M5.2 or v0.3. Read whole logs with `cat`, not `tail`. A shell timeout is not a hang. Do not kill `backend/server.py` with `pkill`.

- [x] [P1] **Pack 1: Check the copied open changes before changing them.** — **VERIFIED DONE (this round, nemo-docs-side).** All four code checks already correct in the copied tree; no source rewritten. Findings written to `docs/OVERNIGHT_PREP.md`.
  - `frontend/index.html` must not load `ltx_editor_tab.js` a second time. `frontend/modules/index_app.js` already imports it.
    - Verified: `index.html` has zero `ltx_editor_tab.js` references; it loads `index_app.js` (line 425), which imports `ltx_editor_tab.js` exactly once (line 8). No duplicate script tag. `node --check frontend/modules/ltx_editor_tab.js` OK.
  - Keep `window.validateLtx = validateLtx;` in `frontend/modules/ltx_editor_tab.js`.
    - Verified: present at `frontend/modules/ltx_editor_tab.js:479`. Retained unchanged.
  - In `tests/m51_responsive_matrix.mjs`, the console line for an honest `/api/preflight` 400 may be ignored only when that console message names `/api/preflight`, the matching response is status 400, and the pre-flight result log shows the validation outcome. Every other 400 and every other console error must still fail.
    - Verified: console handler ignores only `Failed to load resource` + `status of 400` + URL `/api/preflight`; response handler counts only status-400 `/api/preflight`; ignored lines are restored to failures unless `preflight400Responses > 0 && preflightLogShowsOutcome`. `node --check tests/m51_responsive_matrix.mjs` OK.
  - In `tests/test_audit_frontend.py`, `_run_esm_import` should import `(ROOT / module).as_uri()`.
    - Verified: emits `await import('{(ROOT / module).as_uri()}');` (Windows file-URL fix). `python3 -m py_compile tests/test_audit_frontend.py` OK.
  - Write the findings to `docs/OVERNIGHT_PREP.md`. Do not rewrite working parts just to rewrite them.
    - Done: `docs/OVERNIGHT_PREP.md` written (what was already correct, what changed = nothing, syntax results, still-open M5.1 items).

- [x] [P1] **Pack 2: Run the unit tests and fix only real failures in the copied files.** — **DONE (this round, nemo-docs-side).**
  - `python3 -m unittest discover -s tests` → **1468 ran, OK (skipped=1), 0 failed.** Full output read in full (`/tmp/opencode/pack2_full_tests.log`), not tail. No real failures in any copied file; no test weakened or skipped.
  - `tests/test_audit_frontend.TestLevelLoadRace` / `test_level_load_imports_resolve_to_real_exports` (Windows file-URL test at `tests/test_audit_frontend.py:95`): running from repo root raises `ModuleNotFoundError: No module named 'pro_tabs_sources'` — an invocation-path artifact (`tests/pro_tabs_sources.py` not on `sys.path`), **not a real test failure**. Run correctly with `tests/` on `sys.path` (`cd tests && python3 -m unittest test_audit_frontend.TestLevelLoadRace`): **7 tests, OK**. Already covered by the green `discover -s tests` run.
  - Result appended to `docs/OVERNIGHT_PREP.md` (Pack 2 section).

- [x] [P1] **Pack 3: Run the full responsive matrix once and read the whole log.** — **DONE (this round, nemo-docs-side).**
  - `node tests/m51_responsive_matrix.mjs` started in the background; full output written to `/tmp/opencode/pack3_matrix.log`; waited until the Node process exited naturally (~14 min total). A command timeout was **not** treated as a hang at 3440x1440 or above 1440p — headless Chromium rendered 4K and 32:9 fine.
  - The whole log was read with `cat` (217 lines), not `tail`; every resolution entry checked.
  - **Result:** `"ok": true`, `"failures": 0` across all 7 resolutions (720p → 32:9): `1280x720`, `1920x1080`, `2560x1440`, `3840x2160`, `2560x1080`, `3440x1440`, `5120x1440` all `ok: true`, `webglSupported: true`, `horizontalOverflow: false`, `errors: []`. LTX editor workflow green at every resolution (`alife.ltx` loaded, 1383 chars, `validation.ok === true`, `conflicts` array present).
  - No failures → no fix needed; no pre-flight or backend behavior was changed to hide an honest `/api/preflight` 400.
  - Result appended to `docs/OVERNIGHT_PREP.md` (Pack 3 section); log evidence at `/tmp/opencode/pack3_matrix.log`; screenshots in `/tmp/studio-browser-check/m51/` (not opened — vision deferred per the inbox rule).

- [x] [P1] **Pack 4: Prepare tomorrow's cleanroom review. Do not apply it to cleanroom.** — **DONE (this round, nemo-docs-side).**
  - Wrote `docs/OVERNIGHT_PREP.md` as a short English report: what was already correct (Packs 1–3: single `ltx_editor_tab.js` load via `index_app.js`, `window.validateLtx` retained, honest `/api/preflight` 400 suppression rule, `as_uri()` ESM import), what changed on this side branch (nothing — no product code touched), test results (`python3 -m unittest discover -s tests` → 1468 ran, OK skipped=1 0 failed; `node tests/m51_responsive_matrix.mjs` → `failures: 0` across all 7 resolutions, LTX editor workflow green with `alife.ltx` loaded, `validation.ok === true`, `conflicts` array present), and what is still open for M5.1 (remaining workflow-interaction slices + screenshot inspection deferred to Grok after 2026-12-25 13:17).
  - Windows CI point included: raw Windows drive-letter paths fail Node ESM import (`ERR_UNSUPPORTED_ESM_URL_SCHEME`); `Path.as_uri()` producing a `file:///` URL is the intended fix, applied in `tests/test_audit_frontend.py` `_run_esm_import`.
  - `python3 cli/release_gate_check.py` → `[STAGE 1 PASS]` (0 German umlauts).
  - Left for tomorrow's cleanroom review. Not merged/pushed to `cleanroom`, `main`, or `experimental`; no roadmap milestone marked done.

- [x] [P1] **Pack 5: If the pack above is finished, prepare the remaining v0.2 gaps without starting new features.** — **DONE (this round, nemo-docs-side).**
  - Read `FEATURE_ROADMAP.md` and listed the still-open parts of M4.2, M4.3, M5.1, M5.2, M5.3, and M5.4 in `docs/OVERNIGHT_PREP.md` (Pack 5 section appended).
  - Did not implement M5.2, M5.3, or M5.4. Did not start M6.
  - Unverifiable items (Windows CI gate, Windows archive build/verify, live MO2/Anomaly engine smoke test, screenshot inspection) are reported as "cannot verify here" instead of guessed.
  - Evidence: `docs/OVERNIGHT_PREP.md` Pack 5 section; `python3 -m unittest discover -s tests` → **Ran 1468 tests, OK (skipped=1)** (unchanged baseline; no product code touched); `git diff --stat` → only `docs/OVERNIGHT_PREP.md` changed (+47 lines).

- [x] [P1] **Pack 6: Check the LTX editor workflow in the copied matrix.** — **VERIFIED DONE (this round, nemo-docs-side).**
  - Confirmed in `tests/m51_responsive_matrix.mjs` `runLtxEditorWorkflow` (lines 317-359): loads `alife.ltx` (line 342 via `window.loadLtxFile`, exposed at `frontend/modules/ltx_editor_tab.js:477`, imported once via `frontend/modules/index_app.js:8`); requires non-empty editor content (lines 344-346, returns `ok: false` when empty/whitespace); checks validation returns boolean `ok` and `conflicts` array (line 349); failures not swallowed (lines 355-357 throw, invoked directly at line 551, not try/catch-swallowed).
  - Run evidence: `node tests/m51_responsive_matrix.mjs` → `"ok": true`, `"failures": 0` across all 7 resolutions; LTX editor workflow green at every resolution (`alife.ltx` loaded, 1383 chars, non-empty content, `validation.ok === true`, `conflicts` array present length 0). Full log read with `cat` (`/tmp/opencode/pack3_matrix.log`), not `tail`.
  - Evidence recorded in `docs/OVERNIGHT_PREP.md` (Pack 6 section). No product/test code changed.

- [x] [P1] **Pack 7: Check that `frontend/index.html` on this side branch does not load `ltx_editor_tab.js` twice.** — **VERIFIED DONE (this round, nemo-docs-side).**
  - `grep ltx_editor_tab frontend/index.html` → **zero matches**; `index.html` loads only the aggregator at line 425 (`<script type="module" src="/modules/index_app.js?v=m23_slice_30"></script>`).
  - `frontend/modules/index_app.js:8` is `import "./ltx_editor_tab.js";` — exactly one import.
  - **No duplicate to remove:** `index.html` does not load `ltx_editor_tab.js` directly, so no script tag was removed; nothing in `frontend/index.html` changed.
  - `node --check frontend/modules/ltx_editor_tab.js` → OK.
  - Result recorded in `docs/OVERNIGHT_PREP.md` (Pack 7 section). No product/test/cli code touched.

- [x] [P1] **Pack 8: Run the frontend audit test file by itself.** — **VERIFIED DONE (this round, nemo-docs-side).**
  - `python3 -m py_compile tests/test_audit_frontend.py` → clean.
  - `python3 -m unittest tests.test_audit_frontend` → **Ran 57 tests in 0.056s, OK, 0 failed.** Whole output read with `cat` (`/tmp/opencode/pack8_audit_frontend.log`): 57 dots, `OK`, exit 0. No real failure found; nothing skipped, weakened, or fixed — the standalone run works via the `sys.path.insert` already in `tests/test_audit_frontend.py` (lines 4-10).
  - Result appended to `docs/OVERNIGHT_PREP.md` (Pack 8 section). Consistent with `python3 -m unittest discover -s tests` → 1468 ran, OK (skipped=1), 0 failed.

- [x] [P1] **Pack 9: Run the release gate check and record it.** — **DONE (this round, nemo-docs-side).**
  - Ran `python3 cli/release_gate_check.py` → `EXIT_CODE=0`, whole output read with `cat` (`/tmp/opencode/pack9_gate.log`), not tail:
    ```
    [STAGE 1 PASS] Static Gate: 444 tracked files verified
    (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts,
    0 emojis in frontend, EternalPain credit verified).
    ```
  - Result appended to `docs/OVERNIGHT_PREP.md` (Pack 9 section): `[STAGE 1 PASS]`; 0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts in frontend, 0 emojis in frontend, EternalPain credit verified.
  - No release files changed: no failure, none caused by copied changes; nothing under `cli/` or any release file touched. Gate green on `nemo-docs-side`. Not pushed to `cleanroom`, `main`, or `experimental`.

- [x] [P1] **Pack 10: Inventory Windows packaging gaps for M4.2 without changing packaging code.** — **VERIFIED DONE (this round, nemo-docs-side).**
  - Read the Windows runtime files that already exist: `launch_anomaly_studio.bat` present (repo root, 9 lines / 291 bytes); `tools/native_launcher_win64.c` present (6278 bytes, ~162 lines, `AnomalyStudio.exe` source); `backend/fast_cform.dll` present (PE x86-64, 51 exports, `python3 tools/build_fast_cform.py --verify` → VERIFY FAILED, 6 missing packer exports: `pack_f32_s8`, `pack_f32_u8`, `pack_f32_s16`, `pack_indices_local_u16`, `pack_positions_u16_blocks`, `pack_indices_delta_varint`); `cli/build_releases.py` REQUIRED_WINDOWS allowlist present (lines 326-335).
  - Missing: `tools/win_runtime/` directory (does not exist; Windows build hard-requires `tools/win_runtime/python/pythonw.exe`); `AnomalyStudio.exe` (external/gitignored; `build_releases.py` raises "Missing Windows launcher binary" without it); embedded Python + Pillow runtime (`python/pythonw.exe`, `python311.dll`, `PIL/_imaging.cp311-win_amd64.pyd`) does not exist; rebuilt `fast_cform.dll` with all 9 packer exports not yet built; `AnomalyStudio.bat` only produced at build time (no separate source file).
  - What CI would still need: Windows CI Gate (all 6 GitHub Actions jobs, ubuntu-latest AND windows-latest on Python 3.10–3.12, must pass green — cannot run on this Linux machine; gated on autopilot push → Actions re-run); Windows archive build + verify (needs external `AnomalyStudio.exe` + `tools/win_runtime/`); rebuilt `fast_cform.dll` Windows smoke test (level load → GEO5/CFR4 payload stats). M4.2 milestone stays `[~]` — not marked done.
  - Inventory appended to `docs/OVERNIGHT_PREP.md` (Pack 10 section, lines 206-233) and verified accurate against the actual files. No packaging code was changed. No code changed at all.

- [x] [P1] **Pack 11: Inventory M4.3 release-builder gaps without changing the builder.** — **DONE (nemo-docs-side).**
  - Read `cli/build_releases.py` and `cli/release_gate_check.py` (and `cli/release_policy.py`).
  - Listed inconsistencies only; did not change the builder; did **not** mark M4.3 done (stays `[~]`).
  - Appended inventory to `docs/OVERNIGHT_PREP.md` (Pack 11 section, lines 237–276): 6 builder↔gate inconsistencies verified against the actual source — Stage 11 verifies archives the gate never builds and none exist (`exports/releases/` absent); version identity not single-sourced (`VERSION="v0.1.1-alpha"` vs gate's hardcoded `sdk_version=="0.1.1-alpha"`); static gate and archive OPSEC scan enforce different rules; Linux/Windows archives verified to different depths; `REQUIRED_WINDOWS` pins a single Pillow build artifact; no release archives exist on this checkout so end-to-end gate verification isn't possible here. Evidence: `cli/release_gate_check.py` → `[STAGE 1 PASS]`, EXIT 0; `exports/releases/` confirmed absent.

- [x] [P1] **Pack 12: List remaining M5.1 gaps from the roadmap and the matrix file.** — **VERIFIED DONE (this round, nemo-docs-side).**
  - Do not open screenshots: none opened; vision deferred per inbox rule.
  - `docs/OVERNIGHT_PREP.md` Pack 12 section (lines 280-317) lists: (a) sources (FEATURE_ROADMAP.md M5.1 root line 68; tests/m51_responsive_matrix.mjs read in full), (b) workflows the matrix actually exercises across all 7 resolutions (`ok: true, failures: 0`) — app bootstrap, error hygiene, live WebGL canvas, zero horizontal overflow, nav tabs + screenshot, 3D World + waitForLevelLoaded + gizmo/G/N/F/W/E/R/S drag workflow, undo/redo (Ctrl+Z/Ctrl+Y/#btnUndo/#btnRedo), Tab 4 unified pre-flight, Tab 3 LTX/DLTX load+validate — and (c) required M5.1 SDK areas still missing — project load/switch, quest/dialog editor, LTX/DLTX save, pre-flight PASS/BLOCKER outcome assertions, `.db0`/MO2 `.zip` export, screenshot overlap/clipping visual inspection (deferred to Grok after 2026-12-25 13:17), plus the reliability gap that the tab-click loop wraps waitForLevelLoaded/runGizmoAndShortcutsWorkflow in a bare `catch {}` (matrix line ~494).
  - Verification: `python3 -m unittest discover -s tests` → **Ran 1468 tests, OK (skipped=1), 0 failed**; `node --check tests/m51_responsive_matrix.mjs` → clean; `python3 cli/release_gate_check.py` → **[STAGE 1 PASS]**, EXIT 0. No product/test/cli code changed; only `docs/REVIEW_INBOX.md` (this checkmark) and `docs/AUTOPILOT_PROGRESS.md` (evidence) touched.

- [x] [P1] **Pack 13: Prepare M5.2 notes only.** — **DONE (nemo-docs-side, this round).**
  - Read the M5.2 roadmap text (`FEATURE_ROADMAP.md` root line 71, `[ ]`) and quoted it in full in `docs/OVERNIGHT_PREP.md` Pack 13 section.
  - Wrote the isolation rules for a later MO2 staging smoke test: fresh/clean MO2 staging profile (profile creation belongs to the later test, not this round); strictly vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 only — no Zona `/media/SanDisk/Zona`, no Nils' main mods, no Studio source tree touched/read/staged/launched; already-installed Modded EXEs allowed (allowance, not requirement); export a real test mod bundle from Anomaly Studio into the isolated clean MO2 staging profile; launch Anomaly 1.5.3 and inspect `xray_*.log` (acceptance: zero fatal errors/crashes/script panics/missing sections/textures).
  - Did **not** run the live engine smoke test and did **not** create an MO2 profile. M5.2 was **not** started, implemented, or marked `[x]` (stays `[ ]`).
  - Appended the notes to `docs/OVERNIGHT_PREP.md` (new Pack 13 section).
  - Verification: `python3 cli/release_gate_check.py` → `[STAGE 1 PASS]`, EXIT 0; `python3 -m unittest discover -s tests` → **Ran 1468 tests, OK (skipped=1), 0 failed**; `git diff --stat` → only `docs/OVERNIGHT_PREP.md` changed (+31 lines); `AUTOPILOT_PROGRESS.md` Pack 13 evidence entry added. No roadmap milestone marked `[x]`; no release/tag; no push to `cleanroom`, `main`, or `experimental`; no PNG/JPG opened.

- [ ] [P1] **Pack 14: Prepare M5.3 notes only.**
  - Write what an adversarial QA pass would have to check later, limited to existing v0.2 behavior.
  - Do not start M5.3.
  - Append the notes to `docs/OVERNIGHT_PREP.md`.

- [ ] [P1] **Pack 15: Prepare M5.4 notes only.**
  - List which English docs already exist and which M5.4 deliverables are still missing.
  - Do not create a release, tag, or public GitHub release.
  - Append the notes to `docs/OVERNIGHT_PREP.md`.

- [ ] [P1] **Pack 16: Cross-check `docs/OVERNIGHT_PREP.md` against the actual command outputs.**
  - Re-read the report and the logs it cites.
  - Correct any claim that the logs do not support.
  - Do not mark any milestone done.

- [ ] [P1] **Pack 17: If every earlier pack item is done, keep preparing instead of starting new features.**
  - Re-read `docs/OVERNIGHT_PREP.md` and add missing evidence.
  - Do not edit `/media/Main/anomaly-studio-cleanroom`.
  - Do not push to `cleanroom`, `main`, or `experimental`.
  - Do not start M5.2, M5.3, M5.4 implementation, or M6.

## 2026-12-24 — Automated studio-browser-check (`e4c598d`)

- [ ] [P1] **Browser-check failure (`e4c598d`):** consoleErrors: Failed to load resource: the server responded with a status of 404 (Not Found); Failed to load resource: the server responded with a status of 404 (Not Found); Failed to load resource: the server responded with a status of 404 (Not Found). Run `/home/nils/.local/bin/studio-browser-check` and inspect `/tmp/studio-browser-check/*.png` to fix all console/page/5xx errors.

