"""Paket F/O/P payload packers for cform.

Wraps the optional native packers (float quantisation, per-draw local
uint16 indices, block-quantised positions and delta/varint triangle
indices) with explicit buffer-bound and capability checks.  The
facade (``cform_service``) forwards the live capability flags and the
loaded library so ``mock.patch.object(cform_service, ...)`` keeps
working; callers that hold a specific library pass it in directly.

Paket U: every packer refuses a count the underlying buffer cannot
back -- a count beyond the actual buffer is an out-of-bounds read in
C (reproduced as a segfault from a fixture that claimed 70,000
vertices over a 7-vertex buffer).  On any refusal the caller serves
the legacy payload instead of corrupt data.
"""
from __future__ import annotations

import ctypes

from cform_native import (
    FAST_CFORM_LIB,
    PACKERS_AVAILABLE,
    POS_PACKER_AVAILABLE,
    VARINT_PACKER_AVAILABLE,
)
from cform_wire import POS_BLOCK_VERTS, POS_MAX_STEP_M


def _buffer_len(array) -> int | None:
    """Element count of a ctypes array, or None if unknowable."""
    try:
        return len(array)
    except TypeError:
        return None


def _count_backed(array, count: int) -> bool:
    n = _buffer_len(array)
    return n is not None and 0 <= count <= n


def pack_floats(kind: str, float_array, count: int, scale: float, *,
                fast_cform_lib=None, packers_available=None):
    """Quantise *count* floats from a ctypes c_float array.

    kind is "s8" (normals, scale 127), "u8" (colours scale 255,
    tile coords scale 1) or "s16" (UVs, scale GEOM_UV_SCALE).
    Returns (bytes, clamped_count) or None when the native packers
    are unavailable / reject the input -- callers then fall back to
    the legacy payload instead of serving corrupt data."""
    if packers_available is None:
        packers_available = PACKERS_AVAILABLE
    if fast_cform_lib is None:
        fast_cform_lib = FAST_CFORM_LIB
    if not packers_available or fast_cform_lib is None \
            or not _count_backed(float_array, count):
        return None
    out_type = {"s8": ctypes.c_int8, "u8": ctypes.c_uint8,
                "s16": ctypes.c_int16}.get(kind)
    if out_type is None:
        return None
    out = (out_type * count)()
    clamped = getattr(fast_cform_lib, f"pack_f32_{kind}")(
        float_array, count, scale, out)
    if clamped == 0xFFFFFFFF:
        return None
    return bytes(out), clamped


def pack_indices_local_u16(index_array, total: int,
                           draw_bases, draw_vcounts, *,
                           fast_cform_lib=None, packers_available=None):
    """Global uint32 indices -> per-draw local uint16 bytes, or None
    when any draw owns >65536 vertices / an index is out of range."""
    if packers_available is None:
        packers_available = PACKERS_AVAILABLE
    if fast_cform_lib is None:
        fast_cform_lib = FAST_CFORM_LIB
    if not packers_available or fast_cform_lib is None \
            or not draw_bases \
            or not _count_backed(index_array, total):
        return None
    if any(c > 65536 for c in draw_vcounts):
        return None
    bases = (ctypes.c_uint32 * len(draw_bases))(*draw_bases)
    vcounts = (ctypes.c_uint32 * len(draw_vcounts))(*draw_vcounts)
    out = (ctypes.c_uint16 * total)()
    rc = fast_cform_lib.pack_indices_local_u16(
        index_array, total, bases, vcounts, len(draw_bases), out)
    if rc != 0:
        return None
    return bytes(out)


def pack_positions_blocks(pos_array, vert_count: int, *,
                          fast_cform_lib=None, pos_packer_available=None):
    """Positions -> (params_bytes, data_bytes, raw_blocks) or None.

    GEO4/CFR3 position section (Paket O): a parameter table with
    one float32x6 entry (origin xyz, scale xyz) per POS_BLOCK_VERTS
    vertices, then the block data in order -- uint16x3 per vertex
    for quantised blocks, float32x3 for raw blocks (scale -1,-1,-1:
    step would exceed POS_MAX_STEP_M or a coordinate is non-finite).
    Returns None when the native packer is unavailable or rejects
    the input; callers then serve the GEO3/CFR2 float32 layout."""
    if pos_packer_available is None:
        pos_packer_available = POS_PACKER_AVAILABLE
    if fast_cform_lib is None:
        fast_cform_lib = FAST_CFORM_LIB
    if not pos_packer_available or fast_cform_lib is None \
            or vert_count <= 0 \
            or not _count_backed(pos_array, vert_count * 3):
        return None
    blocks = (vert_count + POS_BLOCK_VERTS - 1) // POS_BLOCK_VERTS
    params = (ctypes.c_float * (blocks * 6))()
    capacity = vert_count * 12
    data = (ctypes.c_uint8 * capacity)()
    out_len = ctypes.c_uint32()
    raw_blocks = ctypes.c_uint32()
    rc = fast_cform_lib.pack_positions_u16_blocks(
        pos_array, vert_count, POS_BLOCK_VERTS, POS_MAX_STEP_M,
        params, data, capacity,
        ctypes.byref(out_len), ctypes.byref(raw_blocks))
    if rc != 0 or out_len.value > capacity:
        return None
    return bytes(params), bytes(data)[: out_len.value], raw_blocks.value


def pack_indices_varint(index_array, facecount: int, cat_counts,
                        vertcount: int, *,
                        fast_cform_lib=None, varint_packer_available=None):
    """Triangle indices -> Paket-P delta/varint bytes, or None.

    Per category (predictor reset at each boundary):
    d0 = i0 - prev_i0, d1 = i1 - i0, d2 = i2 - i0, each zigzag +
    unsigned LEB128.  Lossless; measured Promzone CFORM 44.8 MB raw
    -> ~13.5 MB (categories = the 6 CFORM categories) and geometry
    29.3 MB local uint16 -> ~16.9 MB (Paket Q, categories = draws).
    Returns None when the native packer is unavailable or rejects
    the input (category sum != faces, an index >= vertcount,
    capacity) -- callers then serve CFR3/GEO4 indices."""
    if varint_packer_available is None:
        varint_packer_available = VARINT_PACKER_AVAILABLE
    if fast_cform_lib is None:
        fast_cform_lib = FAST_CFORM_LIB
    if not varint_packer_available or fast_cform_lib is None \
            or facecount <= 0 or vertcount <= 0 \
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
    rc = fast_cform_lib.pack_indices_delta_varint(
        index_array, facecount, cats, len(cat_counts), vertcount,
        data, capacity, ctypes.byref(out_len))
    if rc != 0 or out_len.value > capacity:
        return None
    return bytes(data)[: out_len.value]