"""level.ai navigation graph: point cloud, game-vertex lookup, nearest node.

Extracted verbatim from server.py (Phase 1 backend split); server.py
re-exports these names.
"""
from __future__ import annotations

import ctypes
import json
import logging
import math
import struct
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cform_service import FAST_CFORM_LIB  # noqa: E402
from studio_context import INDEX_DIR, STUDIO_DIR, resolve_level_dir  # noqa: E402

logger = logging.getLogger(__name__)

MEM_AI_RAW_CACHE = {}
# Request handlers and placement workers read/clear this cache from
# parallel threads; protect it and key entries by file identity.
_AI_CACHE_LOCK = threading.RLock()
_GVID_LOCK = threading.RLock()

MAX_LEVEL_AI_BYTES = 512 * 1024 * 1024
MAX_AI_VERTICES = 10_000_000
MAX_AI_ROW_LENGTH = 1_000_000


def _parse_ai_header(data: bytes):
    """Validate a level.ai header before any native/Python scan.

    Returns (fields_dict, None) or (None, error_str).  vertex_count
    is bounded by the bytes actually present so the native
    find_nearest_ai_node can never read past the buffer; cell_size,
    factor_y and the AABB must be finite and sane, row_length >= 1.
    """
    if data is None or len(data) < 56:
        return None, "level.ai too small"
    (version, vertex_count, cell_size, factor_y,
     min_x, min_y, min_z, max_x, max_y, max_z) = struct.unpack_from(
        "<IIffffffff", data, 0
    )
    if vertex_count == 0:
        return None, "Empty level.ai"
    if vertex_count > MAX_AI_VERTICES:
        return None, f"level.ai vertex_count implausible: {vertex_count}"
    floats = (cell_size, factor_y, min_x, min_y, min_z, max_x, max_y, max_z)
    if not all(math.isfinite(v) for v in floats):
        return None, "level.ai header contains non-finite values"
    if cell_size <= 0:
        return None, f"level.ai cell_size must be positive: {cell_size}"
    if factor_y < 0:
        return None, f"level.ai factor_y must not be negative: {factor_y}"
    if max_x < min_x or max_y < min_y or max_z < min_z:
        return None, "level.ai AABB max < min"
    derived = (len(data) - 56) // vertex_count
    if derived in (21, 23, 25):
        rec_size = derived
    else:
        rec_size = 25 if version == 13 else (21 if version <= 8 else 23)
    if vertex_count > (len(data) - 56) // rec_size:
        return None, (
            f"level.ai truncated: vertex_count={vertex_count} rec_size={rec_size} "
            f"but only {len(data) - 56} node bytes present"
        )
    row_length = int((max_z - min_z) / cell_size + 1.5001)
    if row_length < 1 or row_length > MAX_AI_ROW_LENGTH:
        return None, f"level.ai row_length implausible: {row_length}"
    return {
        "version": version, "vertex_count": vertex_count,
        "cell_size": cell_size, "factor_y": factor_y,
        "min_x": min_x, "min_y": min_y, "min_z": min_z,
        "max_x": max_x, "max_y": max_y, "max_z": max_z,
        "rec_size": rec_size, "row_length": row_length,
    }, None




def _get_level_ai_raw(level_name: str, addon_id: str = None):
    ai_path = resolve_level_dir(level_name, addon_id) / "level.ai"
    if not ai_path.is_file():
        return None
    try:
        st = ai_path.stat()
    except OSError:
        return None
    if st.st_size > MAX_LEVEL_AI_BYTES:
        return None
    # Path-only keys served stale navigation data after a level.ai was
    # replaced in place (regenerated/re-mounted addon).  Include mtime
    # and size so a changed file always re-reads.
    key = (str(ai_path), st.st_mtime_ns, st.st_size)
    with _AI_CACHE_LOCK:
        cached = MEM_AI_RAW_CACHE.get(key)
    if cached is not None:
        return cached
    data = ai_path.read_bytes()
    if len(data) > MAX_LEVEL_AI_BYTES:
        return None
    if len(data) < 56:
        return None
    with _AI_CACHE_LOCK:
        if len(MEM_AI_RAW_CACHE) >= 8:
            MEM_AI_RAW_CACHE.clear()
        MEM_AI_RAW_CACHE[key] = data
    return data


def load_ai_point_cloud(level_name: str, max_nodes: int = 25000, addon_id: str = None) -> dict:
    """Sample 3D positions from level.ai to render the AI Navigation Mesh in 3D."""
    data = _get_level_ai_raw(level_name, addon_id)
    if data is None:
        return {"error": f"level.ai not found for {level_name}"}

    hdr, err = _parse_ai_header(data)
    if err:
        return {"error": err}
    version = hdr["version"]; vertex_count = hdr["vertex_count"]
    cell_size = hdr["cell_size"]; factor_y = hdr["factor_y"]
    min_x, min_y, min_z = hdr["min_x"], hdr["min_y"], hdr["min_z"]
    max_x, max_y, max_z = hdr["max_x"], hdr["max_y"], hdr["max_z"]
    rec_size = hdr["rec_size"]; row_length = hdr["row_length"]
    pxz_off = 19 if rec_size == 25 else (rec_size - 5)
    max_nodes = max(1, min(int(max_nodes or 1), 250_000))

    # Ceil division: floor step sampled 25,525 nodes for
    # max_nodes=25,000 on Promzone (893,360 AI vertices).
    step = max(1, -(-vertex_count // max_nodes))
    positions = []
    covers = []
    raw = memoryview(data)[56:]

    for idx in range(0, vertex_count, step):
        off = idx * rec_size
        if off + rec_size > len(raw):
            break
        if rec_size == 25:
            packed_xz = struct.unpack_from("<I", raw, off + 19)[0]
            packed_y = struct.unpack_from("<H", raw, off + 23)[0]
        else:
            b0, b1, b2, b3, b4 = raw[off + pxz_off : off + pxz_off + 5]
            packed_xz = b0 | (b1 << 8) | (b2 << 16)
            packed_y = b3 | (b4 << 8)
        row = packed_xz // row_length
        col = packed_xz % row_length
        x = min_x + row * cell_size
        z = min_z + col * cell_size
        y = min_y + (packed_y / 65535.0) * factor_y
        cov_off = 12 if rec_size >= 23 else 10
        cov_raw = struct.unpack_from("<H", raw, off + cov_off)[0]
        c_avg = ((cov_raw & 0xF) + ((cov_raw >> 4) & 0xF) + ((cov_raw >> 8) & 0xF) + ((cov_raw >> 12) & 0xF)) / 60.0
        positions.extend([round(x, 2), round(y, 2), round(z, 2)])
        covers.append(round(c_avg, 2))

    return {
        "level": level_name,
        "version": version,
        "total_nodes": vertex_count,
        "sampled_nodes": len(positions) // 3,
        "cell_size": round(cell_size, 4),
        "aabb_min": [round(min_x, 2), round(min_y, 2), round(min_z, 2)],
        "aabb_max": [round(max_x, 2), round(max_y, 2), round(max_z, 2)],
        "positions": positions,
        "covers": covers,
    }


_GAME_GRAPH_GVID_CACHE = None
# Paket AS: why the GVID index yielded nothing.  A corrupt
# game_graph_gvids.json used to degrade silently to GVID 0 for
# every placement -- indistinguishable from "level has no game
# vertices" -- and malformed entries crashed the lookup.
_GAME_GRAPH_GVID_STATUS = "not_loaded"


def _valid_gvid_vert(v) -> bool:
    try:
        pos = v["local_pos"]
        return (isinstance(v, dict)
                and len(pos) >= 3
                and all(math.isfinite(float(pos[i])) for i in range(3))
                and math.isfinite(float(v["gvid"])))
    except (TypeError, ValueError, KeyError, IndexError):
        return False


def lookup_exact_game_vertex_id(level_name: str, qx: float, qy: float, qz: float) -> dict:
    global _GAME_GRAPH_GVID_CACHE, _GAME_GRAPH_GVID_STATUS
    with _GVID_LOCK:
        return _lookup_exact_game_vertex_id_locked(level_name, qx, qy, qz)


def _lookup_exact_game_vertex_id_locked(level_name: str, qx: float,
                                        qy: float, qz: float) -> dict:
    global _GAME_GRAPH_GVID_CACHE, _GAME_GRAPH_GVID_STATUS
    if _GAME_GRAPH_GVID_CACHE is None:
        gg_path = (STUDIO_DIR / "index" / "game_graph_gvids.json") if (STUDIO_DIR / "index" / "game_graph_gvids.json").is_file() else (INDEX_DIR / "game_graph_gvids.json")
        if gg_path.is_file():
            try:
                data = json.loads(gg_path.read_text(encoding="utf-8"))
                by_level = data.get("by_level") if isinstance(data, dict) else None
                if not isinstance(by_level, dict):
                    raise ValueError("no 'by_level' object in GVID index")
                cache = {}
                dropped = 0
                for lvl, verts in by_level.items():
                    if not isinstance(verts, list):
                        dropped += 1
                        continue
                    good = [v for v in verts if _valid_gvid_vert(v)]
                    dropped += len(verts) - len(good)
                    cache[lvl] = good
                _GAME_GRAPH_GVID_CACHE = cache
                _GAME_GRAPH_GVID_STATUS = (
                    f"ok ({dropped} malformed entries skipped)"
                    if dropped else "ok")
                if dropped:
                    logger.warning(
                        "GVID index %s: %d malformed entries skipped",
                        gg_path, dropped)
            except Exception as exc:
                _GAME_GRAPH_GVID_CACHE = {}
                _GAME_GRAPH_GVID_STATUS = (
                    f"corrupt: {type(exc).__name__}: {exc}")
                logger.warning(
                    "GVID index %s unreadable; game_vertex_id stays 0 "
                    "until it is rebuilt", gg_path, exc_info=True)
        else:
            _GAME_GRAPH_GVID_CACHE = {}
            _GAME_GRAPH_GVID_STATUS = "missing"
    verts = _GAME_GRAPH_GVID_CACHE.get(level_name, [])
    if not verts:
        reason = (_GAME_GRAPH_GVID_STATUS
                  if _GAME_GRAPH_GVID_STATUS != "ok"
                  else f"no game vertices indexed for {level_name}")
        return {"game_vertex_id": 0, "gvid_min": 0, "gvid_max": 0,
                "gvid_index_status": _GAME_GRAPH_GVID_STATUS,
                "gvid_unavailable_reason": reason}
    best_v = min(verts, key=lambda v: (v["local_pos"][0] - qx)**2 + (v["local_pos"][1] - qy)**2 + (v["local_pos"][2] - qz)**2)
    return {
        "game_vertex_id": int(best_v["gvid"]),
        "gvid_min": int(verts[0]["gvid"]),
        "gvid_max": int(verts[-1]["gvid"]),
        "gvid_pos": best_v["local_pos"],
        "gvid_index_status": _GAME_GRAPH_GVID_STATUS,
    }

def find_nearest_ai_node(level_name: str, qx: float, qy: float, qz: float, addon_id: str = None) -> dict:
    """Find the closest level_vertex_id in level.ai (v8/v9/v10/v13) to world position (qx, qy, qz)."""
    data = _get_level_ai_raw(level_name, addon_id)
    if data is None:
        return {"error": f"level.ai not found for {level_name}", "level": level_name}

    if not all(math.isfinite(float(v)) for v in (qx, qy, qz)):
        return {"error": "Non-finite query position", "level": level_name}
    hdr, err = _parse_ai_header(data)
    if err:
        return {"error": err, "level": level_name}
    vertex_count = hdr["vertex_count"]
    cell_size = hdr["cell_size"]; factor_y = hdr["factor_y"]
    min_x, min_y, min_z = hdr["min_x"], hdr["min_y"], hdr["min_z"]
    rec_size = hdr["rec_size"]; row_length = hdr["row_length"]
    # Exactly vertex_count records: the native scan must not be able
    # to walk past this buffer.
    nodes_bytes = data[56:56 + vertex_count * rec_size]

    if FAST_CFORM_LIB is not None and hasattr(FAST_CFORM_LIB, "find_nearest_ai_node"):
        out_pos = (ctypes.c_float * 3)()
        out_dist = ctypes.c_float()
        best_id = int(
            FAST_CFORM_LIB.find_nearest_ai_node(
                nodes_bytes,
                vertex_count,
                rec_size,
                row_length,
                cell_size,
                factor_y,
                min_x,
                min_y,
                min_z,
                float(qx),
                float(qy),
                float(qz),
                out_pos,
                ctypes.byref(out_dist),
            )
        )
        if best_id < 0 or best_id >= vertex_count or not math.isfinite(float(out_dist.value)):
            return {"error": "Native AI node search returned implausible result", "level": level_name}
        return {
            "level_vertex_id": best_id,
            "distance": round(float(out_dist.value), 4),
            "node_pos": [round(float(out_pos[0]), 4), round(float(out_pos[1]), 4), round(float(out_pos[2]), 4)],
            "level": level_name,
            **lookup_exact_game_vertex_id(level_name, qx, qy, qz),
        }

    # Python fallback scan (no native lib).  Paket AB: rec_size 25
    # (level.ai v13) packs xz as u32 at +19 and y as u16 at +23 --
    # the old 5-byte read truncated xz to 3 bytes and read y one
    # byte early, so the fallback returned wrong nodes for v13.
    # Same layout as load_ai_point_cloud / the C scanner.
    pxz_off = 19 if rec_size == 25 else (rec_size - 5)
    inv_65535 = factor_y / 65535.0
    best_id = -1
    best_d2 = 1e30
    best_pos = [0.0, 0.0, 0.0]

    for i in range(vertex_count):
        off = i * rec_size + pxz_off
        if rec_size == 25:
            if off + 6 > len(nodes_bytes):
                break
            packed_xz = struct.unpack_from("<I", nodes_bytes, off)[0]
            packed_y = struct.unpack_from("<H", nodes_bytes, off + 4)[0]
        else:
            if off + 5 > len(nodes_bytes):
                break
            b0, b1, b2, b3, b4 = nodes_bytes[off : off + 5]
            packed_xz = b0 | (b1 << 8) | (b2 << 16)
            packed_y = b3 | (b4 << 8)
        row = packed_xz // row_length
        col = packed_xz % row_length
        nx = min_x + row * cell_size
        nz = min_z + col * cell_size
        dx = nx - qx
        dz = nz - qz
        d2_xz = dx * dx + dz * dz
        if d2_xz >= best_d2:
            continue
        ny = min_y + packed_y * inv_65535
        dy = ny - qy
        d2 = d2_xz + dy * dy
        if d2 < best_d2:
            best_d2 = d2
            best_id = i
            best_pos = [round(nx, 4), round(ny, 4), round(nz, 4)]

    if best_id < 0:
        # Never invent node 0: no record could be read.
        return {"error": "No readable AI node in level.ai",
                "level": level_name}
    return {
        "level_vertex_id": best_id,
        "distance": round(best_d2 ** 0.5, 4),
        "node_pos": best_pos,
        "level": level_name,
        # Paket AB: same shape as the native path -- the fallback
        # used to omit the GVID, so placement rebinds on machines
        # without the native lib silently kept a stale gvid.
        **lookup_exact_game_vertex_id(level_name, qx, qy, qz),
    }


def invalidate_ai_graph_caches() -> None:
    global _GAME_GRAPH_GVID_CACHE, _GAME_GRAPH_GVID_STATUS
    with _AI_CACHE_LOCK:
        MEM_AI_RAW_CACHE.clear()
    with _GVID_LOCK:
        _GAME_GRAPH_GVID_CACHE = None
        _GAME_GRAPH_GVID_STATUS = "not_loaded"


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("ai_graph", invalidate_ai_graph_caches)
