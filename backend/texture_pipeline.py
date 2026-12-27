"""DDS texture pipeline: lookup, PNG conversion and terrain splat baking.

Extracted verbatim from server.py (Phase 1 backend split); server.py
re-exports these names.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import tempfile
import struct
import sys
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

MEM_TEX_CACHE = {}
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


def _check_dds_dimensions(w: int, h: int) -> None:
    if w <= 0 or h <= 0 or w > MAX_DDS_DIM or h > MAX_DDS_DIM or w * h > MAX_DDS_PIXELS:
        raise ValueError(f"Implausible DDS dimensions {w}x{h}")


def _check_dds_header_file(path: Path) -> None:
    """Validate DDS header dimensions/pitch before any decode."""
    try:
        if path.stat().st_size > MAX_DDS_FILE_BYTES:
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

_ALPHA_TEX_HINTS = ("trees", "bush", "glas", "barbwire", "setka", "vetk",
                    "listva", "kamish", "weed", "frond", "spruce", "pine",
                    "birch", "poplar", "oak", "fuflo", "ivy", "leaf")
_ALPHA_TEX_EXCLUDE = ("bark", "spil", "cap", "trunk")


def normalize_tex_rel(tex_rel: str) -> str:
    """Canonical texture rel-path: forward slashes, no textures/ prefix,
    no .dds/.thm suffix.  OGF/shader strings arrive in all of these forms
    (``textures\\act\\x.dds``, ``act/x.thm``, ``gamedata/textures/x``);
    without this they resolved to ``textures/textures/x.dds.dds`` and only
    the basename VFS fallback (possibly the wrong folder) rescued them."""
    clean = str(tex_rel or "").replace("\\", "/").strip().strip("/")
    while clean.startswith("./"):
        clean = clean[2:]
    low = clean.lower()
    for prefix in ("gamedata/textures/", "textures/"):
        if low.startswith(prefix):
            clean = clean[len(prefix):]
            low = clean.lower()
            break
    while low.endswith((".dds", ".thm")):
        clean = clean[:-4]
        low = clean.lower()
    return clean.strip("/")


def is_alpha_texture(tex_rel: str, level_name: str = None) -> bool:
    """True when DDS alpha is a cutout mask, not X-Ray specular/gloss.

    SDK way first: the .thm sidecar carries the truth
    (flBinaryAlpha / flHasAlpha in chunk 0x0812).  Only when no
    .thm exists in the mounted data does the old name heuristic
    apply as a documented fallback.
    """
    thm = read_thm_params(tex_rel, level_name)
    if thm is not None:
        if thm["binary_alpha"]:
            return True
        if thm["has_alpha"]:
            low = str(tex_rel or "").lower()
            return not any(k in low for k in _ALPHA_TEX_EXCLUDE)
        # Some flora .thm files carry neither alpha flag although
        # the DDS alpha is a bimodal 0/255 cutout with RGB=0 in the
        # transparent area (trees_vetka_akacia_green: 69% black
        # pixels rendered as opaque black cards, 2026-12-20).
        # A flora name hint wins over the missing flag; bark/trunk
        # exclusions still apply.
        low = str(tex_rel or "").lower()
        if any(k in low for k in _ALPHA_TEX_EXCLUDE):
            return False
        return any(k in low for k in _ALPHA_TEX_HINTS)
    low = str(tex_rel or "").lower()
    if any(k in low for k in _ALPHA_TEX_EXCLUDE):
        return False
    return any(k in low for k in _ALPHA_TEX_HINTS)


# --- .thm sidecar (SDK texture params) -------------------------------
# Chunked IReader format: chunk 0x0812 holds type/fmt, flags,
# colours, mip filter and dimensions; 0x0815 detail name+scale;
# 0x0817 bump name.  Flag bits per ETextureFlags (THM editor /
# SDK): BinaryAlpha=1<<1, DiffuseDetail=1<<23, ImplicitLighted=
# 1<<24, HasAlpha=1<<25, BumpDetail=1<<26.
THM_FLAG_BINARY_ALPHA = 1 << 1
THM_FLAG_DIFFUSE_DETAIL = 1 << 23
THM_FLAG_IMPLICIT_LIGHTED = 1 << 24
THM_FLAG_HAS_ALPHA = 1 << 25
THM_FLAG_BUMP_DETAIL = 1 << 26
_MAX_THM_BYTES = 1024 * 1024
_THM_CACHE = {}
_THM_CACHE_SENTINEL = object()


def resolve_thm_path(tex_rel: str, level_name: str = None) -> Path | None:
    """Locate the .thm sidecar next to a texture (VFS or loose)."""
    clean = normalize_tex_rel(tex_rel)
    if not clean:
        return None
    try:
        dest = db0_vfs.ensure_vfs_file(f"textures/{clean}.thm")
        if dest is not None and Path(dest).is_file():
            return Path(dest)
    except Exception:
        logger.warning("VFS .thm lookup failed for %s", clean,
                       exc_info=True)
    variants = [clean] if clean == clean.lower() else [clean, clean.lower()]
    candidates = []
    if level_name:
        lvl = sanitize_component(str(level_name).split(":")[-1],
                                 fallback="l01_escape")
        for v in variants:
            candidates.append(_contained(UNPACKED_DIR / "levels" / lvl,
                                         f"{v}.thm"))
            candidates.append(_contained(
                UNPACKED_DIR / "levels" / lvl / "terrain",
                f"{Path(v).name}.thm"))
    for v in variants:
        candidates.append(_contained(UNPACKED_DIR / "textures", f"{v}.thm"))
    if ADDONS_DIR.is_dir():
        for addon_dir in sorted(ADDONS_DIR.iterdir()):
            if addon_dir.is_dir():
                for v in variants:
                    candidates.append(_contained(addon_dir / "textures",
                                                 f"{v}.thm"))
    for c in candidates:
        if c is not None and c.is_file():
            return c
    return None


def parse_thm_params(data: bytes) -> dict | None:
    """Parse .thm chunk bytes; None when no texture-param chunk."""
    if not data or len(data) > _MAX_THM_BYTES:
        return None
    params = None
    detail_name = ""
    detail_scale = None
    bump_name = ""
    off = 0
    while off + 8 <= len(data):
        chunk_id, size = struct.unpack_from("<II", data, off)
        chunk_id &= 0x7FFFFFFF  # compression flag bit
        body = data[off + 8:off + 8 + size]
        if len(body) < size:
            break
        if chunk_id == 0x0812 and size >= 32:
            type_or_fmt, flags = struct.unpack_from("<II", body, 0)
            width, height = struct.unpack_from("<II", body, 24)
            params = {
                "type_or_fmt": type_or_fmt,
                "flags": flags,
                "binary_alpha": bool(flags & THM_FLAG_BINARY_ALPHA),
                "has_alpha": bool(flags & THM_FLAG_HAS_ALPHA),
                "diffuse_detail": bool(flags & THM_FLAG_DIFFUSE_DETAIL),
                "implicit_lighted": bool(flags & THM_FLAG_IMPLICIT_LIGHTED),
                "bump_detail": bool(flags & THM_FLAG_BUMP_DETAIL),
                "width": width,
                "height": height,
            }
        elif chunk_id == 0x0815 and size > 5:
            # detail name (NUL-terminated) + float scale at the end
            raw_name = body[:-4].split(b"\x00")[0]
            detail_name = raw_name.decode("utf-8", "replace").replace("\\", "/")
            detail_scale = struct.unpack_from("<f", body, size - 4)[0]
        elif chunk_id == 0x0817 and size > 9:
            raw_name = body[8:].split(b"\x00")[0]
            bump_name = raw_name.decode("utf-8", "replace").replace("\\", "/")
        off += 8 + size
    if params is None:
        return None
    params["detail_name"] = detail_name
    params["detail_scale"] = detail_scale
    params["bump_name"] = bump_name
    return params


def read_thm_params(tex_rel: str, level_name: str = None) -> dict | None:
    """Cached .thm params for a texture, or None without sidecar."""
    clean = normalize_tex_rel(tex_rel)
    if not clean:
        return None
    key = f"{level_name or ''}:{clean.lower()}"
    with _TEX_CACHE_LOCK:
        cached = _THM_CACHE.get(key, _THM_CACHE_SENTINEL)
    if cached is not _THM_CACHE_SENTINEL:
        return cached
    result = None
    path = resolve_thm_path(clean, level_name)
    if path is not None:
        try:
            if path.stat().st_size <= _MAX_THM_BYTES:
                result = parse_thm_params(path.read_bytes())
        except OSError:
            logger.warning(".thm read failed for %s", path, exc_info=True)
    with _TEX_CACHE_LOCK:
        if len(_THM_CACHE) < 4096:
            _THM_CACHE[key] = result
    return result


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
    return [b.resize(size, Image.Resampling.BILINEAR) if b.size != size else b
            for b in bands]


def resolve_dds_path(tex_rel: str, level_name: str = None) -> Path | None:
    """Locate a .dds texture in unpacked textures, level terrain/textures, or modular addons."""
    clean = normalize_tex_rel(tex_rel)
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
        tex_dest = db0_vfs.ensure_vfs_file(f"textures/{clean}.dds")
        if level_name:
            ensured.append(db0_vfs.ensure_vfs_file(
                f"levels/{level_name}/{clean}.dds"))
            ensured.append(db0_vfs.ensure_vfs_file(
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
            candidates.append(_contained(UNPACKED_DIR / "levels" / lvl, f"{v}.dds"))
            candidates.append(_contained(UNPACKED_DIR / "levels" / lvl / "terrain",
                                         f"{Path(v).name}.dds"))
    for v in variants:
        candidates.append(_contained(UNPACKED_DIR / "textures", f"{v}.dds"))
    if ADDONS_DIR.is_dir():
        for addon_dir in sorted(ADDONS_DIR.iterdir()):
            if addon_dir.is_dir():
                for v in variants:
                    candidates.append(_contained(addon_dir / "textures", f"{v}.dds"))
    for c in candidates:
        if c is not None and c.is_file():
            return c
    # Fallback search in .db0 VFS TOC: prefer a full rel-path suffix match
    # over a bare basename match, which can pick a same-named texture
    # from a different folder.
    try:
        vfs = db0_vfs.get_global_vfs()
        # Indexed lookup (full-path match preferred over basename,
        # same order as the former linear scan over all entries).
        k = vfs.find_texture_entry(clean.lower())
        if k is not None:
            hit = db0_vfs.ensure_vfs_file(k, vfs)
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
    if Image is None:
        logger.warning("[texture] Pillow not installed -- DDS textures unavailable")
        return None
    dds_path = resolve_dds_path(tex_rel, level_name)
    if not dds_path:
        return None
    try:
        st = dds_path.stat()
        identity = f"{dds_path}|{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        identity = str(dds_path)
    cache_key = "tex:" + hashlib.sha1(identity.encode()).hexdigest()
    with _TEX_CACHE_LOCK:
        cached = MEM_TEX_CACHE.get(cache_key)
    if cached is not None:
        return cached

    clean = normalize_tex_rel(tex_rel)
    safe_name = sanitize_component(clean.replace("/", "_"))
    disk_cache = TEXTURE_CACHE_DIR / f"{safe_name}_{cache_key[4:16]}_v9.png"
    if disk_cache.is_file():
        data = disk_cache.read_bytes()
        if _png_bytes_ok(data):
            res = (data, "image/png")
            with _TEX_CACHE_LOCK:
                if len(MEM_TEX_CACHE) < 256:
                    MEM_TEX_CACHE[cache_key] = res
            return res
        # Truncated/corrupt cache file (non-atomic writes used to leave
        # these behind) -- regenerate instead of serving it forever.
        try:
            disk_cache.unlink()
        except OSError:
            pass

    try:
        _check_dds_header_file(dds_path)
        with Image.open(dds_path) as opened:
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
        if is_alpha_texture(clean, level_name) or clean.lower().endswith('_mask'):
            if len(bands) >= 4:
                im = Image.merge("RGBA", bands[:4])
            elif len(bands) == 3:
                im = Image.merge("RGB", bands[:3])
            else:
                im = bands[0].convert("RGB")
        else:
            # X-Ray diffuse alpha is specular/gloss, not opacity:
            # drop it so structural textures render opaque.
            if len(bands) >= 3:
                im = Image.merge("RGB", bands[:3])
            else:
                im = bands[0].convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=3)
        data = buf.getvalue()
        try:
            TEXTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            _atomic_write(disk_cache, data)
        except Exception:
            # Paket AQ: cache-write failure was silent; the PNG
            # is still served, but every load re-decodes.
            logger.warning("Texture disk-cache write failed for %s",
                           disk_cache, exc_info=True)
        res = (data, "image/png")
        with _TEX_CACHE_LOCK:
            if len(MEM_TEX_CACHE) < 256:
                MEM_TEX_CACHE[cache_key] = res
        return res
    except Exception:
        # Paket AQ: decode failure was silent (plain/missing
        # texture with no reason anywhere).
        logger.warning("Texture decode failed for %s",
                       dds_path, exc_info=True)
        return None


MEM_TERRAIN_RGBA_CACHE = {}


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
    if Image is None:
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
                    if stride * h > MAX_DDS_FILE_BYTES:
                        raise ValueError("DDS pixel data too large")
                    raw = f.read(stride * h)
                    if len(raw) >= stride * (h - 1) + row:
                        if stride != row:
                            raw = b"".join(raw[y * stride:y * stride + row]
                                           for y in range(h))
                        mode = "RGBA" if bpp == 4 else "RGB"
                        return Image.frombuffer(mode, (w, h), raw[:row * h],
                                                "raw", raw_mode, 0, 1).copy()
    with Image.open(dds_path) as opened:
        _check_dds_dimensions(opened.size[0], opened.size[1])
        opened.load()
        return opened.copy()


def build_level_terrain_splat_png(level_name: str) -> tuple[bytes, str] | None:
    """
    Authentic X-Ray Engine Terrain Base + Mask Baker (`shaders/r3/deffer_impl_flat.ps`):
      Splits `textures/terrain/terrain_*_mask.dds` BEFORE resizing (preventing Pillow RGBA alpha=0 premultiplication),
      inpaints only exact DXT5 alpha=0 zero holes (p <= 2) in `levels/<level>/terrain/terrain_*.dds` while preserving
      all authentic dark building footprints, ditches, road wear, and topographic shading at 2048x2048 resolution.
    """
    if Image is None:
        logger.warning("[terrain_splat] Pillow not installed -- terrain texture unavailable")
        return None
    # Studio cache dir, not a predictable world-visible /tmp path
    # (symlink/pre-planting attacks on shared machines).
    cache_dir = TEXTURE_CACHE_DIR
    cache_dir.mkdir(parents=True, exist_ok=True)

    terrain_dir = resolve_level_dir(level_name) / "terrain"
    dds_candidates = [
        f for f in sorted(terrain_dir.glob("terrain_*.dds"))
        if not f.name.endswith("_lm.dds") and "mask" not in f.name and "ghost" not in f.name
    ] if terrain_dir.is_dir() else []

    # Cache identity includes the source DDS stat: a level-name-only key
    # in /tmp served the previous installation's terrain forever.
    src_tag = "none"
    if dds_candidates:
        try:
            st = dds_candidates[0].stat()
            src_tag = hashlib.sha1(
                f"{dds_candidates[0]}|{st.st_mtime_ns}|{st.st_size}".encode()
            ).hexdigest()[:12]
        except OSError:
            pass
    cache_file = cache_dir / (
        f"terrain_splat_{sanitize_component(str(level_name), fallback='level')}"
        f"_{src_tag}_v3.png")
    if cache_file.is_file():
        data = cache_file.read_bytes()
        if _png_bytes_ok(data) and len(data) > 1024:
            return (data, "image/png")

    if not dds_candidates:
        # A level that does not exist / did not mount must 404, not
        # receive a fake concrete texture (that hid the Promzone
        # mount failure behind an HTTP 200 PNG).
        lvl_dir = terrain_dir.parent
        if not (lvl_dir / "level.cform").is_file() and not (
            lvl_dir / "level"
        ).is_file():
            return None
        # [ISSUE-03] Clean concrete/bunker fallback texture for the 10 underground/indoor levels (e.g. l04u_labx18, labx8)
        im_ug = Image.new("RGB", (512, 512), (82, 84, 80))
        buf = io.BytesIO()
        im_ug.save(buf, format="PNG", optimize=False)
        data = buf.getvalue()
        _atomic_write(cache_file, data)
        return (data, "image/png")

    dds_file = dds_candidates[0]
    try:
        from PIL import ImageChops, ImageFilter
        im_base = open_dds_fast(dds_file)
        # Split BEFORE resizing: RGBA resize premultiplies by the DDS
        # alpha (specular/0 here), blackening the terrain base.  The
        # docstring always claimed this order; the code did the opposite.
        b_bands = _resize_bands(list(im_base.split()), (2048, 2048))
        raw_r = b_bands[0]
        # Inpaint ONLY exact DXT5 alpha=0 zero holes (p <= 3) using local neighborhood blur,
        # preserving authentic dark footprints under farmhouses/trees (p ~ 18..42) and bright paths (p ~ 55..85)!
        bg_fill = raw_r.point(lambda p: 52 if p <= 3 else p).filter(ImageFilter.GaussianBlur(5.0))
        valid_mask = raw_r.point(lambda p: 255 if p > 3 else 0).filter(ImageFilter.GaussianBlur(1.2))
        clean_r = Image.composite(raw_r, bg_fill, valid_mask).filter(ImageFilter.GaussianBlur(0.8))
        # Map X-Ray base intensity (mean ~52, dark footprints ~22, bright paths ~75) to [95..235]
        macro_l = clean_r.point(lambda p: max(92, min(238, int(172 + (p - 52) * 2.15))))
        # Dark footprints (where clean_r < 44, e.g. under buildings, trees, and yards) also get an earthy soil tint weight:
        footprint_w = clean_r.point(lambda p: max(0, min(255, int((46 - p) * 9.5))))

        stem = dds_file.stem
        try:
            from db0_vfs import ensure_vfs_file
            ensure_vfs_file(f"textures/terrain/{stem}_mask.dds")
        except Exception:
            # Paket AQ: was silent -- splat then builds without
            # the mask and nobody can tell why.
            logger.warning("Terrain mask ensure failed for %s",
                           stem, exc_info=True)
        mask_cands = [
            UNPACKED_DIR / "textures" / "terrain" / f"{stem}_mask.dds",
            terrain_dir / f"{stem}_mask.dds",
        ]
        mask_file = next((c for c in mask_cands if c.is_file()), None)

        def _make_tiled_detail(tex_rel: str, target_rgb=(110, 128, 88), tile_px=128) -> Image.Image:
            p = resolve_dds_path(tex_rel, level_name)
            if p and p.is_file():
                im = open_dds_fast(p)
                ib = im.split()
                rgb = Image.merge("RGB", (ib[0], ib[1] if len(ib) > 1 else ib[0], ib[2] if len(ib) > 2 else ib[0])).resize((tile_px, tile_px), Image.Resampling.BILINEAR)
                sr = sum(rgb.getdata(0)) / float(tile_px * tile_px)
                sg = sum(rgb.getdata(1)) / float(tile_px * tile_px)
                sb = sum(rgb.getdata(2)) / float(tile_px * tile_px)
                lr = [max(40, min(230, int((i - sr) * 0.55 + target_rgb[0]))) for i in range(256)]
                lg = [max(40, min(230, int((i - sg) * 0.55 + target_rgb[1]))) for i in range(256)]
                lb = [max(40, min(230, int((i - sb) * 0.55 + target_rgb[2]))) for i in range(256)]
                rc, gc, bc = rgb.split()
                rgb = Image.merge("RGB", (rc.point(lr), gc.point(lg), bc.point(lb)))
            else:
                rgb = Image.new("RGB", (tile_px, tile_px), target_rgb)
            tiled = Image.new("RGB", (2048, 2048))
            for y in range(0, 2048, tile_px):
                for x in range(0, 2048, tile_px):
                    tiled.paste(rgb, (x, y))
            return tiled

        # Authentic CoP / Anomaly 1.5.3 Zone palette (`detail_grnd_grass`, `ground_asphalt_01`, `ground_earth_01`, `ground_mud_01`)
        det_r = _make_tiled_detail("detail/detail_grnd_grass", (112, 118, 78), 128)
        det_g = _make_tiled_detail("detail/ground_asphalt_01", (118, 116, 112), 128)
        det_b = _make_tiled_detail("detail/ground_earth_01", (128, 108, 82), 128)
        det_a = _make_tiled_detail("detail/ground_mud_01", (92, 78, 62), 128)

        if mask_file:
            im_mask = open_dds_fast(mask_file)
            # Mask alpha is the 4th splat weight, not opacity: resizing
            # RGBA as a whole premultiplies R/G/B weights by it.
            mb = _resize_bands(list(im_mask.split()), (2048, 2048))
            mr = mb[0].filter(ImageFilter.GaussianBlur(1.5))
            mg = (mb[1] if len(mb) > 1 else Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))
            mbl = (mb[2] if len(mb) > 2 else Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))
            ma = (mb[3] if len(mb) > 3 else Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))

            blend = det_r
            w_earth = mbl
            blend = Image.composite(det_b, blend, w_earth)
            # Combine mask alpha (mud) + building/tree dark footprints so areas around houses are earthy/muddy like CoP SDK!
            w_mud = ImageChops.lighter(ma, footprint_w)
            blend = Image.composite(det_a, blend, w_mud)
            w_asph = mg
            blend = Image.composite(det_g, blend, w_asph)
        else:
            blend = Image.composite(det_a, det_r, footprint_w)

        macro_rgb = Image.merge("RGB", (macro_l, macro_l, macro_l))
        out_im = ImageChops.multiply(macro_rgb, blend)

        buf = io.BytesIO()
        # Paket P: PNG default compress_level=6 was 1.08 s of the
        # 1.99 s cold splat build (2048x2048, profiled); level 2
        # (as the atlas already used) takes 0.25 s for +18% bytes
        # (3.69 -> 4.35 MB promzona), paid once -- the result is
        # disk-cached and the pixels are identical.
        out_im.save(buf, format="PNG", optimize=False, compress_level=2)
        png_bytes = buf.getvalue()
        _atomic_write(cache_file, png_bytes)
        return (png_bytes, "image/png")
    except Exception as e:
        logger.warning("[terrain_splat] error for %s: %s", level_name, e)
        return None


# SDK terrain shader channels (RGBA mask -> detail texture).
# The authoritative assignment lives in shaders.xr, which is not
# in every mounted data set; these are the CoP/Anomaly defaults
# the splat baker already used, now served to the GPU shader.
TERRAIN_DETAIL_CHANNELS = (
    ("r", "detail/detail_grnd_grass"),
    ("g", "detail/ground_asphalt_01"),
    ("b", "detail/ground_earth_01"),
    ("a", "detail/ground_mud_01"),
)


def terrain_texture_set(level_name: str) -> dict | None:
    """Texture rel-paths for the SDK-style terrain shader.

    Returns base colour map, RGBA mask and the four detail
    textures, or None when the level has no terrain base (the
    frontend then keeps the splat/vertex-colour fallback)."""
    terrain_dir = resolve_level_dir(level_name) / "terrain"
    candidates = [
        f for f in sorted(terrain_dir.glob("terrain_*.dds"))
        if not f.name.endswith("_lm.dds") and "mask" not in f.name
        and "ghost" not in f.name
    ] if terrain_dir.is_dir() else []
    if not candidates:
        return None
    stem = candidates[0].stem
    return {
        "level": str(level_name),
        "base": f"terrain/{stem}",
        "mask": f"terrain/{stem}_mask",
        "details": [
            {"channel": ch, "texture": rel}
            for ch, rel in TERRAIN_DETAIL_CHANNELS
        ],
        "detail_source": "fallback-defaults (shaders.xr not parsed)",
    }


def invalidate_texture_caches() -> None:
    with _TEX_CACHE_LOCK:
        MEM_TEX_CACHE.clear()
        MEM_TERRAIN_RGBA_CACHE.clear()
        _THM_CACHE.clear()


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("textures", invalidate_texture_caches)
