"""Placement route group (M2.2).

Owns: /api/placement/action, /api/save_spawns, /api/play_in_engine
(and /api/studio/play-in-engine alias).  Placement CRUD delegates to
``placement_actions.handle_placement_action`` (the extracted M2.1
implementation) and save_spawns to ``spawn_save.save``.  ``v010_core_service.handle_placement_action`` is a thin shim that
rebinds ``autosave_service`` module-level state and delegates here, so
``mock.patch.object(v010, ...)`` tests keep operating on v010's names.
"""
from __future__ import annotations

import os

import cform_service
import play_in_engine
import placement_actions
import spawn_save
from ai_graph import find_nearest_ai_node


def _ground_height_fn(level: str, x: float, z: float):
    """Real CFORM ground-height provider for placement snap-to-ground.

    Queries level.cform for the terrain height at (x, z); returns None
    when the level/cform is unavailable so placement keeps the original y
    honestly (no invented terrain)."""
    return cform_service.ground_height_at(level, x, z)


def handle_get(handler, path, qs) -> bool:
    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/placement/action":
        res = placement_actions.handle_placement_action(
            body, find_nearest_ai_fn=find_nearest_ai_node,
            get_ground_height_fn=_ground_height_fn
        )
        code = res.get("code")
        status = 200 if res.get("ok") else (404 if code == "OBJ_NOT_FOUND" else 400)
        handler.send_json(res, status)
        return True

    if path == "/api/save_spawns":
        return spawn_save.save(handler, body)

    if path in ("/api/play_in_engine", "/api/studio/play-in-engine"):
        # v0.2: Play-in-Engine was removed from the Studio UI; CLI only unless
        # explicitly opted in for dev/contract testing.
        if os.environ.get("ANOMALY_STUDIO_ENABLE_PLAY_IN_ENGINE_API", "").strip() != "1":
            handler.send_json({
                "error": "FEATURE_UNAVAILABLE",
                "message": (
                    "Play-in-Engine is CLI-only in v0.2 (use play_in_engine.py)."
                ),
            }, 404)
            return True
        handler.send_service_json(play_in_engine.handle_play_in_engine(body))
        return True

    return False
