"""backend/cform_service.py — Native cform payload building (thin shell).

R1 monolith split: the 698-line monolith was divided into focused
modules, keeping this path as the patch boundary and import surface:

    cform_wire.py     generation magics / flags / limits / draw spec
    cform_native.py   fast_cform library load + optional packer caps
    cform_cache.py    byte-budgeted LRU payload cache + invalidator
    cform_packers.py  Paket F/O/P packers with buffer-bound checks
    cform_encode.py   CFR4/CFR3/CFR2/CFRM serialisation
    cform_load.py     level.cform validation + native build + cache
    cform_height.py   terrain height query from raw level.cform

The public entry points below delegate to the focused modules and
forward the live module globals (library, capability flags and
resolver) at call time, so ``mock.patch.object(cform_service, ...)``
and every existing import of this module behave exactly as before.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio_context import ROOT, resolve_level_dir  # noqa: E402

import cform_cache as _cache  # noqa: E402
import cform_encode as _encode  # noqa: E402
import cform_height as _height  # noqa: E402
import cform_load as _load  # noqa: E402
import cform_packers as _packers  # noqa: E402
from cform_cache import (  # noqa: E402,F401
    MAX_CFORM_CACHE_BYTES,
    MEM_CFORM_CACHE,
    _CFORM_CACHE_LOCK,
    cform_cache_get,
    cform_cache_put,
    invalidate_cform_cache,
)
from cform_height import _triangle_height_at_xz  # noqa: E402,F401
from cform_native import (  # noqa: E402,F401
    FAST_CFORM_LIB,
    FAST_CFORM_SO,
    POS_PACKER_AVAILABLE,
    PACKERS_AVAILABLE,
    VARINT_PACKER_AVAILABLE,
    _CFORM_NAME,
    logger,
)
from cform_packers import (  # noqa: E402,F401
    _buffer_len,
    _count_backed,
)
from cform_wire import (  # noqa: E402,F401
    CFORM_MAGIC_V1,
    CFORM_MAGIC_V2,
    CFORM_MAGIC_V3,
    CFORM_MAGIC_V4,
    GEOM_FLAG_POS_U16_BLOCKS,
    GEOM_FLAG_U16_LOCAL_INDICES,
    GEOM_FLAG_VARINT_INDICES,
    GEOM_MAGIC_V2,
    GEOM_MAGIC_V3,
    GEOM_MAGIC_V4,
    GEOM_MAGIC_V5,
    GEOM_UV_SCALE,
    MAX_CFORM_FILE_BYTES,
    MAX_CFORM_FACES,
    MAX_CFORM_VERTICES,
    POS_BLOCK_VERTS,
    POS_MAX_STEP_M,
    _GeomDrawSpec,
)


def pack_floats(kind: str, float_array, count: int, scale: float):
    """Delegate to cform_packers with the live capability flags."""
    return _packers.pack_floats(
        kind, float_array, count, scale,
        fast_cform_lib=FAST_CFORM_LIB,
        packers_available=PACKERS_AVAILABLE,
    )


def pack_indices_local_u16(index_array, total: int,
                           draw_bases, draw_vcounts):
    """Delegate to cform_packers with the live capability flags."""
    return _packers.pack_indices_local_u16(
        index_array, total, draw_bases, draw_vcounts,
        fast_cform_lib=FAST_CFORM_LIB,
        packers_available=PACKERS_AVAILABLE,
    )


def pack_positions_blocks(pos_array, vert_count: int):
    """Delegate to cform_packers with the live capability flags."""
    return _packers.pack_positions_blocks(
        pos_array, vert_count,
        fast_cform_lib=FAST_CFORM_LIB,
        pos_packer_available=POS_PACKER_AVAILABLE,
    )


def pack_indices_varint(index_array, facecount: int, cat_counts,
                        vertcount: int):
    """Delegate to cform_packers with the live capability flags."""
    return _packers.pack_indices_varint(
        index_array, facecount, cat_counts, vertcount,
        fast_cform_lib=FAST_CFORM_LIB,
        varint_packer_available=VARINT_PACKER_AVAILABLE,
    )


def encode_cform_payload(vertcount, facecount, bbox, cat_counts,
                         verts, colors, indices, tri_mats, tri_sectors):
    """Delegate to cform_encode with the live capability flags."""
    return _encode.encode_cform_payload(
        vertcount, facecount, bbox, cat_counts,
        verts, colors, indices, tri_mats, tri_sectors,
        fast_cform_lib=FAST_CFORM_LIB,
        packers_available=PACKERS_AVAILABLE,
        pos_packer_available=POS_PACKER_AVAILABLE,
        varint_packer_available=VARINT_PACKER_AVAILABLE,
    )


def load_cform_binary_payload(level_name: str) -> bytes | None:
    """Delegate to cform_load with the live library / resolver / cache."""
    return _load.load_cform_binary_payload(
        level_name,
        fast_cform_lib=FAST_CFORM_LIB,
        resolver=resolve_level_dir,
        cache_get=_cache.cform_cache_get,
        cache_put=_cache.cform_cache_put,
        encode_payload=encode_cform_payload,
    )


def ground_height_at(level_name: str, x: float, z: float) -> float | None:
    """Delegate to cform_height with the live resolver."""
    return _height.ground_height_at(
        level_name, x, z, resolver=resolve_level_dir)