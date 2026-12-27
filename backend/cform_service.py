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
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_context import ROOT, resolve_level_dir  # noqa: E402
from texture_pipeline import load_level_terrain_dds  # noqa: E402

logger = logging.getLogger(__name__)

# Caps for untrusted level.cform data (Python side; the C helper's
# own NULL/NaN handling is out of scope here -- see audit report).
# Vanilla Anomaly 1.5.3 large outdoor levels (jupiter, k00_marsh, zaton)
# exceed the old 4M/8M caps (~5M verts / ~8.8M faces); keep a hard bound
# well above real maps but below runaway allocation.
MAX_CFORM_FILE_BYTES = 768 * 1024 * 1024
MAX_CFORM_VERTICES = 12_000_000
MAX_CFORM_FACES = 24_000_000

# Paket D: the CFORM payload (111 MB for promzona, >1 s to build)
# was rebuilt on every request.  Cache it LRU under a byte budget,
# keyed by file identity so a changed level.cform never serves
# stale data; settings/hot-reload invalidation clears it too.
MEM_CFORM_CACHE = OrderedDict()
MAX_CFORM_CACHE_BYTES = 384 * 1024 * 1024
# Request handlers and bundled geometry/atlas workers run in parallel
# threads; an OrderedDict LRU get+move_to_end or a sum() over values
# while another thread inserts/evicts raises KeyError / "dictionary
# changed size during iteration".  Serialize all cache mutations.
_CFORM_CACHE_LOCK = threading.RLock()


def cform_cache_get(key) -> bytes | None:
    with _CFORM_CACHE_LOCK:
        payload = MEM_CFORM_CACHE.get(key)
        if payload is not None:
            MEM_CFORM_CACHE.move_to_end(key)
        return payload


def cform_cache_put(key, payload: bytes,
                    budget: int = MAX_CFORM_CACHE_BYTES) -> bool:
    with _CFORM_CACHE_LOCK:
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
    with _CFORM_CACHE_LOCK:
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

# Paket O position block packer: a separate optional symbol, so a
# library with the Paket-F packers but without this one still serves
# GEO3/CFR2 (positions float32) instead of dropping to GEO2/CFRM.
POS_PACKER_AVAILABLE = False
if FAST_CFORM_LIB is not None:
    try:
        FAST_CFORM_LIB.pack_positions_u16_blocks.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.pack_positions_u16_blocks.restype = ctypes.c_uint32
        POS_PACKER_AVAILABLE = True
    except AttributeError:
        logger.info(
            "%s has no Paket-O position packer; serving GEO3/CFR2 "
            "payloads with float32 positions",
            _CFORM_NAME,
        )

# Paket P index varint packer: again a separate optional symbol, so
# a library with the Paket-F/O packers but without this one still
# serves CFR3 (raw uint32 indices) / GEO4 (local uint16 indices)
# instead of dropping a generation.  Paket Q reuses the same symbol
# for GEO5 geometry indices (categories = draws), so no new native
# symbol -- and no new Windows-DLL requirement -- is added.
VARINT_PACKER_AVAILABLE = False
if FAST_CFORM_LIB is not None:
    try:
        FAST_CFORM_LIB.pack_indices_delta_varint.argtypes = [
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.pack_indices_delta_varint.restype = ctypes.c_uint32
        VARINT_PACKER_AVAILABLE = True
    except AttributeError:
        logger.info(
            "%s has no Paket-P index varint packer; serving CFR3/GEO4 "
            "payloads with raw/local indices",
            _CFORM_NAME,
        )

# Wire-format magics (little-endian FourCCs).  GEO2/CFRM are the
# legacy all-float layouts; GEO3/CFR2 are the packed Paket-F layouts,
# GEO4/CFR3 add Paket-O block-quantised positions, CFR4 adds
# Paket-P delta/varint indices and GEO5 (Paket Q) drops the per-vertex
# aTile section (rebuilt from groupsMeta) and delta/varint-codes the
# geometry indices per draw; all are documented in docs/AUDIT.md and
# frontend/payload_decode.js.
GEOM_MAGIC_V2 = 0x324F4547  # "GEO2"
GEOM_MAGIC_V3 = 0x334F4547  # "GEO3"
GEOM_MAGIC_V4 = 0x344F4547  # "GEO4"
GEOM_MAGIC_V5 = 0x354F4547  # "GEO5"
GEOM_FLAG_U16_LOCAL_INDICES = 1
GEOM_FLAG_POS_U16_BLOCKS = 2
GEOM_FLAG_VARINT_INDICES = 4
CFORM_MAGIC_V1 = 0x4D524643  # "CFRM"
CFORM_MAGIC_V2 = 0x32524643  # "CFR2"
CFORM_MAGIC_V3 = 0x33524643  # "CFR3"
CFORM_MAGIC_V4 = 0x34524643  # "CFR4"
# GEO3 UVs are int16 at this scale: source UVs are SHORT2/1024 (trees
# /2048) in [-32, 33], so scale 512 covers [-64, 64] with a worst-case
# decode error of 1/1024 (0.125 px in a 128px atlas tile).
GEOM_UV_SCALE = 512.0
# Paket O positions: uint16 per 64-vertex block against the block
# origin/scale (24-byte parameter table entry per block).  A block
# whose quantisation step would exceed POS_MAX_STEP_M, or that
# contains a non-finite coordinate, is stored raw float32, so the
# decode error is <= POS_MAX_STEP_M / 2 = 1 mm per axis for every
# vertex (measured on all five New-Levels levels; a whole-level
# uint16 grid would step ~1.8 cm instead).  Picking, terrain snap
# and placement read the dequantised float32 positions, so their
# surfaces move by at most that 1 mm.
POS_BLOCK_VERTS = 64
POS_MAX_STEP_M = 0.002


def _buffer_len(array) -> int | None:
    """Element count of a ctypes array, or None if unknowable.

    Paket U: the native packers trust the count they are given; a
    count beyond the actual buffer is an out-of-bounds read in C
    (reproduced as a segfault from a test fixture that claimed
    70,000 vertices over a 7-vertex buffer).  Every wrapper below
    therefore refuses counts the buffer cannot back."""
    try:
        return len(array)
    except TypeError:
        return None


def _count_backed(array, count: int) -> bool:
    n = _buffer_len(array)
    return n is not None and 0 <= count <= n


def pack_floats(kind: str, float_array, count: int, scale: float):
    """Quantise *count* floats from a ctypes c_float array.

    kind is "s8" (normals, scale 127), "u8" (colours scale 255,
    tile coords scale 1) or "s16" (UVs, scale GEOM_UV_SCALE).
    Returns (bytes, clamped_count) or None when the native packers
    are unavailable / reject the input -- callers then fall back to
    the legacy payload instead of serving corrupt data."""
    if not PACKERS_AVAILABLE or not _count_backed(float_array, count):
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
    if not PACKERS_AVAILABLE or not draw_bases \
            or not _count_backed(index_array, total):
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


def pack_positions_blocks(pos_array, vert_count: int):
    """Positions -> (params_bytes, data_bytes, raw_blocks) or None.

    GEO4/CFR3 position section (Paket O): a parameter table with
    one float32x6 entry (origin xyz, scale xyz) per POS_BLOCK_VERTS
    vertices, then the block data in order -- uint16x3 per vertex
    for quantised blocks, float32x3 for raw blocks (scale -1,-1,-1:
    step would exceed POS_MAX_STEP_M or a coordinate is non-finite).
    Returns None when the native packer is unavailable or rejects
    the input; callers then serve the GEO3/CFR2 float32 layout."""
    if not POS_PACKER_AVAILABLE or vert_count <= 0 \
            or not _count_backed(pos_array, vert_count * 3):
        return None
    blocks = (vert_count + POS_BLOCK_VERTS - 1) // POS_BLOCK_VERTS
    params = (ctypes.c_float * (blocks * 6))()
    capacity = vert_count * 12
    data = (ctypes.c_uint8 * capacity)()
    out_len = ctypes.c_uint32()
    raw_blocks = ctypes.c_uint32()
    rc = FAST_CFORM_LIB.pack_positions_u16_blocks(
        pos_array, vert_count, POS_BLOCK_VERTS, POS_MAX_STEP_M,
        params, data, capacity,
        ctypes.byref(out_len), ctypes.byref(raw_blocks))
    if rc != 0 or out_len.value > capacity:
        return None
    return bytes(params), bytes(data)[: out_len.value], raw_blocks.value


def pack_indices_varint(index_array, facecount: int, cat_counts,
                        vertcount: int):
    """Triangle indices -> Paket-P delta/varint bytes, or None.

    Per category (predictor reset at each boundary):
    d0 = i0 - prev_i0, d1 = i1 - i0, d2 = i2 - i0, each zigzag +
    unsigned LEB128.  Lossless; measured Promzone CFORM 44.8 MB raw
    -> ~13.5 MB (categories = the 6 CFORM categories) and geometry
    29.3 MB local uint16 -> ~16.9 MB (Paket Q, categories = draws).
    Returns None when the native packer is unavailable or rejects
    the input (category sum != faces, an index >= vertcount,
    capacity) -- callers then serve CFR3/GEO4 indices."""
    if not VARINT_PACKER_AVAILABLE or facecount <= 0 or vertcount <= 0 \
            or not _count_backed(index_array, facecount * 3):
        return None
    if not cat_counts or sum(cat_counts) != facecount:
        return None
    if any(c < 0 for c in cat_counts):
        return None
    cats = (ctypes.c_uint32 * len(cat_counts))(*cat_counts)
    # |delta| < vertcount <= MAX_CFORM_VERTICES, so the zigzag value
    # is < 2^23 and 4 varint bytes per index always suffice.
    capacity = facecount * 12
    data = (ctypes.c_uint8 * capacity)()
    out_len = ctypes.c_uint32()
    rc = FAST_CFORM_LIB.pack_indices_delta_varint(
        index_array, facecount, cats, len(cat_counts), vertcount,
        data, capacity, ctypes.byref(out_len))
    if rc != 0 or out_len.value > capacity:
        return None
    return bytes(data)[: out_len.value]


def encode_cform_payload(vertcount, facecount, bbox, cat_counts,
                         verts, colors, indices, tri_mats, tri_sectors):
    """Serialise a CFORM payload (Paket F + O + P).

    CFR4 (current, all packer generations available): 60-byte
    header (magic, verts, faces, bbox 6f, category counts 6I),
    position parameter table + block data (Paket O: uint16x3 per
    64-vertex block, raw float32 blocks where the step would exceed
    2 mm; decode error <= 1 mm per axis), colours uint8x3
    (normalised; measured Promzone range 0.10-0.94, decode error
    <= 1/510), zero padding to a 4-byte boundary, uint32 varint
    section length, delta/varint indices (Paket P: per-triangle
    zigzag LEB128 deltas, predictor reset per category; lossless,
    Promzone 44.8 -> ~13.5 MB, payload 80.9 -> ~49.7 MB), zero
    padding to a 2-byte boundary, tri materials uint16, tri
    sectors uint16.

    CFR3 (no varint packer, or it rejected the indices): as CFR4
    but indices uint32x3 with no length prefix/padding.
    CFR2 (Paket-F packers only): positions float32x3, rest as CFR3.
    CFRM (legacy fallback): same header, colours float32x3, no
    padding.  The frontend decodes all four by magic."""
    # Paket U: counts must be backed by the buffers (see
    # _count_backed); otherwise even the legacy fallback would emit
    # a header promising more data than the payload holds.
    for label, array, needed in (
            ("verts", verts, vertcount * 3),
            ("colors", colors, vertcount * 3),
            ("indices", indices, facecount * 3),
            ("tri_mats", tri_mats, facecount),
            ("tri_sectors", tri_sectors, facecount)):
        if vertcount < 0 or facecount < 0 or not _count_backed(array, needed):
            raise ValueError(
                f"encode_cform_payload: {label} buffer does not back "
                f"vertcount={vertcount} facecount={facecount}")
    packed_colors = pack_floats("u8", colors, vertcount * 3, 255.0)
    if packed_colors is None:
        # Legacy layout (also when packing failed despite the
        # symbols being present).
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
    packed_pos = pack_positions_blocks(verts, vertcount)
    if packed_pos is not None:
        magic = CFORM_MAGIC_V3
        pos_section = packed_pos[0] + packed_pos[1]
    else:
        magic = CFORM_MAGIC_V2
        pos_section = bytes(verts)[: vertcount * 12]
    pad = (4 - ((60 + len(pos_section) + vertcount * 3) & 3)) & 3
    # CFR4 only on top of CFR3 positions: a library generation with
    # the varint packer but without the position packer does not
    # exist (symbols were added F -> O -> P), and keeping one index
    # layout per magic keeps the decoder's generation table simple.
    varint_bytes = None
    if packed_pos is not None:
        varint_bytes = pack_indices_varint(
            indices, facecount, cat_counts, vertcount)
        if varint_bytes is None and VARINT_PACKER_AVAILABLE:
            logger.warning(
                "CFORM index varint packing rejected (faces=%d "
                "verts=%d cats=%r); serving CFR3 raw indices",
                facecount, vertcount, list(cat_counts),
            )
    if varint_bytes is not None:
        magic = CFORM_MAGIC_V4
        index_section = (
            struct.pack("<I", len(varint_bytes))
            + varint_bytes
            + b"\x00" * (len(varint_bytes) & 1)
        )
    else:
        index_section = bytes(indices)[: facecount * 12]
    header = struct.pack(
        "<IIIffffffIIIIII", magic,
        vertcount, facecount, *bbox, *cat_counts,
    )
    return (
        header
        + pos_section
        + color_bytes
        + b"\x00" * pad
        + index_section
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


def _triangle_height_at_xz(ax, az, ay, bx, bz, by, cx, cz, cy, x, z):
    """Barycentric height of (x, z) inside triangle (A,B,C) in the XZ
    plane, or None when the point is outside / triangle is degenerate.

    Solves P = u*A + v*B + w*C (u+v+w=1) via edge cross products in
    the XZ plane; returns the interpolated y only when u,v,w >= 0."""
    d1x = bx - ax
    d1z = bz - az
    d2x = cx - ax
    d2z = cz - az
    denom = d1x * d2z - d1z * d2x  # 2 * signed area; 0 == degenerate
    if denom == 0.0:
        return None
    px = x - ax
    pz = z - az
    v = (px * d2z - pz * d2x) / denom
    w = (d1x * pz - d1z * px) / denom
    u = 1.0 - v - w
    if u < 0.0 or v < 0.0 or w < 0.0:
        return None
    return u * ay + v * by + w * cy


def ground_height_at(level_name: str, x: float, z: float) -> float | None:
    """Return the terrain height (y) at (x, z) from level.cform, or None.

    Parses the raw level.cform (36-byte header: version, vertcount,
    facecount, bbox 6f; then vertcount*12 B vertices float32x3; then
    facecount*16 B faces = 3 uint32 indices + 1 uint32 material) and
    returns the highest covering triangle's interpolated y at (x, z) --
    the surface an object should rest on.  Honestly returns None when
    the level/cform is missing, malformed, out of the level bbox, or no
    triangle covers (x, z).  Never raises for untrusted input."""
    cform_path = resolve_level_dir(level_name) / "level.cform"
    if not cform_path.is_file():
        return None
    try:
        raw = cform_path.read_bytes()
    except OSError:
        return None
    if len(raw) < 36:
        return None
    try:
        _version, vertcount, facecount = struct.unpack_from("<III", raw, 0)
        min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from(
            "<ffffff", raw, 12)
    except struct.error:
        return None
    if (vertcount == 0 or facecount == 0
            or vertcount > MAX_CFORM_VERTICES
            or facecount > MAX_CFORM_FACES
            or not all(math.isfinite(v) for v in
                       (min_x, min_y, min_z, max_x, max_y, max_z))):
        return None
    verts_len = vertcount * 12
    faces_len = facecount * 16
    if 36 + verts_len + faces_len > len(raw):
        return None
    # Cheap bbox reject in XZ before the per-triangle walk.
    if not (min_x <= x <= max_x and min_z <= z <= max_z):
        return None
    try:
        verts = struct.unpack_from(f"<{vertcount * 3}f", raw, 36)
    except struct.error:
        return None
    best: float | None = None
    for f in range(facecount):
        off = 36 + verts_len + f * 16
        try:
            i0, i1, i2, _mat = struct.unpack_from("<IIII", raw, off)
        except struct.error:
            continue
        if i0 >= vertcount or i1 >= vertcount or i2 >= vertcount:
            continue
        ax = verts[i0 * 3]
        ay = verts[i0 * 3 + 1]
        az = verts[i0 * 3 + 2]
        bx = verts[i1 * 3]
        by = verts[i1 * 3 + 1]
        bz = verts[i1 * 3 + 2]
        cx = verts[i2 * 3]
        cy = verts[i2 * 3 + 1]
        cz = verts[i2 * 3 + 2]
        y = _triangle_height_at_xz(ax, az, ay, bx, bz, by, cx, cz, cy,
                                   x, z)
        if y is None or not math.isfinite(y):
            continue
        if best is None or y > best:
            best = y
    return best


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("cform", invalidate_cform_cache)
