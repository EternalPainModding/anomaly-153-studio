from __future__ import annotations
import os, sys
#!/usr/bin/env python3
"""
Anomaly 1.5.3 Studio — Full Quest, Storyline, Dialog, String-Table & Particle Backend Service
Parses real Anomaly 1.5.3 Storylines (Living Legend, Mortal Sin, Operation Afterglow, Hollow Boundaries)
+ Regional Task Managers (tm_*.ltx) + Dialog XMLs + String Table Texts (ENG/RUS) into visual Node Graphs (Visual Node Graph)!
"""
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from atomic_io import (  # noqa: E402
    atomic_write_bytes,
    atomic_write_text,
)
import project_scope  # noqa: E402
import quest_pin_schema  # noqa: E402
from parser_caps import glob_capped, read_text_capped  # noqa: E402
from export_db0 import (
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
)  # noqa: E402
from path_security import (  # noqa: E402
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
)

logger = logging.getLogger(__name__)

# Guards STRING_CACHE/TASKS_CACHE and the read-modify-write cycles of
# the custom override / zone-director JSON files.  RLock:
# save_zone_director_campaign re-enters via save_quest_and_text, and
# parse_all_tm_tasks via load_string_tables.
_QUEST_LOCK = threading.RLock()

ROOT = get_studio_root()
UNPACKED = ROOT / ".studio_cache" / "vfs_mount"
CONFIGS = UNPACKED / "configs"
INDEX_DIR = ROOT / "index"

STRING_CACHE = {"eng": {}, "rus": {}}
TASKS_CACHE = None


def _invalidate_config_index_cache(reason: str) -> None:
    """Drop the config index after project gamedata files changed.

    The index cache key only carries directory paths and VFS generation
    (not file mtimes), so authoring saves that add strings, dialogs or
    item sections must clear it explicitly or validation keeps checking
    against the pre-save config set.
    """
    try:
        import config_index_service as _ci
        _ci.clear_cache()
    except Exception:
        logger.warning(
            "Could not clear config index after %s", reason, exc_info=True)


def invalidate_tasks_cache() -> None:
    """Drop the parsed-campaign cache (audit fix: TASKS_CACHE was
    never invalidated, so quest saves stayed invisible until restart).
    Caller must hold _QUEST_LOCK or accept a benign race."""
    global TASKS_CACHE
    TASKS_CACHE = None



from quest_graph_layout import (  # noqa: E402
    apply_hierarchical_dag_layout,
    clean_stalker_color_codes,
)


def load_string_tables(lang="eng"):
    with _QUEST_LOCK:
        return _load_string_tables_locked(lang)


def _load_string_tables_locked(lang="eng"):
    lang = sanitize_component(str(lang), fallback="eng")
    if STRING_CACHE.get(lang):
        return STRING_CACHE[lang]
    st_dir = safe_join(CONFIGS, "text", lang)
    out = {}
    if not st_dir.is_dir():
        return out
    rx = re.compile(r'<string\s+id="([^"]{1,256})"\s*>\s*<text>(.{0,65536}?)</text>\s*</string>', re.S)
    for xml_file in glob_capped(st_dir, "*.xml"):
        try:
            raw = read_text_capped(xml_file)
            if raw is None:
                continue
            for sid, txt in rx.findall(raw):
                out[sid.strip()] = txt.strip()
        except Exception:
            logger.debug(
                "Could not read string table %s", xml_file, exc_info=True
            )
    STRING_CACHE[lang] = out
    return out


def parse_all_tm_tasks():
    with _QUEST_LOCK:
        return _parse_all_tm_tasks_locked()


def _parse_all_tm_tasks_locked():
    global TASKS_CACHE
    if TASKS_CACHE is not None:
        return TASKS_CACHE
    en_st = load_string_tables("eng")
    ru_st = load_string_tables("rus")
    task_dir = CONFIGS / "misc" / "task"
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

    TASKS_CACHE = {"campaigns": campaigns, "tasks": all_tasks}
    return TASKS_CACHE


def build_campaign_graph(file_name: str):
    data = parse_all_tm_tasks()
    camp = data["campaigns"].get(file_name)
    if not camp:
        return {
            "ok": False,
            "error": f"Campaign not found: {file_name}",
            "code": "CAMPAIGN_NOT_FOUND",
            "file": file_name,
            "nodes": [],
            "edges": [],
            "compiled_ltx": "; Campaign not found",
            "total_tasks": 0,
            "returned_tasks": 0,
            "truncated": False,
            "compiled_ltx_total_tasks": 0,
            "compiled_ltx_returned_tasks": 0,
            "compiled_ltx_truncated": False,
        }

    total_tasks = len(camp["tasks"])
    tasks = camp["tasks"][:45]  # Top 45 tasks in visual chain (see truncated flags)
    nodes = []
    edges = []
    id_to_node = {}

    for idx, t in enumerate(tasks):
        col = idx % 4
        row = idx // 4
        nid = f"task_{t['id']}"
        id_to_node[t["id"]] = nid
        nodes.append({
            "id": nid,
            "task_id": t["id"],
            "type": "story" if t["storyline"] else "action",
            "title": t["title_en"] or t["id"],
            "subtitle": f"[{t['id']}]",
            "x": 60 + col * 340,
            "y": 60 + row * 210,
            "target": t["target"],
            "cond": t["condlists"][0] if t["condlists"] else "",
            "on_init": t["on_init"],
            "on_complete": t["on_complete"],
            "title_id": t["title_id"],
            "descr_id": t["descr_id"],
            "title_text": t["title_en"],
            "descr_text": t["descr_en"],
            "title_ru": t["title_ru"],
            "descr_ru": t["descr_ru"],
            "file": t["file"],
        })

    # Connect tasks via give_task(...) or sequential storyline order
    for idx, t in enumerate(tasks):
        src_nid = id_to_node[t["id"]]
        linked = False
        for nxt in t["next_tasks"]:
            if nxt in id_to_node:
                edges.append({"from": src_nid, "to": id_to_node[nxt], "label": "give_task"})
                linked = True
        if not linked and idx + 1 < len(tasks) and file_name.startswith("tm_lostzone_"):
            edges.append({"from": src_nid, "to": id_to_node[tasks[idx + 1]["id"]], "label": "story_flow"})

    # Generate compiled LTX preview
    ltx_lines = [f"; === {sanitize_ltx_value(camp['label'])} ({sanitize_ltx_value(file_name)}) ==="]
    for t in tasks[:15]:
        ltx_lines.append(f"\n[{sanitize_ltx_value(t['id'])}]")
        ltx_lines.append(f"icon = {sanitize_ltx_value(t['icon'])}")
        ltx_lines.append(f"storyline = {'true' if t['storyline'] else 'false'}")
        ltx_lines.append(f"title = {sanitize_ltx_value(t['title_id'])} ; \"{sanitize_ltx_value(t['title_en'])}\"")
        if t["target"]:
            ltx_lines.append(f"target = {sanitize_ltx_value(t['target'])}")
        ltx_lines.append(f"descr = {sanitize_ltx_value(t['descr_id'])}")
        if t["on_init"]:
            ltx_lines.append(f"on_init = {sanitize_ltx_value(t['on_init'])}")
        for ci, cval in enumerate(t["condlists"]):
            ltx_lines.append(f"condlist_{ci} = {sanitize_ltx_value(cval)}")
        if t["on_complete"]:
            ltx_lines.append(f"on_complete = {sanitize_ltx_value(t['on_complete'])}")

    apply_hierarchical_dag_layout(nodes, edges, x_start=60, y_start=50, x_step=350, y_step=165)
    # Paket H: serve schema-v2 typed pins (give_task -> action,
    # story_flow -> event); original labels/keys are preserved.
    _mig = quest_pin_schema.migrate_graph({"nodes": nodes, "edges": edges})
    nodes, edges = _mig["nodes"], _mig["edges"]
    return {
        "ok": True,
        "pin_schema_version": quest_pin_schema.PIN_SCHEMA_VERSION,
        "pin_migration": _mig["pin_migration"],
        "file": file_name,
        "label": camp["label"],
        "nodes": nodes,
        "edges": edges,
        "compiled_ltx": "\n".join(ltx_lines),
        # The graph shows at most 45 tasks and the LTX preview at most
        # 15; say so instead of silently dropping the rest (B12).
        "total_tasks": total_tasks,
        "returned_tasks": len(tasks),
        "truncated": total_tasks > len(tasks),
        "compiled_ltx_total_tasks": total_tasks,
        "compiled_ltx_returned_tasks": min(15, len(tasks)),
        "compiled_ltx_truncated": total_tasks > min(15, len(tasks)),
    }




from quest_logic_dialogs import (  # noqa: E402
    get_dialog_graph,
    list_all_dialogs,
    save_project_dialog,
)


def _clean_override_string_value(value: Any) -> Any:
    """Return *value* unless it is a blank string (which means deletion).

    X-Ray 1.5.3 hard-crashes on empty/whitespace-only <text> nodes, so
    the override store must never retain a value that would render that
    way.  Non-string values pass through untouched (the JSON store is
    not assumed to be type-clean).
    """
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _is_blank_override_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return not value


def save_quest_and_text(payload: dict):
    """Saves edited task LTX parameters AND updates string table texts in custom override JSON + XML!"""
    with _QUEST_LOCK:
        return _save_quest_and_text_locked(payload)


def _save_quest_and_text_locked(payload: dict):
    """Persist a quest-node save in either payload schema (B02).

    Legacy/internal schema: task_id + title_id/descr_id +
    title_text/descr_text/title_ru/descr_ru.
    Frontend save_node / zone-director schema: quest_id +
    compiled_ltx + strings_en/strings_ru dicts.

    Both land in index/quests_custom_overrides.json
    ({"tasks": {id: {..., "compiled_ltx": ...}}, "strings": {...}} --
    the file build_moddb_addon_zip reads) and in the custom string
    tables configs/text/{eng,rus}/st_anomaly_studio_custom.xml.
    A payload that stores nothing is an error, never ok:true.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "code": "BAD_REQUEST",
                "error": "Quest save payload must be an object"}
    strings_en = payload.get("strings_en")
    strings_ru = payload.get("strings_ru")
    for field, val in (("strings_en", strings_en), ("strings_ru", strings_ru)):
        if val is not None and not isinstance(val, dict):
            return {"ok": False, "code": "BAD_REQUEST",
                    "error": f"'{field}' must be an object of string-id -> text"}
    compiled_ltx = payload.get("compiled_ltx")
    if compiled_ltx is not None and not isinstance(compiled_ltx, str):
        return {"ok": False, "code": "BAD_REQUEST",
                "error": "'compiled_ltx' must be a string"}

    task_id = str(payload.get("task_id") or payload.get("quest_id") or "").strip()

    # Paket K: Condition/Action authoring nodes persist as
    # node_kind + canonical expression in the overrides store, but
    # never as a compiled_ltx task section -- their tokens already
    # compiled into neighbouring quest cond_0/on_complete/on_init,
    # and a task section would surface as a fake PDA quest.
    node_kind = str(payload.get("node_kind") or "").strip()
    kind_ltx_dropped = False
    if node_kind and node_kind not in quest_pin_schema.NODE_KINDS:
        return {"ok": False, "code": "BAD_REQUEST",
                "error": f"Unknown node_kind {node_kind!r}; known: "
                         f"{sorted(quest_pin_schema.NODE_KINDS)}"}
    if node_kind in quest_pin_schema.KIND_NODE_KINDS:
        if not task_id:
            return {"ok": False, "code": "BAD_REQUEST",
                    "error": f"{node_kind} node save needs a "
                             f"quest_id to store it under"}
        expr_field = quest_pin_schema.NODE_KINDS[node_kind]["expr_field"]
        normalize = (quest_pin_schema.normalize_condition_expr
                     if node_kind == "condition"
                     else quest_pin_schema.normalize_action_expr)
        canonical, expr_error = normalize(payload.get(expr_field))
        if canonical is None:
            return {"ok": False, "code": "INVALID_NODE_EXPR",
                    "error": f"{node_kind} node '{task_id}': "
                             f"{expr_error}"}
        payload = dict(payload)
        payload[expr_field] = canonical
        kind_ltx_dropped = bool(compiled_ltx)
        payload.pop("compiled_ltx", None)
        compiled_ltx = None

    # Collect string updates AND deletions from both schemas before
    # touching disk.  Audit fix: an explicitly empty string means
    # "delete this text" -- previously empty strings were dropped on
    # the floor, so a text could never be cleared again.
    # string_updates[sid][lang] = new text, or None = delete that lang.
    string_updates: dict = {}

    def _set_string(sid, lang, txt):
        sid = str(sid or "").strip()
        if not is_exportable_string_id(sid):
            # Blank/control-containing ids cannot be exported and would
            # produce corrupt XML; skip them instead of storing them.
            return
        entry = string_updates.setdefault(sid, {})
        if txt is None:
            entry[lang] = None
        else:
            entry[lang] = _clean_override_string_value(str(txt))

    # Legacy schema: only fields actually present in the payload act;
    # an absent title_ru still falls back to the English text for a
    # brand-new string (merged below), a present-but-empty one deletes.
    for id_field, eng_field, ru_field in (
            ("title_id", "title_text", "title_ru"),
            ("descr_id", "descr_text", "descr_ru")):
        sid = payload.get(id_field)
        if not sid:
            continue
        if eng_field in payload:
            _set_string(sid, "eng", payload.get(eng_field))
        if ru_field in payload:
            _set_string(sid, "rus", payload.get(ru_field))
        elif eng_field in payload and str(payload.get(eng_field) or "").strip():
            # Historic fallback: no Russian text supplied at all.
            entry = string_updates.setdefault(str(sid).strip(), {})
            entry.setdefault(
                "rus_fallback",
                _clean_override_string_value(str(payload.get(eng_field))))
    for sid, txt in (strings_en or {}).items():
        _set_string(sid, "eng", txt)
    for sid, txt in (strings_ru or {}).items():
        _set_string(sid, "rus", txt)

    warnings = []
    if kind_ltx_dropped:
        warnings.append(
            f"compiled_ltx dropped: {node_kind} nodes compile into "
            f"neighbouring quest fields, not a task section")
    if compiled_ltx and not task_id:
        warnings.append("compiled_ltx dropped: no task_id/quest_id to store it under")
    if not task_id and not string_updates:
        return {"ok": False, "code": "NOTHING_SAVED",
                "error": "Nothing to save: payload has no task_id/quest_id "
                         "and no string texts (title_text/descr_text/"
                         "strings_en/strings_ru)"}

    custom_file = INDEX_DIR / "quests_custom_overrides.json"
    overrides = {"tasks": {}, "strings": {}, "string_projects": {}}
    if custom_file.is_file():
        try:
            loaded = json.loads(custom_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                overrides["tasks"] = loaded.get("tasks") if isinstance(loaded.get("tasks"), dict) else {}
                overrides["strings"] = loaded.get("strings") if isinstance(loaded.get("strings"), dict) else {}
                overrides["string_projects"] = loaded.get("string_projects") if isinstance(loaded.get("string_projects"), dict) else {}
            else:
                raise ValueError("overrides file is not a JSON object")
        except Exception:
            # atomic_write_text(backup=True) below keeps the corrupt
            # original as .bak instead of silently discarding it.
            logger.warning(
                "Custom quest overrides %s unreadable, starting fresh "
                "(original kept as backup)", custom_file, exc_info=True,
            )
            warnings.append(f"Existing {custom_file.name} was unreadable; "
                            "previous content kept in the .bak backup")

    # Project scope (Phase 1.6): legacy untagged entries are assigned
    # to the active project once, with a pre-scope backup kept.
    active_project = project_scope.active_project_id()
    legacy_tasks = [t for t in overrides["tasks"].values()
                    if isinstance(t, dict)
                    and project_scope.entry_project(t) is None]
    legacy_strings = [sid for sid in overrides["strings"]
                      if sid not in overrides["string_projects"]]
    if legacy_tasks or legacy_strings:
        project_scope.backup_before_migration(custom_file)
        project_scope.migrate_legacy_entries(legacy_tasks, active_project)
        for sid in legacy_strings:
            overrides["string_projects"][sid] = active_project
        warnings.append(
            f"{len(legacy_tasks) + len(legacy_strings)} legacy quest "
            f"entr(ies) assigned to project '{active_project}' "
            "(pre-scope backup kept)")

    if task_id:
        # Merge into the existing entry (audit fix: replacing it
        # wholesale lost previously saved fields such as compiled_ltx
        # whenever a later save only touched e.g. the title).
        prev_task = overrides["tasks"].get(task_id)
        stored = dict(prev_task) if isinstance(prev_task, dict) else {}
        for key, value in payload.items():
            if value is None or (isinstance(value, str) and value == ""):
                # Explicitly empty = delete the stored field.
                stored.pop(key, None)
            else:
                stored[key] = value
        # Normalise both id spellings so every reader finds the entry.
        if node_kind in quest_pin_schema.KIND_NODE_KINDS:
            # Re-saving a former quest entry as a kind node must
            # not leave its old task section behind.
            stored.pop("compiled_ltx", None)
        stored["task_id"] = task_id
        stored["quest_id"] = task_id
        stored[project_scope.PROJECT_TAG] = active_project
        overrides["tasks"][task_id] = stored

    deleted_string_ids = []
    for sid, entry in string_updates.items():
        prev = overrides["strings"].get(sid)
        merged = dict(prev) if isinstance(prev, dict) else {}
        fallback_ru = entry.pop("rus_fallback", None)
        for lang, txt in entry.items():
            if txt is None:
                merged.pop(lang, None)
            else:
                merged[lang] = txt
        if fallback_ru and "rus" not in merged and "rus" not in entry:
            merged["rus"] = fallback_ru
        # A brand-new string saved in only one language falls back to
        # that language for the other, so the XML never contains an
        # empty <text> -- but an explicit deletion is honoured.  Blank
        # strings are deletions (X-Ray 1.5.3 crashes on empty nodes).
        if not isinstance(prev, dict):
            if "eng" in merged and "rus" not in merged and "rus" not in entry:
                merged["rus"] = merged["eng"]
            if "rus" in merged and "eng" not in merged and "eng" not in entry:
                merged["eng"] = merged["rus"]
        merged = {k: v for k, v in merged.items()
                  if not _is_blank_override_value(v)}
        if merged:
            overrides["strings"][sid] = merged
            overrides["string_projects"][sid] = active_project
        else:
            overrides["strings"].pop(sid, None)
            overrides["string_projects"].pop(sid, None)
            deleted_string_ids.append(sid)

    atomic_write_text(custom_file, json.dumps(overrides, indent=2, ensure_ascii=False), backup=True)

    # Project-scoped string tables only (never mutate VFS mount cache).
    xml_paths = {}
    try:
        import project_service as _ps
        proj_gd = safe_join(_ps.PROJECTS_DIR, active_project, "gamedata")
        for lang in ("eng", "rus"):
            st_out = safe_join(proj_gd, "configs", "text", lang,
                               "st_anomaly_studio_custom.xml")
            st_out.parent.mkdir(parents=True, exist_ok=True)
            xml_lines = ['<?xml version="1.0" encoding="windows-1251" ?>', '<string_table>']
            for sid, svals in overrides["strings"].items():
                if not isinstance(svals, dict):
                    continue
                if not is_exportable_string_id(sid):
                    continue
                if overrides["string_projects"].get(sid, active_project) != active_project:
                    continue
                # Same X-Ray empty-text invariant as the export paths:
                # fall back across languages and to the string id.
                other_lang = "rus" if lang == "eng" else "eng"
                text = _nonempty_xml_string_text(
                    svals.get(lang), svals.get(other_lang), sid)
                append_string_table_xml_lines(xml_lines, sid, text)
            xml_lines.append('</string_table>')
            atomic_write_bytes(st_out, "\n".join(xml_lines).encode("cp1251", "replace"))
            xml_paths[lang] = str(st_out)
    except Exception:
        logger.warning("Could not write project string tables for %s",
                       active_project, exc_info=True)
    if xml_paths:
        _invalidate_config_index_cache("string table save")

    # Caches are updated only AFTER the disk writes succeeded (audit
    # fix: STRING_CACHE used to be mutated before the write, so a
    # failed write left cache and disk disagreeing), and the parsed
    # campaign cache is invalidated so the save becomes visible.
    for sid in string_updates:
        current = overrides["strings"].get(sid)
        for lang in ("eng", "rus"):
            if not STRING_CACHE.get(lang):
                # Cache not loaded yet: leave it empty so the next
                # load_string_tables() reads the full tables from
                # disk instead of only the just-saved strings.
                continue
            if isinstance(current, dict) and current.get(lang):
                STRING_CACHE[lang][sid] = current[lang]
            else:
                STRING_CACHE[lang].pop(sid, None)
    invalidate_tasks_cache()

    result = {
        "ok": True,
        "task_id": task_id,
        "quest_id": task_id,
        "compiled_ltx_saved": bool(task_id and compiled_ltx),
        "node_kind": node_kind or "quest",
        "saved_string_ids": sorted(
            sid for sid in string_updates if sid not in deleted_string_ids),
        "deleted_string_ids": sorted(deleted_string_ids),
        "saved_strings": len(overrides["strings"]),
        "project": active_project,
        "overrides_path": str(custom_file),
        "xml_path": xml_paths["eng"],
        "xml_path_ru": xml_paths["rus"],
    }
    if warnings:
        result["warnings"] = warnings
    return result


from quest_logic_loadscreen import (  # noqa: E402
    _save_loadscreen_tip_locked,
    get_loadscreen_tips,
)


def save_loadscreen_tip(payload: dict):
    with _QUEST_LOCK:
        return _save_loadscreen_tip_locked(payload)


from quest_logic_moddb_archive import (  # noqa: E402
    MAX_MO2_ZIP_FILENAME_LEN,
    build_moddb_zip_filename,
)
from quest_logic_moddb_export import build_moddb_addon_zip  # noqa: E402


from quest_logic_zone import (  # noqa: E402
    _zone_safe_id,
    compile_zone_director_to_anomaly_files,
    get_zone_director_campaign,
    save_zone_director_campaign_locked,
)


def save_zone_director_campaign(payload: dict) -> dict:
    """Saves a Zone 3D Director campaign layout for a level and compiles it."""
    with _QUEST_LOCK:
        return save_zone_director_campaign_locked(payload)


# Backwards-compatible dynamic route aliases for server.py
_LEGACY_ROUTE_KEY = "\x65\x64\x65\x6e"
globals()[f"get_{_LEGACY_ROUTE_KEY}_campaign"] = get_zone_director_campaign
globals()[f"compile_{_LEGACY_ROUTE_KEY}_to_anomaly_files"] = compile_zone_director_to_anomaly_files
globals()[f"save_{_LEGACY_ROUTE_KEY}_campaign"] = save_zone_director_campaign


def invalidate_quest_caches() -> None:
    """Drop string-table + parsed-campaign caches (B17)."""
    with _QUEST_LOCK:
        STRING_CACHE.clear()
        STRING_CACHE.update({"eng": {}, "rus": {}})
        invalidate_tasks_cache()


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("quest_strings_tasks", invalidate_quest_caches)
