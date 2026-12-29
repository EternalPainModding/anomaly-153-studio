"""Synthetic level.cform / .spawn bytes for hermetic Playwright E2E (M5.1).

Not game assets: generated at test/runtime only; never committed (.spawn/.cform
are blocked by cli/release_gate_check.py).
"""
from __future__ import annotations

import struct
from pathlib import Path


def write_minimal_cform(path: Path) -> None:
    """Flat triangle large enough for spawn placement queries."""
    verts = [(0.0, 0.0, 0.0), (200.0, 0.0, 0.0), (0.0, 200.0, 0.0)]
    faces = [(0, 1, 2, 0)]
    vertcount = len(verts)
    facecount = len(faces)
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    header = struct.pack(
        "<IIIffffff",
        1,
        vertcount,
        facecount,
        min(xs),
        min(ys),
        min(zs),
        max(xs),
        max(ys),
        max(zs),
    )
    body = b""
    for v in verts:
        body += struct.pack("<3f", *v)
    for f in faces:
        body += struct.pack("<IIII", *f)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + body)


def write_minimal_level_ai(path: Path) -> None:
    """Placeholder AI nav mesh file for hermetic spawn/pre-flight checks."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        path.write_bytes(b"STUDIO_E2E_LEVEL_AI_PLACEHOLDER\n")


def _chunk(cid: int, body: bytes) -> bytes:
    return struct.pack("<II", cid, len(body)) + body


def _z(text: str) -> bytes:
    return text.encode("cp1251") + b"\x00"


def _cse(
    section: str = "campfire",
    name: str = "test_campfire",
    pos=(1.0, 2.0, 3.0),
    gvid: int = 362,
    lvid: int = 20328,
    object_id: int = 0,
    spawn_id: int = 200,
    custom: str = "",
    tail: bytes = b"\x01\x02\x03",
) -> bytes:
    body = struct.pack("<H", 1) + _z(section) + _z(name)
    body += bytes([0, 254])
    body += struct.pack("<3f", *pos) + struct.pack("<3f", 0.0, 1.5, 0.0)
    body += struct.pack("<7H", 0, 0xFFFF, 0xFFFF, 0xFFFF, 0x21, 128, 0xFFFF)
    body += struct.pack("<I", 12)
    body += struct.pack("<3H", object_id, spawn_id, gvid)
    body += struct.pack("<f", 5.6)
    body += struct.pack("<II", 1, lvid)
    body += struct.pack("<I", 0xFFFFFF3E)
    body += _z(custom)
    body += struct.pack("<II", 0xFFFFFFFF, 0xFFFFFFFF)
    body += tail
    return body


def _changer_tail(dest_level: str = "l02_garbage", dest_gvid: int = 641, dest_lvid: int = 186053) -> bytes:
    body = bytes([1, 1]) + b"\x00" * 48 + b"\x00"
    body += struct.pack("<HI", dest_gvid, dest_lvid)
    body += struct.pack("<3f", 10.0, 0.0, -5.0)
    body += struct.pack("<3f", 0.0, 3.14, 0.0)
    body += _z(dest_level) + _z("gar_actor_spawn")
    body += bytes([1, 1]) + _z("level_changer_invitation")
    body += struct.pack("<H", 26)
    return body


def _game_graph() -> bytes:
    # GVID/LV pairs mirror index/game_graph_gvids.json so the synthetic
    # fixture passes the export pre-flight's GVID scope check once the
    # auto-save writes the full spawn list as an override script.
    levels = [("l01_escape", 2, "level01"), ("l02_garbage", 3, "level02")]
    body = struct.pack("<BHI", 10, 3, 4) + struct.pack("<I", 100)
    body += bytes(range(16)) + bytes([len(levels)])
    for name, level_id, section in levels:
        body += _z(name) + struct.pack("<3f", 0.0, 1000.0, 0.0)
        body += bytes([level_id]) + _z(section) + bytes(range(16, 32))
    for gvid, level_id, lvid in ((362, 2, 20328), (641, 3, 186053), (363, 2, 2294)):
        body += struct.pack("<3f", float(gvid), 0.0, 0.0)
        body += struct.pack("<3f", float(gvid), 1000.0, 0.0)
        body += bytes([level_id]) + struct.pack("<I", lvid) + b"\x00" * 13
    body += b"\x00" * 64
    return body


def write_all_spawn(path: Path) -> None:
    entities = [
        _cse(),
        _cse(
            section="level_changer",
            name="esc_to_garbage",
            object_id=1,
            custom="[pt_move_if_reject]\npath = esc_way\n",
            tail=_changer_tail(),
        ),
    ]
    records = b""
    for i, ent in enumerate(entities):
        wrapper = struct.pack("<IIHHHHH", 0, 2, i, 1, 0, 200 + i, 0)
        spawn_chunk = _chunk(0, struct.pack("<H", len(ent)) + ent)
        update_chunk = _chunk(1, struct.pack("<I", 2))
        records += _chunk(i, wrapper + spawn_chunk + update_chunk)
    alife = _chunk(0, struct.pack("<I", len(entities))) + _chunk(1, records)
    header = struct.pack("<I", 10) + bytes(range(16)) + bytes(range(16)) + struct.pack("<II", len(entities), 2)
    position_records = struct.pack("<I", 1) + struct.pack("<3fIf", 1.0, 2.0, 3.0, 99, 17.5)
    patrol_inner = _chunk(0, struct.pack("<I", 0)) + _chunk(
        1,
        _z("wp00") + struct.pack("<3f", 1.0, 2.0, 3.0) + struct.pack("<II", 0, 4242) + struct.pack("<H", 0x5500),
    )
    point_body = _chunk(0, patrol_inner)
    points = _chunk(0, point_body)
    inner = _chunk(0, struct.pack("<I", 1)) + _chunk(1, points) + _chunk(2, b"\x00" * 8)
    patrol = _chunk(0, inner)
    patrol_body = _chunk(0, struct.pack("<I", 1)) + _chunk(1, patrol)
    parts = [
        _chunk(0, header),
        _chunk(1, alife),
        _chunk(2, position_records),
        _chunk(3, patrol_body),
        _chunk(4, _game_graph()),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(parts))


def write_level_spawn(path: Path) -> None:
    # Full graph point with a real GVID/LV: truncating the CSE here used
    # to zero the vertex ids, so the auto-saved override script carried a
    # GVID 0 that the export pre-flight attributed to another level.
    gp = _cse(section="graph_point", name="esc_graph_point")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_chunk(0, _cse()) + _chunk(1, gp))


def ensure_e2e_anomaly_gamedata(fixture_root: Path) -> None:
    """Write minimal synthetic game files under fixture_root/gamedata."""
    gd = fixture_root / "gamedata"
    write_minimal_cform(gd / "levels" / "l01_escape" / "level.cform")
    write_minimal_level_ai(gd / "levels" / "l01_escape" / "level.ai")
    write_all_spawn(gd / "spawns" / "all.spawn")
    write_level_spawn(gd / "levels" / "l01_escape" / "level.spawn")