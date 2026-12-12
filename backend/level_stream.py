#!/usr/bin/env python3
"""
Phase 1 level streaming for S.T.A.L.K.E.R. Anomaly 1.5.3.

Binary .cform, level.geom, DDS, and OGF readers are the existing Phase 1
implementations, moved here so the HTTP server can stay a thin router.
Author / Credits: EternalPain
"""
from __future__ import annotations

import ctypes
import io
import json
import os
import struct
import sys
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None

import db0_vfs
import viewer_payload

MAX_SPAWN_FILES = 8
MAX_LEVELS = 64

ROOT = Path(os.environ["ANOMALY_STUDIO_ROOT"]).resolve() if os.environ.get("ANOMALY_STUDIO_ROOT") else (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent)
INDEX_DIR = ROOT / "index"
UNPACKED_DIR = ROOT / ".studio_cache" / "vfs_mount"
ADDONS_DIR = ROOT / "addons"
STUDIO_DIR = ROOT
FRONTEND_DIR = STUDIO_DIR / "frontend"
TEXTURE_CACHE_DIR = STUDIO_DIR / "_tex_cache"
TEXTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
LEVEL_PAYLOAD_DIR = STUDIO_DIR / ".studio_cache" / "level_payloads"

FAST_CFORM_LIB = None
_CFORM_NAME = "fast_cform.dll" if os.name == "nt" else "libfast_cform.so"
FAST_CFORM_SO = (ROOT / "backend" / _CFORM_NAME) if (ROOT / "backend" / _CFORM_NAME).is_file() else (Path(__file__).resolve().parent / _CFORM_NAME)
if FAST_CFORM_SO.is_file():
    try:
        FAST_CFORM_LIB = ctypes.CDLL(str(FAST_CFORM_SO))
        FAST_CFORM_LIB.build_cform_multilayer.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.build_cform_multilayer.restype = ctypes.c_uint32
        FAST_CFORM_LIB.find_nearest_ai_node.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        ]
        FAST_CFORM_LIB.find_nearest_ai_node.restype = ctypes.c_uint32

        class _GeomDrawSpec(ctypes.Structure):
            _fields_ = [
                ("vb_id", ctypes.c_uint32),
                ("vb_off", ctypes.c_uint32),
                ("vb_cnt", ctypes.c_uint32),
                ("ib_id", ctypes.c_uint32),
                ("ib_off", ctypes.c_uint32),
                ("ib_cnt", ctypes.c_uint32),
                ("tile_idx", ctypes.c_uint32),
                ("has_xform", ctypes.c_uint32),
                ("xform", ctypes.c_float * 16),
            ]

        FAST_CFORM_LIB.extract_level_geom_draws.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_void_p,
            ctypes.POINTER(_GeomDrawSpec),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.extract_level_geom_draws.restype = ctypes.c_uint32
    except Exception as e:
        print("Warning: Could not load libfast_cform.so:", e)
        FAST_CFORM_LIB = None

# Load pre-built master index (S.T.A.L.K.E.R. Anomaly 1.5.3)
LEVELS_BY_ADDON = {
    "anomaly153": json.loads((INDEX_DIR / "levels_index_anomaly153.json").read_text()) if (INDEX_DIR / "levels_index_anomaly153.json").is_file() else json.loads((INDEX_DIR / "levels_index.json").read_text()),
}
LEVELS_SUMMARY = LEVELS_BY_ADDON["anomaly153"]
SPAWNS_PARSED_DIR = INDEX_DIR / "spawns_parsed" if (INDEX_DIR / "spawns_parsed").is_dir() else (STUDIO_DIR / ".studio_cache" / "spawns_parsed")
SPAWNS_CACHE_DIR = STUDIO_DIR / ".studio_cache" / "spawns_parsed"


def _load_spawns_summary() -> dict:
    for p in (SPAWNS_PARSED_DIR / "_summary.json", SPAWNS_CACHE_DIR / "_summary.json"):
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("levels"), dict):
                    return data
            except Exception:
                pass
    # Build summary dynamically from *_spawns.json if _summary.json is missing
    levels_map = {}
    total_sp = 0
    for d in (SPAWNS_PARSED_DIR, SPAWNS_CACHE_DIR):
        if d.is_dir():
            for fp in sorted(d.glob("*_spawns.json")):
                lvl_key = fp.name[:-len("_spawns.json")]
                if lvl_key not in levels_map:
                    try:
                        arr = json.loads(fp.read_text(encoding="utf-8"))
                        cnt = len(arr) if isinstance(arr, list) else 0
                    except Exception:
                        cnt = 0
                    levels_map[lvl_key] = {"spawns": cnt}
                    total_sp += cnt
    return {"total_spawns": total_sp, "levels": levels_map}


SPAWNS_SUMMARY = _load_spawns_summary()


def resolve_level_dir(level_name: str, addon_id: str = None) -> Path:
    """Resolve a level directory from S.T.A.L.K.E.R. Anomaly 1.5.3 (on-demand mounted from packed .db0)."""
    if ":" in level_name:
        _, level_name = level_name.split(":", 1)
    try:
        db0_vfs.ensure_vfs_level(level_name)
    except Exception:
        pass
    return UNPACKED_DIR / "levels" / level_name

# Build fast OGF & LTX file lists directly from packed .db0 VFS TOC index
_BOOT_VFS = db0_vfs.get_global_vfs()
OGF_FILES = sorted(
    k[len("meshes/"):]
    for k in _BOOT_VFS.entries.keys()
    if k.startswith("meshes/") and k.endswith(".ogf")
)
LTX_FILES = sorted(
    k[len("configs/"):]
    for k in _BOOT_VFS.entries.keys()
    if k.startswith("configs/") and k.endswith(".ltx")
)

MEM_TEX_CACHE = {}


def get_addons_status():
    """Return S.T.A.L.K.E.R. Anomaly 1.5.3 installation status."""
    return [
        {
            "id": "anomaly153",
            "name": "S.T.A.L.K.E.R. Anomaly 1.5.3",
            "type": "base",
            "path": str(UNPACKED_DIR),
            "ready": UNPACKED_DIR.is_dir(),
            "levels_count": len(LEVELS_SUMMARY),
            "ogf_count": len(OGF_FILES),
            "ltx_count": len(LTX_FILES),
        }
    ]


def resolve_dds_path(tex_rel: str, level_name: str = None) -> Path | None:
    """Locate a .dds texture in unpacked textures, level terrain/textures, or modular addons."""
    clean = tex_rel.replace("\\", "/").strip("/")
    if clean.lower().endswith(".dds"):
        clean = clean[:-4]
    try:
        db0_vfs.ensure_vfs_file(f"textures/{clean}.dds")
        if level_name:
            db0_vfs.ensure_vfs_file(f"levels/{level_name}/{clean}.dds")
            db0_vfs.ensure_vfs_file(f"levels/{level_name}/terrain/{Path(clean).name}.dds")
    except Exception:
        pass
    candidates = [
        UNPACKED_DIR / "textures" / f"{clean}.dds",
    ]
    if level_name:
        candidates.insert(0, UNPACKED_DIR / "levels" / level_name / f"{clean}.dds")
        candidates.insert(1, UNPACKED_DIR / "levels" / level_name / "terrain" / f"{Path(clean).name}.dds")
    if ADDONS_DIR.is_dir():
        for addon_dir in ADDONS_DIR.iterdir():
            if addon_dir.is_dir():
                candidates.append(addon_dir / "textures" / f"{clean}.dds")
    for c in candidates:
        if c.is_file():
            return c
    # Fast O(1) fallback search in .db0 VFS TOC index by suffix
    fname_lower = f"/{Path(clean).name.lower()}.dds"
    try:
        vfs = db0_vfs.get_global_vfs()
        for k in vfs.entries.keys():
            if k.startswith("textures/") and k.endswith(fname_lower):
                return db0_vfs.ensure_vfs_file(k, vfs)
    except Exception:
        pass
    return None


def load_texture_bytes(tex_rel: str, level_name: str = None) -> tuple[bytes, str] | None:
    """Convert .dds texture to cached PNG/JPEG for fast WebGL loading."""
    cache_key = f"{level_name or ''}:{tex_rel}"
    if cache_key in MEM_TEX_CACHE:
        return MEM_TEX_CACHE[cache_key]

    dds_path = resolve_dds_path(tex_rel, level_name)
    if not dds_path or Image is None:
        return None

    is_detail_tex = ("detail_" in tex_rel.lower()) or ("ground_" in tex_rel.lower()) or ("build_details" in tex_rel.lower())
    safe_name = tex_rel.replace("\\", "_").replace("/", "_").replace(".", "_")
    if is_detail_tex:
        safe_name = f"{level_name or 'base'}_{safe_name}_norm_v4"
    disk_cache = TEXTURE_CACHE_DIR / f"{safe_name}_v6.png"
    if disk_cache.is_file():
        data = disk_cache.read_bytes()
        res = (data, "image/png")
        if len(MEM_TEX_CACHE) < 256:
            MEM_TEX_CACHE[cache_key] = res
        return res

    try:
        im = Image.open(dds_path)
        # Split bands BEFORE resizing so Pillow never premultiplies RGB by DDS Alpha=0!
        bands = im.split()
        if max(im.size) > 1024:
            bands = [b.resize((1024, 1024), Image.Resampling.BILINEAR) for b in bands]
        if ("detail_" in tex_rel.lower()) or ("ground_" in tex_rel.lower()):
            # Preserve real RGB color of ground_grass_02 / detail_grnd_grass / detail_beton_det4
            # and expand contrast (0.5 -> ~0.92 center with strong 0.35..1.0 micro-blade detail)
            # so toggling Detail-Textures ON produces crisp, unmistakable grass blades & concrete grain!
            if len(bands) >= 3:
                r_b, g_b, b_b = bands[0], bands[1], bands[2]
            else:
                r_b = g_b = b_b = bands[0]
            lut_r = [max(55, min(255, int(175 + (v - 118) * 2.25))) for v in range(256)]
            lut_g = [max(65, min(255, int(192 + (v - 112) * 2.35))) for v in range(256)]
            lut_b = [max(45, min(255, int(155 + (v - 95) * 2.15))) for v in range(256)]
            im = Image.merge("RGB", (r_b.point(lut_r), g_b.point(lut_g), b_b.point(lut_b)))
        elif "build_details" in tex_rel.lower():
            # Keep crisp alpha cutout & bright foliage luminance for 3D instanced grass
            if len(bands) >= 4:
                r_b, g_b, b_b, a_b = bands[0], bands[1], bands[2], bands[3]
            else:
                r_b = g_b = b_b = bands[0]
                a_b = Image.new("L", r_b.size, 255)
            lut_rgb = [min(255, int(110 + v * 2.8)) for v in range(256)]
            im = Image.merge("RGBA", (r_b.point(lut_rgb), g_b.point(lut_rgb), b_b.point(lut_rgb), a_b))
        elif any(k in tex_rel.lower() for k in ("trees", "bush", "glas", "barbwire", "setka", "vetk", "list", "kamish", "weed")):
            if len(bands) >= 4:
                im = Image.merge("RGBA", bands[:4])
            elif len(bands) == 3:
                im = Image.merge("RGB", bands[:3])
        else:
            # In X-Ray R2, all structural/prop DDS textures store specular/gloss in Alpha (often 0), NOT transparency!
            # Drop alpha and apply a clean daylight curve so every brick, wood, roof, concrete, vehicle, and prop texture renders opaque and vibrant in WebGL
            lut_bldg = [min(255, int(24 + v * 1.58)) for v in range(256)]
            if len(bands) >= 3:
                im = Image.merge("RGB", (bands[0].point(lut_bldg), bands[1].point(lut_bldg), bands[2].point(lut_bldg)))
            else:
                im = bands[0].point(lut_bldg).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=3)
        data = buf.getvalue()
        try:
            disk_cache.write_bytes(data)
        except Exception:
            pass
        res = (data, "image/png")
        if len(MEM_TEX_CACHE) < 256:
            MEM_TEX_CACHE[cache_key] = res
        return res
    except Exception:
        return None


def parse_Vertex_buffer(ss: bytes, vfmt: int, vcnt: int):
    """Extract positions, normals, and UVs from an X-Ray OGF_VERTICES chunk."""
    stride = (len(ss) - 8) // max(1, vcnt)
    positions = []
    normals = []
    uvs = []

    # Determine offsets inside each vertex according to X-Ray bone.h / FVF structs:
    # - 0x112 (FVF_OGF, stride 32): P(0..12), N(12..24), UV(24..32)
    # - 0x212 (stride 36): P(0..12), N(12..24), T/B/UV -> UV at 28..36
    # - 1W (vfmt in (1, 0x12071980)):
    #     stride 60: P(0..12), N(12..24), T(24..36), B(36..48), UV(48..56), matrix(56..60)
    #     stride 36: P(0..12), N(12..24), UV(24..32), matrix(32..36)
    # - 2W (vfmt in (2, 0x240e3300)):
    #     stride 64: m0,m1(0..4), P(4..16), N(16..28), T(28..40), B(40..52), w(52..56), UV(56..64)
    #     stride 44: m0,m1(0..4), P(4..16), N(16..28), w(28..32), UV(32..40)
    # - 3W (vfmt in (3, 0x36154c80), stride 70):
    #     m[3](0..6), P(6..18), N(18..30), T(30..42), B(42..54), w[2](54..62), UV(62..70)
    # - 4W (vfmt in (4, 0x481c6600), stride 76):
    #     m[4](0..8), P(8..20), N(20..32), T(32..44), B(44..56), w[3](56..68), UV(68..76)
    if vfmt in (2, 0x240E3300) and stride >= 40:
        p_off, n_off, uv_off = 4, 16, (56 if stride == 64 else stride - 8)
    elif vfmt in (3, 0x36154C80) and stride == 70:
        p_off, n_off, uv_off = 6, 18, 62
    elif vfmt in (4, 0x481C6600) and stride == 76:
        p_off, n_off, uv_off = 8, 20, 68
    elif vfmt in (1, 0x12071980) or stride == 60:
        p_off, n_off, uv_off = 0, 12, (48 if stride == 60 else stride - 12)
    elif stride == 32:
        p_off, n_off, uv_off = 0, 12, 24
    else:
        p_off, n_off, uv_off = 0, 12, max(24, stride - 8)

    for v in range(vcnt):
        vo = 8 + v * stride
        if vo + p_off + 12 <= len(ss):
            px, py, pz = struct.unpack_from("<fff", ss, vo + p_off)
            if abs(px) > 10000 or abs(py) > 10000 or abs(pz) > 10000 or px != px:
                px = py = pz = 0.0
            positions.extend([round(px, 4), round(py, 4), round(pz, 4)])
        else:
            positions.extend([0.0, 0.0, 0.0])

        if vo + n_off + 12 <= len(ss):
            nx, ny, nz = struct.unpack_from("<fff", ss, vo + n_off)
            if nx != nx or abs(nx) > 10:
                nx, ny, nz = 0.0, 1.0, 0.0
            normals.extend([round(nx, 3), round(ny, 3), round(nz, 3)])
        else:
            normals.extend([0.0, 1.0, 0.0])

        if vo + uv_off + 8 <= len(ss):
            u, v_coord = struct.unpack_from("<ff", ss, vo + uv_off)
            if u != u or v_coord != v_coord or abs(u) > 100 or abs(v_coord) > 100:
                u = v_coord = 0.0
            uvs.extend([round(u, 4), round(v_coord, 4)])
        else:
            uvs.extend([0.0, 0.0])

    return positions, normals, uvs


def parse_single_mesh_chunks(csub: bytes, idx: int = 0) -> dict | None:
    """Parse one OGF mesh / child chunk into {name, texture, shader, positions, normals, uvs, indices}."""
    so = 0
    tex = ""
    shader = ""
    positions, normals, uvs, indices = [], [], [], []
    while so + 8 <= len(csub):
        scid, scsz = struct.unpack_from("<II", csub, so)
        scid &= 0x7FFFFFFF
        ss = csub[so + 8 : so + 8 + scsz]
        so += 8 + scsz
        if scid == 2:
            parts = ss.split(b"\x00")
            tex = parts[0].decode("cp1251", "ignore") if parts else ""
            shader = parts[1].decode("cp1251", "ignore") if len(parts) > 1 else ""
        elif scid == 3 and len(ss) >= 8:
            vfmt, vcnt = struct.unpack_from("<II", ss, 0)
            positions, normals, uvs = parse_Vertex_buffer(ss, vfmt, vcnt)
        elif scid == 4 and len(ss) >= 4:
            icnt = struct.unpack_from("<I", ss, 0)[0]
            if 4 + icnt * 2 <= len(ss):
                indices = list(struct.unpack_from(f"<{icnt}H", ss, 4))
    if not positions or not indices:
        return None
    return {
        "id": idx,
        "texture": tex.replace("\\", "/"),
        "shader": shader,
        "vertex_count": len(positions) // 3,
        "face_count": len(indices) // 3,
        "positions": positions,
        "normals": normals,
        "uvs": uvs,
        "indices": indices,
    }


def load_ogf_mesh(rel_path: str, level_name: str = None) -> dict:
    """Parse an X-Ray v4 .ogf 3D model into per-submesh positions, normals, UVs, indices, textures & bones."""
    clean = rel_path.replace("\\", "/").strip("/")
    if not clean.lower().endswith(".ogf"):
        clean += ".ogf"
    try:
        db0_vfs.ensure_vfs_file(f"meshes/{clean}")
    except Exception:
        pass

    candidates = [
        ROOT / "meshes" / clean,
        STUDIO_DIR / "exports" / "custom_meshes" / clean,
        UNPACKED_DIR / "meshes" / clean,

    ]
    if level_name:
        lvl_dir = resolve_level_dir(level_name)
        candidates.insert(0, lvl_dir / clean)
        candidates.insert(1, lvl_dir / "meshes" / Path(clean).name)

    path = None
    for c in candidates:
        if c.is_file():
            path = c
            break
    if not path:
        return {"error": f"OGF not found: {rel_path}"}

    data = path.read_bytes()
    off = 0
    children = []
    bones = []
    top_chunks_data = {}

    while off + 8 <= len(data):
        cid, csz = struct.unpack_from("<II", data, off)
        cid &= 0x7FFFFFFF
        sub = data[off + 8 : off + 8 + csz]
        off += 8 + csz
        top_chunks_data[cid] = sub

        if cid == 9:  # OGF_CHILDREN
            coff = 0
            cidx = 0
            while coff + 8 <= len(sub):
                ccid, ccsz = struct.unpack_from("<II", sub, coff)
                csub = sub[coff + 8 : coff + 8 + ccsz]
                coff += 8 + ccsz
                child = parse_single_mesh_chunks(csub, cidx)
                if child:
                    children.append(child)
                    cidx += 1
        elif cid == 13:  # OGF_S_BONE_NAMES
            if len(sub) >= 4:
                bcnt = struct.unpack_from("<I", sub, 0)[0]
                boff = 4
                for _ in range(min(bcnt, 128)):
                    end = sub.find(b"\x00", boff)
                    if end == -1:
                        break
                    bname = sub[boff:end].decode("cp1251", "ignore")
                    boff = end + 1
                    end2 = sub.find(b"\x00", boff)
                    if end2 == -1:
                        break
                    bparent = sub[boff:end2].decode("cp1251", "ignore")
                    boff = end2 + 1 + 60  # skip Fobb (60 bytes)
                    bones.append({"name": bname, "parent": bparent})

    # If simple single-mesh OGF (top-level chunks 2, 3, 4)
    if not children and 3 in top_chunks_data and 4 in top_chunks_data:
        single = parse_single_mesh_chunks(data, 0)
        if single:
            children.append(single)

    # Also build legacy merged arrays for backward compatibility while keeping `children` with full UVs & textures
    all_positions = []
    all_normals = []
    all_uvs = []
    all_indices = []
    textures = []
    for ch in children:
        if ch["texture"]:
            textures.append({"texture": ch["texture"], "shader": ch["shader"]})
        v_offset = len(all_positions) // 3
        all_positions.extend(ch["positions"])
        all_normals.extend(ch["normals"])
        all_uvs.extend(ch["uvs"])
        all_indices.extend([i + v_offset for i in ch["indices"]])

    return {
        "path": rel_path,
        "vertex_count": len(all_positions) // 3,
        "face_count": len(all_indices) // 3,
        "textures": textures[:30],
        "bones": bones,
        "children": children,
        "positions": all_positions,
        "normals": all_normals,
        "uvs": all_uvs,
        "indices": all_indices,
    }


MEM_TERRAIN_RGBA_CACHE = {}


def load_level_terrain_dds(level_name: str):
    """Minimal fallback lookup for CFORM vertex colors (terrain UV splat is served via build_level_terrain_splat_png)."""
    return None


def open_dds_fast(dds_path: Path) -> Image.Image:
    """Fast C-buffer reader for uncompressed 32-bit BGRA/RGBA DDS textures (4096x4096 67.1MB loads in 12ms instead of 35s in Pillow's Python loop)."""
    with open(dds_path, "rb") as f:
        hdr = f.read(128)
        if len(hdr) == 128 and hdr[:4] == b"DDS ":
            _, _, _, h, w, _, _, _ = struct.unpack_from("<4s7I", hdr, 0)
            _, pf_flags, fourcc, bit_cnt, r_mask, g_mask, b_mask, a_mask = struct.unpack_from("<2I4s5I", hdr, 76)
            if fourcc == b"\x00\x00\x00\x00" and bit_cnt == 32 and w > 0 and h > 0:
                raw_px = f.read(w * h * 4)
                if len(raw_px) == w * h * 4:
                    raw_mode = "BGRA" if b_mask == 0xFF else "RGBA"
                    return Image.frombuffer("RGBA", (w, h), raw_px, "raw", raw_mode, 0, 1)
            elif fourcc == b"\x00\x00\x00\x00" and bit_cnt == 24 and w > 0 and h > 0:
                raw_px = f.read(w * h * 3)
                if len(raw_px) == w * h * 3:
                    raw_mode = "BGR" if b_mask == 0xFF else "RGB"
                    return Image.frombuffer("RGB", (w, h), raw_px, "raw", raw_mode, 0, 1)
    return Image.open(dds_path)

def build_level_terrain_splat_png(level_name: str) -> tuple[bytes, str] | None:
    """
    Authentic X-Ray Engine Terrain Base + Mask Baker (`shaders/r3/deffer_impl_flat.ps`):
      Splits `textures/terrain/terrain_*_mask.dds` BEFORE resizing (preventing Pillow RGBA alpha=0 premultiplication),
      inpaints only exact DXT5 alpha=0 zero holes (p <= 2) in `levels/<level>/terrain/terrain_*.dds` while preserving
      all authentic dark building footprints, ditches, road wear, and topographic shading at 2048x2048 resolution.
    """
    cache_dir = Path("/tmp/anomaly_studio_dds_cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"terrain_splat_{level_name}.png"
    if cache_file.is_file() and cache_file.stat().st_size > 1024:
        return (cache_file.read_bytes(), "image/png")

    terrain_dir = resolve_level_dir(level_name) / "terrain"
    dds_candidates = [
        f for f in sorted(terrain_dir.glob("terrain_*.dds"))
        if not f.name.endswith("_lm.dds") and "mask" not in f.name and "ghost" not in f.name
    ] if terrain_dir.is_dir() else []

    if not dds_candidates:
        # [ISSUE-03] Clean concrete/bunker fallback texture for the 10 underground/indoor levels (e.g. l04u_labx18, labx8)
        from PIL import Image
        import io
        ug_cache = cache_dir / "terrain_splat__underground_fallback.png"
        if ug_cache.is_file() and ug_cache.stat().st_size > 512:
            data = ug_cache.read_bytes()
            cache_file.write_bytes(data)
            return (data, "image/png")
        im_ug = Image.new("RGB", (512, 512), (82, 84, 80))
        buf = io.BytesIO()
        im_ug.save(buf, format="PNG", optimize=False)
        data = buf.getvalue()
        ug_cache.write_bytes(data)
        cache_file.write_bytes(data)
        return (data, "image/png")

    dds_file = dds_candidates[0]
    try:
        from PIL import Image, ImageChops, ImageEnhance, ImageFilter
        import io
        im_base = open_dds_fast(dds_file)
        # [ISSUE-02] Downsample immediately if 4096x4096 (67.1 MB zaton/pripyat) BEFORE splitting/filtering
        if im_base.size != (2048, 2048):
            im_base = im_base.resize((2048, 2048), Image.Resampling.BILINEAR)
        b_bands = im_base.split()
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
            pass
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
                sr, sg, sb = viewer_payload.rgb_channel_means(rgb)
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
            if im_mask.size != (2048, 2048):
                im_mask = im_mask.resize((2048, 2048), Image.Resampling.BILINEAR)
            mb = im_mask.split()
            mr = mb[0].filter(ImageFilter.GaussianBlur(1.5))
            mg = (mb[1] if len(mb) > 1 else Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))
            mbl = (mb[2] if len(mb) > 2 else Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))
            ma = (mb[3] if len(mb) > 3 else Image.new("L", (2048, 2048), 0)).filter(ImageFilter.GaussianBlur(1.5))

            blend = det_r
            w_earth = mbl.point(lambda p: min(255, int(p * 1.45)))
            blend = Image.composite(det_b, blend, w_earth)
            # Combine mask alpha (mud) + building/tree dark footprints so areas around houses are earthy/muddy like CoP SDK!
            w_mud = ImageChops.lighter(ma.point(lambda p: min(255, int(p * 1.45))), footprint_w)
            blend = Image.composite(det_a, blend, w_mud)
            w_asph = mg.point(lambda p: min(255, int(p * 1.55)))
            blend = Image.composite(det_g, blend, w_asph)
        else:
            blend = Image.composite(det_a, det_r, footprint_w)

        macro_rgb = Image.merge("RGB", (macro_l, macro_l, macro_l))
        out_im = ImageChops.multiply(macro_rgb, blend)
        out_im = ImageEnhance.Brightness(out_im).enhance(1.22)
        out_im = ImageEnhance.Contrast(out_im).enhance(1.12)

        buf = io.BytesIO()
        out_im.save(buf, format="PNG", optimize=False)
        png_bytes = buf.getvalue()
        cache_file.write_bytes(png_bytes)
        return (png_bytes, "image/png")
    except Exception as e:
        print(f"[terrain_splat] error for {level_name}: {e}")
        return None

MEM_LEVEL_GEOM_TEX_LIST = {}

def _remember_level_payload(kind: str, level_name: str, payload: bytes) -> bytes:
    viewer_payload.memory_put(kind, level_name, payload)
    try:
        viewer_payload.write_disk_payload(LEVEL_PAYLOAD_DIR, kind, level_name, payload, max_files=6)
    except OSError as exc:
        print(f"level payload disk cache skipped for {level_name}: {exc}")
    return payload


def _lookup_level_payload(kind: str, level_name: str) -> bytes | None:
    cached = viewer_payload.memory_get(kind, level_name)
    if cached is not None:
        return cached
    try:
        disk = viewer_payload.read_disk_payload(LEVEL_PAYLOAD_DIR, kind, level_name)
    except OSError:
        return None
    if disk is None:
        return None
    viewer_payload.memory_put(kind, level_name, disk)
    return disk


def load_level_geom_binary_payload(level_name: str) -> bytes | None:
    """Extract all static building/structure/prop visuals from level + level.geom with their exact UVs and textures."""
    cached = _lookup_level_payload("geom", level_name)
    if cached is not None:
        return cached
    lvl_dir = resolve_level_dir(level_name)
    lvl_path = lvl_dir / "level"
    geom_path = lvl_dir / "level.geom"
    if not lvl_path.is_file() or not geom_path.is_file() or FAST_CFORM_LIB is None:
        return None
    try:
        data = lvl_path.read_bytes()
        gdata = geom_path.read_bytes()

        off = 0
        shaders = []
        visuals_raw = b""
        while off + 8 <= len(data):
            cid, csz = struct.unpack_from("<II", data, off)
            cid &= 0x7FFFFFFF
            if cid == 2:
                shaders = [s.decode("cp1251", "ignore") for s in data[off + 12 : off + 8 + csz].split(b"\x00")]
            elif cid == 3:
                visuals_raw = data[off + 8 : off + 8 + csz]
            off += 8 + csz

        goff = 0
        vb_slices = []
        vb_uv_offs = []
        ib_slices = []
        sz_map = {0: 4, 1: 8, 2: 12, 3: 16, 4: 4, 5: 4, 6: 4, 7: 8, 8: 4}
        while goff + 8 <= len(gdata):
            gcid, gcsz = struct.unpack_from("<II", gdata, goff)
            gcid &= 0x7FFFFFFF
            sub = gdata[goff + 8 : goff + 8 + gcsz]
            goff += 8 + gcsz
            if gcid == 9:
                cnt = struct.unpack_from("<I", sub, 0)[0]
                pos = 4
                for _ in range(cnt):
                    elems = []
                    while True:
                        stream, offset, vtype, method, usage, u_idx = struct.unpack_from("<HHBBBB", sub, pos)
                        pos += 8
                        if stream == 0xFF:
                            break
                        elems.append((offset, vtype, usage, u_idx))
                    v_cnt = struct.unpack_from("<I", sub, pos)[0]
                    pos += 4
                    stride = sum(sz_map.get(e[1], 4) for e in elems)
                    uv_off = 24
                    for (e_off, e_type, e_usage, e_uidx) in elems:
                        if e_usage == 5 and e_uidx == 0:
                            uv_off = e_off
                            break
                    if stride == 32:
                        vb_slices.append((ctypes.c_uint8 * (v_cnt * 32)).from_buffer_copy(sub, pos))
                    else:
                        vb_slices.append(None)
                    vb_uv_offs.append(uv_off)
                    pos += v_cnt * stride
            elif gcid == 10:
                cnt = struct.unpack_from("<I", sub, 0)[0]
                pos = 4
                for _ in range(cnt):
                    i_cnt = struct.unpack_from("<I", sub, pos)[0]
                    pos += 4
                    ib_slices.append((ctypes.c_uint16 * i_cnt).from_buffer_copy(sub, pos))
                    pos += i_cnt * 2

        voff = 0
        buckets: dict[str, list[tuple[int, int, int, int, int, int, tuple[float, ...] | None]]] = {}
        seen_gcont = set()
        tree_count = 0
        while voff + 8 <= len(visuals_raw):
            vcid, vcsz = struct.unpack_from("<II", visuals_raw, voff)
            vsub = visuals_raw[voff + 8 : voff + 8 + vcsz]
            voff += 8 + vcsz
            soff = 0
            sh_id = 0
            mtype = 0
            gcont = None
            swi_s0 = None
            xform_16 = None
            bbox_6 = None
            while soff + 8 <= len(vsub):
                scid, scsz = struct.unpack_from("<II", vsub, soff)
                scid &= 0x7FFFFFFF
                ssub = vsub[soff + 8 : soff + 8 + scsz]
                soff += 8 + scsz
                if scid == 1 and len(ssub) >= 28:
                    ver, mtype, sh_id = struct.unpack_from("<BBH", ssub, 0)
                    bbox_6 = struct.unpack_from("<6f", ssub, 4)
                elif scid == 6 and len(ssub) >= 28:
                    # OGF_SWIDATA: 4 reserved uint32 + count uint32 + slide_window[0] (offset:uint32, num_tris:uint16, num_verts:uint16)
                    s0_off, s0_nt, s0_nv = struct.unpack_from("<IHH", ssub, 20)
                    if s0_nt > 0:
                        swi_s0 = (s0_off, s0_nt * 3)
                elif scid == 12 and len(ssub) >= 64:
                    xform_16 = struct.unpack_from("<16f", ssub, 0)
                elif scid == 21 and len(ssub) == 24:
                    gcont = struct.unpack_from("<6I", ssub, 0)
            if not gcont or mtype not in (0, 2):
                continue
            if mtype in (2, 11) and swi_s0 is not None and gcont[4] + swi_s0[0] + swi_s0[1] <= len(ib_slices[gcont[3]]):
                gcont = (gcont[0], gcont[1], gcont[2], gcont[3], gcont[4] + swi_s0[0], swi_s0[1])
            if mtype in (7, 11):
                if xform_16 is None:
                    continue
                tx, ty, tz = xform_16[12], xform_16[13], xform_16[14]
                tree_pos_key = (round(tx, 1), round(ty, 1), round(tz, 1))
                in_key_area = (
                    (-265.0 <= tx <= -125.0 and -210.0 <= tz <= -75.0) or
                    (-85.0 <= tx <= 60.0 and 220.0 <= tz <= 360.0) or
                    (-130.0 <= tx <= -20.0 and 100.0 <= tz <= 210.0)
                )
                if not in_key_area:
                    h_val = ((int(round(tx)) * 73856093) ^ (int(round(tz)) * 19349663)) & 0xFFFFFFFF
                    if (h_val % 6) != 0:
                        continue
                dedup_key = (gcont, tree_pos_key)
                if dedup_key in seen_gcont:
                    continue
                seen_gcont.add(dedup_key)
                if bbox_6 is not None:
                    # Transform local bbox center/extents by xform_16 translation + approximate scale
                    sx = (xform_16[0]**2 + xform_16[1]**2 + xform_16[2]**2) ** 0.5
                    sy = (xform_16[4]**2 + xform_16[5]**2 + xform_16[6]**2) ** 0.5
                    sz = (xform_16[8]**2 + xform_16[9]**2 + xform_16[10]**2) ** 0.5
                    bbox_6 = (
                        tx + bbox_6[0] * sx, ty + bbox_6[1] * sy, tz + bbox_6[2] * sz,
                        tx + bbox_6[3] * sx, ty + bbox_6[4] * sy, tz + bbox_6[5] * sz,
                    )
            else:
                if gcont in seen_gcont:
                    continue
                seen_gcont.add(gcont)
            if gcont[0] >= len(vb_slices) or vb_slices[gcont[0]] is None or (gcont[1] + gcont[2]) * 32 > len(vb_slices[gcont[0]]) or gcont[3] >= len(ib_slices) or (gcont[4] + gcont[5]) > len(ib_slices[gcont[3]]):
                continue
            sh_str = shaders[sh_id] if sh_id < len(shaders) else ""
            if "/" not in sh_str:
                continue
            base_tex = sh_str.split("/", 1)[1].split(",")[0].replace("\\", "/").strip()
            low = base_tex.lower()
            if any(k in low for k in ("terrain", "fake", "glow", "fx_", "sky", "water", "forrestwall", "antennatrees")):
                continue
            buckets.setdefault(base_tex, []).append((gcont[0], gcont[1], gcont[2], gcont[3], gcont[4], gcont[5], xform_16 if mtype in (7, 11) else None, bbox_6))

        ordered_tex = sorted(buckets.keys(), key=lambda t: -sum(g[5] for g in buckets[t]))
        all_draws = []
        groups_meta = []
        cur_idx = 0
        total_v = 0
        total_i = 0
        zero_xform = (ctypes.c_float * 16)(*([0.0] * 16))
        for t_idx, tex in enumerate(ordered_tex[:256]):
            glist = buckets[tex]
            grp_i = sum(g[5] for g in glist)
            grp_v = sum(g[2] for g in glist)
            draws_meta = []
            grp_start_idx = cur_idx
            for g in glist:
                d_start = cur_idx
                d_cnt = g[5]
                cur_idx += d_cnt
                total_v += g[2]
                total_i += d_cnt
                bb = [round(float(x), 2) for x in g[7]] if g[7] else None
                draws_meta.append([d_start, d_cnt, g[1], g[2]] + (bb if bb else [0,0,0,0,0,0]))
                xf = g[6]
                if xf is not None:
                    xf_arr = (ctypes.c_float * 16)(*xf)
                    all_draws.append(_GeomDrawSpec(g[0], g[1], g[2], g[3], g[4], g[5], t_idx, 1, xf_arr))
                else:
                    all_draws.append(_GeomDrawSpec(g[0], g[1], g[2], g[3], g[4], g[5], t_idx, 0, zero_xform))
            t_low = tex.lower()
            is_alpha = any(k in t_low for k in ("bushes", "frond", "spruce", "pine", "birch", "poplar", "oak", "fuflo", "vetka", "setka", "rabica", "kamish", "ivy", "leaf")) and not any(k in t_low for k in ("bark", "spil", "cap"))
            groups_meta.append({"tex": tex, "start": grp_start_idx, "count": grp_i, "tile_idx": t_idx, "alpha": is_alpha, "draws": draws_meta})
        MEM_LEVEL_GEOM_TEX_LIST[level_name] = ordered_tex[:256]

        n_vb = len(vb_slices)
        n_ib = len(ib_slices)
        vb_ptr_arr = (ctypes.c_void_p * n_vb)(*[ctypes.cast(b, ctypes.c_void_p) if b is not None else 0 for b in vb_slices])
        uv_off_arr = (ctypes.c_uint32 * n_vb)(*vb_uv_offs)
        ib_ptr_arr = (ctypes.c_void_p * n_ib)(*[ctypes.cast(b, ctypes.c_void_p) for b in ib_slices])
        draws_arr = (_GeomDrawSpec * len(all_draws))(*all_draws)

        out_pos = (ctypes.c_float * (total_v * 3))()
        out_norm = (ctypes.c_float * (total_v * 3))()
        out_uv = (ctypes.c_float * (total_v * 2))()
        out_tile = (ctypes.c_float * (total_v * 2))()
        out_idx = (ctypes.c_uint32 * total_i)()
        v_tot = ctypes.c_uint32()
        i_tot = ctypes.c_uint32()

        FAST_CFORM_LIB.extract_level_geom_draws(
            vb_ptr_arr, uv_off_arr, ib_ptr_arr,
            draws_arr, len(all_draws),
            out_pos, out_norm, out_uv, out_tile, out_idx,
            ctypes.byref(v_tot), ctypes.byref(i_tot)
        )

        json_bytes = json.dumps(groups_meta).encode("utf-8")
        pad = (4 - (len(json_bytes) & 3)) & 3
        if pad:
            json_bytes += b" " * pad
        hdr = struct.pack("<IIII", 0x324F4547, v_tot.value, i_tot.value, len(json_bytes))
        payload = (
            hdr
            + json_bytes
            + bytes(out_pos)[: v_tot.value * 12]
            + bytes(out_norm)[: v_tot.value * 12]
            + bytes(out_uv)[: v_tot.value * 8]
            + bytes(out_tile)[: v_tot.value * 8]
            + bytes(out_idx)[: i_tot.value * 4]
        )
        return _remember_level_payload("geom", level_name, payload)
    except Exception as exc:
        print("load_level_geom_binary_payload error:", exc)
        return None



def build_level_geom_atlas_png(level_name: str) -> tuple[bytes, str] | None:
    """Build a 2048x2048 16x16 texture atlas containing up to 256 exact DDS building/prop textures for this level."""
    cache_key = f"level_geom_atlas_v8:{level_name}"
    if cache_key in MEM_TEX_CACHE:
        return MEM_TEX_CACHE[cache_key]
    disk_cache = TEXTURE_CACHE_DIR / f"level_geom_atlas_v8_{level_name.replace(':', '_')}.png"
    if disk_cache.is_file():
        data = disk_cache.read_bytes()
        res = (data, "image/png")
        MEM_TEX_CACHE[cache_key] = res
        return res
    if Image is None:
        return None
    try:
        if level_name not in MEM_LEVEL_GEOM_TEX_LIST:
            load_level_geom_binary_payload(level_name)
        tex_list = MEM_LEVEL_GEOM_TEX_LIST.get(level_name, [])
        if not tex_list:
            return None
        TILE = 128
        GRID = 16
        atlas = Image.new("RGBA", (TILE * GRID, TILE * GRID), (150, 146, 138, 255))
        lut_bright = [min(255, int(v * 1.38 + 10)) for v in range(256)]
        lut_ident = list(range(256))
        for idx, tex_rel in enumerate(tex_list[:256]):
            col = idx & 15
            row = idx >> 4
            clean = tex_rel.replace("\\", "/").strip("/")
            if clean.lower().endswith(".dds"):
                clean = clean[:-4]
            t_low = clean.lower()
            is_alpha = any(k in t_low for k in ("bushes", "frond", "spruce", "pine", "birch", "poplar", "oak", "fuflo", "vetka", "setka", "rabica", "kamish", "ivy", "leaf")) and not any(k in t_low for k in ("bark", "spil", "cap"))
            p = resolve_dds_path(clean, level_name) or (UNPACKED_DIR / "textures" / f"{clean}.dds")
            tile_im = None
            if p.is_file():
                try:
                    raw = p.read_bytes()
                    dh, dw, dpitch, ddepth, dmips = struct.unpack_from("<IIIII", raw, 12)
                    fourcc = raw[84:88]
                    if fourcc in (b"DXT1", b"DXT3", b"DXT5") and dmips > 1 and dw > TILE and dh > TILE:
                        bsz = 8 if fourcc == b"DXT1" else 16
                        off = 128
                        cw, ch = dw, dh
                        m = 0
                        while cw > TILE and ch > TILE and m < dmips - 1:
                            off += max(1, cw // 4) * max(1, ch // 4) * bsz
                            cw //= 2
                            ch //= 2
                            m += 1
                        mlen = max(1, cw // 4) * max(1, ch // 4) * bsz
                        if off + mlen <= len(raw):
                            hdr = bytearray(raw[:128])
                            struct.pack_into("<IIIII", hdr, 12, ch, cw, mlen, 0, 1)
                            tile_im = Image.open(io.BytesIO(bytes(hdr) + raw[off : off + mlen])).convert("RGBA" if is_alpha else "RGB")
                    if tile_im is None:
                        tile_im = open_dds_fast(p).convert("RGBA" if is_alpha else "RGB")
                except Exception:
                    tile_im = None
            if tile_im is not None:
                if tile_im.size != (TILE, TILE):
                    tile_im = tile_im.resize((TILE, TILE), Image.Resampling.BILINEAR)
                if is_alpha:
                    tile_im = tile_im.convert("RGBA").point(lut_bright * 3 + lut_ident)
                else:
                    tile_im = tile_im.convert("RGB").point(lut_bright * 3).convert("RGBA")
                atlas.paste(tile_im, (col * TILE, row * TILE))
        buf = io.BytesIO()
        atlas.save(buf, format="PNG", compress_level=2)
        png_bytes = buf.getvalue()
        try:
            disk_cache.write_bytes(png_bytes)
        except Exception:
            pass
        res = (png_bytes, "image/png")
        MEM_TEX_CACHE[cache_key] = res
        return res
    except Exception as exc:
        print("build_level_geom_atlas_png warning:", exc)
        return None


def load_cform_binary_payload(level_name: str) -> bytes | None:
    cached = _lookup_level_payload("cform", level_name)
    if cached is not None:
        return cached
    payload = _build_cform_binary_payload(level_name)
    if payload is None:
        return None
    return _remember_level_payload("cform", level_name, payload)


def _build_cform_binary_payload(level_name: str) -> bytes | None:
    cform_path = resolve_level_dir(level_name) / "level.cform"
    if not cform_path.is_file() or FAST_CFORM_LIB is None:
        return None
    raw_cform = cform_path.read_bytes()
    if len(raw_cform) < 36:
        return None
    version, vertcount, facecount = struct.unpack_from("<III", raw_cform, 0)
    min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from("<ffffff", raw_cform, 12)
    bbox = (min_x, min_y, min_z, max_x, max_y, max_z)

    verts_bytes_len = vertcount * 12
    faces_bytes_len = facecount * 16
    if 36 + verts_bytes_len + faces_bytes_len > len(raw_cform):
        return None

    in_verts = (ctypes.c_float * (vertcount * 3)).from_buffer_copy(raw_cform, 36)
    in_faces = (ctypes.c_uint8 * faces_bytes_len).from_buffer_copy(raw_cform, 36 + verts_bytes_len)

    out_verts = (ctypes.c_float * (vertcount * 3))()
    out_colors = (ctypes.c_float * (vertcount * 3))()
    out_indices = (ctypes.c_uint32 * (facecount * 3))()
    out_tri_mats = (ctypes.c_uint16 * facecount)()
    out_tri_sectors = (ctypes.c_uint16 * facecount)()
    out_cat_counts = (ctypes.c_uint32 * 6)()

    dds_info = load_level_terrain_dds(level_name)
    if dds_info:
        dds_bytes, dds_w, dds_h, dds_fourcc = dds_info
        dds_buf = (ctypes.c_uint8 * len(dds_bytes)).from_buffer_copy(dds_bytes)
        dds_len = len(dds_bytes)
    else:
        dds_buf = None
        dds_len = dds_w = dds_h = dds_fourcc = 0

    rc = FAST_CFORM_LIB.build_cform_multilayer(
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

    out_hdr = struct.pack(
        "<IIIffffffIIIIII",
        0x4D524643,
        vertcount,
        rc,
        *bbox,
        out_cat_counts[0],
        out_cat_counts[1],
        out_cat_counts[2],
        out_cat_counts[3],
        out_cat_counts[4],
        out_cat_counts[5],
    )
    return (
        out_hdr
        + bytes(out_verts)
        + bytes(out_colors)
        + bytes(out_indices)[: rc * 12]
        + bytes(out_tri_mats)[: rc * 2]
        + bytes(out_tri_sectors)[: rc * 2]
    )


MEM_AI_RAW_CACHE = {}


def _get_level_ai_raw(level_name: str, addon_id: str = None):
    ai_path = resolve_level_dir(level_name, addon_id) / "level.ai"
    if not ai_path.is_file():
        return None
    key = str(ai_path)
    if key in MEM_AI_RAW_CACHE:
        return MEM_AI_RAW_CACHE[key]
    data = ai_path.read_bytes()
    if len(data) < 56:
        return None
    if len(MEM_AI_RAW_CACHE) >= 8:
        MEM_AI_RAW_CACHE.clear()
    MEM_AI_RAW_CACHE[key] = data
    return data


def load_ai_point_cloud(level_name: str, max_nodes: int = 25000, addon_id: str = None) -> dict:
    """Sample 3D positions from level.ai to render the AI Navigation Mesh in 3D."""
    data = _get_level_ai_raw(level_name, addon_id)
    if data is None:
        return {"error": f"level.ai not found for {level_name}"}

    version, vertex_count, cell_size, factor_y, min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from(
        "<IIffffffff", data, 0
    )
    if vertex_count == 0:
        return {"error": "Empty level.ai"}

    rec_size = (len(data) - 56) // vertex_count
    if rec_size not in (21, 23, 25):
        rec_size = 25 if version == 13 else (21 if version <= 8 else 23)
    pxz_off = 19 if rec_size == 25 else (rec_size - 5)
    row_length = int((max_z - min_z) / cell_size + 1.5001)

    step = max(1, vertex_count // max_nodes)
    positions = []
    covers = []
    raw = memoryview(data)[56:]

    for idx in range(0, vertex_count, step):
        off = idx * rec_size
        if off + rec_size > len(raw):
            break
        if rec_size == 25:
            packed_xz = struct.unpack_from("<I", raw, off + 19)[0]
            packed_y = struct.unpack_from("<H", raw, off + 23)[0]
        else:
            b0, b1, b2, b3, b4 = raw[off + pxz_off : off + pxz_off + 5]
            packed_xz = b0 | (b1 << 8) | (b2 << 16)
            packed_y = b3 | (b4 << 8)
        row = packed_xz // row_length
        col = packed_xz % row_length
        x = min_x + row * cell_size
        z = min_z + col * cell_size
        y = min_y + (packed_y / 65535.0) * factor_y
        cov_off = 12 if rec_size >= 23 else 10
        cov_raw = struct.unpack_from("<H", raw, off + cov_off)[0]
        c_avg = ((cov_raw & 0xF) + ((cov_raw >> 4) & 0xF) + ((cov_raw >> 8) & 0xF) + ((cov_raw >> 12) & 0xF)) / 60.0
        positions.extend([round(x, 2), round(y, 2), round(z, 2)])
        covers.append(round(c_avg, 2))

    return {
        "level": level_name,
        "version": version,
        "total_nodes": vertex_count,
        "sampled_nodes": len(positions) // 3,
        "cell_size": round(cell_size, 4),
        "aabb_min": [round(min_x, 2), round(min_y, 2), round(min_z, 2)],
        "aabb_max": [round(max_x, 2), round(max_y, 2), round(max_z, 2)],
        "positions": positions,
        "covers": covers,
    }



_GAME_GRAPH_GVID_CACHE = None

def lookup_exact_game_vertex_id(level_name: str, qx: float, qy: float, qz: float) -> dict:
    global _GAME_GRAPH_GVID_CACHE
    if _GAME_GRAPH_GVID_CACHE is None:
        gg_path = (STUDIO_DIR / "index" / "game_graph_gvids.json") if (STUDIO_DIR / "index" / "game_graph_gvids.json").is_file() else (INDEX_DIR / "game_graph_gvids.json")
        if gg_path.is_file():
            try:
                _GAME_GRAPH_GVID_CACHE = json.loads(gg_path.read_text()).get("by_level", {})
            except Exception:
                _GAME_GRAPH_GVID_CACHE = {}
        else:
            _GAME_GRAPH_GVID_CACHE = {}
    verts = _GAME_GRAPH_GVID_CACHE.get(level_name, [])
    if not verts:
        return {"game_vertex_id": 0, "gvid_min": 0, "gvid_max": 0}
    best_v = min(verts, key=lambda v: (v["local_pos"][0] - qx)**2 + (v["local_pos"][1] - qy)**2 + (v["local_pos"][2] - qz)**2)
    return {
        "game_vertex_id": int(best_v["gvid"]),
        "gvid_min": int(verts[0]["gvid"]),
        "gvid_max": int(verts[-1]["gvid"]),
        "gvid_pos": best_v["local_pos"],
    }

def find_nearest_ai_node(level_name: str, qx: float, qy: float, qz: float, addon_id: str = None) -> dict:
    """Find the closest level_vertex_id in level.ai (v8/v9/v10/v13) to world position (qx, qy, qz)."""
    data = _get_level_ai_raw(level_name, addon_id)
    if data is None:
        return {"error": f"level.ai not found for {level_name}", "level": level_name}

    version, vertex_count, cell_size, factor_y, min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from(
        "<IIffffffff", data, 0
    )
    if vertex_count == 0:
        return {"error": f"Empty level.ai for {level_name}", "level": level_name}

    rec_size = (len(data) - 56) // vertex_count
    if rec_size not in (21, 23, 25):
        rec_size = 25 if version == 13 else (21 if version <= 8 else 23)
    row_length = int((max_z - min_z) / cell_size + 1.5001)
    nodes_bytes = data[56:]

    if FAST_CFORM_LIB is not None and hasattr(FAST_CFORM_LIB, "find_nearest_ai_node"):
        out_pos = (ctypes.c_float * 3)()
        out_dist = ctypes.c_float()
        best_id = int(
            FAST_CFORM_LIB.find_nearest_ai_node(
                nodes_bytes,
                vertex_count,
                rec_size,
                row_length,
                cell_size,
                factor_y,
                min_x,
                min_y,
                min_z,
                float(qx),
                float(qy),
                float(qz),
                out_pos,
                ctypes.byref(out_dist),
            )
        )
        return {
            "level_vertex_id": best_id,
            "distance": round(float(out_dist.value), 4),
            "node_pos": [round(float(out_pos[0]), 4), round(float(out_pos[1]), 4), round(float(out_pos[2]), 4)],
            "level": level_name,
            **lookup_exact_game_vertex_id(level_name, qx, qy, qz),
        }

    # Python binary search + neighborhood fallback (since NodeCompressed array is sorted by packed_xz)
    pxz_off = 19 if rec_size == 25 else (rec_size - 5)
    inv_65535 = factor_y / 65535.0
    best_id = 0
    best_d2 = 1e30
    best_pos = [0.0, 0.0, 0.0]

    for i in range(vertex_count):
        off = i * rec_size + pxz_off
        b0, b1, b2, b3, b4 = nodes_bytes[off : off + 5]
        packed_xz = b0 | (b1 << 8) | (b2 << 16)
        packed_y = b3 | (b4 << 8)
        row = packed_xz // row_length
        col = packed_xz % row_length
        nx = min_x + row * cell_size
        nz = min_z + col * cell_size
        dx = nx - qx
        dz = nz - qz
        d2_xz = dx * dx + dz * dz
        if d2_xz >= best_d2:
            continue
        ny = min_y + packed_y * inv_65535
        dy = ny - qy
        d2 = d2_xz + dy * dy
        if d2 < best_d2:
            best_d2 = d2
            best_id = i
            best_pos = [round(nx, 4), round(ny, 4), round(nz, 4)]

    return {
        "level_vertex_id": best_id,
        "distance": round(best_d2 ** 0.5, 4),
        "node_pos": best_pos,
        "level": level_name,
    }





def list_levels() -> dict:
    """Return the indexed Anomaly 1.5.3 level names."""
    rows = LEVELS_SUMMARY if isinstance(LEVELS_SUMMARY, list) else []
    levels = []
    limit = min(len(rows), MAX_LEVELS)
    for index in range(limit):
        item = rows[index]
        if not isinstance(item, dict):
            continue
        name = str(item.get("level") or "").strip()
        if not name:
            continue
        levels.append({
            "level": name,
            "cform": item.get("cform") or {},
            "ai": item.get("ai") or {},
        })
    assert len(levels) <= MAX_LEVELS
    return {"ok": True, "count": len(levels), "levels": levels}


def _read_spawn_json(path: Path):
    if not path.is_file() or path.stat().st_size <= 4:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data


def load_level_spawns(level_name: str) -> dict:
    """Load pre-indexed spawns and patrols for one level."""
    token = str(level_name or "").replace(":", "_").strip()
    if not token or len(token) > 80 or "/" in token or ".." in token:
        return {"ok": False, "level": token, "spawns": [], "patrols": []}
    file_key = token
    spawns = []
    candidates = (
        SPAWNS_CACHE_DIR / f"{file_key}_spawns.json",
        SPAWNS_PARSED_DIR / f"{file_key}_spawns.json",
    )
    checked = 0
    for cand in candidates:
        if checked >= MAX_SPAWN_FILES:
            break
        checked += 1
        parsed = _read_spawn_json(cand)
        if isinstance(parsed, list) and parsed:
            spawns = parsed
            break
    patrol_path = SPAWNS_PARSED_DIR / f"{file_key}_patrols.json"
    if not patrol_path.is_file():
        patrol_path = SPAWNS_CACHE_DIR / f"{file_key}_patrols.json"
    patrols = _read_spawn_json(patrol_path)
    if isinstance(patrols, dict):
        patrols = list(patrols.values())
    if not isinstance(patrols, list):
        patrols = []
    return {"ok": True, "level": token, "spawns": spawns, "patrols": patrols}
