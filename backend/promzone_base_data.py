#!/usr/bin/env python3
"""Promzone Yuzhniy station base -- data definitions.

This module owns the static definition data for the Paket C showcase:
placements, NPC section definitions, waypoint chains, quests, string
entries, dialogs and the MO2 zip suffix denylist.  Behaviour lives in
the validation/render/build/export modules; this file has no logic.
"""
from __future__ import annotations

from typing import Any, Dict, List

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
# Extensions that must never ship in the base package: game data
# (meshes, archives, spawn binaries, textures) stays out -- the
# export is text configs/scripts only (Paket S MO2-Zip-Endabnahme).
MO2_ZIP_FORBIDDEN_SUFFIXES = {
    ".spawn", ".db0", ".ogf", ".dds", ".thm", ".xr", ".geom",
    ".cform", ".ai", ".details", ".hom", ".snd_env",
}
