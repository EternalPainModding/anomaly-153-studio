"""Placement route group (M2.2).

Owns: /api/placement/action, /api/save_spawns, /api/play_in_engine
(and /api/studio/play-in-engine alias).  Placement CRUD delegates to
``v010_core_service.handle_placement_action`` (the legacy shim, keeping
the ``mock.patch.object(v010, ...)`` test contract intact).
"""
from __future__ import annotations

import json
from pathlib import Path

from atomic_io import atomic_write_text
from path_security import sanitize_component, safe_join
import play_in_engine
import project_scope
import v010_core_service
from ai_graph import find_nearest_ai_node


def _spawns_cache_dir():
    """SPAWNS_CACHE_DIR lives in server.py; fetched lazily so tests that patch
    ``server.SPAWNS_CACHE_DIR`` take effect (server.py imports this package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.SPAWNS_CACHE_DIR


def handle_get(handler, path, qs) -> bool:
    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/placement/action":
        res = v010_core_service.handle_placement_action(
            body, find_nearest_ai_fn=find_nearest_ai_node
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
        handler.send_service_json(play_in_engine.handle_play_in_engine(body))
        return True

    return False


import json  # noqa: E402  (kept at bottom to preserve top-of-file import clarity)
