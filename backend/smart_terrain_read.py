#!/usr/bin/env python3
"""Smart-terrain / waypoint-chain service -- read-side inspection.

Owns discovery of the parsed spawn/patrol JSON and the per-level
``smart/*.ltx`` configs, plus ``list_level_smart_terrains``.  Generation
lives in the build module; this file never writes anything.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from path_security import (  # noqa: E402
    safe_join,
    sanitize_component,
)
from smart_terrain_paths import (  # noqa: E402
    CONFIGS_DIR,
    LEVEL_SCRIPT_FOLDER_ALIASES,
    RE_INDEX_DIR,
    SCRIPTS_DIR,
    STUDIO_DIR,
)


def _find_spawns_parsed_file(level_name: str, suffix: str) -> Path | None:
    file_key = sanitize_component(
        str(level_name).replace(":", "_"), fallback="l01_escape"
    )
    safe_suffix = sanitize_component(str(suffix), fallback="spawns")
    for base in (STUDIO_DIR / ".studio_cache" / "spawns_parsed", RE_INDEX_DIR / "spawns_parsed"):
        candidate = safe_join(base, f"{file_key}_{safe_suffix}.json")
        if candidate.is_file():
            return candidate
    return None


def _find_smart_script_dirs(level_name: str) -> list[Path]:
    dirs = []
    safe_level = sanitize_component(str(level_name), fallback="l01_escape")
    short_alias = LEVEL_SCRIPT_FOLDER_ALIASES.get(
        safe_level, re.sub(r"^[kl]\d+u?_", "", safe_level)
    )
    for folder in dict.fromkeys([safe_level, sanitize_component(short_alias, fallback=safe_level)]):
        d = safe_join(SCRIPTS_DIR, folder, "smart")
        if d.is_dir():
            dirs.append(d)
    return dirs


def _parse_smart_ltx_file(ltx_path: Path) -> dict[str, Any]:
    raw = ltx_path.read_bytes().decode("cp1251", errors="ignore")
    sections: dict[str, dict[str, str]] = {}
    exclusive_jobs: list[dict[str, str]] = []
    current_sec = None

    for line in raw.splitlines():
        clean = line.split(";")[0].strip()
        if not clean:
            continue
        if clean.startswith("[") and "]" in clean:
            current_sec = clean[1 : clean.index("]")].strip()
            sections.setdefault(current_sec, {})
            continue
        if current_sec is not None:
            if "=" in clean:
                k, v = clean.split("=", 1)
                k, v = k.strip(), v.strip()
                sections[current_sec][k] = v
                if current_sec == "exclusive":
                    exclusive_jobs.append({"job": k, "logic_cfg": v})
            else:
                sections[current_sec][clean] = ""

    st_sec = sections.get("smart_terrain", {})
    respawn_sec_name = st_sec.get("respawn_params", "")
    respawn_Squad_blocks = []
    if respawn_sec_name and respawn_sec_name in sections:
        for sub_sec in sections[respawn_sec_name]:
            if sub_sec in sections:
                respawn_Squad_blocks.append(
                    {
                        "section": sub_sec,
                        "spawn_squads": sections[sub_sec].get("spawn_squads", ""),
                        "spawn_num": sections[sub_sec].get("spawn_num", "1"),
                    }
                )

    return {
        "name": ltx_path.stem,
        "file": str(ltx_path.relative_to(CONFIGS_DIR)) if ltx_path.is_relative_to(CONFIGS_DIR) else str(ltx_path),
        "squad_id": int(st_sec["squad_id"]) if st_sec.get("squad_id", "").isdigit() else st_sec.get("squad_id", 1),
        "max_population": int(st_sec["max_population"]) if st_sec.get("max_population", "").isdigit() else st_sec.get("max_population", 3),
        "respawn_params": respawn_sec_name,
        "respawn_idle": int(st_sec["respawn_idle"]) if st_sec.get("respawn_idle", "").isdigit() else st_sec.get("respawn_idle", 86400),
        "safe_restr": st_sec.get("safe_restr", ""),
        "def_restr": st_sec.get("def_restr", ""),
        "respawn_squad_blocks": respawn_Squad_blocks,
        "exclusive_jobs": exclusive_jobs,
    }


def list_level_smart_terrains(level_name: str = "l01_escape") -> dict[str, Any]:
    """
    Reads existing Smart Terrains and Patrol-Paths of a level from:
    - .studio_cache/spawns_parsed/<level>_spawns.json (or index/spawns_parsed/<level>_spawns.json)
    - <level>_patrols.json
    - .studio_cache/vfs_mount/configs/scripts/<level>/smart/*.ltx
    """
    sp_file = _find_spawns_parsed_file(level_name, "spawns")
    pt_file = _find_spawns_parsed_file(level_name, "patrols")

    spawns = json.loads(sp_file.read_text(encoding="utf-8")) if sp_file else []
    patrols = json.loads(pt_file.read_text(encoding="utf-8")) if pt_file else []

    smart_configs_by_name: dict[str, dict[str, Any]] = {}
    for sdir in _find_smart_script_dirs(level_name):
        for ltx_file in sorted(sdir.glob("*.ltx")):
            parsed_cfg = _parse_smart_ltx_file(ltx_file)
            smart_configs_by_name[parsed_cfg["name"]] = parsed_cfg

    smart_terrains = []
    seen_names = set()
    for sp in spawns:
        sec = sp.get("section") or sp.get("section_name") or ""
        name = sp.get("name") or sp.get("entity_name") or ""
        if sec == "smart_terrain":
            seen_names.add(name)
            cfg_info = smart_configs_by_name.get(name, {})
            # Match patrol paths belonging to this smart terrain
            matched_patrols = [
                p["name"]
                for p in patrols
                if isinstance(p, dict) and p.get("name", "").startswith(name)
            ]
            smart_terrains.append(
                {
                    "name": name,
                    "spawn_id": sp.get("spawn_id", sp.get("idx", -1)),
                    "section": sec,
                    "position": sp.get("position", [0.0, 0.0, 0.0]),
                    "rotation": sp.get("rotation", sp.get("angle", [0.0, 0.0, 0.0])),
                    "level_vertex_id": sp.get("level_vertex_id", sp.get("node_id", 0)),
                    "game_vertex_id": sp.get("game_vertex_id", sp.get("graph_id", 0)),
                    "custom_data": sp.get("custom_data", ""),
                    "squad_id": cfg_info.get("squad_id", 1),
                    "max_population": cfg_info.get("max_population", 3),
                    "respawn_params": cfg_info.get("respawn_params", ""),
                    "respawn_idle": cfg_info.get("respawn_idle", 86400),
                    "respawn_squad_blocks": cfg_info.get("respawn_squad_blocks", []),
                    "exclusive_jobs": cfg_info.get("exclusive_jobs", []),
                    "cfg_file": cfg_info.get("file", ""),
                    "patrol_names": matched_patrols,
                }
            )

    # Also include any smart terrain LTX configs that did not have a direct spawn match
    for cfg_name, cfg_info in smart_configs_by_name.items():
        if cfg_name not in seen_names:
            smart_terrains.append(
                {
                    "name": cfg_name,
                    "spawn_id": -1,
                    "section": "smart_terrain",
                    "position": [0.0, 0.0, 0.0],
                    "rotation": [0.0, 0.0, 0.0],
                    "level_vertex_id": 0,
                    "game_vertex_id": 0,
                    "custom_data": f"[smart_terrain]\ncfg = {cfg_info.get('file', '')}",
                    **cfg_info,
                }
            )

    return {
        "ok": True,
        "level": level_name,
        "total_smart_terrains": len(smart_terrains),
        "total_patrols": len(patrols),
        "total_smart_configs": len(smart_configs_by_name),
        "smart_terrains": smart_terrains,
        "patrols": patrols,
    }