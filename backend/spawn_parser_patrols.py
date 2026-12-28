"""Patrol path decoding for ``all.spawn`` chunk 3.

Walks the patrol records and their point subchunks, decoding names and
positions while keeping opaque edges and extra tails.
"""
from __future__ import annotations

import struct
from typing import Any, Dict, List, Optional

from spawn_parser_reader import (
    MAX_PATROL_POINTS,
    MAX_PATROLS,
    MAX_STRING_BYTES,
    SpawnParseError,
    _Reader,
    _U32_NONE,
    _iter_chunks,
)

# ---------------------------------------------------------------------------
# Patrols (all.spawn chunk 3)
# ---------------------------------------------------------------------------

def _parse_patrols(data: bytes, start: int, size: int) -> Dict[str, Any]:
    end = start + size
    subs = _iter_chunks(data, start, end, "patrol chunk")
    by_id = {cid: (pos, sz) for cid, pos, sz in subs}
    if 0 not in by_id or 1 not in by_id:
        raise SpawnParseError(
            "MISSING_SUBCHUNK",
            "patrol chunk lacks count (0) or records (1) subchunk", start)
    count_pos, count_size = by_id[0]
    if count_size != 4:
        raise SpawnParseError(
            "BAD_COUNT_CHUNK",
            f"patrol count subchunk is {count_size} bytes, expected 4",
            count_pos)
    declared = struct.unpack_from("<I", data, count_pos)[0]
    if declared > MAX_PATROLS:
        raise SpawnParseError(
            "TOO_MANY_PATROLS",
            f"patrol chunk declares {declared} patrols "
            f"(cap {MAX_PATROLS})", count_pos)
    rec_pos, rec_size = by_id[1]
    records = _iter_chunks(data, rec_pos, rec_pos + rec_size,
                           "patrol records")
    if len(records) != declared:
        raise SpawnParseError(
            "COUNT_MISMATCH",
            f"patrol chunk declares {declared} patrols but contains "
            f"{len(records)} records", rec_pos)
    patrols: List[Dict[str, Any]] = []
    total_points = 0
    for index, (cid, pos, sz) in enumerate(records):
        if cid != index:
            raise SpawnParseError(
                "RECORD_ID_MISMATCH",
                f"patrol record {index} has chunk id {cid}", pos - 8)
        r = _Reader(data, pos, pos + sz)
        r.u32("patrol unknown field")
        name_len = r.u32("patrol name length")
        if name_len == 0 or name_len > MAX_STRING_BYTES:
            raise SpawnParseError(
                "BAD_NAME_LENGTH",
                f"patrol {index} name length {name_len} implausible",
                r.pos - 4)
        name_raw = r.bytes(name_len, "patrol name")
        if not name_raw.endswith(b"\x00"):
            raise SpawnParseError(
                "STRING_NOT_TERMINATED",
                f"patrol {index} name is not NUL-terminated", pos)
        name = name_raw[:-1].decode("cp1251", errors="replace")
        points: List[Dict[str, Any]] = []
        for scid, spos, ssz in _iter_chunks(data, r.pos, pos + sz,
                                            f"patrol {name!r}"):
            if scid != 1:
                continue
            for tcid, tpos, tsz in _iter_chunks(
                    data, spos, spos + ssz, f"patrol {name!r} body"):
                if tcid != 1:
                    continue
                for pcid, ppos, psz in _iter_chunks(
                        data, tpos, tpos + tsz, f"patrol {name!r} points"):
                    point = _parse_patrol_point(data, ppos, psz, name)
                    if point is not None:
                        points.append(point)
        total_points += len(points)
        if total_points > MAX_PATROL_POINTS:
            raise SpawnParseError(
                "TOO_MANY_PATROL_POINTS",
                f"more than {MAX_PATROL_POINTS} patrol points", pos)
        patrols.append({"index": index, "name": name, "points": points})
    return {"declared_count": declared, "patrols": patrols,
            "total_points": total_points}


def _parse_patrol_point(data: bytes, start: int, size: int,
                        patrol_name: str) -> Optional[Dict[str, Any]]:
    for cid, pos, sz in _iter_chunks(data, start, start + size,
                                     f"patrol {patrol_name!r} point"):
        if cid != 1:
            continue
        r = _Reader(data, pos, pos + sz)
        name = r.zstring("patrol point name", 256)
        position = r.vec3("patrol point position")
        flags_raw = r.u32("patrol point flags")
        level_vertex_id = r.u32("patrol point level_vertex_id")
        extra = r.bytes(r.remaining(), "patrol point tail")
        return {
            "name": name,
            "position": position,
            "level_vertex_id": (None if level_vertex_id == _U32_NONE
                                else level_vertex_id),
            "flags_raw": flags_raw,
            "tail_bytes": len(extra),
        }
    return None


