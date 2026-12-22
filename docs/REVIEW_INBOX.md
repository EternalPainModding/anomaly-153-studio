# Verified Review Fix Inbox (P0/P1)

External reviewers (Hermes/Gemini, OpenCode/Nemotron, Grok Build Composer 2.5) stay strictly **read-only**.
Verified P0/P1 findings (`+100 pts` bugs, crashes, state leaks, fake tests, or red Linux/Windows CI jobs) queued here take priority over the next `FEATURE_ROADMAP.md` item.

<!-- No open P0/P1 review fixes queued yet. -->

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
- [ ] [P1] M2.2 CI-breaking unmocked tests (`tests/test_m22_vfs_level_route.py:176-182` `test_level_ai_sends_payload_200` and `:203-210` `test_nearest_ai_node_happy_200` return HTTP 404 on clean CI without local Anomaly `level.ai`): patch/mock `load_ai_point_cloud` and `find_nearest_ai_node` with minimal valid payloads so `python3 -m unittest discover -s tests` is 100% green in clean environments without local game files.

