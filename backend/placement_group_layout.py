"""Group placement ops — align / distribute / array / delete / duplicate (M2.1 split)."""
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


def handle_group_layout_ops(
    op: str,
    body: Dict[str, Any],
    level: str,
    find_nearest_ai_fn=None,
    get_ground_height_fn=None,
) -> Dict[str, Any] | None:
    problems: List[str] = []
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            autosave_service.CURRENT_STATE["active_level"] = level
            verb = "Align" if op == "group_align" else "Distribute"
            autosave_service.push_undo_snapshot(
                f"{verb} {len(targets)} placed object(s) along "
                f"{axis.upper()} ({mode})",
                f"{verb} {len(targets)} объектов по оси "
                f"{axis.upper()} ({mode})")
            moved = []
            for obj, value in moving:
                obj[axis] = value
                moved.append((obj.get("id"), obj["x"],
                              obj["y"], obj["z"]))
        # Foreign callback: never under autosave_service._STATE_LOCK.  Only objects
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
                "selected_count": len(targets),
                "moved_ids": [m[0] for m in moved],
                "axis": axis, "mode": mode, **detail,
                "level": level, "ai_rebound": ai_rebound,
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
                if abs(delta[key]) > autosave_service.MAX_GROUP_MOVE_DELTA:
                    problems.append(
                        f"'{key}' must be within "
                        f"+/-{autosave_service.MAX_GROUP_MOVE_DELTA:g} metres")
            if op == "group_array":
                raw_count = body.get("count")
                if isinstance(raw_count, bool) \
                        or not isinstance(raw_count, int) \
                        or not 1 <= raw_count <= autosave_service.MAX_ARRAY_COPIES:
                    problems.append(
                        f"'count' must be an integer between 1 "
                        f"and {autosave_service.MAX_ARRAY_COPIES} (additional "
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
                                > autosave_service.MAX_GROUP_MOVE_DELTA:
                            problems.append(
                                f"array span on '{key}' "
                                f"({abs(delta[key]) * array_count:g} m) "
                                f"exceeds "
                                f"{autosave_service.MAX_GROUP_MOVE_DELTA:g} metres")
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                if len(objs) + new_count > autosave_service.MAX_PLACED_OBJECTS:
                    return make_error_response(
                        "PLACED_OBJECTS_LIMIT",
                        f"{op} refused: creating {new_count} "
                        f"copies would exceed the placed-object "
                        f"limit ({autosave_service.MAX_PLACED_OBJECTS}); nothing "
                        "was changed.",
                        "Достигнут лимит размещённых объектов; "
                        "ничего не изменено.")
            autosave_service.CURRENT_STATE["active_level"] = level
            if op == "group_delete":
                autosave_service.push_undo_snapshot(
                    f"Delete {len(targets)} placed object(s)",
                    f"Удаление {len(targets)} объектов")
                doomed = set(ids)
                autosave_service.CURRENT_STATE["placed_objects"] = [
                    o for o in objs
                    if not (isinstance(o, dict)
                            and o.get("id") in doomed)]
                autosave_service._prune_empty_group_state()
                result = {
                    "ok": True, "changed": True,
                    "changed_count": len(targets),
                    "deleted_ids": ids, "level": level,
                    "objects": [
                        o for o in autosave_service.CURRENT_STATE["placed_objects"]
                        if isinstance(o, dict)
                        and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
                }
            else:
                if op == "group_array":
                    autosave_service.push_undo_snapshot(
                        f"Array {len(targets)} placed object(s) "
                        f"x{array_count} step ({delta['dx']}, "
                        f"{delta['dy']}, {delta['dz']})",
                        f"Массив из {len(targets)} объектов "
                        f"x{array_count}")
                else:
                    autosave_service.push_undo_snapshot(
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
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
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
            with autosave_service._STATE_LOCK:
                objs = autosave_service.CURRENT_STATE.setdefault(
                    "placed_objects", [])
                result["objects"] = [
                    o for o in objs
                    if isinstance(o, dict)
                    and o.get("level") == level]
        autosave_service._persist_autosave()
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


    return None
