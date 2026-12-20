"""Native fast_cform library loading and level.cform payload building.

Extracted verbatim from server.py (Phase 1 backend split); server.py
re-exports these names.  ``FAST_CFORM_LIB`` is None when the native
library is missing/unloadable, exactly as before.
"""
from __future__ import annotations

import ctypes
from collections import OrderedDict
import logging
import math
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_context import ROOT, resolve_level_dir  # noqa: E402
from texture_pipeline import load_level_terrain_dds  # noqa: E402

logger = logging.getLogger(__name__)

# Caps for untrusted level.cform data (Python side; the C helper's
# own NULL/NaN handling is out of scope here -- see audit report).
MAX_CFORM_FILE_BYTES = 512 * 1024 * 1024
MAX_CFORM_VERTICES = 4_000_000
MAX_CFORM_FACES = 8_000_000

# Paket D: the CFORM payload (111 MB for promzona, >1 s to build)
# was rebuilt on every request.  Cache it LRU under a byte budget,
# keyed by file identity so a changed level.cform never serves
# stale data; settings/hot-reload invalidation clears it too.
MEM_CFORM_CACHE = OrderedDict()
MAX_CFORM_CACHE_BYTES = 256 * 1024 * 1024


def cform_cache_get(key) -> bytes | None:
    payload = MEM_CFORM_CACHE.get(key)
    if payload is not None:
        MEM_CFORM_CACHE.move_to_end(key)
    return payload


def cform_cache_put(key, payload: bytes,
                    budget: int = MAX_CFORM_CACHE_BYTES) -> bool:
    if len(payload) > budget:
        MEM_CFORM_CACHE.pop(key, None)
        return False
    MEM_CFORM_CACHE[key] = payload
    MEM_CFORM_CACHE.move_to_end(key)
    total = sum(len(p) for p in MEM_CFORM_CACHE.values())
    while total > budget and len(MEM_CFORM_CACHE) > 1:
        _, evicted = MEM_CFORM_CACHE.popitem(last=False)
        total -= len(evicted)
    return True


def invalidate_cform_cache() -> None:
    MEM_CFORM_CACHE.clear()


class _GeomDrawSpec(ctypes.Structure):
    """Draw spec shared with level_geometry / extract_level_geom_draws.

    Defined unconditionally at module level: previously it only
    existed when the native lib loaded, so level_geometry died with
    a swallowed NameError whenever the lib was present but this
    module's load path differed.
    """

    _fields_ = [
        ("vb_id", ctypes.c_uint32),
        ("vb_off", ctypes.c_uint32),
        ("vb_cnt", ctypes.c_uint32),
        ("ib_id", ctypes.c_uint32),
        ("ib_off", ctypes.c_uint32),
        ("ib_cnt", ctypes.c_uint32),
        ("tile_idx", ctypes.c_uint32),
        ("has_xform", ctypes.c_uint32),
        ("xform", ctypes.c_float * 16),
    ]


FAST_CFORM_LIB = None
_CFORM_NAME = "fast_cform.dll" if os.name == "nt" else "libfast_cform.so"
FAST_CFORM_SO = (ROOT / "backend" / _CFORM_NAME) if (ROOT / "backend" / _CFORM_NAME).is_file() else (Path(__file__).resolve().parent / _CFORM_NAME)
if FAST_CFORM_SO.is_file():
    try:
        FAST_CFORM_LIB = ctypes.CDLL(str(FAST_CFORM_SO))
        FAST_CFORM_LIB.build_cform_multilayer.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.build_cform_multilayer.restype = ctypes.c_uint32
        FAST_CFORM_LIB.find_nearest_ai_node.argtypes = [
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
        FAST_CFORM_LIB.find_nearest_ai_node.restype = ctypes.c_uint32

        FAST_CFORM_LIB.extract_level_geom_draws.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_void_p,
            ctypes.POINTER(_GeomDrawSpec),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.extract_level_geom_draws.restype = ctypes.c_uint32
    except Exception:
        logger.warning("Could not load %s", _CFORM_NAME, exc_info=True)
        FAST_CFORM_LIB = None


def load_cform_binary_payload(level_name: str) -> bytes | None:
    cform_path = resolve_level_dir(level_name) / "level.cform"
    if not cform_path.is_file() or FAST_CFORM_LIB is None:
        return None
    try:
        stat = cform_path.stat()
        if stat.st_size > MAX_CFORM_FILE_BYTES:
            logger.warning("level.cform too large, refusing: %s", cform_path)
            return None
    except OSError:
        return None
    cache_key = (level_name, str(cform_path), stat.st_mtime_ns, stat.st_size)
    cached = cform_cache_get(cache_key)
    if cached is not None:
        return cached
    raw_cform = cform_path.read_bytes()
    if len(raw_cform) > MAX_CFORM_FILE_BYTES:
        return None
    if len(raw_cform) < 36:
        return None
    version, vertcount, facecount = struct.unpack_from("<III", raw_cform, 0)
    min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from("<ffffff", raw_cform, 12)
    bbox = (min_x, min_y, min_z, max_x, max_y, max_z)
    if (
        vertcount == 0 or facecount == 0
        or vertcount > MAX_CFORM_VERTICES
        or facecount > MAX_CFORM_FACES
        or not all(math.isfinite(v) for v in bbox)
        or max_x < min_x or max_y < min_y or max_z < min_z
    ):
        logger.warning(
            "Rejecting malformed level.cform: verts=%r faces=%r bbox=%r",
            vertcount, facecount, bbox,
        )
        return None

    verts_bytes_len = vertcount * 12
    faces_bytes_len = facecount * 16
    if 36 + verts_bytes_len + faces_bytes_len > len(raw_cform):
        return None

    in_verts = (ctypes.c_float * (vertcount * 3)).from_buffer_copy(raw_cform, 36)
    in_faces = (ctypes.c_uint8 * faces_bytes_len).from_buffer_copy(raw_cform, 36 + verts_bytes_len)

    out_verts = (ctypes.c_float * (vertcount * 3))()
    out_colors = (ctypes.c_float * (vertcount * 3))()
    out_indices = (ctypes.c_uint32 * (facecount * 3))()
    out_tri_mats = (ctypes.c_uint16 * facecount)()
    out_tri_sectors = (ctypes.c_uint16 * facecount)()
    out_cat_counts = (ctypes.c_uint32 * 6)()

    dds_info = load_level_terrain_dds(level_name)
    if dds_info:
        dds_bytes, dds_w, dds_h, dds_fourcc = dds_info
        dds_buf = (ctypes.c_uint8 * len(dds_bytes)).from_buffer_copy(dds_bytes)
        dds_len = len(dds_bytes)
    else:
        dds_buf = None
        dds_len = dds_w = dds_h = dds_fourcc = 0

    rc = FAST_CFORM_LIB.build_cform_multilayer(
        in_verts,
        vertcount,
        in_faces,
        facecount,
        dds_buf,
        dds_len,
        dds_w,
        dds_h,
        dds_fourcc,
        min_x, min_y, min_z,
        max_x, max_y, max_z,
        out_verts,
        out_colors,
        out_indices,
        out_tri_mats,
        out_tri_sectors,
        out_cat_counts,
    )

    if rc > facecount:
        logger.warning("build_cform_multilayer rc=%d > facecount=%d, discarding", rc, facecount)
        return None
    if any(out_cat_counts[i] > rc for i in range(6)):
        logger.warning("build_cform_multilayer category counts exceed rc=%d, discarding", rc)
        return None

    out_hdr = struct.pack(
        "<IIIffffffIIIIII",
        0x4D524643,
        vertcount,
        rc,
        *bbox,
        out_cat_counts[0],
        out_cat_counts[1],
        out_cat_counts[2],
        out_cat_counts[3],
        out_cat_counts[4],
        out_cat_counts[5],
    )
    payload = (
        out_hdr
        + bytes(out_verts)
        + bytes(out_colors)
        + bytes(out_indices)[: rc * 12]
        + bytes(out_tri_mats)[: rc * 2]
        + bytes(out_tri_sectors)[: rc * 2]
    )
    cform_cache_put(cache_key, payload)
    return payload


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("cform", invalidate_cform_cache)
