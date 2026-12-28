"""Static level geometry: level/level.geom extraction and texture atlas.

Thin, backward-compatible facade for the level-geometry split.  The
implementation lives in focused modules so no single file owns the
whole extractor/atlas pipeline:

    level_geom_state.py    caches, byte budget, atlas/geom limits,
                           mount token, invalidator
    level_geom_codec.py    GEO2-GEO5 payload encoder + payload LRU cache
    level_geom_loader.py   level/level.geom chunk parsing + native extract
    level_geom_atlas.py    multi-page DDS atlas build + tile preparation

All historical public/private names remain importable from this facade
and live code (``backend/server.py``, routes, exports, tests) keeps
importing ``level_geometry``.  The facade is the patch boundary: the two
entry points bind the live helper globals (and the patched constants)
at call time, so ``mock.patch.object(level_geometry, ...)`` and the
existing patch contract behave exactly as before.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cform_service import (  # noqa: E402
    FAST_CFORM_LIB,
    GEOM_FLAG_POS_U16_BLOCKS,
    GEOM_FLAG_U16_LOCAL_INDICES,
    GEOM_FLAG_VARINT_INDICES,
    GEOM_MAGIC_V2,
    GEOM_MAGIC_V3,
    GEOM_MAGIC_V4,
    GEOM_MAGIC_V5,
    GEOM_UV_SCALE,
    _GeomDrawSpec,
    _count_backed,
    pack_floats,
    pack_indices_local_u16,
    pack_indices_varint,
    pack_positions_blocks,
)
from path_security import sanitize_component  # noqa: E402
from studio_context import (  # noqa: E402
    TEXTURE_CACHE_DIR,
    _contained,
    UNPACKED_DIR,
    resolve_level_dir,
)
from texture_pipeline import (  # noqa: E402
    MEM_TEX_CACHE,
    Image,
    _TEX_CACHE_LOCK,
    _atomic_write,
    _png_bytes_ok,
    _resize_bands,
    is_alpha_texture,
    normalize_tex_rel,
    open_dds_fast,
    resolve_dds_path,
)

import level_geom_atlas as _atlas  # noqa: E402
import level_geom_loader as _loader  # noqa: E402
from level_geom_atlas import (  # noqa: E402
    _level_source_token_impl,
    _missing_texture_tile,
    _prepare_atlas_tile,
    build_level_geom_atlas_png_impl,
)
from level_geom_codec import (  # noqa: E402
    _level_geom_cache_key as _level_geom_cache_key_impl,
    _shader_base_texture,
    encode_geom_payload,
    geom_cache_bytes as _geom_cache_bytes_impl,
    geom_cache_get as _geom_cache_get_impl,
    geom_cache_put as _geom_cache_put_impl,
)
from level_geom_state import (  # noqa: E402
    ATLAS_MAX_PAGES,
    ATLAS_PAGE_TILES,
    ATLAS_TILE_CAP,
    ATLAS_TILE_PX,
    ATLAS_TILE_WORKERS,
    MAX_ATLAS_DDS_BYTES,
    MAX_ATLAS_DDS_DIM,
    MAX_ATLAS_DDS_PIXELS,
    MAX_GEOM_BUFFERS,
    MAX_GEOM_CACHE_BYTES,
    MAX_GEOM_DRAWS,
    MAX_GEOM_FILE_BYTES,
    MAX_GEOM_TOTAL_INDICES,
    MAX_GEOM_TOTAL_VERTICES,
    MAX_LEVEL_FILE_BYTES,
    MEM_LEVEL_GEOM_CACHE,
    MEM_LEVEL_GEOM_TEX_LIST,
    MEM_LEVEL_GEOM_TEX_STATS,
    _ATLAS_TILE_SEMAPHORE,
    _GEOM_CACHE_LOCK,
    _atlas_mount_token,
    invalidate_level_geometry_caches,
    logger,
)
from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402


def load_level_geom_binary_payload(level_name: str) -> bytes | None:
    """Extract all static building/structure/prop visuals from level + level.geom with their exact UVs and textures."""
    # Paket F + O + Q payload, see encode_geom_payload for the full
    # GEO5/GEO4/GEO3/GEO2 format notes.  The implementation receives
    # the live helpers so patched dependencies take effect.
    return _loader.load_level_geom_binary_payload_impl(
        level_name,
        resolve_level_dir=resolve_level_dir,
        fast_cform_lib=FAST_CFORM_LIB,
        max_geom_total_vertices=MAX_GEOM_TOTAL_VERTICES,
        cache_get=geom_cache_get,
        cache_put=geom_cache_put,
        encode_payload=encode_geom_payload,
    )


def build_level_geom_atlas_png(level_name: str, page: int = 0) -> tuple[bytes, str] | None:
    """Build one 4096x4096 16x16 atlas page (256 DDS textures).

    ``page`` selects the slice of the level's texture list; page 0
    holds tiles 0-255, page 1 tiles 256-511, and so on (Paket E).
    Returns None for pages past the level's texture count."""
    return _atlas.build_level_geom_atlas_png_impl(
        level_name,
        page=page,
        texture_cache_dir=TEXTURE_CACHE_DIR,
        image=Image,
        resolve_level_dir=resolve_level_dir,
        load_payload=load_level_geom_binary_payload,
    )


def _level_geom_cache_key(level_name: str):
    """Mount + level/geom file identity for geometry payload cache keys."""
    return _level_geom_cache_key_impl(level_name, resolver=resolve_level_dir)


def _level_source_token(level_name: str) -> str:
    """Short identity of the level/level.geom files behind an atlas."""
    return _level_source_token_impl(level_name, resolve_level_dir=resolve_level_dir)


def geom_cache_get(level_name: str) -> bytes | None:
    return _geom_cache_get_impl(level_name, key_func=_level_geom_cache_key)


def geom_cache_put(level_name: str, payload: bytes,
                   budget: int = MAX_GEOM_CACHE_BYTES) -> bool:
    return _geom_cache_put_impl(
        level_name, payload, budget=budget, key_func=_level_geom_cache_key)


def geom_cache_bytes() -> int:
    return _geom_cache_bytes_impl()


_reg_cache("level_geometry", invalidate_level_geometry_caches)


__all__ = [
    # caches / limits
    "MEM_LEVEL_GEOM_CACHE",
    "MEM_LEVEL_GEOM_TEX_LIST",
    "MEM_LEVEL_GEOM_TEX_STATS",
    "MAX_GEOM_CACHE_BYTES",
    "ATLAS_PAGE_TILES",
    "ATLAS_TILE_PX",
    "ATLAS_MAX_PAGES",
    "ATLAS_TILE_CAP",
    "ATLAS_TILE_WORKERS",
    "MAX_LEVEL_FILE_BYTES",
    "MAX_GEOM_FILE_BYTES",
    "MAX_GEOM_BUFFERS",
    "MAX_GEOM_TOTAL_VERTICES",
    "MAX_GEOM_TOTAL_INDICES",
    "MAX_GEOM_DRAWS",
    "MAX_ATLAS_DDS_BYTES",
    "MAX_ATLAS_DDS_DIM",
    "MAX_ATLAS_DDS_PIXELS",
    "_GEOM_CACHE_LOCK",
    "_ATLAS_TILE_SEMAPHORE",
    # cform service surface
    "FAST_CFORM_LIB",
    "GEOM_FLAG_POS_U16_BLOCKS",
    "GEOM_FLAG_U16_LOCAL_INDICES",
    "GEOM_FLAG_VARINT_INDICES",
    "GEOM_MAGIC_V2",
    "GEOM_MAGIC_V3",
    "GEOM_MAGIC_V4",
    "GEOM_MAGIC_V5",
    "GEOM_UV_SCALE",
    "_GeomDrawSpec",
    "_count_backed",
    "pack_floats",
    "pack_indices_local_u16",
    "pack_indices_varint",
    "pack_positions_blocks",
    # studio / texture surface
    "TEXTURE_CACHE_DIR",
    "UNPACKED_DIR",
    "_contained",
    "resolve_level_dir",
    "sanitize_component",
    "MEM_TEX_CACHE",
    "Image",
    "_TEX_CACHE_LOCK",
    "_atomic_write",
    "_png_bytes_ok",
    "_resize_bands",
    "is_alpha_texture",
    "normalize_tex_rel",
    "open_dds_fast",
    "resolve_dds_path",
    # codec / loader / atlas API
    "_shader_base_texture",
    "_level_geom_cache_key",
    "geom_cache_get",
    "geom_cache_put",
    "geom_cache_bytes",
    "encode_geom_payload",
    "load_level_geom_binary_payload",
    "_prepare_atlas_tile",
    "_missing_texture_tile",
    "_atlas_mount_token",
    "_level_source_token",
    "build_level_geom_atlas_png",
    "invalidate_level_geometry_caches",
    "logger",
]