#!/usr/bin/env python3
"""
Quest records for the single-screen level editor.
Author / Credits: EternalPain
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

import placement_service

MAX_QUESTS = 200
MAX_TEXT = 2000
OBJECTIVES = ("reach", "fetch", "eliminate", "talk", "defend")
ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


def _quests() -> List[Dict[str, Any]]:
    rows = placement_service.CURRENT_STATE.setdefault("quests", [])
    if not isinstance(rows, list):
        placement_service.CURRENT_STATE["quests"] = []
        return placement_service.CURRENT_STATE["quests"]
    return rows


def list_quests() -> Dict[str, Any]:
    rows = _quests()[:MAX_QUESTS]
    return {"ok": True, "count": len(rows), "quests": rows}


def _clip(value: Any, limit: int) -> str:
    return str(value or "").replace("\x00", "").strip()[:limit]


def _coord(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number or abs(number) > 1_000_000:
        return 0.0
    return round(number, 3)


def _normalize(body: Dict[str, Any]) -> Dict[str, Any]:
    objective = _clip(body.get("objective_type") or body.get("objective") or "reach", 24)
    if objective not in OBJECTIVES:
        objective = "reach"
    quest_id = _clip(body.get("id") or body.get("quest_id"), 64)
    return {
        "id": quest_id,
        "title": _clip(body.get("title"), 120),
        "description": _clip(body.get("description"), MAX_TEXT),
        "giver": _clip(body.get("giver") or body.get("quest_giver"), 80),
        "objective_type": objective,
        "level": _clip(body.get("level") or placement_service.CURRENT_STATE.get("active_level") or "l01_escape", 80),
        "x": _coord(body.get("x", 0)),
        "y": _coord(body.get("y", 0)),
        "z": _coord(body.get("z", 0)),
        "reward": _clip(body.get("reward"), 200),
        "dialog": _clip(body.get("dialog") or body.get("dialog_text"), MAX_TEXT),
    }


def save_quest(body: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(body, dict):
        return placement_service.make_error_response("INVALID_QUEST", "Quest body must be an object.")
    quest = _normalize(body)
    if not ID_PATTERN.match(quest["id"]):
        return placement_service.make_error_response("INVALID_QUEST", "Quest id must start with a letter and use letters, digits, or underscores.")
    if not quest["title"]:
        return placement_service.make_error_response("INVALID_QUEST", "Quest title is required.")
    rows = _quests()
    replaced = False
    limit = min(len(rows), MAX_QUESTS)
    for index in range(limit):
        if rows[index].get("id") == quest["id"]:
            replaced = True
            break
    if not replaced and len(rows) >= MAX_QUESTS:
        return placement_service.make_error_response("LIMIT", "Quest limit reached.")
    placement_service.push_undo_snapshot(f"Save quest '{quest['id']}'")
    if replaced:
        for index in range(limit):
            if rows[index].get("id") == quest["id"]:
                rows[index] = quest
                break
    else:
        rows.append(quest)
    placement_service._persist_autosave()
    return {"ok": True, "quest": quest, "quests": rows[:MAX_QUESTS]}


def delete_quest(body: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(body, dict):
        return placement_service.make_error_response("INVALID_QUEST", "Quest body must be an object.")
    quest_id = _clip(body.get("id") or body.get("quest_id"), 64)
    if not quest_id:
        return placement_service.make_error_response("INVALID_QUEST", "Quest id is required.")
    rows = _quests()
    placement_service.push_undo_snapshot(f"Delete quest '{quest_id}'")
    placement_service.CURRENT_STATE["quests"] = [row for row in rows if row.get("id") != quest_id][:MAX_QUESTS]
    placement_service._persist_autosave()
    return list_quests()
