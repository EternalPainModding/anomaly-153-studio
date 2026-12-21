# Anomaly Studio — Autopilot Progress

Baseline measured with `wc -l`. Target: every backend module and
`frontend/index.html` under ~400–500 lines, with backward-compatible
re-exports and unit tests for every extracted piece.

## Current file sizes (lines)

| File | Lines | Status |
|------|-------|--------|
| frontend/studio_pro_tabs.js | 6562 | backlog |
| frontend/index.html | 5036 | backlog |
| frontend/studio_v010_alpha.js | 4580 | backlog |
| backend/v010_core_service.py | 4423 | done (was 4542, -119 lines via slice 1) |
| backend/placement_validation.py | 172 | new (slice 1) |
| backend/server.py | 2026 | backlog |
| backend/db0_vfs.py | 1570 | backlog |
| backend/quest_logic_service.py | 1570 | backlog |
| frontend/studio_segment_nav.js | 1243 | backlog |
| backend/dialog_dxml_linker_service.py | 1082 | backlog |
| backend/export_bundle.py | 1033 | backlog |
| backend/promzone_merc_service.py | 1028 | backlog |
| backend/smart_terrain_waypoint_service.py | 1021 | backlog |
| backend/project_service.py | 981 | backlog |
| backend/texture_pipeline.py | 711 | backlog |
| backend/config_index_service.py | 678 | backlog |
| backend/spawn_parser.py | 849 | backlog |
| backend/settings_service.py | 848 | backlog |
| backend/quest_pin_schema.py | 846 | backlog |
| backend/spawn_data_service.py | 668 | backlog |
| backend/cform_service.py | 594 | backlog |
| frontend/studio_quest_wire.js | 640 | backlog |
| frontend/payload_decode.js | 538 | backlog |
| frontend/studio_history.js | 447 | watch |
| backend/play_in_engine.py | 418 | watch |
| backend/ai_graph.py | 350 | ok |
| backend/graph_persistence.py | 356 | ok |
| backend/path_security.py | 316 | ok |
| frontend/studio_utils.js | 300 | ok |
| backend/ogf_geometry.py | 303 | ok |
| backend/studio_context.py | 288 | ok |
| frontend/studio_redesign.js | 293 | ok |

Baseline tests: `python3 -m unittest discover -s tests` → **958 passed, 1 skipped, 0 failed**.
After slice 1: **971 passed, 1 skipped, 0 failed** (+13 new tests in `tests/test_placement_validation.py`).

## Completed this round

**Slice 1: Extract placement validation out of `backend/v010_core_service.py`.**
- New module `backend/placement_validation.py` (172 lines): `_PLACEMENT_CATEGORIES`,
  `MAX_GROUP_ASSIGN_IDS`, `normalize_placement_category`, `_placement_number`,
  `_placement_int`, `_placement_str`, `_placement_ids`, `_placement_targets`.
- Pure functions: no global state, no locks, no console side effects, no circular
  imports (the module imports nothing from the backend). Error results are plain
  dicts in the same shape as `make_error_response`; callers return them unchanged,
  so API behavior is identical.
- `backend/v010_core_service.py`: 4542 → 4423 lines (-119). Imports the helpers from
  `placement_validation`; re-exports `normalize_placement_category` and
  `MAX_GROUP_ASSIGN_IDS` so existing importers (`v010.normalize_placement_category`,
  `v010.MAX_GROUP_ASSIGN_IDS`) and tests stay green. `handle_placement_action`
  behavior unchanged.
- New tests: `tests/test_placement_validation.py` (150 lines) covering category
  mapping, scalar coercion, id validation/deduplication, and target resolution.
- Verified: `py_compile` clean; `python3 -m unittest discover -s tests` → 971 passed,
  1 skipped, 0 failed.

## In progress this round

None — slice 1 complete.

## Queued for later rounds

(note: these touch globals that `test_qa_fixes_20261220.py` patches via
`v010.<name>`, so they need shared-state handling or a test review):
- log ring buffer + `make_error_response` → `backend/console_log.py`
- autosave / undo / redo → `backend/autosave_service.py`
- placement CRUD (`handle_placement_action`) → `backend/placement_actions.py`
  (can now build on `backend/placement_validation.py`)
