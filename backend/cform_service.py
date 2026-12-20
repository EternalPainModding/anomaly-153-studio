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

# Paket F payload packing: optional new symbols in fast_cform.  An
# older .dll/.so without them still loads and serves the legacy
# GEO2/CFRM payloads; the frontend decodes both generations, so the
# wire format can evolve without breaking existing installs.
PACKERS_AVAILABLE = False
if FAST_CFORM_LIB is not None:
    try:
        for _name, _out in (
            ("pack_f32_s8", ctypes.c_int8),
            ("pack_f32_u8", ctypes.c_uint8),
            ("pack_f32_s16", ctypes.c_int16),
        ):
            _fn = getattr(FAST_CFORM_LIB, _name)
            _fn.argtypes = [
                ctypes.POINTER(ctypes.c_float),
                ctypes.c_uint32,
                ctypes.c_float,
                ctypes.POINTER(_out),
            ]
            _fn.restype = ctypes.c_uint32
        FAST_CFORM_LIB.pack_indices_local_u16.argtypes = [
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint16),
        ]
        FAST_CFORM_LIB.pack_indices_local_u16.restype = ctypes.c_uint32
        PACKERS_AVAILABLE = True
    except AttributeError:
        logger.info(
            "%s has no Paket-F packers; serving legacy GEO2/CFRM payloads",
            _CFORM_NAME,
        )

# Wire-format magics (little-endian FourCCs).  GEO2/CFRM are the
# legacy all-float layouts; GEO3/CFR2 are the packed Paket-F layouts
# documented in docs/AUDIT.md (Paket F) and frontend/payload_decode.js.
GEOM_MAGIC_V2 = 0x324F4547  # "GEO2"
GEOM_MAGIC_V3 = 0x334F4547  # "GEO3"
GEOM_FLAG_U16_LOCAL_INDICES = 1
CFORM_MAGIC_V1 = 0x4D524643  # "CFRM"
CFORM_MAGIC_V2 = 0x32524643  # "CFR2"
# GEO3 UVs are int16 at this scale: source UVs are SHORT2/1024 (trees
# /2048) in [-32, 33], so scale 512 covers [-64, 64] with a worst-case
# decode error of 1/1024 (0.125 px in a 128px atlas tile).
GEOM_UV_SCALE = 512.0


def pack_floats(kind: str, float_array, count: int, scale: float):
    """Quantise *count* floats from a ctypes c_float array.

    kind is "s8" (normals, scale 127), "u8" (colours scale 255,
    tile coords scale 1) or "s16" (UVs, scale GEOM_UV_SCALE).
    Returns (bytes, clamped_count) or None when the native packers
    are unavailable / reject the input -- callers then fall back to
    the legacy payload instead of serving corrupt data."""
    if not PACKERS_AVAILABLE or count < 0:
        return None
    out_type = {"s8": ctypes.c_int8, "u8": ctypes.c_uint8,
                "s16": ctypes.c_int16}.get(kind)
    if out_type is None:
        return None
    out = (out_type * count)()
    clamped = getattr(FAST_CFORM_LIB, f"pack_f32_{kind}")(
        float_array, count, scale, out)
    if clamped == 0xFFFFFFFF:
        return None
    return bytes(out), clamped


def pack_indices_local_u16(index_array, total: int,
                           draw_bases, draw_vcounts):
    """Global uint32 indices -> per-draw local uint16 bytes, or None
    when any draw owns >65536 vertices / an index is out of range."""
    if not PACKERS_AVAILABLE or not draw_bases:
        return None
    if any(c > 65536 for c in draw_vcounts):
        return None
    bases = (ctypes.c_uint32 * len(draw_bases))(*draw_bases)
    vcounts = (ctypes.c_uint32 * len(draw_vcounts))(*draw_vcounts)
    out = (ctypes.c_uint16 * total)()
    rc = FAST_CFORM_LIB.pack_indices_local_u16(
        index_array, total, bases, vcounts, len(draw_bases), out)
    if rc != 0:
        return None
    return bytes(out)


def encode_cform_payload(vertcount, facecount, bbox, cat_counts,
                         verts, colors, indices, tri_mats, tri_sectors):
    """Serialise a CFORM payload (Paket F).

    CFR2 (packed, when the native packers are available): 60-byte
    header (magic, verts, faces, bbox 6f, category counts 6I),
    positions float32x3, colours uint8x3 (normalised; measured
    Promzone range 0.10-0.94, decode error <= 1/510), zero padding
    to a 4-byte boundary, indices uint32x3, tri materials uint16,
    tri sectors uint16.  Positions/indices stay full width: picking
    and terrain snap read them, and 2.1M verts cannot use uint16.

    CFRM (legacy fallback): same header, colours float32x3, no
    padding.  The frontend decodes both by magic."""
    header = struct.pack(
        "<IIIffffffIIIIII",
        CFORM_MAGIC_V2 if PACKERS_AVAILABLE else CFORM_MAGIC_V1,
        vertcount, facecount, *bbox, *cat_counts,
    )
    packed_colors = pack_floats("u8", colors, vertcount * 3, 255.0)
    if packed_colors is None:
        # Legacy layout; rebuild the header with the legacy magic in
        # case packing failed despite the symbols being present.
        header = struct.pack(
            "<IIIffffffIIIIII", CFORM_MAGIC_V1,
            vertcount, facecount, *bbox, *cat_counts,
        )
        return (
            header
            + bytes(verts)[: vertcount * 12]
            + bytes(colors)[: vertcount * 12]
            + bytes(indices)[: facecount * 12]
            + bytes(tri_mats)[: facecount * 2]
            + bytes(tri_sectors)[: facecount * 2]
        )
    color_bytes, clamped = packed_colors
    if clamped:
        logger.warning(
            "CFORM colours clamped for %d of %d values (outside 0..1)",
            clamped, vertcount * 3,
        )
    pad = (4 - ((60 + vertcount * 15) & 3)) & 3
    return (
        header
        + bytes(verts)[: vertcount * 12]
        + color_bytes
        + b"\x00" * pad
        + bytes(indices)[: facecount * 12]
        + bytes(tri_mats)[: facecount * 2]
        + bytes(tri_sectors)[: facecount * 2]
    )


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

    payload = encode_cform_payload(
        vertcount, rc, bbox,
        [out_cat_counts[i] for i in range(6)],
        out_verts, out_colors, out_indices, out_tri_mats, out_tri_sectors,
    )
    cform_cache_put(cache_key, payload)
    return payload


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("cform", invalidate_cform_cache)
