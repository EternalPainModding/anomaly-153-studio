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

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Focused implementation modules (each owns one cohesive group); the
# from-imports below both load them and re-export their public/private
# names, so the facade defines no logic of its own.

# Re-export the complete historical namespace: caps/flags, the error
# type, the reader/chunk helpers, the CSE/game-graph/patrol decoders,
# the document entry points and the monolith's stdlib/typing imports.
# The shell defines no logic; behaviour lives in the focused modules.
from spawn_parser_reader import (  # noqa: E402
    MAX_CHUNKS,
    MAX_CUSTOM_DATA_BYTES,
    MAX_ENTITIES,
    MAX_GRAPH_LEVELS,
    MAX_GRAPH_VERTICES,
    MAX_PATROL_POINTS,
    MAX_PATROLS,
    MAX_SPAWN_FILE_BYTES,
    MAX_STRING_BYTES,
    SpawnParseError,
    _COMPRESSED_FLAG,
    _Reader,
    _U16_NONE,
    _U32_NONE,
    _check_finite,
    _guid_hex,
    _iter_chunks,
)
from spawn_parser_cse import (  # noqa: E402
    _parse_cse,
    _parse_level_changer_tail,
    _try_changer_dest,
)
from spawn_parser_graph import _parse_game_graph  # noqa: E402
from spawn_parser_patrols import (  # noqa: E402
    _parse_patrol_point,
    _parse_patrols,
)
from spawn_parser_document import (  # noqa: E402
    _parse_alife_entities,
    _parse_position_records,
    parse_all_spawn,
    parse_level_spawn,
)

import math  # noqa: E402
import struct  # noqa: E402
from typing import Any, Dict, List, Optional, Tuple  # noqa: E402
