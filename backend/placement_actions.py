#!/usr/bin/env python3
"""
backend/placement_actions.py — 3D Placement CRUD (Place, Move, Delete, Groups).

Extracted from backend/v010_core_service.py (M2.1 slice: placement CRUD).
The real `handle_placement_action` logic lives here, sharing
`autosave_service.py`'s module-level state (`CURRENT_STATE`,
`UNDO_STACK`, `REDO_STACK`, `_STATE_LOCK`, `_AUTOSAVE_LOCK`,
`_PROJECT_GENERATION`) — one runtime copy, matching the
console_log/autosave precedent.

`v010_core_service.py` keeps its own backward-compatible shim
(closing over v010's own module-level globals) so the existing
`test_paket_*` suite — which patches `v010.<name>` and calls
`v010.handle_placement_action` — keeps passing unmodified.  This
module is tested directly through its own namespace.
"""

from __future__ import annotations

import copy
import logging
import math
import uuid
from typing import Any, Dict, List

from autosave_service import (  # noqa: E402
    CURRENT_STATE,
    UNDO_STACK,
    REDO_STACK,
    _STATE_LOCK,
    MAX_PLACED_OBJECTS,
    MAX_GROUP_MOVE_DELTA,
    MAX_GROUP_ROTATE_DEG,
    MAX_ARRAY_COPIES,
    MIN_PLACED_SCALE,
    MAX_PLACED_SCALE,
    MAX_GROUPS_PER_LEVEL,
    GROUP_NAME_MAX,
    push_undo_snapshot,
    _persist_autosave,
    check_payload_project_guard,
    _sanitize_placed_group_state,
    _group_entry,
    _obj_group,
    _prune_empty_group_state,
)
from console_log import (  # noqa: E402
    append_log,
    make_error_response,
)
from placement_validation import (  # noqa: E402
    MAX_GROUP_ASSIGN_IDS,
    _placement_ids,
    _placement_int,
    _placement_number,
    _placement_str,
    _placement_targets,
    normalize_placement_category,
)

logger = logging.getLogger(__name__)
_PLACEMENT_OPS = ("list", "place", "move", "update", "rotate_scale",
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
    """Sanitized copy for API results.  Caller holds _STATE_LOCK."""
    return _sanitize_placed_group_state(
        CURRENT_STATE.get("placed_group_state"))


def _placement_locked(targets, level, op):
    """Error response if any target sits in a locked group."""
    locked = [o for o in targets
              if _group_entry(level, _obj_group(o))["locked"]]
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
    never runs under _STATE_LOCK.  Returns how many objects got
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
        with _STATE_LOCK:
            for obj in CURRENT_STATE.get("placed_objects") or []:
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


def handle_placement_action(body: Dict[str, Any], find_nearest_ai_fn=None,
                            get_ground_height_fn=None) -> Dict[str, Any]:
    """Placement CRUD.  Audit fix: EVERYTHING is validated before any
    mutation or undo snapshot -- an unknown op or a bad coordinate
    must not change active_level, move an object halfway (x applied,
    y rejected), consume an undo slot, or raise a 500."""
    if not isinstance(body, dict):
        return make_error_response(
            "INVALID_PLACEMENT_PAYLOAD", "Placement payload must be an object.",
            "Данные размещения должны быть объектом.")
    op_raw = body.get("op") or "list"
    if not isinstance(op_raw, str) or op_raw.lower() not in _PLACEMENT_OPS:
        return make_error_response(
            "INVALID_OP", f"Unknown placement op: {op_raw}",
            f"Неизвестная операция размещения: {op_raw}")
    op = op_raw.lower()
    if op != "list":
        guard_error = check_payload_project_guard(body)
        if guard_error is not None:
            return guard_error
    problems: List[str] = []
    level = _placement_str(body, "level", "", problems)
    if problems:
        return make_error_response(
            "INVALID_PLACEMENT_PAYLOAD",
            "Invalid placement payload: " + "; ".join(problems),
            "Некорректные данные размещения: " + "; ".join(problems))

    # M3.2: harden level loading -- never let an unsafe level name
    # ('.' / '..' / path separators) become a placement state key or
    # dir segment. Checked before the active-level fallback so '.'/'..'
    # (which are truthy) are rejected outright; an empty name falls back
    # to the active level as before.
    if op != "list" and not _valid_level_name(level):
        return make_error_response(
            "INVALID_LEVEL",
            f"Unsafe level name: {level!r}",
            f"Unsafe level name: {level!r}",
        )

    with _STATE_LOCK:
        level = level or CURRENT_STATE.get("active_level") or "l01_escape"
        objs_snapshot = CURRENT_STATE.get("placed_objects") or []

    if op == "list":
        with _STATE_LOCK:
            CURRENT_STATE["active_level"] = level
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            return {
                "ok": True, "level": level,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level", level) == level],
                "all_objects": objs,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }

    if op == "place":
        section = _placement_str(body, "section", "stalker_sim_ecolog", problems)
        # Explicit empty mesh means "no mesh" (logic objects like
        # campfires): it must stay empty so the role placeholder
        # shows.  The old _placement_str default silently turned
        # "" into an ecologist NPC mesh, so the station campfire
        # rendered as a scientist (2026-12-20 diagnosis).  Only a
        # *missing* mesh key keeps the NPC default for the manual
        # place flow.
        if "mesh" in body and isinstance(body.get("mesh"), str):
            mesh = body["mesh"].strip()
        else:
            mesh = _placement_str(body, "mesh", "actors\\stalker_ecologist\\stalker_ecolog.ogf", problems)
        category = normalize_placement_category(
            section,
            _placement_str(body, "category", "item", problems),
        )
        x = round(_placement_number(body, "x", -145.0, problems), 3)
        y = round(_placement_number(body, "y", -19.8, problems), 3)
        z = round(_placement_number(body, "z", -145.0, problems), 3)
        rot_y = round(_placement_number(body, "rot_y", 0.0, problems), 2)
        scale = round(_placement_number(body, "scale", 1.0, problems), 3)
        if not MIN_PLACED_SCALE <= scale <= MAX_PLACED_SCALE:
            problems.append(
                f"'scale' must be between {MIN_PLACED_SCALE:g} and "
                f"{MAX_PLACED_SCALE:g} (editor-only factor; the engine "
                "spawn has no scale, objects spawn at scale 1 in-game)")
        lvid = _placement_int(body, "lvid", 0, problems)
        gvid = _placement_int(body, "gvid", 362, problems)
        story_id = _placement_str(body, "story_id", "", problems)
        # Paket I: editor group/layer name for placed objects.  Free
        # text label persisted with the object (state autosave); the
        # 3D tab groups/filters/hides by it.  Empty = ungrouped.
        group = _placement_str(body, "group", "", problems)
        if len(group) > 64:
            problems.append("'group' must be at most 64 characters")
        # UUID suffix: name/id can never collide, even for objects
        # placed within the same millisecond or after deletions
        # (the old obj_<ms>_<len+1> scheme collided in both cases).
        uid = uuid.uuid4().hex
        name = _placement_str(body, "name", f"{section}_{uid[:8]}", problems)
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid placement payload: " + "; ".join(problems),
                "Некорректные данные размещения: " + "; ".join(problems))
        with _STATE_LOCK:
            if len(CURRENT_STATE.get("placed_objects") or []) \
                    >= MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"Placed-object limit reached "
                    f"({MAX_PLACED_OBJECTS}); delete objects before "
                    "placing more. Nothing was changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            if _group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "placing into it")
        # Foreign callback: never call it under _STATE_LOCK.
        if find_nearest_ai_fn:
            try:
                ai_res = find_nearest_ai_fn(level, x, y, z)
                if isinstance(ai_res, dict):
                    if "level_vertex_id" in ai_res:
                        lvid = int(ai_res["level_vertex_id"])
                    elif "vertex_id" in ai_res:
                        lvid = int(ai_res["vertex_id"])
                    if "game_vertex_id" in ai_res:
                        gvid = int(ai_res["game_vertex_id"])
                    if body.get("snap_to_ai_y", False):
                        cand = None
                        if "node_pos" in ai_res and len(ai_res["node_pos"]) >= 2:
                            cand = float(ai_res["node_pos"][1])
                        elif "y" in ai_res:
                            cand = float(ai_res["y"])
                        if cand is not None and math.isfinite(cand):
                            y = round(cand, 3)
            except Exception:
                logger.debug(
                    "find_nearest_ai_fn failed for placement on %s",
                    level, exc_info=True,
                )
        # M3.2 CFORM/terrain snapping: when requested, snap the placed
        # object's y to the level ground height at (x, z).  The provider
        # is optional; when absent or failing, the original y is kept
        # honestly (no invented terrain).
        if body.get("snap_to_ground") and get_ground_height_fn is not None:
            ground_y = _snap_y_to_ground(level, x, z, get_ground_height_fn)
            if ground_y is not None:
                y = round(ground_y, 3)
        with _STATE_LOCK:
            # Re-check under the lock: the group may have been
            # locked (or the cap reached) during the AI callback.
            if _group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "placing into it")
            if len(CURRENT_STATE.get("placed_objects") or []) \
                    >= MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"Placed-object limit reached "
                    f"({MAX_PLACED_OBJECTS}); nothing was changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(f"Place 3D object '{name}' ({section})", f"Размещение 3D объекта '{name}' ({section})")
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            new_obj = {
                "id": f"obj_{uid}",
                "name": name,
                "section": section,
                "mesh": mesh,
                "category": category,
                "level": level,
                "x": x, "y": y, "z": z,
                "rot_y": rot_y, "scale": scale,
                "lvid": lvid, "gvid": gvid,
                "story_id": story_id,
                "group": group,
            }
            objs.append(new_obj)
            result = {
                "ok": True, "object": new_obj,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Placed 3D object '{name}' [{section}] at ({x}, {y}, {z}) LVID={lvid} GVID={gvid} on {level}.",
            f"Размещён 3D объект '{name}' [{section}] в ({x}, {y}, {z}) LVID={lvid} GVID={gvid} на {level}.",
            category="placement",
        )
        return result

    if op in ("move", "update", "rotate_scale"):
        obj_id = body.get("id")
        if not isinstance(obj_id, str) or not obj_id:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD", "Placement 'id' must be a non-empty string.",
                "Поле 'id' размещения должно быть непустой строкой.")
        # Validate every incoming field BEFORE snapshot/mutation, so
        # e.g. {x: 5, y: "bad"} cannot half-move the object.
        updates: Dict[str, Any] = {}
        for k in ("x", "y", "z", "rot_y", "scale"):
            if k in body and body[k] is not None:
                updates[k] = round(_placement_number(body, k, 0.0, problems), 3)
        if "scale" in updates and not (
                MIN_PLACED_SCALE <= updates["scale"]
                <= MAX_PLACED_SCALE):
            problems.append(
                f"'scale' must be between {MIN_PLACED_SCALE:g} and "
                f"{MAX_PLACED_SCALE:g} (editor-only factor; the engine "
                "spawn has no scale, objects spawn at scale 1 in-game)")
        for k in ("name", "section", "mesh", "story_id", "group",
                  "category"):
            if k in body and body[k] is not None:
                if not isinstance(body[k], str):
                    problems.append(f"'{k}' must be a string")
                elif k == "group" and len(body[k].strip()) > 64:
                    problems.append(
                        "'group' must be at most 64 characters")
                else:
                    updates[k] = body[k].strip()
        if "category" in updates:
            sec_for_cat = updates.get("section") or body.get("section") or ""
            updates["category"] = normalize_placement_category(
                sec_for_cat, updates["category"])
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid placement payload: " + "; ".join(problems),
                "Некорректные данные размещения: " + "; ".join(problems))
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            changed = any(target.get(k) != v for k, v in updates.items())
            if changed:
                # Paket N lock: a locked group's objects cannot be
                # moved/renamed/reassigned, and nothing can be
                # assigned into a locked group.  A no-op update
                # (changed=False) stays an honest ok.
                target_level = target.get("level") or level
                target_group = target.get("group") \
                    if isinstance(target.get("group"), str) else ""
                if _group_entry(target_level,
                                target_group.strip())["locked"]:
                    return _group_locked_error(
                        target_level, target_group.strip(),
                        f"editing '{target.get('name', obj_id)}'")
                dest_group = updates.get("group")
                if dest_group is not None \
                        and dest_group != target_group.strip() \
                        and _group_entry(target_level,
                                         dest_group)["locked"]:
                    return _group_locked_error(
                        target_level, dest_group,
                        "assigning into it")
                CURRENT_STATE["active_level"] = level
                push_undo_snapshot(f"Transform 3D object '{target.get('name', obj_id)}'", f"Трансформация 3D объекта '{target.get('name', obj_id)}'")
                target.update(updates)
                _prune_empty_group_state()
            ai_args = None
            if changed and find_nearest_ai_fn and any(k in updates for k in ("x", "y", "z")):
                ai_args = (target.get("level", level), target.get("x", 0.0),
                           target.get("y", 0.0), target.get("z", 0.0))
        ai_updates: Dict[str, int] = {}
        if ai_args is not None:
            try:
                ai_res = find_nearest_ai_fn(*ai_args)
                if isinstance(ai_res, dict):
                    if "level_vertex_id" in ai_res:
                        ai_updates["lvid"] = int(ai_res["level_vertex_id"])
                    elif "vertex_id" in ai_res:
                        ai_updates["lvid"] = int(ai_res["vertex_id"])
                    if "game_vertex_id" in ai_res:
                        ai_updates["gvid"] = int(ai_res["game_vertex_id"])
            except Exception:
                logger.debug(
                    "find_nearest_ai_fn failed for move of %s",
                    obj_id, exc_info=True,
                )
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            if ai_updates:
                target.update(ai_updates)
            result = {
                "ok": True, "object": target, "changed": changed,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
            log_name = target.get("name", obj_id)
            log_x, log_y, log_z = target.get("x", 0), target.get("y", 0), target.get("z", 0)
            log_rot, log_scale = target.get("rot_y", 0), target.get("scale", 1)
            log_lvid = target.get("lvid", 0)
        if changed:
            _persist_autosave()
            append_log(
                "INFO",
                f"Updated 3D object '{log_name}' -> pos=({log_x}, {log_y}, {log_z}) rot={log_rot}° scale={log_scale} LVID={log_lvid}.",
                f"Обновлён 3D объект '{log_name}' -> поз=({log_x}, {log_y}, {log_z}) пов={log_rot}° масш={log_scale} LVID={log_lvid}.",
                category="placement",
            )
        return result

    if op == "delete":
        obj_id = body.get("id")
        if not isinstance(obj_id, str) or not obj_id:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD", "Placement 'id' must be a non-empty string.",
                "Поле 'id' размещения должно быть непустой строкой.")
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            target_level = target.get("level") or level
            target_group = target.get("group").strip() \
                if isinstance(target.get("group"), str) else ""
            if _group_entry(target_level, target_group)["locked"]:
                return _group_locked_error(
                    target_level, target_group,
                    f"deleting '{target.get('name', obj_id)}'")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(f"Delete 3D object '{target.get('name', obj_id)}'", f"Удаление 3D объекта '{target.get('name', obj_id)}'")
            CURRENT_STATE["placed_objects"] = [o for o in objs if not (isinstance(o, dict) and o.get("id") == obj_id)]
            _prune_empty_group_state()
            result = {
                "ok": True, "deleted_id": obj_id,
                "objects": [o for o in CURRENT_STATE["placed_objects"] if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
            target_name = target.get("name", obj_id)
        _persist_autosave()
        append_log(
            "INFO",
            f"Deleted 3D object '{target_name}' ({obj_id}) from {level}.",
            f"Удалён 3D объект '{target_name}' ({obj_id}) с уровня {level}.",
            category="placement",
        )
        return result

    if op == "clear":
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            remaining = [o for o in objs if not (isinstance(o, dict) and o.get("level") == level)]
            if len(remaining) == len(objs):
                # Nothing to clear: no undo snapshot, no mutation.
                return {
                    "ok": True, "objects": [], "changed": False,
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
                }
            locked_here = [
                o for o in objs if isinstance(o, dict)
                and o.get("level") == level
                and _group_entry(
                    level,
                    o.get("group").strip()
                    if isinstance(o.get("group"), str) else ""
                )["locked"]]
            if locked_here:
                groups = sorted({
                    (o.get("group") or "(ungrouped)")
                    if isinstance(o.get("group"), str)
                    and o.get("group").strip() else "(ungrouped)"
                    for o in locked_here})
                return make_error_response(
                    "GROUP_LOCKED",
                    f"Clear refused: {len(locked_here)} placed "
                    f"object(s) on {level} are in locked group(s) "
                    f"{', '.join(groups[:10])}; nothing was cleared. "
                    "Unlock the group(s) first. Locked/hidden is "
                    "editor-only: the objects still export.",
                    "Очистка отклонена: есть объекты в "
                    "заблокированных группах; ничего не удалено.")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(f"Clear placed objects on {level}", f"Очистка объектов на уровне {level}")
            CURRENT_STATE["placed_objects"] = remaining
            _prune_empty_group_state()
            result = {
                "ok": True, "objects": [], "changed": True,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log("WARN", f"Cleared all placed 3D objects on {level}.", f"Очищены все размещённые 3D объекты на {level}.", category="placement")
        return result

    if op == "group_assign":
        # Paket N: multi-select group assignment, atomic.  Every id
        # is validated (exists, same level, not in a locked group,
        # destination not locked) before any mutation or undo
        # snapshot; one bad id refuses the whole assignment.
        raw_ids = body.get("ids")
        raw_group = body.get("group", "")
        if not isinstance(raw_group, str) \
                or len(raw_group.strip()) > GROUP_NAME_MAX:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"'group' must be a string of at most "
                f"{GROUP_NAME_MAX} characters (empty = ungrouped).",
                "Поле 'group' должно быть строкой до 64 символов.")
        group = raw_group.strip()
        if not isinstance(raw_ids, list) or not raw_ids:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "group_assign needs a non-empty 'ids' list.",
                "Для group_assign нужен непустой список 'ids'.")
        if len(raw_ids) > MAX_GROUP_ASSIGN_IDS:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"group_assign accepts at most "
                f"{MAX_GROUP_ASSIGN_IDS} ids per call "
                f"(got {len(raw_ids)}); nothing was changed.",
                "Слишком много id для group_assign; "
                "ничего не изменено.")
        ids: List[str] = []
        seen_ids = set()
        for raw_id in raw_ids:
            if not isinstance(raw_id, str) or not raw_id \
                    or len(raw_id) > 256:
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    "group_assign 'ids' must be non-empty strings; "
                    "nothing was changed.",
                    "Все 'ids' должны быть непустыми строками; "
                    "ничего не изменено.")
            if raw_id not in seen_ids:
                seen_ids.add(raw_id)
                ids.append(raw_id)
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            by_id = {o.get("id"): o for o in objs
                     if isinstance(o, dict)}
            missing = [i for i in ids if i not in by_id]
            if missing:
                return make_error_response(
                    "OBJ_NOT_FOUND",
                    f"group_assign refused: {len(missing)} object(s) "
                    f"not found ({', '.join(missing[:10])}); "
                    "nothing was changed.",
                    "group_assign отклонён: объекты не найдены; "
                    "ничего не изменено.")
            targets = [by_id[i] for i in ids]
            wrong_level = [o for o in targets
                           if (o.get("level") or level) != level]
            if wrong_level:
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"group_assign refused: {len(wrong_level)} "
                    f"object(s) are not on level {level}; "
                    "nothing was changed.",
                    "group_assign отклонён: объекты другого "
                    "уровня; ничего не изменено.")
            locked_targets = [
                o for o in targets
                if _group_entry(
                    level,
                    o.get("group").strip()
                    if isinstance(o.get("group"), str) else ""
                )["locked"]
                and _obj_group(o) != group]
            if locked_targets:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in locked_targets[:10])
                return make_error_response(
                    "GROUP_LOCKED",
                    f"group_assign refused: {len(locked_targets)} "
                    f"object(s) are in a locked group ({names}); "
                    "nothing was changed. Unlock the group first. "
                    "Locked/hidden is editor-only: the objects "
                    "still export.",
                    "group_assign отклонён: объекты в "
                    "заблокированной группе; ничего не изменено.")
            moving = [o for o in targets
                      if _obj_group(o) != group]
            if moving and _group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "assigning into it")
            if not moving:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "group": group, "level": level,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            CURRENT_STATE["active_level"] = level
            label = group or "(ungrouped)"
            push_undo_snapshot(
                f"Assign {len(moving)} placed object(s) to group "
                f"'{label}'",
                f"Назначение {len(moving)} объектов в группу "
                f"'{label}'")
            for obj in moving:
                obj["group"] = group
            _prune_empty_group_state()
            result = {
                "ok": True, "changed": True,
                "changed_count": len(moving),
                "assigned_ids": [o.get("id") for o in moving],
                "group": group, "level": level,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Assigned {result['changed_count']} placed object(s) "
            f"on {level} to group '{group or '(ungrouped)'}'.",
            f"Назначено объектов в группу "
            f"'{group or '(без группы)'}': "
            f"{result['changed_count']}.",
            category="placement",
        )
        return result

    if op == "group_move":
        # Paket X: multi-select/group translation, atomic.  A delta
        # (dx/dy/dz in metres) is applied to every id or to none:
        # every id is validated (exists, same level, numeric
        # position, not in a locked group) before any mutation or
        # undo snapshot, and the whole move is one undo step.
        # Pivot rotation is group_rotate (Paket Z); scale
        # stays single-object (it is not in the Lua export).
        problems = []
        delta = {}
        for key in ("dx", "dy", "dz"):
            delta[key] = round(
                _placement_number(body, key, 0.0, problems), 3)
            if abs(delta[key]) > MAX_GROUP_MOVE_DELTA:
                problems.append(
                    f"'{key}' must be within "
                    f"+/-{MAX_GROUP_MOVE_DELTA:g} metres")
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid group_move payload: "
                + "; ".join(problems)
                + "; nothing was changed.",
                "Некорректные данные group_move; ничего не изменено.")
        # Paket Z: shared id/target validation (Paket Y helpers)
        # instead of a second copy that can drift from
        # group_delete/group_duplicate/group_rotate.
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            bad_pos = []
            for obj in targets:
                for axis in ("x", "y", "z"):
                    val = obj.get(axis)
                    if isinstance(val, bool) \
                            or not isinstance(val, (int, float)) \
                            or not math.isfinite(val):
                        bad_pos.append(obj)
                        break
            if bad_pos:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in bad_pos[:10])
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"group_move refused: {len(bad_pos)} object(s) "
                    f"have a non-numeric position ({names}); "
                    "nothing was changed.",
                    "group_move отклонён: некорректные позиции; "
                    "ничего не изменено.")
            if not any(delta.values()):
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "delta": delta, "level": level,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Move {len(targets)} placed object(s) by "
                f"({delta['dx']}, {delta['dy']}, {delta['dz']})",
                f"Перемещение {len(targets)} объектов на "
                f"({delta['dx']}, {delta['dy']}, {delta['dz']})")
            for obj in targets:
                obj["x"] = round(obj["x"] + delta["dx"], 3)
                obj["y"] = round(obj["y"] + delta["dy"], 3)
                obj["z"] = round(obj["z"] + delta["dz"], 3)
            moved = [(o.get("id"), o["x"], o["y"], o["z"])
                     for o in targets]
        # Foreign callback: never call it under _STATE_LOCK (same
        # pattern as single move).  Best-effort LVID/GVID rebind;
        # failures keep the old ids and are counted honestly.
        ai_rebound = 0
        if find_nearest_ai_fn:
            ai_updates: Dict[str, Dict[str, int]] = {}
            for obj_id, mx, my, mz in moved:
                try:
                    ai_res = find_nearest_ai_fn(level, mx, my, mz)
                    upd: Dict[str, int] = {}
                    if isinstance(ai_res, dict):
                        if "level_vertex_id" in ai_res:
                            upd["lvid"] = int(
                                ai_res["level_vertex_id"])
                        elif "vertex_id" in ai_res:
                            upd["lvid"] = int(ai_res["vertex_id"])
                        if "game_vertex_id" in ai_res:
                            upd["gvid"] = int(
                                ai_res["game_vertex_id"])
                    if upd:
                        ai_updates[obj_id] = upd
                except Exception:
                    logger.debug(
                        "find_nearest_ai_fn failed for group_move "
                        "of %s", obj_id, exc_info=True)
            if ai_updates:
                with _STATE_LOCK:
                    for obj in CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result = {
                "ok": True, "changed": True,
                "changed_count": len(moved),
                "moved_ids": [m[0] for m in moved],
                "delta": delta, "level": level,
                "ai_rebound": ai_rebound,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Moved {result['changed_count']} placed object(s) "
            f"on {level} by ({delta['dx']}, {delta['dy']}, "
            f"{delta['dz']}) (AI ids rebound for {ai_rebound}).",
            f"Перемещено объектов на {level}: "
            f"{result['changed_count']} на ({delta['dx']}, "
            f"{delta['dy']}, {delta['dz']}).",
            category="placement",
        )
        return result


    if op == "group_rotate":
        # Paket Z: multi-select pivot rotation, atomic like
        # group_move.  Every selected object rotates around the
        # selection centre (mean of x/z, height unchanged) by
        # angle_deg, and each object's own yaw (rot_y) turns by
        # the same angle, normalised to (-180, 180].  Sign
        # convention matches the editor viewport exactly:
        # Three.js rotation.y = rot_y degrees with position
        # (x, y, z), i.e. dx' = dx*cos + dz*sin,
        # dz' = -dx*sin + dz*cos -- so what the user sees rotate
        # is what the export (yaw_rad = radians(rot_y)) gets.
        # Every id is validated (exists, same level, numeric
        # position/yaw, not in a locked group) before any
        # mutation or undo snapshot; the whole rotation is one
        # undo step.  A full turn / an angle too small to change
        # any rounded value is an honest no-op without undo
        # consumption (also when locked, like group_move's
        # zero delta).  Scale stays single-object: it is not
        # part of the Lua spawn export, so scaling a selection
        # would promise an in-game effect that does not exist.
        problems = []
        angle = round(
            _placement_number(body, "angle_deg", 0.0, problems), 3)
        if abs(angle) > MAX_GROUP_ROTATE_DEG:
            problems.append(
                f"'angle_deg' must be within "
                f"+/-{MAX_GROUP_ROTATE_DEG:g} degrees")
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid group_rotate payload: "
                + "; ".join(problems)
                + "; nothing was changed.",
                "Некорректные данные group_rotate; "
                "ничего не изменено.")
        # Normalise to (-180, 180]: 360 -> 0 (no-op), 270 -> -90.
        angle = round(180.0 - ((180.0 - angle) % 360.0), 3)
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            bad = []
            for obj in targets:
                rot = obj.get("rot_y", 0.0)
                if any(isinstance(obj.get(a), bool)
                       or not isinstance(obj.get(a), (int, float))
                       or not math.isfinite(obj.get(a))
                       for a in ("x", "y", "z")) \
                        or isinstance(rot, bool) \
                        or not isinstance(rot, (int, float)) \
                        or not math.isfinite(rot):
                    bad.append(obj)
            if bad:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in bad[:10])
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"{op} refused: {len(bad)} object(s) have a "
                    f"non-numeric position/yaw ({names}); "
                    "nothing was changed.",
                    f"{op} отклонён: некорректные позиции/поворот; "
                    "ничего не изменено.")
            pivot_x = sum(o["x"] for o in targets) / len(targets)
            pivot_z = sum(o["z"] for o in targets) / len(targets)
            pivot = {"x": round(pivot_x, 3), "z": round(pivot_z, 3)}
            rad = math.radians(angle)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            planned = []
            for obj in targets:
                dx = obj["x"] - pivot_x
                dz = obj["z"] - pivot_z
                new_x = round(pivot_x + dx * cos_a + dz * sin_a, 3)
                new_z = round(pivot_z - dx * sin_a + dz * cos_a, 3)
                new_rot = round(
                    180.0 - ((180.0 - (obj.get("rot_y", 0.0)
                                       + angle)) % 360.0), 2)
                planned.append((obj, new_x, new_z, new_rot))
            changed = any(
                (nx, nz, nr) != (o["x"], o["z"],
                                 round(o.get("rot_y", 0.0), 2))
                for o, nx, nz, nr in planned)
            if not changed:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "angle_deg": angle, "pivot": pivot,
                    "level": level, "ai_rebound": 0,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Rotate {len(targets)} placed object(s) by "
                f"{angle} degrees around selection centre "
                f"({pivot['x']}, {pivot['z']})",
                f"Поворот {len(targets)} объектов на {angle} "
                "градусов вокруг центра выбора")
            moved = []
            for obj, new_x, new_z, new_rot in planned:
                if (new_x, new_z) != (obj["x"], obj["z"]):
                    moved.append((obj.get("id"), new_x,
                                  obj["y"], new_z))
                obj["x"], obj["z"] = new_x, new_z
                obj["rot_y"] = new_rot
        # Foreign callback: never under _STATE_LOCK.  Only
        # objects whose position actually moved need an LVID/GVID
        # rebind (a single object rotates in place); failures
        # keep the old ids and are counted honestly.
        ai_rebound = 0
        if find_nearest_ai_fn and moved:
            ai_updates: Dict[str, Dict[str, int]] = {}
            for obj_id, mx, my, mz in moved:
                try:
                    ai_res = find_nearest_ai_fn(level, mx, my, mz)
                    upd: Dict[str, int] = {}
                    if isinstance(ai_res, dict):
                        if "level_vertex_id" in ai_res:
                            upd["lvid"] = int(
                                ai_res["level_vertex_id"])
                        elif "vertex_id" in ai_res:
                            upd["lvid"] = int(ai_res["vertex_id"])
                        if "game_vertex_id" in ai_res:
                            upd["gvid"] = int(
                                ai_res["game_vertex_id"])
                    if upd:
                        ai_updates[obj_id] = upd
                except Exception:
                    logger.debug(
                        "find_nearest_ai_fn failed for group_rotate "
                        "of %s", obj_id, exc_info=True)
            if ai_updates:
                with _STATE_LOCK:
                    for obj in CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result = {
                "ok": True, "changed": True,
                "changed_count": len(planned),
                "rotated_ids": ids, "angle_deg": angle,
                "pivot": pivot, "level": level,
                "ai_rebound": ai_rebound,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Rotated {result['changed_count']} placed object(s) "
            f"on {level} by {angle} degrees around selection "
            f"centre ({pivot['x']}, {pivot['z']}) "
            f"(AI ids rebound for {ai_rebound}).",
            f"Повернуто объектов на {level}: "
            f"{result['changed_count']} на {angle} градусов.",
            category="placement",
        )
        return result

    if op in ("group_align", "group_distribute"):
        # Paket AC: align/distribute a multi-selection along one
        # axis, atomic like group_move/group_rotate.  Align sets
        # every selected object's axis coordinate (the object
        # origin -- the backend has no mesh bounding boxes, so
        # this never claims edge/centre-of-mesh alignment) to the
        # selection minimum, maximum or mean.  Distribute spaces
        # the objects evenly between the current axis extremes
        # (endpoints stay, interior objects move; order along
        # the axis is preserved, ties broken by id so the result
        # is deterministic).  Every id is validated (exists,
        # same level, numeric position, not in a locked group)
        # before any mutation or undo snapshot; one undo step.
        # An already-aligned / zero-span selection is an honest
        # no-op without undo consumption (also when locked, like
        # group_rotate's full turn).  Align needs >= 2 objects,
        # distribute >= 3 -- fewer is refused, nothing changes.
        axis = body.get("axis")
        if axis not in ("x", "y", "z"):
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"{op} needs 'axis' to be 'x', 'y' or 'z'; "
                "nothing was changed.",
                f"Для {op} нужен 'axis' x/y/z; ничего не изменено.")
        mode = body.get("mode", "mean") if op == "group_align" \
            else "even"
        if op == "group_align" and mode not in ("min", "max",
                                                "mean"):
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "group_align 'mode' must be 'min', 'max' or "
                "'mean'; nothing was changed.",
                "group_align: 'mode' должен быть min/max/mean; "
                "ничего не изменено.")
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        need = 2 if op == "group_align" else 3
        if len(ids) < need:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"{op} needs at least {need} selected objects "
                f"(got {len(ids)}); nothing was changed.",
                f"Для {op} нужно минимум {need} объектов; "
                "ничего не изменено.")
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            bad_pos = [
                o for o in targets
                if any(isinstance(o.get(a), bool)
                       or not isinstance(o.get(a), (int, float))
                       or not math.isfinite(o.get(a))
                       for a in ("x", "y", "z"))]
            if bad_pos:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in bad_pos[:10])
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"{op} refused: {len(bad_pos)} object(s) have "
                    f"a non-numeric position ({names}); nothing "
                    "was changed.",
                    f"{op} отклонён: некорректные позиции; "
                    "ничего не изменено.")
            values = [o[axis] for o in targets]
            lo, hi = min(values), max(values)
            if op == "group_align":
                target = {"min": lo, "max": hi,
                          "mean": sum(values) / len(values)}[mode]
                target = round(target, 3)
                planned = [(o, target) for o in targets]
                detail = {"target": target}
            else:
                ordered = sorted(targets,
                                   key=lambda o: (o[axis],
                                                  str(o.get("id"))))
                step = (hi - lo) / (len(ordered) - 1)
                planned = [(o, round(lo + i * step, 3))
                           for i, o in enumerate(ordered)]
                detail = {"span": [round(lo, 3), round(hi, 3)],
                          "step": round(step, 3)}
            moving = [(o, v) for o, v in planned
                      if round(o[axis], 3) != v]
            if not moving:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "axis": axis, "mode": mode, **detail,
                    "level": level, "ai_rebound": 0,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            CURRENT_STATE["active_level"] = level
            verb = "Align" if op == "group_align" else "Distribute"
            push_undo_snapshot(
                f"{verb} {len(targets)} placed object(s) along "
                f"{axis.upper()} ({mode})",
                f"{verb} {len(targets)} объектов по оси "
                f"{axis.upper()} ({mode})")
            moved = []
            for obj, value in moving:
                obj[axis] = value
                moved.append((obj.get("id"), obj["x"],
                              obj["y"], obj["z"]))
        # Foreign callback: never under _STATE_LOCK.  Only objects
        # that actually moved need an LVID/GVID rebind; failures
        # keep the old ids and are counted honestly.
        ai_rebound = 0
        if find_nearest_ai_fn and moved:
            ai_updates: Dict[str, Dict[str, int]] = {}
            for obj_id, mx, my, mz in moved:
                try:
                    ai_res = find_nearest_ai_fn(level, mx, my, mz)
                    upd: Dict[str, int] = {}
                    if isinstance(ai_res, dict):
                        if "level_vertex_id" in ai_res:
                            upd["lvid"] = int(
                                ai_res["level_vertex_id"])
                        elif "vertex_id" in ai_res:
                            upd["lvid"] = int(ai_res["vertex_id"])
                        if "game_vertex_id" in ai_res:
                            upd["gvid"] = int(
                                ai_res["game_vertex_id"])
                    if upd:
                        ai_updates[obj_id] = upd
                except Exception:
                    logger.debug(
                        "find_nearest_ai_fn failed for %s of %s",
                        op, obj_id, exc_info=True)
            if ai_updates:
                with _STATE_LOCK:
                    for obj in CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result = {
                "ok": True, "changed": True,
                "changed_count": len(moved),
                "selected_count": len(targets),
                "moved_ids": [m[0] for m in moved],
                "axis": axis, "mode": mode, **detail,
                "level": level, "ai_rebound": ai_rebound,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"{verb}ed {result['changed_count']} of "
            f"{len(targets)} placed object(s) on {level} along "
            f"{axis.upper()} ({mode}) (AI ids rebound for "
            f"{ai_rebound})." if op == "group_align" else
            f"Distributed {result['changed_count']} of "
            f"{len(targets)} placed object(s) on {level} evenly "
            f"along {axis.upper()} (AI ids rebound for "
            f"{ai_rebound}).",
            f"{op}: изменено объектов {result['changed_count']} "
            f"из {len(targets)} на {level}.",
            category="placement",
        )
        return result

    if op in ("group_delete", "group_duplicate", "group_array"):
        # Paket Y: multi-select delete/duplicate, atomic like
        # group_move.  Every id is validated before any mutation
        # or undo snapshot; one locked/missing/wrong-level object
        # refuses the whole op.  Duplicate copies every field but
        # gets a fresh UUID id + unique name, and story_id is
        # cleared (it must stay unique -- copying it would create
        # two objects claiming one story identity in the export).
        # Paket AD: group_array is the same copy machinery with
        # `count` additional copies per selected object, each one
        # step (dx/dy/dz) further along -- rows of fence posts,
        # lamps, crates without N duplicate+move rounds.  Copies
        # keep group/rotation/scale, story_id is cleared, and
        # LVID/GVID are rebound at each copy position (duplicate
        # copies used to inherit the source AI ids even when
        # offset far away; the export then spawned them with AI
        # ids belonging to the source position).
        delta = {}
        array_count = 1
        if op in ("group_duplicate", "group_array"):
            problems = []
            for key in ("dx", "dy", "dz"):
                delta[key] = round(
                    _placement_number(body, key, 0.0, problems), 3)
                if abs(delta[key]) > MAX_GROUP_MOVE_DELTA:
                    problems.append(
                        f"'{key}' must be within "
                        f"+/-{MAX_GROUP_MOVE_DELTA:g} metres")
            if op == "group_array":
                raw_count = body.get("count")
                if isinstance(raw_count, bool) \
                        or not isinstance(raw_count, int) \
                        or not 1 <= raw_count <= MAX_ARRAY_COPIES:
                    problems.append(
                        f"'count' must be an integer between 1 "
                        f"and {MAX_ARRAY_COPIES} (additional "
                        "copies per selected object)")
                else:
                    array_count = raw_count
                if not problems and not any(delta.values()):
                    problems.append(
                        "array step is 0/0/0 -- copies would stack "
                        "on the originals; set a Move delta as "
                        "the step")
                if not problems:
                    for key in ("dx", "dy", "dz"):
                        if abs(delta[key]) * array_count \
                                > MAX_GROUP_MOVE_DELTA:
                            problems.append(
                                f"array span on '{key}' "
                                f"({abs(delta[key]) * array_count:g} m) "
                                f"exceeds "
                                f"{MAX_GROUP_MOVE_DELTA:g} metres")
            if problems:
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"Invalid {op} payload: "
                    + "; ".join(problems)
                    + "; nothing was changed.",
                    f"Некорректные данные {op}; "
                    "ничего не изменено.")
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        copies = []
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            if op in ("group_duplicate", "group_array"):
                bad_pos = [
                    o for o in targets
                    if any(isinstance(o.get(a), bool)
                           or not isinstance(o.get(a), (int, float))
                           or not math.isfinite(o.get(a))
                           for a in ("x", "y", "z"))]
                if bad_pos:
                    names = ", ".join(
                        str(o.get("name") or o.get("id"))
                        for o in bad_pos[:10])
                    return make_error_response(
                        "INVALID_PLACEMENT_PAYLOAD",
                        f"{op} refused: {len(bad_pos)} object(s) "
                        "have a non-numeric position "
                        f"({names}); nothing was changed.",
                        f"{op} отклонён: некорректные позиции; "
                        "ничего не изменено.")
                new_count = len(targets) * array_count
                if len(objs) + new_count > MAX_PLACED_OBJECTS:
                    return make_error_response(
                        "PLACED_OBJECTS_LIMIT",
                        f"{op} refused: creating {new_count} "
                        f"copies would exceed the placed-object "
                        f"limit ({MAX_PLACED_OBJECTS}); nothing "
                        "was changed.",
                        "Достигнут лимит размещённых объектов; "
                        "ничего не изменено.")
            CURRENT_STATE["active_level"] = level
            if op == "group_delete":
                push_undo_snapshot(
                    f"Delete {len(targets)} placed object(s)",
                    f"Удаление {len(targets)} объектов")
                doomed = set(ids)
                CURRENT_STATE["placed_objects"] = [
                    o for o in objs
                    if not (isinstance(o, dict)
                            and o.get("id") in doomed)]
                _prune_empty_group_state()
                result = {
                    "ok": True, "changed": True,
                    "changed_count": len(targets),
                    "deleted_ids": ids, "level": level,
                    "objects": [
                        o for o in CURRENT_STATE["placed_objects"]
                        if isinstance(o, dict)
                        and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            else:
                if op == "group_array":
                    push_undo_snapshot(
                        f"Array {len(targets)} placed object(s) "
                        f"x{array_count} step ({delta['dx']}, "
                        f"{delta['dy']}, {delta['dz']})",
                        f"Массив из {len(targets)} объектов "
                        f"x{array_count}")
                else:
                    push_undo_snapshot(
                        f"Duplicate {len(targets)} placed "
                        f"object(s) by ({delta['dx']}, "
                        f"{delta['dy']}, {delta['dz']})",
                        f"Дублирование {len(targets)} объектов")
                story_cleared = 0
                for src in targets:
                    base = str(src.get("name") or src.get("id")
                               or "object")
                    for step_i in range(1, array_count + 1):
                        uid = uuid.uuid4().hex
                        dup = copy.deepcopy(src)
                        dup["id"] = f"obj_{uid}"
                        suffix = (f"array{step_i}"
                                  if op == "group_array"
                                  else "copy")
                        dup["name"] = f"{base}_{suffix}_{uid[:8]}"
                        dup["x"] = round(
                            src["x"] + step_i * delta["dx"], 3)
                        dup["y"] = round(
                            src["y"] + step_i * delta["dy"], 3)
                        dup["z"] = round(
                            src["z"] + step_i * delta["dz"], 3)
                        if dup.get("story_id"):
                            dup["story_id"] = ""
                            story_cleared += 1
                        # Paket AH: copies start visible -- a copy
                        # the user just made must not be invisible
                        # because its source was hidden in 3D.
                        dup.pop("hidden", None)
                        copies.append(dup)
                objs.extend(copies)
                result = {
                    "ok": True, "changed": True,
                    "changed_count": len(copies),
                    "duplicated_ids": [c["id"] for c in copies],
                    "source_ids": ids, "delta": delta,
                    "story_ids_cleared": story_cleared,
                    "level": level,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
                if op == "group_array":
                    result["array_ids"] = result["duplicated_ids"]
                    result["count"] = array_count
                    result["step"] = delta
        if copies:
            # Foreign callback outside the lock; copies that get
            # no fresh AI ids keep the inherited ones and are
            # counted honestly via ai_rebound.
            result["ai_rebound"] = _rebind_placed_ai(
                level,
                [(c["id"], c["x"], c["y"], c["z"])
                 for c in copies],
                find_nearest_ai_fn, op)
            with _STATE_LOCK:
                objs = CURRENT_STATE.setdefault(
                    "placed_objects", [])
                result["objects"] = [
                    o for o in objs
                    if isinstance(o, dict)
                    and o.get("level") == level]
        _persist_autosave()
        if op == "group_delete":
            log_en = (f"Deleted {result['changed_count']} placed "
                      f"object(s) on {level}.")
            log_ru = (f"Удалено объектов на {level}: "
                      f"{result['changed_count']}.")
        elif op == "group_array":
            log_en = (
                f"Arrayed {len(ids)} placed object(s) on "
                f"{level}: {result['changed_count']} copies, "
                f"{array_count} step(s) of ({delta['dx']}, "
                f"{delta['dy']}, {delta['dz']}); "
                f"{result['story_ids_cleared']} story_id(s) "
                f"cleared, AI ids rebound for "
                f"{result.get('ai_rebound', 0)} copies.")
            log_ru = (f"Массив на {level}: копий "
                      f"{result['changed_count']}.")
        else:
            log_en = (
                f"Duplicated {result['changed_count']} placed "
                f"object(s) on {level} by ({delta['dx']}, "
                f"{delta['dy']}, {delta['dz']}); "
                f"{result['story_ids_cleared']} story_id(s) "
                f"cleared on the copies, AI ids rebound for "
                f"{result.get('ai_rebound', 0)}.")
            log_ru = (f"Продублировано объектов на {level}: "
                      f"{result['changed_count']}.")
        append_log("INFO", log_en, log_ru, category="placement")
        return result


    if op == "group_paste":
        # Paket AE: paste a clipboard snapshot of placed objects
        # into `level` (same level or another one -- the clipboard
        # survives a level switch in the frontend, so a built base
        # can move between levels).  Atomic like the other group
        # ops: every entry is validated before mutation/undo.
        # Honesty rules: story_id is never pasted (cleared and
        # counted, it must stay unique), clipboard LVID/GVID are
        # never read (they belong to the source position/level);
        # pasted objects start at lvid/gvid 0 and are rebound at
        # the paste position, with ai_ids_missing reporting how
        # many got no fresh AI ids (no level.ai mounted) instead
        # of pretending the export ids are valid.
        problems = []
        delta = {}
        for key in ("dx", "dy", "dz"):
            delta[key] = round(
                _placement_number(body, key, 0.0, problems), 3)
            if abs(delta[key]) > MAX_GROUP_MOVE_DELTA:
                problems.append(
                    f"'{key}' must be within "
                    f"+/-{MAX_GROUP_MOVE_DELTA:g} metres")
        source_level = _placement_str(body, "source_level", "",
                                      problems)
        if len(source_level) > 128:
            problems.append(
                "'source_level' must be at most 128 characters")
        raw_objs = body.get("objects")
        if not isinstance(raw_objs, list) or not raw_objs:
            problems.append(
                "'objects' must be a non-empty list (the "
                "clipboard snapshot)")
            raw_objs = []
        if len(raw_objs) > MAX_GROUP_ASSIGN_IDS:
            problems.append(
                f"group_paste accepts at most "
                f"{MAX_GROUP_ASSIGN_IDS} objects per call "
                f"(got {len(raw_objs)})")
        entries = []
        story_cleared = 0
        for i, raw in enumerate(raw_objs[:MAX_GROUP_ASSIGN_IDS]):
            where = f"objects[{i}]"
            if not isinstance(raw, dict):
                problems.append(f"{where} must be an object")
                continue
            entry = {}
            for key, cap, default in (
                    ("name", 256, ""), ("section", 128, ""),
                    ("mesh", 512, ""), ("category", 64, "npc"),
                    ("group", GROUP_NAME_MAX, "")):
                val = raw.get(key, default)
                if val is None:
                    val = default
                if not isinstance(val, str) or len(val.strip()) > cap:
                    problems.append(
                        f"{where} '{key}' must be a string of "
                        f"at most {cap} characters")
                    val = default
                entry[key] = val.strip() or default
            entry["category"] = normalize_placement_category(
                entry.get("section") or "", entry.get("category") or "item")
            if not entry["section"]:
                problems.append(
                    f"{where} 'section' must not be empty")
            for key in ("x", "y", "z", "rot_y", "scale"):
                if key in ("rot_y", "scale") and key not in raw:
                    entry[key] = 0.0 if key == "rot_y" else 1.0
                    continue
                val = raw.get(key)
                if isinstance(val, bool) \
                        or not isinstance(val, (int, float)) \
                        or not math.isfinite(val):
                    problems.append(
                        f"{where} '{key}' must be a finite "
                        "number")
                    val = 0.0
                entry[key] = round(float(val), 3)
            if not MIN_PLACED_SCALE <= entry["scale"] \
                    <= MAX_PLACED_SCALE:
                problems.append(
                    f"{where} 'scale' must be between "
                    f"{MIN_PLACED_SCALE:g} and "
                    f"{MAX_PLACED_SCALE:g} (editor-only factor)")
            if raw.get("story_id"):
                story_cleared += 1
            entries.append(entry)
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid group_paste payload: "
                + "; ".join(problems[:20])
                + ("; ..." if len(problems) > 20 else "")
                + "; nothing was changed.",
                "Некорректные данные group_paste; "
                "ничего не изменено.")
        copies = []
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            locked_groups = sorted({
                e["group"] for e in entries
                if _group_entry(level, e["group"])["locked"]})
            if locked_groups:
                return _group_locked_error(
                    level, locked_groups[0],
                    f"pasting {len(entries)} object(s) into it")
            if len(objs) + len(entries) > MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"group_paste refused: pasting "
                    f"{len(entries)} object(s) would exceed "
                    f"the placed-object limit "
                    f"({MAX_PLACED_OBJECTS}); nothing was "
                    "changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Paste {len(entries)} placed object(s) on "
                f"{level}",
                f"Вставка {len(entries)} объектов на {level}")
            for entry in entries:
                uid = uuid.uuid4().hex
                base = (entry["name"] or entry["section"])[:200]
                copies.append({
                    "id": f"obj_{uid}",
                    "name": f"{base}_paste_{uid[:8]}",
                    "section": entry["section"],
                    "mesh": entry["mesh"],
                    "category": entry["category"],
                    "level": level,
                    "x": round(entry["x"] + delta["dx"], 3),
                    "y": round(entry["y"] + delta["dy"], 3),
                    "z": round(entry["z"] + delta["dz"], 3),
                    "rot_y": entry["rot_y"],
                    "scale": entry["scale"],
                    "lvid": 0, "gvid": 0,
                    "story_id": "",
                    "group": entry["group"],
                })
            objs.extend(copies)
            result = {
                "ok": True, "changed": True,
                "changed_count": len(copies),
                "pasted_ids": [c["id"] for c in copies],
                "delta": delta,
                "story_ids_cleared": story_cleared,
                "source_level": source_level,
                "cross_level": bool(source_level
                                    and source_level != level),
                "level": level,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        result["ai_rebound"] = _rebind_placed_ai(
            level,
            [(c["id"], c["x"], c["y"], c["z"]) for c in copies],
            find_nearest_ai_fn, op)
        result["ai_ids_missing"] = (
            len(copies) - result["ai_rebound"])
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result["objects"] = [
                o for o in objs
                if isinstance(o, dict)
                and o.get("level") == level]
        _persist_autosave()
        append_log(
            "INFO",
            f"Pasted {len(copies)} placed object(s) on {level}"
            + (f" (copied from {source_level})"
               if result["cross_level"] else "")
            + f" offset by ({delta['dx']}, {delta['dy']}, "
            f"{delta['dz']}); {story_cleared} story_id(s) "
            f"cleared, AI ids rebound for "
            f"{result['ai_rebound']}, "
            f"{result['ai_ids_missing']} without fresh AI ids.",
            f"Вставлено объектов на {level}: {len(copies)}.",
            category="placement")
        return result

    if op == "object_visibility":
        # Paket AH: per-object editor visibility (hide/show/solo/
        # show_all).  Editor-only like group hide: hidden objects
        # stay in the list and in every export; the flag is stored
        # on the object as hidden=true (absent = visible) so it
        # persists with the autosave and one undo step restores
        # the previous visibility of the whole level.  Visibility
        # is a view setting, so locked groups do not refuse it
        # (group hide can already hide a locked group); nothing
        # about the object itself changes.  Atomic: every id is
        # validated before mutation/undo, a no-op consumes no
        # undo step and reports changed_count 0 honestly.
        mode = body.get("mode")
        if mode not in ("hide", "show", "solo", "show_all"):
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "object_visibility 'mode' must be 'hide', 'show', "
                "'solo' or 'show_all'; nothing was changed.",
                "Для object_visibility нужен mode hide/show/solo/"
                "show_all; ничего не изменено.")
        ids = []
        if mode != "show_all":
            ids, ids_error = _placement_ids(body, op)
            if ids_error is not None:
                return ids_error
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets = []
            if mode != "show_all":
                targets, targets_error = _placement_targets(
                    objs, ids, level, op)
                if targets_error is not None:
                    return targets_error
            on_level = [o for o in objs if isinstance(o, dict)
                        and (o.get("level") or level) == level]
            if mode == "hide":
                want = {o["id"]: True for o in targets}
            elif mode == "show":
                want = {o["id"]: False for o in targets}
            elif mode == "solo":
                keep = set(ids)
                want = {o["id"]: o["id"] not in keep
                        for o in on_level}
            else:  # show_all
                want = {o["id"]: False for o in on_level}
            changed = [o for o in on_level
                       if o["id"] in want
                       and (o.get("hidden") is True) != want[o["id"]]]
            hidden_count = sum(
                1 for o in on_level
                if want.get(o["id"], o.get("hidden") is True))
            if not changed:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "mode": mode, "level": level,
                    "hidden_count": hidden_count,
                    "objects": on_level,
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Object visibility ({mode}) on {level}: "
                f"{len(changed)} object(s) changed, "
                f"{hidden_count} hidden in 3D",
                f"Видимость объектов ({mode}) на {level}: "
                f"изменено {len(changed)}")
            for obj in changed:
                if want[obj["id"]]:
                    obj["hidden"] = True
                else:
                    obj.pop("hidden", None)
            result = {
                "ok": True, "changed": True,
                "changed_count": len(changed),
                "mode": mode, "level": level,
                "hidden_count": hidden_count,
                "objects": on_level,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Object visibility ({mode}) on {level}: "
            f"{result['changed_count']} object(s) changed, "
            f"{result['hidden_count']} hidden in 3D "
            "(editor-only, still exported).",
            f"Видимость объектов ({mode}) на {level} обновлена "
            "(только редактор, экспорт не затронут).",
            category="placement",
        )
        return result

    if op == "group_state":
        # Paket N: persisted editor visibility/lock per level+group.
        # Editor-only (hidden/locked objects still export).  Only
        # groups that actually have objects on this level can carry
        # state, so stale/typo entries cannot accumulate.
        raw_group = body.get("group", "")
        if not isinstance(raw_group, str) \
                or len(raw_group.strip()) > GROUP_NAME_MAX:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"'group' must be a string of at most "
                f"{GROUP_NAME_MAX} characters (empty = ungrouped).",
                "Поле 'group' должно быть строкой до 64 символов.")
        group = raw_group.strip()
        if "visible" not in body and "locked" not in body:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "group_state needs 'visible' and/or 'locked' "
                "(booleans); nothing was changed.",
                "Для group_state нужны 'visible' и/или 'locked'.")
        for key in ("visible", "locked"):
            if key in body and not isinstance(body[key], bool):
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"group_state '{key}' must be a boolean; "
                    "nothing was changed.",
                    f"Поле '{key}' должно быть булевым.")
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            members = [o for o in objs if isinstance(o, dict)
                       and (o.get("level") or level) == level
                       and _obj_group(o) == group]
            if not members:
                return make_error_response(
                    "GROUP_NOT_FOUND",
                    f"No placed objects in group "
                    f"'{group or '(ungrouped)'}' on {level}; "
                    "group visibility/lock was not stored.",
                    "В этой группе на уровне нет объектов; "
                    "состояние не сохранено.")
            current = _group_entry(level, group)
            updated = {
                "visible": body.get("visible", current["visible"]),
                "locked": body.get("locked", current["locked"]),
            }
            if updated == current:
                return {
                    "ok": True, "changed": False, "level": level,
                    "group": group, "entry": current,
                    "member_count": len(members),
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            state = _sanitize_placed_group_state(
                CURRENT_STATE.get("placed_group_state"))
            groups = state.setdefault(level, {})
            if updated["visible"] and not updated["locked"]:
                groups.pop(group, None)
            else:
                if group not in groups \
                        and len(groups) >= MAX_GROUPS_PER_LEVEL:
                    return make_error_response(
                        "GROUP_STATE_LIMIT",
                        f"Group-state limit for {level} reached "
                        f"({MAX_GROUPS_PER_LEVEL} groups); "
                        "nothing was changed.",
                        "Достигнут лимит групп уровня; "
                        "ничего не изменено.")
                groups[group] = updated
            if not groups:
                state.pop(level, None)
            CURRENT_STATE["active_level"] = level
            label = group or "(ungrouped)"
            push_undo_snapshot(
                f"Group '{label}' on {level}: "
                f"{'visible' if updated['visible'] else 'hidden'}, "
                f"{'locked' if updated['locked'] else 'unlocked'}",
                f"Группа '{label}' на {level}: "
                f"{'видима' if updated['visible'] else 'скрыта'}, "
                f"{'заблокирована' if updated['locked'] else 'разблокирована'}")
            CURRENT_STATE["placed_group_state"] = state
            result = {
                "ok": True, "changed": True, "level": level,
                "group": group, "entry": updated,
                "member_count": len(members),
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Group '{group or '(ungrouped)'}' on {level}: "
            f"{'visible' if result['entry']['visible'] else 'hidden'}"
            f" in editor, "
            f"{'locked' if result['entry']['locked'] else 'unlocked'}"
            f" ({result['member_count']} object(s); editor-only, "
            "still exported).",
            f"Группа '{group or '(без группы)'}' на {level} "
            "обновлена (только редактор, экспорт не затронут).",
            category="placement",
        )
        return result

    return make_error_response("INVALID_OP", f"Unknown placement op: {op}", f"Неизвестная операция размещения: {op}")
