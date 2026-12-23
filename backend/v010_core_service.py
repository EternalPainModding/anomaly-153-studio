#!/usr/bin/env python3
"""
Anomaly Studio v0.1.1-alpha — Core Service Module (EN + RU only)
================================================================
Provides:
1. Console / Log Ring Buffer (`INFO`, `WARN`, `ERROR`, `SPAWN_CHECK`) with EN + RU messages
2. Structured Error Handler (`make_error_response`)
3. Undo / Redo History Stack + Persistent Project Autosave (`projects/<project>/autosave/`)
4. Basic 3D Placement State (`place`, `select`, `move`, `rotate_scale`, `delete`) with CFORM + LVID/GVID
5. Spawn & Load Check (`Query -> Console`) verifying Quest/Campaign/Dialog/3D Placement against packed `.db0` VFS
6. Working `.db0` Export directly into `<anomaly_path>/mods/` or `<mo2_path>/mods/<mod>/db/`

Author / Credits: EternalPain
"""
from __future__ import annotations
import sys
import copy
import json
import logging
from contextlib import contextmanager
import math
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_context  # noqa: E402
from studio_root import get_studio_root  # noqa: E402
from path_security import (  # noqa: E402
    escape_xml_attr,
    escape_xml_text,
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
    validate_identifier,
)

import settings_service
import db0_vfs
import graph_persistence
import quest_pin_schema
from atomic_io import atomic_copy_file, atomic_write_bytes, atomic_write_text, backup_existing_file  # noqa: E402
from placement_validation import (  # noqa: E402
    MAX_GROUP_ASSIGN_IDS,
    _PLACEMENT_CATEGORIES,
    _placement_ids,
    _placement_int,
    _placement_number,
    _placement_str,
    _placement_targets,
    normalize_placement_category,
)
from console_log import (  # noqa: E402
    CONSOLE_LOGS,
    _LOG_LOCK,
    _LOG_SEQ,
)
from autosave_service import (  # noqa: E402
    CURRENT_STATE,
    UNDO_STACK,
    REDO_STACK,
    _STATE_LOCK,
    _AUTOSAVE_LOCK,
    STUDIO_ROOT,
    PROJECTS_DIR,
    EXPORTS_DIR,
    MAX_PLACED_OBJECTS,
    MAX_GROUP_MOVE_DELTA,
    MAX_GROUP_ROTATE_DEG,
    MAX_ARRAY_COPIES,
    MIN_PLACED_SCALE,
    MAX_PLACED_SCALE,
    MAX_GROUP_STATE_LEVELS,
    MAX_GROUPS_PER_LEVEL,
    GROUP_NAME_MAX,
)

# M2.1: extracted module imports.  These are safe at top level because none
# of the extracted modules import v010_core_service at module top level
# (export_service only imports validate_quest_or_dialog_graph from v010
# lazily, inside a function body, to avoid a circular import).
import export_service  # noqa: E402
import spawn_check_service  # noqa: E402
import quest_validation_service  # noqa: E402
import placement_actions  # noqa: E402  (M2.1 placement CRUD; canonical impl, wired live via backend/routes/placement.py)
from placement_helpers import (  # noqa: E402  backward-compat names on v010
    PLACEMENT_OPS as _PLACEMENT_OPS,
    _group_locked_error,
    _placement_group_state_copy,
    _placement_locked,
    _rebind_placed_ai,
)
import debug_console_service  # noqa: E402  (M2.1 debug console; canonical impl, wired live via backend/routes/diagnostics.py)

# Quest graph helpers (promzone + export gates still import via v010 names).
_known_by_kind = quest_validation_service._known_by_kind
_ref_resolved = quest_validation_service._ref_resolved
_known_reference_ids = quest_validation_service._known_reference_ids

from debug_console_service import QUEST_RUNTIME_INSTANCES  # noqa: E402

logger = logging.getLogger(__name__)

_V010_SHIM_LOCK = threading.RLock()


def _autosave_module_shim_needed(*, include_limits: bool = False) -> bool:
    import autosave_service as _asm

    need = (
        _asm.CURRENT_STATE is not CURRENT_STATE
        or _asm.UNDO_STACK is not UNDO_STACK
        or _asm.REDO_STACK is not REDO_STACK
    )
    if include_limits:
        need = need or (
            _asm.MAX_PLACED_OBJECTS is not MAX_PLACED_OBJECTS
            or _asm.MAX_GROUP_MOVE_DELTA is not MAX_GROUP_MOVE_DELTA
            or _asm.MAX_GROUP_ROTATE_DEG is not MAX_GROUP_ROTATE_DEG
            or _asm.MAX_ARRAY_COPIES is not MAX_ARRAY_COPIES
            or _asm.MIN_PLACED_SCALE is not MIN_PLACED_SCALE
            or _asm.MAX_PLACED_SCALE is not MAX_PLACED_SCALE
            or _asm.MAX_GROUPS_PER_LEVEL is not MAX_GROUPS_PER_LEVEL
            or _asm.GROUP_NAME_MAX is not GROUP_NAME_MAX
        )
    return need


@contextmanager
def _v010_autosave_shim(*, include_limits: bool = False):
    """Rebind autosave_service module attrs only when v010 tests patched v010.*."""
    import autosave_service as _asm

    if not _autosave_module_shim_needed(include_limits=include_limits):
        yield
        return
    with _V010_SHIM_LOCK:
        saved = (
            _asm.CURRENT_STATE,
            _asm.UNDO_STACK,
            _asm.REDO_STACK,
        )
        saved_limits = ()
        if include_limits:
            saved_limits = (
                _asm.MAX_PLACED_OBJECTS,
                _asm.MAX_GROUP_MOVE_DELTA,
                _asm.MAX_GROUP_ROTATE_DEG,
                _asm.MAX_ARRAY_COPIES,
                _asm.MIN_PLACED_SCALE,
                _asm.MAX_PLACED_SCALE,
                _asm.MAX_GROUPS_PER_LEVEL,
                _asm.GROUP_NAME_MAX,
            )
        _asm.CURRENT_STATE, _asm.UNDO_STACK, _asm.REDO_STACK = (
            CURRENT_STATE,
            UNDO_STACK,
            REDO_STACK,
        )
        if include_limits:
            (
                _asm.MAX_PLACED_OBJECTS,
                _asm.MAX_GROUP_MOVE_DELTA,
                _asm.MAX_GROUP_ROTATE_DEG,
                _asm.MAX_ARRAY_COPIES,
                _asm.MIN_PLACED_SCALE,
                _asm.MAX_PLACED_SCALE,
                _asm.MAX_GROUPS_PER_LEVEL,
                _asm.GROUP_NAME_MAX,
            ) = (
                MAX_PLACED_OBJECTS,
                MAX_GROUP_MOVE_DELTA,
                MAX_GROUP_ROTATE_DEG,
                MAX_ARRAY_COPIES,
                MIN_PLACED_SCALE,
                MAX_PLACED_SCALE,
                MAX_GROUPS_PER_LEVEL,
                GROUP_NAME_MAX,
            )
        try:
            yield
        finally:
            _asm.CURRENT_STATE, _asm.UNDO_STACK, _asm.REDO_STACK = saved
            if include_limits:
                (
                    _asm.MAX_PLACED_OBJECTS,
                    _asm.MAX_GROUP_MOVE_DELTA,
                    _asm.MAX_GROUP_ROTATE_DEG,
                    _asm.MAX_ARRAY_COPIES,
                    _asm.MIN_PLACED_SCALE,
                    _asm.MAX_PLACED_SCALE,
                    _asm.MAX_GROUPS_PER_LEVEL,
                    _asm.GROUP_NAME_MAX,
                ) = saved_limits


@contextmanager
def _v010_debug_exec_shim():
    """Rebind dcs/console_log only when v010 test patches diverge from live modules."""
    import autosave_service as _asm
    import console_log as _cl
    import debug_console_service as _dcs

    need_asm = _autosave_module_shim_needed(include_limits=False)
    need_log = (
        _cl.CONSOLE_LOGS is not CONSOLE_LOGS
        or _cl._LOG_SEQ is not _LOG_SEQ
    )
    need_qri = _dcs.QUEST_RUNTIME_INSTANCES is not QUEST_RUNTIME_INSTANCES
    if not (need_asm or need_log or need_qri):
        yield
        return
    with _V010_SHIM_LOCK:
        saved_asm = (_asm.CURRENT_STATE, _asm.UNDO_STACK, _asm.REDO_STACK)
        saved_qri = _dcs.QUEST_RUNTIME_INSTANCES
        saved_log = (_cl.CONSOLE_LOGS, _cl._LOG_SEQ)
        _asm.CURRENT_STATE, _asm.UNDO_STACK, _asm.REDO_STACK = (
            CURRENT_STATE,
            UNDO_STACK,
            REDO_STACK,
        )
        _dcs.QUEST_RUNTIME_INSTANCES = QUEST_RUNTIME_INSTANCES
        _cl.CONSOLE_LOGS, _cl._LOG_SEQ = CONSOLE_LOGS, _LOG_SEQ
        try:
            yield
        finally:
            _asm.CURRENT_STATE, _asm.UNDO_STACK, _asm.REDO_STACK = saved_asm
            _dcs.QUEST_RUNTIME_INSTANCES = saved_qri
            _cl.CONSOLE_LOGS, _cl._LOG_SEQ = saved_log

# Locking model (the HTTP server and the native IPC pool call these
# services from several threads):
# - _LOG_LOCK guards CONSOLE_LOGS/_LOG_SEQ.
# - _STATE_LOCK guards CURRENT_STATE, UNDO_STACK, REDO_STACK and
#   QUEST_RUNTIME_INSTANCES.  RLock: placement/undo helpers re-enter.
# - _AUTOSAVE_LOCK serializes autosave snapshot+write so an older
#   snapshot can never overwrite a newer one.  It is only ever taken
#   *without* _STATE_LOCK held (the snapshot re-acquires _STATE_LOCK
#   briefly), and foreign callbacks (find_nearest_ai_fn, project
#   service, VFS) are never called under _STATE_LOCK.

# ---------------------------------------------------------------------------
# 1. CONSOLE / LOG PANEL RING BUFFER (EN + RU)
#
# Backward-compatibility shim: the implementation lives in
# backend/console_log.py, but these functions are defined in this module's
# scope so they close over v010_core_service's own module-level
# CONSOLE_LOGS/_LOG_SEQ/_LOG_LOCK.  That keeps the names patchable via
# mock.patch.object(v010, "NAME") (used by tests/test_qa_fixes_20261220.py).
# ---------------------------------------------------------------------------


def append_log(level: str, msg_en: str, msg_ru: Optional[str] = None, category: str = "system", details: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Append an entry to the console log ring buffer (max 500 entries)."""
    global _LOG_SEQ
    with _LOG_LOCK:
        _LOG_SEQ += 1
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        entry = {
            "id": _LOG_SEQ,
            "ts": ts,
            "level": level.upper(),  # INFO, WARN, ERROR, SPAWN_CHECK
            "category": category,
            "msg_en": msg_en,
            "msg_ru": msg_ru or msg_en,
            "details": details or {},
        }
        CONSOLE_LOGS.append(entry)
        if len(CONSOLE_LOGS) > 500:
            del CONSOLE_LOGS[: len(CONSOLE_LOGS) - 500]
        return entry


def get_logs(since_id: int = 0, level_filter: str = "ALL") -> Dict[str, Any]:
    """Return log entries with id > since_id, optionally filtered by level."""
    lvl = (level_filter or "ALL").upper()
    with _LOG_LOCK:
        items = [
            e for e in CONSOLE_LOGS
            if e["id"] > since_id and (lvl == "ALL" or e["level"] == lvl or (lvl == "SPAWN_CHECK" and e["category"] == "spawn_check"))
        ]
        return {
            "ok": True,
            "logs": items,
            "latest_id": _LOG_SEQ,
            "total_buffered": len(CONSOLE_LOGS),
        }


def clear_logs() -> Dict[str, Any]:
    """Clear the console log ring buffer and record an INFO entry."""
    with _LOG_LOCK:
        CONSOLE_LOGS.clear()
        append_log("INFO", "Console log cleared.", "Журнал консоли очищен.", category="system")
        return {"ok": True, "logs": list(CONSOLE_LOGS), "latest_id": _LOG_SEQ}


def make_error_response(code: str, msg_en: str, msg_ru: str, hint_en: str = "", hint_ru: str = "", exc: Optional[Exception] = None) -> Dict[str, Any]:
    """Build a structured error dict and append an ERROR entry to the log."""
    detail = f" ({type(exc).__name__}: {exc})" if exc else ""
    append_log("ERROR", f"[{code}] {msg_en}{detail}", f"[{code}] {msg_ru}{detail}", category="error")
    return {
        "ok": False,
        "code": code,
        "error": f"{msg_en}{detail}",
        "message_en": f"{msg_en}{detail}",
        "message_ru": f"{msg_ru}{detail}",
        "hint_en": hint_en,
        "hint_ru": hint_ru or hint_en,
    }


# ---------------------------------------------------------------------------
# 2. UNDO / REDO STACK + PERSISTENT AUTOSAVE (Quests, Dialogs, 3D Placement)
# ---------------------------------------------------------------------------


# M2.4: autosave / undo / graph persistence — canonical implementation in
# autosave_service (live routes import autosave_service directly).
from autosave_service import (  # noqa: E402
    get_project_generation,
    bump_project_generation,
    check_payload_project_guard,
    _sanitize_placed_group_state,
    _placed_group_state_problems,
    _group_entry,
    _obj_group,
    _prune_empty_group_state,
    _autosave_dir,
    _default_state,
    _autosave_state_problem,
    quarantine_corrupt_autosave,
    load_autosave_state,
    _persist_autosave,
    push_undo_snapshot,
    perform_undo,
    perform_redo,
    save_autosave_payload,
    save_graph_payload,
    load_graph_payload,
    reset_graph_payload,
    get_undo_history_state,
    _undo_history_state_locked,
)

# ---------------------------------------------------------------------------
# 3. 3D PLACEMENT CRUD (Place, Select, Move, Rotate/Scale, Delete)
# ---------------------------------------------------------------------------

def handle_placement_action(body: Dict[str, Any], find_nearest_ai_fn=None,
                            get_ground_height_fn=None) -> Dict[str, Any]:
    """Thin shim: delegate to placement_actions with v010-rebindable state."""
    with _v010_autosave_shim(include_limits=True):
        return placement_actions.handle_placement_action(
            body,
            find_nearest_ai_fn=find_nearest_ai_fn,
            get_ground_height_fn=get_ground_height_fn,
        )

# 4. SPAWN & LOAD CHECK (Query -> Console) AGAINST PACKED .DB0 VFS
#
# Backward-compatibility shim: the implementation lives in
# backend/spawn_check_service.py, but this function is defined in this
# module's scope so it closes over v010_core_service's own module-level
# CURRENT_STATE (rebound at line ~198) and _STATE_LOCK. That keeps the name
# patchable via mock.patch.object(v010, "NAME") (used by
# tests/test_qa_fixes_20261220.py). This matches the console_log /
# autosave_service / placement_actions precedent: the extracted module owns
# the logic; v010 keeps shims so existing tests keep working.
# ---------------------------------------------------------------------------


def run_spawn_and_load_check(payload: Dict[str, Any], quest_logic_mod=None) -> Dict[str, Any]:
    """Backward-compatible shim over backend/spawn_check_service.py.

    Closes over v010's own CURRENT_STATE/_STATE_LOCK so tests
    patching v010.CURRENT_STATE keep working (same precedent as
    console_log / autosave_service / placement_actions). The real
    implementation lives in spawn_check_service.run_spawn_and_load_check
    and closes over autosave_service's module-level state instead; v010's
    CURRENT_STATE is injected via the `state` parameter so the shim reads
    v010's own state, not autosave_service's copy.
    """
    return spawn_check_service.run_spawn_and_load_check(
        payload, quest_logic_mod=quest_logic_mod, state=CURRENT_STATE)


# ---------------------------------------------------------------------------
# 5. WORKING .DB0 EXPORT FOR USER INSTALLS (Anomaly /mods/ + MO2 /mods/<mod>/db/)
# ---------------------------------------------------------------------------
def _validate_quest_edits_for_export(quest_edits: Dict[str, Any]) -> Dict[str, Any]:
    """Quest-graph validation gate for the .db0 export (audit fix).

    Builds a graph from the edited quests (edges = give_task(...) to
    other *edited* quests; references to vanilla quests are not
    dangling) and runs validate_quest_or_dialog_graph on it.
    Condlist syntax errors and exit-less cycles are real ERRORs that
    block the export; invalid quest ids / non-object entries (which
    the exporter skips) are reported as WARNings instead of being
    dropped silently."""
    return export_service._validate_quest_edits_for_export(quest_edits)


def export_project_to_db0(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compiles active project quests, string tables, and placed 3D objects into
    `projects/<project>/gamedata/` and packs a valid Anomaly 1.5.3 `.db0` archive:
    - Always writes `exports/<archive_name>.db0`
    - Optionally deploys directly to `<anomaly_path>/mods/<archive_name>.db0` or
      `<mo2_path>/mods/<mod_name>/db/<archive_name>.db0`
    - Verifies the packed `.db0` by reading back its TOC via `db0_vfs.read_db0_toc`!
    """
    return export_service.export_project_to_db0(
        payload,
        state=CURRENT_STATE,
        projects_dir=PROJECTS_DIR,
        exports_dir=EXPORTS_DIR,
    )


# Initialize startup log and autosave state
load_autosave_state(
    settings_service.load_settings().get("active_project", "default"),
    apply_to_current=True,
)
append_log(
    "INFO",
    "Anomaly Studio v0.1.1-alpha backend initialized (EN/RU, direct .db0 VFS, Author: EternalPain).",
    "Бэкенд Anomaly Studio v0.1.1-alpha инициализирован (EN/RU, прямая VFS .db0, Автор: EternalPain).",
    category="system",
)


# ---------------------------------------------------------------------------
# 6. SDK BEST PRACTICES: MANIFEST, HOT-RELOAD, GRAPH SOFTLOCK VALIDATOR & DEBUG CONSOLE
# ---------------------------------------------------------------------------


def get_sdk_manifest(has_fast_cform: bool = True) -> Dict[str, Any]:
    vfs = db0_vfs.get_global_vfs()
    st = settings_service.load_settings()
    return {
        "ok": True,
        "sdk_name": "S.T.A.L.K.E.R. Anomaly 1.5.3 Studio SDK",
        "sdk_version": "0.1.1-alpha",
        "schema_version": "1.0.0",
        "author": "EternalPain",
        "supported_languages": ["en", "ru"],
        "capabilities": {
            "db0_vfs_direct_read": True,
            "db0_archives_mounted": vfs.total_archives,
            "db0_files_indexed": len(vfs.entries),
            "c_fast_cform_raycast": bool(has_fast_cform),
            "command_pattern_undo_redo": True,
            "autosave_crash_recovery": True,
            "quest_softlock_validator": True,
            "quest_runtime_simulator": True,
            "hot_reload": True,
            "console_exec": studio_context.QA_ENABLED,
            "unavailable_features": sorted(studio_context.UNAVAILABLE_FEATURES),
        },
        "active_project": st.get("active_project", "default"),
        "endpoints": [
            {"method": "GET", "path": "/api/sdk/manifest", "description": "Self-documenting SDK manifest, SemVer & capabilities"},
            {"method": "POST", "path": "/api/sdk/hot_reload", "description": "Hot-reload .db0 VFS and project state without restart"},
            {"method": "GET", "path": "/api/undo_state", "description": "Inspect granular Command-Pattern Undo/Redo stack"},
            {"method": "POST", "path": "/api/undo", "description": "Undo last mutating command"},
            {"method": "POST", "path": "/api/redo", "description": "Redo last undone command"},
            {"method": "POST", "path": "/api/quests/validate_graph", "description": "Validate quest/dialog graph for softlocks, cycles, orphans, and syntax"},
            {"method": "POST", "path": "/api/console_logs/exec", "description": "Execute interactive debug console commands (quest.complete, quest.reset, quest.abandon, quest.validate, vfs.reload)"},
            {"method": "POST", "path": "/api/placement/action", "description": "3D Level Editor entity CRUD with CFORM/AI LVID/GVID snapping"},
            {"method": "POST", "path": "/api/spawn_load_check", "description": "Full pre-flight Spawn & Load verification against .db0 VFS"},
            {"method": "POST", "path": "/api/export_db0", "description": "Compile and pack verified .db0 mod archive"},
        ],
    }


def perform_hot_reload() -> Dict[str, Any]:
    """Thin shim over debug_console_service.perform_hot_reload."""
    with _v010_autosave_shim(include_limits=False):
        return debug_console_service.perform_hot_reload()



def extract_quest_references(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """World references a quest node depends on (Paket G)."""
    return quest_validation_service.extract_quest_references(node)


def validate_quest_or_dialog_graph(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Backward-compatible shim over backend/quest_validation_service.py.

    The real implementation lives in
    quest_validation_service.validate_quest_or_dialog_graph and closes
    over autosave_service's module-level state. v010's shim stays a
    separate function object so mock.patch.object(v010, ...) tests keep
    working (same precedent as console_log / autosave_service /
    placement_actions). Live routes call this shim, which delegates to
    the extracted module.
    """
    return quest_validation_service.validate_quest_or_dialog_graph(payload)


def execute_debug_console_command(cmd_line: str) -> Dict[str, Any]:
    """Thin shim: delegate to debug_console_service with v010 state."""
    with _v010_debug_exec_shim():
        return debug_console_service.execute_debug_console_command(cmd_line)

