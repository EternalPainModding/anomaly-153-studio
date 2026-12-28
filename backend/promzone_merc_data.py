#!/usr/bin/env python3
"""Static data for the Promzone mercenary base (prom_12) build.

All constants, placements, NPC sections, waypoint chains, quests, dialogs,
string overrides and the ecosystem simulation/props tables live here so the
generation and validation logic can stay in focused modules.  The ``rus``
fields are game data and are kept verbatim.
"""

from __future__ import annotations

from typing import Any, Dict, List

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
