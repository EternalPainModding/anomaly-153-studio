"""Campaign / task-manager parsing for the quest graph (R1 split).

Extracted from quest_logic_service.py: the tm_*.ltx scanner, the
campaign/task objects and the parsed-campaign cache.  The facade owns the
patchable config path and caches, resolved through ``_facade()`` at call
time so tests and route code that patch ``quest_logic_service.*`` keep
working.  ``parse_all_tm_tasks`` (with the lock) stays on the facade.
"""
from __future__ import annotations

import logging
import re

from parser_caps import glob_capped, read_text_capped  # noqa: E402

logger = logging.getLogger("quest_logic_service")


def _facade():
    """Return the quest_logic_service facade (patchable caches/paths)."""
    import quest_logic_service
    return quest_logic_service


def _parse_all_tm_tasks_locked():
    svc = _facade()
    if svc.TASKS_CACHE is not None:
        return svc.TASKS_CACHE
    en_st = svc.load_string_tables("eng")
    ru_st = svc.load_string_tables("rus")
    task_dir = svc.CONFIGS / "misc" / "task"
    campaigns = {}
    all_tasks = {}

    campaign_labels = {
        "tm_lostzone_ll.ltx": "Main Story Act I: Living Legend (tm_lostzone_ll.ltx)",
        "tm_lostzone_ms.ltx": "Main Story Act II: Mortal Sin (tm_lostzone_ms.ltx)",
        "tm_lostzone_oa.ltx": "Main Story Act III: Operation Afterglow (tm_lostzone_oa.ltx)",
        "tm_lostzone_hb.ltx": "Main Story Act IV: Hollow Boundaries / UNISG (tm_lostzone_hb.ltx)",
        "tm_escape.ltx": "Cordon / Escape Quests (tm_escape.ltx)",
        "tm_garbage.ltx": "Garbage Quests (tm_garbage.ltx)",
        "tm_agroprom.ltx": "Agroprom Research Institute Quests (tm_agroprom.ltx)",
        "tm_agroprom_underground.ltx": "Agroprom Underground Quests (tm_agroprom_underground.ltx)",
        "tm_darkvalley.ltx": "Dark Valley Quests (tm_darkvalley.ltx)",
        "tm_darkscape.ltx": "Darkscape Quests (tm_darkscape.ltx)",
        "tm_bar.ltx": "Rostok / 100 Rads Bar Quests (tm_bar.ltx)",
        "tm_yantar.ltx": "Yantar & Sakharov Quests (tm_yantar.ltx)",
        "tm_military.ltx": "Army Warehouses Quests (tm_military.ltx)",
        "tm_deadcity.ltx": "Dead City / Mercenary Quests (tm_deadcity.ltx)",
        "tm_marsh.ltx": "Great Swamps / Clear Sky Quests (tm_marsh.ltx)",
        "tm_truck.ltx": "Truck Cemetery Quests (tm_truck.ltx)",
        "tm_radar.ltx": "Radar / Brain Scorcher Quests (tm_radar.ltx)",
        "tm_red_forest.ltx": "Red Forest & Forester Quests (tm_red_forest.ltx)",
        "tm_zaton.ltx": "Zaton Quests (tm_zaton.ltx)",
        "tm_jupiter.ltx": "Jupiter & Yanov Station Quests (tm_jupiter.ltx)",
        "tm_pripyat.ltx": "Pripyat Central Quests (tm_pripyat.ltx)",
        "tm_pripyat2.ltx": "Pripyat Outskirts Quests (tm_pripyat2.ltx)",
        "tm_sarcofag.ltx": "Chernobyl NPP Sarcophagus Quests (tm_sarcofag.ltx)",
        "tm_warlab.ltx": "Generators / Secret Warlab Quests (tm_warlab.ltx)",
        "tm_dynamic.ltx": "Dynamic A-Life & Repeatable Quests (tm_dynamic.ltx)",
        "tm_mlr.ltx": "MLR World Expansion & Faction Quests (tm_mlr.ltx)",
        "tm_rioc_common.ltx": "RIOC Common Faction & Trader Quests (tm_rioc_common.ltx)",
        "tm_warfare.ltx": "Warfare Mode Strategic Quests (tm_warfare.ltx)",
        "tm_anomaly_studio_custom.ltx": "Custom Anomaly Studio Quests (tm_anomaly_studio_custom.ltx)",
    }

    if not task_dir.is_dir():
        return {"campaigns": {}, "tasks": {}}

    for ltx_file in glob_capped(task_dir, "tm_*.ltx"):
        fname = ltx_file.name
        raw = read_text_capped(ltx_file)
        if raw is None:
            continue
        current_sec = None
        sec_data = {}
        file_tasks = []

        for line in raw.splitlines():
            s = line.split(";")[0].strip()
            if not s:
                continue
            if s.startswith("[") and "]" in s:
                if current_sec and sec_data:
                    file_tasks.append((current_sec, sec_data))
                current_sec = s[1:s.index("]")].strip()
                sec_data = {}
            elif "=" in s and current_sec:
                k, v = s.split("=", 1)
                sec_data[k.strip()] = v.strip()
        if current_sec and sec_data:
            file_tasks.append((current_sec, sec_data))

        parsed_list = []
        for sec, kv in file_tasks:
            title_id = kv.get("title", "")
            descr_id = kv.get("descr", "")
            # Clean conditional descr id like {=actor_has_item(...)} id1, id2
            clean_title_id = re.sub(r"\{[^}]+\}", "", title_id).split(",")[-1].strip()
            clean_descr_id = re.sub(r"\{[^}]+\}", "", descr_id).split(",")[-1].strip()

            title_en = en_st.get(clean_title_id, clean_title_id or sec)
            descr_en = en_st.get(clean_descr_id, clean_descr_id or "")
            title_ru = ru_st.get(clean_title_id, title_en)
            descr_ru = ru_st.get(clean_descr_id, descr_en)

            # Extract next task given via =give_task(...)
            next_tasks = re.findall(r"give_task\(([a-zA-Z0-9_]+)\)", kv.get("on_complete", ""))
            infos_given = re.findall(r"\+([a-zA-Z0-9_]+)", kv.get("on_complete", "") + " " + kv.get("on_init", ""))
            conds = [v for k, v in sorted(kv.items()) if k.startswith("condlist_")]

            t_obj = {
                "id": sec,
                "file": fname,
                "icon": kv.get("icon", "ui_inGame2_Mesta_evakuatsii"),
                "storyline": kv.get("storyline", "false").lower() == "true",
                "prior": kv.get("prior", "100"),
                "target": kv.get("target", ""),
                "title_id": clean_title_id,
                "descr_id": clean_descr_id,
                "title_en": title_en,
                "descr_en": descr_en,
                "title_ru": title_ru,
                "descr_ru": descr_ru,
                "on_init": kv.get("on_init", ""),
                "on_complete": kv.get("on_complete", ""),
                "on_fail": kv.get("on_fail", ""),
                "condlists": conds,
                "next_tasks": next_tasks,
                "infos_given": infos_given,
                "raw_kv": kv,
            }
            parsed_list.append(t_obj)
            all_tasks[sec] = t_obj

        campaigns[fname] = {
            "file": fname,
            "label": campaign_labels.get(fname) or f"{fname.replace('tm_', '').replace('.ltx', '').replace('_', ' ').title()} Quests ({fname})",
            "count": len(parsed_list),
            "tasks": parsed_list,
        }

    svc.TASKS_CACHE = {"campaigns": campaigns, "tasks": all_tasks}
    return svc.TASKS_CACHE


