#!/usr/bin/env python3
"""Promzone Yuzhniy station base -- Paket C showcase / acceptance test.

Built with the studio's own APIs, not by hand-editing configs:

* placements go through ``v010_core_service.handle_placement_action``
  into a dedicated studio project (``prom_station_base``) and the
  spawn Lua comes from ``project_service.generate_lua_spawn_script``
  (delta ``alife_create`` script -- all.spawn is never written);
* dialogs go through ``dialog_dxml_linker_service.build_safe_dialog_bundle``
  (fragment + string tables, verified by that module);
* waypoint chains go through
  ``smart_terrain_waypoint_service.generate_smart_terrain_and_waypoints``
  (jobs/chains validated; the generated smart-terrain LTX itself is
  NOT shipped, see limits below);
* quest/dialog graphs are checked with
  ``v010_core_service.validate_quest_or_dialog_graph`` (softlocks);
* the export gate is ``export_bundle.reference_validation`` plus this
  module's definition validator.  A blocked gate is reported, never
  forced silently.

Site (from the Paket B parser over New Levels 0.53, read-only):
``prom_9`` is "Promzone. Yuzhniy train station"
(-154.1, -28.5, 22.1; GVID 5401, LVID 165511).  It already has a
Freedom simulation squad, 3 campfires, 5 animpoints, 2 camp zones, a
surge hide, 3 guard patrols (``prom_9_guard_1..3_walk/look``) and
9 surge points.  This base therefore *complements* prom_9 instead of
overwriting New Levels files: loner trader/mechanic/guards/camp
stalkers around the existing campfires, plus one simulation stalker
squad added to prom_9 via a DLTX ``mod_simulation_*`` patch (the same
pattern New Levels itself uses).  Placement LVIDs are the nearest
level.ai nodes (<= ~1.2 m), GVIDs the nearest game-graph vertices of
promzona (5345-5559); every placement is >= 35 m from the nearest
anomaly/radiation zone entity.  See docs/promzone-base.md.

Honest limits (not faked):

* No all.spawn/level.spawn writing: new patrol paths and a new
  smart_terrain entity cannot be created by a Lua delta, so NPC
  routines use the Anomaly ``beh`` scheme with explicit points
  (pattern from New Levels' own logic files) and reuse prom_9's
  campfires/animpoints/surge hide.  The smart-terrain generator's
  LTX/waypoint files are validated as a design artifact only.
* The smart-terrain generator cannot resolve promzona GVIDs (the
  bundled index has base levels only, it returns 0); definition
  GVIDs above come from the parsed all.spawn graph instead.
* Trader/mechanic are Lua-spawned story NPCs: if they die they do
  not respawn (a simulation squad would, but shipping both would
  double-spawn).  Only the generic simulation squad respawns.
* ``dm_init_trader`` / ordered-task dialogs are the verified New
  Levels pattern; a generic mechanic repair dialog id could not be
  verified from the available data, so the mechanic offers work and
  the supply dialog, and repair is documented as an open point.
* Task/dialog/simulation registration follows the DLTX + tm_*.ltx
  patterns found in New Levels 0.53; none of this was run in-engine
  here (no Anomaly installation), so in-game behaviour is unverified.
"""
from __future__ import annotations

import copy
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from atomic_io import atomic_write_bytes  # noqa: E402
from path_security import (  # noqa: E402
    escape_xml_attr,
    escape_xml_text,
    safe_join,
    validate_write_target,
)

LEVEL = "promzona"
PROJECT_ID = "prom_station_base"
SMART_TERRAIN = "prom_9"
STATION_CENTER = [-154.1, -28.5, 22.1]
# Nearest anomaly/radiation zone to any placement is >= 35 m
# (measured against the parsed promzona entities); the validator
# enforces a conservative floor when parsed data is supplied.
MIN_HAZARD_DISTANCE = 25.0
STATION_RADIUS = 60.0

# ---------------------------------------------------------------------------
# Definition: placements (objects + NPCs), all on promzona.
# pos = world XYZ, lvid = nearest level.ai node, gvid = nearest
# promzona game-graph vertex (see module docstring / docs).
# ---------------------------------------------------------------------------
PLACEMENTS: List[Dict[str, Any]] = [
    # --- objects -----------------------------------------------------------
    {"name": "prom_station_campfire_east", "section": "campfire",
     "mesh": "dynamics/campfires/fireplace_1.ogf", "category": "logic", "role": "campfire",
     "pos": [-145.0, -28.5, 16.0], "rot_y": 0.0,
     "lvid": 172427, "gvid": 5402, "story_id": "prom_station_campfire_east"},
    {"name": "prom_station_personal_box", "section": "inventory_box",
     "mesh": "dynamics/equipment_cache/equipment_box_01_case.ogf",
     "category": "stash", "role": "personal_box",
     "pos": [-137.0, -28.5, 30.0], "rot_y": 90.0,
     "lvid": 178315, "gvid": 5402, "story_id": "prom_station_personal_box"},
    {"name": "prom_station_sleep_1", "section": "itm_sleepbag",
     "mesh": "dynamics/equipments/item_sleepbag.ogf",
     "category": "item", "role": "sleeping_place",
     "pos": [-140.0, -28.4, 34.0], "rot_y": 0.0,
     "lvid": 176098, "gvid": 5396, "story_id": "prom_station_sleep_1"},
    {"name": "prom_station_sleep_2", "section": "itm_sleepbag",
     "mesh": "dynamics/equipments/item_sleepbag.ogf",
     "category": "item", "role": "sleeping_place",
     "pos": [-142.5, -28.4, 34.5], "rot_y": 15.0,
     "lvid": 173968, "gvid": 5402, "story_id": "prom_station_sleep_2"},
    {"name": "prom_station_sleep_3", "section": "itm_sleepbag",
     "mesh": "dynamics/equipments/item_sleepbag.ogf",
     "category": "item", "role": "sleeping_place",
     "pos": [-140.0, -28.4, 37.0], "rot_y": -10.0,
     "lvid": 176102, "gvid": 5396, "story_id": "prom_station_sleep_3"},
    {"name": "prom_station_workbench", "section": "box_wood_01",
     "mesh": "dynamics/box/box_wood_01.ogf",
     "category": "item", "role": "workbench",
     "pos": [-161.5, -28.5, -20.5], "rot_y": 45.0,
     "lvid": 159499, "gvid": 5403, "story_id": "prom_station_workbench"},
    {"name": "prom_station_toolkit", "section": "itm_gunsmith_toolkit",
     "mesh": "dynamics/devices/dev_instrument_1/dev_instrument_1.ogf",
     "category": "item", "role": "workbench_toolkit",
     "pos": [-161.5, -28.0, -20.5], "rot_y": 45.0,
     "lvid": 159499, "gvid": 5403, "story_id": "prom_station_toolkit"},
    # --- NPCs (custom sections, community = stalker / loners) -------------
    {"name": "prom_station_trader", "section": "prom_station_trader",
     "mesh": "actors/stalker_neutral/stalker_neutral2b.ogf",
     "category": "npc", "role": "trader",
     "pos": [-136.0, -28.5, 24.0], "rot_y": 90.0,
     "lvid": 179409, "gvid": 5402, "story_id": "prom_station_trader"},
    {"name": "prom_station_mechanic", "section": "prom_station_mechanic",
     "mesh": "actors/stalker_neutral/stalker_neutral_2_mas3.ogf",
     "category": "npc", "role": "mechanic",
     "pos": [-160.0, -28.5, -16.0], "rot_y": 180.0,
     "lvid": 161082, "gvid": 5403, "story_id": "prom_station_mechanic"},
    {"name": "prom_station_stalker_1", "section": "prom_station_stalker_1",
     "mesh": "actors/stalker_neutral/stalker_neutral_2.ogf",
     "category": "npc", "role": "camp_stalker",
     "pos": [-167.0, -28.5, 31.0], "rot_y": -90.0,
     "lvid": 155082, "gvid": 5397, "story_id": "prom_station_stalker_1"},
    {"name": "prom_station_stalker_2", "section": "prom_station_stalker_2",
     "mesh": "actors/stalker_neutral/stalker_neutral_2_mask.ogf",
     "category": "npc", "role": "camp_stalker",
     "pos": [-173.0, -28.5, 33.0], "rot_y": 90.0,
     "lvid": 150586, "gvid": 5397, "story_id": "prom_station_stalker_2"},
    {"name": "prom_station_stalker_3", "section": "prom_station_stalker_3",
     "mesh": "actors/stalker_neutral/stalker_neutral_1.ogf",
     "category": "npc", "role": "camp_stalker",
     "pos": [-164.0, -28.5, -20.0], "rot_y": 0.0,
     "lvid": 157837, "gvid": 5403, "story_id": "prom_station_stalker_3"},
    {"name": "prom_station_guard_east", "section": "prom_station_guard_east",
     "mesh": "actors/stalker_neutral/stalker_neutral_2.ogf",
     "category": "npc", "role": "guard",
     "pos": [-149.8, -28.5, 36.3], "rot_y": 0.0,
     "lvid": 168847, "gvid": 5402, "story_id": "prom_station_guard_east"},
    {"name": "prom_station_guard_west", "section": "prom_station_guard_west",
     "mesh": "actors/stalker_neutral/stalker_neutral_4.ogf",
     "category": "npc", "role": "guard",
     "pos": [-183.5, -28.5, 41.2], "rot_y": 180.0,
     "lvid": 142425, "gvid": 5397, "story_id": "prom_station_guard_west"},
    {"name": "prom_station_patrol", "section": "prom_station_patrol",
     "mesh": "actors/stalker_neutral/stalker_neutral_2_mask.ogf",
     "category": "npc", "role": "patrol",
     "pos": [-140.0, -28.5, 10.0], "rot_y": 0.0,
     "lvid": 176073, "gvid": 5402, "story_id": "prom_station_patrol"},
]

# NPC section definitions: parent section (verified in the bundled
# spawn catalog / LTX index), rank, beh routine points.
# beh point: (wait_ms, anim, pos, look)
NPC_SECTIONS: Dict[str, Dict[str, Any]] = {
    "prom_station_trader": {
        "parent": "sim_default_stalker_trader", "spec_rank": "regular",
        "profile": "prom_station_trader", "trade": True,
        "beh": [(20000, "wait", [-136.0, -28.5, 24.0], [-140.0, -28.5, 24.0])],
    },
    "prom_station_mechanic": {
        "parent": "sim_default_stalker_mechanic", "spec_rank": "regular",
        "profile": "prom_station_mechanic", "trade": False,
        "beh": [(20000, "wait", [-160.0, -28.5, -16.0], [-161.5, -28.5, -20.5])],
    },
    "prom_station_stalker_1": {
        "parent": "sim_default_stalker_1", "spec_rank": "regular",
        "profile": None, "trade": False, "use_camp": True,
        "beh": [(20000, "sit_ass_drink_vodka", [-167.0, -28.5, 31.0],
                 [-169.7, -28.5, 28.7])],
    },
    "prom_station_stalker_2": {
        "parent": "sim_default_stalker_2", "spec_rank": "experienced",
        "profile": None, "trade": False, "use_camp": True,
        "beh": [(20000, "wait", [-173.0, -28.5, 33.0], [-169.7, -28.5, 28.7]),
                (15000, "wait", [-179.0, -28.5, 33.0], [-182.2, -28.5, 36.5])],
    },
    "prom_station_stalker_3": {
        "parent": "sim_default_stalker_1", "spec_rank": "novice",
        "profile": None, "trade": False, "use_camp": True,
        "beh": [(20000, "sit_ass_drink_vodka", [-164.0, -28.5, -20.0],
                 [-166.7, -28.5, -23.5])],
    },
    "prom_station_guard_east": {
        "parent": "sim_default_stalker_2", "spec_rank": "experienced",
        "profile": None, "trade": False,
        # prom_9_guard_3_walk / _look points from all.spawn patrols
        "beh": [(20000, "guard", [-149.8, -28.5, 36.3], [-153.0, -28.5, 40.2])],
    },
    "prom_station_guard_west": {
        "parent": "sim_default_stalker_3", "spec_rank": "veteran",
        "profile": None, "trade": False,
        # prom_9_guard_2_walk / _look points from all.spawn patrols
        "beh": [(20000, "guard", [-183.5, -28.5, 41.2], [-185.4, -28.5, 43.6])],
    },
    "prom_station_patrol": {
        "parent": "sim_default_stalker_2", "spec_rank": "experienced",
        "profile": None, "trade": False,
        # Station loop: east yard -> north platform -> west camp -> south
        "beh": [(8000, "guard", [-140.0, -28.5, 10.0], [-140.0, -28.5, 20.0]),
                (8000, "guard", [-155.0, -28.5, 42.0], [-155.0, -28.5, 52.0]),
                (8000, "guard", [-183.0, -28.5, 38.0], [-193.0, -28.5, 38.0]),
                (8000, "guard", [-166.0, -28.5, -12.0], [-166.0, -28.5, -22.0])],
    },
}

# Waypoint chains handed to the smart-terrain generator (design
# artifact / job validation; see limits in the module docstring).
WAYPOINT_CHAINS: List[Dict[str, Any]] = [
    {"role": "guard_walk", "name": "prom_station_guard_east_walk",
     "points": [{"name": "wp00|a=guard", "position": [-149.8, -28.5, 36.3]}]},
    {"role": "guard_look", "name": "prom_station_guard_east_look",
     "points": [{"name": "wp00", "position": [-153.0, -28.5, 40.2],
                 "flags": 1}]},
    {"role": "patrol_walk", "name": "prom_station_patrol_walk",
     "points": [{"name": "wp00|a=patrol", "position": [-140.0, -28.5, 10.0]},
                {"name": "wp01|a=patrol", "position": [-155.0, -28.5, 42.0]},
                {"name": "wp02|a=patrol", "position": [-183.0, -28.5, 38.0]},
                {"name": "wp03|a=patrol", "position": [-166.0, -28.5, -12.0]}]},
    {"role": "camp_work", "name": "prom_station_camp_work",
     "points": [{"name": "wp00", "position": [-167.0, -28.5, 31.0]}]},
]

# ---------------------------------------------------------------------------
# Quests.  Task ids follow the <character_id>_task_<n> convention the
# ordered-task dialog uses (cf. freedom_poselok_ug_trader_task_1 in
# New Levels, sim_default_stalker_trader_task_1..7 in the base game).
# Functors are the generic ones proven in tm_poselok_ug.ltx; no
# invented engine functions.  Escort is deliberately absent: no
# companion/escort logic could be verified from the available data.
# ---------------------------------------------------------------------------
QUESTS: List[Dict[str, Any]] = [
    {"id": "prom_station_trader_task_1", "giver": "prom_station_trader",
     "kind": "repeatable", "icon": "ui_iconsTotal_artefact",
     "storyline": False, "prior": 65, "repeat_timeout": 21200,
     "title_en": "Artefact for the station",
     "descr_en": "Bring any artefact to the trader at Yuzhniy station "
                 "in the Promzone. The base pays in cash and goodwill.",
     "title_ru": "Артефакт для станции",
     "descr_ru": "Принесите любой артефакт торговцу на станции Южный "
                 "в Промзоне. База платит деньгами и репутацией.",
     "ltx": [
         "title_functor = general_fetch_task",
         "descr_functor = general_fetch_task",
         "job_descr = prom_station_trader_task_1_about",
         "fetch_descr = prom_station_trader_task_1_fetch_about",
         "task_complete_descr = prom_station_trader_task_1_fetch_finish",
         "stage_complete = 1",
         "target_functor = general_fetch_task",
         "status_functor = actor_has_fetch_item",
         "fetch_func = %=setup_fetch_task(prom_station_trader_task_1_fetch:artefacts:1:1)%",
         "on_complete = %=complete_task_inc_goodwill(50:stalker) "
         "=fetch_reward_and_remove(prom_station_trader_task_1_fetch:1.3) "
         "=reward_stash(true) =inc_task_stage(prom_station_trader_task_1)%",
         "on_fail = %=fail_task_dec_goodwill(25:stalker)%",
     ]},
    {"id": "prom_station_trader_task_2", "giver": "prom_station_trader",
     "kind": "repeatable", "icon": "ui_iconsTotal_mutant",
     "storyline": False, "prior": 35, "repeat_timeout": 43200,
     "title_en": "Mutant hunt around Yuzhniy",
     "descr_en": "Mutants keep probing the station perimeter. Thin "
                 "them out and report back to the trader.",
     "title_ru": "Охота на мутантов у Южного",
     "descr_ru": "Мутанты проверяют периметр станции. Проредите их и "
                 "доложите торговцу.",
     "ltx": [
         "precondition = {=validate_assault_task(prom_station_trader_task_2:1:1:nil:false:true:nil)} true, false",
         "job_descr = prom_station_trader_task_2_about",
         "task_complete_descr = prom_station_trader_task_2_finish",
         "stage_complete = 1",
         "target_functor = assault_task_target_functor",
         "status_functor = assault_task_status_functor",
         "status_functor_params = monster, monster_predatory_day, "
         "monster_predatory_night, monster_vegetarian, "
         "monster_zombied_day, monster_zombied_night, monster_special",
         "on_job_descr = %=setup_assault_task(prom_station_trader_task_2)%",
         "on_complete = %=complete_task_inc_goodwill(50:stalker) "
         "=reward_random_money(3500:5000) =reward_stash(true) "
         "=inc_task_stage(prom_station_trader_task_2)%",
         "on_fail = %=fail_task_dec_goodwill(25:stalker)%",
     ]},
    {"id": "prom_station_mechanic_task_1", "giver": "prom_station_mechanic",
     "kind": "repeatable", "icon": "ui_inGame2_Pripasi",
     "storyline": False, "prior": 30, "repeat_timeout": 16200,
     "title_en": "Supplies for the workshop",
     "descr_en": "The mechanic at Yuzhniy station needs mutant parts "
                 "for filters and bait. Bring what you can spare.",
     "title_ru": "Припасы для мастерской",
     "descr_ru": "Механику на станции Южный нужны части мутантов для "
                 "фильтров и приманки. Принесите, что сможете.",
     "ltx": [
         "title_functor = general_fetch_task",
         "descr_functor = general_fetch_task",
         "job_descr = prom_station_mechanic_task_1_about",
         "fetch_descr = prom_station_mechanic_task_1_fetch_about",
         "task_complete_descr = prom_station_mechanic_task_1_fetch_finish",
         "stage_complete = 1",
         "target_functor = general_fetch_task",
         "status_functor = actor_has_fetch_item",
         "fetch_func = %=setup_fetch_task(prom_station_mechanic_task_1_fetch:mutant_meat:4:6)%",
         "on_complete = %=fetch_reward_and_remove(prom_station_mechanic_task_1_fetch:1.25) "
         "=reward_stash(true) =complete_task_inc_goodwill(50:stalker) "
         "=inc_task_stage(prom_station_mechanic_task_1) "
         "=pstor_reset(prom_station_mechanic_task_1_fetch)%",
         "on_fail = %=fail_task_dec_goodwill(25:stalker) "
         "=pstor_reset(prom_station_mechanic_task_1_fetch)%",
     ]},
    {"id": "prom_station_mechanic_task_2", "giver": "prom_station_mechanic",
     "kind": "repeatable", "icon": "ui_inGame2_Odin_vistrel",
     "storyline": False, "prior": 45, "repeat_timeout": 21000,
     "title_en": "Bounty: station raiders",
     "descr_en": "Hostile stalkers have been watching the station. "
                 "The mechanic pays for removing the threat.",
     "title_ru": "Награда: налётчики на станцию",
     "descr_ru": "Враждебные сталкеры наблюдают за станцией. Механик "
                 "платит за устранение угрозы.",
     "ltx": [
         "job_descr = prom_station_mechanic_task_2_about",
         "task_complete_descr = prom_station_mechanic_task_2_finish",
         "stage_complete = 1",
         "target_functor = general_bounty_task",
         "status_functor = bounty_task",
         "on_job_descr = %=setup_bounty_task(prom_station_mechanic_task_2:true:false:stalker)%",
         "on_complete = %=reward_random_money(6000:8000) =reward_stash(true) "
         "=complete_task_inc_goodwill(50:stalker) "
         "=inc_task_stage(prom_station_mechanic_task_2)%",
         "on_fail = %=fail_task_dec_goodwill(25:stalker)%",
     ]},
    {"id": "prom_station_trader_task_3", "giver": "prom_station_trader",
     "kind": "main", "icon": "ui_inGame2_Put_v_pripyat",
     "storyline": True, "prior": 80, "repeat_timeout": None,
     "title_en": "A place at Yuzhniy",
     "descr_en": "The trader's supply crate is stuck with the mechanic "
                 "at the south workshop. Pick it up and bring it back "
                 "to the trader to earn your place at the base.",
     "title_ru": "Место на Южном",
     "descr_ru": "Ящик припасов торговца застрял у механика в южной "
                 "мастерской. Заберите его и верните торговцу, чтобы "
                 "заслужить место на базе.",
     "ltx": [
         "precondition = {+prom_station_intro_done -prom_station_main_done} true, false",
         "job_descr = prom_station_trader_task_3_about",
         "task_complete_descr = prom_station_trader_task_3_finish",
         "stage_complete = 1",
         "target = {+prom_station_supply_delivered} prom_station_trader, prom_station_mechanic",
         "status_functor = fetch_task_Need_return",
         "condlist_0 = {+prom_station_supply_delivered} complete",
         "on_init = %+prom_station_main_started%",
         "on_complete = %=reward_random_money(4500:6000) =reward_stash(true) "
         "=inc_faction_goodwill_to_actor(stalker:50)% +prom_station_main_done",
         "on_fail = %-prom_station_main_started%",
     ]},
]

# Extra string-table entries (quest job/fetch/finish texts, NPC names).
# Dialog phrase strings come from the dialog bundle itself.
EXTRA_STRINGS: Dict[str, Dict[str, str]] = {
    "st_prom_station_trader": {"eng": "Vokzal (station trader)",
                               "rus": "Вокзал (торговец станции)"},
    "st_prom_station_mechanic": {"eng": "Shpal (station mechanic)",
                                 "rus": "Шпала (механик станции)"},
    "prom_station_trader_task_1_about": {
        "eng": "Artefact for the station", "rus": "Артефакт для станции"},
    "prom_station_trader_task_1_fetch_about": {
        "eng": "Bring an artefact", "rus": "Принести артефакт"},
    "prom_station_trader_task_1_fetch_finish": {
        "eng": "Artefact delivered", "rus": "Артефакт доставлен"},
    "prom_station_trader_task_2_about": {
        "eng": "Mutant hunt around Yuzhniy",
        "rus": "Охота на мутантов у Южного"},
    "prom_station_trader_task_2_finish": {
        "eng": "Perimeter is quieter", "rus": "Периметр стал тише"},
    "prom_station_mechanic_task_1_about": {
        "eng": "Supplies for the workshop",
        "rus": "Припасы для мастерской"},
    "prom_station_mechanic_task_1_fetch_about": {
        "eng": "Bring mutant parts", "rus": "Принести части мутантов"},
    "prom_station_mechanic_task_1_fetch_finish": {
        "eng": "Supplies delivered", "rus": "Припасы доставлены"},
    "prom_station_mechanic_task_2_about": {
        "eng": "Bounty: station raiders",
        "rus": "Награда: налётчики на станцию"},
    "prom_station_mechanic_task_2_finish": {
        "eng": "Threat removed", "rus": "Угроза устранена"},
    "prom_station_trader_task_3_about": {
        "eng": "A place at Yuzhniy", "rus": "Место на Южном"},
    "prom_station_trader_task_3_finish": {
        "eng": "Welcome to the base", "rus": "Добро пожаловать на базу"},
}

# Dialogs per NPC (dialog-bundle payload shape).  Infoportions tie
# intro -> main quest -> mechanic supply -> turn-in; every dialog
# stays repeatable until its info is set, so no softlock by talking
# in the wrong order (validated as a graph below).
DIALOGS: Dict[str, List[Dict[str, Any]]] = {
    "prom_station_trader": [
        {"id": "prom_station_trader_intro",
         "dont_has_info": ["prom_station_intro_done"],
         "phrases": [
             {"id": "0", "text_en": "What is this place?",
              "text_ru": "Что это за место?", "next": ["1"]},
             {"id": "1",
              "text_en": "Yuzhniy station. Freedom holds the smart "
                         "terrain, we loners keep the fire, the trade "
                         "and the watch. Sleeping bags and a personal "
                         "box are by my office, mechanic is south.",
              "text_ru": "Станция Южный. Свобода держит смарт, мы, "
                         "одиночки, держим огонь, торговлю и караул. "
                         "Спальники и личный ящик у моего офиса, "
                         "механик на юге.",
              "give_info": ["prom_station_intro_done"], "next": ["2"]},
             {"id": "2", "text_en": "Any work for a newcomer?",
              "text_ru": "Есть работа для новичка?", "next": ["3"]},
             {"id": "3",
              "text_en": "Ask me about jobs. And if you want a place "
                         "here, fetch my supply crate from the mechanic.",
              "text_ru": "Спроси про задания. А если хочешь место "
                         "здесь, забери мой ящик припасов у механика."},
         ]},
        {"id": "prom_station_trader_about",
         "has_info": ["prom_station_intro_done"],
         "phrases": [
             {"id": "0", "text_en": "How is the station doing?",
              "text_ru": "Как дела на станции?", "next": ["1"]},
             {"id": "1",
              "text_en": "Quiet, if the patrol does its rounds. "
                         "Artefacts and mutant parts always sell here.",
              "text_ru": "Тихо, если патруль ходит по кругу. "
                         "Артефакты и части мутантов здесь всегда "
                         "покупают."},
         ]},
    ],
    "prom_station_mechanic": [
        {"id": "prom_station_mechanic_intro",
         "phrases": [
             {"id": "0", "text_en": "You the mechanic?",
              "text_ru": "Ты механик?", "next": ["1"]},
             {"id": "1",
              "text_en": "Shpal. Workshop is here by the south fire. "
                         "I always need mutant parts, and there is a "
                         "bounty on the raiders watching us.",
              "text_ru": "Шпала. Мастерская здесь, у южного костра. "
                         "Мне всегда нужны части мутантов, а за "
                         "налётчиков, что за нами следят, есть награда."},
         ]},
        {"id": "prom_station_mechanic_supply",
         "has_info": ["prom_station_main_started"],
         "dont_has_info": ["prom_station_supply_delivered"],
         "phrases": [
             {"id": "0",
              "text_en": "Vokzal sent me for his supply crate.",
              "text_ru": "Вокзал прислал за его ящиком припасов.",
              "next": ["1"]},
             {"id": "1",
              "text_en": "Take it, it is by the workbench. Tell him "
                         "the station owes me a drink.",
              "text_ru": "Забирай, он у верстака. Скажи ему, станция "
                         "должна мне выпивку.",
              "give_info": ["prom_station_supply_delivered"]},
         ]},
    ],
}


def _dist(a, b) -> float:
    return math.dist([float(x) for x in a], [float(x) for x in b])


# ---------------------------------------------------------------------------
# Site analysis from parsed all.spawn data (Paket B parser output)
# ---------------------------------------------------------------------------
def _finite_pos(value) -> bool:
    """True if *value* is a 3-vector of finite real numbers."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return False
    try:
        return all(isinstance(c, (int, float)) and not isinstance(c, bool)
                   and math.isfinite(float(c)) for c in value)
    except (TypeError, ValueError):
        return False


def _site_index(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise a parse_all_spawn-style dict for analyse_station/validate_definition.

    Returns a dict with ``entities`` (string name + finite 3-vector position),
    ``vertices`` (int game_vertex_id, any level), ``patrols`` (dicts),
    ``warnings`` and raw/ dropped vertex counts.  Malformed *entries* are
    dropped and reported; structurally unusable containers raise ValueError
    so the caller rejects cleanly instead of crashing.
    """
    warnings: List[str] = []
    if not isinstance(parsed, dict):
        raise ValueError("parsed data must be a dict")
    raw_entities = parsed.get("entities")
    if raw_entities is None:
        raw_entities = []
    if not isinstance(raw_entities, list):
        raise ValueError("parsed 'entities' must be a list")
    entities = []
    dropped_entities = 0
    for e in raw_entities:
        if (not isinstance(e, dict)
                or not isinstance(e.get("name"), str)
                or not _finite_pos(e.get("position"))
                or not isinstance(e.get("level"), str)):
            dropped_entities += 1
            warnings.append(
                f"skipped malformed entity "
                f"{(e.get('name') if isinstance(e, dict) else e)!r} "
                f"(missing name, position or level)")
            continue
        entities.append(e)
    graph = parsed.get("graph")
    if graph is None:
        graph = {}
    if not isinstance(graph, dict):
        raise ValueError("parsed 'graph' must be a dict")
    raw_vertices = graph.get("vertices")
    if raw_vertices is None:
        raw_vertices = []
    if not isinstance(raw_vertices, list):
        raise ValueError("parsed graph 'vertices' must be a list")
    vertices = []
    dropped_vertices = 0
    for v in raw_vertices:
        level = v.get("level") if isinstance(v, dict) else None
        gvid = v.get("game_vertex_id") if isinstance(v, dict) else None
        if (not isinstance(gvid, int) or isinstance(gvid, bool)
                or not isinstance(level, str)):
            dropped_vertices += 1
            warnings.append(
                f"skipped graph vertex with non-integer game_vertex_id "
                f"({gvid!r}) or missing/non-string level ({level!r})")
            continue
        vertices.append(v)
    raw_patrols = parsed.get("patrols")
    if raw_patrols is None:
        raw_patrols = []
    if not isinstance(raw_patrols, list):
        raise ValueError("parsed 'patrols' must be a list")
    patrols = []
    dropped_patrols = 0
    for patrol in raw_patrols:
        if isinstance(patrol, dict) and isinstance(patrol.get("name"), str):
            patrols.append(patrol)
        else:
            dropped_patrols += 1
            warnings.append(f"skipped malformed patrol entry {patrol!r}")
    return {"entities": entities, "vertices": vertices, "patrols": patrols,
            "warnings": warnings, "dropped_entities": dropped_entities,
            "raw_vertices": len(raw_vertices),
            "dropped_vertices": dropped_vertices,
            "dropped_patrols": dropped_patrols}


def analyse_station(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Summarise the prom_9 station area from a parse_all_spawn result.

    Pure function over parser output; raises ValueError with an honest
    message when prom_9 is absent or the graph carries no usable vertex,
    and never leaks KeyError/TypeError on malformed entries (they are
    dropped and reported).
    """
    idx = _site_index(parsed)
    if (idx["dropped_entities"] or idx["dropped_vertices"]
            or idx["dropped_patrols"]):
        raise ValueError(
            "parsed data contains malformed entries "
            f"({idx['dropped_entities']} entity/entities, "
            f"{idx['dropped_vertices']} vertex/vertices, "
            f"{idx['dropped_patrols']} patrol entries); "
            "refusing to analyse the station")
    entities = [e for e in idx["entities"] if e.get("level") == LEVEL]
    smart = next((e for e in entities if e.get("section") == "smart_terrain"
                  and e.get("name") == SMART_TERRAIN), None)
    if smart is None:
        raise ValueError(
            f"smart terrain {SMART_TERRAIN!r} not found in parsed "
            f"{LEVEL} entities ({len(entities)} entities); cannot "
            f"analyse the station site")
    center = [float(x) for x in smart["position"]]
    near = [e for e in entities if _dist(e["position"], center) <= 90.0]
    hazards = [e for e in entities
               if str(e.get("section", "")).startswith("zone_")
               or e.get("section") == "anomal_zone"]
    patrols = [p for p in idx["patrols"]
               if str(p.get("name", "")).startswith(SMART_TERRAIN + "_")]
    vertices = [v for v in idx["vertices"] if v.get("level") == LEVEL]
    if idx["raw_vertices"] > 0 and not vertices:
        raise ValueError(
            f"parsed graph has {idx['raw_vertices']} vertex entries but "
            "none for this level has an integer game_vertex_id")
    changers = [e for e in entities if e.get("section") == "level_changer"]

    def _names(section: str, radius: float = 90.0) -> List[Dict[str, Any]]:
        out = []
        for e in sorted((x for x in entities
                         if x.get("section") == section
                         and _dist(x["position"], center) <= radius),
                        key=lambda x: _dist(x["position"], center)):
            out.append({"name": e["name"],
                        "position": [round(float(v), 1)
                                     for v in e["position"]],
                        "distance_m": round(_dist(e["position"], center), 1),
                        "gvid": e.get("game_vertex_id"),
                        "lvid": e.get("level_vertex_id")})
        return out

    placement_hazards = []
    for p in PLACEMENTS:
        if hazards:
            hz = min(hazards, key=lambda e: _dist(e["position"], p["pos"]))
            placement_hazards.append({
                "placement": p["name"],
                "nearest_hazard": hz["section"],
                "distance_m": round(_dist(hz["position"], p["pos"]), 1)})
    return {
        "level": LEVEL,
        "smart_terrain": SMART_TERRAIN,
        "center": [round(v, 1) for v in center],
        "center_gvid": smart.get("game_vertex_id"),
        "center_lvid": smart.get("level_vertex_id"),
        "level_entities": len(entities),
        "entities_within_90m": len(near),
        "campfires": _names("campfire"),
        "animpoints": _names("smart_cover"),
        "camp_zones": _names("camp_zone"),
        "inventory_boxes": _names("inventory_box"),
        "surge_hides": [e["name"] for e in near
                        if "surge_hide" in str(e.get("name", ""))],
        "patrols": sorted(p["name"] for p in patrols),
        "graph_vertices": len(vertices),
        "gvid_range": ([min(v["game_vertex_id"] for v in vertices),
                        max(v["game_vertex_id"] for v in vertices)]
                       if vertices else None),
        "level_changers": [
            {"name": e["name"],
             "dest_level": (e.get("level_changer") or {}).get("dest_level")}
            for e in changers],
        "placement_hazards": placement_hazards,
    }


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate_definition(parsed: Optional[Dict[str, Any]] = None
                        ) -> Dict[str, Any]:
    """Validate the base definition; with parsed all.spawn data also
    against the real station (GVID range, hazard distances, patrols)."""
    errors: List[str] = []
    warnings: List[str] = []
    names = [p["name"] for p in PLACEMENTS]
    story_ids = [p["story_id"] for p in PLACEMENTS]
    if len(set(names)) != len(names):
        errors.append("duplicate placement names")
    if len(set(story_ids)) != len(story_ids):
        errors.append("duplicate story_ids")
    for p in PLACEMENTS:
        if _dist(p["pos"], STATION_CENTER) > STATION_RADIUS:
            errors.append(f"{p['name']} is outside the station radius")
        if not (isinstance(p["lvid"], int) and p["lvid"] > 0):
            errors.append(f"{p['name']} has no valid LVID")
        if not (isinstance(p["gvid"], int) and p["gvid"] > 0):
            errors.append(f"{p['name']} has no valid GVID")
        if p["category"] == "npc" and p["section"] not in NPC_SECTIONS:
            errors.append(f"NPC {p['name']} has no section definition")
    quest_ids = [q["id"] for q in QUESTS]
    if len(set(quest_ids)) != len(quest_ids):
        errors.append("duplicate quest ids")
    repeatable = [q for q in QUESTS if q["kind"] == "repeatable"]
    main = [q for q in QUESTS if q["kind"] == "main"]
    if not 3 <= len(repeatable) <= 5:
        errors.append(f"expected 3-5 repeatable quests, got {len(repeatable)}")
    if len(main) != 1:
        errors.append(f"expected exactly 1 main quest, got {len(main)}")
    for q in QUESTS:
        if not q["id"].startswith(q["giver"] + "_task_"):
            errors.append(f"quest {q['id']} does not follow the "
                          f"<giver>_task_<n> convention")
        if q["kind"] == "repeatable" and not q.get("repeat_timeout"):
            errors.append(f"repeatable quest {q['id']} has no repeat_timeout")
    for npc, dialogs in DIALOGS.items():
        if npc not in NPC_SECTIONS:
            errors.append(f"dialogs for unknown NPC {npc}")
        for dlg in dialogs:
            pids = [ph["id"] for ph in dlg["phrases"]]
            if "0" not in pids:
                errors.append(f"dialog {dlg['id']} has no root phrase 0")
            for ph in dlg["phrases"]:
                for nxt in ph.get("next", []):
                    if nxt not in pids:
                        errors.append(f"dialog {dlg['id']} phrase "
                                      f"{ph['id']} -> missing {nxt}")
    if parsed is not None:
        try:
            analysis = analyse_station(parsed)
        except ValueError as exc:
            errors.append(str(exc))
            analysis = None
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            # Defence in depth: the validator must never crash on
            # malformed parsed data -- report a clean rejection instead.
            errors.append(
                f"malformed parsed data ({type(exc).__name__}: {exc})")
            analysis = None
        if analysis:
            lo, hi = analysis["gvid_range"] or (None, None)
            range_ok = (isinstance(lo, int) and not isinstance(lo, bool)
                        and isinstance(hi, int) and not isinstance(hi, bool))
            for p in PLACEMENTS:
                if lo is not None and not (range_ok and lo <= p["gvid"] <= hi):
                    errors.append(f"{p['name']} GVID {p['gvid']} outside "
                                  f"{LEVEL} graph range {lo}-{hi}")
            for hz in analysis["placement_hazards"]:
                if hz["distance_m"] < MIN_HAZARD_DISTANCE:
                    errors.append(
                        f"{hz['placement']} is only {hz['distance_m']} m "
                        f"from {hz['nearest_hazard']}")
            for patrol in ("prom_9_guard_2_walk", "prom_9_guard_3_walk"):
                if patrol not in analysis["patrols"]:
                    warnings.append(f"expected existing patrol {patrol} "
                                    f"not found in parsed data")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "placements": len(PLACEMENTS),
            "npcs": sum(1 for p in PLACEMENTS if p["category"] == "npc"),
            "objects": sum(1 for p in PLACEMENTS if p["category"] != "npc"),
            "quests": len(QUESTS), "repeatable_quests": len(repeatable),
            "main_quests": len(main)}


def quest_dialog_graph() -> Dict[str, Any]:
    """Node/edge graph of dialogs + quests for the softlock validator.

    Edges model the infoportion flow: intro -> main quest -> mechanic
    supply -> turn-in, plus repeatable quests as self-contained
    giver->quest->giver loops with an exit (terminal) node.
    """
    nodes, edges = [], []

    def node(nid: str, **kw):
        nodes.append({"id": nid, **kw})

    def edge(a: str, b: str):
        edges.append({"from": a, "to": b})

    node("phr_0")
    node("dlg_trader_intro")
    node("info_intro_done")
    node("quest_main")
    node("dlg_mechanic_supply")
    node("info_supply_delivered")
    node("quest_main_turn_in")
    node("terminal")
    edge("phr_0", "dlg_trader_intro")
    edge("dlg_trader_intro", "info_intro_done")
    edge("info_intro_done", "quest_main")
    edge("quest_main", "dlg_mechanic_supply")
    edge("dlg_mechanic_supply", "info_supply_delivered")
    edge("info_supply_delivered", "quest_main_turn_in")
    edge("quest_main_turn_in", "terminal")
    # Cancelling/failing the main quest returns to the giver, who can
    # offer it again (precondition only needs intro, not main_done).
    edge("quest_main", "info_intro_done")
    for q in QUESTS:
        if q["kind"] != "repeatable":
            continue
        node(q["id"], on_complete="%=reward_random_money(1:2)%")
        edge("phr_0", q["id"])
        edge(q["id"], "terminal")
    for npc, dialogs in DIALOGS.items():
        for dlg in dialogs:
            for ph in dlg["phrases"]:
                node(f"{dlg['id']}:{ph['id']}")
            for ph in dlg["phrases"]:
                for nxt in ph.get("next", []):
                    edge(f"{dlg['id']}:{ph['id']}", f"{dlg['id']}:{nxt}")
                if not ph.get("next"):
                    edge(f"{dlg['id']}:{ph['id']}", "terminal")
            edge("phr_0", f"{dlg['id']}:0")
    return {"id": "prom_station_base", "nodes": nodes, "edges": edges}


def validate_quests_and_dialogs() -> Dict[str, Any]:
    import v010_core_service
    return v010_core_service.validate_quest_or_dialog_graph(
        quest_dialog_graph())


# ---------------------------------------------------------------------------
# File rendering (all generated from the definition above)
# ---------------------------------------------------------------------------
def _render_task_ltx() -> str:
    lines = ["; Promzone Yuzhniy station base tasks (Paket C showcase)",
             "; Generated by Anomaly Studio promzone_base_service; "
             "task ids follow <character_id>_task_<n>.", ""]
    for q in QUESTS:
        lines.append(f"[{q['id']}]")
        lines.append(f"icon = {q['icon']}")
        lines.append(f"storyline = {str(q['storyline']).lower()}")
        lines.append(f"prior = {q['prior']}")
        if q.get("repeat_timeout"):
            lines.append(f"repeat_timeout = {q['repeat_timeout']}")
        lines.append(f"title = {q['id']}_name")
        lines.append(f"descr = {q['id']}_text")
        lines.extend(q["ltx"])
        lines.append("")
    return "\n".join(lines)


def _quest_strings() -> Dict[str, Dict[str, str]]:
    out = copy.deepcopy(EXTRA_STRINGS)
    for q in QUESTS:
        out[f"{q['id']}_name"] = {"eng": q["title_en"], "rus": q["title_ru"]}
        out[f"{q['id']}_text"] = {"eng": q["descr_en"], "rus": q["descr_ru"]}
    return out


def _render_string_table(strings: Dict[str, Dict[str, str]],
                         lang: str) -> str:
    lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
             "<string_table>"]
    for sid in sorted(strings):
        text = strings[sid].get(lang) or strings[sid].get("eng") or sid
        lines.append(f'    <string id="{escape_xml_attr(sid)}">')
        lines.append(f"        <text>{escape_xml_text(text)}</text>")
        lines.append("    </string>")
    lines.append("</string_table>")
    return "\n".join(lines) + "\n"


def _render_npc_logic(section: str, spec: Dict[str, Any]) -> str:
    trade = "true" if spec.get("trade") else "false"
    use_camp = "true" if spec.get("use_camp") else "false"
    lines = [
        f"; {section} routine at Yuzhniy station (beh scheme, "
        f"pattern from New Levels logic files)",
        "[beh@general]",
        "behavior_state = beh_move",
        "target = waypoint",
        "walk_dist = 10",
        "jog_dist = 500",
        "walk_anim = patrol",
        "jog_anim = assault",
        "gather_items_enabled = false",
        "help_wounded_enabled = true",
        "corpse_detection_enabled = false",
        "meet = meet@general",
        "wounded = nil",
        f"use_camp = {use_camp}",
        "path_end = loop",
        "turn_on_campfire = false",
        "post_combat_time = 0, 0",
        "",
        "[meet@general]",
        "close_anim = wait",
        "close_victim = nil",
        "far_anim = nil",
        "far_victim = nil",
        "close_distance = 0",
        "far_distance = 0",
        "use = {=actor_enemy} false, {=dist_to_actor_le(3)} true, false",
        "snd_on_use = {!dist_to_actor_le(3)} nil",
        "meet_on_talking = false",
        f"trade_enable = {trade}",
        "",
        "[logic]",
        f"suitable = {{=check_npc_name({section})}} true",
        f"active = beh@{section}",
        "prior = 59",
        "",
        f"[beh@{section}]:beh@general",
    ]
    for idx, (wait_ms, anim, pos, look) in enumerate(spec["beh"], 1):
        lines.append(
            f"pt{idx} = {wait_ms}, {anim} | pos: "
            f"{pos[0]}, {pos[1]}, {pos[2]} look: "
            f"{look[0]}, {look[1]}, {look[2]}")
    lines.append("")
    return "\n".join(lines)


def _render_mod_system_ltx() -> str:
    lines = [
        "; Promzone Yuzhniy station base (Paket C showcase)",
        "; DLTX registration following the New Levels 0.53 pattern "
        "(mod_system_new_levels_npcs.ltx).",
        "![dialogs]",
        ">files = dialogs_prom_station",
        "",
        "![profiles]",
        ">files = npc_profile_prom_station",
        ">specific_characters_files = character_desc_prom_station",
        "",
    ]
    for section, spec in NPC_SECTIONS.items():
        lines.append(f"[{section}]:{spec['parent']}")
        lines.append(f'$spawn = "respawn\\{section}"')
        lines.append(f"story_id = {section}")
        if spec.get("profile"):
            lines.append(f"character_profile = {spec['profile']}")
        lines.append(f"spec_rank = {spec['spec_rank']}")
        lines.append("community = stalker")
        lines.append("custom_data = "
                     f"scripts\\promzona\\{section}_logic.ltx")
        lines.append("")
    return "\n".join(lines)


def _render_character_desc() -> str:
    trader_dialogs = [d["id"] for d in DIALOGS["prom_station_trader"]]
    mechanic_dialogs = [d["id"] for d in DIALOGS["prom_station_mechanic"]]
    def block(cid, name_id, visual, rank, money, dialogs):
        out = [f'    <specific_character id="{cid}" team_default="1">',
               f"        <name>{name_id}</name>",
               "        <icon>ui_inGame2_stalker_neutral_2</icon>",
               '        <map_icon x="1" y="0"></map_icon>',
               "        <bio>Loner of the Yuzhniy station base in "
               "the Promzone.</bio>",
               f"        <class>{cid}</class>",
               "        <community>stalker</community>",
               "        <terrain_sect>stalker_terrain</terrain_sect>",
               "        <snd_config>characters_voice\\human\\"
               "stalker_1\\</snd_config>",
               f"        <rank>{rank}</rank>",
               f'        <money min="{money}" max="{money}" '
               f'infinitive="1"/>',
               "        <reputation>500</reputation>",
               f"        <visual>{visual}</visual>",
               "        <supplies>",
               "        [spawn] \\n",
               "        wpn_fort \\n",
               "        ammo_9x18_fmj = 1 \\n",
               '#include "gameplay\\supplies\\character_items.xml"',
               '#include "gameplay\\supplies\\character_food.xml"',
               '#include "gameplay\\supplies\\character_drugs.xml"',
               "        </supplies>",
               '#include "gameplay\\character_criticals.xml"']
        for dlg in dialogs:
            out.append(f"        <actor_dialog>{dlg}</actor_dialog>")
        out.append("    </specific_character>")
        return out
    lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
             "<specific_character_table>"]
    lines += block(
        "prom_station_trader", "st_prom_station_trader",
        "actors\\stalker_neutral\\stalker_neutral2b", 5000, 100000,
        trader_dialogs + ["dm_init_trader", "dm_ordered_task_dialog",
                          "dm_ordered_task_completed_dialog",
                          "dm_ordered_task_cancel_dialog", "buy_route",
                          "actor_break_dialog"])
    lines += block(
        "prom_station_mechanic", "st_prom_station_mechanic",
        "actors\\stalker_neutral\\stalker_neutral_2_mas3", 4000, 50000,
        mechanic_dialogs + ["dm_ordered_task_dialog",
                            "dm_ordered_task_completed_dialog",
                            "dm_ordered_task_cancel_dialog",
                            "actor_break_dialog"])
    lines.append("</specific_character_table>")
    return "\n".join(lines) + "\n"


def _render_npc_profile() -> str:
    lines = ["<?xml version='1.0' encoding=\"UTF-8\"?>", "<xml>"]
    for cid in ("prom_station_trader", "prom_station_mechanic"):
        lines += [f'    <character id="{cid}">',
                  f"        <class>{cid}</class>",
                  f"        <specific_character>{cid}"
                  f"</specific_character>",
                  "    </character>"]
    lines.append("</xml>")
    return "\n".join(lines) + "\n"


def _render_simulation_patch() -> str:
    return (
        "; Add one loner simulation squad to the existing prom_9\n"
        "; (Yuzhniy station) smart terrain.  DLTX merge pattern from\n"
        "; New Levels' mod_simulation_newlevels.ltx; the existing\n"
        "; Freedom squad entry is left untouched.  prom_9\n"
        "; max_population = 2 fits Freedom + loners.  The ! is\n"
        "; mandatory DLTX override syntax: prom_9 already exists\n"
        "; in simulation.ltx (New Levels), a plain [prom_9] makes\n"
        "; the engine abort with a duplicate-section error.\n"
        "![prom_9]\n"
        "stalker_sim_squad_novice = 1\n"
    )


def build_dialog_bundles() -> Dict[str, Any]:
    """Run the studio dialog-bundle API for trader + mechanic."""
    import dialog_dxml_linker_service as linker
    bundles = {}
    for npc, dialogs in DIALOGS.items():
        res = linker.build_safe_dialog_bundle({
            "level_name": LEVEL,
            "npc_character_id": npc,
            "mod_slug": npc,
            "dialogs": copy.deepcopy(dialogs),
            "write_files": False,
        })
        bundles[npc] = res
    return bundles


def build_smart_terrain_design() -> Dict[str, Any]:
    """Run the studio smart-terrain generator over the base chains.

    Design artifact only (see module limits): validates jobs/chains.
    GVIDs come back 0 for promzona because the bundled index has no
    New Levels graph -- reported, not hidden.
    """
    import smart_terrain_waypoint_service as smart
    return smart.generate_smart_terrain_and_waypoints({
        "level_name": LEVEL,
        "smart_name": "prom_station_base",
        "center_pos": STATION_CENTER,
        "max_population": 8,
        "squad_id": 90,
        "respawn_params": {
            "spawn_squads": "stalker_sim_squad_novice, "
                            "stalker_sim_squad_advanced",
            "spawn_num": 1,
        },
        "chains": copy.deepcopy(WAYPOINT_CHAINS),
        "write_files": False,
    })


def build_files(spawn_lua_code: str) -> Dict[str, str]:
    """Assemble the export gamedata tree (relpath -> text).

    ``spawn_lua_code`` must come from the studio project Lua
    generator (placements applied via the placement API); this
    function refuses an empty script instead of faking spawns.
    """
    if not spawn_lua_code or "alife_create" not in spawn_lua_code:
        raise ValueError(
            "spawn_lua_code is empty or has no alife_create; apply the "
            "placements to the studio project first "
            "(apply_to_studio_project)")
    bundles = build_dialog_bundles()
    for npc, bundle in bundles.items():
        if not bundle.get("verified"):
            raise ValueError(
                f"dialog bundle for {npc} failed verification: "
                f"{bundle.get('verification', {}).get('errors')}")
    fragments = []
    strings = _quest_strings()
    for npc in ("prom_station_trader", "prom_station_mechanic"):
        fragments.append(bundles[npc]["fragment_xml"].strip())
        for lang, key in (("eng", "eng"), ("rus", "rus")):
            for sid, text in bundles[npc]["strings"][key].items():
                strings.setdefault(sid, {})[lang] = text
    dialogs_xml = (
        '<?xml version="1.0" encoding="windows-1251" ?>\n'
        "<!-- Promzone Yuzhniy station base dialogs; registered via "
        "mod_system_prom_station.ltx ![dialogs] >files (DLTX, New "
        "Levels pattern).  Fragment blocks generated by the studio "
        "dialog bundle API. -->\n"
        "<game_dialogs>\n" + "\n".join(fragments) + "\n</game_dialogs>\n")
    files: Dict[str, str] = {
        "gamedata/configs/mod_system_prom_station.ltx":
            _render_mod_system_ltx(),
        "gamedata/configs/misc/task/tm_prom_station.ltx":
            _render_task_ltx(),
        "gamedata/configs/misc/mod_simulation_prom_station.ltx":
            _render_simulation_patch(),
        "gamedata/configs/gameplay/dialogs_prom_station.xml": dialogs_xml,
        "gamedata/configs/gameplay/character_desc_prom_station.xml":
            _render_character_desc(),
        "gamedata/configs/gameplay/npc_profile_prom_station.xml":
            _render_npc_profile(),
        "gamedata/configs/text/eng/st_prom_station.xml":
            _render_string_table(strings, "eng"),
        "gamedata/configs/text/rus/st_prom_station.xml":
            _render_string_table(strings, "rus"),
        f"gamedata/scripts/mod_studio_spawns_{PROJECT_ID}.script":
            spawn_lua_code,
    }
    for section, spec in NPC_SECTIONS.items():
        files[f"gamedata/configs/scripts/promzona/{section}_logic.ltx"] = \
            _render_npc_logic(section, spec)
    return files



def _own_config_texts() -> Dict[str, str]:
    """Rendered base files as configs-relative texts for indexing."""
    bundles = build_dialog_bundles()
    strings = _quest_strings()
    fragments = []
    for npc in ("prom_station_trader", "prom_station_mechanic"):
        fragments.append(bundles[npc]["fragment_xml"].strip())
        for lang, key in (("eng", "eng"), ("rus", "rus")):
            for sid, text in bundles[npc]["strings"][key].items():
                strings.setdefault(sid, {})[lang] = text
    texts = {
        "mod_system_prom_station.ltx": _render_mod_system_ltx(),
        "misc/task/tm_prom_station.ltx": _render_task_ltx(),
        "misc/mod_simulation_prom_station.ltx":
            _render_simulation_patch(),
        "gameplay/dialogs_prom_station.xml":
            "<game_dialogs>\n" + "\n".join(fragments)
            + "\n</game_dialogs>\n",
        "gameplay/character_desc_prom_station.xml":
            _render_character_desc(),
        "gameplay/npc_profile_prom_station.xml":
            _render_npc_profile(),
        "text/eng/st_prom_station.xml":
            _render_string_table(strings, "eng"),
        "text/rus/st_prom_station.xml":
            _render_string_table(strings, "rus"),
    }
    for section, spec in NPC_SECTIONS.items():
        texts[f"scripts/promzona/{section}_logic.ltx"] = \
            _render_npc_logic(section, spec)
    return texts


def validate_against_config_index(
        external_known: Optional[Dict[str, Any]] = None,
        external_complete_kinds: Optional[Any] = None
        ) -> Dict[str, Any]:
    """Check every base reference against own files + mounted data.

    Own references (quest/dialog/string/profile ids the base itself
    defines) must resolve in the base's own rendered files -- a miss
    is a definition bug and blocks export.  External references
    (vanilla parents, dm_* dialogs, simulation squad, placement
    sections) resolve against the combined all.spawn + config index;
    unresolved ones are warnings while their kind is not proven
    complete (addon mount), and errors once it is.
    """
    import config_index_service
    import v010_core_service

    own = config_index_service.build_index_from_texts(
        _own_config_texts())
    if external_known is None:
        import spawn_data_service
        combined = spawn_data_service.combined_reference_registry()
        external_known = combined["known_refs"]
        external_complete_kinds = combined["refs_complete_kinds"]
        external_summary = combined["summary"]
    else:
        external_summary = None
    complete = {str(k) for k in (external_complete_kinds or [])}
    own_known = own["known_refs"]
    generic: set = set()
    by_kind = {k: set(v) for k, v in external_known.items()}

    references: List[Dict[str, Any]] = []
    errors: List[str] = []
    warnings: List[str] = []
    warned: set = set()

    def check(ref: str, kind: str, source: str, own_expected: bool):
        if not ref:
            return
        if any(r["ref"] == ref and r["kind"] == kind
               and r["source"] == source for r in references):
            return
        in_own = ref in own_known.get(kind, []) or (
            kind in ("npc", "target")
            and ref in own_known.get("section", []))
        in_external = v010_core_service._ref_resolved(
            ref, kind, generic, by_kind)
        resolved_in = ("own" if in_own else
                       "external" if in_external else "unresolved")
        references.append({
            "ref": ref, "kind": kind, "source": source,
            "own_expected": own_expected,
            "resolved_in": resolved_in,
            "kind_complete": kind in complete})
        if resolved_in == "unresolved":
            msg = (f"{source}: {kind} '{ref}' not found in "
                   f"{'own base files' if own_expected else 'mounted data'}")
            if own_expected or kind in complete:
                if (ref, kind) not in warned:
                    errors.append(msg)
                    warned.add((ref, kind))
            elif (ref, kind) not in warned:
                warned.add((ref, kind))
                warnings.append(
                    msg + " (kind not proven complete in this "
                          "mount; expected from the full game)")

    # Placements: NPC sections are own, object sections external.
    for place in PLACEMENTS:
        own_section = place["section"] in NPC_SECTIONS
        check(place["section"],
              "npc" if place["category"] == "npc" else "section",
              f"placement {place['name']}", own_section)
    # NPC definitions: parent/profile/logic.
    for section, spec in NPC_SECTIONS.items():
        check(spec["parent"], "npc", f"npc {section} parent", False)
        if spec.get("profile"):
            check(spec["profile"], "profile",
                  f"npc {section} profile", True)
    # Quests: giver, string ids, condlist references.
    for quest in QUESTS:
        check(quest["giver"], "npc", f"quest {quest['id']} giver",
              True)
        check(quest["id"], "task", f"quest {quest['id']}", True)
        for suffix in ("_name", "_text"):
            check(quest["id"] + suffix, "string",
                  f"quest {quest['id']} title/descr", True)
        node: Dict[str, Any] = {"id": quest["id"]}
        for line in quest["ltx"]:
            if "=" in line:
                key, value = line.split("=", 1)
                node[key.strip()] = value.strip()
        for field in ("job_descr", "fetch_descr",
                      "task_complete_descr"):
            if node.get(field):
                check(node[field], "string",
                      f"quest {quest['id']} {field}", True)
        for ref in v010_core_service.extract_quest_references(node):
            if ref["ref"] in (quest["id"],):
                continue
            check(ref["ref"], ref["kind"],
                  f"quest {quest['id']} {ref['field']}",
                  ref["ref"].startswith("prom_station_"))
    # Dialogs: own ids + info flow; actor_dialog refs from the
    # character descriptions (dm_* are vanilla/external).
    for npc, dialogs in DIALOGS.items():
        for dlg in dialogs:
            check(dlg["id"], "dialog", f"dialogs of {npc}", True)
    for ref in own["dialog_refs"]:
        check(ref, "dialog", "character_desc actor_dialog",
              ref.startswith("prom_station_"))
    # Simulation patch + character-desc externals.
    check(SMART_TERRAIN, "smart_terrain", "simulation patch", False)
    check("stalker_sim_squad_novice", "squad",
          "simulation patch", False)
    check("stalker_terrain", "section",
          "character_desc terrain_sect", False)
    for item in ("wpn_fort", "ammo_9x18_fmj"):
        check(item, "item", "character_desc supplies", False)
    for sid in EXTRA_STRINGS:
        check(sid, "string", "extra strings", True)

    unresolved = [r for r in references
                  if r["resolved_in"] == "unresolved"]
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "references": references,
        "reference_count": len(references),
        "resolved_own": sum(1 for r in references
                            if r["resolved_in"] == "own"),
        "resolved_external": sum(1 for r in references
                                 if r["resolved_in"] == "external"),
        "unresolved": unresolved,
        "own_counts": own["counts"],
        "external_complete_kinds": sorted(complete),
        "external_summary": external_summary,
    }


# ---------------------------------------------------------------------------
# Studio project application + export
# ---------------------------------------------------------------------------
def apply_to_studio_project(switch_back: bool = True) -> Dict[str, Any]:
    """Create/refresh the prom_station_base project via studio APIs.

    Placements are (re)applied through the placement API, the spawn
    Lua is generated by the project service, quests/dialogs are
    validated.  The previously active project is restored afterwards
    (``switch_back``) so the editor state Nils left is preserved.
    """
    import project_service
    import settings_service
    import v010_core_service

    previous = settings_service.load_settings().get("active_project") \
        or "default"
    created = False
    if not project_service._project_exists(PROJECT_ID):
        res = project_service.create_project({
            "project_id": PROJECT_ID,
            "title": "Promzone Yuzhniy Station Base",
            "version": "0.1.0",
            "description": "Paket C showcase: loner base at prom_9 "
                           "Yuzhniy train station (promzona).",
            "switch_to": False,
        })
        if res.get("ok") is False:
            return {"ok": False, "code": res.get("code"),
                    "error": res.get("error")}
        created = True
    project_service.save_manifest(PROJECT_ID, {
        "entry_level": LEVEL,
        "entry_campaign": "tm_prom_station.ltx",
        "entry_dialog": "prom_station_trader_intro",
        "archive_name": "zzz_prom_station_base.db0",
    })
    switch = project_service.switch_project({"project_id": PROJECT_ID})
    if switch.get("ok") is False:
        return {"ok": False, "code": switch.get("code"),
                "error": switch.get("error")}
    try:
        clear = v010_core_service.handle_placement_action(
            {"op": "clear", "level": LEVEL})
        if clear.get("ok") is False:
            return {"ok": False, "error": f"placement clear failed: {clear}"}
        placed = []
        for p in PLACEMENTS:
            res = v010_core_service.handle_placement_action({
                "op": "place", "level": LEVEL,
                "name": p["name"], "section": p["section"],
                "mesh": p["mesh"], "category": p["category"],
                "x": p["pos"][0], "y": p["pos"][1], "z": p["pos"][2],
                "rot_y": p["rot_y"], "scale": 1.0,
                "lvid": p["lvid"], "gvid": p["gvid"],
                "story_id": p["story_id"],
            })
            if res.get("ok") is False:
                return {"ok": False,
                        "error": f"placement {p['name']} failed: {res}"}
            placed.append(res["object"]["name"])
        save = project_service.save_project_and_snapshot({
            "project_id": PROJECT_ID, "create_snapshot": True,
            "snapshot_label": "paket_c_prom_station_base",
        })
        lua = project_service.generate_lua_spawn_script(
            PROJECT_ID, write_to_disk=True)
    finally:
        if switch_back and previous != PROJECT_ID:
            project_service.switch_project({"project_id": previous})
    return {
        "ok": bool(lua.get("ok")),
        "project_id": PROJECT_ID,
        "created": created,
        "placed": placed,
        "placed_count": len(placed),
        "lua_entity_count": lua.get("entity_count"),
        "lua_code": lua.get("lua_code", ""),
        "lua_warnings": lua.get("warnings", []),
        "snapshot": save.get("snapshot_created"),
        "restored_project": previous if switch_back else None,
    }


def export_base(output_dir: str | Path, spawn_lua_code: str,
                parsed: Optional[Dict[str, Any]] = None
                ) -> Dict[str, Any]:
    """Write the validated export tree outside the repo.

    Gate: definition validation (+ parsed-data checks when supplied),
    quest/dialog softlock validator, dialog bundle verification and
    the export reference gate.  Any gate error blocks the export
    (nothing is written) and is reported with its reason.
    """
    definition = validate_definition(parsed)
    config_refs = validate_against_config_index()
    graph = validate_quests_and_dialogs()
    smart = build_smart_terrain_design()
    gate_errors = list(definition["errors"]) + list(
        config_refs["errors"])
    if not graph.get("ok"):
        gate_errors.append(
            f"quest/dialog graph validation failed: {graph.get('issues')}")
    if not smart.get("ok"):
        gate_errors.append(f"smart-terrain design failed: {smart}")
    files = {}
    if not gate_errors:
        try:
            files = build_files(spawn_lua_code)
        except ValueError as exc:
            gate_errors.append(str(exc))
    target = validate_write_target(
        output_dir, purpose="promzone base export output_dir")
    written: List[str] = []
    reference = None
    if not gate_errors:
        # Stage in memory -> write -> reference gate over the tree;
        # on gate failure the tree stays for inspection but ok=False.
        for rel, text in sorted(files.items()):
            dest = safe_join(target, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dest, text.encode("cp1251", "replace"))
            written.append(rel)
        import export_bundle
        reference = export_bundle.reference_validation(
            target / "gamedata", level=LEVEL)
        gate_errors.extend(e["message_en"] for e in reference["errors"])
    warnings = list(definition["warnings"]) + list(
        config_refs["warnings"])
    if reference:
        warnings.extend(w["message_en"] for w in reference["warnings"])
    if smart.get("center_gvid") == 0:
        warnings.append(
            "smart-terrain generator returned GVID 0 for promzona "
            "(bundled index has base levels only); definition GVIDs "
            "from the parsed all.spawn graph are used instead")
    return {
        "ok": not gate_errors,
        "output_dir": str(target),
        "written_files": written,
        "gate_errors": gate_errors,
        "warnings": warnings,
        "definition": definition,
        "graph_validation": {k: graph.get(k) for k in
                             ("ok", "node_count", "edge_count",
                              "error_count", "warn_count")},
        "smart_design": {"ok": smart.get("ok"),
                         "jobs": len(smart.get("jobs", [])),
                         "chains": len(smart.get("waypoint_chains", [])),
                         "center_gvid": smart.get("center_gvid")},
        "reference_gate": (reference or {}).get("typechecker"),
        "config_references": {
            k: config_refs.get(k) for k in
            ("ok", "reference_count", "resolved_own",
             "resolved_external", "unresolved", "own_counts",
             "external_complete_kinds")},
    }


# Extensions that must never ship in the base package: game data
# (meshes, archives, spawn binaries, textures) stays out -- the
# export is text configs/scripts only (Paket S MO2-Zip-Endabnahme).
MO2_ZIP_FORBIDDEN_SUFFIXES = {
    ".spawn", ".db0", ".ogf", ".dds", ".thm", ".xr", ".geom",
    ".cform", ".ai", ".details", ".hom", ".snd_env",
}


def write_mo2_zip(export_dir: str | Path, zip_path: str | Path,
                  version: str = "0.1.0",
                  comments: str = "Promzone Yuzhniy station base "
                  "(prom_9) built with Anomaly Studio; see "
                  "docs/promzone-base.md") -> Dict[str, Any]:
    """Package a gated export tree as an MO2-installable zip.

    Paket S: the export tree alone is a loose ``gamedata/`` folder;
    MO2 users install from an archive, so packaging must be a
    reproducible step, not a manual zip.  Layout matches the studio
    quest zip (``quest_logic_service.build_moddb_addon_zip``):
    ``gamedata/...`` at the archive root plus ``meta.ini``.
    Deterministic: sorted entries, fixed timestamps, so rebuilding
    the same tree yields the same sha256.  Refuses (ok=False,
    nothing written) when the tree is missing or contains game
    data -- a blocked package is reported, never faked.
    """
    import hashlib
    import zipfile

    from atomic_io import atomic_output_path

    root = Path(export_dir)
    gd = root / "gamedata"
    if not gd.is_dir():
        return {"ok": False,
                "error": f"export tree has no gamedata/: {root}"}
    files = sorted(
        p for p in gd.rglob("*") if p.is_file() and not p.is_symlink())
    if not files:
        return {"ok": False, "error": f"export gamedata is empty: {gd}"}
    forbidden = [str(p.relative_to(root)) for p in files
                 if p.suffix.lower() in MO2_ZIP_FORBIDDEN_SUFFIXES]
    if forbidden:
        return {"ok": False,
                "error": "game data must not ship in the base zip: "
                         + ", ".join(forbidden)}
    target = validate_write_target(
        zip_path, purpose="promzone base MO2 zip")
    if target.suffix.lower() != ".zip":
        return {"ok": False,
                "error": f"MO2 package must end in .zip: {target}"}
    target.parent.mkdir(parents=True, exist_ok=True)
    meta_ini = (
        "[General]\n"
        "gameName=stalkeranomaly\n"
        "modid=0\n"
        f"version={version}\n"
        f"newestVersion={version}\n"
        'category="Quests, Storylines & Gameplay"\n'
        f"installationFile={target.name}\n"
        f'comments="{comments}"\n'
        'notes="Exported directly from Anomaly 1.5.3 Studio"\n'
    )
    entries = ["meta.ini"] + [
        p.relative_to(root).as_posix() for p in files]
    with atomic_output_path(target, backup=True) as tmp_zip, \
            zipfile.ZipFile(tmp_zip, "w",
                            compression=zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("meta.ini", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(info, meta_ini.encode("utf-8"))
        for path in files:
            arc = path.relative_to(root).as_posix()
            info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())
    data = target.read_bytes()
    return {
        "ok": True,
        "zip_path": str(target),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "entries": entries,
    }
