"""Placement helpers and shared utilities (M2.1 split)."""
from __future__ import annotations

import logging
import math
import uuid
from typing import Any, Dict, List

import autosave_service
from autosave_service import check_payload_project_guard
from console_log import append_log, make_error_response
from placement_validation import (
    MAX_GROUP_ASSIGN_IDS,
    _placement_ids,
    _placement_int,
    _placement_number,
    _placement_str,
    _placement_targets,
    normalize_placement_category,
)

logger = logging.getLogger(__name__)

PLACEMENT_OPS = ("list", "place", "move", "update", "rotate_scale",
                  "delete", "clear", "group_assign", "group_move",
                  "group_delete", "group_duplicate", "group_rotate",
                  "group_align", "group_distribute", "group_array",
                  "group_paste", "group_state", "object_visibility")


def _group_locked_error(level: str, group: str, what: str) -> Dict[str, Any]:
    label = group or "(ungrouped)"
    return make_error_response(
        "GROUP_LOCKED",
        f"Group '{label}' on {level} is locked in the editor; "
        f"{what} refused and nothing was changed. Unlock the group "
        "first (group filter -> Lock checkbox). Locked/hidden is "
        "editor-only: the objects still export.",
        f"Группа '{label}' на уровне {level} заблокирована в "
        f"редакторе; действие отклонено, ничего не изменено. "
        "Сначала разблокируйте группу.")


def _valid_level_name(level: str) -> bool:
    """A level name used as a placement state key must be a single safe
    path component: not '.' / '..' and free of path or drive separators
    (no traversal, no absolute paths). An empty name is allowed here --
    it falls back to the active level below -- but '.' / '..' / separators
    are rejected outright because they are truthy and would be used as-is."""
    if not isinstance(level, str):
        return False
    level = level.strip()
    if level in (".", "..") or "/" in level or "\\" in level or ":" in level:
        return False
    return True


def _placement_group_state_copy() -> Dict[str, Any]:
    """Sanitized copy for API results.  Caller holds autosave_service._STATE_LOCK."""
    return autosave_service._sanitize_placed_group_state(
        autosave_service.CURRENT_STATE.get("placed_group_state"))


def _placement_locked(targets, level, op):
    """Error response if any target sits in a locked group."""
    locked = [o for o in targets
              if autosave_service._group_entry(level, autosave_service._obj_group(o))["locked"]]
    if not locked:
        return None
    names = ", ".join(str(o.get("name") or o.get("id"))
                      for o in locked[:10])
    return make_error_response(
        "GROUP_LOCKED",
        f"{op} refused: {len(locked)} object(s) are in a locked "
        f"group ({names}); nothing was changed. Unlock the group "
        "first. Locked/hidden is editor-only: the objects still "
        "export.",
        f"{op} отклонён: объекты в заблокированной группе; "
        "ничего не изменено.")


def _rebind_placed_ai(level, entries, find_nearest_ai_fn, op):
    """Rebind LVID/GVID for placed objects at new positions.

    entries: [(object_id, x, y, z), ...].  The foreign callback
    never runs under autosave_service._STATE_LOCK.  Returns how many objects got
    fresh AI ids; failures keep the old ids and are simply not
    counted (callers report the count honestly).  Paket AD:
    duplicate/array copies used to inherit the source LVID/GVID
    even when offset far away, so the Lua export spawned them
    with AI ids belonging to the source position.
    """
    if not find_nearest_ai_fn or not entries:
        return 0
    ai_updates: Dict[str, Dict[str, int]] = {}
    for obj_id, mx, my, mz in entries:
        try:
            ai_res = find_nearest_ai_fn(level, mx, my, mz)
            upd: Dict[str, int] = {}
            if isinstance(ai_res, dict):
                if "level_vertex_id" in ai_res:
                    upd["lvid"] = int(ai_res["level_vertex_id"])
                elif "vertex_id" in ai_res:
                    upd["lvid"] = int(ai_res["vertex_id"])
                if "game_vertex_id" in ai_res:
                    upd["gvid"] = int(ai_res["game_vertex_id"])
            if upd:
                ai_updates[obj_id] = upd
        except Exception:
            logger.debug(
                "find_nearest_ai_fn failed for %s of %s",
                op, obj_id, exc_info=True)
    rebound = 0
    if ai_updates:
        with autosave_service._STATE_LOCK:
            for obj in autosave_service.CURRENT_STATE.get("placed_objects") or []:
                if isinstance(obj, dict) \
                        and obj.get("id") in ai_updates:
                    obj.update(ai_updates[obj["id"]])
                    rebound += 1
    return rebound


def _snap_y_to_ground(level: str, x: float, z: float,
                      get_ground_height_fn) -> float | None:
    """Snap y to the CFORM/terrain height at (x, z) if a ground-height
    provider is available.  Returns the snapped y (rounded), or None when
    the provider is absent, errors, or returns a non-finite value --
    callers keep the original y honestly rather than inventing terrain."""
    if get_ground_height_fn is None:
        return None
    try:
        cand = get_ground_height_fn(level, x, z)
    except Exception:
        logger.debug("get_ground_height_fn failed for %s", level,
                     exc_info=True)
        return None
    if isinstance(cand, bool) or not isinstance(cand, (int, float)) \
            or not math.isfinite(cand):
        return None
    return round(float(cand), 3)

