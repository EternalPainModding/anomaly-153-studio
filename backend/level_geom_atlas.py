"""Texture atlas builder for static level geometry.

Builds one 4096x4096 / 16x16-tile page per call, prepares tiles in
parallel (Paket P) and pastes them sequentially so the bytes are
identical to the old sequential build.  The payload extractor lives
in :mod:`level_geom_loader`; the cache keys/limits in
:mod:`level_geom_state`.
"""
from __future__ import annotations

import hashlib
import io
import json
import struct
from concurrent.futures import ThreadPoolExecutor

from level_geom_state import (  # noqa: E402
    ATLAS_MAX_PAGES,
    ATLAS_PAGE_TILES,
    ATLAS_TILE_PX,
    ATLAS_TILE_WORKERS,
    MAX_ATLAS_DDS_BYTES,
    MAX_ATLAS_DDS_DIM,
    MAX_ATLAS_DDS_PIXELS,
    MEM_LEVEL_GEOM_TEX_LIST,
    MEM_LEVEL_GEOM_TEX_STATS,
    _ATLAS_TILE_SEMAPHORE,
    _GEOM_CACHE_LOCK,
    _atlas_mount_token,
    logger,
)
from path_security import sanitize_component  # noqa: E402
from studio_context import UNPACKED_DIR, _contained  # noqa: E402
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


def _prepare_atlas_tile(tex_rel, level_name, image=None):
    """One atlas tile image (256x256 RGBA) or None when the texture
    is missing/undecodable -- the caller pastes an honest checker
    placeholder and counts it, instead of the old beige tile that
    pretended to be a real texture.  Runs in
    worker threads (Paket P): all shared state it touches is
    lock-guarded (VFS mount lock, texture index lock) or read-only,
    and the global semaphore caps concurrent tile work across
    parallel page builds."""
    image = image or Image
    TILE = ATLAS_TILE_PX
    with _ATLAS_TILE_SEMAPHORE:
        try:
            clean = normalize_tex_rel(tex_rel)
            is_alpha = is_alpha_texture(clean, level_name)
            # Shader strings are file-controlled: the fallback must
            # stay inside the textures dir (no ../../ escapes).
            p = resolve_dds_path(clean, level_name) or _contained(
                UNPACKED_DIR / "textures", f"{clean}.dds"
            )
            tile_im = None
            if p is not None and p.is_file() and p.stat().st_size <= MAX_ATLAS_DDS_BYTES:
                try:
                    raw = p.read_bytes()
                    if len(raw) < 128 or len(raw) > MAX_ATLAS_DDS_BYTES:
                        raise ValueError("truncated/oversized DDS")
                    dh, dw, dpitch, ddepth, dmips = struct.unpack_from("<IIIII", raw, 12)
                    if (
                        dw <= 0 or dh <= 0
                        or dw > MAX_ATLAS_DDS_DIM or dh > MAX_ATLAS_DDS_DIM
                        or dw * dh > MAX_ATLAS_DDS_PIXELS
                        or dmips > 32
                    ):
                        raise ValueError(f"implausible DDS dimensions {dw}x{dh} mips={dmips}")
                    fourcc = raw[84:88]
                    if fourcc in (b"DXT1", b"DXT3", b"DXT5") and dmips > 1 and dw > TILE and dh > TILE:
                        bsz = 8 if fourcc == b"DXT1" else 16
                        off = 128
                        cw, ch = dw, dh
                        m = 0
                        def _blocks(w_, h_):
                            # DXT blocks cover ceil(w/4) x ceil(h/4);
                            # floor division mis-slices NPOT mip levels.
                            return max(1, (w_ + 3) // 4) * max(1, (h_ + 3) // 4) * bsz
                        while cw > TILE and ch > TILE and m < dmips - 1:
                            off += _blocks(cw, ch)
                            cw = max(1, cw // 2)
                            ch = max(1, ch // 2)
                            m += 1
                        mlen = _blocks(cw, ch)
                        if off + mlen <= len(raw) and cw * ch <= MAX_ATLAS_DDS_PIXELS:
                            hdr = bytearray(raw[:128])
                            struct.pack_into("<IIIII", hdr, 12, ch, cw, mlen, 0, 1)
                            with image.open(io.BytesIO(bytes(hdr) + raw[off : off + mlen])) as mip_im:
                                if mip_im.size[0] * mip_im.size[1] > MAX_ATLAS_DDS_PIXELS:
                                    raise ValueError("DDS mip too large")
                                mip_im.load()
                                tile_im = mip_im.copy().convert("RGBA" if is_alpha else "RGB")
                    if tile_im is None:
                        tile_im = open_dds_fast(p).convert("RGBA" if is_alpha else "RGB")
                except Exception:
                    tile_im = None
            if tile_im is not None:
                if tile_im.size != (TILE, TILE):
                    # Split bands first: RGBA resize premultiplies by
                    # alpha -> black fringes around foliage cutouts.
                    bands = _resize_bands(list(tile_im.split()), (TILE, TILE))
                    tile_im = image.merge(tile_im.mode, bands)
                # SDK colour truth: no x1.38 LUT.  The frontend
                # sRGB pipeline owns colour now; brightening here
                # blew buildings out to white.
                tile_im = tile_im.convert("RGBA")
            return tile_im
        except Exception:
            return None


def _missing_texture_tile(tile_px: int, image=None):
    """Amber/concrete checker for textures absent from mounted data."""
    image = image or Image
    tile = image.new("RGBA", (tile_px, tile_px), (90, 92, 88, 255))
    cell = max(8, tile_px // 8)
    magenta = image.new("RGBA", (cell, cell), (160, 110, 55, 255))
    for y in range(0, tile_px, cell):
        for x in range(0, tile_px, cell):
            if ((x // cell) + (y // cell)) % 2 == 0:
                tile.paste(magenta, (x, y))
    return tile


def _level_source_token_impl(level_name: str, *, resolve_level_dir) -> str:
    """Short identity of the level/level.geom files behind an atlas.

    The mount token alone is not enough: a loose level file can be
    replaced in place (same path and mount) while the atlas page keeps
    serving textures decoded from the old geometry.  Hash path, mtime
    and size of the two source files so the disk cache rebuilds."""
    try:
        lvl_dir = resolve_level_dir(level_name)
        parts = [str(lvl_dir)]
        for name in ("level", "level.geom"):
            fp = lvl_dir / name
            try:
                st = fp.stat()
                parts.append(f"{name}:{st.st_mtime_ns}:{st.st_size}")
            except OSError:
                parts.append(f"{name}:missing")
        return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
    except Exception:
        logger.warning("level source token unavailable for %s",
                       level_name, exc_info=True)
        return "nosrc"


def build_level_geom_atlas_png_impl(
    level_name: str,
    page: int = 0,
    *,
    texture_cache_dir,
    image,
    resolve_level_dir,
    load_payload,
):
    """Build one 4096x4096 16x16 atlas page (256 DDS textures).

    ``page`` selects the slice of the level's texture list; page 0
    holds tiles 0-255, page 1 tiles 256-511, and so on (Paket E).
    Returns None for pages past the level's texture count."""
    # NOTE: Image used to be referenced without being imported here, so
    # every atlas build without a pre-existing disk cache died with
    # NameError (500 JSON to TextureLoader -> buildings stayed plain).
    if image is None:
        logger.warning("[atlas] Pillow not installed -- level textures unavailable")
        return None
    if not isinstance(page, int) or page < 0 or page >= ATLAS_MAX_PAGES:
        return None
    mount_token = _atlas_mount_token()
    source_token = _level_source_token_impl(
        level_name, resolve_level_dir=resolve_level_dir)
    cache_key = (f"level_geom_atlas_v13:{mount_token}:{level_name}:"
                 f"{page}:{source_token}")
    with _TEX_CACHE_LOCK:
        cached_res = MEM_TEX_CACHE.get(cache_key)
    if cached_res is not None:
        return cached_res
    disk_cache = texture_cache_dir / (
        f"level_geom_atlas_v13_{mount_token}_"
        f"{sanitize_component(str(level_name).replace(':', '_'), fallback='level')}"
        f"_p{page}_{source_token}.png")
    stats_sidecar = disk_cache.with_suffix(".stats.json")
    if disk_cache.is_file() and disk_cache.stat().st_size <= MAX_ATLAS_DDS_BYTES:
        data = disk_cache.read_bytes()
        if _png_bytes_ok(data):
            # Restore honest missing-tile stats written at build
            # time; without them the header defaults to missing=0
            # even for a checker-filled atlas.
            try:
                saved = json.loads(stats_sidecar.read_text(encoding="utf-8"))
                with _GEOM_CACHE_LOCK:
                    stats = MEM_LEVEL_GEOM_TEX_STATS.setdefault(level_name, {})
                    by_page = stats.setdefault("atlas_missing_by_page", {})
                    by_page[page] = int(saved.get("missing", 0))
                    stats["atlas_missing"] = sum(by_page.values())
                    stats["atlas_tiles_built"] = int(
                        saved.get("tiles_built",
                                  stats.get("atlas_tiles_built", 0)))
            except Exception:
                logger.warning(
                    "Atlas stats sidecar unreadable for %s; missing "
                    "count unknown for cached page", disk_cache)
            res = (data, "image/png")
            with _TEX_CACHE_LOCK:
                if len(MEM_TEX_CACHE) < 256:
                    MEM_TEX_CACHE[cache_key] = res
            return res
    try:
        with _GEOM_CACHE_LOCK:
            have_tex_list = level_name in MEM_LEVEL_GEOM_TEX_LIST
        if not have_tex_list:
            load_payload(level_name)
        with _GEOM_CACHE_LOCK:
            tex_list = list(MEM_LEVEL_GEOM_TEX_LIST.get(level_name, []))
        tex_list = tex_list[page * ATLAS_PAGE_TILES:(page + 1) * ATLAS_PAGE_TILES]
        if not tex_list:
            return None
        TILE = ATLAS_TILE_PX
        GRID = 16
        atlas = image.new("RGBA", (TILE * GRID, TILE * GRID), (150, 146, 138, 255))
        missing_tile = _missing_texture_tile(TILE, image)
        # Paket P: prepare tiles in parallel (capped, see
        # ATLAS_TILE_WORKERS), paste sequentially in tile order so
        # the resulting atlas is identical to the sequential build.
        if ATLAS_TILE_WORKERS > 1 and len(tex_list) > 1:
            with ThreadPoolExecutor(
                    max_workers=ATLAS_TILE_WORKERS) as pool:
                tiles = list(pool.map(
                    lambda rel: _prepare_atlas_tile(rel, level_name, image),
                    tex_list))
        else:
            tiles = [_prepare_atlas_tile(rel, level_name, image)
                     for rel in tex_list]
        missing = 0
        for idx, tile_im in enumerate(tiles):
            if tile_im is not None:
                atlas.paste(tile_im, ((idx & 15) * TILE, (idx >> 4) * TILE))
            else:
                # Honest placeholder: amber/concrete checker, counted
                # in the stats/header instead of beige camouflage.
                missing += 1
                atlas.paste(missing_tile,
                            ((idx & 15) * TILE, (idx >> 4) * TILE))
        with _GEOM_CACHE_LOCK:
            stats = MEM_LEVEL_GEOM_TEX_STATS.setdefault(level_name, {})
            by_page = stats.setdefault("atlas_missing_by_page", {})
            by_page[page] = missing
            stats["atlas_missing"] = sum(by_page.values())
            tex_total = len(MEM_LEVEL_GEOM_TEX_LIST.get(level_name, []))
            stats["atlas_tiles_built"] = sum(
                min(ATLAS_PAGE_TILES,
                    max(0, tex_total - pg * ATLAS_PAGE_TILES))
                for pg in by_page)
        buf = io.BytesIO()
        atlas.save(buf, format="PNG", compress_level=2)
        png_bytes = buf.getvalue()
        try:
            texture_cache_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write(disk_cache, png_bytes)
            with _GEOM_CACHE_LOCK:
                tiles_built = MEM_LEVEL_GEOM_TEX_STATS.get(
                    level_name, {}).get("atlas_tiles_built", 0)
            _atomic_write(stats_sidecar, json.dumps({
                "missing": missing,
                "tiles_built": tiles_built,
            }).encode("utf-8"))
        except Exception:
            # Paket AQ: was silent; atlas still served from RAM
            # but rebuilds (seconds) on every cold load.
            logger.warning("Atlas disk-cache write failed for %s",
                           disk_cache, exc_info=True)
        res = (png_bytes, "image/png")
        with _TEX_CACHE_LOCK:
            if len(MEM_TEX_CACHE) < 256:
                MEM_TEX_CACHE[cache_key] = res
        return res
    except Exception:
        logger.exception("build_level_geom_atlas_png failed for %s", level_name)
        return None