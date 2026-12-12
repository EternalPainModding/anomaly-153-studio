#!/usr/bin/env python3
"""Phase 1 viewer tests. No S.T.A.L.K.E.R. .db0 archives required."""
from __future__ import annotations

import gzip
import json
import struct
import sys
import time
import warnings
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import db0_vfs  # noqa: E402
import placement_service  # noqa: E402
import viewer_payload  # noqa: E402


def test_gzip_roundtrip_and_skip_tiny() -> None:
    raw = (b"level-geom-vertex-" * 400)
    body, encoded = viewer_payload.maybe_gzip(raw, True)
    assert encoded is True
    assert gzip.decompress(body) == raw
    tiny, tiny_encoded = viewer_payload.maybe_gzip(b"small", True)
    assert tiny == b"small" and tiny_encoded is False
    plain, plain_encoded = viewer_payload.maybe_gzip(raw, False)
    assert plain == raw and plain_encoded is False
    assert viewer_payload.accepts_gzip("gzip, deflate") is True
    assert viewer_payload.accepts_gzip(None) is False
    assert viewer_payload.parse_lod("2") == 2
    assert viewer_payload.parse_lod("99") == 8
    assert viewer_payload.parse_lod("nope") == 1


def test_lru_and_disk_cache(tmp_path: Path | None = None) -> None:
    viewer_payload.memory_clear()
    viewer_payload.memory_put("geom", "l01_escape", b"A" * 32, limit=2)
    viewer_payload.memory_put("geom", "jupiter", b"B" * 32, limit=2)
    viewer_payload.memory_put("geom", "zaton", b"C" * 32, limit=2)
    assert viewer_payload.memory_get("geom", "l01_escape") is None
    assert viewer_payload.memory_get("geom", "jupiter") == b"B" * 32
    assert viewer_payload.memory_get("geom", "zaton") == b"C" * 32
    folder = tmp_path or (ROOT / ".studio_cache" / "phase1_test_payloads")
    if tmp_path is None:
        folder.mkdir(parents=True, exist_ok=True)
    viewer_payload.write_disk_payload(folder, "cform", "l01_escape", b"0123456789abcdef", max_files=2)
    time.sleep(0.02)
    viewer_payload.write_disk_payload(folder, "cform", "jupiter", b"fedcba9876543210", max_files=2)
    time.sleep(0.02)
    viewer_payload.write_disk_payload(folder, "cform", "zaton", b"zzzzzzzzzzzzzzzz", max_files=2)
    names = sorted(p.name for p in folder.glob("*.bin"))
    assert len(names) <= 2
    assert viewer_payload.read_disk_payload(folder, "cform", "zaton") == b"zzzzzzzzzzzzzzzz"
    if tmp_path is None:
        for path in folder.glob("*.bin"):
            path.unlink()


def test_pillow_means_without_getdata() -> None:
    image = Image.new("RGB", (2, 2))
    image.putpixel((0, 0), (0, 0, 0))
    image.putpixel((1, 0), (10, 20, 30))
    image.putpixel((0, 1), (10, 20, 30))
    image.putpixel((1, 1), (20, 40, 60))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        means = viewer_payload.rgb_channel_means(image)
    assert not any("getdata" in str(item.message).lower() for item in caught)
    assert means == (10.0, 20.0, 30.0)


def test_geom_lod_keeps_vertices() -> None:
    groups = [{"tex": "wall", "start": 0, "count": 6, "tile_idx": 0, "alpha": False, "draws": [[0, 6, 0, 4]]}]
    blob = json.dumps(groups).encode("utf-8")
    pad = (4 - (len(blob) & 3)) & 3
    blob += b" " * pad
    verts = 4
    positions = struct.pack("<12f", 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1)
    normals = struct.pack("<12f", *([0, 1, 0] * 4))
    uvs = struct.pack("<8f", *([0, 0] * 4))
    tiles = struct.pack("<8f", *([0, 0] * 4))
    indices = struct.pack("<6I", 0, 1, 2, 0, 2, 3)
    header = struct.pack("<IIII", viewer_payload.GEOM_MAGIC_TILE, verts, 6, len(blob))
    payload = header + blob + positions + normals + uvs + tiles + indices
    reduced = viewer_payload.decimate_geom_payload(payload, stride=2)
    layout = viewer_payload._geom_layout(reduced)
    assert layout is not None
    magic, out_verts, out_inds, json_len, idx_off = layout
    assert magic == viewer_payload.GEOM_MAGIC_TILE
    assert out_verts == verts
    assert out_inds == 3
    original_pos = payload[16 + len(blob):16 + len(blob) + verts * 12]
    reduced_pos = reduced[16 + json_len:16 + json_len + verts * 12]
    assert reduced_pos == original_pos
    same = viewer_payload.decimate_geom_payload(payload, stride=1)
    assert same == payload


def test_liblzo2_lookup_order() -> None:
    seen = []

    def finder(name):
        assert name == "lzo2"
        return "/usr/lib64/liblzo2.so.2"

    def loader(path):
        seen.append(path)
        if path == "/usr/lib64/liblzo2.so.2":
            raise OSError("missing on this distro")
        return {"path": path}

    lib = db0_vfs.load_liblzo2(finder=finder, loader=loader)
    assert seen[0] == "/usr/lib64/liblzo2.so.2"
    assert lib["path"] == "liblzo2.so.2"
    real = db0_vfs.load_liblzo2()
    assert hasattr(real, "lzo1x_decompress_safe")


def test_placement_move_keeps_one_object() -> None:
    placement_service.CURRENT_STATE["placed_objects"] = []
    placement_service.UNDO_STACK.clear()
    placement_service.REDO_STACK.clear()
    placed = placement_service.handle_placement_action({
        "op": "place",
        "level": "l01_escape",
        "section": "quest_case_01",
        "mesh": "dynamics\\equipments\\quest\\box_black.ogf",
        "category": "item",
        "x": 1.0,
        "y": 2.0,
        "z": 3.0,
        "name": "phase1_case",
    })
    assert placed["ok"] is True
    assert len(placed["objects"]) == 1
    obj_id = placed["object"]["id"]
    moved = placement_service.handle_placement_action({
        "op": "move",
        "id": obj_id,
        "level": "l01_escape",
        "x": 8.5,
        "y": 2.0,
        "z": -4.25,
    })
    assert moved["ok"] is True
    assert len(moved["objects"]) == 1
    assert moved["objects"][0]["id"] == obj_id
    assert moved["objects"][0]["x"] == 8.5
    assert moved["objects"][0]["z"] == -4.25
    undone = placement_service.perform_undo()
    restored = [o for o in undone["state"]["placed_objects"] if o.get("level") == "l01_escape"]
    assert len(restored) == 1
    assert restored[0]["id"] == obj_id
    assert restored[0]["x"] == 1.0
    redone = placement_service.perform_redo()
    again = [o for o in redone["state"]["placed_objects"] if o.get("level") == "l01_escape"]
    assert len(again) == 1
    assert again[0]["x"] == 8.5


def _frontend_sources() -> str:
    parts = [(ROOT / "frontend" / "index.html").read_text(encoding="utf-8")]
    for path in sorted((ROOT / "frontend" / "js").glob("*.js")):
        parts.append(path.read_text(encoding="utf-8"))
    parts.append((ROOT / "frontend" / "studio_asset_registry.js").read_text(encoding="utf-8"))
    return "\n".join(parts)


def test_viewer_sources_use_canonical_path() -> None:
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    sources = _frontend_sources()
    assert "cdnjs.cloudflare.com" not in sources
    assert "cdn.jsdelivr.net" not in sources
    assert "/vendor/three/r128/three.min.js" in html
    assert "webglcontextlost" in sources
    assert "webglcontextrestored" in sources
    assert "AbortController" in sources or "createLoadState" in sources
    assert "isSpawnEntity" in sources
    assert "hideSourceTriangles" in sources
    assert "selectionWire" in sources
    assert "syncStaticVisualWireframes" in sources
    assert "clearAll3DSelection" in sources
    assert "record.boxWire = boxWire" in sources or "boxWire," in sources
    assert "clearAll3DSelection();" in sources
    assert "cage.visible = Boolean(selected)" in sources
    assert "scene.remove(studioPlacementGroup3D)" not in sources
    assert "meshToken" in sources
    assert "moveInPlace" in sources
    assert "getdata(" not in (ROOT / "backend" / "server.py").read_text(encoding="utf-8")


def main() -> int:
    test_gzip_roundtrip_and_skip_tiny()
    test_lru_and_disk_cache()
    test_pillow_means_without_getdata()
    test_geom_lod_keeps_vertices()
    test_liblzo2_lookup_order()
    test_placement_move_keeps_one_object()
    test_viewer_sources_use_canonical_path()
    print("phase 1 viewer tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
