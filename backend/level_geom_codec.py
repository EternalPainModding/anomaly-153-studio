"""Level-geometry payload encoding and the payload cache.

Owns the GEO2-GEO5 wire format (:func:`encode_geom_payload`) and the
byte-budgeted LRU payload cache (:func:`geom_cache_get` /
:func:`geom_cache_put` / :func:`geom_cache_bytes`).  The extractor
loader lives in :mod:`level_geom_loader`; the atlas builder in
:mod:`level_geom_atlas`.
"""
from __future__ import annotations

import json
import struct

from cform_service import (  # noqa: E402
    GEOM_FLAG_POS_U16_BLOCKS,
    GEOM_FLAG_U16_LOCAL_INDICES,
    GEOM_FLAG_VARINT_INDICES,
    GEOM_MAGIC_V2,
    GEOM_MAGIC_V3,
    GEOM_MAGIC_V4,
    GEOM_MAGIC_V5,
    GEOM_UV_SCALE,
    _count_backed,
    pack_floats,
    pack_indices_local_u16,
    pack_indices_varint,
    pack_positions_blocks,
)
from level_geom_state import (  # noqa: E402
    MAX_GEOM_CACHE_BYTES,
    MEM_LEVEL_GEOM_CACHE,
    _GEOM_CACHE_LOCK,
    _atlas_mount_token,
    logger,
)
from studio_context import resolve_level_dir  # noqa: E402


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


def _level_geom_cache_key(level_name: str, resolver=None) -> tuple | None:
    """Mount + level/geom file identity for geometry payload cache keys."""
    if resolver is None:
        resolver = resolve_level_dir
    lvl_dir = resolver(level_name)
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


def _cache_key_for(level_name: str, resolver, key_func):
    if key_func is not None:
        return key_func(level_name)
    return _level_geom_cache_key(level_name, resolver)


def geom_cache_get(level_name: str, resolver=None, key_func=None) -> bytes | None:
    key = _cache_key_for(level_name, resolver, key_func)
    if key is None:
        return None
    with _GEOM_CACHE_LOCK:
        payload = MEM_LEVEL_GEOM_CACHE.get(key)
        if payload is not None:
            MEM_LEVEL_GEOM_CACHE.move_to_end(key)
        return payload


def geom_cache_put(level_name: str, payload: bytes,
                   budget: int = MAX_GEOM_CACHE_BYTES,
                   resolver=None, key_func=None) -> bool:
    """Cache *payload* under a total byte budget, evicting LRU first.

    A single payload larger than the budget is not cached (it is
    still returned to the caller); returns True when cached."""
    key = _cache_key_for(level_name, resolver, key_func)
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