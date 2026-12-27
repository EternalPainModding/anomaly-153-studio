"""Static level geometry: level/level.geom extraction and texture atlas.

Extracted verbatim from server.py (Phase 1 backend split); server.py
re-exports these names.
"""
from __future__ import annotations

import ctypes
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import io
import json
import logging
import math
import os
import struct
import hashlib
import sys
import threading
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


def _shader_base_texture(shader_line: str) -> str | None:
    """Diffuse texture path from a level FSL shader string.

    Entries look like ``renderer\\shader,levels\\jupiter\\wall`` or
    ``effects/water,levels/foo/tex``.  The old ``/``-only split dropped
    Windows-style shader tables on large levels, leaving level.geom
    without buckets → untextured clay in the viewport."""
    if not shader_line:
        return None
    norm = shader_line.replace("\\", "/")
    if "/" not in norm:
        return None
    base_tex = norm.split("/", 1)[1].split(",")[0].strip().strip("/")
    return base_tex or None


def _level_geom_cache_key(level_name: str) -> tuple | None:
    """Mount + level/geom file identity for geometry payload cache keys."""
    lvl_dir = resolve_level_dir(level_name)
    lvl_path = lvl_dir / "level"
    geom_path = lvl_dir / "level.geom"
    if not lvl_path.is_file() or not geom_path.is_file():
        return None
    try:
        lst = lvl_path.stat()
        gst = geom_path.stat()
    except OSError:
        return None
    return (
        level_name,
        _atlas_mount_token(),
        str(lvl_path),
        lst.st_mtime_ns,
        lst.st_size,
        str(geom_path),
        gst.st_mtime_ns,
        gst.st_size,
    )


def geom_cache_get(level_name: str) -> bytes | None:
    key = _level_geom_cache_key(level_name)
    if key is None:
        return None
    with _GEOM_CACHE_LOCK:
        payload = MEM_LEVEL_GEOM_CACHE.get(key)
        if payload is not None:
            MEM_LEVEL_GEOM_CACHE.move_to_end(key)
        return payload


def geom_cache_put(level_name: str, payload: bytes,
                   budget: int = MAX_GEOM_CACHE_BYTES) -> bool:
    """Cache *payload* under a total byte budget, evicting LRU first.

    A single payload larger than the budget is not cached (it is
    still returned to the caller); returns True when cached."""
    key = _level_geom_cache_key(level_name)
    if key is None:
        return False
    with _GEOM_CACHE_LOCK:
        if len(payload) > budget:
            MEM_LEVEL_GEOM_CACHE.pop(key, None)
            return False
        MEM_LEVEL_GEOM_CACHE[key] = payload
        MEM_LEVEL_GEOM_CACHE.move_to_end(key)
        total = sum(len(p) for p in MEM_LEVEL_GEOM_CACHE.values())
        while total > budget and len(MEM_LEVEL_GEOM_CACHE) > 1:
            _, evicted = MEM_LEVEL_GEOM_CACHE.popitem(last=False)
            total -= len(evicted)
        return True


def geom_cache_bytes() -> int:
    with _GEOM_CACHE_LOCK:
        return sum(len(p) for p in MEM_LEVEL_GEOM_CACHE.values())

logger = logging.getLogger(__name__)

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

def encode_geom_payload(groups_meta, pos, norm, uv, tile, idx,
                        vert_count, index_count, allow_u16_indices=True):
    """Serialise a level-geometry payload (Paket F + O + Q).

    GEO5 (current, all packer generations available): as GEO4, but
    without the per-vertex aTile section and with delta/varint
    indices (flags & GEOM_FLAG_VARINT_INDICES).  aTile is constant
    per draw -- the extractor derives it solely from the draw's
    tile index -- so the decoder rebuilds it exactly from
    groupsMeta (tile_idx & 255 -> col, 15-row); the encoder only
    drops the section after byte-verifying that identity, so a
    payload whose tiles differ keeps GEO4.  Indices reuse the
    Paket-P varint packer with categories = draws (predictor reset
    per draw, global indices, lossless): a uint32 section length,
    then the stream.  Measured Promzone: aTile 9.0 MB dropped,
    indices 29.3 MB local uint16 -> ~16.9 MB varint, payload
    100.6 -> ~79.3 MB; the price is ~127 ms Node decode of the
    index stream (GEO4 full decode measured 131-202 ms).

    GEO4 (no varint packer, e.g. an older fast_cform.dll, or the
    GEO5 preconditions above do not hold): 20-byte header (magic,
    verts, indices, json_len, flags), groups JSON (space-padded
    to 4), position parameter table + block data (Paket O:
    uint16x3 per 64-vertex block, raw float32 blocks where the
    step would exceed 2 mm; decode error <= 1 mm per axis,
    flags & GEOM_FLAG_POS_U16_BLOCKS), UVs int16x2 at scale
    GEOM_UV_SCALE, normals int8x3 normalised (scale 127), aTile
    uint8x2 (exact 0..15), zero padding to 4, then indices:
    per-draw local uint16 when flags & GEOM_FLAG_U16_LOCAL_INDICES
    (every draw owns <=65536 vertices; Promzone max is 12,308),
    else global uint32.

    GEO3 (Paket-F packers only): positions float32x3, rest as GEO4.
    GEO2 (legacy fallback, e.g. an older fast_cform.dll): 16-byte
    header, then positions/normals/UVs/aTile all float32 and global
    uint32 indices.  The frontend decodes all four by magic;
    measured Promzone sizes: GEO2 239.5 MB -> GEO3 124.6 MB ->
    GEO4 ~100.6 MB -> GEO5 ~79.3 MB."""
    # Paket U: counts must be backed by the buffers; an unbacked
    # count is a native out-of-bounds read (segfault reproduced)
    # and even the legacy fallback would lie in its header.
    for label, array, needed in (
            ("pos", pos, vert_count * 3), ("norm", norm, vert_count * 3),
            ("uv", uv, vert_count * 2), ("tile", tile, vert_count * 2),
            ("idx", idx, index_count)):
        if vert_count < 0 or index_count < 0 \
                or not _count_backed(array, needed):
            raise ValueError(
                f"encode_geom_payload: {label} buffer does not back "
                f"vert_count={vert_count} index_count={index_count}")
    json_bytes = json.dumps(groups_meta).encode("utf-8")
    json_bytes += b" " * ((4 - (len(json_bytes) & 3)) & 3)
    packed_norm = pack_floats("s8", norm, vert_count * 3, 127.0)
    packed_uv = pack_floats("s16", uv, vert_count * 2, GEOM_UV_SCALE)
    packed_tile = pack_floats("u8", tile, vert_count * 2, 1.0)
    if packed_norm is None or packed_uv is None or packed_tile is None:
        hdr = struct.pack("<IIII", GEOM_MAGIC_V2, vert_count,
                          index_count, len(json_bytes))
        return (
            hdr + json_bytes
            + bytes(pos)[: vert_count * 12]
            + bytes(norm)[: vert_count * 12]
            + bytes(uv)[: vert_count * 8]
            + bytes(tile)[: vert_count * 8]
            + bytes(idx)[: index_count * 4]
        )
    for label, (_, clamped), total in (
        ("normals", packed_norm, vert_count * 3),
        ("UVs", packed_uv, vert_count * 2),
        ("aTile", packed_tile, vert_count * 2),
    ):
        if clamped:
            logger.warning(
                "packed geometry %s clamped for %d of %d values", label, clamped, total)
    # Draw partition of the vertex/index ranges.  allow_u16_indices
    # is the caller's promise that the extractor emitted exactly
    # what the draw metadata describes; both the local-uint16 and
    # the GEO5 varint/tile-from-meta layouts depend on it.
    draw_vcounts = []
    draw_icounts = []
    tile_patterns = []
    draws_exact = bool(allow_u16_indices)
    tile_meta_ok = True
    if draws_exact:
        try:
            for g in groups_meta:
                tile_idx = g.get("tile_idx") if isinstance(g, dict) else None
                if isinstance(tile_idx, int) and tile_idx >= 0:
                    pattern = bytes(((tile_idx & 255) & 15,
                                     15 - ((tile_idx & 255) >> 4)))
                else:
                    # No usable tile index: GEO5 is out, but the
                    # local-uint16 layout does not need it.
                    tile_meta_ok = False
                    pattern = b"\x00\x00"
                for d in g["draws"]:
                    draw_icounts.append(d[1])
                    draw_vcounts.append(d[3])
                    tile_patterns.append(pattern)
        except (KeyError, TypeError, IndexError, AttributeError):
            draws_exact = False
        if draws_exact and (
                sum(draw_vcounts) != vert_count
                or sum(draw_icounts) != index_count
                or any(c < 0 or c % 3 for c in draw_icounts)
                or any(c < 0 for c in draw_vcounts)):
            draws_exact = False
    draw_bases = []
    base = 0
    for count in draw_vcounts:
        draw_bases.append(base)
        base += count
    packed_pos = pack_positions_blocks(pos, vert_count)
    # The local-uint16 packer doubles as the GEO5 index validator:
    # it proves every index lies inside its own draw's vertex range
    # (and every draw owns <=65536 vertices), which the varint
    # packer -- categories are just face counts -- cannot check.
    # Without that proof the GEO5 decoder would rightly reject the
    # payload, so GEO5 requires it; GEO4 below reuses the result.
    local_u16 = None
    if draws_exact and base == vert_count:
        local_u16 = pack_indices_local_u16(
            idx, index_count, draw_bases, draw_vcounts)
    # GEO5 (Paket Q): only on top of GEO4 positions, only when the
    # aTile section is byte-identical to what the decoder rebuilds
    # from groupsMeta, and only when it actually shrinks the
    # payload -- otherwise GEO4 below is served unchanged.
    if packed_pos is not None and draws_exact and tile_meta_ok \
            and local_u16 is not None and index_count > 0:
        expected_tile = b"".join(
            pattern * count
            for pattern, count in zip(tile_patterns, draw_vcounts))
        if expected_tile == packed_tile[0]:
            varint_bytes = pack_indices_varint(
                idx, index_count // 3,
                [c // 3 for c in draw_icounts], vert_count)
            if varint_bytes is not None and \
                    4 + len(varint_bytes) < index_count * 2 + vert_count * 2:
                pos_section = packed_pos[0] + packed_pos[1]
                hdr = struct.pack(
                    "<IIIII", GEOM_MAGIC_V5, vert_count, index_count,
                    len(json_bytes),
                    GEOM_FLAG_POS_U16_BLOCKS | GEOM_FLAG_VARINT_INDICES)
                body_len = 20 + len(json_bytes) + len(pos_section) \
                    + vert_count * (4 + 3)
                pad = (4 - (body_len & 3)) & 3
                return (
                    hdr + json_bytes
                    + pos_section
                    + packed_uv[0]
                    + packed_norm[0]
                    + b"\x00" * pad
                    + struct.pack("<I", len(varint_bytes))
                    + varint_bytes
                )
            if varint_bytes is None:
                logger.info(
                    "geometry index varint unavailable/rejected; "
                    "serving GEO4")
    flags = 0
    index_bytes = local_u16
    if index_bytes is not None:
        flags |= GEOM_FLAG_U16_LOCAL_INDICES
    else:
        index_bytes = bytes(idx)[: index_count * 4]
    if packed_pos is not None:
        magic = GEOM_MAGIC_V4
        flags |= GEOM_FLAG_POS_U16_BLOCKS
        pos_section = packed_pos[0] + packed_pos[1]
    else:
        magic = GEOM_MAGIC_V3
        pos_section = bytes(pos)[: vert_count * 12]
    hdr = struct.pack("<IIIII", magic, vert_count, index_count,
                      len(json_bytes), flags)
    body_len = 20 + len(json_bytes) + len(pos_section) \
        + vert_count * (4 + 3 + 2)
    pad = (4 - (body_len & 3)) & 3
    return (
        hdr + json_bytes
        + pos_section
        + packed_uv[0]
        + packed_norm[0]
        + packed_tile[0]
        + b"\x00" * pad
        + index_bytes
    )


def load_level_geom_binary_payload(level_name: str) -> bytes | None:
    """Extract all static building/structure/prop visuals from level + level.geom with their exact UVs and textures."""
    cached = geom_cache_get(level_name)
    if cached is not None:
        return cached
    lvl_dir = resolve_level_dir(level_name)
    lvl_path = lvl_dir / "level"
    geom_path = lvl_dir / "level.geom"
    if not lvl_path.is_file() or not geom_path.is_file() or FAST_CFORM_LIB is None:
        return None
    try:
        if lvl_path.stat().st_size > MAX_LEVEL_FILE_BYTES or geom_path.stat().st_size > MAX_GEOM_FILE_BYTES:
            logger.warning("level/level.geom too large for %s, refusing", level_name)
            return None
        data = lvl_path.read_bytes()
        gdata = geom_path.read_bytes()
        if len(data) > MAX_LEVEL_FILE_BYTES or len(gdata) > MAX_GEOM_FILE_BYTES:
            return None

        off = 0
        shaders = []
        visuals_raw = b""
        while off + 8 <= len(data):
            cid, csz = struct.unpack_from("<II", data, off)
            cid &= 0x7FFFFFFF
            if csz > len(data) - off - 8:
                logger.warning("Truncated level chunk id=%d size=%d", cid, csz)
                break
            if cid == 2 and csz >= 4:
                shaders = [s.decode("cp1251", "ignore") for s in data[off + 12 : off + 8 + csz].split(b"\x00")][:65536]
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
            if gcsz > len(gdata) - goff - 8:
                logger.warning("Truncated level.geom chunk id=%d size=%d", gcid, gcsz)
                break
            sub = gdata[goff + 8 : goff + 8 + gcsz]
            goff += 8 + gcsz
            if gcid == 9 and len(sub) >= 4:
                cnt = struct.unpack_from("<I", sub, 0)[0]
                if cnt > MAX_GEOM_BUFFERS:
                    logger.warning("level.geom vertex-buffer count implausible: %d", cnt)
                    return None
                pos = 4
                for _ in range(cnt):
                    elems = []
                    while True:
                        if pos + 8 > len(sub) or len(elems) > 64:
                            raise ValueError("truncated/oversized vertex declaration")
                        stream, offset, vtype, method, usage, u_idx = struct.unpack_from("<HHBBBB", sub, pos)
                        pos += 8
                        if stream == 0xFF:
                            break
                        elems.append((offset, vtype, usage, u_idx))
                    if pos + 4 > len(sub):
                        raise ValueError("truncated vertex buffer header")
                    v_cnt = struct.unpack_from("<I", sub, pos)[0]
                    pos += 4
                    stride = sum(sz_map.get(e[1], 4) for e in elems)
                    uv_off = 24
                    uv_size = 4
                    for (e_off, e_type, e_usage, e_uidx) in elems:
                        if e_usage == 5 and e_uidx == 0:
                            uv_off = e_off
                            uv_size = sz_map.get(e_type, 4)
                            break
                    if stride <= 0 or v_cnt > (len(sub) - pos) // stride:
                        raise ValueError(
                            f"vertex buffer overruns chunk: v_cnt={v_cnt} stride={stride} remaining={len(sub) - pos}"
                        )
                    # uv_off comes from the file; the C extractor reads
                    # two int16 there (SHORT2 UVs), so the declared UV
                    # element must lie inside the stride.  Requiring
                    # uv_off+8 dropped every buffer whose SHORT2 UV
                    # sits at offset 28 of a 32-byte stride (12 of 64
                    # VBs in Promzone = missing geometry).
                    if stride == 32 and uv_off + max(4, uv_size) <= stride:
                        vb_slices.append((ctypes.c_uint8 * (v_cnt * 32)).from_buffer_copy(sub, pos))
                    else:
                        if stride == 32:
                            logger.warning("Dropping VB with uv_off=%d outside stride %d", uv_off, stride)
                        vb_slices.append(None)
                    vb_uv_offs.append(min(uv_off, stride - 4) if stride >= 4 else 0)
                    pos += v_cnt * stride
            elif gcid == 10 and len(sub) >= 4:
                cnt = struct.unpack_from("<I", sub, 0)[0]
                if cnt > MAX_GEOM_BUFFERS:
                    logger.warning("level.geom index-buffer count implausible: %d", cnt)
                    return None
                pos = 4
                for _ in range(cnt):
                    if pos + 4 > len(sub):
                        raise ValueError("truncated index buffer header")
                    i_cnt = struct.unpack_from("<I", sub, pos)[0]
                    pos += 4
                    if i_cnt > (len(sub) - pos) // 2:
                        raise ValueError(
                            f"index buffer overruns chunk: i_cnt={i_cnt} remaining={len(sub) - pos}"
                        )
                    ib_slices.append((ctypes.c_uint16 * i_cnt).from_buffer_copy(sub, pos))
                    pos += i_cnt * 2

        voff = 0
        buckets: dict[str, list[tuple[int, int, int, int, int, int, tuple[float, ...] | None]]] = {}
        seen_gcont = set()
        tree_count = 0
        while voff + 8 <= len(visuals_raw):
            vcid, vcsz = struct.unpack_from("<II", visuals_raw, voff)
            if vcsz > len(visuals_raw) - voff - 8:
                logger.warning("Truncated visual chunk size=%d", vcsz)
                break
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
                if scsz > len(vsub) - soff - 8:
                    break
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
            # 7/11 are tree visuals, 6 is MT_LOD (billboard LOD for
            # towers/trees); the old (0, 2) filter made the tree
            # branch unreachable and dropped LOD geometry silently.
            if not gcont or mtype not in (0, 2, 6, 7, 11):
                continue
            if xform_16 is not None and not all(math.isfinite(v) for v in xform_16):
                continue
            if bbox_6 is not None and not all(math.isfinite(v) for v in bbox_6):
                bbox_6 = None
            if mtype in (2, 11) and swi_s0 is not None and gcont[3] < len(ib_slices) and gcont[4] + swi_s0[0] + swi_s0[1] <= len(ib_slices[gcont[3]]):
                gcont = (gcont[0], gcont[1], gcont[2], gcont[3], gcont[4] + swi_s0[0], swi_s0[1])
            if mtype in (6, 7, 11):
                if xform_16 is None:
                    continue
                tx, ty, tz = xform_16[12], xform_16[13], xform_16[14]
                tree_pos_key = (round(tx, 1), round(ty, 1), round(tz, 1))
                # SDK way: every tree/LOD instance is shown.  The
                # old hardcoded key areas + hash thinning silently
                # dropped five of six trees outside three boxes.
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
            base_tex = _shader_base_texture(sh_str)
            if not base_tex:
                continue
            low = base_tex.lower()
            if any(k in low for k in ("terrain", "fake", "glow", "fx_", "sky", "water", "forrestwall", "antennatrees")):
                continue
            buckets.setdefault(base_tex, []).append((gcont[0], gcont[1], gcont[2], gcont[3], gcont[4], gcont[5], xform_16 if mtype in (6, 7, 11) else None, bbox_6, mtype))

        # Budget priority (2026-12-20 black-station diagnosis):
        # sorting textures by index count descending let tree/LOD
        # meshes (mtype 6/7/11, millions of indices) eat the whole
        # 24M index cap; small building textures (roof/floor/walls)
        # fell out completely and the station rendered as a hole
        # showing the scene background.  Static geometry (mtype
        # 0/2: buildings, props) is budgeted first, vegetation/LOD
        # fills the remainder.  Within a class, smaller textures
        # first so more distinct materials survive the cap.
        def _tex_priority(tex):
            draws = buckets[tex]
            static = any(g[8] in (0, 2) for g in draws)
            return (0 if static else 1, sum(g[5] for g in draws))
        ordered_tex = sorted(buckets.keys(), key=_tex_priority)
        all_draws = []
        groups_meta = []
        cur_idx = 0
        total_v = 0
        total_i = 0
        zero_xform = (ctypes.c_float * 16)(*([0.0] * 16))
        cap_dropped_draws = 0
        cap_dropped_indices = 0
        for t_idx, tex in enumerate(ordered_tex[:ATLAS_TILE_CAP]):  # global tile index
            glist = sorted(buckets[tex],
                           key=lambda g: (0 if g[8] in (0, 2) else 1, g[5]))
            draws_meta = []
            grp_start_idx = cur_idx
            grp_i = 0
            for g in glist:
                # Amplification cap: many draws may reference the
                # same buffers; output must stay bounded regardless.
                if (
                    len(all_draws) >= MAX_GEOM_DRAWS
                    or total_v + g[2] > MAX_GEOM_TOTAL_VERTICES
                    or total_i + g[5] > MAX_GEOM_TOTAL_INDICES
                ):
                    # Honest accounting: cap-dropped geometry must
                    # be visible in stats/header, not only in a log
                    # line (it hid the black station hole behind
                    # atlas missing=0).
                    cap_dropped_draws += 1
                    cap_dropped_indices += g[5]
                    continue
                d_start = cur_idx
                d_cnt = g[5]
                cur_idx += d_cnt
                grp_i += d_cnt
                total_v += g[2]
                total_i += d_cnt
                bb = [round(float(x), 2) for x in g[7]] if g[7] else None
                draws_meta.append([d_start, d_cnt, g[1], g[2]] + (bb if bb else [0,0,0,0,0,0]))
                xf = g[6]
                if xf is not None:
                    xf_arr = (ctypes.c_float * 16)(*xf)
                    all_draws.append(_GeomDrawSpec(g[0], g[1], g[2], g[3], g[4], g[5], t_idx % ATLAS_PAGE_TILES, 1, xf_arr))
                else:
                    all_draws.append(_GeomDrawSpec(g[0], g[1], g[2], g[3], g[4], g[5], t_idx % ATLAS_PAGE_TILES, 0, zero_xform))
            is_alpha = is_alpha_texture(tex, level_name)
            groups_meta.append({"tex": tex, "start": grp_start_idx, "count": grp_i, "tile_idx": t_idx, "page": t_idx // ATLAS_PAGE_TILES, "alpha": is_alpha, "draws": draws_meta})
        with _GEOM_CACHE_LOCK:
            MEM_LEVEL_GEOM_TEX_LIST[level_name] = ordered_tex[:ATLAS_TILE_CAP]
        dropped_tex = ordered_tex[ATLAS_TILE_CAP:]
        dropped_idx = sum(sum(g[5] for g in buckets[t]) for t in dropped_tex)
        kept = min(len(ordered_tex), ATLAS_TILE_CAP)
        with _GEOM_CACHE_LOCK:
            MEM_LEVEL_GEOM_TEX_STATS[level_name] = {
                "textures_total": len(ordered_tex),
                "textures_kept": kept,
                "textures_dropped": len(dropped_tex),
                "dropped_indices": dropped_idx + cap_dropped_indices,
                "cap_dropped_draws": cap_dropped_draws,
                "cap_dropped_indices": cap_dropped_indices,
                "atlas_tile_cap": ATLAS_TILE_CAP,
                "atlas_pages": (kept + ATLAS_PAGE_TILES - 1)
                // ATLAS_PAGE_TILES,
            }
        if dropped_tex:
            logger.warning(
                "level.geom atlas cap for %s: %d of %d textures kept, "
                "%d textures (%d indices) dropped -- their geometry "
                "is not shown; see MEM_LEVEL_GEOM_TEX_STATS",
                level_name, ATLAS_TILE_CAP, len(ordered_tex),
                len(dropped_tex), dropped_idx,
            )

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

        if v_tot.value > total_v or i_tot.value > total_i:
            logger.warning(
                "extract_level_geom_draws returned v=%d i=%d beyond allocated v=%d i=%d",
                v_tot.value, i_tot.value, total_v, total_i,
            )
            return None
        payload = encode_geom_payload(
            groups_meta, out_pos, out_norm, out_uv, out_tile, out_idx,
            v_tot.value, i_tot.value,
            # Local uint16 indices are only exact when the extractor
            # emitted every index the draw metadata promises; dropped
            # degenerate triangles would shift the per-draw ranges.
            allow_u16_indices=(i_tot.value == total_i
                               and v_tot.value == total_v),
        )
        if not geom_cache_put(level_name, payload):
            logger.warning(
                "level.geom payload for %s is %d bytes, over the %d-byte "
                "cache budget; serving uncached",
                level_name, len(payload), MAX_GEOM_CACHE_BYTES,
            )
        return payload
    except Exception:
        logger.exception("load_level_geom_binary_payload failed for %s", level_name)
        return None


def _prepare_atlas_tile(tex_rel, level_name):
    """One atlas tile image (256x256 RGBA) or None when the texture
    is missing/undecodable -- the caller pastes an honest checker
    placeholder and counts it, instead of the old beige tile that
    pretended to be a real texture.  Runs in
    worker threads (Paket P): all shared state it touches is
    lock-guarded (VFS mount lock, texture index lock) or read-only,
    and the global semaphore caps concurrent tile work across
    parallel page builds."""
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
                            with Image.open(io.BytesIO(bytes(hdr) + raw[off : off + mlen])) as mip_im:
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
                    tile_im = Image.merge(tile_im.mode, bands)
                # SDK colour truth: no x1.38 LUT.  The frontend
                # sRGB pipeline owns colour now; brightening here
                # blew buildings out to white.
                tile_im = tile_im.convert("RGBA")
            return tile_im
        except Exception:
            return None


def _missing_texture_tile(tile_px: int):
    """Amber/concrete checker for textures absent from mounted data."""
    tile = Image.new("RGBA", (tile_px, tile_px), (90, 92, 88, 255))
    cell = max(8, tile_px // 8)
    magenta = Image.new("RGBA", (cell, cell), (160, 110, 55, 255))
    for y in range(0, tile_px, cell):
        for x in range(0, tile_px, cell):
            if ((x // cell) + (y // cell)) % 2 == 0:
                tile.paste(magenta, (x, y))
    return tile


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
        import hashlib
        import settings_service
        s = settings_service.load_settings()
        payload = f"{s.get('anomaly_path','')}|{s.get('mo2_path','')}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    except Exception:
        logger.warning("atlas mount token unavailable", exc_info=True)
    return "nomount"


def _level_source_token(level_name: str) -> str:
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


def build_level_geom_atlas_png(level_name: str, page: int = 0) -> tuple[bytes, str] | None:
    """Build one 4096x4096 16x16 atlas page (256 DDS textures).

    ``page`` selects the slice of the level's texture list; page 0
    holds tiles 0-255, page 1 tiles 256-511, and so on (Paket E).
    Returns None for pages past the level's texture count."""
    # NOTE: Image used to be referenced without being imported here, so
    # every atlas build without a pre-existing disk cache died with
    # NameError (500 JSON to TextureLoader -> buildings stayed plain).
    if Image is None:
        logger.warning("[atlas] Pillow not installed -- level textures unavailable")
        return None
    if not isinstance(page, int) or page < 0 or page >= ATLAS_MAX_PAGES:
        return None
    mount_token = _atlas_mount_token()
    source_token = _level_source_token(level_name)
    cache_key = (f"level_geom_atlas_v13:{mount_token}:{level_name}:"
                 f"{page}:{source_token}")
    with _TEX_CACHE_LOCK:
        cached_res = MEM_TEX_CACHE.get(cache_key)
    if cached_res is not None:
        return cached_res
    disk_cache = TEXTURE_CACHE_DIR / (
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
            load_level_geom_binary_payload(level_name)
        with _GEOM_CACHE_LOCK:
            tex_list = list(MEM_LEVEL_GEOM_TEX_LIST.get(level_name, []))
        tex_list = tex_list[page * ATLAS_PAGE_TILES:(page + 1) * ATLAS_PAGE_TILES]
        if not tex_list:
            return None
        TILE = ATLAS_TILE_PX
        GRID = 16
        atlas = Image.new("RGBA", (TILE * GRID, TILE * GRID), (150, 146, 138, 255))
        missing_tile = _missing_texture_tile(TILE)
        # Paket P: prepare tiles in parallel (capped, see
        # ATLAS_TILE_WORKERS), paste sequentially in tile order so
        # the resulting atlas is identical to the sequential build.
        if ATLAS_TILE_WORKERS > 1 and len(tex_list) > 1:
            with ThreadPoolExecutor(
                    max_workers=ATLAS_TILE_WORKERS) as pool:
                tiles = list(pool.map(
                    lambda rel: _prepare_atlas_tile(rel, level_name),
                    tex_list))
        else:
            tiles = [_prepare_atlas_tile(rel, level_name)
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
            TEXTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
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


def invalidate_level_geometry_caches() -> None:
    with _GEOM_CACHE_LOCK:
        MEM_LEVEL_GEOM_CACHE.clear()
        MEM_LEVEL_GEOM_TEX_LIST.clear()
        MEM_LEVEL_GEOM_TEX_STATS.clear()


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("level_geometry", invalidate_level_geometry_caches)
