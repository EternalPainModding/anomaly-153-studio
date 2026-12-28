"""Extractor for static level geometry (level + level.geom).

:func:`load_level_geom_binary_payload_impl` parses the level and
level.geom chunk streams, builds the draw list, asks the native
fast_cform library to fill position/normal/UV/tile/index buffers and
encodes the result with :func:`level_geom_codec.encode_geom_payload`.
The thin public wrapper in ``level_geometry.py`` supplies the live
(dependency-patched) helpers at call time; the implementation itself
takes them explicitly so ``mock.patch.object(level_geometry, ...)``
keeps working.
"""
from __future__ import annotations

import ctypes
import math
import struct

from cform_service import _GeomDrawSpec  # noqa: E402
from level_geom_codec import _shader_base_texture  # noqa: E402
from level_geom_state import (  # noqa: E402
    ATLAS_PAGE_TILES,
    ATLAS_TILE_CAP,
    MAX_GEOM_BUFFERS,
    MAX_GEOM_CACHE_BYTES,
    MAX_GEOM_DRAWS,
    MAX_GEOM_FILE_BYTES,
    MAX_GEOM_TOTAL_INDICES,
    MAX_LEVEL_FILE_BYTES,
    MEM_LEVEL_GEOM_TEX_LIST,
    MEM_LEVEL_GEOM_TEX_STATS,
    _GEOM_CACHE_LOCK,
    logger,
)
from texture_pipeline import is_alpha_texture  # noqa: E402


def load_level_geom_binary_payload_impl(
    level_name: str,
    *,
    resolve_level_dir,
    fast_cform_lib,
    max_geom_total_vertices: int,
    cache_get,
    cache_put,
    encode_payload,
) -> bytes | None:
    """Extract all static building/structure/prop visuals from level + level.geom with their exact UVs and textures."""
    cached = cache_get(level_name)
    if cached is not None:
        return cached
    lvl_dir = resolve_level_dir(level_name)
    lvl_path = lvl_dir / "level"
    geom_path = lvl_dir / "level.geom"
    if not lvl_path.is_file() or not geom_path.is_file() or fast_cform_lib is None:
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
                    or total_v + g[2] > max_geom_total_vertices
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

        fast_cform_lib.extract_level_geom_draws(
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
        payload = encode_payload(
            groups_meta, out_pos, out_norm, out_uv, out_tile, out_idx,
            v_tot.value, i_tot.value,
            # Local uint16 indices are only exact when the extractor
            # emitted every index the draw metadata promises; dropped
            # degenerate triangles would shift the per-draw ranges.
            allow_u16_indices=(i_tot.value == total_i
                               and v_tot.value == total_v),
        )
        if not cache_put(level_name, payload):
            logger.warning(
                "level.geom payload for %s is %d bytes, over the %d-byte "
                "cache budget; serving uncached",
                level_name, len(payload), MAX_GEOM_CACHE_BYTES,
            )
        return payload
    except Exception:
        logger.exception("load_level_geom_binary_payload failed for %s", level_name)
        return None