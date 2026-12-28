"""Single-object placement ops (M2.1 split)."""
from __future__ import annotations

import logging
import math
import uuid
from typing import Any, Dict, List

import autosave_service
from console_log import append_log, make_error_response
from placement_validation import (
    _placement_ids,
    _placement_int,
    _placement_number,
    _placement_str,
    _placement_targets,
    normalize_placement_category,
)
from placement_helpers import (
    PLACEMENT_OPS,
    _group_locked_error,
    _placement_group_state_copy,
    _placement_locked,
    _rebind_placed_ai,
    _snap_y_to_ground,
    _valid_level_name,
)

logger = logging.getLogger(__name__)


def handle_object_ops(
    op: str,
    body: Dict[str, Any],
    level: str,
    find_nearest_ai_fn=None,
    get_ground_height_fn=None,
) -> Dict[str, Any] | None:
    """Run list/place/move/update/rotate_scale/delete/clear/object_visibility."""
    problems: List[str] = []
    if op == "list":
        with autosave_service._STATE_LOCK:
            autosave_service.CURRENT_STATE["active_level"] = level
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
            return {
                "ok": True, "level": level,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level", level) == level],
                "all_objects": objs,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(autosave_service.UNDO_STACK), "redo_count": len(autosave_service.REDO_STACK),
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
        if not autosave_service.MIN_PLACED_SCALE <= scale <= autosave_service.MAX_PLACED_SCALE:
            problems.append(
                f"'scale' must be between {autosave_service.MIN_PLACED_SCALE:g} and "
                f"{autosave_service.MAX_PLACED_SCALE:g} (editor-only factor; the engine "
                "spawn has no scale, objects spawn at scale 1 in-game)")
        lvid = _placement_int(body, "lvid", 0, problems)
        gvid = _placement_int(body, "gvid", 0, problems)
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
        with autosave_service._STATE_LOCK:
            if len(autosave_service.CURRENT_STATE.get("placed_objects") or []) \
                    >= autosave_service.MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"Placed-object limit reached "
                    f"({autosave_service.MAX_PLACED_OBJECTS}); delete objects before "
                    "placing more. Nothing was changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            if autosave_service._group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "placing into it")
        # Foreign callback: never call it under autosave_service._STATE_LOCK.
        ai_resolved = False
        ai_mount_error = None
        if find_nearest_ai_fn:
            try:
                ai_res = find_nearest_ai_fn(level, x, y, z)
                if isinstance(ai_res, dict):
                    if ai_res.get("error"):
                        ai_mount_error = str(ai_res["error"])
                    else:
                        if "level_vertex_id" in ai_res:
                            lvid = int(ai_res["level_vertex_id"])
                            ai_resolved = True
                        elif "vertex_id" in ai_res:
                            lvid = int(ai_res["vertex_id"])
                            ai_resolved = True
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
            except Exception as exc:
                ai_mount_error = f"AI lookup failed ({type(exc).__name__})"
                logger.debug(
                    "find_nearest_ai_fn failed for placement on %s",
                    level, exc_info=True,
                )
        if find_nearest_ai_fn and ai_mount_error:
            return make_error_response(
                "LEVEL_AI_NOT_MOUNTED",
                f"Cannot place on '{level}': level AI/NavMesh data is not mounted "
                f"({ai_mount_error}). Set the Anomaly path in Paths & Settings and "
                "reload the level. Nothing was placed.",
                f"Размещение на '{level}' невозможно: level.ai не смонтирован "
                f"({ai_mount_error}).")
        if find_nearest_ai_fn and not ai_resolved:
            return make_error_response(
                "LEVEL_AI_NOT_MOUNTED",
                f"Cannot place on '{level}': could not resolve AI vertex ids for "
                "this position (level.ai missing or unreadable). Nothing was placed.",
                f"Размещение на '{level}' невозможно: не удалось получить AI vertex "
                "ids (level.ai отсутствует или не читается).")
        # M3.2 CFORM/terrain snapping: when requested, snap the placed
        # object's y to the level ground height at (x, z).  Refuse when
        # CFORM is missing instead of keeping a guessed y.
        if body.get("snap_to_ground") and get_ground_height_fn is not None:
            ground_y = _snap_y_to_ground(level, x, z, get_ground_height_fn)
            if ground_y is not None:
                y = round(ground_y, 3)
            else:
                return make_error_response(
                    "LEVEL_CFORM_NOT_MOUNTED",
                    f"Cannot place on '{level}': level CFORM/terrain is not mounted "
                    f"at ({x}, {z}). Set the Anomaly path in Paths & Settings and "
                    "reload the level. Nothing was placed.",
                    f"Размещение на '{level}' невозможно: level.cform не смонтирован "
                    f"в точке ({x}, {z}).")
        with autosave_service._STATE_LOCK:
            # Re-check under the lock: the group may have been
            # locked (or the cap reached) during the AI callback.
            if autosave_service._group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "placing into it")
            if len(autosave_service.CURRENT_STATE.get("placed_objects") or []) \
                    >= autosave_service.MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"Placed-object limit reached "
                    f"({autosave_service.MAX_PLACED_OBJECTS}); nothing was changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            autosave_service.CURRENT_STATE["active_level"] = level
            autosave_service.push_undo_snapshot(f"Place 3D object '{name}' ({section})", f"Размещение 3D объекта '{name}' ({section})")
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                "undo_count": len(autosave_service.UNDO_STACK), "redo_count": len(autosave_service.REDO_STACK),
            }
        autosave_service._persist_autosave()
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
                autosave_service.MIN_PLACED_SCALE <= updates["scale"]
                <= autosave_service.MAX_PLACED_SCALE):
            problems.append(
                f"'scale' must be between {autosave_service.MIN_PLACED_SCALE:g} and "
                f"{autosave_service.MAX_PLACED_SCALE:g} (editor-only factor; the engine "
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
            sec_for_cat = updates.get("section")
            if not isinstance(sec_for_cat, str):
                # A non-string section is rejected below; normalize with
                # an empty prefix instead of dereferencing it here and
                # raising AttributeError before the payload check runs.
                sec_for_cat = ""
            updates["category"] = normalize_placement_category(
                sec_for_cat, updates["category"])
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid placement payload: " + "; ".join(problems),
                "Некорректные данные размещения: " + "; ".join(problems))
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                if autosave_service._group_entry(target_level,
                                target_group.strip())["locked"]:
                    return _group_locked_error(
                        target_level, target_group.strip(),
                        f"editing '{target.get('name', obj_id)}'")
                dest_group = updates.get("group")
                if dest_group is not None \
                        and dest_group != target_group.strip() \
                        and autosave_service._group_entry(target_level,
                                         dest_group)["locked"]:
                    return _group_locked_error(
                        target_level, dest_group,
                        "assigning into it")
                autosave_service.CURRENT_STATE["active_level"] = level
                autosave_service.push_undo_snapshot(f"Transform 3D object '{target.get('name', obj_id)}'", f"Трансформация 3D объекта '{target.get('name', obj_id)}'")
                target.update(updates)
                autosave_service._prune_empty_group_state()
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            if ai_updates:
                target.update(ai_updates)
            result = {
                "ok": True, "object": target, "changed": changed,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(autosave_service.UNDO_STACK), "redo_count": len(autosave_service.REDO_STACK),
            }
            log_name = target.get("name", obj_id)
            log_x, log_y, log_z = target.get("x", 0), target.get("y", 0), target.get("z", 0)
            log_rot, log_scale = target.get("rot_y", 0), target.get("scale", 1)
            log_lvid = target.get("lvid", 0)
        if changed:
            autosave_service._persist_autosave()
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            target_level = target.get("level") or level
            target_group = target.get("group").strip() \
                if isinstance(target.get("group"), str) else ""
            if autosave_service._group_entry(target_level, target_group)["locked"]:
                return _group_locked_error(
                    target_level, target_group,
                    f"deleting '{target.get('name', obj_id)}'")
            autosave_service.CURRENT_STATE["active_level"] = level
            autosave_service.push_undo_snapshot(f"Delete 3D object '{target.get('name', obj_id)}'", f"Удаление 3D объекта '{target.get('name', obj_id)}'")
            autosave_service.CURRENT_STATE["placed_objects"] = [o for o in objs if not (isinstance(o, dict) and o.get("id") == obj_id)]
            autosave_service._prune_empty_group_state()
            result = {
                "ok": True, "deleted_id": obj_id,
                "objects": [o for o in autosave_service.CURRENT_STATE["placed_objects"] if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(autosave_service.UNDO_STACK), "redo_count": len(autosave_service.REDO_STACK),
            }
            target_name = target.get("name", obj_id)
        autosave_service._persist_autosave()
        append_log(
            "INFO",
            f"Deleted 3D object '{target_name}' ({obj_id}) from {level}.",
            f"Удалён 3D объект '{target_name}' ({obj_id}) с уровня {level}.",
            category="placement",
        )
        return result

    if op == "clear":
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
            remaining = [o for o in objs if not (isinstance(o, dict) and o.get("level") == level)]
            if len(remaining) == len(objs):
                # Nothing to clear: no undo snapshot, no mutation.
                return {
                    "ok": True, "objects": [], "changed": False,
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(autosave_service.UNDO_STACK), "redo_count": len(autosave_service.REDO_STACK),
                }
            locked_here = [
                o for o in objs if isinstance(o, dict)
                and o.get("level") == level
                and autosave_service._group_entry(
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
            autosave_service.CURRENT_STATE["active_level"] = level
            autosave_service.push_undo_snapshot(f"Clear placed objects on {level}", f"Очистка объектов на уровне {level}")
            autosave_service.CURRENT_STATE["placed_objects"] = remaining
            autosave_service._prune_empty_group_state()
            result = {
                "ok": True, "objects": [], "changed": True,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(autosave_service.UNDO_STACK), "redo_count": len(autosave_service.REDO_STACK),
            }
        autosave_service._persist_autosave()
        append_log("WARN", f"Cleared all placed 3D objects on {level}.", f"Очищены все размещённые 3D объекты на {level}.", category="placement")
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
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
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
                }
            autosave_service.CURRENT_STATE["active_level"] = level
            autosave_service.push_undo_snapshot(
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
                "undo_count": len(autosave_service.UNDO_STACK),
                "redo_count": len(autosave_service.REDO_STACK),
            }
        autosave_service._persist_autosave()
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


    return None
