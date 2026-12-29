"""Texture .thm sidecar parsing and alpha classification.

Split out of texture_pipeline.py (R1 monolith split); the facade re-exports
these names so existing imports keep working.
"""
from __future__ import annotations

import logging
import struct
from pathlib import Path

import db0_vfs  # noqa: E402
from path_security import sanitize_component  # noqa: E402


def _facade():
    """The facade owns the patchable paths/lock; resolve them at call time."""
    import texture_pipeline
    return texture_pipeline


logger = logging.getLogger("texture_pipeline")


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
        dest = _facade().db0_vfs.ensure_vfs_file(f"textures/{clean}.thm")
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
            candidates.append(_facade()._contained(_facade().UNPACKED_DIR / "levels" / lvl,
                                         f"{v}.thm"))
            candidates.append(_facade()._contained(
                _facade().UNPACKED_DIR / "levels" / lvl / "terrain",
                f"{Path(v).name}.thm"))
    for v in variants:
        candidates.append(_facade()._contained(_facade().UNPACKED_DIR / "textures", f"{v}.thm"))
    if _facade().ADDONS_DIR.is_dir():
        for addon_dir in sorted(_facade().ADDONS_DIR.iterdir()):
            if addon_dir.is_dir():
                for v in variants:
                    candidates.append(_facade()._contained(addon_dir / "textures",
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
    with _facade()._TEX_CACHE_LOCK:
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
    with _facade()._TEX_CACHE_LOCK:
        if len(_THM_CACHE) < 4096:
            _THM_CACHE[key] = result
    return result
