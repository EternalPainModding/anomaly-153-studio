"""``all.spawn`` and ``level.spawn`` document parsing.

Top-level chunk dispatch, the ALife record wrapper, the position-record
shape check and the flat ``level.spawn`` stream.
"""
from __future__ import annotations

import struct
from typing import Any, Dict, List, Optional, Tuple

import spawn_parser_cse as _cse
import spawn_parser_graph as _graph
import spawn_parser_patrols as _patrols
from spawn_parser_reader import (
    MAX_ENTITIES,
    MAX_SPAWN_FILE_BYTES,
    SpawnParseError,
    _Reader,
    _guid_hex,
    _iter_chunks,
)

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
        graph = _graph._parse_game_graph(data, gpos, gsize)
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
        patrol_info = _patrols._parse_patrols(data, ppos, psize)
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
                spawn_entity = _cse._parse_cse(data, sr.pos, spos + ssz,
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
        entity = _cse._parse_cse(data, pos, pos + sz)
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
