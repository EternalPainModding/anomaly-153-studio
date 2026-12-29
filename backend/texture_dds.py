"""DDS lookup, decoding and PNG caching.

Split out of texture_pipeline.py (R1 monolith split); the facade re-exports
these names so existing imports keep working.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import tempfile
import struct
from pathlib import Path

from path_security import sanitize_component  # noqa: E402


def _facade():
    """The facade owns the patchable paths/caches/Image; resolve them at call
    time so tests and route code that patch ``texture_pipeline.*`` still work."""
    import texture_pipeline
    return texture_pipeline


logger = logging.getLogger("texture_pipeline")


def _check_dds_dimensions(w: int, h: int) -> None:
    if w <= 0 or h <= 0 or w > _facade().MAX_DDS_DIM or h > _facade().MAX_DDS_DIM or w * h > _facade().MAX_DDS_PIXELS:
        raise ValueError(f"Implausible DDS dimensions {w}x{h}")


def _check_dds_header_file(path: Path) -> None:
    """Validate DDS header dimensions/pitch before any decode."""
    try:
        if path.stat().st_size > _facade().MAX_DDS_FILE_BYTES:
            raise ValueError(f"DDS file too large: {path}")
    except OSError:
        raise
    with open(path, "rb") as f:
        hdr = f.read(128)
    if len(hdr) == 128 and hdr[:4] == b"DDS ":
        _, _, _, h, w, pitch, _, mips = struct.unpack_from("<4s7I", hdr, 0)
        _check_dds_dimensions(w, h)
        if mips > 32:
            raise ValueError(f"Implausible DDS mip count {mips}")
        # Pitch is a row stride only for uncompressed DDS; for
        # DXT/BC formats the same field holds the linear size of
        # the whole surface, which is legitimately much larger.
        fourcc = hdr[84:88]
        if fourcc == b"\x00\x00\x00\x00" and pitch > max(w * 4 * 2, w * 4 + 4096):
            raise ValueError(f"Implausible DDS pitch {pitch} for width {w}")


def _png_bytes_ok(data: bytes) -> bool:
    return len(data) > 64 and data[:8] == b"\x89PNG\r\n\x1a\n"


def _atomic_write(path: Path, data: bytes) -> None:
    # Unique temp name in the target directory (mkstemp, 0600):
    # a PID-only name is predictable and collides across threads.
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _resize_bands(bands, size):
    """Resize split bands individually: Pillow RGBA resize premultiplies
    RGB by alpha, turning alpha=0 (specular / splat-weight) areas black."""
    return [b.resize(size, _facade().Image.Resampling.BILINEAR) if b.size != size else b
            for b in bands]


def resolve_dds_path(tex_rel: str, level_name: str = None) -> Path | None:
    """Locate a .dds texture in unpacked textures, level terrain/textures, or modular addons."""
    clean = _facade().normalize_tex_rel(tex_rel)
    if not clean:
        return None
    # Paket P fast path: ensure_vfs_file already materialises into
    # the mount (= UNPACKED_DIR) and returns the contained dest, so
    # the common hit needs no candidate rebuild.  The old code
    # discarded the returns and re-derived every candidate through
    # _contained()/Path.resolve() -- ~0.47 s of a 1.9 s atlas page
    # build (213 textures) in profiling.  Priority order matches
    # the candidate scan below (level, level/terrain, textures);
    # a miss falls through to that scan unchanged (original-case
    # loose files, addons, VFS basename fallback).
    ensured = []
    try:
        tex_dest = _facade().db0_vfs.ensure_vfs_file(f"textures/{clean}.dds")
        if level_name:
            ensured.append(_facade().db0_vfs.ensure_vfs_file(
                f"levels/{level_name}/{clean}.dds"))
            ensured.append(_facade().db0_vfs.ensure_vfs_file(
                f"levels/{level_name}/terrain/{Path(clean).name}.dds"))
        ensured.append(tex_dest)
    except Exception:
        ensured = []
    # Only for already-lowercase names is the ensured order exactly
    # the candidate order; mixed-case names keep the full scan so an
    # original-case loose file still wins over the packed copy.
    if clean == clean.lower():
        for dest in ensured:
            if dest is not None and Path(dest).is_file():
                return Path(dest)
    # VFS materializes lower-case paths; on a case-sensitive FS the
    # original-case candidate misses, so try both spellings.
    variants = [clean] if clean == clean.lower() else [clean, clean.lower()]
    candidates = []
    if level_name:
        lvl = sanitize_component(str(level_name).split(":")[-1], fallback="l01_escape")
        for v in variants:
            candidates.append(_facade()._contained(_facade().UNPACKED_DIR / "levels" / lvl, f"{v}.dds"))
            candidates.append(_facade()._contained(_facade().UNPACKED_DIR / "levels" / lvl / "terrain",
                                         f"{Path(v).name}.dds"))
    for v in variants:
        candidates.append(_facade()._contained(_facade().UNPACKED_DIR / "textures", f"{v}.dds"))
    if _facade().ADDONS_DIR.is_dir():
        for addon_dir in sorted(_facade().ADDONS_DIR.iterdir()):
            if addon_dir.is_dir():
                for v in variants:
                    candidates.append(_facade()._contained(addon_dir / "textures", f"{v}.dds"))
    for c in candidates:
        if c is not None and c.is_file():
            return c
    # Fallback search in .db0 VFS TOC: prefer a full rel-path suffix match
    # over a bare basename match, which can pick a same-named texture
    # from a different folder.
    try:
        vfs = _facade().db0_vfs.get_global_vfs()
        # Indexed lookup (full-path match preferred over basename,
        # same order as the former linear scan over all entries).
        k = vfs.find_texture_entry(clean.lower())
        if k is not None:
            hit = _facade().db0_vfs.ensure_vfs_file(k, vfs)
            if hit is not None and Path(hit).is_file():
                return hit
    except Exception:
        # Paket AQ: was silent -- a broken VFS read exactly like
        # a missing texture.
        logger.warning("VFS texture lookup failed for %s",
                       clean, exc_info=True)
    return None


def load_texture_bytes(tex_rel: str, level_name: str = None) -> tuple[bytes, str] | None:
    """Convert .dds texture to cached PNG for fast WebGL loading.

    Cache identity is the resolved file (path + mtime + size), not the
    requested name: the old name-only keys served stale PNGs forever
    after a texture/VFS change and collided across folders/levels
    (``a/b_c`` vs ``a_b/c`` flattened to the same disk-cache name).
    """
    if _facade().Image is None:
        logger.warning("[texture] Pillow not installed -- DDS textures unavailable")
        return None
    dds_path = _facade().resolve_dds_path(tex_rel, level_name)
    if not dds_path:
        return None
    try:
        st = dds_path.stat()
        identity = f"{dds_path}|{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        identity = str(dds_path)
    cache_key = "tex:" + hashlib.sha1(identity.encode()).hexdigest()
    with _facade()._TEX_CACHE_LOCK:
        cached = _facade().MEM_TEX_CACHE.get(cache_key)
    if cached is not None:
        return cached

    clean = _facade().normalize_tex_rel(tex_rel)
    safe_name = sanitize_component(clean.replace("/", "_"))
    disk_cache = _facade().TEXTURE_CACHE_DIR / f"{safe_name}_{cache_key[4:16]}_v9.png"
    if disk_cache.is_file():
        data = disk_cache.read_bytes()
        if _png_bytes_ok(data):
            res = (data, "image/png")
            with _facade()._TEX_CACHE_LOCK:
                if len(_facade().MEM_TEX_CACHE) < 256:
                    _facade().MEM_TEX_CACHE[cache_key] = res
            return res
        # Truncated/corrupt cache file (non-atomic writes used to leave
        # these behind) -- regenerate instead of serving it forever.
        try:
            disk_cache.unlink()
        except OSError:
            pass

    try:
        _check_dds_header_file(dds_path)
        with _facade().Image.open(dds_path) as opened:
            _check_dds_dimensions(opened.size[0], opened.size[1])
            opened.load()
            im = opened.copy()
        if im.mode not in ("RGB", "RGBA", "L"):
            # Palette/LA/CMYK-ish DDS variants: normalize so band indices
            # below always mean R,G,B[,A].
            im = im.convert("RGBA" if ("A" in im.mode or "transparency" in im.info) else "RGB")
        # Split bands BEFORE resizing so Pillow never premultiplies RGB by DDS Alpha=0!
        bands = list(im.split())
        if max(im.size) > 1024:
            # Preserve aspect (was squashed to 1024x1024, wasting/halving
            # texel density per axis on non-square textures).
            scale = 1024 / max(im.size)
            target = (max(1, round(im.size[0] * scale)),
                      max(1, round(im.size[1] * scale)))
            bands = _resize_bands(bands, target)
        # SDK colour truth: no brightness LUTs.  The old detail /
        # building curves (x1.58..x2.8) blew buildings out to white
        # and made terrain neon; sRGB output in the frontend is
        # the colour pipeline now.
        if _facade().is_alpha_texture(clean, level_name) or clean.lower().endswith('_mask'):
            if len(bands) >= 4:
                im = _facade().Image.merge("RGBA", bands[:4])
            elif len(bands) == 3:
                im = _facade().Image.merge("RGB", bands[:3])
            else:
                im = bands[0].convert("RGB")
        else:
            # X-Ray diffuse alpha is specular/gloss, not opacity:
            # drop it so structural textures render opaque.
            if len(bands) >= 3:
                im = _facade().Image.merge("RGB", bands[:3])
            else:
                im = bands[0].convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=3)
        data = buf.getvalue()
        try:
            _facade().TEXTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            _atomic_write(disk_cache, data)
        except Exception:
            # Paket AQ: cache-write failure was silent; the PNG
            # is still served, but every load re-decodes.
            logger.warning("Texture disk-cache write failed for %s",
                           disk_cache, exc_info=True)
        res = (data, "image/png")
        with _facade()._TEX_CACHE_LOCK:
            if len(_facade().MEM_TEX_CACHE) < 256:
                _facade().MEM_TEX_CACHE[cache_key] = res
        return res
    except Exception:
        # Paket AQ: decode failure was silent (plain/missing
        # texture with no reason anywhere).
        logger.warning("Texture decode failed for %s",
                       dds_path, exc_info=True)
        return None




def load_level_terrain_dds(level_name: str):
    """Minimal fallback lookup for CFORM vertex colors (terrain UV splat is served via build_level_terrain_splat_png)."""
    return None


def open_dds_fast(dds_path: Path):
    """Fast reader for uncompressed 24/32-bit DDS (4096x4096 loads in ms
    instead of Pillow's slow path); everything else (DXT/ATI/BC7/DX10)
    falls through to Pillow, which decodes those correctly.

    Channel order comes from the pixel-format masks.  Zero masks (some
    writers omit them) mean the DirectX default BGRA/BGR -- the old code
    guessed RGBA there and swapped red/blue.  Row pitch is honoured:
    padded rows used to skew the image diagonally.
    """
    # Header validation (dimension bomb, implausible pitch/mip count)
    # runs BEFORE the Pillow gate so malformed DDS headers are rejected
    # with ValueError even when Pillow is not installed; only pixel
    # decode requires Pillow.
    _check_dds_header_file(Path(dds_path))
    if _facade().Image is None:
        raise RuntimeError("Pillow not installed -- cannot decode DDS")
    with open(dds_path, "rb") as f:
        hdr = f.read(128)
        if len(hdr) == 128 and hdr[:4] == b"DDS ":
            _, _, _, h, w, pitch, _, _ = struct.unpack_from("<4s7I", hdr, 0)
            _, pf_flags, fourcc, bit_cnt, r_mask, g_mask, b_mask, a_mask = struct.unpack_from("<2I4s5I", hdr, 76)
            if fourcc == b"\x00\x00\x00\x00" and bit_cnt in (24, 32):
                _check_dds_dimensions(w, h)
                bpp = bit_cnt // 8
                if r_mask == 0x000000FF and b_mask == 0x00FF0000:
                    raw_mode = "RGBA" if bpp == 4 else "RGB"
                elif r_mask in (0x00FF0000, 0) and b_mask in (0x000000FF, 0):
                    raw_mode = "BGRA" if bpp == 4 else "BGR"
                else:
                    raw_mode = None  # exotic masks: let Pillow sort it out
                if raw_mode:
                    row = w * bpp
                    if pitch > max(row * 2, row + 4096):
                        raise ValueError(f"Implausible DDS pitch {pitch} for row {row}")
                    stride = pitch if pitch >= row else row
                    if stride * h > _facade().MAX_DDS_FILE_BYTES:
                        raise ValueError("DDS pixel data too large")
                    raw = f.read(stride * h)
                    if len(raw) >= stride * (h - 1) + row:
                        if stride != row:
                            raw = b"".join(raw[y * stride:y * stride + row]
                                           for y in range(h))
                        mode = "RGBA" if bpp == 4 else "RGB"
                        return _facade().Image.frombuffer(mode, (w, h), raw[:row * h],
                                                "raw", raw_mode, 0, 1).copy()
    with _facade().Image.open(dds_path) as opened:
        _check_dds_dimensions(opened.size[0], opened.size[1])
        opened.load()
        return opened.copy()
