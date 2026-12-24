"""VFS / level / asset read route group (M2.2 slice 1).

Owns pure-read GET routes for VFS/level/asset inspection: OGF/LTX listings
and mesh loads, level geometry / cform / AI graph dumps, terrain textures,
config-index summary, hom_snd / level_details placeholders, level transitions,
parsed spawns, and all.spawn inspection / registry.

Each handler sends its own response via the request ``handler`` and returns
``True`` when the route was handled (the response was already sent).  Unknown
paths return ``False`` so ``server.py`` can fall through to its own chains.

This module is standalone: it imports only backend services and the studio
context -- no ``server`` module-level state (``_SPAWN_RESPONSE_CACHE``,
``_project_spawns_file``, ...).  It can therefore be unit-tested directly
without importing ``server.py``.  ``server.py`` delegates these GET routes to
this module (M2.2) and no longer keeps inline copies of them.
"""
from __future__ import annotations

import binascii
import io
import json
import struct
import zlib
from urllib.parse import unquote

from ai_graph import find_nearest_ai_node, load_ai_point_cloud
from cform_service import load_cform_binary_payload
import config_index_service
from level_geometry import (
    MEM_LEVEL_GEOM_TEX_STATS,
    build_level_geom_atlas_png,
    load_level_geom_binary_payload,
)
from ogf_geometry import load_ogf_mesh
from texture_pipeline import (
    build_level_terrain_splat_png,
    load_texture_bytes,
    terrain_texture_set,
)
import spawn_data_service


def _ogf_files():
    """OGF_FILES lives in server.py; fetched lazily so tests that patch
    ``server.OGF_FILES`` take effect (server.py imports this package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.OGF_FILES


def _ltx_files():
    """LTX_FILES lives in server.py; fetched lazily so tests that patch
    ``server.LTX_FILES`` take effect (server.py imports this package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.LTX_FILES

try:  # present in the repo; degrade to 503 when the install lacks it
    import level_details_grass_service
except Exception:  # pragma: no cover - depends on the mounted install
    level_details_grass_service = None


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------

def _file_listing(handler, file_list, qs) -> bool:
    """OGF / LTX listing shared by /api/ogf_list and /api/ltx_list."""
    q = qs.get("q", [""])[0].lower()
    limit = handler.parse_int(qs, "limit", 300, max_value=50000)
    if limit is None:
        return True  # parse_int already sent a 400
    if limit <= 0:
        limit = 300
    all_matches = [f for f in file_list if q in f.lower()]
    matches = all_matches[:limit]
    handler.send_json({
        "total": len(all_matches),
        "matches": matches,
        "returned": len(matches),
        "limit": limit,
        "truncated": len(all_matches) > len(matches),
    })
    return True


def _send_octet_stream(handler, payload) -> None:
    """Send ``payload`` as application/octet-stream with cache-disabling headers."""
    handler.send_response(200)
    handler.send_header("Content-Type", "application/octet-stream")
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
    handler.end_headers()
    try:
        handler.wfile.write(payload)
    except (BrokenPipeError, ConnectionResetError):
        pass


def _tiny_png() -> bytes:
    """A valid 1x1 fully-transparent PNG (stdlib only), used as a graceful
    fallback texture when no level terrain data is mounted."""
    width, height = 1, 1
    raw = b"\x00" + b"\x00\x00\x00\x00"  # filter byte + one transparent RGBA pixel
    compressed = zlib.compress(raw)

    def chunk(ctype: bytes, data: bytes) -> bytes:
        body = ctype + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", binascii.crc32(body) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", compressed)
    png += chunk(b"IEND", b"")
    return png


# ---------------------------------------------------------------------------
# GET
# ---------------------------------------------------------------------------

def handle_get(handler, path, qs) -> bool:
    if path == "/api/ogf_list":
        return _file_listing(handler, _ogf_files(), qs)

    if path.startswith("/api/ogf/"):
        rel = unquote(path[len("/api/ogf/"):])
        lvl = qs.get("level", [None])[0]
        handler.send_json(load_ogf_mesh(rel, level_name=lvl))
        return True

    if path == "/api/ltx_list":
        return _file_listing(handler, _ltx_files(), qs)

    if path.startswith("/api/level_ai/"):
        lvl = unquote(path.split("/api/level_ai/")[1])
        addon_id = qs.get("addon", [None])[0]
        max_nodes = handler.parse_int(qs, "max_nodes", 25000, min_value=1, max_value=1000000)
        if max_nodes is None:
            return True  # 400 already sent by parse_int
        ai_payload = load_ai_point_cloud(lvl, max_nodes=max_nodes, addon_id=addon_id)
        if "error" in ai_payload:
            # Graceful degradation: no level.ai mounted on clean CI. Return an
            # empty AI point cloud with HTTP 200 so the frontend renders an
            # empty level instead of logging a browser 404 resource error.
            ai_payload = {"positions": [], "covers": [], "total_nodes": 0}
        handler.send_json(ai_payload, status=200)
        return True

    if path.startswith("/api/nearest_ai_node/"):
        lvl = unquote(path.split("/api/nearest_ai_node/")[1])
        addon_id = qs.get("addon", [None])[0]
        qx = handler.parse_float(qs, "x", 0.0)
        if qx is None:
            return True
        qy = handler.parse_float(qs, "y", 0.0)
        if qy is None:
            return True
        qz = handler.parse_float(qs, "z", 0.0)
        if qz is None:
            return True
        res = find_nearest_ai_node(lvl, qx, qy, qz, addon_id=addon_id)
        handler.send_json(res, status=404 if "error" in res else 200)
        return True

    if path.startswith("/api/level_cform_bin/"):
        lvl = unquote(path.split("/api/level_cform_bin/")[1])
        payload = load_cform_binary_payload(lvl) or b""
        # Graceful degradation: no cform mounted on clean CI -> HTTP 200 with
        # an empty body so the frontend renders an empty level instead of
        # logging a browser 404 resource error.
        _send_octet_stream(handler, payload)
        return True

    if path.startswith("/api/texture/"):
        tex_rel = unquote(path[len("/api/texture/"):])
        level_name = qs.get("level", [None])[0]
        if tex_rel == "terrain_splat":
            res = build_level_terrain_splat_png(level_name or "l01_escape")
            if not res:
                # Graceful degradation: no terrain splat mounted on clean CI ->
                # HTTP 200 with a tiny transparent PNG so the texture loader
                # succeeds instead of logging a browser 404 resource error.
                res = (_tiny_png(), "image/png")
        elif tex_rel == "level_geom_atlas":
            try:
                atlas_page = int(qs.get("page", ["0"])[0])
            except (TypeError, ValueError):
                atlas_page = -1
            res = build_level_geom_atlas_png(
                level_name or "l01_escape", page=atlas_page)
        else:
            res = load_texture_bytes(tex_rel, level_name)
        if not res:
            handler.send_json(
                {"error": f"Texture not found: {tex_rel}"}, 404)
            return True
        data, mime = res
        handler.send_response(200)
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header(
            "Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        if tex_rel == "level_geom_atlas":
            _stats = MEM_LEVEL_GEOM_TEX_STATS.get(
                level_name or "l01_escape") or {}
            handler.send_header(
                "X-Studio-Atlas",
                f"missing={_stats.get('atlas_missing', 0)}"
                f";built={_stats.get('atlas_tiles_built', 0)}"
                f";page={atlas_page}")
        handler.end_headers()
        try:
            handler.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass
        return True

    if path.startswith("/api/level_geom/"):
        lvl = unquote(path[len("/api/level_geom/"):])
        payload = load_level_geom_binary_payload(lvl) or b""
        # Graceful degradation: no level.geom mounted on clean CI -> HTTP 200
        # with an empty body so the frontend renders an empty level instead of
        # logging a browser 404 resource error.
        handler.send_response(200)
        handler.send_header("Content-Type", "application/octet-stream")
        handler.send_header("Content-Length", str(len(payload)))
        # Honest atlas-cap accounting (Paket D/E).
        tex_stats = MEM_LEVEL_GEOM_TEX_STATS.get(lvl) or {}
        if tex_stats:
            handler.send_header(
                "X-Studio-Geom-Textures",
                f"kept={tex_stats.get('textures_kept', 0)}"
                f";total={tex_stats.get('textures_total', 0)}"
                f";dropped={tex_stats.get('textures_dropped', 0)}"
                f";dropped_indices={tex_stats.get('dropped_indices', 0)}"
                f";pages={tex_stats.get('atlas_pages', 1)}",
            )
        handler.end_headers()
        try:
            handler.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass
        return True

    if path.startswith("/api/terrain_textures/"):
        lvl = unquote(path[len("/api/terrain_textures/"):])
        tex_set = terrain_texture_set(lvl) or {"base": None, "mask": None, "details": []}
        # Graceful degradation: no terrain textures mounted on clean CI ->
        # HTTP 200 with an empty texture set so the frontend skips terrain
        # shading instead of logging a browser 404 resource error.
        handler.send_json(tex_set)
        return True

    if path == "/api/config_index":
        handler.send_service_json(
            config_index_service.index_summary(
                config_index_service.config_index()))
        return True

    if path.startswith("/api/hom_snd/"):
        handler._unavailable("hom_snd_env")
        return True

    if path.startswith("/api/level_details/"):
        lvl = unquote(path.split("/api/level_details/")[1])
        max_inst = handler.parse_int(qs, "max_instances", 22000, min_value=1, max_value=1000000)
        if max_inst is None:
            return True
        if level_details_grass_service:
            handler.send_json(
                level_details_grass_service.load_level_details_grass(
                    lvl, max_instances=max_inst))
        else:
            handler.send_json(
                {"ok": False, "error": "level_details_grass_service not loaded"}, 503)
        return True

    if path.startswith("/api/level_transitions/"):
        lvl = unquote(path.split("/api/level_transitions/")[1])
        handler.send_service_json(spawn_data_service.level_transitions(lvl))
        return True

    if path.startswith("/api/parsed_spawns/"):
        lvl = unquote(path.split("/api/parsed_spawns/")[1])
        handler.send_service_json(spawn_data_service.level_spawns(lvl))
        return True

    if path == "/api/all_spawn/inspect":
        patrol_limit = handler.parse_int(qs, "patrol_limit", 50, min_value=1, max_value=500)
        if patrol_limit is None:
            return True  # 400 already sent by parse_int
        handler.send_service_json(spawn_data_service.inspect_all_spawn(
            patrol_query=qs.get("patrol_query", [""])[0],
            patrol_limit=patrol_limit))
        return True

    if path == "/api/all_spawn/reference_registry":
        handler.send_service_json(
            spawn_data_service.combined_reference_registry()["summary"])
        return True

    return False


# ---------------------------------------------------------------------------
# POST
# ---------------------------------------------------------------------------

def handle_post(handler, path, body) -> bool:
    """This group is read-only; no POST routes yet."""
    return False
