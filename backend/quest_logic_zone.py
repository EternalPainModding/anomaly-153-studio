"""Zone director campaign storage and LTX compilation."""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_scope  # noqa: E402
from atomic_io import atomic_write_bytes, atomic_write_text
from path_security import safe_join, sanitize_component, sanitize_ltx_value

logger = logging.getLogger(__name__)


def _service():
    """Resolve the live service module for shared paths and the quest store."""
    import quest_logic_service
    return quest_logic_service


def get_zone_director_campaign(level_name: str) -> dict:
    """Returns all Zone 3D Director (3D-Missions- & Wegpunkt-Editor) objects (Waypoints, Triggers, Task Modules, Sync Links) for a level."""
    zd_file = _service().INDEX_DIR / "zone_director_campaigns.json"
    try:
        data = json.loads(zd_file.read_text(encoding="utf-8")) if zd_file.is_file() else {}
    except Exception:
        logger.warning("Zone campaigns %s unreadable", zd_file, exc_info=True)
        data = {}
    if not isinstance(data, dict):
        data = {}
    lvl_data = data.get(level_name)
    if not isinstance(lvl_data, dict) or not project_scope.belongs_to(
            lvl_data, project_scope.active_project_id()):
        # Another project's campaign for this level is not ours to show.
        return {
            "level": level_name,
            "mission_name": f"Operation_{level_name}",
            "entities": [],
            "links": [],
        }
    return lvl_data


def _zone_safe_id(raw, fallback: str) -> str:
    """Reduce a zone-director id/level to an LTX-safe identifier.

    Entity ids and the level name end up in section headers
    ([zd_task_<level>_<id>], [logic@zone_<id>]) and condlist function
    arguments (%=give_task(...)%): anything outside [A-Za-z0-9_.-]
    (newlines, brackets, '%', '=') would inject LTX structure.
    """
    cleaned = re.sub(r"[^A-Za-z0-9_.\-]+", "_", str(raw or "")).strip("._-")
    return cleaned or fallback


def compile_zone_director_to_anomaly_files(lvl_data: dict) -> dict:
    """
    Compiles Zone 3D Director (3D-Missions- & Wegpunkt-Editor) Waypoints, Trigger Zones, Task Modules, and Sync Links
    into 100% compatible S.T.A.L.K.E.R. Anomaly 1.5.3 LTX configs:
    1) gamedata/configs/misc/task/tm_zone_director_<level>.ltx (Task Manager tasks)
    2) gamedata/configs/scripts/<level>/zone_mission_logic.ltx (sr_idle trigger zones & walker/patrol paths)
    3) Waypoint patrol section blocks ([walker@zone_...], path_walk, path_look)
    """
    lvl = _zone_safe_id(lvl_data.get("level", "l01_escape"), "l01_escape")
    entities = lvl_data.get("entities", [])
    links = lvl_data.get("links", [])
    ent_map = {e["id"]: e for e in entities if "id" in e}

    tm_lines = [
        f"; =========================================================================",
        f"; ZONE 3D DIRECTOR CAMPAIGN TASKS FOR LEVEL: {lvl}",
        f"; Auto-compiled by Anomaly 1.5.3 Studio (100% Vanilla 1.5.3 Compatible)",
        f"; =========================================================================\n",
    ]
    logic_lines = [
        f"; =========================================================================",
        f"; ZONE 3D DIRECTOR TRIGGER ZONES & WAYPOINT LOGIC FOR LEVEL: {lvl}",
        f"; =========================================================================\n",
    ]
    strings_en = {}
    strings_ru = {}

    for e in entities:
        etype = e.get("type", "waypoint")
        eid = _zone_safe_id(e.get("id", "zd_obj_1"), "zd_obj_1")
        # name only appears in LTX comments: collapse newlines.
        name = sanitize_ltx_value(e.get("name", eid))
        pos = e.get("pos", [0.0, 0.0, 0.0])
        lvid = e.get("lvid", 1)
        gvid = e.get("gvid", 1)
        radius = float(e.get("radius", 8.0))

        # Find linked targets from this entity
        linked_targets = [ent_map[lk["to"]] for lk in links if lk.get("from") == eid and lk.get("to") in ent_map]

        if etype == "task":
            t_id = f"zd_task_{lvl}_{eid}"
            title_k = f"st_{t_id}_title"
            descr_k = f"st_{t_id}_descr"
            strings_en[title_k] = e.get("title_en") or name
            strings_en[descr_k] = e.get("descr_en") or f"Complete mission objective at ({pos[0]:.1f}, {pos[1]:.1f}, {pos[2]:.1f})."
            strings_ru[title_k] = e.get("title_ru") or strings_en[title_k]
            strings_ru[descr_k] = e.get("descr_ru") or strings_en[descr_k]

            next_tasks = [f"%=give_task(zd_task_{lvl}_{_zone_safe_id(t['id'], 'zd_obj_1')})%" for t in linked_targets if t.get("type") == "task"]
            reward = e.get("on_complete") or "%=inc_faction_goodwill_to_actor(stalker:50) =reward_random_money(2500:5000)%"
            on_comp = " ".join([reward] + next_tasks).strip()

            tm_lines.append(f"[{t_id}]")
            tm_lines.append(f"icon = {sanitize_ltx_value(e.get('icon', 'ui_inGame2_Put_v_pripyat'))}")
            tm_lines.append(f"storyline = {str(bool(e.get('storyline', True))).lower()}")
            tm_lines.append(f"prior = {int(e.get('prior', 50))}")
            tm_lines.append(f"title = {title_k}")
            tm_lines.append(f"descr = {descr_k}")
            tm_lines.append(f"target_functor = {sanitize_ltx_value(e.get('target_functor', 'general_fetch_task'))}")
            if e.get("condlist"):
                tm_lines.append(f"condlist_0 = {sanitize_ltx_value(e['condlist'])}")
            tm_lines.append(f"on_complete = {sanitize_ltx_value(on_comp)}\n")

        elif etype == "trigger":
            # Compile to Anomaly sr_idle space_restrictor logic
            trig_tasks = [f"%=give_task(zd_task_{lvl}_{_zone_safe_id(t['id'], 'zd_obj_1')})%" for t in linked_targets if t.get("type") == "task"]
            info_out = sanitize_ltx_value(e.get("infoportion") or f"+zd_trig_{lvl}_{eid}")
            action_str = (" " + " ".join(trig_tasks)) if trig_tasks else ""
            logic_lines.append(f"; --- Trigger Zone: {name} at ({pos[0]:.2f}, {pos[1]:.2f}, {pos[2]:.2f}) radius={radius:.1f}m (LVID={lvid}, GVID={gvid}) ---")
            logic_lines.append(f"[logic@zone_{eid}]")
            logic_lines.append(f"active = sr_idle@zone_{eid}\n")
            logic_lines.append(f"[sr_idle@zone_{eid}]")
            # trigger_cond becomes an LTX *key*: only a plain
            # identifier may pass, everything else falls back.
            cond = str(e.get("trigger_cond", "on_actor_inside") or "")
            if not re.fullmatch(r"[A-Za-z0-9_]+", cond):
                logger.warning(
                    "Invalid zone trigger_cond %r, using on_actor_inside", cond
                )
                cond = "on_actor_inside"
            cond_body = f"{{=actor_alive}} {info_out}"
            if action_str.strip():
                cond_body = f"{cond_body}{action_str}"
            logic_lines.append(f"{cond} = {cond_body}\n")

        elif etype == "waypoint":
            walk_sec = f"zone_{lvl}_{eid}_walk"
            logic_lines.append(f"; --- 3D Waypoint: {name} ({sanitize_ltx_value(e.get('wp_behavior', 'MOVE'))}) at ({pos[0]:.2f}, {pos[1]:.2f}, {pos[2]:.2f}) LVID={lvid} GVID={gvid} ---")
            logic_lines.append(f"[{walk_sec}]")
            px, py, pz = (float(pos[0]), float(pos[1]), float(pos[2]))
            logic_lines.append(f"pt0 = {px:.3f},{py:.3f},{pz:.3f}")
            next_wps = [t for t in linked_targets if t.get("type") == "waypoint"]
            for wi, wp in enumerate(next_wps[:8], start=1):
                wpos = wp.get("pos", [px, py, pz])
                logic_lines.append(
                    f"pt{wi} = {float(wpos[0]):.3f},{float(wpos[1]):.3f},{float(wpos[2]):.3f}")
            logic_lines.append(f"[walker@zone_{eid}]")
            logic_lines.append(f"path_walk = {walk_sec}")
            logic_lines.append(f"def_state_moving = {sanitize_ltx_value(e.get('move_state', 'patrol'))}\n")

    return {
        "tm_ltx": "\n".join(tm_lines),
        "logic_ltx": "\n".join(logic_lines),
        "strings_en": strings_en,
        "strings_ru": strings_ru,
    }


def save_zone_director_campaign_locked(payload: dict) -> dict:
    svc = _service()
    lvl = sanitize_component(str(payload.get("level", "l01_escape")).strip(), fallback="l01_escape")
    zd_file = svc.INDEX_DIR / "zone_director_campaigns.json"
    try:
        all_data = json.loads(zd_file.read_text(encoding="utf-8")) if zd_file.is_file() else {}
    except Exception:
        logger.warning("Zone campaigns %s unreadable, starting fresh "
                       "(backup kept)", zd_file, exc_info=True)
        all_data = {}
    if not isinstance(all_data, dict):
        all_data = {}
    active_project = project_scope.active_project_id()
    if any(isinstance(v, dict) and project_scope.entry_project(v) is None
           for v in all_data.values()):
        project_scope.backup_before_migration(zd_file)
        project_scope.migrate_legacy_entries(all_data.values(), active_project)
    stored_payload = dict(payload)
    stored_payload[project_scope.PROJECT_TAG] = active_project
    all_data[lvl] = stored_payload
    atomic_write_text(zd_file, json.dumps(all_data, indent=2, ensure_ascii=False), backup=True)

    compiled = compile_zone_director_to_anomaly_files(payload)

    # Save compiled task LTX + strings via the canonical overrides
    # store (quests_custom_overrides.json + st_anomaly_studio_custom.xml)
    svc.save_quest_and_text({
        "quest_id": f"zone_director_campaign_{lvl}",
        "compiled_ltx": compiled["tm_ltx"],
        "strings_en": compiled["strings_en"],
        "strings_ru": compiled["strings_ru"],
    })

    # Also write logic script file for the level so build_moddb_addon_zip can include it
    zd_scripts_dir = safe_join(svc.INDEX_DIR, "zone_director_scripts", lvl)
    zd_scripts_dir.mkdir(parents=True, exist_ok=True)
    logic_path = zd_scripts_dir / "zone_mission_logic.ltx"
    atomic_write_bytes(logic_path, compiled["logic_ltx"].encode("cp1251", "replace"))

    return {
        "ok": True,
        "level": lvl,
        "entities_count": len(payload.get("entities", [])),
        "links_count": len(payload.get("links", [])),
        "tm_ltx": compiled["tm_ltx"],
        "logic_ltx": compiled["logic_ltx"],
    }
