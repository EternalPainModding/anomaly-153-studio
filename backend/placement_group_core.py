"""Group placement ops — assign / move / rotate (M2.1 split)."""
from __future__ import annotations

import copy
import logging
import math
import uuid
from typing import Any, Dict, List

import autosave_service
from console_log import append_log, make_error_response
from placement_validation import (
    MAX_GROUP_ASSIGN_IDS,
    _placement_ids,
    _placement_int,
    _placement_number,
    _placement_str,
    _placement_targets,
)
from placement_helpers import (
    _group_locked_error,
    _placement_group_state_copy,
    _placement_locked,
    _rebind_placed_ai,
)

logger = logging.getLogger(__name__)


def handle_group_core_ops(
    op: str,
    body: Dict[str, Any],
    level: str,
    find_nearest_ai_fn=None,
    get_ground_height_fn=None,
) -> Dict[str, Any] | None:
    problems: List[str] = []
    if op == "group_assign":
        # Paket N: multi-select group assignment, atomic.  Every id
        # is validated (exists, same level, not in a locked group,
        # destination not locked) before any mutation or undo
        # snapshot; one bad id refuses the whole assignment.
        raw_ids = body.get("ids")
        raw_group = body.get("group", "")
        if not isinstance(raw_group, str) \
                or len(raw_group.strip()) > autosave_service.GROUP_NAME_MAX:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"'group' must be a string of at most "
                f"{autosave_service.GROUP_NAME_MAX} characters (empty = ungrouped).",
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                if autosave_service._group_entry(
                    level,
                    o.get("group").strip()
                    if isinstance(o.get("group"), str) else ""
                )["locked"]
                and autosave_service._obj_group(o) != group]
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
                      if autosave_service._obj_group(o) != group]
            if moving and autosave_service._group_entry(level, group)["locked"]:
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
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
                }
            autosave_service.CURRENT_STATE["active_level"] = level
            label = group or "(ungrouped)"
            autosave_service.push_undo_snapshot(
                f"Assign {len(moving)} placed object(s) to group "
                f"'{label}'",
                f"Назначение {len(moving)} объектов в группу "
                f"'{label}'")
            for obj in moving:
                obj["group"] = group
            autosave_service._prune_empty_group_state()
            result = {
                "ok": True, "changed": True,
                "changed_count": len(moving),
                "assigned_ids": [o.get("id") for o in moving],
                "group": group, "level": level,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(autosave_service.UNDO_STACK),
                "redo_count": len(autosave_service.REDO_STACK),
            }
        autosave_service._persist_autosave()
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
            if abs(delta[key]) > autosave_service.MAX_GROUP_MOVE_DELTA:
                problems.append(
                    f"'{key}' must be within "
                    f"+/-{autosave_service.MAX_GROUP_MOVE_DELTA:g} metres")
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            autosave_service.CURRENT_STATE["active_level"] = level
            autosave_service.push_undo_snapshot(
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
        # Foreign callback: never call it under autosave_service._STATE_LOCK (same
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
                with autosave_service._STATE_LOCK:
                    for obj in autosave_service.CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                "undo_count": len(autosave_service.UNDO_STACK),
                "redo_count": len(autosave_service.REDO_STACK),
            }
        autosave_service._persist_autosave()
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
        if abs(angle) > autosave_service.MAX_GROUP_ROTATE_DEG:
            problems.append(
                f"'angle_deg' must be within "
                f"+/-{autosave_service.MAX_GROUP_ROTATE_DEG:g} degrees")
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            autosave_service.CURRENT_STATE["active_level"] = level
            autosave_service.push_undo_snapshot(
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
        # Foreign callback: never under autosave_service._STATE_LOCK.  Only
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
                with autosave_service._STATE_LOCK:
                    for obj in autosave_service.CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                "undo_count": len(autosave_service.UNDO_STACK),
                "redo_count": len(autosave_service.REDO_STACK),
            }
        autosave_service._persist_autosave()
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

    return None
