#!/usr/bin/env python3
"""
One-click vanilla S.T.A.L.K.E.R. Anomaly 1.5.3 mod export.
Packages placed spawns and editor quests. No third-party mod packs.
Author / Credits: EternalPain
"""
from __future__ import annotations

import os
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import placement_service

MAX_QUESTS = 200
MAX_SPAWNS = 5000

STUDIO_ROOT = (
    Path(os.environ["ANOMALY_STUDIO_ROOT"]).resolve()
    if os.environ.get("ANOMALY_STUDIO_ROOT")
    else (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent)
)
EXPORTS_DIR = STUDIO_ROOT / "exports"


def _safe_token(raw: str, fallback: str) -> str:
    token = re.sub(r"[^A-Za-z0-9_\-]+", "_", str(raw or "")).strip("_")
    return (token or fallback)[:48]


def _xml_escape(text: str) -> str:
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _quests() -> List[Dict[str, Any]]:
    rows = placement_service.CURRENT_STATE.get("quests") or []
    if not isinstance(rows, list):
        return []
    return [row for row in rows[:MAX_QUESTS] if isinstance(row, dict) and row.get("id")]


def _spawns() -> List[Dict[str, Any]]:
    rows = placement_service.CURRENT_STATE.get("placed_objects") or []
    if not isinstance(rows, list):
        return []
    return [row for row in rows[:MAX_SPAWNS] if isinstance(row, dict)]


def _task_ltx(mod_name: str, quests: List[Dict[str, Any]]) -> str:
    lines = [
        f"; {mod_name}",
        "; Vanilla S.T.A.L.K.E.R. Anomaly 1.5.3 task file",
        f"; Exported {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "; Author / Credits: EternalPain",
        "",
    ]
    limit = min(len(quests), MAX_QUESTS)
    for index in range(limit):
        quest = quests[index]
        quest_id = _safe_token(quest.get("id"), f"quest_{index + 1}")
        lines.extend([
            f"[{quest_id}]",
            "icon = ui_inGame2_Put_v_pripyat",
            "storyline = true",
            "prior = 25",
            f"title = st_{quest_id}_title",
            f"descr = st_{quest_id}_descr",
            f"target = {quest.get('level') or 'l01_escape'}",
            f"condlist_0 = {{+info_{quest_id}_done}} complete",
            f"; objective = {quest.get('objective_type') or 'reach'}",
            f"; giver = {quest.get('giver') or ''}",
            f"; target_pos = {quest.get('x', 0)},{quest.get('y', 0)},{quest.get('z', 0)}",
            f"; reward = {quest.get('reward') or ''}",
            f"; dialog = {quest.get('dialog') or ''}",
            "",
        ])
    return "\n".join(lines)


def _string_xml(quests: List[Dict[str, Any]]) -> str:
    lines = ['<?xml version="1.0" encoding="windows-1251" ?>', "<string_table>"]
    limit = min(len(quests), MAX_QUESTS)
    for index in range(limit):
        quest = quests[index]
        quest_id = _safe_token(quest.get("id"), f"quest_{index + 1}")
        title = _xml_escape(quest.get("title") or quest_id)
        descr = _xml_escape(quest.get("description") or "")
        lines.append(f'  <string id="st_{quest_id}_title"><text>{title}</text></string>')
        lines.append(f'  <string id="st_{quest_id}_descr"><text>{descr}</text></string>')
    lines.append("</string_table>")
    return "\n".join(lines) + "\n"


def _spawn_script(mod_name: str, spawns: List[Dict[str, Any]]) -> str:
    import project_service
    import settings_service
    active = str(settings_service.load_settings().get("active_project") or "default")
    placement_service.CURRENT_STATE["project"] = active
    generated = project_service.generate_lua_spawn_script(active, write_to_disk=True)
    code = generated.get("lua_code") if isinstance(generated, dict) else ""
    if code:
        return str(code)
    return f"-- {mod_name}\n-- placed {len(spawns)}\n"


def _meta_ini(mod_name: str, version: str) -> str:
    return "\n".join([
        "[General]",
        "gameName=stalkeranomaly",
        "modid=0",
        f"version={version}",
        "category=\"Quests, Storylines & Gameplay\"",
        f"comments=Vanilla Anomaly 1.5.3 mod exported from Anomaly Studio ({mod_name})",
        "",
    ])


def export_vanilla_mod(payload: Dict[str, Any] | None) -> Dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    mod_name = _safe_token(body.get("mod_name") or "Anomaly_Studio_Mod", "Anomaly_Studio_Mod")
    version = _safe_token(body.get("version") or "1.0.0", "1.0.0")
    quests = _quests()
    spawns = _spawns()
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    zip_name = f"{mod_name}_v{version}.zip"
    zip_path = EXPORTS_DIR / zip_name
    script_name = f"gamedata/scripts/mod_studio_spawns_{mod_name.lower()}.script"
    files = [
        "meta.ini",
        "gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx",
        "gamedata/configs/text/eng/st_anomaly_studio_custom.xml",
        script_name,
    ]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("meta.ini", _meta_ini(mod_name, version))
        archive.writestr(files[1], _task_ltx(mod_name, quests).encode("cp1251", "replace"))
        archive.writestr(files[2], _string_xml(quests).encode("cp1251", "replace"))
        archive.writestr(script_name, _spawn_script(mod_name, spawns).encode("cp1251", "replace"))
    assert zip_path.is_file()
    return {
        "ok": True,
        "mod_name": mod_name,
        "version": version,
        "zip_filename": zip_name,
        "zip_path": str(zip_path),
        "download_url": f"/api/export_mod/{zip_name}",
        "quest_count": len(quests),
        "spawn_count": len(spawns),
        "included_files": files,
        "size_bytes": zip_path.stat().st_size,
        "target": "S.T.A.L.K.E.R. Anomaly 1.5.3",
    }


def read_export(filename: str) -> bytes | None:
    name = Path(str(filename or "")).name
    if not name.endswith(".zip") or name != str(filename or ""):
        return None
    path = (EXPORTS_DIR / name).resolve()
    if not str(path).startswith(str(EXPORTS_DIR.resolve())) or not path.is_file():
        return None
    return path.read_bytes()
