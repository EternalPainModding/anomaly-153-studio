"""X-Ray OGF model parsing (vertex buffers, submeshes, bones).

Extracted verbatim from server.py (Phase 1 backend split); server.py
re-exports these names.
"""
from __future__ import annotations

import logging
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db0_vfs  # noqa: E402
from studio_context import (  # noqa: E402
    ROOT,
    STUDIO_DIR,
    UNPACKED_DIR,
    _contained,
    resolve_level_dir,
)

logger = logging.getLogger(__name__)

# Caps for untrusted OGF data: a crafted header must not force
# multi-GB allocations or an effectively endless vertex loop.
MAX_OGF_FILE_BYTES = 256 * 1024 * 1024
MAX_OGF_VERTICES_PER_MESH = 2_000_000
MAX_OGF_INDICES_PER_MESH = 6_000_000
MAX_OGF_CHILDREN = 1024
MAX_OGF_TOTAL_VERTICES = 8_000_000
MAX_OGF_TOTAL_INDICES = 24_000_000
_MIN_VERTEX_STRIDE = 32  # smallest real FVF layout (P+N+UV)


def parse_Vertex_buffer(ss: bytes, vfmt: int, vcnt: int):
    """Extract positions, normals, and UVs from an X-Ray OGF_VERTICES chunk."""
    # vcnt is attacker-controlled: validate against the actual chunk
    # length and an absolute cap BEFORE looping/allocating.  The old
    # code looped vcnt (up to 0xFFFFFFFF) times over a tiny chunk.
    if (
        vcnt <= 0
        or vcnt > MAX_OGF_VERTICES_PER_MESH
        or len(ss) < 8
        or vcnt > (len(ss) - 8) // _MIN_VERTEX_STRIDE
    ):
        logger.warning(
            "Rejecting OGF vertex buffer: vcnt=%r chunk_len=%d", vcnt, len(ss)
        )
        return [], [], []
    stride = (len(ss) - 8) // vcnt
    if stride < _MIN_VERTEX_STRIDE or stride > 256:
        logger.warning("Rejecting OGF vertex buffer: implausible stride %d", stride)
        return [], [], []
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
            if not (math.isfinite(px) and math.isfinite(py) and math.isfinite(pz)) or abs(px) > 10000 or abs(py) > 10000 or abs(pz) > 10000:
                px = py = pz = 0.0
            positions.extend([round(px, 4), round(py, 4), round(pz, 4)])
        else:
            positions.extend([0.0, 0.0, 0.0])

        if vo + n_off + 12 <= len(ss):
            nx, ny, nz = struct.unpack_from("<fff", ss, vo + n_off)
            if not (math.isfinite(nx) and math.isfinite(ny) and math.isfinite(nz)) or abs(nx) > 10 or abs(ny) > 10 or abs(nz) > 10:
                nx, ny, nz = 0.0, 1.0, 0.0
            normals.extend([round(nx, 3), round(ny, 3), round(nz, 3)])
        else:
            normals.extend([0.0, 1.0, 0.0])

        if vo + uv_off + 8 <= len(ss):
            u, v_coord = struct.unpack_from("<ff", ss, vo + uv_off)
            if not (math.isfinite(u) and math.isfinite(v_coord)) or abs(u) > 100 or abs(v_coord) > 100:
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
        if scsz > len(csub) - so - 8:
            logger.warning("Truncated OGF subchunk id=%d size=%d", scid, scsz)
            break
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
            if icnt > MAX_OGF_INDICES_PER_MESH or 4 + icnt * 2 > len(ss):
                logger.warning("Rejecting OGF index buffer: icnt=%r chunk_len=%d", icnt, len(ss))
                indices = []
            else:
                indices = list(struct.unpack_from(f"<{icnt}H", ss, 4))
    if not positions or not indices:
        return None
    # Drop triangles referencing vertices that do not exist instead
    # of handing OOB indices to the renderer.
    vcount = len(positions) // 3
    indices = [
        indices[i + k]
        for i in range(0, len(indices) - 2, 3)
        for k in range(3)
        if indices[i] < vcount and indices[i + 1] < vcount and indices[i + 2] < vcount
    ]
    if not indices:
        logger.warning("OGF mesh %d: all indices out of range (vcount=%d)", idx, vcount)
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
        # Paket AQ: was silent -- a VFS failure then read as
        # "model missing" with no trace of the real cause.
        logger.warning("ensure_vfs_file failed for meshes/%s",
                       clean, exc_info=True)

    candidates = [
        _contained(ROOT / "meshes", clean),
        _contained(STUDIO_DIR / "exports" / "custom_meshes", clean),
        _contained(UNPACKED_DIR / "meshes", clean),
    ]
    if level_name:
        lvl_dir = resolve_level_dir(level_name)
        candidates.insert(0, _contained(lvl_dir, clean))
        candidates.insert(1, _contained(lvl_dir / "meshes", Path(clean).name))

    path = None
    for c in candidates:
        if c is not None and c.is_file():
            path = c
            break
    if not path:
        return {"error": f"OGF not found: {rel_path}"}

    try:
        file_size = path.stat().st_size
    except OSError:
        return {"error": f"OGF not readable: {rel_path}"}
    if file_size > MAX_OGF_FILE_BYTES:
        return {"error": f"OGF too large ({file_size} bytes > {MAX_OGF_FILE_BYTES}): {rel_path}"}
    data = path.read_bytes()
    if len(data) > MAX_OGF_FILE_BYTES:
        return {"error": f"OGF too large: {rel_path}"}
    off = 0
    children = []
    bones = []
    top_chunks_data = {}

    while off + 8 <= len(data):
        cid, csz = struct.unpack_from("<II", data, off)
        cid &= 0x7FFFFFFF
        if csz > len(data) - off - 8:
            logger.warning("Truncated OGF chunk id=%d size=%d in %s", cid, csz, rel_path)
            break
        sub = data[off + 8 : off + 8 + csz]
        off += 8 + csz
        top_chunks_data[cid] = sub

        if cid == 9:  # OGF_CHILDREN
            coff = 0
            cidx = 0
            while coff + 8 <= len(sub):
                if len(children) >= MAX_OGF_CHILDREN:
                    logger.warning("OGF child cap reached in %s", rel_path)
                    break
                ccid, ccsz = struct.unpack_from("<II", sub, coff)
                if ccsz > len(sub) - coff - 8:
                    logger.warning("Truncated OGF child chunk size=%d in %s", ccsz, rel_path)
                    break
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

    if not children:
        # Honest error instead of a 200 with empty geometry.
        return {"error": f"OGF contains no parseable mesh: {rel_path}"}
    total_v = sum(ch["vertex_count"] for ch in children)
    total_i = sum(len(ch["indices"]) for ch in children)
    if total_v > MAX_OGF_TOTAL_VERTICES or total_i > MAX_OGF_TOTAL_INDICES:
        return {"error": f"OGF geometry too large ({total_v} verts, {total_i} indices): {rel_path}"}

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
        # Paket AQ: cap was silent -- name the total so a model
        # with >30 submesh textures does not look complete.
        "textures": textures[:30],
        "textures_total": len(textures),
        "textures_truncated": len(textures) > 30,
        "bones": bones,
        "children": children,
        "positions": all_positions,
        "normals": all_normals,
        "uvs": all_uvs,
        "indices": all_indices,
    }
