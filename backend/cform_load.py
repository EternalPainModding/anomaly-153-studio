"""level.cform validation, native payload build and LRU caching.

Reads a level's raw level.cform, validates its header/counts/bbox,
builds the packed CFR payload with the native library (terrain DDS
attached) and stores it in the byte-budgeted LRU.  Returns None for
missing/malformed/too-large inputs or when the native library is
absent, exactly as the previous monolithic loader did.
"""
from __future__ import annotations

import ctypes
import logging
import math
import struct

from cform_encode import encode_cform_payload
from cform_native import FAST_CFORM_LIB
from cform_wire import (
    MAX_CFORM_FACES,
    MAX_CFORM_FILE_BYTES,
    MAX_CFORM_VERTICES,
)
from cform_cache import cform_cache_get, cform_cache_put
from studio_context import resolve_level_dir
from texture_pipeline import load_level_terrain_dds

logger = logging.getLogger(__name__)


def load_cform_binary_payload(level_name: str, *,
                              fast_cform_lib=None,
                              resolver=None,
                              cache_get=None,
                              cache_put=None,
                              encode_payload=None) -> bytes | None:
    if fast_cform_lib is None:
        fast_cform_lib = FAST_CFORM_LIB
    if resolver is None:
        resolver = resolve_level_dir
    if cache_get is None:
        cache_get = cform_cache_get
    if cache_put is None:
        cache_put = cform_cache_put
    if encode_payload is None:
        encode_payload = encode_cform_payload

    cform_path = resolver(level_name) / "level.cform"
    if not cform_path.is_file() or fast_cform_lib is None:
        return None
    try:
        stat = cform_path.stat()
        if stat.st_size > MAX_CFORM_FILE_BYTES:
            logger.warning("level.cform too large, refusing: %s", cform_path)
            return None
    except OSError:
        return None
    cache_key = (level_name, str(cform_path), stat.st_mtime_ns, stat.st_size)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached
    raw_cform = cform_path.read_bytes()
    if len(raw_cform) > MAX_CFORM_FILE_BYTES:
        return None
    if len(raw_cform) < 36:
        return None
    version, vertcount, facecount = struct.unpack_from("<III", raw_cform, 0)
    min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from(
        "<ffffff", raw_cform, 12)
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

    in_verts = (ctypes.c_float * (vertcount * 3)).from_buffer_copy(
        raw_cform, 36)
    in_faces = (ctypes.c_uint8 * faces_bytes_len).from_buffer_copy(
        raw_cform, 36 + verts_bytes_len)

    out_verts = (ctypes.c_float * (vertcount * 3))()
    out_colors = (ctypes.c_float * (vertcount * 3))()
    out_indices = (ctypes.c_uint32 * (facecount * 3))()
    out_tri_mats = (ctypes.c_uint16 * facecount)()
    out_tri_sectors = (ctypes.c_uint16 * facecount)()
    out_cat_counts = (ctypes.c_uint32 * 6)()

    dds_info = load_level_terrain_dds(level_name)
    if dds_info:
        dds_bytes, dds_w, dds_h, dds_fourcc = dds_info
        dds_buf = (ctypes.c_uint8 * len(dds_bytes)).from_buffer_copy(
            dds_bytes)
        dds_len = len(dds_bytes)
    else:
        dds_buf = None
        dds_len = dds_w = dds_h = dds_fourcc = 0

    rc = fast_cform_lib.build_cform_multilayer(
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
        logger.warning(
            "build_cform_multilayer rc=%d > facecount=%d, discarding",
            rc, facecount,
        )
        return None
    if any(out_cat_counts[i] > rc for i in range(6)):
        logger.warning(
            "build_cform_multilayer category counts exceed rc=%d, "
            "discarding", rc,
        )
        return None

    payload = encode_payload(
        vertcount, rc, bbox,
        [out_cat_counts[i] for i in range(6)],
        out_verts, out_colors, out_indices, out_tri_mats, out_tri_sectors,
    )
    cache_put(cache_key, payload)
    return payload