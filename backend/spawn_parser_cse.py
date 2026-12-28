"""CSE entity head and ``level_changer`` destination decoding.

Parses the common per-entity serialization head and, for
``level_changer`` entities, validates and decodes the destination
block.  Restrictor shapes and other class tails stay opaque.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from spawn_parser_reader import (
    MAX_CUSTOM_DATA_BYTES,
    MAX_STRING_BYTES,
    SpawnParseError,
    _Reader,
    _U16_NONE,
    _U32_NONE,
    _check_finite,
)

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


