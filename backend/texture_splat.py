"""Terrain splat baking and terrain texture-set descriptors.

Split out of texture_pipeline.py (R1 monolith split); the facade re-exports
these names so existing imports keep working.
"""
from __future__ import annotations

import hashlib
import io
import logging

from path_security import sanitize_component  # noqa: E402
from studio_context import resolve_level_dir  # noqa: E402

from texture_dds import (_atomic_write, _png_bytes_ok, _resize_bands,  # noqa: E402
                        open_dds_fast, resolve_dds_path)


def _facade():
    """The facade owns the patchable paths/Image; resolve them at call time."""
    import texture_pipeline
    return texture_pipeline


logger = logging.getLogger("texture_pipeline")


def build_level_terrain_splat_png(level_name: str) -> tuple[bytes, str] | None:
    """
    Authentic X-Ray Engine Terrain Base + Mask Baker (`shaders/r3/deffer_impl_flat.ps`):
      Splits `textures/terrain/terrain_*_mask.dds` BEFORE resizing (preventing Pillow RGBA alpha=0 premultiplication),
      inpaints only exact DXT5 alpha=0 zero holes (p <= 2) in `levels/<level>/terrain/terrain_*.dds` while preserving
      all authentic dark building footprints, ditches, road wear, and topographic shading at 2048x2048 resolution.
    """
    if _facade().Image is None:
        logger.warning("[terrain_splat] Pillow not installed -- terrain texture unavailable")
        return None
    # Studio cache dir, not a predictable world-visible /tmp path
    # (symlink/pre-planting attacks on shared machines).
    cache_dir = _facade().TEXTURE_CACHE_DIR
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
        im_ug = _facade().Image.new("RGB", (512, 512), (82, 84, 80))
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
        clean_r = _facade().Image.composite(raw_r, bg_fill, valid_mask).filter(ImageFilter.GaussianBlur(0.8))
        # Map X-Ray base intensity (mean ~52, dark footprints ~22, bright paths ~75) to [95..235]
        macro_l = clean_r.point(lambda p: max(92, min(238, int(172 + (p - 52) * 2.15))))
        # Dark footprints (where clean_r < 44, e.g. under buildings, trees, and yards) also get an earthy soil tint weight:
        footprint_w = clean_r.point(lambda p: max(0, min(255, int((46 - p) * 9.5))))

        stem = dds_file.stem
        try:
            _facade().db0_vfs.ensure_vfs_file(
                f"textures/terrain/{stem}_mask.dds")
        except Exception:
            # Paket AQ: was silent -- splat then builds without
            # the mask and nobody can tell why.
            logger.warning("Terrain mask ensure failed for %s",
                           stem, exc_info=True)
        mask_cands = [
            _facade().UNPACKED_DIR / "textures" / "terrain" / f"{stem}_mask.dds",
            terrain_dir / f"{stem}_mask.dds",
        ]
        mask_file = next((c for c in mask_cands if c.is_file()), None)

        def _make_tiled_detail(tex_rel: str, target_rgb=(110, 128, 88),
                          tile_px=128) -> "Image.Image":
            p = resolve_dds_path(tex_rel, level_name)
            if p and p.is_file():
                im = open_dds_fast(p)
                ib = im.split()
                rgb = _facade().Image.merge("RGB", (ib[0], ib[1] if len(ib) > 1 else ib[0], ib[2] if len(ib) > 2 else ib[0])).resize((tile_px, tile_px), _facade().Image.Resampling.BILINEAR)
                sr = sum(rgb.getdata(0)) / float(tile_px * tile_px)
                sg = sum(rgb.getdata(1)) / float(tile_px * tile_px)
                sb = sum(rgb.getdata(2)) / float(tile_px * tile_px)
                lr = [max(40, min(230, int((i - sr) * 0.55 + target_rgb[0]))) for i in range(256)]
                lg = [max(40, min(230, int((i - sg) * 0.55 + target_rgb[1]))) for i in range(256)]
                lb = [max(40, min(230, int((i - sb) * 0.55 + target_rgb[2]))) for i in range(256)]
                rc, gc, bc = rgb.split()
                rgb = _facade().Image.merge("RGB", (rc.point(lr), gc.point(lg), bc.point(lb)))
            else:
                rgb = _facade().Image.new("RGB", (tile_px, tile_px), target_rgb)
            tiled = _facade().Image.new("RGB", (2048, 2048))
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
            mg = (mb[1] if len(mb) > 1 else _facade().Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))
            mbl = (mb[2] if len(mb) > 2 else _facade().Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))
            ma = (mb[3] if len(mb) > 3 else _facade().Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))

            blend = det_r
            w_earth = mbl
            blend = _facade().Image.composite(det_b, blend, w_earth)
            # Combine mask alpha (mud) + building/tree dark footprints so areas around houses are earthy/muddy like CoP SDK!
            w_mud = ImageChops.lighter(ma, footprint_w)
            blend = _facade().Image.composite(det_a, blend, w_mud)
            w_asph = mg
            blend = _facade().Image.composite(det_g, blend, w_asph)
        else:
            blend = _facade().Image.composite(det_a, det_r, footprint_w)

        macro_rgb = _facade().Image.merge("RGB", (macro_l, macro_l, macro_l))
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
