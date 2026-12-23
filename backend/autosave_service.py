#!/usr/bin/env python3
"""
backend/autosave_service.py — Facade over autosave_state, autosave_persistence,
and autosave_graph (M2.1 autosave split).

All existing `from autosave_service import …` and `import autosave_service`
call sites keep working; live routes and v010 shims delegate to the modules
below without behavior changes.
"""
from __future__ import annotations

from studio_root import get_studio_root
from atomic_io import atomic_write_text  # noqa: F401 — tests patch autosave_service.atomic_write_text

STUDIO_ROOT = get_studio_root()
PROJECTS_DIR = STUDIO_ROOT / "projects"
EXPORTS_DIR = STUDIO_ROOT / "exports"

# Phase 1.6 generation counter: owned here so `autosave_service._PROJECT_GENERATION`
# assignments in tests reset the live counter (see autosave_state helpers).
_PROJECT_GENERATION = 0

# Re-export runtime state and caps (patchable via autosave_service.* in tests).
from autosave_state import (  # noqa: E402
    CURRENT_STATE,
    GROUP_NAME_MAX,
    MAX_ARRAY_COPIES,
    MAX_GROUP_MOVE_DELTA,
    MAX_GROUP_ROTATE_DEG,
    MAX_GROUP_STATE_LEVELS,
    MAX_GROUPS_PER_LEVEL,
    MAX_PLACED_OBJECTS,
    MAX_PLACED_SCALE,
    MIN_PLACED_SCALE,
    REDO_STACK,
    UNDO_STACK,
    _AUTOSAVE_LOCK,
    _STATE_LOCK,
    _autosave_dir,
    _autosave_state_problem,
    _default_state,
    _group_entry,
    _obj_group,
    _placed_group_state_problems,
    _prune_empty_group_state,
    _sanitize_placed_group_state,
    bump_project_generation,
    check_payload_project_guard,
    get_project_generation,
)

# save_autosave_payload on level switch: invalidate_caches(
#     "level_change",
#     exclude=("vfs_ensured_levels", "config_index", "spawn_data"))

from autosave_persistence import (  # noqa: E402
    _persist_autosave,
    _undo_history_state_locked,
    load_autosave_state,
    perform_redo,
    perform_undo,
    push_undo_snapshot,
    quarantine_corrupt_autosave,
    save_autosave_payload,
    get_undo_history_state,
)

from autosave_graph import (  # noqa: E402
    load_graph_payload,
    reset_graph_payload,
    save_graph_payload,
)