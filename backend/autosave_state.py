#!/usr/bin/env python3
"""
backend/autosave_state.py — Shared autosave runtime state and placement caps.

Module-level globals (`CURRENT_STATE`, undo/redo stacks, locks, generation)
and placement group-state helpers. Imported by other autosave_* modules and
re-exported through `autosave_service`.
"""
from __future__ import annotations

import logging
import math
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from path_security import safe_join, sanitize_component

import project_scope  # noqa: F401 — used by check_payload_project_guard

logger = logging.getLogger(__name__)

import autosave_access as ag  # patched globals via facade

# ---------------------------------------------------------------------------
# Locking model (the HTTP server and the native IPC pool call these services
# from several threads):
# - _STATE_LOCK guards CURRENT_STATE, UNDO_STACK, REDO_STACK and
#   QUEST_RUNTIME_INSTANCES.  RLock: placement/undo helpers re-enter.
# - _AUTOSAVE_LOCK serializes autosave snapshot+write so an older
#   snapshot can never overwrite a newer one.  It is only ever taken
#   *without* _STATE_LOCK held (the snapshot re-acquires _STATE_LOCK
#   briefly), and foreign callbacks (find_nearest_ai_fn, project
#   service, VFS) are never called under _STATE_LOCK.
# ---------------------------------------------------------------------------
_STATE_LOCK = threading.RLock()
_AUTOSAVE_LOCK = threading.RLock()

# ---------------------------------------------------------------------------
# 1. UNDO / REDO STACK + PERSISTENT AUTOSAVE STATE
# ---------------------------------------------------------------------------
CURRENT_STATE: Dict[str, Any] = {
    "project": "default",
    "active_level": "l01_escape",
    "active_campaign": "tm_escape.ltx",
    "active_dialog": "inf_trader_buy_transitions",
    "placed_objects": [],
    # Paket N: editor group/layer state per level+group:
    # {level: {group: {"visible": bool, "locked": bool}}}.  Only
    # non-default entries are stored (visible+unlocked = absent).
    # Editor-only: hidden/locked objects still export.
    "placed_group_state": {},
    "quest_edits": {},
    "dialog_edits": {},
    # Paket L: whole quest/dialog authoring graphs per project,
    # keyed "<kind>:<graph_id>" (see graph_persistence).
    "graphs": {},
    "updated_at": "",
}
UNDO_STACK: List[Dict[str, Any]] = []
REDO_STACK: List[Dict[str, Any]] = []

# Monotonic project generation lives on autosave_service._PROJECT_GENERATION so
# tests patching autosave_service._PROJECT_GENERATION still reset the counter.


def get_project_generation() -> int:
    with ag._STATE_LOCK:
        return ag._PROJECT_GENERATION


def bump_project_generation() -> int:
    import autosave_service as facade  # noqa: PLC0415 — mutate facade-owned counter

    with ag._STATE_LOCK:
        facade._PROJECT_GENERATION += 1
        return facade._PROJECT_GENERATION


def check_payload_project_guard(payload: Any,
                                check_project: bool = True) -> Optional[Dict[str, Any]]:
    """Error dict when *payload* predates a project switch, else None."""
    from project_scope import check_project_guard

    with ag._STATE_LOCK:
        active = str(ag.CURRENT_STATE.get("project") or "default")
        generation = ag._PROJECT_GENERATION
    return check_project_guard(
        payload, active_project=active, generation=generation,
        check_project=check_project)


# Paket N caps (fuzz/stress): bounded placed-object and group state
# so a crafted autosave/placement payload cannot grow state without
# limit.  Generous for real authoring (a level base is tens of
# objects, not thousands).
MAX_PLACED_OBJECTS = 10_000
# Paket X: group_move delta cap per axis (metres).  Levels are a
# few km across; a bigger delta is a typo, not authoring.
MAX_GROUP_MOVE_DELTA = 10_000.0
# Paket Z: group_rotate angle cap (degrees, before normalising to
# (-180, 180]).  Ten full turns is authoring headroom, not a typo
# amplifier; bigger values are refused, nothing changes.
MAX_GROUP_ROTATE_DEG = 3_600.0
# Paket AD: group_array additional copies per selected object.
# 100 steps of e.g. fence/lamp posts is generous authoring; the
# placed-object cap still bounds the total, and the total span
# per axis is capped like a group_move delta (typo guard).
MAX_ARRAY_COPIES = 100
# Paket AA: editor scale bounds.  Scale is editor-only (the engine
# spawn record / alife_create has position+angle, no scale), but it
# still must stay a sane positive factor: 0/negative/huge values
# made objects invisible or viewport-breaking and were persisted
# silently.  Refused before mutation/undo, like the other caps.
MIN_PLACED_SCALE = 0.05
MAX_PLACED_SCALE = 20.0
MAX_GROUP_STATE_LEVELS = 256
MAX_GROUPS_PER_LEVEL = 512
GROUP_NAME_MAX = 64


def _sanitize_placed_objects(raw: Any) -> List[Dict[str, Any]]:
    """Drop malformed placed-object stubs on load (Wave 1).

    A valid entry needs id, level, name, and numeric x/y/z.  Broken
    autosave fixtures (e.g. ``{"id": "o1"}`` only) must not poison every
    map or fail spawn/load checks for the whole project.
    """
    clean: List[Dict[str, Any]] = []
    if not isinstance(raw, list):
        return clean
    for obj in raw:
        if not isinstance(obj, dict):
            continue
        oid = obj.get("id")
        if not isinstance(oid, str) or not oid.strip():
            continue
        level = obj.get("level")
        if not isinstance(level, str) or not level.strip():
            continue
        name = obj.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            x = float(obj.get("x"))
            y = float(obj.get("y"))
            z = float(obj.get("z"))
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (x, y, z)):
            continue
        scale_raw = obj.get("scale", 1.0)
        try:
            scale = float(scale_raw)
        except (TypeError, ValueError):
            scale = 1.0
        if not MIN_PLACED_SCALE <= scale <= MAX_PLACED_SCALE:
            scale = 1.0
        entry = dict(obj)
        entry["id"] = oid.strip()
        entry["level"] = level.strip()
        entry["name"] = name.strip()
        entry["x"], entry["y"], entry["z"] = x, y, z
        entry["scale"] = scale
        grp = entry.get("group")
        if grp is not None:
            entry["group"] = grp.strip()[:GROUP_NAME_MAX] \
                if isinstance(grp, str) else ""
        if entry.get("hidden") is not True:
            entry.pop("hidden", None)
        clean.append(entry)
    return clean[:MAX_PLACED_OBJECTS]


def _sanitize_placed_group_state(raw: Any) -> Dict[str, Any]:
    """Clean copy of placed_group_state (invalid entries dropped).

    Shape: {level: {group: {"visible": bool, "locked": bool}}}.
    Default entries (visible and unlocked) are dropped so the
    stored state only carries real deviations.  Used on load, so a
    hand-edited/corrupt nested entry degrades to defaults instead
    of breaking the editor or quarantining the whole autosave.
    """
    clean: Dict[str, Any] = {}
    if not isinstance(raw, dict):
        return clean
    for level, groups in list(raw.items())[:MAX_GROUP_STATE_LEVELS]:
        if not isinstance(level, str) or not level.strip() \
                or len(level) > 128 or not isinstance(groups, dict):
            continue
        level_clean: Dict[str, Any] = {}
        for group, entry in list(groups.items())[:MAX_GROUPS_PER_LEVEL]:
            if not isinstance(group, str) \
                    or len(group.strip()) > GROUP_NAME_MAX \
                    or not isinstance(entry, dict):
                continue
            visible = entry.get("visible", True)
            locked = entry.get("locked", False)
            if not isinstance(visible, bool) \
                    or not isinstance(locked, bool):
                continue
            if visible and not locked:
                continue  # default: not stored
            level_clean[group.strip()] = {
                "visible": visible, "locked": locked}
        if level_clean:
            clean[level.strip()] = level_clean
    return clean


def _placed_group_state_problems(raw: Any) -> List[str]:
    """Strict problems for an autosave *payload* (reject, not drop)."""
    if not isinstance(raw, dict):
        return ["'placed_group_state' must be an object"]
    problems: List[str] = []
    if len(raw) > MAX_GROUP_STATE_LEVELS:
        problems.append(
            f"'placed_group_state' has {len(raw)} levels "
            f"(limit {MAX_GROUP_STATE_LEVELS})")
    for level, groups in raw.items():
        if not isinstance(level, str) or not level.strip() \
                or len(level) > 128:
            problems.append(
                f"placed_group_state level {level!r} is not a usable "
                "level name")
            continue
        if not isinstance(groups, dict):
            problems.append(
                f"placed_group_state[{level!r}] must be an object")
            continue
        if len(groups) > MAX_GROUPS_PER_LEVEL:
            problems.append(
                f"placed_group_state[{level!r}] has {len(groups)} "
                f"groups (limit {MAX_GROUPS_PER_LEVEL})")
        for group, entry in groups.items():
            if not isinstance(group, str) \
                    or len(group.strip()) > GROUP_NAME_MAX:
                problems.append(
                    f"placed_group_state[{level!r}] group {group!r} "
                    f"must be a string of at most {GROUP_NAME_MAX} "
                    "characters")
            elif not isinstance(entry, dict) or any(
                    k in entry and not isinstance(entry[k], bool)
                    for k in ("visible", "locked")):
                problems.append(
                    f"placed_group_state[{level!r}][{group!r}] must "
                    "be an object with boolean 'visible'/'locked'")
        if len(problems) >= 20:
            problems.append("... further placed_group_state problems "
                            "omitted")
            break
    return problems


def _group_entry(level: str, group: str) -> Dict[str, bool]:
    """Effective {visible, locked} for level+group (defaults applied).

    Caller holds _STATE_LOCK (or accepts a racy read of a bool)."""
    state = ag.CURRENT_STATE.get("placed_group_state")
    entry = None
    if isinstance(state, dict):
        groups = state.get(level)
        if isinstance(groups, dict):
            entry = groups.get(group)
    if isinstance(entry, dict):
        return {"visible": entry.get("visible", True) is not False,
                "locked": entry.get("locked", False) is True}
    return {"visible": True, "locked": False}


def _obj_group(obj: Any) -> str:
    """Placed object's group name ('' for ungrouped/corrupt)."""
    if isinstance(obj, dict) and isinstance(obj.get("group"), str):
        return obj["group"].strip()
    return ""


def _prune_empty_group_state() -> None:
    """Drop group-state entries whose group has no objects left.

    Caller holds _STATE_LOCK.  Keeps renamed/emptied groups from
    resurrecting stale hidden/locked flags when the name is reused
    later; group_state can only be set for groups with objects, so
    an empty entry is always stale."""
    state = ag.CURRENT_STATE.get("placed_group_state")
    if not isinstance(state, dict) or not state:
        return
    present = set()
    for obj in ag.CURRENT_STATE.get("placed_objects") or []:
        if isinstance(obj, dict):
            present.add((obj.get("level") or "",
                         (obj.get("group") or "").strip()
                         if isinstance(obj.get("group"), str) else ""))
    pruned: Dict[str, Any] = {}
    for level, groups in state.items():
        if not isinstance(groups, dict):
            continue
        kept = {g: e for g, e in groups.items()
                if (level, g) in present}
        if kept:
            pruned[level] = kept
    ag.CURRENT_STATE["placed_group_state"] = pruned


def _autosave_dir(project: str = "default", create: bool = True) -> Path:
    # Project name comes from the request query/state: never let it
    # traverse out of projects/ (e.g. project=../../etc).
    import autosave_service as facade  # noqa: PLC0415 — tests patch facade.PROJECTS_DIR

    d = safe_join(facade.PROJECTS_DIR, sanitize_component(project), "autosave")
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def _default_state(project: str) -> Dict[str, Any]:
    return {
        "project": sanitize_component(project),
        "active_level": "l01_escape",
        "active_campaign": "tm_escape.ltx",
        "active_dialog": "inf_trader_buy_transitions",
        "placed_objects": [],
        "placed_group_state": {},
        "quest_edits": {},
        "dialog_edits": {},
        "graphs": {},
        "updated_at": "",
    }


def _autosave_state_problem(loaded: Any) -> Optional[str]:
    """None if *loaded* is a usable state dict, else the problem."""
    if not isinstance(loaded, dict):
        return "autosave state is not a JSON object"
    if "placed_objects" in loaded and not isinstance(loaded["placed_objects"], list):
        return "'placed_objects' is not a list"
    if "placed_group_state" in loaded and not isinstance(
            loaded["placed_group_state"], dict):
        return "'placed_group_state' is not an object"
    for k in ("quest_edits", "dialog_edits", "graphs"):
        if k in loaded and not isinstance(loaded[k], dict):
            return f"'{k}' is not an object"
    return None

