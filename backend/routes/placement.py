"""Placement route group (M2.2).

Owns: /api/placement/action, /api/save_spawns, /api/play_in_engine
(and /api/studio/play-in-engine alias).  Placement CRUD delegates to
``placement_actions.handle_placement_action`` (the extracted M2.1
implementation).  ``v010_core_service.handle_placement_action`` is a thin shim that
rebinds ``autosave_service`` module-level state and delegates here, so
``mock.patch.object(v010, ...)`` tests keep operating on v010's names.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from atomic_io import atomic_write_text
from path_security import sanitize_component, safe_join
import cform_service
import play_in_engine
import placement_actions
import project_scope
from ai_graph import find_nearest_ai_node


def _ground_height_fn(level: str, x: float, z: float):
    """Real CFORM ground-height provider for placement snap-to-ground.

    Queries level.cform for the terrain height at (x, z); returns None
    when the level/cform is unavailable so placement keeps the original y
    honestly (no invented terrain)."""
    return cform_service.ground_height_at(level, x, z)


def _spawns_cache_dir():
    """SPAWNS_CACHE_DIR lives in server.py; fetched lazily so tests that patch
    ``server.SPAWNS_CACHE_DIR`` take effect (server.py imports this package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.SPAWNS_CACHE_DIR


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
        lvl = body.get("level", "")
        if not isinstance(lvl, str) or not lvl.strip():
            handler.send_json(
                {"ok": False, "code": "BAD_REQUEST", "error": "'level' is required"},
                400,
            )
            return True
        lvl = lvl.strip()
        file_key = sanitize_component(lvl.replace(":", "_"), fallback="")
        if not file_key:
            handler.send_json(
                {
                    "ok": False,
                    "code": "BAD_REQUEST",
                    "error": f"Invalid level name: {lvl!r}",
                },
                400,
            )
            return True
        if "spawns" not in body or not isinstance(body.get("spawns"), list):
            handler.send_json(
                {
                    "ok": False,
                    "code": "BAD_REQUEST",
                    "error": "'spawns' must be a list",
                },
                400,
            )
            return True
        spawns = body["spawns"]
        import server as _server  # noqa: PLC0415  (_SPAWN_WRITE_LOCK lives in server)

        _spawns_cache_dir().mkdir(parents=True, exist_ok=True)
        sp_file = safe_join(_spawns_cache_dir(), f"{file_key}_spawns.json")
        active_project = project_scope.active_project_id()
        sp_project = _server._project_spawns_file(file_key, active_project)
        with _server._SPAWN_WRITE_LOCK:
            atomic_write_text(
                sp_file,
                json.dumps(spawns, indent=2, ensure_ascii=False),
                encoding="utf-8",
                backup=True,
            )
            sp_project.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(
                sp_project,
                json.dumps(spawns, indent=2, ensure_ascii=False),
                encoding="utf-8",
                backup=True,
            )
            atomic_write_text(
                safe_join(_spawns_cache_dir(), f"{file_key}_spawns.meta.json"),
                json.dumps({"project": active_project, "level": lvl}, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        handler.send_json(
            {"ok": True, "level": lvl, "count": len(spawns), "project": active_project}
        )
        return True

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


import json  # noqa: E402  (kept at bottom to preserve top-of-file import clarity)
