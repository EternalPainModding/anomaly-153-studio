#!/usr/bin/env python3
"""Read-only parser for X-Ray ``all.spawn`` / ``level.spawn`` (Paket B).

Format notes (verified empirically against New Levels 0.53, whose
``all.spawn`` is a full Anomaly 1.5.3 spawn file with 39 levels /
21,623 entities; see docs/AUDIT.md "Paket B" for the evidence):

All integers/floats are little-endian.  Files are streams of chunks
``u32 id, u32 size, payload[size]``; the high bit of ``id`` is the
X-Ray compression flag and is rejected here (spawn files are stored
uncompressed; a compressed chunk is reported, never guessed at).

``all.spawn`` top-level chunks:
  0  header (44 bytes): u32 version, 16-byte spawn GUID, 16-byte
     game-graph GUID, u32 entity count, u32 level count.
  1  ALife objects: subchunk 0 = u32 count, subchunk 1 = records.
     Each record is a chunk whose id is the object index; payload:
     u32 0, u32 2, u16 object_id, u16 1, u16 0, u16 spawn_id(?),
     u16 0, chunk 0 = spawn data (u16 length + CSE bytes),
     chunk 1 = update
     data (kept opaque).  Field meanings marked (?) were observed
     consistently but are not needed for reading and stay unnamed in
     the output beyond their raw value.
  2  position records: u32 count, then count * (3f position,
     u32 level_vertex_id, f32 radius/distance).  Semantics are not
     confirmed (artefact spawn positions are the usual suspect);
     only the count/shape are reported, records are not interpreted.
  3  patrol paths: subchunk 0 = u32 count, subchunk 1 = records
     (chunk id = index): u32 0, u32 name length (incl. NUL), name,
     chunk 1 containing subchunk 0 (u32 point count), subchunk 1
     (points) and subchunk 2 (edges, kept opaque).  A point is a
     chunk with subchunk 0 (u32 index) and subchunk 1:
     nameZ, 3f position, u32 flags(?), u32 level_vertex_id
     (0xFFFFFFFF = none), u16 flags(?).
  4  game graph: u8 version, u16 vertex count, u32 edge count,
     u32 death-point count(?), 16-byte GUID, u8 level count, then
     per level: nameZ, 3f offset, u8 level_id, sectionZ, 16-byte
     GUID; then vertex_count * 42-byte vertices (3f local position,
     3f global position, u8 level_id, u32 level_vertex_id, 13 bytes
     edge bookkeeping kept opaque).  Edges/death points after the
     vertex table are measured but not decoded.

``level.spawn`` is a flat stream of entity chunks (id = index) whose
payload is the CSE serialization directly (no ALife wrapper).

CSE serialization (common head, both files):
  u16 version (1), sectionZ, nameZ, u8 game_id, u8 rp,
  3f position, 3f angle, u16 respawn_time, u16 object_id,
  u16 parent_id, u16 phantom_id, u16 s_flags, u16 version (128),
  u16 script_version, u32 constant (12 in every observed entity),
  u16 object_id, u16 spawn_id(?), u16 game_vertex_id,
  f32 distance, u32 direct_control, u32 level_vertex_id,
  u32 flags, custom_dataZ, u32 story_id, u32 spawn_story_id,
  then class-specific bytes (kept opaque except level_changer,
  whose destination block is decoded and validated, see below).

In ``level.spawn`` the ALife fields are present but unset
(game_vertex_id/level_vertex_id = 0xFFFF/0xFFFFFFFF); the level is
known from the file itself.  In ``all.spawn`` the entity's level is
resolved through the game graph: game_vertex_id -> vertex ->
level_id -> level name.

Safety: spawn files are untrusted mod input.  Every size/offset is
checked against the containing buffer before use, counts are capped,
strings are length-capped, and any structural violation raises
:class:`SpawnParseError` with a stable code and byte offset instead
of crashing, hanging, or returning a fake-success partial parse.
Nothing in this module writes anywhere.
"""
from __future__ import annotations

import math
import struct
from typing import Any, Dict, List, Optional, Tuple

# Caps: generous for real Anomaly data (all.spawn ~120 MB with the
# embedded game graph, 21.6k entities, 16.6k patrols) while bounding
# pathological inputs.  Exceeding a cap is an honest error, not a
# silent truncation.
MAX_SPAWN_FILE_BYTES = 512 * 1024 * 1024
MAX_ENTITIES = 250_000
MAX_PATROLS = 250_000
MAX_PATROL_POINTS = 1_000_000
MAX_GRAPH_VERTICES = 250_000
MAX_GRAPH_LEVELS = 512
MAX_STRING_BYTES = 64 * 1024
MAX_CUSTOM_DATA_BYTES = 1024 * 1024
MAX_CHUNKS = 1_000_000

_COMPRESSED_FLAG = 0x80000000
_U16_NONE = 0xFFFF
_U32_NONE = 0xFFFFFFFF


class SpawnParseError(ValueError):
    """Structural parse failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str, offset: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.offset = offset

    def to_dict(self) -> Dict[str, Any]:
        return {"ok": False, "code": self.code, "error": str(self),
                "offset": self.offset}


def _check_finite(values: Tuple[float, ...], what: str, offset: int) -> None:
    if not all(math.isfinite(v) for v in values):
        raise SpawnParseError(
            "NON_FINITE_FLOAT", f"{what} is not finite: {values!r}", offset)


class _Reader:
    """Bounds-checked cursor over a bytes buffer (never reads past end)."""

    __slots__ = ("data", "pos", "end")

    def __init__(self, data: bytes, start: int = 0, end: Optional[int] = None):
        self.data = data
        self.pos = start
        self.end = len(data) if end is None else end
        if not (0 <= start <= self.end <= len(data)):
            raise SpawnParseError(
                "OFFSET_OUT_OF_RANGE",
                f"reader range {start}..{self.end} outside {len(data)} bytes",
                start)

    def remaining(self) -> int:
        return self.end - self.pos

    def need(self, count: int, what: str) -> None:
        if count < 0 or self.pos + count > self.end:
            raise SpawnParseError(
                "TRUNCATED",
                f"{what}: need {count} bytes at {self.pos}, "
                f"only {self.remaining()} left in container",
                self.pos)

    def bytes(self, count: int, what: str) -> bytes:
        self.need(count, what)
        out = self.data[self.pos:self.pos + count]
        self.pos += count
        return out

    def u8(self, what: str = "u8") -> int:
        return self.bytes(1, what)[0]

    def u16(self, what: str = "u16") -> int:
        return struct.unpack("<H", self.bytes(2, what))[0]

    def u32(self, what: str = "u32") -> int:
        return struct.unpack("<I", self.bytes(4, what))[0]

    def f32(self, what: str = "f32") -> float:
        return struct.unpack("<f", self.bytes(4, what))[0]

    def vec3(self, what: str) -> List[float]:
        raw = self.bytes(12, what)
        values = struct.unpack("<3f", raw)
        _check_finite(values, what, self.pos - 12)
        return [round(v, 4) for v in values]

    def zstring(self, what: str, max_bytes: int = MAX_STRING_BYTES) -> str:
        limit = min(self.end, self.pos + max_bytes + 1)
        nul = self.data.find(b"\x00", self.pos, limit)
        if nul == -1:
            raise SpawnParseError(
                "STRING_NOT_TERMINATED",
                f"{what}: no NUL terminator within {max_bytes} bytes "
                f"at {self.pos}",
                self.pos)
        raw = self.data[self.pos:nul]
        self.pos = nul + 1
        # X-Ray strings are cp1251; replace (never crash) on odd bytes.
        return raw.decode("cp1251", errors="replace")


def _iter_chunks(data: bytes, start: int, end: int,
                 what: str) -> List[Tuple[int, int, int]]:
    """Validate a chunk stream; return [(id, payload_start, size)].

    The whole stream must be consumed exactly: trailing garbage or a
    chunk size running past the container is an error, so a corrupt
    file can never masquerade as a shorter valid one.
    """
    chunks: List[Tuple[int, int, int]] = []
    pos = start
    while pos < end:
        if end - pos < 8:
            raise SpawnParseError(
                "TRAILING_GARBAGE",
                f"{what}: {end - pos} trailing bytes at {pos} "
                "cannot form a chunk header",
                pos)
        chunk_id, size = struct.unpack_from("<II", data, pos)
        if chunk_id & _COMPRESSED_FLAG:
            raise SpawnParseError(
                "COMPRESSED_CHUNK",
                f"{what}: chunk at {pos} has the compression flag set "
                f"(id=0x{chunk_id:08x}); compressed spawn chunks are "
                "not supported",
                pos)
        if size > end - pos - 8:
            raise SpawnParseError(
                "CHUNK_OVERRUN",
                f"{what}: chunk {chunk_id} at {pos} declares {size} "
                f"payload bytes, only {end - pos - 8} remain",
                pos)
        chunks.append((chunk_id, pos + 8, size))
        if len(chunks) > MAX_CHUNKS:
            raise SpawnParseError(
                "TOO_MANY_CHUNKS",
                f"{what}: more than {MAX_CHUNKS} chunks", pos)
        pos += 8 + size
    return chunks


def _guid_hex(raw: bytes) -> str:
    return raw.hex()


# ---------------------------------------------------------------------------
# CSE entity head
# ---------------------------------------------------------------------------

def _parse_cse(data: bytes, start: int, end: int,
               graph_levels: Optional[Dict[int, str]] = None,
               vertex_level: Optional[List[int]] = None) -> Dict[str, Any]:
    """Parse the common CSE head; class tail stays opaque (except
    level_changer destination, decoded+validated when possible)."""
    r = _Reader(data, start, end)
    cse_version = r.u16("cse version")
    section = r.zstring("section name")
    name = r.zstring("entity name")
    game_id = r.u8("game_id")
    rp = r.u8("rp")
    position = r.vec3("position")
    angle = r.vec3("angle")
    respawn_time = r.u16("respawn_time")
    abstract_object_id = r.u16("object_id")
    parent_id = r.u16("parent_id")
    phantom_id = r.u16("phantom_id")
    s_flags = r.u16("s_flags")
    version = r.u16("version")
    script_version = r.u16("script_version")
    const_field = r.u32("alife const field")
    if r.remaining() < 31:
        # graph_point entities in level.spawn end here (plus a small
        # class tail): they are game-graph vertices, not ALife
        # objects, so the ALife block/custom_data/story fields are
        # absent by design.  Report that honestly instead of
        # failing the whole file or inventing values.  31 bytes is
        # the minimum ALife head (6+4+8+4) + empty custom_data (1)
        # + story ids (8).
        return {
            "section": section, "name": name, "position": position,
            "angle": angle, "game_vertex_id": None,
            "level_vertex_id": None, "object_id": None,
            "spawn_id": None, "story_id": None,
            "spawn_story_id": None, "custom_data": "",
            "cse_version": cse_version, "version": version,
            "script_version": (None if script_version == _U16_NONE
                               else script_version),
            "s_flags": s_flags, "flags": None, "distance": None,
            "direct_control": None, "respawn_time": respawn_time,
            "parent_id": None if parent_id == _U16_NONE else parent_id,
            "phantom_id": (None if phantom_id == _U16_NONE
                           else phantom_id),
            "abstract_object_id": (None
                                   if abstract_object_id == _U16_NONE
                                   else abstract_object_id),
            "game_id": game_id, "rp": rp, "const_field": const_field,
            "alife_head_present": False,
            "class_tail_bytes": r.remaining(),
        }
    object_id = r.u16("alife object_id")
    spawn_id = r.u16("spawn_id")
    game_vertex_id = r.u16("game_vertex_id")
    distance = r.f32("distance")
    _check_finite((distance,), "distance", r.pos - 4)
    direct_control = r.u32("direct_control")
    level_vertex_id = r.u32("level_vertex_id")
    flags = r.u32("flags")
    custom_data = r.zstring("custom_data", MAX_CUSTOM_DATA_BYTES)
    story_id = r.u32("story_id")
    spawn_story_id = r.u32("spawn_story_id")
    tail_start = r.pos

    entity: Dict[str, Any] = {
        "section": section,
        "name": name,
        "position": position,
        "angle": angle,
        "game_vertex_id": None if game_vertex_id == _U16_NONE else game_vertex_id,
        "level_vertex_id": (None if level_vertex_id == _U32_NONE
                            else level_vertex_id),
        "object_id": None if object_id == _U16_NONE else object_id,
        "spawn_id": spawn_id,
        "story_id": None if story_id == _U32_NONE else story_id,
        "spawn_story_id": (None if spawn_story_id == _U32_NONE
                           else spawn_story_id),
        "custom_data": custom_data,
        "cse_version": cse_version,
        "version": version,
        "script_version": (None if script_version == _U16_NONE
                           else script_version),
        "s_flags": s_flags,
        "flags": flags,
        "distance": round(distance, 4),
        "direct_control": direct_control,
        "respawn_time": respawn_time,
        "parent_id": None if parent_id == _U16_NONE else parent_id,
        "phantom_id": None if phantom_id == _U16_NONE else phantom_id,
        "abstract_object_id": (None if abstract_object_id == _U16_NONE
                               else abstract_object_id),
        "game_id": game_id,
        "rp": rp,
        "const_field": const_field,
        "alife_head_present": True,
        "class_tail_bytes": end - tail_start,
    }
    if section == "level_changer":
        entity["level_changer"] = _parse_level_changer_tail(
            data, tail_start, end, graph_levels, vertex_level)
    return entity


def _try_changer_dest(data: bytes, start: int, end: int,
                      graph_levels: Optional[Dict[int, str]],
                      vertex_level: Optional[List[int]]
                      ) -> Optional[Dict[str, Any]]:
    """Try to decode a level_changer destination block at ``start``.

    Layout: u16 dest_game_vertex_id, u32 dest_level_vertex_id,
    3f dest_position, 3f dest_angle, dest_levelZ, dest_graph_pointZ,
    u8, u8, invitationZ, u16.  A candidate is accepted only if every
    field is plausible and, when the game graph is available, the
    destination GVID really belongs to the named destination level.
    """
    try:
        r = _Reader(data, start, end)
        dest_gvid = r.u16("dest_game_vertex_id")
        dest_lvid = r.u32("dest_level_vertex_id")
        dest_pos = r.vec3("dest_position")
        dest_angle = r.vec3("dest_angle")
        dest_level = r.zstring("dest_level", 256)
        dest_graph_point = r.zstring("dest_graph_point", 256)
        silent = r.u8("silent_mode(?)")
        invitation_flag = r.u8("invitation flag(?)")
        invitation = r.zstring("invitation", 256)
        tail_u16 = r.u16("changer tail u16")
    except SpawnParseError:
        return None
    if r.pos != end:
        return None
    if not dest_level or not all(
            c.isalnum() or c in "_-" for c in dest_level):
        return None
    if vertex_level is not None:
        if dest_gvid >= len(vertex_level):
            return None
        if graph_levels is not None:
            owner = graph_levels.get(vertex_level[dest_gvid])
            if owner is not None and owner != dest_level:
                return None
    return {
        "dest_level": dest_level,
        "dest_graph_point": dest_graph_point,
        "dest_game_vertex_id": (None if dest_gvid == _U16_NONE
                                        else dest_gvid),
        "dest_level_vertex_id": (None if dest_lvid == _U32_NONE
                                 else dest_lvid),
        "dest_position": dest_pos,
        "dest_angle": dest_angle,
        "silent_mode_raw": silent,
        "invitation_flag_raw": invitation_flag,
        "invitation": invitation,
        "tail_u16_raw": tail_u16,
    }


def _parse_level_changer_tail(data: bytes, start: int, end: int,
                              graph_levels: Optional[Dict[int, str]],
                              vertex_level: Optional[List[int]]
                              ) -> Dict[str, Any]:
    """Decode the restrictor-shape + destination tail of a changer.

    Observed shapes: ``u8 restrictor_type, u8 shape_kind`` where
    kind 1 = box (48-byte matrix) and kind 0 = sphere (16 bytes),
    followed by one raw byte, then the destination block.  A few
    changers carry extra shape data, so instead of trusting one
    offset we try the two known offsets and then scan for a
    destination block that validates against the game graph; if
    nothing validates we say so honestly instead of guessing.
    """
    for offset in (start + 51, start + 19):
        dest = _try_changer_dest(data, offset, end,
                                 graph_levels, vertex_level)
        if dest is not None:
            dest["dest_offset_in_tail"] = offset - start
            return dest
    # Scan: bounded by the tail size (class tails are small; the cap
    # keeps a pathological custom_data from turning this quadratic).
    scan_limit = min(end, start + 4096)
    for offset in range(start, scan_limit):
        dest = _try_changer_dest(data, offset, end,
                                 graph_levels, vertex_level)
        if dest is not None:
            dest["dest_offset_in_tail"] = offset - start
            return dest
    return {"dest_level": None,
            "error": "destination block did not validate against the "
                     "game graph; raw tail kept opaque",
            "tail_bytes": end - start}


# ---------------------------------------------------------------------------
# Game graph (all.spawn chunk 4)
# ---------------------------------------------------------------------------

def _parse_game_graph(data: bytes, start: int, size: int) -> Dict[str, Any]:
    end = start + size
    r = _Reader(data, start, end)
    version = r.u8("graph version")
    vertex_count = r.u16("graph vertex_count")
    edge_count = r.u32("graph edge_count")
    death_point_count = r.u32("graph death_point_count")
    guid = _guid_hex(r.bytes(16, "graph guid"))
    level_count = r.u8("graph level_count")
    if vertex_count > MAX_GRAPH_VERTICES:
        raise SpawnParseError(
            "TOO_MANY_VERTICES",
            f"game graph declares {vertex_count} vertices "
            f"(cap {MAX_GRAPH_VERTICES})", start)
    if level_count > MAX_GRAPH_LEVELS:
        raise SpawnParseError(
            "TOO_MANY_LEVELS",
            f"game graph declares {level_count} levels "
            f"(cap {MAX_GRAPH_LEVELS})", start)
    levels: List[Dict[str, Any]] = []
    for _ in range(level_count):
        name = r.zstring("graph level name", 256)
        offset = r.vec3("graph level offset")
        level_id = r.u8("graph level_id")
        section = r.zstring("graph level section", 256)
        level_guid = _guid_hex(r.bytes(16, "graph level guid"))
        levels.append({"name": name, "level_id": level_id,
                       "section": section, "offset": offset,
                       "guid": level_guid, "vertex_count": 0,
                       "gvid_min": None, "gvid_max": None})
    by_id = {lvl["level_id"]: lvl for lvl in levels}
    vertex_bytes = vertex_count * 42
    r.need(vertex_bytes, "graph vertex table")
    vertices: List[Dict[str, Any]] = []
    vertex_level: List[int] = []
    for gvid in range(vertex_count):
        local = r.vec3("vertex local position")
        global_pos = r.vec3("vertex global position")
        level_id = r.u8("vertex level_id")
        level_vertex_id = r.u32("vertex level_vertex_id")
        r.bytes(13, "vertex edge bookkeeping")
        vertex_level.append(level_id)
        vertices.append({
            "game_vertex_id": gvid,
            "level_id": level_id,
            "level": by_id.get(level_id, {}).get("name"),
            "level_vertex_id": level_vertex_id,
            "local_position": local,
            "global_position": global_pos,
        })
        lvl = by_id.get(level_id)
        if lvl is not None:
            lvl["vertex_count"] += 1
            if lvl["gvid_min"] is None:
                lvl["gvid_min"] = gvid
            lvl["gvid_max"] = gvid
    return {
        "version": version,
        "guid": guid,
        "vertex_count": vertex_count,
        "edge_count": edge_count,
        "death_point_count_raw": death_point_count,
        "levels": levels,
        "vertices": vertices,
        "vertex_level": vertex_level,
        "undecoded_tail_bytes": end - r.pos,
    }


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


# ---------------------------------------------------------------------------
# all.spawn
# ---------------------------------------------------------------------------

def parse_all_spawn(data: bytes) -> Dict[str, Any]:
    """Parse a complete ``all.spawn`` byte string (read-only)."""
    if len(data) > MAX_SPAWN_FILE_BYTES:
        raise SpawnParseError(
            "FILE_TOO_LARGE",
            f"all.spawn is {len(data)} bytes (cap {MAX_SPAWN_FILE_BYTES})")
    chunks = _iter_chunks(data, 0, len(data), "all.spawn")
    by_id: Dict[int, Tuple[int, int]] = {}
    for cid, pos, sz in chunks:
        if cid in by_id:
            raise SpawnParseError(
                "DUPLICATE_CHUNK", f"all.spawn chunk {cid} appears twice",
                pos - 8)
        by_id[cid] = (pos, sz)
    for required in (0, 1):
        if required not in by_id:
            raise SpawnParseError(
                "MISSING_CHUNK",
                f"all.spawn lacks required chunk {required} "
                f"(present: {sorted(by_id)})", 0)

    # Header
    hpos, hsize = by_id[0]
    if hsize != 44:
        raise SpawnParseError(
            "BAD_HEADER_SIZE",
            f"all.spawn header chunk is {hsize} bytes, expected 44", hpos)
    hr = _Reader(data, hpos, hpos + hsize)
    header = {
        "version": hr.u32("header version"),
        "spawn_guid": _guid_hex(hr.bytes(16, "spawn guid")),
        "graph_guid": _guid_hex(hr.bytes(16, "graph guid")),
        "entity_count": hr.u32("header entity_count"),
        "level_count": hr.u32("header level_count"),
    }
    if header["entity_count"] > MAX_ENTITIES:
        raise SpawnParseError(
            "TOO_MANY_ENTITIES",
            f"all.spawn header declares {header['entity_count']} "
            f"entities (cap {MAX_ENTITIES})", hpos)

    # Game graph first: entity level resolution + changer validation
    # depend on it.  A missing graph chunk is reported, not fatal:
    # entities still parse, their level just stays unresolved.
    graph: Optional[Dict[str, Any]] = None
    warnings: List[str] = []
    if 4 in by_id:
        gpos, gsize = by_id[4]
        graph = _parse_game_graph(data, gpos, gsize)
        if graph["guid"] != header["graph_guid"]:
            warnings.append(
                "game graph GUID does not match the all.spawn header "
                "graph GUID (graph may belong to another spawn file)")
        if len(graph["levels"]) != header["level_count"]:
            warnings.append(
                f"header level_count={header['level_count']} but game "
                f"graph lists {len(graph['levels'])} levels")
    else:
        warnings.append(
            "all.spawn has no game graph chunk (4); entity levels "
            "cannot be resolved from GVIDs")
    graph_levels = ({lvl["level_id"]: lvl["name"]
                     for lvl in graph["levels"]} if graph else None)
    vertex_level = graph["vertex_level"] if graph else None

    entities = _parse_alife_entities(data, by_id[1], header,
                                     graph_levels, vertex_level)

    patrol_info: Optional[Dict[str, Any]] = None
    if 3 in by_id:
        ppos, psize = by_id[3]
        patrol_info = _parse_patrols(data, ppos, psize)
    else:
        warnings.append("all.spawn has no patrol chunk (3)")

    position_records: Optional[Dict[str, Any]] = None
    if 2 in by_id:
        cpos, csize = by_id[2]
        position_records = _parse_position_records(data, cpos, csize)

    unknown_chunks = [cid for cid in sorted(by_id) if cid not in (0, 1, 2, 3, 4)]
    if unknown_chunks:
        warnings.append(
            f"unknown top-level chunks kept opaque: {unknown_chunks}")

    return {
        "kind": "all.spawn",
        "size_bytes": len(data),
        "header": header,
        "chunks": [{"id": cid, "size": sz}
                   for cid, _pos, sz in chunks],
        "entities": entities,
        "graph": graph,
        "patrols": patrol_info["patrols"] if patrol_info else [],
        "patrol_declared_count": (patrol_info["declared_count"]
                                  if patrol_info else None),
        "patrol_total_points": (patrol_info["total_points"]
                                if patrol_info else None),
        "position_records": position_records,
        "warnings": warnings,
    }


def _parse_position_records(data: bytes, start: int,
                            size: int) -> Dict[str, Any]:
    """Chunk 2 shape check only; semantics unconfirmed (see module doc)."""
    if size < 4:
        raise SpawnParseError(
            "TRUNCATED", "position-record chunk shorter than its count",
            start)
    count = struct.unpack_from("<I", data, start)[0]
    expected = 4 + count * 20
    if expected != size:
        raise SpawnParseError(
            "COUNT_MISMATCH",
            f"position-record chunk declares {count} records "
            f"({expected} bytes) but is {size} bytes", start)
    return {"count": count, "record_bytes": 20,
            "semantics": "unconfirmed (position + level_vertex_id + "
                         "float per record); not interpreted"}


def _parse_alife_entities(data: bytes, chunk: Tuple[int, int],
                          header: Dict[str, Any],
                          graph_levels: Optional[Dict[int, str]],
                          vertex_level: Optional[List[int]]
                          ) -> List[Dict[str, Any]]:
    start, size = chunk
    subs = _iter_chunks(data, start, start + size, "alife chunk")
    by_id = {cid: (pos, sz) for cid, pos, sz in subs}
    if 0 not in by_id or 1 not in by_id:
        raise SpawnParseError(
            "MISSING_SUBCHUNK",
            "alife chunk lacks count (0) or records (1) subchunk", start)
    count_pos, count_size = by_id[0]
    if count_size != 4:
        raise SpawnParseError(
            "BAD_COUNT_CHUNK",
            f"alife count subchunk is {count_size} bytes, expected 4",
            count_pos)
    declared = struct.unpack_from("<I", data, count_pos)[0]
    if declared > MAX_ENTITIES:
        raise SpawnParseError(
            "TOO_MANY_ENTITIES",
            f"alife chunk declares {declared} entities "
            f"(cap {MAX_ENTITIES})", count_pos)
    if declared != header["entity_count"]:
        raise SpawnParseError(
            "COUNT_MISMATCH",
            f"header entity_count={header['entity_count']} but alife "
            f"chunk declares {declared}", count_pos)
    rec_pos, rec_size = by_id[1]
    records = _iter_chunks(data, rec_pos, rec_pos + rec_size,
                           "alife records")
    if len(records) != declared:
        raise SpawnParseError(
            "COUNT_MISMATCH",
            f"alife chunk declares {declared} entities but contains "
            f"{len(records)} records", rec_pos)

    entities: List[Dict[str, Any]] = []
    for index, (cid, pos, sz) in enumerate(records):
        if cid != index:
            raise SpawnParseError(
                "RECORD_ID_MISMATCH",
                f"alife record {index} has chunk id {cid}", pos - 8)
        r = _Reader(data, pos, pos + sz)
        r.u32("record unknown field 0")
        r.u32("record unknown field 1")
        wrapper_object_id = r.u16("record object_id")
        r.u16("record unknown field 2")
        r.u16("record unknown field 3")
        wrapper_spawn_id = r.u16("record spawn_id")
        r.u16("record unknown field 4")
        spawn_entity: Optional[Dict[str, Any]] = None
        update_bytes = 0
        for scid, spos, ssz in _iter_chunks(data, r.pos, pos + sz,
                                            f"alife record {index}"):
            if scid == 0:
                sr = _Reader(data, spos, spos + ssz)
                cse_len = sr.u16("cse length")
                if cse_len != sr.remaining():
                    raise SpawnParseError(
                        "CSE_LENGTH_MISMATCH",
                        f"alife record {index}: CSE length field "
                        f"{cse_len} != remaining {sr.remaining()} bytes",
                        spos)
                spawn_entity = _parse_cse(data, sr.pos, spos + ssz,
                                          graph_levels, vertex_level)
            elif scid == 1:
                update_bytes = ssz
        if spawn_entity is None:
            raise SpawnParseError(
                "MISSING_SUBCHUNK",
                f"alife record {index} has no spawn-data subchunk (0)",
                pos)
        spawn_entity["index"] = index
        spawn_entity["wrapper_object_id"] = wrapper_object_id
        spawn_entity["wrapper_spawn_id"] = wrapper_spawn_id
        spawn_entity["update_bytes"] = update_bytes
        gvid = spawn_entity["game_vertex_id"]
        if gvid is not None and vertex_level is not None:
            if gvid < len(vertex_level):
                level_id = vertex_level[gvid]
                spawn_entity["level_id"] = level_id
                spawn_entity["level"] = (graph_levels or {}).get(level_id)
            else:
                spawn_entity["level_id"] = None
                spawn_entity["level"] = None
                spawn_entity["gvid_out_of_graph"] = True
        else:
            spawn_entity["level_id"] = None
            spawn_entity["level"] = None
        entities.append(spawn_entity)
    return entities


# ---------------------------------------------------------------------------
# level.spawn
# ---------------------------------------------------------------------------

def parse_level_spawn(data: bytes, level_name: Optional[str] = None
                      ) -> Dict[str, Any]:
    """Parse a ``level.spawn`` byte string (flat entity chunk stream)."""
    if len(data) > MAX_SPAWN_FILE_BYTES:
        raise SpawnParseError(
            "FILE_TOO_LARGE",
            f"level.spawn is {len(data)} bytes "
            f"(cap {MAX_SPAWN_FILE_BYTES})")
    if not data:
        raise SpawnParseError("EMPTY_FILE", "level.spawn is empty", 0)
    records = _iter_chunks(data, 0, len(data), "level.spawn")
    if len(records) > MAX_ENTITIES:
        raise SpawnParseError(
            "TOO_MANY_ENTITIES",
            f"level.spawn contains {len(records)} entities "
            f"(cap {MAX_ENTITIES})", 0)
    entities: List[Dict[str, Any]] = []
    for index, (cid, pos, sz) in enumerate(records):
        if cid != index:
            raise SpawnParseError(
                "RECORD_ID_MISMATCH",
                f"level.spawn record {index} has chunk id {cid}", pos - 8)
        entity = _parse_cse(data, pos, pos + sz)
        entity["index"] = index
        entity["level"] = level_name
        entity["level_id"] = None
        entities.append(entity)
    return {
        "kind": "level.spawn",
        "level": level_name,
        "size_bytes": len(data),
        "entities": entities,
        "warnings": [],
    }
