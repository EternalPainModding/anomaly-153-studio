"""Studio catalog / overview read routes (M2.2).

Owns GET /api/overview, /api/addons, and /api/smart_terrains/<level>.
"""
from __future__ import annotations

import json
from urllib.parse import unquote

from studio_context import (
    INDEX_DIR,
    LTX_FILES,
    OGF_FILES,
    SPAWNS_SUMMARY,
    _mounted_db0_vfs_has_game_data,
    get_addons_status,
    merged_levels_summary,
)

try:
    import smart_terrain_waypoint_service
except Exception:  # pragma: no cover - depends on the mounted install
    smart_terrain_waypoint_service = None


def handle_get(handler, path, qs) -> bool:
    if path.startswith("/api/smart_terrains/"):
        lvl = unquote(path.split("/api/smart_terrains/")[1]) or "l01_escape"
        if smart_terrain_waypoint_service:
            handler.send_json(
                smart_terrain_waypoint_service.list_level_smart_terrains(lvl))
        else:
            handler.send_json(
                {"ok": False,
                 "error": "smart_terrain_waypoint_service not loaded"}, 503)
        return True

    if path == "/api/overview":
        gm_file = INDEX_DIR / "gamemtl_materials.json"
        gamemtl = (
            json.loads(gm_file.read_text(encoding="utf-8"))
            if gm_file.is_file() else {})
        merged_levels = merged_levels_summary()
        vfs_mounted = _mounted_db0_vfs_has_game_data()
        handler.send_json({
            "ok": True,
            "vfs_mounted": vfs_mounted,
            "levels": merged_levels,
            "levels_by_addon": {"anomaly153": merged_levels},
            "spawns_summary": SPAWNS_SUMMARY,
            "ogf_count": len(OGF_FILES) if vfs_mounted else 0,
            "ltx_count": len(LTX_FILES) if vfs_mounted else 0,
            "addons": get_addons_status(),
            "materials": gamemtl,
        })
        return True

    if path == "/api/addons":
        handler.send_json({"addons": get_addons_status()})
        return True

    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/map/generate_smart_terrain":
        if smart_terrain_waypoint_service:
            handler.send_service_json(
                smart_terrain_waypoint_service
                .generate_smart_terrain_and_waypoints(body))
        else:
            handler.send_json(
                {"ok": False,
                 "error": "smart_terrain_waypoint_service not loaded"}, 503)
        return True
    return False