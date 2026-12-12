#!/usr/bin/env python3
"""
Placement, undo, and redo for one canonical object per id.
Author / Credits: EternalPain
"""
from __future__ import annotations

import copy
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import settings_service

MAX_UNDO = 60
MAX_OBJECTS = 5000
MAX_NAME = 80

STUDIO_ROOT = (
    Path(os.environ["ANOMALY_STUDIO_ROOT"]).resolve()
    if os.environ.get("ANOMALY_STUDIO_ROOT")
    else (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent)
)
PROJECTS_DIR = STUDIO_ROOT / "projects"

UNDO_STACK: List[Dict[str, Any]] = []
REDO_STACK: List[Dict[str, Any]] = []
CURRENT_STATE: Dict[str, Any] = {
    "project": "default",
    "active_level": "l01_escape",
    "placed_objects": [],
    "quests": [],
    "updated_at": "",
}


def append_log(level: str, msg_en: str, msg_ru: str = "", category: str = "system", details: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"ok": True, "level": str(level or "INFO"), "msg_en": str(msg_en or ""), "category": str(category or "system")}


def make_error_response(code: str, msg_en: str, msg_ru: str = "", hint_en: str = "", hint_ru: str = "", exc: Optional[Exception] = None) -> Dict[str, Any]:
    return {"ok": False, "code": str(code or "ERROR"), "message": str(msg_en or "Request failed"), "hint_en": str(hint_en or "")}


def _autosave_dir(project: str = "default") -> Path:
    folder = PROJECTS_DIR / (project or "default") / "autosave"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _persist_autosave(label_en: str = "Autosave", label_ru: str = "") -> None:
    CURRENT_STATE["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    project = str(CURRENT_STATE.get("project") or "default")
    path = _autosave_dir(project) / "state_latest.json"
    path.write_text(json.dumps(CURRENT_STATE, indent=2), encoding="utf-8")


def load_autosave_state(project: str = "default") -> Dict[str, Any]:
    global CURRENT_STATE
    path = _autosave_dir(project) / "state_latest.json"
    if not path.is_file():
        return CURRENT_STATE
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return CURRENT_STATE
    if isinstance(loaded, dict):
        CURRENT_STATE.update(loaded)
    return CURRENT_STATE


def push_undo_snapshot(action_en: str, action_ru: str = "") -> None:
    UNDO_STACK.append({
        "action_en": action_en,
        "action_ru": action_ru or action_en,
        "ts": datetime.now().strftime("%H:%M:%S"),
        "state": copy.deepcopy(CURRENT_STATE),
    })
    if len(UNDO_STACK) > MAX_UNDO:
        UNDO_STACK.pop(0)
    REDO_STACK.clear()
    assert len(UNDO_STACK) <= MAX_UNDO


def _swap_state(source: List[Dict[str, Any]], dest: List[Dict[str, Any]]) -> Dict[str, Any]:
    global CURRENT_STATE
    if not source:
        return {}
    item = source.pop()
    dest.append({
        "action_en": item.get("action_en", ""),
        "action_ru": item.get("action_ru", ""),
        "ts": datetime.now().strftime("%H:%M:%S"),
        "state": copy.deepcopy(CURRENT_STATE),
    })
    CURRENT_STATE = copy.deepcopy(item["state"])
    _persist_autosave()
    return item


def perform_undo() -> Dict[str, Any]:
    if not UNDO_STACK:
        return {"ok": False, "message_en": "Nothing to undo.", "state": CURRENT_STATE, "undo_count": 0, "redo_count": len(REDO_STACK)}
    item = _swap_state(UNDO_STACK, REDO_STACK)
    return {"ok": True, "action_en": item.get("action_en", ""), "state": CURRENT_STATE, "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK)}


def perform_redo() -> Dict[str, Any]:
    if not REDO_STACK:
        return {"ok": False, "message_en": "Nothing to redo.", "state": CURRENT_STATE, "undo_count": len(UNDO_STACK), "redo_count": 0}
    item = _swap_state(REDO_STACK, UNDO_STACK)
    return {"ok": True, "action_en": item.get("action_en", ""), "state": CURRENT_STATE, "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK)}


def get_undo_history_state() -> Dict[str, Any]:
    commands = []
    limit = min(len(UNDO_STACK), MAX_UNDO)
    for index in range(limit):
        item = UNDO_STACK[index]
        commands.append({"index": index, "action_en": item.get("action_en", ""), "ts": item.get("ts", "")})
    return {"ok": True, "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK), "undo_commands": commands}


def _finite(value: Any, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if number != number or abs(number) > 1_000_000:
        return fallback
    return number


def _objects() -> List[Dict[str, Any]]:
    objs = CURRENT_STATE.setdefault("placed_objects", [])
    if not isinstance(objs, list):
        CURRENT_STATE["placed_objects"] = []
        return CURRENT_STATE["placed_objects"]
    return objs


def _for_level(level: str) -> List[Dict[str, Any]]:
    found = [obj for obj in _objects() if obj.get("level") == level]
    return found[:MAX_OBJECTS]


def _find(obj_id: str) -> Optional[Dict[str, Any]]:
    limit = min(len(_objects()), MAX_OBJECTS)
    for index in range(limit):
        obj = _objects()[index]
        if obj.get("id") == obj_id:
            return obj
    return None


def _assert_one(obj_id: str) -> None:
    matches = 0
    limit = min(len(_objects()), MAX_OBJECTS)
    for index in range(limit):
        if _objects()[index].get("id") == obj_id:
            matches += 1
    assert matches == 1, "canonical object id must appear once"


def _result(level: str, extra: Dict[str, Any]) -> Dict[str, Any]:
    payload = {"ok": True, "objects": _for_level(level), "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK)}
    payload.update(extra)
    return payload


def _place(body: Dict[str, Any], level: str, find_nearest_ai_fn) -> Dict[str, Any]:
    objs = _objects()
    if len(objs) >= MAX_OBJECTS:
        return make_error_response("LIMIT", "Placement limit reached.")
    section = str(body.get("section") or "stalker").strip()[:MAX_NAME] or "stalker"
    name = str(body.get("name") or section).strip()[:MAX_NAME] or section
    x = round(_finite(body.get("x", 0.0), 0.0), 3)
    y = round(_finite(body.get("y", 0.0), 0.0), 3)
    z = round(_finite(body.get("z", 0.0), 0.0), 3)
    lvid, gvid = int(_finite(body.get("lvid", 0), 0)), int(_finite(body.get("gvid", 0), 0))
    if find_nearest_ai_fn:
        try:
            ai_res = find_nearest_ai_fn(level, x, y, z)
            if isinstance(ai_res, dict) and "level_vertex_id" in ai_res:
                lvid = int(ai_res["level_vertex_id"])
            if isinstance(ai_res, dict) and "game_vertex_id" in ai_res:
                gvid = int(ai_res["game_vertex_id"])
        except Exception:
            pass
    push_undo_snapshot(f"Place 3D object '{name}' ({section})")
    created = {
        "id": f"obj_{int(time.time() * 1000)}_{len(objs) + 1}",
        "name": name,
        "section": section,
        "mesh": str(body.get("mesh") or "").strip()[:180],
        "category": str(body.get("category") or "object").strip()[:40],
        "level": level,
        "x": x, "y": y, "z": z,
        "rot_y": round(_finite(body.get("rot_y", 0.0), 0.0), 3),
        "scale": round(_finite(body.get("scale", 1.0), 1.0), 3),
        "lvid": lvid, "gvid": gvid,
        "story_id": str(body.get("story_id") or "")[:80],
        "quest_id": str(body.get("quest_id") or "")[:80],
    }
    objs.append(created)
    _assert_one(created["id"])
    _persist_autosave()
    return _result(level, {"object": created})


def _transform(body: Dict[str, Any], level: str) -> Dict[str, Any]:
    target = _find(str(body.get("id") or ""))
    if target is None:
        return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {body.get('id')}")
    push_undo_snapshot(f"Transform 3D object '{target.get('name', '')}'")
    for key in ("x", "y", "z", "rot_y", "scale"):
        if key in body and body[key] is not None:
            target[key] = round(_finite(body[key], target.get(key, 0.0)), 3)
    for key in ("name", "section", "mesh", "story_id", "quest_id"):
        if key in body and body[key] is not None:
            target[key] = str(body[key]).strip()[:MAX_NAME if key != "mesh" else 180]
    _assert_one(str(target.get("id")))
    _persist_autosave()
    return _result(level, {"object": target})


def _delete(body: Dict[str, Any], level: str) -> Dict[str, Any]:
    obj_id = str(body.get("id") or "")
    target = _find(obj_id)
    if target is None:
        return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}")
    push_undo_snapshot(f"Delete 3D object '{target.get('name', '')}'")
    CURRENT_STATE["placed_objects"] = [obj for obj in _objects() if obj.get("id") != obj_id]
    _persist_autosave()
    return _result(level, {"deleted_id": obj_id})


def handle_placement_action(body: Dict[str, Any], find_nearest_ai_fn=None) -> Dict[str, Any]:
    if not isinstance(body, dict):
        return make_error_response("INVALID_OP", "Placement body must be an object.")
    op = str(body.get("op") or "list").lower()
    level = str(body.get("level") or CURRENT_STATE.get("active_level") or "l01_escape")[:80]
    CURRENT_STATE["active_level"] = level
    if op == "list":
        return _result(level, {"level": level})
    if op == "place":
        return _place(body, level, find_nearest_ai_fn)
    if op in ("move", "update", "rotate_scale"):
        return _transform(body, level)
    if op == "delete":
        return _delete(body, level)
    return make_error_response("INVALID_OP", f"Unknown placement op: {op}")


def boot() -> None:
    try:
        active = settings_service.load_settings().get("active_project", "default")
        load_autosave_state(str(active or "default"))
    except Exception:
        return


boot()
