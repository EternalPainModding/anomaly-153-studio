#!/usr/bin/env python3
"""Promzone mercenary base + living ecosystem (Garbage-density).

Site: ``prom_12`` "Promzone. Gas station" (-17.5,-28.7,-334.5),
~380 m south of the Yuzhniy station base (prom_9).  Collision check
against New Levels 0.53 (verified in its loose configs + parsed
all.spawn, 2026-12-20):

* Redemption storyline uses prom_1/5/6/7/8/10/15 in promzona --
  prom_12 is never referenced by its tasks/dialogs/scripts.
* prom_12 is a ``default_base`` smart terrain (max_population 1, no
  respawn entry, no simulation squad in mod_simulation_newlevels),
  with existing guard/walker/surge patrols and a surge hide -- the
  same complement pattern as the station base at prom_9.
* Nearest anomaly/radiation hazard is ~95 m away; level changer to
  Trucks Cemetery is ~59 m south (guards watch the north/west, the
  changer approach stays clear).
* Every new id lives in the ``prom_merc_*`` namespace; registration
  is additive DLTX (``mod_system_prom_merc.ltx``,
  ``mod_simulation_prom_merc.ltx``,
  ``mod_simulation_objects_props_prom_merc.ltx``) plus own
  ``tm_prom_merc.ltx`` / dialog / profile / string files.  No New
  Levels or station-base file is overwritten; quest/dialog/info ids
  do not intersect ``redemption_*`` or ``prom_station_*``
  (``collision_check`` proves it against supplied id sets).

Ecosystem (Nils: alive like Garbage / Wild Territory, normal-PC
density, not APU-optimised, not absurd): station base (prom_9,
loners+Freedom) <-> wagon camp (prom_11, bandit vs loner conflict
point like the Garbage hangar) <-> gas station (prom_12, mercs),
radar camp/station (prom_13/14, loner/bandit pressure), mutant
lairs (prom_1..8/10/13/15 respawns already in New Levels) and
anomaly fields stay as the mutant/artefact layer.  Simulation
squads roam between smart terrains via the simulation props
(killer/stalker/bandit availability); the merc patrol route crosses
the wagon camp and map centre toward the station outskirts, where
it can meet the station patrol.  Respawn comes from simulation
squads (merc/bandit/loner), story NPCs do not respawn -- neither
base can be permanently wiped by simulation alone.

Honest limits: not run in-engine; DLTX merge semantics, beh routes
over ~300 m, faction relations (killer vs stalker) and balancing
are pattern-based and unverified until Nils' playtest.  No
all.spawn writing; no new smart-terrain entity.
"""
from __future__ import annotations

import copy
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from atomic_io import atomic_write_bytes  # noqa: E402
from path_security import (  # noqa: E402
    escape_xml_attr, escape_xml_text, safe_join, validate_write_target)

LEVEL = "promzona"
PROJECT_ID = "prom_merc_base"
SMART_TERRAIN = "prom_12"
BASE_CENTER = [-17.5, -28.7, -334.5]
STATION_CENTER = [-154.1, -28.5, 22.1]
BASE_RADIUS = 60.0
MIN_HAZARD_DISTANCE = 25.0
# Smart terrains the Redemption storyline touches in promzona
# (verified in New Levels scripts); ecosystem patches must not
# touch these.
REDEMPTION_SMARTS = {"prom_1", "prom_5", "prom_6", "prom_7",
                     "prom_8", "prom_10", "prom_15"}

PLACEMENTS: List[Dict[str, Any]] = [
    {"name": "prom_merc_campfire", "section": "campfire",
     "mesh": "dynamics/campfires/fireplace_1.ogf", "category": "logic",
     "role": "campfire", "pos": [-8.0, -28.6, -332.0], "rot_y": 0.0,
     "lvid": 331101, "gvid": 5441, "story_id": "prom_merc_campfire"},
    {"name": "prom_merc_personal_box", "section": "inventory_box",
     "mesh": "dynamics/equipment_cache/equipment_box_01_case.ogf",
     "category": "stash", "role": "personal_box",
     "pos": [-6.0, -28.6, -329.0], "rot_y": 90.0,
     "lvid": 332919, "gvid": 5441, "story_id": "prom_merc_personal_box"},
    {"name": "prom_merc_sleep_1", "section": "itm_sleepbag",
     "mesh": "dynamics/equipments/item_sleepbag.ogf", "category": "item",
     "role": "sleeping_place", "pos": [12.0, -28.4, -340.0], "rot_y": 0.0,
     "lvid": 358118, "gvid": 5446, "story_id": "prom_merc_sleep_1"},
    {"name": "prom_merc_sleep_2", "section": "itm_sleepbag",
     "mesh": "dynamics/equipments/item_sleepbag.ogf", "category": "item",
     "role": "sleeping_place", "pos": [10.0, -28.4, -341.0], "rot_y": 15.0,
     "lvid": 355299, "gvid": 5446, "story_id": "prom_merc_sleep_2"},
    {"name": "prom_merc_workbench", "section": "box_wood_01",
     "mesh": "dynamics/box/box_wood_01.ogf", "category": "item",
     "role": "workbench", "pos": [-6.0, -28.6, -338.0], "rot_y": 45.0,
     "lvid": 332906, "gvid": 5445, "story_id": "prom_merc_workbench"},
    {"name": "prom_merc_commander", "section": "prom_merc_commander",
     "mesh": "actors/stalker_merc/stalker_merc_4.ogf", "category": "npc",
     "role": "commander", "pos": [-8.0, -28.6, -328.0], "rot_y": -90.0,
     "lvid": 331106, "gvid": 5441, "story_id": "prom_merc_commander"},
    {"name": "prom_merc_medic", "section": "prom_merc_medic",
     "mesh": "actors/stalker_merc/stalker_merc_medic_2.ogf",
     "category": "npc", "role": "medic",
     "pos": [-4.0, -28.6, -326.0], "rot_y": 180.0,
     "lvid": 335950, "gvid": 5441, "story_id": "prom_merc_medic"},
    {"name": "prom_merc_trader", "section": "prom_merc_trader",
     "mesh": "actors/stalker_merc/stalker_merc_2.ogf", "category": "npc",
     "role": "trader", "pos": [-2.0, -28.6, -330.0], "rot_y": 90.0,
     "lvid": 338976, "gvid": 5445, "story_id": "prom_merc_trader"},
    {"name": "prom_merc_guard_south", "section": "prom_merc_guard_south",
     "mesh": "actors/stalker_merc/stalker_merc_2_helm_tactic.ogf",
     "category": "npc", "role": "guard",
     "pos": [-18.5, -28.7, -342.2], "rot_y": 180.0,
     "lvid": 315381, "gvid": 5443, "story_id": "prom_merc_guard_south"},
    {"name": "prom_merc_guard_north", "section": "prom_merc_guard_north",
     "mesh": "actors/stalker_merc/stalker_merc_1_helm_tactic.ogf",
     "category": "npc", "role": "guard",
     "pos": [-23.9, -28.5, -324.7], "rot_y": 0.0,
     "lvid": 307102, "gvid": 5441, "story_id": "prom_merc_guard_north"},
    {"name": "prom_merc_fighter_1", "section": "prom_merc_fighter_1",
     "mesh": "actors/stalker_merc/stalker_merc2a.ogf", "category": "npc",
     "role": "camp_merc", "pos": [-10.0, -28.6, -334.0], "rot_y": -90.0,
     "lvid": 327938, "gvid": 5441, "story_id": "prom_merc_fighter_1"},
    {"name": "prom_merc_fighter_2", "section": "prom_merc_fighter_2",
     "mesh": "actors/stalker_merc/stalker_merc2b.ogf", "category": "npc",
     "role": "camp_merc", "pos": [-12.0, -28.6, -330.0], "rot_y": 90.0,
     "lvid": 324775, "gvid": 5441, "story_id": "prom_merc_fighter_2"},
    {"name": "prom_merc_patrol", "section": "prom_merc_patrol",
     "mesh": "actors/stalker_merc/stalker_merc_2_mask.ogf",
     "category": "npc", "role": "patrol",
     "pos": [-1.5, -28.6, -315.1], "rot_y": 0.0,
     "lvid": 339964, "gvid": 5441, "story_id": "prom_merc_patrol"},
]

# Patrol route: gas station -> wagon camp (prom_11) -> map centre ->
# station outskirts (meets station patrol loop) -> back.  Long beh
# route; engine pathing unverified (documented limit).
PATROL_ROUTE = [
    (8000, "guard", [-1.5, -28.6, -315.1], [-1.5, -28.6, -305.1]),
    (8000, "guard", [-40.0, -28.5, -230.0], [-40.0, -28.5, -220.0]),
    (12000, "guard", [-62.4, -28.1, -141.9], [-62.4, -28.1, -131.9]),
    (8000, "guard", [-100.0, -28.5, -70.0], [-100.0, -28.5, -60.0]),
    (12000, "guard", [-140.0, -28.5, 10.0], [-140.0, -28.5, 20.0]),
    (8000, "guard", [-100.0, -28.5, -70.0], [-100.0, -28.5, -80.0]),
    (8000, "guard", [-40.0, -28.5, -230.0], [-40.0, -28.5, -240.0]),
]

NPC_SECTIONS: Dict[str, Dict[str, Any]] = {
    "prom_merc_commander": {
        "parent": "sim_default_killer_4", "spec_rank": "veteran",
        "profile": "prom_merc_commander", "trade": False,
        "beh": [(20000, "wait", [-8.0, -28.6, -328.0], [-8.0, -28.6, -332.0])]},
    "prom_merc_medic": {
        "parent": "sim_default_killer_medic", "spec_rank": "experienced",
        "profile": "prom_merc_medic", "trade": False,
        "beh": [(20000, "wait", [-4.0, -28.6, -326.0], [-8.0, -28.6, -332.0])]},
    "prom_merc_trader": {
        "parent": "sim_default_killer_trader", "spec_rank": "experienced",
        "profile": "prom_merc_trader", "trade": True,
        "beh": [(20000, "wait", [-2.0, -28.6, -330.0], [-8.0, -28.6, -332.0])]},
    "prom_merc_guard_south": {
        "parent": "sim_default_killer_3", "spec_rank": "veteran",
        "profile": None, "trade": False,
        "beh": [(20000, "guard", [-18.5, -28.7, -342.2],
                 [-21.0, -28.7, -345.5])]},
    "prom_merc_guard_north": {
        "parent": "sim_default_killer_3", "spec_rank": "experienced",
        "profile": None, "trade": False,
        "beh": [(20000, "guard", [-23.9, -28.5, -324.7],
                 [-27.7, -28.1, -320.7])]},
    "prom_merc_fighter_1": {
        "parent": "sim_default_killer_2", "spec_rank": "experienced",
        "profile": None, "trade": False, "use_camp": True,
        "beh": [(20000, "wait", [-10.0, -28.6, -334.0], [-8.0, -28.6, -332.0])]},
    "prom_merc_fighter_2": {
        "parent": "sim_default_killer_2", "spec_rank": "regular",
        "profile": None, "trade": False, "use_camp": True,
        "beh": [(20000, "wait", [-12.0, -28.6, -330.0], [-8.0, -28.6, -332.0])]},
    "prom_merc_patrol": {
        "parent": "sim_default_killer_3", "spec_rank": "veteran",
        "profile": None, "trade": False, "beh": PATROL_ROUTE},
}

WAYPOINT_CHAINS: List[Dict[str, Any]] = [
    {"role": "guard_walk", "name": "prom_merc_guard_north_walk",
     "points": [{"name": "wp00|a=guard", "position": [-23.9, -28.5, -324.7]}]},
    {"role": "guard_look", "name": "prom_merc_guard_north_look",
     "points": [{"name": "wp00", "position": [-27.7, -28.1, -320.7],
                 "flags": 1}]},
    {"role": "patrol_walk", "name": "prom_merc_patrol_walk",
     "points": [{"name": f"wp{i:02d}|a=patrol", "position": list(pt[2])}
                for i, pt in enumerate(PATROL_ROUTE)]},
    {"role": "camp_work", "name": "prom_merc_camp_work",
     "points": [{"name": "wp00", "position": [-10.0, -28.6, -334.0]}]},
]

# Ecosystem simulation: Garbage-like density.  prom_11 wagon camp =
# hangar-style conflict point (bandits vs loners), prom_13/14 radar
# = contested east, prom_12 = merc home.  Redemption smarts untouched.
ECOSYSTEM_SIMULATION: Dict[str, List[str]] = {
    "prom_12": ["merc_sim_squad_advanced = 1",
                "merc_sim_squad_novice = 1"],
    "prom_11": ["bandit_sim_squad_advanced = 1",
                "stalker_sim_squad_advanced = 1"],
    "prom_13": ["stalker_sim_squad_novice = 1",
                "bandit_sim_squad_novice = 1"],
    "prom_14": ["bandit_sim_squad_advanced = 1",
                "merc_sim_squad_novice = 1"],
}
# Roaming availability (simulation props DLTX): factions may move
# between these bases; mutant lairs keep New Levels' own props.
ECOSYSTEM_PROPS: Dict[str, List[str]] = {
    "prom_12": ["killer = 1"],
    "prom_11": ["killer = 1"],
    "prom_13": ["killer = 1"],
    "prom_14": ["killer = 1"],
}

QUESTS: List[Dict[str, Any]] = [
    {"id": "prom_merc_commander_task_1", "giver": "prom_merc_commander",
     "kind": "repeatable", "icon": "ui_inGame2_Odin_vistrel",
     "storyline": False, "prior": 60, "repeat_timeout": 28800,
     "title_en": "Recon: wagon camp",
     "descr_en": "The commander wants the wagon camp watched. Clear "
                 "hostiles around it and report back.",
     "title_ru": "Разведка: лагерь у вагонов",
     "descr_ru": "Командир хочет держать лагерь у вагонов под "
                 "наблюдением. Зачистите враждебных вокруг и доложите.",
     "ltx": [
         "job_descr = prom_merc_commander_task_1_about",
         "task_complete_descr = prom_merc_commander_task_1_finish",
         "stage_complete = 1",
         "target_functor = general_bounty_task",
         "status_functor = bounty_task",
         "on_job_descr = %=setup_bounty_task(prom_merc_commander_task_1:true:false:bandit)%",
         "on_complete = %=reward_random_money(7000:9000) =reward_stash(true) "
         "=complete_task_inc_goodwill(50:killer) "
         "=inc_task_stage(prom_merc_commander_task_1)%",
         "on_fail = %=fail_task_dec_goodwill(25:killer)%"]},
    {"id": "prom_merc_commander_task_2", "giver": "prom_merc_commander",
     "kind": "repeatable", "icon": "ui_iconsTotal_mutant",
     "storyline": False, "prior": 40, "repeat_timeout": 43200,
     "title_en": "Defend the gas station",
     "descr_en": "Mutants probe the gas station perimeter. Thin them "
                 "out and report to the commander.",
     "title_ru": "Оборона заправки",
     "descr_ru": "Мутанты проверяют периметр заправки. Проредите их "
                 "и доложите командиру.",
     "ltx": [
         "precondition = {=validate_assault_task(prom_merc_commander_task_2:1:1:nil:false:true:nil)} true, false",
         "job_descr = prom_merc_commander_task_2_about",
         "task_complete_descr = prom_merc_commander_task_2_finish",
         "stage_complete = 1",
         "target_functor = assault_task_target_functor",
         "status_functor = assault_task_status_functor",
         "status_functor_params = monster, monster_predatory_day, "
         "monster_predatory_night, monster_vegetarian, "
         "monster_zombied_day, monster_zombied_night, monster_special",
         "on_job_descr = %=setup_assault_task(prom_merc_commander_task_2)%",
         "on_complete = %=complete_task_inc_goodwill(50:killer) "
         "=reward_random_money(5000:7000) =reward_stash(true) "
         "=inc_task_stage(prom_merc_commander_task_2)%",
         "on_fail = %=fail_task_dec_goodwill(25:killer)%"]},
    {"id": "prom_merc_trader_task_1", "giver": "prom_merc_trader",
     "kind": "repeatable", "icon": "ui_iconsTotal_artefact",
     "storyline": False, "prior": 55, "repeat_timeout": 21200,
     "title_en": "Artefacts for the Syndicate",
     "descr_en": "Bring any artefact to the merc trader at the "
                 "Promzone gas station. Cash and goodwill paid.",
     "title_ru": "Артефакты для Синдиката",
     "descr_ru": "Принесите любой артефакт торговцу наёмников на "
                 "заправке Промзоны. Платят деньгами и репутацией.",
     "ltx": [
         "title_functor = general_fetch_task",
         "descr_functor = general_fetch_task",
         "job_descr = prom_merc_trader_task_1_about",
         "fetch_descr = prom_merc_trader_task_1_fetch_about",
         "task_complete_descr = prom_merc_trader_task_1_fetch_finish",
         "stage_complete = 1",
         "target_functor = general_fetch_task",
         "status_functor = actor_has_fetch_item",
         "fetch_func = %=setup_fetch_task(prom_merc_trader_task_1_fetch:artefacts:1:1)%",
         "on_complete = %=complete_task_inc_goodwill(50:killer) "
         "=fetch_reward_and_remove(prom_merc_trader_task_1_fetch:1.35) "
         "=reward_stash(true) =inc_task_stage(prom_merc_trader_task_1)%",
         "on_fail = %=fail_task_dec_goodwill(25:killer)%"]},
    {"id": "prom_merc_medic_task_1", "giver": "prom_merc_medic",
     "kind": "repeatable", "icon": "ui_inGame2_Pripasi",
     "storyline": False, "prior": 35, "repeat_timeout": 16200,
     "title_en": "Medical supplies",
     "descr_en": "The merc medic needs mutant parts for field "
                 "medicine. Bring what you can spare.",
     "title_ru": "Медицинские припасы",
     "descr_ru": "Медику наёмников нужны части мутантов для полевой "
                 "медицины. Принесите, что сможете.",
     "ltx": [
         "title_functor = general_fetch_task",
         "descr_functor = general_fetch_task",
         "job_descr = prom_merc_medic_task_1_about",
         "fetch_descr = prom_merc_medic_task_1_fetch_about",
         "task_complete_descr = prom_merc_medic_task_1_fetch_finish",
         "stage_complete = 1",
         "target_functor = general_fetch_task",
         "status_functor = actor_has_fetch_item",
         "fetch_func = %=setup_fetch_task(prom_merc_medic_task_1_fetch:mutant_meat:4:6)%",
         "on_complete = %=fetch_reward_and_remove(prom_merc_medic_task_1_fetch:1.3) "
         "=reward_stash(true) =complete_task_inc_goodwill(50:killer) "
         "=inc_task_stage(prom_merc_medic_task_1) "
         "=pstor_reset(prom_merc_medic_task_1_fetch)%",
         "on_fail = %=fail_task_dec_goodwill(25:killer) "
         "=pstor_reset(prom_merc_medic_task_1_fetch)%"]},
]

EXTRA_STRINGS: Dict[str, Dict[str, str]] = {
    "st_prom_merc_commander": {"eng": "Major Flint (merc commander)",
                               "rus": "Майор Флинт (командир наёмников)"},
    "st_prom_merc_medic": {"eng": "Suture (merc medic)",
                           "rus": "Шов (медик наёмников)"},
    "st_prom_merc_trader": {"eng": "Ledger (merc trader)",
                            "rus": "Бухгалтер (торговец наёмников)"},
}
for _q in QUESTS:
    EXTRA_STRINGS[f"{_q['id']}_about"] = {"eng": _q["title_en"],
                                         "rus": _q["title_ru"]}
    EXTRA_STRINGS[f"{_q['id']}_finish"] = {"eng": "Contract closed",
                                          "rus": "Контракт закрыт"}
    if "fetch" in " ".join(_q["ltx"]):
        EXTRA_STRINGS[f"{_q['id']}_fetch_about"] = {
            "eng": "Bring the goods", "rus": "Принести товар"}
        EXTRA_STRINGS[f"{_q['id']}_fetch_finish"] = {
            "eng": "Goods delivered", "rus": "Товар доставлен"}

DIALOGS: Dict[str, List[Dict[str, Any]]] = {
    "prom_merc_commander": [
        {"id": "prom_merc_commander_intro",
         "dont_has_info": ["prom_merc_intro_done"],
         "phrases": [
             {"id": "0", "text_en": "Who holds this gas station?",
              "text_ru": "Кто держит эту заправку?", "next": ["1"]},
             {"id": "1",
              "text_en": "Syndicate. We watch the south road, the "
                         "wagon camp and the station loners. Work "
                         "pays cash, no questions either way.",
              "text_ru": "Синдикат. Мы следим за южной дорогой, "
                         "лагерем у вагонов и одиночками на станции. "
                         "Работа оплачивается наличными, без вопросов.",
              "give_info": ["prom_merc_intro_done"], "next": ["2"]},
             {"id": "2", "text_en": "Any contracts?",
              "text_ru": "Есть контракты?", "next": ["3"]},
             {"id": "3",
              "text_en": "Recon and defence, ask me. Trader and "
                         "medic have their own lists.",
              "text_ru": "Разведка и оборона, спрашивай меня. У "
                         "торговца и медика свои списки."}]}],
    "prom_merc_medic": [
        {"id": "prom_merc_medic_intro",
         "phrases": [
             {"id": "0", "text_en": "You patch mercs up?",
              "text_ru": "Ты латаешь наёмников?", "next": ["1"]},
             {"id": "1",
              "text_en": "Suture. Bring mutant parts and I keep "
                         "the squad breathing. Simple economy.",
              "text_ru": "Шов. Приноси части мутантов, и отряд "
                         "продолжает дышать. Простая экономика."}]}],
}


def _dist(a, b) -> float:
    return math.dist([float(x) for x in a], [float(x) for x in b])


def all_own_ids() -> set:
    ids = {p["name"] for p in PLACEMENTS}
    ids |= {p["story_id"] for p in PLACEMENTS}
    ids |= set(NPC_SECTIONS)
    ids |= {q["id"] for q in QUESTS}
    ids |= {d["id"] for ds in DIALOGS.values() for d in ds}
    ids |= {"prom_merc_intro_done"}
    ids |= set(EXTRA_STRINGS)
    return ids


def collision_check(external_ids: Iterable[str]) -> Dict[str, Any]:
    """Own ids must not intersect external (New Levels/station) ids,
    and every own id must carry the prom_merc namespace."""
    external = {str(x) for x in external_ids}
    own = all_own_ids()
    collisions = sorted(own & external)
    bad_namespace = sorted(
        i for i in own
        if not (i.startswith("prom_merc_") or i.startswith("st_prom_merc_")))
    touched_redemption = sorted(
        (set(ECOSYSTEM_SIMULATION) | set(ECOSYSTEM_PROPS))
        & REDEMPTION_SMARTS)
    return {"ok": not collisions and not bad_namespace
            and not touched_redemption,
            "collisions": collisions, "bad_namespace": bad_namespace,
            "redemption_smarts_touched": touched_redemption,
            "own_id_count": len(own)}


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
    """Normalise a parse_all_spawn-style dict for analyse_site/validate_definition.

    Returns a dict with ``entities`` (string name + finite 3-vector position),
    ``vertices`` (int game_vertex_id, any level), ``patrols`` (dicts),
    ``warnings`` and the raw vertex count.  Malformed *entries* are dropped
    and reported; a structurally unusable container raises ValueError so the
    caller can turn it into a clean validation rejection instead of a crash.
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


def analyse_site(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Summarise the prom_12 merc base from a parse_all_spawn result.

    Pure function over parser output; raises ValueError with an honest
    message when prom_12 is absent or the graph carries no usable vertex,
    and never leaks KeyError/TypeError on malformed entries (they are
    dropped and reported in ``warnings``).
    """
    idx = _site_index(parsed)
    if (idx["dropped_entities"] or idx["dropped_vertices"]
            or idx["dropped_patrols"]):
        # A malformed entity/vertex/patrol means the site cannot be
        # trusted: refuse to produce a summary rather than silently
        # ignoring it.
        raise ValueError(
            "parsed data contains malformed entries "
            f"({idx['dropped_entities']} entity/entities, "
            f"{idx['dropped_vertices']} vertex/vertices, "
            f"{idx['dropped_patrols']} patrol entries); "
            "refusing to analyse the site")
    entities = [e for e in idx["entities"] if e.get("level") == LEVEL]
    smart = next((e for e in entities
                  if e.get("section") == "smart_terrain"
                  and e.get("name") == SMART_TERRAIN), None)
    if smart is None:
        raise ValueError(f"smart terrain {SMART_TERRAIN!r} not found")
    center = [float(x) for x in smart["position"]]
    hazards = [e for e in entities
               if str(e.get("section", "")).startswith("zone_")
               or e.get("section") == "anomal_zone"]
    patrols = [p["name"] for p in idx["patrols"]
               if str(p.get("name", "")).startswith(SMART_TERRAIN + "_")]
    vertices = [v for v in idx["vertices"] if v.get("level") == LEVEL]
    if idx["raw_vertices"] > 0 and not vertices:
        raise ValueError(
            f"parsed graph has {idx['raw_vertices']} vertex entries but "
            "none for this level has an integer game_vertex_id")
    placement_hazards = []
    for p in PLACEMENTS:
        if hazards:
            hz = min(hazards, key=lambda e: _dist(e["position"], p["pos"]))
            placement_hazards.append({
                "placement": p["name"], "nearest_hazard": hz["section"],
                "distance_m": round(_dist(hz["position"], p["pos"]), 1)})
    return {"level": LEVEL, "smart_terrain": SMART_TERRAIN,
            "center": [round(v, 1) for v in center],
            "distance_to_station_m": round(_dist(center, STATION_CENTER), 1),
            "patrols": sorted(patrols),
            "gvid_range": ([min(v["game_vertex_id"] for v in vertices),
                            max(v["game_vertex_id"] for v in vertices)]
                           if vertices else None),
            "placement_hazards": placement_hazards,
            "warnings": idx["warnings"]}


def validate_definition(parsed: Optional[Dict[str, Any]] = None
                        ) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    names = [p["name"] for p in PLACEMENTS]
    if len(set(names)) != len(names):
        errors.append("duplicate placement names")
    for p in PLACEMENTS:
        if _dist(p["pos"], BASE_CENTER) > BASE_RADIUS:
            errors.append(f"{p['name']} outside base radius")
        if not (isinstance(p["lvid"], int) and p["lvid"] > 0):
            errors.append(f"{p['name']} has no valid LVID")
        if not (isinstance(p["gvid"], int) and p["gvid"] > 0):
            errors.append(f"{p['name']} has no valid GVID")
        if p["category"] == "npc" and p["section"] not in NPC_SECTIONS:
            errors.append(f"NPC {p['name']} has no section definition")
    for q in QUESTS:
        if not q["id"].startswith(q["giver"] + "_task_"):
            errors.append(f"quest {q['id']} breaks <giver>_task_<n>")
        if not q.get("repeat_timeout"):
            errors.append(f"quest {q['id']} has no repeat_timeout")
    roles = {p["role"] for p in PLACEMENTS}
    for role in ("commander", "medic", "trader", "guard", "patrol"):
        if role not in roles:
            errors.append(f"missing role {role}")
    check = collision_check([])
    if not check["ok"]:
        errors.append(f"namespace/redemption collision: {check}")
    if parsed is not None:
        try:
            analysis = analyse_site(parsed)
        except ValueError as exc:
            errors.append(str(exc))
            analysis = None
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            # Defence in depth: analyse_site normalises input, but a
            # validator must never crash on malformed parsed data --
            # report it as a rejection instead.
            errors.append(
                f"malformed parsed data ({type(exc).__name__}: {exc})")
            analysis = None
        if analysis:
            lo, hi = analysis["gvid_range"] or (None, None)
            range_ok = (isinstance(lo, int) and not isinstance(lo, bool)
                        and isinstance(hi, int) and not isinstance(hi, bool))
            for p in PLACEMENTS:
                if lo is not None and not (range_ok and lo <= p["gvid"] <= hi):
                    errors.append(f"{p['name']} GVID outside graph range")
            for hz in analysis["placement_hazards"]:
                if hz["distance_m"] < MIN_HAZARD_DISTANCE:
                    errors.append(f"{hz['placement']} too close to hazard")
            if analysis["distance_to_station_m"] < 250:
                errors.append("merc base too close to station base")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "placements": len(PLACEMENTS),
            "npcs": sum(1 for p in PLACEMENTS if p["category"] == "npc"),
            "quests": len(QUESTS)}


def quest_dialog_graph() -> Dict[str, Any]:
    nodes, edges = [], []

    def node(nid, **kw):
        nodes.append({"id": nid, **kw})

    def edge(a, b):
        edges.append({"from": a, "to": b})

    node("phr_0")
    node("terminal")
    for q in QUESTS:
        node(q["id"], on_complete="%=reward_random_money(1:2)%")
        edge("phr_0", q["id"])
        edge(q["id"], "terminal")
    for dialogs in DIALOGS.values():
        for dlg in dialogs:
            for ph in dlg["phrases"]:
                node(f"{dlg['id']}:{ph['id']}")
            for ph in dlg["phrases"]:
                for nxt in ph.get("next", []):
                    edge(f"{dlg['id']}:{ph['id']}", f"{dlg['id']}:{nxt}")
                if not ph.get("next"):
                    edge(f"{dlg['id']}:{ph['id']}", "terminal")
            edge("phr_0", f"{dlg['id']}:0")
    return {"id": PROJECT_ID, "nodes": nodes, "edges": edges}


def validate_quests_and_dialogs() -> Dict[str, Any]:
    import v010_core_service
    return v010_core_service.validate_quest_or_dialog_graph(
        quest_dialog_graph())


def _render_task_ltx() -> str:
    lines = ["; Promzone mercenary base tasks (prom_merc namespace)",
             "; Generated by Anomaly Studio promzone_merc_service.", ""]
    for q in QUESTS:
        lines += [f"[{q['id']}]", f"icon = {q['icon']}",
                  f"storyline = {str(q['storyline']).lower()}",
                  f"prior = {q['prior']}",
                  f"repeat_timeout = {q['repeat_timeout']}",
                  f"title = {q['id']}_name", f"descr = {q['id']}_text"]
        lines += q["ltx"] + [""]
    return "\n".join(lines)


def _quest_strings() -> Dict[str, Dict[str, str]]:
    out = copy.deepcopy(EXTRA_STRINGS)
    for q in QUESTS:
        out[f"{q['id']}_name"] = {"eng": q["title_en"], "rus": q["title_ru"]}
        out[f"{q['id']}_text"] = {"eng": q["descr_en"], "rus": q["descr_ru"]}
    return out


def _render_string_table(strings, lang: str) -> str:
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
        f"; {section} routine at Promzone gas station (beh scheme)",
        "[beh@general]", "behavior_state = beh_move",
        "target = waypoint", "walk_dist = 10", "jog_dist = 500",
        "walk_anim = patrol", "jog_anim = assault",
        "gather_items_enabled = false", "help_wounded_enabled = true",
        "corpse_detection_enabled = false", "meet = meet@general",
        "wounded = nil", f"use_camp = {use_camp}", "path_end = loop",
        "turn_on_campfire = false", "post_combat_time = 0, 0", "",
        "[meet@general]", "close_anim = wait", "close_victim = nil",
        "far_anim = nil", "far_victim = nil", "close_distance = 0",
        "far_distance = 0",
        "use = {=actor_enemy} false, {=dist_to_actor_le(3)} true, false",
        "snd_on_use = {!dist_to_actor_le(3)} nil",
        "meet_on_talking = false", f"trade_enable = {trade}", "",
        "[logic]",
        f"suitable = {{=check_npc_name({section})}} true",
        f"active = beh@{section}", "prior = 59", "",
        f"[beh@{section}]:beh@general"]
    for idx, (wait_ms, anim, pos, look) in enumerate(spec["beh"], 1):
        lines.append(
            f"pt{idx} = {wait_ms}, {anim} | pos: "
            f"{pos[0]}, {pos[1]}, {pos[2]} look: "
            f"{look[0]}, {look[1]}, {look[2]}")
    lines.append("")
    return "\n".join(lines)


def _render_mod_system_ltx() -> str:
    lines = ["; Promzone mercenary base (prom_merc namespace)",
             "; Additive DLTX registration, New Levels pattern.",
             "![dialogs]", ">files = dialogs_prom_merc", "",
             "![profiles]", ">files = npc_profile_prom_merc",
             ">specific_characters_files = character_desc_prom_merc", ""]
    for section, spec in NPC_SECTIONS.items():
        lines.append(f"[{section}]:{spec['parent']}")
        lines.append(f'$spawn = "respawn\\\\{section}"')
        lines.append(f"story_id = {section}")
        if spec.get("profile"):
            lines.append(f"character_profile = {spec['profile']}")
        lines.append(f"spec_rank = {spec['spec_rank']}")
        lines.append("community = killer")
        lines.append("custom_data = "
                     f"scripts\\\\promzona\\\\{section}_logic.ltx")
        lines.append("")
    return "\n".join(lines)


_PROFILES = {
    "prom_merc_commander": ("st_prom_merc_commander",
                            "actors\\\\stalker_merc\\\\stalker_merc_4",
                            8000, 80000,
                            ["prom_merc_commander_intro",
                             "dm_ordered_task_dialog",
                             "dm_ordered_task_completed_dialog",
                             "dm_ordered_task_cancel_dialog",
                             "actor_break_dialog"]),
    "prom_merc_medic": ("st_prom_merc_medic",
                        "actors\\\\stalker_merc\\\\stalker_merc_medic_2",
                        5000, 50000,
                        ["prom_merc_medic_intro",
                         "dm_ordered_task_dialog",
                         "dm_ordered_task_completed_dialog",
                         "dm_ordered_task_cancel_dialog",
                         "actor_break_dialog"]),
    "prom_merc_trader": ("st_prom_merc_trader",
                         "actors\\\\stalker_merc\\\\stalker_merc_2",
                         6000, 120000,
                         ["dm_init_trader", "dm_ordered_task_dialog",
                          "dm_ordered_task_completed_dialog",
                          "dm_ordered_task_cancel_dialog", "buy_route",
                          "actor_break_dialog"]),
}


def _render_character_desc() -> str:
    lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
             "<specific_character_table>"]
    for cid, (name_id, visual, rank, money, dialogs) in _PROFILES.items():
        lines += [
            f'    <specific_character id="{cid}" team_default="1">',
            f"        <name>{name_id}</name>",
            "        <icon>ui_inGame2_stalker_neutral_2</icon>",
            '        <map_icon x="1" y="0"></map_icon>',
            "        <bio>Syndicate mercenary of the Promzone gas "
            "station base.</bio>",
            f"        <class>{cid}</class>",
            "        <community>killer</community>",
            "        <terrain_sect>stalker_terrain</terrain_sect>",
            "        <snd_config>characters_voice\\\\human\\\\"
            "stalker_1\\\\</snd_config>",
            f"        <rank>{rank}</rank>",
            f'        <money min="{money}" max="{money}" infinitive="1"/>',
            "        <reputation>500</reputation>",
            f"        <visual>{visual}</visual>",
            "        <supplies>",
            "        [spawn] \\n",
            "        wpn_fort \\n",
            "        ammo_9x18_fmj = 1 \\n",
            '#include "gameplay\\\\supplies\\\\character_items.xml"',
            '#include "gameplay\\\\supplies\\\\character_food.xml"',
            '#include "gameplay\\\\supplies\\\\character_drugs.xml"',
            "        </supplies>",
            '#include "gameplay\\\\character_criticals.xml"']
        for dlg in dialogs:
            lines.append(f"        <actor_dialog>{dlg}</actor_dialog>")
        lines.append("    </specific_character>")
    lines.append("</specific_character_table>")
    return "\n".join(lines) + "\n"


def _render_npc_profile() -> str:
    lines = ["<?xml version='1.0' encoding=\"UTF-8\"?>", "<xml>"]
    for cid in _PROFILES:
        lines += [f'    <character id="{cid}">',
                  f"        <class>{cid}</class>",
                  f"        <specific_character>{cid}"
                  f"</specific_character>",
                  "    </character>"]
    lines.append("</xml>")
    return "\n".join(lines) + "\n"


# Sections already present in simulation.ltx once New Levels'
# mod_simulation_newlevels.ltx is merged (verified against
# New Levels 0.53).  DLTX requires ![section] to modify one of
# these; a plain duplicate aborts the engine ("Duplicate section
# ... wasn't marked as override").  Sections not listed here are
# new and must stay plain -- prom_11..prom_14 have props entries
# but no simulation.ltx entry yet.
EXISTING_SIMULATION_SECTIONS = frozenset({
    "prom_9", "grim_2",
    "posug_1", "posug_2", "posug_10", "posug_13", "posug_14",
    "posug_16", "posug_17", "posug_22", "posug_23", "posug_28",
    "posug_32", "posug_35", "posug_36", "posug_37",
    "collaider_1", "collaider_2", "collaider_3", "collaider_5",
    "collaider_6",
})


def _render_simulation_patch() -> str:
    lines = ["; Living Promzone ecosystem (Garbage density).",
             "; Additive simulation squads; Redemption smarts "
             "(prom_1/5/6/7/8/10/15) untouched.",
             "; prom_11..prom_14 are new simulation.ltx sections, "
             "so plain;",
             "; existing sections would need the DLTX ![section] "
             "override form.", ""]
    for smart, entries in ECOSYSTEM_SIMULATION.items():
        prefix = "!" if smart in EXISTING_SIMULATION_SECTIONS else ""
        lines.append(f"{prefix}[{smart}]")
        lines += entries + [""]
    return "\n".join(lines)


def _render_props_patch() -> str:
    lines = ["; Roaming availability: mercs may move between bases.",
             "; DLTX modify pattern; New Levels props stay intact.", ""]
    for smart, entries in ECOSYSTEM_PROPS.items():
        lines.append(f"![{smart}]")
        lines += entries + [""]
    return "\n".join(lines)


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


def validate_against_config_index(external_known=None,
                                  external_complete_kinds=None):
    """Mirror of the station-base reference gate for prom_merc ids."""
    import config_index_service
    import v010_core_service
    own = config_index_service.build_index_from_texts(_own_config_texts())
    if external_known is None:
        import spawn_data_service
        combined = spawn_data_service.combined_reference_registry()
        external_known = combined["known_refs"]
        external_complete_kinds = combined["refs_complete_kinds"]
    complete = {str(k) for k in (external_complete_kinds or [])}
    own_known = own["known_refs"]
    by_kind = {k: set(v) for k, v in external_known.items()}
    references, errors, warnings, warned = [], [], [], set()

    def check(ref, kind, source, own_expected):
        if not ref or any(r["ref"] == ref and r["kind"] == kind
                          and r["source"] == source for r in references):
            return
        in_own = ref in own_known.get(kind, []) or (
            kind in ("npc", "target") and ref in own_known.get("section", []))
        in_ext = v010_core_service._ref_resolved(ref, kind, set(), by_kind)
        resolved = "own" if in_own else "external" if in_ext else "unresolved"
        references.append({"ref": ref, "kind": kind, "source": source,
                           "own_expected": own_expected,
                           "resolved_in": resolved,
                           "kind_complete": kind in complete})
        if resolved == "unresolved" and (ref, kind) not in warned:
            warned.add((ref, kind))
            msg = f"{source}: {kind} '{ref}' not found"
            if own_expected or kind in complete:
                errors.append(msg)
            else:
                warnings.append(msg + " (kind not proven complete)")

    for place in PLACEMENTS:
        check(place["section"],
              "npc" if place["category"] == "npc" else "section",
              f"placement {place['name']}",
              place["section"] in NPC_SECTIONS)
    for section, spec in NPC_SECTIONS.items():
        check(spec["parent"], "npc", f"npc {section} parent", False)
        if spec.get("profile"):
            check(spec["profile"], "profile", f"npc {section} profile", True)
    for quest in QUESTS:
        check(quest["giver"], "npc", f"quest {quest['id']} giver", True)
        check(quest["id"], "task", f"quest {quest['id']}", True)
        for suffix in ("_name", "_text"):
            check(quest["id"] + suffix, "string",
                  f"quest {quest['id']} title/descr", True)
        node = {"id": quest["id"]}
        for line in quest["ltx"]:
            if "=" in line:
                k, v = line.split("=", 1)
                node[k.strip()] = v.strip()
        for field in ("job_descr", "fetch_descr", "task_complete_descr"):
            if node.get(field):
                check(node[field], "string",
                      f"quest {quest['id']} {field}", True)
        for ref in v010_core_service.extract_quest_references(node):
            if ref["ref"] == quest["id"]:
                continue
            check(ref["ref"], ref["kind"],
                  f"quest {quest['id']} {ref['field']}",
                  ref["ref"].startswith("prom_merc_"))
    for npc, dialogs in DIALOGS.items():
        for dlg in dialogs:
            check(dlg["id"], "dialog", f"dialogs of {npc}", True)
    for ref in own["dialog_refs"]:
        check(ref, "dialog", "character_desc actor_dialog",
              ref.startswith("prom_merc_"))
    for smart, entries in ECOSYSTEM_SIMULATION.items():
        check(smart, "smart_terrain", "ecosystem simulation", False)
        for entry in entries:
            check(entry.split("=")[0].strip(), "squad",
                  "ecosystem simulation", False)
    check("stalker_terrain", "section", "character_desc terrain", False)
    for item in ("wpn_fort", "ammo_9x18_fmj"):
        check(item, "item", "character_desc supplies", False)
    for sid in EXTRA_STRINGS:
        check(sid, "string", "extra strings", True)
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "references": references, "reference_count": len(references),
            "resolved_own": sum(1 for r in references
                                if r["resolved_in"] == "own"),
            "resolved_external": sum(1 for r in references
                                     if r["resolved_in"] == "external"),
            "unresolved": [r for r in references
                           if r["resolved_in"] == "unresolved"],
            "own_counts": own["counts"],
            "external_complete_kinds": sorted(complete)}


def apply_to_studio_project(switch_back: bool = True) -> Dict[str, Any]:
    import project_service
    import settings_service
    import v010_core_service
    previous = settings_service.load_settings().get("active_project") \
        or "default"
    created = False
    if not project_service._project_exists(PROJECT_ID):
        res = project_service.create_project({
            "project_id": PROJECT_ID,
            "title": "Promzone Mercenary Gas Station Base",
            "version": "0.1.0",
            "description": "Merc base at prom_12 gas station + living "
                           "Promzone ecosystem (Garbage density).",
            "switch_to": False})
        if res.get("ok") is False:
            return {"ok": False, "code": res.get("code"),
                    "error": res.get("error")}
        created = True
    project_service.save_manifest(PROJECT_ID, {
        "entry_level": LEVEL, "entry_campaign": "tm_prom_merc.ltx",
        "entry_dialog": "prom_merc_commander_intro",
        "archive_name": "zzz_prom_merc_base.db0"})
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
                "op": "place", "level": LEVEL, "name": p["name"],
                "section": p["section"], "mesh": p["mesh"],
                "category": p["category"], "x": p["pos"][0],
                "y": p["pos"][1], "z": p["pos"][2], "rot_y": p["rot_y"],
                "scale": 1.0, "lvid": p["lvid"], "gvid": p["gvid"],
                "story_id": p["story_id"]})
            if res.get("ok") is False:
                return {"ok": False,
                        "error": f"placement {p['name']} failed: {res}"}
            placed.append(res["object"]["name"])
        save = project_service.save_project_and_snapshot({
            "project_id": PROJECT_ID, "create_snapshot": True,
            "snapshot_label": "prom_merc_base"})
        lua = project_service.generate_lua_spawn_script(
            PROJECT_ID, write_to_disk=True)
    finally:
        if switch_back and previous != PROJECT_ID:
            project_service.switch_project({"project_id": previous})
    return {"ok": bool(lua.get("ok")), "project_id": PROJECT_ID,
            "created": created, "placed": placed,
            "placed_count": len(placed),
            "lua_entity_count": lua.get("entity_count"),
            "lua_code": lua.get("lua_code", ""),
            "lua_warnings": lua.get("warnings", []),
            "snapshot": save.get("snapshot_created"),
            "restored_project": previous if switch_back else None}


def export_base(output_dir, spawn_lua_code: str,
                parsed: Optional[Dict[str, Any]] = None,
                external_ids: Optional[Iterable[str]] = None
                ) -> Dict[str, Any]:
    definition = validate_definition(parsed)
    config_refs = validate_against_config_index()
    graph = validate_quests_and_dialogs()
    smart = build_smart_terrain_design()
    collision = collision_check(external_ids or [])
    gate_errors = list(definition["errors"]) + list(config_refs["errors"])
    if not collision["ok"]:
        gate_errors.append(f"collision check failed: {collision}")
    if not graph.get("ok"):
        gate_errors.append(
            f"quest/dialog graph failed: {graph.get('issues')}")
    if not smart.get("ok"):
        gate_errors.append(f"smart-terrain design failed: {smart}")
    files = {}
    if not gate_errors:
        try:
            files = build_files(spawn_lua_code)
        except ValueError as exc:
            gate_errors.append(str(exc))
    target = validate_write_target(
        output_dir, purpose="promzone merc base export output_dir")
    written, reference = [], None
    if not gate_errors:
        for rel, text in sorted(files.items()):
            dest = safe_join(target, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dest, text.encode("cp1251", "replace"))
            written.append(rel)
        import export_bundle
        reference = export_bundle.reference_validation(
            target / "gamedata", level=LEVEL)
        gate_errors.extend(e["message_en"] for e in reference["errors"])
    warnings = list(definition["warnings"]) + list(config_refs["warnings"])
    if reference:
        warnings.extend(w["message_en"] for w in reference["warnings"])
    return {"ok": not gate_errors, "output_dir": str(target),
            "written_files": written, "gate_errors": gate_errors,
            "warnings": warnings, "definition": definition,
            "collision": collision,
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
                 "external_complete_kinds")}}


def write_mo2_zip(export_dir, zip_path, version: str = "0.1.0"):
    import promzone_base_service as station
    return station.write_mo2_zip(
        export_dir, zip_path, version=version,
        comments="Promzone mercenary gas station base (prom_12) + "
                 "living ecosystem built with Anomaly Studio; "
                 "see docs/promzone-merc-base.md")
