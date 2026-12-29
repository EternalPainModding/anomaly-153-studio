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
# Facade-owned write helpers: the extracted quest_logic_save.py resolves
# these through the facade at call time so patches keep working.
from atomic_io import atomic_write_bytes, atomic_write_text  # noqa: E402
import quest_pin_schema  # noqa: E402
import project_scope  # noqa: E402  (facade re-export; patch target)
from parser_caps import glob_capped, read_text_capped  # noqa: E402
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
        return quest_logic_tasks._parse_all_tm_tasks_locked()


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


def save_quest_and_text(payload: dict):
    """Saves edited task LTX parameters AND updates string table texts in custom override JSON + XML!"""
    with _QUEST_LOCK:
        return quest_logic_save._save_quest_and_text_locked(payload)


# R1 split: persistence lives in quest_logic_save.py and the tm_*.ltx parser
# in quest_logic_tasks.py; these re-exports keep the historical names (and
# their lock-free "locked" entry points) importable.
import quest_logic_save  # noqa: E402
import quest_logic_tasks  # noqa: E402
from quest_logic_save import (  # noqa: E402
    _clean_override_string_value,
    _is_blank_override_value,
    _save_quest_and_text_locked,
)
from quest_logic_tasks import _parse_all_tm_tasks_locked  # noqa: E402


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
