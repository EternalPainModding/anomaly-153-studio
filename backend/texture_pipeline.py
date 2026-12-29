"""DDS texture pipeline: lookup, PNG conversion and terrain splat baking.

Thin shell: it owns the shared, patchable pipeline state and re-exports the
implementation modules, which keep the behavior verbatim.

Implementation lives in:
  * texture_thm.py   — .thm sidecar parsing and alpha classification
  * texture_dds.py   — DDS header checks, path resolution, decoding, PNG cache
  * texture_splat.py — terrain splat baking and terrain texture sets
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import sys
import tempfile
import threading
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db0_vfs  # noqa: E402
from path_security import sanitize_component  # noqa: E402
from studio_context import (  # noqa: E402
    ADDONS_DIR,
    TEXTURE_CACHE_DIR,
    UNPACKED_DIR,
    _contained,
    resolve_level_dir,
)

# Facade-owned, patchable state.  The implementation modules resolve these
# through this module at call time (see their _facade() helper), so patching
# texture_pipeline.Image/UNPACKED_DIR/... keeps working exactly as before.
MEM_TEX_CACHE = {}
MEM_TERRAIN_RGBA_CACHE = {}
# Shared by geometry/atlas workers; all in-memory texture maps are
# lock-guarded so concurrent page builds cannot corrupt an eviction.
_TEX_CACHE_LOCK = threading.RLock()

logger = logging.getLogger(__name__)

# DDS decompression-bomb caps, checked from the header BEFORE
# Pillow load(): 16384x16384 headers must never allocate ~1 GB.
MAX_DDS_DIM = 8192
MAX_DDS_PIXELS = 16_777_216  # 4096x4096
MAX_DDS_FILE_BYTES = 128 * 1024 * 1024
if Image is not None:
    Image.MAX_IMAGE_PIXELS = MAX_DDS_PIXELS

import texture_splat  # noqa: E402
import texture_dds  # noqa: E402
import texture_thm  # noqa: E402

# --- .thm sidecar (SDK texture params) -------------------------------
from texture_thm import (  # noqa: E401,F401
    _ALPHA_TEX_EXCLUDE,
    _ALPHA_TEX_HINTS,
    _MAX_THM_BYTES,
    _THM_CACHE,
    _THM_CACHE_SENTINEL,
    THM_FLAG_BUMP_DETAIL,
    THM_FLAG_BINARY_ALPHA,
    THM_FLAG_DIFFUSE_DETAIL,
    THM_FLAG_HAS_ALPHA,
    THM_FLAG_IMPLICIT_LIGHTED,
    is_alpha_texture,
    normalize_tex_rel,
    parse_thm_params,
    read_thm_params,
    resolve_thm_path,
)
from texture_dds import (  # noqa: E401,F401
    _atomic_write,
    _check_dds_header_file,
    _check_dds_dimensions,
    _png_bytes_ok,
    _resize_bands,
    load_level_terrain_dds,
    load_texture_bytes,
    open_dds_fast,
    resolve_dds_path,
)
from texture_splat import (  # noqa: E401,F401
    TERRAIN_DETAIL_CHANNELS,
    build_level_terrain_splat_png,
    terrain_texture_set,
)


def invalidate_texture_caches() -> None:
    with _TEX_CACHE_LOCK:
        MEM_TEX_CACHE.clear()
        MEM_TERRAIN_RGBA_CACHE.clear()
        _THM_CACHE.clear()


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("textures", invalidate_texture_caches)