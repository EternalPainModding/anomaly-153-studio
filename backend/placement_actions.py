#!/usr/bin/env python3
"""
backend/placement_actions.py — 3D Placement CRUD router (M2.1 facade).

Canonical placement logic is split across ``placement_helpers``,
``placement_object_ops``, and ``placement_group_ops``.  State lives in
``autosave_service`` module attributes so ``v010_core_service`` can
rebind them for backward-compatible tests before delegating here.
"""
from __future__ import annotations

from typing import Any, Dict

import autosave_service
from autosave_service import (  # noqa: F401  re-export for tests
    CURRENT_STATE,
    REDO_STACK,
    UNDO_STACK,
    _STATE_LOCK,
)
from console_log import make_error_response
from placement_helpers import PLACEMENT_OPS, _valid_level_name
from placement_object_ops import handle_object_ops
from placement_group_ops import handle_group_ops
from placement_validation import _placement_str


def handle_placement_action(body: Dict[str, Any], find_nearest_ai_fn=None,
                            get_ground_height_fn=None) -> Dict[str, Any]:
    """Placement CRUD entrypoint (live route + v010 shim delegate)."""
    if not isinstance(body, dict):
        return make_error_response(
            "INVALID_PLACEMENT_PAYLOAD", "Placement payload must be an object.",
            "Данные размещения должны быть объектом.")
    op_raw = body.get("op") or "list"
    if not isinstance(op_raw, str) or op_raw.lower() not in PLACEMENT_OPS:
        return make_error_response(
            "INVALID_OP", f"Unknown placement op: {op_raw}",
            f"Неизвестная операция размещения: {op_raw}")
    op = op_raw.lower()
    if op != "list":
        guard_error = autosave_service.check_payload_project_guard(body)
        if guard_error is not None:
            return guard_error
    problems: list[str] = []
    level = _placement_str(body, "level", "", problems)
    if problems:
        return make_error_response(
            "INVALID_PLACEMENT_PAYLOAD",
            "Invalid placement payload: " + "; ".join(problems),
            "Некорректные данные размещения: " + "; ".join(problems))
    if op != "list" and not _valid_level_name(level):
        return make_error_response(
            "INVALID_LEVEL",
            f"Unsafe level name: {level!r}",
            f"Unsafe level name: {level!r}",
        )
    with autosave_service._STATE_LOCK:
        level = level or autosave_service.CURRENT_STATE.get(
            "active_level") or "l01_escape"

    result = handle_object_ops(
        op, body, level, find_nearest_ai_fn, get_ground_height_fn)
    if result is not None:
        return result
    result = handle_group_ops(
        op, body, level, find_nearest_ai_fn, get_ground_height_fn)
    if result is not None:
        return result
    return make_error_response(
        "INVALID_OP", f"Unknown placement op: {op}",
        f"Неизвестная операция размещения: {op}")
