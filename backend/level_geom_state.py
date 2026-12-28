"""Shared state, limits and cache invalidation for level geometry.

Holds the in-memory caches, the LRU byte budget, the atlas sizing
constants and the input caps so the payload codec, the extractor
loader and the atlas builder cannot drift apart.  The logger keeps
the original ``level_geometry`` name so log filters/output are
unchanged; the mount token is shared by the payload and atlas cache
keys.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
from collections import OrderedDict

# The original monolith logged under "level_geometry"; keep that name
# for the split modules so log filters and captured-log assertions
# behave exactly as before.
logger = logging.getLogger("level_geometry")

# LRU cache with a byte budget (Paket D): one big level payload is
# ~230 MB (promzona measured), so the old "max 4 entries, then clear
# everything" rule could pin ~1 GB and threw away warm levels.
MEM_LEVEL_GEOM_CACHE = OrderedDict()
# Same concurrency contract as the cform payload cache: handlers and
# atlas page builds touch these maps from worker threads, so every
# OrderedDict/dict read-modify-write is lock-guarded.
_GEOM_CACHE_LOCK = threading.RLock()
MEM_LEVEL_GEOM_TEX_LIST = {}
# Per-level atlas-cap accounting so dropped textures are reported
# honestly instead of silently missing from the 3D view.
MEM_LEVEL_GEOM_TEX_STATS = {}
MAX_GEOM_CACHE_BYTES = 512 * 1024 * 1024
# Multi-page atlas (Paket E, SDK viewer fix): each page is a
# 4096x4096 atlas with a 16x16 grid of 256px tiles (256 textures;
# the old 128px tiles were visibly grob next to the SDK's single
# textures).  Levels with more
# textures get more pages instead of dropping geometry past tile
# 256 (Promzone: 575 textures = 3 pages).  The page cap is the
# honest bound: past it, textures are dropped and reported via
# MEM_LEVEL_GEOM_TEX_STATS / X-Studio-Geom-Textures as before.
ATLAS_PAGE_TILES = 256  # 16x16 tiles of 256px in a 4096x4096 page
ATLAS_TILE_PX = 256
ATLAS_MAX_PAGES = 12
ATLAS_TILE_CAP = ATLAS_PAGE_TILES * ATLAS_MAX_PAGES
# Paket P cold start: atlas tiles (VFS materialise + DDS decode +
# resize) were built strictly sequentially -- a materialised page
# took ~1.9 s, a cold collaider page ~14 s wall.  Tiles are
# independent, so prepare them in parallel under a hard cap; the
# semaphore is global so parallel page requests (the frontend
# loads every page at once) cannot multiply the worker count.
# Pasting stays sequential in tile order, so the atlas bytes are
# identical to the sequential build.
ATLAS_TILE_WORKERS = min(4, os.cpu_count() or 1)
_ATLAS_TILE_SEMAPHORE = threading.BoundedSemaphore(ATLAS_TILE_WORKERS)

# Caps for untrusted level/level.geom data: counts in the file must
# never amplify into unbounded ctypes allocations.
MAX_LEVEL_FILE_BYTES = 256 * 1024 * 1024
MAX_GEOM_FILE_BYTES = 1024 * 1024 * 1024
MAX_GEOM_BUFFERS = 10_000
MAX_GEOM_TOTAL_VERTICES = 12_000_000
MAX_GEOM_TOTAL_INDICES = 36_000_000
MAX_GEOM_DRAWS = 200_000
MAX_ATLAS_DDS_BYTES = 64 * 1024 * 1024
MAX_ATLAS_DDS_DIM = 8192
MAX_ATLAS_DDS_PIXELS = 16_777_216


def _atlas_mount_token() -> str:
    """Mount identity for atlas cache keys.

    The atlas is a function of the mounted installation: the same
    level built against addon-only data has checker tiles where the
    full installation has real textures.  Keying the disk cache by
    level+page alone served a stale checker atlas after switching
    anomaly_path, while the stats header defaulted to missing=0 --
    dishonest in both directions (2026-12-20 campfire/checker
    diagnosis).  Lazy import avoids a module cycle; any failure
    falls back to a constant token (old behaviour, still correct
    within one mount)."""
    try:
        import db0_vfs
        # Never build the VFS just for a cache key (that made unit
        # tests index a real installation).  Use the already-known
        # mount version, else hash the configured paths.
        if db0_vfs._MOUNT_VERSION_CURRENT:
            return db0_vfs._MOUNT_VERSION_CURRENT
        import settings_service
        s = settings_service.load_settings()
        payload = f"{s.get('anomaly_path','')}|{s.get('mo2_path','')}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    except Exception:
        logger.warning("atlas mount token unavailable", exc_info=True)
    return "nomount"


def invalidate_level_geometry_caches() -> None:
    with _GEOM_CACHE_LOCK:
        MEM_LEVEL_GEOM_CACHE.clear()
        MEM_LEVEL_GEOM_TEX_LIST.clear()
        MEM_LEVEL_GEOM_TEX_STATS.clear()