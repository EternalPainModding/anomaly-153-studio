"""Game-graph parsing for ``all.spawn`` chunk 4.

Decodes the level list, the vertex table and per-level vertex ranges.
Edges and death points are measured but intentionally left opaque.
"""
from __future__ import annotations

from typing import Any, Dict, List

from spawn_parser_reader import (
    MAX_GRAPH_LEVELS,
    MAX_GRAPH_VERTICES,
    SpawnParseError,
    _Reader,
    _guid_hex,
)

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


