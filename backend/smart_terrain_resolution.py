#!/usr/bin/env python3
"""Smart-terrain / waypoint-chain service -- level graph resolution.

Owns the native fast_cform helper, the GVID/LVID caches and the exact
level.ai -> LVID / game_graph_gvids.json -> GVID resolution used by
``generate_smart_terrain_and_waypoints``.  Bounds checking lives here so
both the generator and the payload validator share one source of truth.
"""
from __future__ import annotations

import ctypes
import json
import logging
import math
import os
import struct
import sys
import threading
from pathlib import Path
from typing import Any

from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
from path_security import (  # noqa: E402
    PathTraversalError,
    safe_join,
    sanitize_component,
)
from smart_terrain_paths import (  # noqa: E402
    RE_INDEX_DIR,
    ROOT,
    STUDIO_DIR,
    UNPACKED_DIR,
)

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.RLock()

# Native fast_cform helper: optional acceleration for the nearest-node
# scan.  When the shared library is absent the pure-Python fallback in
# resolve_lvid_and_gvid() produces identical results.
_FAST_CFORM_LIB = None
_FAST_CFORM_NAME = (
    "fast_cform.dll" if os.name == "nt"
    else "libfast_cform.dylib" if sys.platform == "darwin"
    else "libfast_cform.so"
)
_FAST_CFORM_SO = Path(__file__).resolve().parent / _FAST_CFORM_NAME
if _FAST_CFORM_SO.is_file():
    try:
        _FAST_CFORM_LIB = ctypes.CDLL(str(_FAST_CFORM_SO))
        _FAST_CFORM_LIB.find_nearest_ai_node.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        ]
        _FAST_CFORM_LIB.find_nearest_ai_node.restype = ctypes.c_uint32
    except Exception:
        logger.warning(
            "Native fast_cform helper %s not loadable, using Python fallback",
            _FAST_CFORM_SO, exc_info=True,
        )
        _FAST_CFORM_LIB = None

_GVID_CACHE: dict[str, list[dict[str, Any]]] | None = None
_LEVEL_AI_CACHE: dict[str, bytes] = {}


def _load_gvid_table() -> dict[str, list[dict[str, Any]]]:
    global _GVID_CACHE
    with _CACHE_LOCK:
        return _load_gvid_table_locked()


def _load_gvid_table_locked() -> dict[str, list[dict[str, Any]]]:
    global _GVID_CACHE
    if _GVID_CACHE is not None:
        return _GVID_CACHE
    for candidate in (
        STUDIO_DIR / "index" / "game_graph_gvids.json",
        RE_INDEX_DIR / "game_graph_gvids.json",
    ):
        if candidate.is_file():
            try:
                raw = json.loads(candidate.read_text(encoding="utf-8"))
                _GVID_CACHE = raw.get("by_level", raw if isinstance(raw, dict) else {})
                return _GVID_CACHE
            except Exception:
                logger.debug(
                    "Could not read GVID table %s", candidate, exc_info=True
                )
    _GVID_CACHE = {}
    return _GVID_CACHE


def _load_level_ai_bytes(level_name: str) -> bytes | None:
    safe_level = sanitize_component(str(level_name), fallback="l01_escape")
    with _CACHE_LOCK:
        if safe_level in _LEVEL_AI_CACHE:
            return _LEVEL_AI_CACHE[safe_level]
    for base in (UNPACKED_DIR / "levels", ROOT / "gamedata" / "levels"):
        try:
            candidate = safe_join(base, safe_level, "level.ai")
        except PathTraversalError:
            logger.warning("Blocked level.ai path escaping %s: %r", base, level_name)
            continue
        if candidate.is_file():
            try:
                if candidate.stat().st_size > 512 * 1024 * 1024:
                    logger.warning("level.ai too large, refusing: %s", candidate)
                    return None
            except OSError:
                continue
            data = candidate.read_bytes()
            if len(data) >= 56:
                with _CACHE_LOCK:
                    if len(_LEVEL_AI_CACHE) >= 8:
                        _LEVEL_AI_CACHE.clear()
                    _LEVEL_AI_CACHE[safe_level] = data
                return data
    return None


def resolve_lvid_and_gvid(level_name: str, pos: list[float] | tuple[float, float, float]) -> dict[str, Any]:
    """Resolves exact level_vertex_id (level.ai) and game_vertex_id (game_graph_gvids.json) for a 3D point."""
    qx = float(pos[0]) if len(pos) > 0 else 0.0
    qy = float(pos[1]) if len(pos) > 1 else 0.0
    qz = float(pos[2]) if len(pos) > 2 else 0.0

    # 1. Resolve GVID
    gvid = 0
    gvid_min = 0
    gvid_max = 0
    gvid_table = _load_gvid_table()
    verts = gvid_table.get(level_name, [])
    if verts:
        gvid_min = int(verts[0]["gvid"])
        gvid_max = int(verts[-1]["gvid"])
        best_v = min(
            verts,
            key=lambda v: (
                (float(v["local_pos"][0]) - qx) ** 2
                + (float(v["local_pos"][1]) - qy) ** 2
                + (float(v["local_pos"][2]) - qz) ** 2
            ),
        )
        gvid = int(best_v["gvid"])

    # 2. Resolve LVID
    lvid = 0
    node_pos = [round(qx, 4), round(qy, 4), round(qz, 4)]
    dist = 0.0
    ai_data = _load_level_ai_bytes(level_name)
    if ai_data is not None:
        version, vertex_count, cell_size, factor_y, min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from(
            "<IIffffffff", ai_data, 0
        )
        # Validate before the native scan: vertex_count must fit in
        # the bytes present (native OOB read otherwise), cell_size /
        # AABB finite and sane, row_length >= 1.
        _ai_ok = (
            0 < vertex_count <= 10_000_000
            and all(math.isfinite(v) for v in (cell_size, factor_y, min_x, min_y, min_z, max_x, max_y, max_z))
            and cell_size > 0 and factor_y >= 0
            and max_x >= min_x and max_y >= min_y and max_z >= min_z
        )
        rec_size = 0
        row_length = 0
        if _ai_ok:
            rec_size = (len(ai_data) - 56) // vertex_count
            if rec_size not in (21, 23, 25):
                rec_size = 25 if version == 13 else (21 if version <= 8 else 23)
            row_length = int((max_z - min_z) / cell_size + 1.5001)
            _ai_ok = (
                vertex_count <= (len(ai_data) - 56) // rec_size
                and 1 <= row_length <= 1_000_000
            )
        if not _ai_ok:
            logger.warning(
                "Rejecting malformed level.ai for %s (vertex_count=%r cell_size=%r)",
                level_name, vertex_count, cell_size,
            )
        if _ai_ok:
            nodes_bytes = ai_data[56:56 + vertex_count * rec_size]

            if _FAST_CFORM_LIB is not None:
                out_pos = (ctypes.c_float * 3)()
                out_dist = ctypes.c_float()
                best_id = int(
                    _FAST_CFORM_LIB.find_nearest_ai_node(
                        nodes_bytes,
                        vertex_count,
                        rec_size,
                        row_length,
                        cell_size,
                        factor_y,
                        min_x,
                        min_y,
                        min_z,
                        qx,
                        qy,
                        qz,
                        out_pos,
                        ctypes.byref(out_dist),
                    )
                )
                if 0 <= best_id < vertex_count and math.isfinite(float(out_dist.value)):
                    lvid = best_id
                else:
                    logger.warning("Native AI search implausible result %r", best_id)
                node_pos = [round(float(out_pos[0]), 4), round(float(out_pos[1]), 4), round(float(out_pos[2]), 4)]
                dist = round(float(out_dist.value), 4)
            else:
                pxz_off = 19 if rec_size == 25 else (rec_size - 5)
                inv_65535 = factor_y / 65535.0
                best_d2 = 1e30
                for i in range(vertex_count):
                    off = i * rec_size + pxz_off
                    if off + 5 > len(nodes_bytes):
                        break
                    b0, b1, b2, b3, b4 = nodes_bytes[off : off + 5]
                    packed_xz = b0 | (b1 << 8) | (b2 << 16)
                    packed_y = b3 | (b4 << 8)
                    row = packed_xz // row_length
                    col = packed_xz % row_length
                    nx = row * cell_size + min_x
                    ny = packed_y * inv_65535 + min_y
                    nz = col * cell_size + min_z
                    d2 = (nx - qx) ** 2 + (ny - qy) ** 2 + (nz - qz) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        lvid = i
                        node_pos = [round(nx, 4), round(ny, 4), round(nz, 4)]
                dist = round(best_d2 ** 0.5, 4)

    return {
        "level_vertex_id": lvid,
        "game_vertex_id": gvid,
        "gvid_min": gvid_min,
        "gvid_max": gvid_max,
        "node_pos": node_pos,
        "distance": dist,
    }


def _level_position_bounds(
        level_name: str) -> tuple[
            tuple[list[float], list[float]] | None, str | None]:
    """Return the authored LVID box of *level_name*.

    ``(bounds, None)`` when level.ai is mounted and usable,
    ``(None, None)`` when neither level.ai nor game-graph data is
    available (a synthetic design artifact or a completely unmounted
    level: positions cannot be bounds-checked, so the caller skips that
    check), or ``(None, reason)`` when the data is present but cannot be
    used (level.ai missing while the graph has vertices, a malformed
    level.ai, or a game graph with no vertices for the level; emitting
    LVID/GVID 0 would be a silent failure).
    """
    ai_data = _load_level_ai_bytes(level_name)
    if ai_data is None or len(ai_data) < 56:
        if _load_gvid_table().get(level_name):
            return None, (f"level.ai for {level_name!r} not found or "
                          f"unreadable but the game graph has vertices; "
                          f"cannot resolve LVID")
        # Neither source is available (synthetic design artifact or
        # unmounted level): the caller skips the bounds check.
        return None, None
    try:
        (_version, vertex_count, cell_size, factor_y,
         min_x, min_y, min_z, max_x, max_y, max_z) = struct.unpack_from(
            "<IIffffffff", ai_data, 0)
    except struct.error:
        return None, f"level.ai for {level_name!r} has a truncated header"
    if not (
        0 < vertex_count <= 10_000_000
        and all(math.isfinite(v) for v in (
            cell_size, factor_y, min_x, min_y, min_z,
            max_x, max_y, max_z))
        and cell_size > 0
        and factor_y >= 0
        and max_x >= min_x and max_y >= min_y and max_z >= min_z
    ):
        return None, f"level.ai for {level_name!r} has malformed bounds"
    if not (_load_gvid_table().get(level_name) or []):
        return None, (f"game graph has no vertices for {level_name!r}; "
                      f"cannot resolve a GVID")
    return ([min_x, min_y, min_z], [max_x, max_y, max_z]), None


def _position_inside_bounds(
        point: list[float], min_xyz: list[float],
        max_xyz: list[float], tolerance: float = 1.0) -> bool:
    """True when *point* lies inside the level box (1 m tolerance)."""
    return all(
        lo - tolerance <= value <= hi + tolerance
        for value, lo, hi in zip(point, min_xyz, max_xyz))


def invalidate_smart_terrain_caches() -> None:
    global _GVID_CACHE
    with _CACHE_LOCK:
        _GVID_CACHE = None
        _LEVEL_AI_CACHE.clear()


_reg_cache("smart_terrain", invalidate_smart_terrain_caches)