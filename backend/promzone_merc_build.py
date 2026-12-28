#!/usr/bin/env python3
"""Build orchestration for the Promzone mercenary base.

Assembles dialog bundles, the smart-terrain design, the full file map and
the own-config text set used by the config-reference gate.  Pure builders
return strings/dicts; :func:`build_files` is the single place that knows
the final gamedata layout.
"""

from __future__ import annotations

import copy
from typing import Any, Dict

from promzone_merc_data import (  # noqa: E402
    BASE_CENTER,
    DIALOGS,
    LEVEL,
    NPC_SECTIONS,
    PROJECT_ID,
    WAYPOINT_CHAINS,
)

from promzone_merc_rendering import (  # noqa: E402
    _render_character_desc,
    _render_mod_system_ltx,
    _render_npc_logic,
    _render_npc_profile,
    _render_props_patch,
    _render_simulation_patch,
    _render_string_table,
    _render_task_ltx,
    _quest_strings,
)

def build_dialog_bundles() -> Dict[str, Any]:
    import dialog_dxml_linker_service as linker
    return {npc: linker.build_safe_dialog_bundle({
        "level_name": LEVEL, "npc_character_id": npc, "mod_slug": npc,
        "dialogs": copy.deepcopy(dialogs), "write_files": False})
        for npc, dialogs in DIALOGS.items()}


def build_smart_terrain_design() -> Dict[str, Any]:
    import smart_terrain_waypoint_service as smart
    return smart.generate_smart_terrain_and_waypoints({
        "level_name": LEVEL, "smart_name": "prom_merc_base",
        "center_pos": BASE_CENTER, "max_population": 8, "squad_id": 91,
        "respawn_params": {
            "spawn_squads": "merc_sim_squad_advanced, "
                            "merc_sim_squad_novice", "spawn_num": 1},
        "chains": copy.deepcopy(WAYPOINT_CHAINS), "write_files": False})


def _dialogs_and_strings():
    bundles = build_dialog_bundles()
    for npc, bundle in bundles.items():
        if not bundle.get("verified"):
            raise ValueError(f"dialog bundle for {npc} failed verification")
    strings = _quest_strings()
    fragments = []
    for npc in DIALOGS:
        fragments.append(bundles[npc]["fragment_xml"].strip())
        for lang, key in (("eng", "eng"), ("rus", "rus")):
            for sid, text in bundles[npc]["strings"][key].items():
                strings.setdefault(sid, {})[lang] = text
    dialogs_xml = (
        '<?xml version="1.0" encoding="windows-1251" ?>\n'
        "<!-- Promzone mercenary base dialogs; DLTX registered. -->\n"
        "<game_dialogs>\n" + "\n".join(fragments) + "\n</game_dialogs>\n")
    return dialogs_xml, strings


def build_files(spawn_lua_code: str) -> Dict[str, str]:
    if not spawn_lua_code or "alife_create" not in spawn_lua_code:
        raise ValueError("spawn_lua_code empty or has no alife_create")
    dialogs_xml, strings = _dialogs_and_strings()
    files = {
        "gamedata/configs/mod_system_prom_merc.ltx":
            _render_mod_system_ltx(),
        "gamedata/configs/misc/task/tm_prom_merc.ltx":
            _render_task_ltx(),
        "gamedata/configs/misc/mod_simulation_prom_merc.ltx":
            _render_simulation_patch(),
        "gamedata/configs/misc/mod_simulation_objects_props_prom_merc.ltx":
            _render_props_patch(),
        "gamedata/configs/gameplay/dialogs_prom_merc.xml": dialogs_xml,
        "gamedata/configs/gameplay/character_desc_prom_merc.xml":
            _render_character_desc(),
        "gamedata/configs/gameplay/npc_profile_prom_merc.xml":
            _render_npc_profile(),
        "gamedata/configs/text/eng/st_prom_merc.xml":
            _render_string_table(strings, "eng"),
        "gamedata/configs/text/rus/st_prom_merc.xml":
            _render_string_table(strings, "rus"),
        f"gamedata/scripts/mod_studio_spawns_{PROJECT_ID}.script":
            spawn_lua_code,
    }
    for section, spec in NPC_SECTIONS.items():
        files[f"gamedata/configs/scripts/promzona/{section}_logic.ltx"] = \
            _render_npc_logic(section, spec)
    return files


def _own_config_texts() -> Dict[str, str]:
    dialogs_xml, strings = _dialogs_and_strings()
    texts = {
        "mod_system_prom_merc.ltx": _render_mod_system_ltx(),
        "misc/task/tm_prom_merc.ltx": _render_task_ltx(),
        "misc/mod_simulation_prom_merc.ltx": _render_simulation_patch(),
        "misc/mod_simulation_objects_props_prom_merc.ltx":
            _render_props_patch(),
        "gameplay/dialogs_prom_merc.xml": dialogs_xml,
        "gameplay/character_desc_prom_merc.xml":
            _render_character_desc(),
        "gameplay/npc_profile_prom_merc.xml": _render_npc_profile(),
        "text/eng/st_prom_merc.xml": _render_string_table(strings, "eng"),
        "text/rus/st_prom_merc.xml": _render_string_table(strings, "rus"),
    }
    for section, spec in NPC_SECTIONS.items():
        texts[f"scripts/promzona/{section}_logic.ltx"] = \
            _render_npc_logic(section, spec)
    return texts
