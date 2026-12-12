#!/usr/bin/env python3
"""Stripped-down core routes and vanilla Anomaly 1.5.3 quest export."""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import placement_service  # noqa: E402
import server  # noqa: E402


def reset_editor() -> None:
    placement_service.CURRENT_STATE["placed_objects"] = []
    placement_service.CURRENT_STATE["quests"] = []
    placement_service.UNDO_STACK.clear()
    placement_service.REDO_STACK.clear()


def call(method: str, path: str, body: dict | None = None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, content_type, payload = server.dispatch_inprocess_request(method, path, raw)
    if "json" in content_type:
        return status, json.loads(payload.decode("utf-8"))
    return status, payload


def test_levels_catalog_and_unknown() -> None:
    status, levels = call("GET", "/api/levels")
    assert status == 200 and levels["ok"] is True
    assert levels["count"] >= 1 and levels["levels"][0]["level"]
    status, catalog = call("GET", "/api/spawns/catalog?category=stalker_sections&limit=2")
    assert status == 200 and catalog["ok"] is True
    assert 1 <= len(catalog["items"]) <= 2
    status, missing = call("POST", "/api/not_a_route", {})
    assert status == 404 and missing["code"] == "UNKNOWN_ENDPOINT"
    status, bad = call("POST", "/api/quests", {"id": "9bad", "title": "Nope"})
    assert bad["ok"] is False and bad["code"] == "INVALID_QUEST"


def test_place_quest_and_export() -> None:
    reset_editor()
    status, placed = call("POST", "/api/placement/action", {
        "op": "place",
        "level": "l01_escape",
        "section": "sim_default_stalker_0",
        "name": "cordon_npc",
        "mesh": "actors/stalker_neutral/stalker_neutral_1.ogf",
        "category": "npc",
        "x": 1,
        "y": 2,
        "z": 3,
    })
    assert status == 200 and placed["ok"] is True and len(placed["objects"]) == 1
    obj_id = placed["object"]["id"]
    status, moved = call("POST", "/api/placement/action", {
        "op": "move", "id": obj_id, "level": "l01_escape", "x": 8.5, "y": 2, "z": 3,
    })
    assert moved["ok"] is True and moved["object"]["x"] == 8.5 and len(moved["objects"]) == 1
    status, undone = call("POST", "/api/undo", {})
    assert undone["ok"] is True
    restored = [obj for obj in undone["state"]["placed_objects"] if obj.get("level") == "l01_escape"]
    assert len(restored) == 1 and restored[0]["x"] == 1
    status, quest = call("POST", "/api/quests", {
        "id": "esc_meet_wolf",
        "title": "Meet Wolf",
        "description": "Talk to the rookie trainer.",
        "giver": "wolf",
        "objective_type": "talk",
        "level": "l01_escape",
        "x": 12.5,
        "y": 1,
        "z": -4,
        "reward": "500 RU",
        "dialog": "I have work for you.",
    })
    assert status == 200 and quest["quest"]["title"] == "Meet Wolf"
    status, listed = call("GET", "/api/quests")
    assert any(item["id"] == "esc_meet_wolf" for item in listed["quests"])
    status, exported = call("POST", "/api/export_mod", {"mod_name": "CoreRouteCheck", "version": "0.2.0"})
    assert exported["ok"] is True and exported["quest_count"] >= 1 and exported["spawn_count"] >= 1
    status, blob = call("GET", exported["download_url"])
    assert status == 200 and isinstance(blob, bytes)
    archive = zipfile.ZipFile(io.BytesIO(blob))
    names = archive.namelist()
    assert "meta.ini" in names
    ltx = archive.read("gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx").decode("cp1251")
    xml = archive.read("gamedata/configs/text/eng/st_anomaly_studio_custom.xml").decode("cp1251")
    scripts = [name for name in names if name.endswith(".script")]
    assert len(scripts) == 1
    script = archive.read(scripts[0]).decode("cp1251", "replace")
    assert "[esc_meet_wolf]" in ltx
    assert "st_esc_meet_wolf_title" in ltx
    assert "Meet Wolf" in xml
    assert "sim_default_stalker_0" in script
    zip_path = ROOT / "exports" / exported["zip_filename"]
    if zip_path.is_file():
        zip_path.unlink()


def main() -> int:
    test_levels_catalog_and_unknown()
    test_place_quest_and_export()
    print("core route tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
