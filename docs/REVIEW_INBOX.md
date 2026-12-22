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
- [ ] **P1 — `backend/quest_validation_service.py:217-225, 239, 262-267` (false `SOFTLOCK_NO_ENTRY` for id-less nodes)**: Nodes without `id` emit `MISSING_NODE_ID` and are omitted from `node_ids`, leaving `nodes` non-empty and `entry_ids` empty, which triggers a spurious `SOFTLOCK_NO_ENTRY`. Gate the entry check on `if node_ids and not entry_ids:` (and keep `v010_core_service` aligned) with a regression test.
- [ ] **P1 — Windows CI red (`windows-latest`, Python 3.10/3.11/3.12, run `51049764198`) — 5 failing/erroring tests**:
  1. `tests/test_m21_debug_console_service.py:184` (`test_vfs_reload_returns_report`): `backend/debug_console_service.py:87` rounds fast mock timing to `0.0`, failing `elapsed_ms > 0` on Windows. Use `time.perf_counter()` and assert `elapsed_ms >= 0` (or floor at `0.1`).
  2. `test_empty_paths_never_mean_current_working_directory`: Windows `TemporaryDirectory` teardown hits `PermissionError` -> recursive `onerror` -> `RecursionError`. Fix cleanup so Windows handles read-only/locked temp files without recursing.
  3. `test_ltx_file_path_rejects_traversal_and_absolutes`: Normalize/resolve paths consistently so `RUNNER~1` short paths match long paths on Windows.
  4. `test_pack_and_extract_crc_round_trip`: Avoid CRLF mismatch (`b'[itm]\r\n' != b'[itm]\n'`) on Windows (binary/LF-explicit I/O).
  5. `test_linux_launcher_compiles_and_reports_missing_python`: Skip Linux C launcher compilation (`sys/wait.h`) on non-Linux platforms (`@unittest.skipUnless(sys.platform.startswith("linux"), ...)`).

