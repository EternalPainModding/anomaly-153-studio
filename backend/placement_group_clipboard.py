"""Group placement ops — paste / group_state (M2.1 split)."""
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
    normalize_placement_category,
)
from placement_helpers import (
    _group_locked_error,
    _placement_group_state_copy,
    _placement_locked,
    _rebind_placed_ai,
)

logger = logging.getLogger(__name__)


def handle_group_clipboard_ops(
    op: str,
    body: Dict[str, Any],
    level: str,
    find_nearest_ai_fn=None,
    get_ground_height_fn=None,
) -> Dict[str, Any] | None:
    problems: List[str] = []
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
            if abs(delta[key]) > autosave_service.MAX_GROUP_MOVE_DELTA:
                problems.append(
                    f"'{key}' must be within "
                    f"+/-{autosave_service.MAX_GROUP_MOVE_DELTA:g} metres")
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
                    ("group", autosave_service.GROUP_NAME_MAX, "")):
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
            if not autosave_service.MIN_PLACED_SCALE <= entry["scale"] \
                    <= autosave_service.MAX_PLACED_SCALE:
                problems.append(
                    f"{where} 'scale' must be between "
                    f"{autosave_service.MIN_PLACED_SCALE:g} and "
                    f"{autosave_service.MAX_PLACED_SCALE:g} (editor-only factor)")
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
            locked_groups = sorted({
                e["group"] for e in entries
                if autosave_service._group_entry(level, e["group"])["locked"]})
            if locked_groups:
                return _group_locked_error(
                    level, locked_groups[0],
                    f"pasting {len(entries)} object(s) into it")
            if len(objs) + len(entries) > autosave_service.MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"group_paste refused: pasting "
                    f"{len(entries)} object(s) would exceed "
                    f"the placed-object limit "
                    f"({autosave_service.MAX_PLACED_OBJECTS}); nothing was "
                    "changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            autosave_service.CURRENT_STATE["active_level"] = level
            autosave_service.push_undo_snapshot(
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
                "undo_count": len(autosave_service.UNDO_STACK),
                "redo_count": len(autosave_service.REDO_STACK),
            }
        result["ai_rebound"] = _rebind_placed_ai(
            level,
            [(c["id"], c["x"], c["y"], c["z"]) for c in copies],
            find_nearest_ai_fn, op)
        result["ai_ids_missing"] = (
            len(copies) - result["ai_rebound"])
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
            result["objects"] = [
                o for o in objs
                if isinstance(o, dict)
                and o.get("level") == level]
        autosave_service._persist_autosave()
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

    if op == "group_state":
        # Paket N: persisted editor visibility/lock per level+group.
        # Editor-only (hidden/locked objects still export).  Only
        # groups that actually have objects on this level can carry
        # state, so stale/typo entries cannot accumulate.
        raw_group = body.get("group", "")
        if not isinstance(raw_group, str) \
                or len(raw_group.strip()) > autosave_service.GROUP_NAME_MAX:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"'group' must be a string of at most "
                f"{autosave_service.GROUP_NAME_MAX} characters (empty = ungrouped).",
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
        with autosave_service._STATE_LOCK:
            objs = autosave_service.CURRENT_STATE.setdefault("placed_objects", [])
            members = [o for o in objs if isinstance(o, dict)
                       and (o.get("level") or level) == level
                       and autosave_service._obj_group(o) == group]
            if not members:
                return make_error_response(
                    "GROUP_NOT_FOUND",
                    f"No placed objects in group "
                    f"'{group or '(ungrouped)'}' on {level}; "
                    "group visibility/lock was not stored.",
                    "В этой группе на уровне нет объектов; "
                    "состояние не сохранено.")
            current = autosave_service._group_entry(level, group)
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
                    "undo_count": len(autosave_service.UNDO_STACK),
                    "redo_count": len(autosave_service.REDO_STACK),
                }
            state = autosave_service._sanitize_placed_group_state(
                autosave_service.CURRENT_STATE.get("placed_group_state"))
            groups = state.setdefault(level, {})
            if updated["visible"] and not updated["locked"]:
                groups.pop(group, None)
            else:
                if group not in groups \
                        and len(groups) >= autosave_service.MAX_GROUPS_PER_LEVEL:
                    return make_error_response(
                        "GROUP_STATE_LIMIT",
                        f"Group-state limit for {level} reached "
                        f"({autosave_service.MAX_GROUPS_PER_LEVEL} groups); "
                        "nothing was changed.",
                        "Достигнут лимит групп уровня; "
                        "ничего не изменено.")
                groups[group] = updated
            if not groups:
                state.pop(level, None)
            autosave_service.CURRENT_STATE["active_level"] = level
            label = group or "(ungrouped)"
            autosave_service.push_undo_snapshot(
                f"Group '{label}' on {level}: "
                f"{'visible' if updated['visible'] else 'hidden'}, "
                f"{'locked' if updated['locked'] else 'unlocked'}",
                f"Группа '{label}' на {level}: "
                f"{'видима' if updated['visible'] else 'скрыта'}, "
                f"{'заблокирована' if updated['locked'] else 'разблокирована'}")
            autosave_service.CURRENT_STATE["placed_group_state"] = state
            result = {
                "ok": True, "changed": True, "level": level,
                "group": group, "entry": updated,
                "member_count": len(members),
                "group_state": _placement_group_state_copy(),
                "undo_count": len(autosave_service.UNDO_STACK),
                "redo_count": len(autosave_service.REDO_STACK),
            }
        autosave_service._persist_autosave()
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



    return None
