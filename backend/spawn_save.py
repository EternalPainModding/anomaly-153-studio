"""POST /api/save_spawns: validate and persist a level's spawn list.

Writes both the project override and the legacy parsed cache, atomically
with backups.  JSON allows integers too large for a float (and Python
also accepts the non-finite literals); those would poison the project
and later crash spawn-override export with an unhandled OverflowError,
so the list is numeric-validated before anything is written.

Kept separate from the route group so ``routes/placement.py`` stays a
thin delegation and the numeric guard is shared with the export
collector (see ``spawn_numbers``).
"""
from __future__ import annotations

import json
from typing import Any, Dict

import project_scope
from atomic_io import atomic_write_text
from path_security import sanitize_component, safe_join

from spawn_numbers import problems_for


def _bad_request(handler, message: str) -> None:
    handler.send_json(
        {"ok": False, "code": "BAD_REQUEST", "error": message}, 400)


def _invalid_numbers(handler, problems) -> None:
    detail = "; ".join(problems[:5])
    if len(problems) > 5:
        detail += f"; ... (+{len(problems) - 5} more)"
    handler.send_json({
        "ok": False,
        "code": "INVALID_SPAWN_INPUT",
        "error": ("Spawn data contains a number that is not finite or "
                  f"is too large for a float ({detail}); nothing was "
                  "written"),
    }, 400)


def save(handler, body: Dict[str, Any]) -> bool:
    """Handle POST /api/save_spawns; returns True when the route matched."""
    lvl = body.get("level", "")
    if not isinstance(lvl, str) or not lvl.strip():
        _bad_request(handler, "'level' is required")
        return True
    lvl = lvl.strip()
    file_key = sanitize_component(lvl.replace(":", "_"), fallback="")
    if not file_key:
        _bad_request(handler, f"Invalid level name: {lvl!r}")
        return True
    spawns = body.get("spawns")
    if not isinstance(spawns, list):
        _bad_request(handler, "'spawns' must be a list")
        return True

    # Reject before any write: a huge integer or non-finite number is
    # valid JSON but not representable as a float, and would break the
    # spawn-override export later (or silently persist bad data).
    problems = problems_for(spawns)
    if problems:
        _invalid_numbers(handler, problems)
        return True

    import server as _server  # noqa: PLC0415  (_SPAWN_WRITE_LOCK lives in server)

    cache_dir = _server.SPAWNS_CACHE_DIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    sp_file = safe_join(cache_dir, f"{file_key}_spawns.json")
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
            safe_join(cache_dir, f"{file_key}_spawns.meta.json"),
            json.dumps({"project": active_project, "level": lvl},
                       indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    handler.send_json(
        {"ok": True, "level": lvl, "count": len(spawns),
         "project": active_project})
    return True