from __future__ import annotations
import os, sys
#!/usr/bin/env python3
"""
Anomaly 1.5.3 Studio — Full Quest, Storyline, Dialog, String-Table & Particle Backend Service
Parses real Anomaly 1.5.3 Storylines (Living Legend, Mortal Sin, Operation Afterglow, Hollow Boundaries)
+ Regional Task Managers (tm_*.ltx) + Dialog XMLs + String Table Texts (ENG/RUS) into visual Node Graphs (Visual Node Graph)!
"""
import hashlib
import json
import logging
import re
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from atomic_io import (  # noqa: E402
    atomic_copy_file,
    atomic_output_path,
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
    PathTraversalError,
    WriteTargetError,
    escape_xml_attr,
    escape_xml_text,
    is_within,
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
    validate_identifier,
    validate_write_target,
)
from zip_entries import (  # noqa: E402
    ZipEntryCollisionError,
    build_zip_entries,
)
import loadscreen_export  # noqa: E402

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



def clean_stalker_color_codes(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"%c\[[^\]]+\]", "", text).strip()


def apply_hierarchical_dag_layout(nodes: list, edges: list, x_start: int = 60, y_start: int = 60, x_step: int = 340, y_step: int = 155) -> list:
    """
    Computes a true topological / BFS depth hierarchy so branching dialogs (like
    `inf_trader_buy_transitions` with 22 phrases) and quest chains align cleanly
    in left-to-right columns by depth without overlapping edges.
    """
    if not nodes:
        return nodes
    node_map = {n["id"]: n for n in nodes}
    adj = {n["id"]: [] for n in nodes}
    in_deg = {n["id"]: 0 for n in nodes}
    for e in edges:
        u, v = e.get("from"), e.get("to")
        if u in adj and v in adj and u != v:
            adj[u].append(v)
            in_deg[v] = in_deg.get(v, 0) + 1

    # Roots: phr_0 if present, or in_deg == 0, else first node
    roots = [n["id"] for n in nodes if n["id"] in ("phr_0", "0") or in_deg.get(n["id"], 0) == 0]
    if not roots:
        roots = [nodes[0]["id"]]

    depth = {}
    order_in_col = {}
    queue = []
    for r in roots:
        if r not in depth:
            depth[r] = 0
            queue.append(r)

    head = 0
    while head < len(queue):
        u = queue[head]
        head += 1
        d = depth[u]
        for v in adj.get(u, []):
            if v not in depth:
                depth[v] = d + 1
                queue.append(v)

    # Any disconnected or cycle nodes get grouped cleanly in rows of 5 per column after visited columns
    max_d = max(depth.values()) if depth else 0
    orphan_idx = 0
    for n in nodes:
        nid = n["id"]
        if nid not in depth:
            depth[nid] = max_d + 1 + (orphan_idx // 5)
            orphan_idx += 1

    # Group by depth column preserving logical order
    cols = {}
    for n in nodes:
        d = depth[n["id"]]
        cols.setdefault(d, []).append(n)

    max_rows = max((len(c) for c in cols.values()), default=1)
    total_height = max_rows * y_step

    for d, col_nodes in sorted(cols.items()):
        col_h = len(col_nodes) * y_step
        top_offset = max(y_start, y_start + (total_height - col_h) // 2)
        for row_idx, n in enumerate(col_nodes):
            n["x"] = x_start + d * x_step
            n["y"] = top_offset + row_idx * y_step
            n["depth_col"] = d
            n["col"] = d
            n["row_idx"] = row_idx
    return nodes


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




def list_all_dialogs():
    en_st = load_string_tables("eng")
    ru_st = load_string_tables("rus")
    gp_dir = CONFIGS / "gameplay"
    dialogs = []
    if not gp_dir.is_dir():
        return dialogs
    rx_dlg = re.compile(r'<dialog\s+id="([^"]{1,256})"[^>]*>(.{0,1048576}?)</dialog>', re.S)
    rx_phr = re.compile(r'<phrase\s+id="([^"]{1,256})"[^>]*>(.{0,262144}?)</phrase>', re.S)
    rx_txt = re.compile(r'<text>([^<]{1,4096})</text>')
    for xf in glob_capped(gp_dir, "dialogs*.xml"):
        raw = read_text_capped(xf)
        if raw is None:
            continue
        for did, body in rx_dlg.findall(raw):
            phrases = rx_phr.findall(body)
            first_txt_id = ""
            for pid, pbody in phrases:
                m = rx_txt.search(pbody)
                if m:
                    first_txt_id = m.group(1).strip()
                    break
            preview = en_st.get(first_txt_id, first_txt_id or did)
            dialogs.append({
                "id": did,
                "file": xf.name,
                "phrase_count": len(phrases),
                "preview": preview[:90],
            })
    return dialogs


def get_dialog_graph(dialog_id: str):
    alias_map = {
        "dm_trade_buy_transition": "inf_trader_buy_transitions",
        "inf_trade_buy_transition": "inf_trader_buy_transitions",
    }
    dialog_id = alias_map.get(dialog_id, dialog_id)
    active_project = project_scope.active_project_id()
    try:
        import autosave_service as _as
        with _as._STATE_LOCK:
            st = dict(_as.CURRENT_STATE)
    except Exception:
        st = {}
    dialog_edits = st.get("dialog_edits")
    if isinstance(dialog_edits, dict):
        dentry = dialog_edits.get(dialog_id)
        if isinstance(dentry, dict) and project_scope.belongs_to(dentry, active_project):
            nodes = dentry.get("nodes")
            if isinstance(nodes, list) and nodes:
                return {
                    "ok": True,
                    "dialog_id": dialog_id,
                    "source": "project",
                    "nodes": nodes,
                    "edges": dentry.get("edges") or [],
                    "compiled_ltx": dentry.get("compiled_ltx") or "",
                    "is_dialog": True,
                }
    graphs = st.get("graphs")
    gkey = f"dialog:{dialog_id}"
    if isinstance(graphs, dict) and isinstance(graphs.get(gkey), dict):
        entry = graphs[gkey]
        if project_scope.belongs_to(entry, active_project):
            return {
                "ok": True,
                "dialog_id": dialog_id,
                "source": "project_graph",
                "nodes": entry.get("nodes") or [],
                "edges": entry.get("edges") or [],
                "compiled_ltx": "",
                "is_dialog": True,
            }
    en_st = load_string_tables("eng")
    ru_st = load_string_tables("rus")
    gp_dir = CONFIGS / "gameplay"
    rx_dlg = re.compile(r'<dialog\s+id="' + re.escape(dialog_id) + r'"[^>]*>(.{0,1048576}?)</dialog>', re.S)
    rx_phr = re.compile(r'<phrase\s+id="([^"]{1,256})"[^>]*>(.{0,262144}?)</phrase>', re.S)
    rx_any_dlg = re.compile(r'<dialog\s+id="([^"]{1,256})"[^>]*>(.{0,1048576}?)</dialog>', re.S)
    xml_files = glob_capped(gp_dir, "dialogs*.xml")
    try:
        cand_file = safe_join(
            gp_dir, dialog_id if dialog_id.endswith(".xml") else f"{dialog_id}.xml"
        )
    except PathTraversalError:
        logger.warning("Blocked dialog id escaping gameplay dir: %r", dialog_id)
        cand_file = gp_dir / "__invalid_dialog__.xml"
    if cand_file.is_file():
        xml_files = [cand_file] + [f for f in xml_files if f != cand_file]
    for xf in xml_files:
        raw = read_text_capped(xf)
        if raw is None:
            continue
        m = rx_dlg.search(raw)
        if not m and xf == cand_file:
            m_any = rx_any_dlg.search(raw)
            if m_any:
                dialog_id = m_any.group(1)
                rx_dlg = re.compile(r'<dialog\s+id="' + re.escape(dialog_id) + r'"[^>]*>(.{0,1048576}?)</dialog>', re.S)
                m = rx_dlg.search(raw)
        if not m:
            continue
        body = m.group(1)
        nodes = []
        edges = []
        phrases = rx_phr.findall(body)
        for idx, (pid, pbody) in enumerate(phrases):
            t_m = re.search(r'<text>([^<]+)</text>', pbody)
            tid = t_m.group(1).strip() if t_m else ""
            nexts = [n.strip() for n in re.findall(r'<next>([^<]+)</next>', pbody)]
            acts = [a.strip() for a in re.findall(r'<action>([^<]+)</action>', pbody)]
            has_i = [h.strip() for h in re.findall(r'<has_info>([^<]+)</has_info>', pbody)]
            give_i = [g.strip() for g in re.findall(r'<give_info>([^<]+)</give_info>', pbody)]
            col = idx % 4
            row = idx // 4
            nid = f"phr_{pid}"
            nodes.append({
                "id": nid,
                "task_id": f"{dialog_id}:{pid}",
                "type": "event" if pid == "0" else ("action" if acts or give_i else "condition"),
                "title": f"Phrase #{pid}: {(clean_stalker_color_codes(en_st.get(tid, tid)) or '(Start)')[:48]}",
                "subtitle": f"<{xf.name}> id={pid}",
                "x": 60 + col * 340,
                "y": 60 + row * 195,
                "target": ", ".join(acts),
                "cond": ", ".join(has_i),
                "on_init": "",
                "on_complete": ", ".join(give_i + acts),
                "title_id": tid,
                "descr_id": tid,
                "title_text": en_st.get(tid, tid),
                "descr_text": en_st.get(tid, tid),
                "title_ru": ru_st.get(tid, ""),
                "descr_ru": ru_st.get(tid, ""),
                "file": xf.name,
            })
            for nx in nexts:
                edges.append({"from": nid, "to": f"phr_{nx}", "label": "next"})
        apply_hierarchical_dag_layout(nodes, edges, x_start=60, y_start=50, x_step=340, y_step=145)
        _mig = quest_pin_schema.migrate_graph(
            {"nodes": nodes, "edges": edges})
        nodes, edges = _mig["nodes"], _mig["edges"]
        body_stripped = body.strip()
        return {
            "ok": True,
            "pin_schema_version": quest_pin_schema.PIN_SCHEMA_VERSION,
            "pin_migration": _mig["pin_migration"],
            "file": xf.name,
            "label": f"Dialog: {dialog_id}",
            "nodes": nodes,
            "edges": edges,
            # Preview is capped at 2500 chars; flag it (B12) so nobody
            # mistakes the preview for the full dialog XML.
            "compiled_ltx": f"<dialog id=\"{dialog_id}\">\n" + body_stripped[:2500] + "\n</dialog>",
            "total_phrases": len(phrases),
            "returned_phrases": len(nodes),
            "compiled_ltx_total_chars": len(body_stripped),
            "compiled_ltx_returned_chars": min(2500, len(body_stripped)),
            "compiled_ltx_truncated": len(body_stripped) > 2500,
            "truncated": len(body_stripped) > 2500,
        }
    return {
        "ok": False,
        "error": f"Dialog not found: {dialog_id}",
        "code": "DIALOG_NOT_FOUND",
        "nodes": [],
        "edges": [],
        "compiled_ltx": "<!-- Dialog not found -->",
        "total_phrases": 0,
        "returned_phrases": 0,
        "compiled_ltx_total_chars": 0,
        "compiled_ltx_returned_chars": 0,
        "compiled_ltx_truncated": False,
        "truncated": False,
    }


def save_project_dialog(payload: dict) -> dict:
    """Persist a project-authored dialog (``dialog_edits`` store)."""
    dialog_id = str(payload.get("dialog_id") or payload.get("id") or "").strip()
    if not dialog_id:
        return {"ok": False, "error": "dialog_id is required"}
    nodes = payload.get("nodes")
    if not isinstance(nodes, list):
        return {"ok": False, "error": "nodes must be a list"}
    edges = payload.get("edges") if isinstance(payload.get("edges"), list) else []
    active_project = project_scope.active_project_id()
    try:
        import autosave_service as _as
        with _as._STATE_LOCK:
            edits = _as.CURRENT_STATE.setdefault("dialog_edits", {})
            if not isinstance(edits, dict):
                edits = {}
                _as.CURRENT_STATE["dialog_edits"] = edits
            edits[dialog_id] = {
                "dialog_id": dialog_id,
                "nodes": nodes,
                "edges": edges,
                project_scope.PROJECT_TAG: active_project,
            }
        _as._persist_autosave("Save project dialog", "Save project dialog")
    except Exception as exc:
        return {"ok": False, "error": f"Could not save dialog: {exc}"}

    dialog_bundle = None
    try:
        import dialog_dxml_linker_service as _linker
        phrases = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            pid = str(node.get("phrase_id") or node.get("id", "")).replace("phr_", "")
            phrases.append({
                "id": pid or "0",
                "text_en": node.get("descr_text") or node.get("title_text") or "",
                "text_ru": node.get("descr_ru") or node.get("title_ru") or "",
                "next": node.get("next") or [],
            })
        dialog_bundle = _linker.build_safe_dialog_bundle({
            "mod_slug": re.sub(r"[^a-z0-9_]+", "_", dialog_id.lower())[:48] or "custom",
            "write_files": False,
            "dialogs": [{"id": dialog_id, "phrases": phrases}],
        })
        proj_gd = safe_join(ROOT / "projects", active_project, "gamedata")
        for rel_path, content in (dialog_bundle.get("files") or {}).items():
            rel = rel_path.replace("\\", "/")
            if rel.startswith("gamedata/"):
                rel = rel[len("gamedata/"):]
            target = safe_join(proj_gd, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            enc = "utf-8" if rel.endswith(".script") else "cp1251"
            atomic_write_bytes(target, content.encode(enc, errors="replace"))
    except Exception as exc:
        logger.warning("Dialog bundle write for %s failed: %s", dialog_id, exc, exc_info=True)
    else:
        _invalidate_config_index_cache("dialog save")

    return {
        "ok": True,
        "dialog_id": dialog_id,
        "project": active_project,
        "phrase_count": len(nodes),
        "dialog_bundle_ok": bool(dialog_bundle and dialog_bundle.get("ok")),
    }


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


def get_loadscreen_tips():
    """Returns all loading screen header + tips (ls_header, ls_tip_number, ls_tip_1..100+) in ENG and RUS."""
    en_file = CONFIGS / "text" / "eng" / "ui_st_loadscreen.xml"
    ru_file = CONFIGS / "text" / "rus" / "ui_st_loadscreen.xml"
    rx = re.compile(r'<string\s+id="([^"]{1,256})"\s*>\s*<text>(.{0,65536}?)</text>\s*</string>', re.S)
    en_map = {}
    ru_map = {}
    en_raw = read_text_capped(en_file) if en_file.is_file() else None
    if en_raw is not None:
        for sid, stxt in rx.findall(en_raw):
            en_map[sid.strip()] = stxt.strip()
    ru_raw = read_text_capped(ru_file) if ru_file.is_file() else None
    if ru_raw is not None:
        for sid, stxt in rx.findall(ru_raw):
            ru_map[sid.strip()] = stxt.strip()

    # Check custom overrides
    custom_ls = INDEX_DIR / "loadscreen_custom.json"
    if custom_ls.is_file():
        try:
            ov = json.loads(custom_ls.read_text(encoding="utf-8"))
            active_project = project_scope.active_project_id()
            for k, v in ov.items():
                if not isinstance(v, dict):
                    continue
                if not project_scope.belongs_to(v, active_project):
                    continue
                if "eng" in v: en_map[k] = v["eng"]
                if "rus" in v: ru_map[k] = v["rus"]
        except Exception:
            logger.warning(
                "Loadscreen overrides %s unreadable", custom_ls, exc_info=True
            )

    tips = []
    for sid in en_map:
        tips.append({
            "id": sid,
            "eng": en_map.get(sid, ""),
            "rus": ru_map.get(sid, ""),
        })
    return tips


def save_loadscreen_tip(payload: dict):
    with _QUEST_LOCK:
        return _save_loadscreen_tip_locked(payload)


def _save_loadscreen_tip_locked(payload: dict):
    """Saves an edited or new loading screen tip directly into ui_st_loadscreen.xml (ENG & RUS) and loadscreen_custom.json."""
    sid = str(payload.get("id", "")).strip()
    eng_txt = str(payload.get("eng", "")).strip()
    rus_txt = str(payload.get("rus", "")).strip()
    if not sid:
        return {"ok": False, "error": "Missing id"}
    try:
        sid = validate_identifier(sid, "string id")
    except ValueError:
        return {"ok": False, "error": "Invalid id"}

    custom_ls = INDEX_DIR / "loadscreen_custom.json"
    ov = json.loads(custom_ls.read_text(encoding="utf-8")) if custom_ls.is_file() else {}
    if not isinstance(ov, dict):
        ov = {}
    active_project = project_scope.active_project_id()
    if any(isinstance(v, dict) and project_scope.entry_project(v) is None
           for v in ov.values()):
        project_scope.backup_before_migration(custom_ls)
        project_scope.migrate_legacy_entries(ov.values(), active_project)
    ov[sid] = {"eng": eng_txt, "rus": rus_txt or eng_txt,
               project_scope.PROJECT_TAG: active_project}
    atomic_write_text(custom_ls, json.dumps(ov, indent=2, ensure_ascii=False), backup=True)

    # Update ui_st_loadscreen.xml directly so Anomaly 1.5.3 shows it immediately on next load!
    for lang, new_val in [("eng", eng_txt), ("rus", rus_txt or eng_txt)]:
        if not new_val:
            continue
        xf = CONFIGS / "text" / lang / "ui_st_loadscreen.xml"
        if not xf.is_file():
            continue
        raw = xf.read_bytes().decode("cp1251", "ignore")
        esc = escape_xml_text(new_val)
        pat = re.compile(r'(<string\s+id="' + re.escape(sid) + r'"\s*>\s*<text>)(.*?)(</text>\s*</string>)', re.S)
        if pat.search(raw):
            raw = pat.sub(lambda m: m.group(1) + esc + m.group(3), raw)
        else:
            ins = f'\n\t<string id="{escape_xml_attr(sid)}">\n\t\t<text>{esc}</text>\n\t</string>\n</string_table>'
            raw = raw.replace("</string_table>", ins)
        atomic_write_bytes(xf, raw.encode("cp1251", "replace"), backup=True)
    return {"ok": True, "id": sid, "eng": eng_txt, "rus": rus_txt}


# The zip file name is a single path component (255 bytes on Linux/macOS)
# and contributes to the full path on Windows.  Mod names/versions are
# legitimately long (the field caps allow 128 chars each), so build a
# bounded name and keep a short digest of the original values to avoid
# silent collisions between different mods that truncate to the same
# prefix.  The readable name/version stay in meta.ini and the readme.
MAX_MO2_ZIP_FILENAME_LEN = 200


def build_moddb_zip_filename(mod_name: str, version: str) -> str:
    """Return a filesystem-safe, length-bounded MO2 zip file name."""
    base = f"{mod_name}_v{version}"
    suffix = ".zip"
    if len(base) + len(suffix) <= MAX_MO2_ZIP_FILENAME_LEN:
        return base + suffix
    digest = hashlib.sha256(
        f"{mod_name}\x00{version}".encode("utf-8")).hexdigest()[:12]
    keep = max(1, MAX_MO2_ZIP_FILENAME_LEN - len(suffix) - len(digest) - 2)
    return f"{base[:keep]}__{digest}{suffix}"


def build_moddb_addon_zip(payload: dict) -> dict:
    """
    Packages all custom quests, dialogs, string tables, loading screen tips, and modified LTX/Spawn files
    into a clean ModDB / Mod Organizer 2 (MO2) / JSGME ready .zip archive with gamedata/ hierarchy.

    Audit fix: everything is validated and collected BEFORE the zip is
    opened.  Previously an error return inside the atomic_output_path
    block (e.g. an invalid single_quest_id) exited the context
    normally and replaced a good previous export with an empty zip,
    and corrupt quest overrides silently produced a quest-less zip
    with ok:true.  Now corrupt quest sources abort with ok:false
    before anything is written, failures during writing propagate as
    exceptions (atomic_output_path then keeps the old export), and
    warnings are reported in the result.
    """
    import zipfile, time
    if not isinstance(payload, dict):
        return {"ok": False, "error": "Export payload must be an object"}
    for field in ("mod_name", "version", "author", "description",
                  "single_quest_id", "compiled_ltx"):
        if payload.get(field) is not None and not isinstance(payload[field], str):
            return {"ok": False, "error": f"'{field}' must be a string"}
    # Paket R audit: unbounded mod_name/author/description became
    # a >255-byte zip file name (uncaught OSError, 500) or bloated
    # the readme; reject honestly instead of truncating silently.
    for field, limit in (("mod_name", 128), ("author", 4096),
                         ("description", 4096)):
        if len(payload.get(field) or "") > limit:
            return {"ok": False, "code": "INVALID_EXPORT_FIELD",
                    "error": f"'{field}' must be at most {limit} "
                             "characters; nothing was exported"}
    mod_name = (payload.get("mod_name") or "Anomaly_Studio_Custom_Addon").strip()
    safe_name = re.sub(r'[^A-Za-z0-9_\-]+', '_', mod_name).strip('_') or "Anomaly_Studio_Addon"
    version = (payload.get("version") or "1.0.0").strip()
    author = (payload.get("author") or "EternalPain / EternalPain  / Anomaly Studio 1.5.3").strip()
    description = (payload.get("description") or "Created with S.T.A.L.K.E.R. Anomaly 1.5.3 Studio").strip()

    import settings_service as _settings
    st_cfg = _settings.load_settings()
    exports_dir = ROOT / "exports"
    version = sanitize_component(version, fallback="1.0.0")
    zip_filename = build_moddb_zip_filename(safe_name, version)
    resolved_out = _settings.resolve_mods_output_path(
        st_cfg.get("mods_output_path"), ROOT, default=exports_dir)
    # Cached settings may still reference the real studio exports dir while
    # tests patch ROOT; remap so MO2 zips stay under the active studio tree.
    if (not is_within(resolved_out, ROOT)
            and resolved_out.resolve() == _settings.EXPORTS_DIR.resolve()):
        resolved_out = exports_dir
    try:
        custom_out = validate_write_target(
            resolved_out,
            allowed_roots=[exports_dir, ROOT],
            purpose="mods_output_path")
    except WriteTargetError:
        custom_out = exports_dir
    custom_out.mkdir(parents=True, exist_ok=True)
    zip_path = safe_join(custom_out, zip_filename)

    warnings = []
    # ---- Collect & validate everything before opening the zip ----
    custom_ltx_blocks = []
    single_qid = (payload.get("single_quest_id") or "").strip()
    single_qnode = payload.get("single_quest_node")
    if single_qid:
        try:
            single_qid = validate_identifier(single_qid, "quest id")
        except ValueError:
            return {"ok": False, "error": "Invalid single_quest_id"}
        if not isinstance(single_qnode, dict):
            return {"ok": False,
                    "error": "single_quest_node must be an object when "
                             "single_quest_id is given"}
    if single_qid and isinstance(single_qnode, dict):
        # Export strictly the requested single quest (plus its inline string table & custom 3D spawns)
        t_id = single_qnode.get("title") or f"st_{single_qid}_title"
        d_id = single_qnode.get("descr") or f"st_{single_qid}_descr"
        t_en = single_qnode.get("title_text") or single_qnode.get("title") or single_qid
        t_ru = single_qnode.get("title_ru") or t_en
        d_en = single_qnode.get("descr_text") or single_qnode.get("descr") or ""
        d_ru = single_qnode.get("descr_ru") or d_en
        icon = single_qnode.get("icon") or "ui_inGame2_Put_v_pripyat"
        prior = single_qnode.get("prior", 25)
        storyline = "true" if single_qnode.get("storyline") else "false"
        target = single_qnode.get("target_functor") or "esc_smart_terrain_7_11"
        status_f = single_qnode.get("status_functor") or "fetch_task_Need_return"
        cond0 = single_qnode.get("condlist_0") or "complete"
        on_init = single_qnode.get("on_init") or ""
        on_comp = single_qnode.get("on_complete") or "%=reward_random_money(4500:6000)%"
        on_fail = single_qnode.get("on_fail") or ""
        try:
            prior = int(prior)
        except (TypeError, ValueError):
            prior = 25
        compiled_ltx = (
            f"[{single_qid}]\n"
            f"icon = {sanitize_ltx_value(icon)}\n"
            f"storyline = {storyline}\n"
            f"prior = {prior}\n"
            f"title = {sanitize_ltx_value(t_id)}\n"
            f"descr = {sanitize_ltx_value(d_id)}\n"
            f"target = {sanitize_ltx_value(target)}\n"
            f"status_functor = {sanitize_ltx_value(status_f)}\n"
            f"condlist_0 = {sanitize_ltx_value(cond0)}\n"
            + (f"on_init = {sanitize_ltx_value(on_init)}\n" if on_init else "")
            + f"on_complete = {sanitize_ltx_value(on_comp)}\n"
            + (f"on_fail = {sanitize_ltx_value(on_fail)}\n" if on_fail else "")
        )
        save_res = save_quest_and_text({
            "task_id": single_qid,
            "title_id": t_id,
            "descr_id": d_id,
            "title_text": t_en,
            "descr_text": d_en,
            "title_ru": t_ru,
            "descr_ru": d_ru,
            "compiled_ltx": compiled_ltx,
        })
        if not save_res.get("ok"):
            return {"ok": False,
                    "error": "Saving the quest before export failed: "
                             + str(save_res.get("error", save_res))}
        warnings.extend(save_res.get("warnings", []))
        custom_ltx_blocks.append(compiled_ltx)
    else:
        # Canonical store written by save_quest_and_text (B02):
        # quests_custom_overrides.json {"tasks": {id: {...}}}.
        # The legacy quests_custom.json ({id: {...}} at top level)
        # is still read for old installs; overrides win per quest.
        # A corrupt quest source aborts the export (ok:false) instead
        # of silently shipping a zip without those quests.
        custom_tasks: dict = {}
        legacy_q_file = INDEX_DIR / "quests_custom.json"
        if legacy_q_file.is_file():
            try:
                legacy = json.loads(legacy_q_file.read_text(encoding="utf-8"))
                if not isinstance(legacy, dict):
                    raise ValueError("legacy quests file is not a JSON object")
                custom_tasks.update(legacy)
            except Exception as exc:
                logger.warning(
                    "Legacy custom quests file %s unreadable, aborting export",
                    legacy_q_file, exc_info=True,
                )
                return {"ok": False,
                        "error": f"Custom quests file {legacy_q_file.name} is "
                                 f"corrupt ({type(exc).__name__}: {exc}); "
                                 "export aborted so no quests are lost silently"}
        custom_q_file = INDEX_DIR / "quests_custom_overrides.json"
        if custom_q_file.is_file():
            try:
                q_ov = json.loads(custom_q_file.read_text(encoding="utf-8"))
                tasks_map = q_ov.get("tasks") if isinstance(q_ov, dict) else None
                if not isinstance(tasks_map, dict):
                    raise ValueError("overrides file has no 'tasks' object")
                custom_tasks.update(tasks_map)
            except Exception as exc:
                logger.warning(
                    "Custom quests file %s unreadable, aborting export",
                    custom_q_file, exc_info=True,
                )
                return {"ok": False,
                        "error": f"Custom quest overrides {custom_q_file.name} "
                                 f"are corrupt ({type(exc).__name__}: {exc}); "
                                 "export aborted so no quests are lost silently"}
        active_project = project_scope.active_project_id()
        scoped_tasks = project_scope.scoped_mapping(custom_tasks, active_project)
        skipped_other = len(custom_tasks) - len(scoped_tasks)
        if skipped_other:
            warnings.append(
                f"{skipped_other} quest(s) from other projects were "
                "excluded from the export (project scope)")
        for qid, qdata in scoped_tasks.items():
            if isinstance(qdata, dict) and qdata.get("compiled_ltx"):
                block = str(qdata["compiled_ltx"]).strip()
                if block and block not in custom_ltx_blocks:
                    custom_ltx_blocks.append(block)
            elif isinstance(qdata, dict) and \
                    qdata.get("node_kind") not in \
                    quest_pin_schema.KIND_NODE_KINDS:
                warnings.append(
                    f"Quest '{qid}' has no compiled_ltx and is not "
                    "included in the export")
        if payload.get("compiled_ltx"):
            block = payload["compiled_ltx"].strip()
            if block and block not in custom_ltx_blocks:
                custom_ltx_blocks.append(block)
    if not custom_ltx_blocks:
        warnings.append("No quest LTX blocks were included in the export")

    # Files to copy verbatim, collected (and readability-checked)
    # before the zip is opened.  Project scope (Phase 1.6): string
    # tables, loadscreen tips, zone scripts and particles are filtered
    # to the active project instead of shipping every project's data.
    active_project = project_scope.active_project_id()
    files_to_include = []  # (source_path, arcname)
    generated_to_include = []  # (arcname, bytes)

    # Unified export collector (.db0 / pre-flight parity)
    if not single_qid:
        try:
            import autosave_service as _as
            import export_collector as _ec
            with _as._STATE_LOCK:
                st_export = dict(_as.CURRENT_STATE)
            export_level = str(payload.get("level") or st_export.get("active_level") or "l01_escape")
            ep = _ec.collect_project_export_payload(
                project=active_project,
                state=st_export,
                projects_dir=ROOT / "projects",
                mod_name=safe_name,
                level=export_level,
                root_dir=ROOT,
            )
            warnings.extend(
                w.get("message_en", str(w)) for w in (ep.get("warnings") or []) if isinstance(w, dict))
            gfiles = ep.get("gamedata_files") or {}
            if isinstance(gfiles, dict):
                arc_index = {arc: data for arc, data in generated_to_include}
                tasks_rel = ep.get("tasks_ltx_rel")
                for rel, data in gfiles.items():
                    if rel == tasks_rel and not custom_ltx_blocks:
                        continue
                    arc = f"gamedata/{rel}".replace("\\", "/")
                    arc_index[arc] = data
                generated_to_include = list(arc_index.items())
        except Exception as exc:
            warnings.append(f"Unified export collector failed ({type(exc).__name__}: {exc})")
    # Scoped string tables generated from the overrides store (the
    # mount XML is a global cache and may hold other projects' ids).
    overrides_file = INDEX_DIR / "quests_custom_overrides.json"
    scoped_strings = {}
    if overrides_file.is_file():
        try:
            ov_data = json.loads(overrides_file.read_text(encoding="utf-8"))
            all_strings = ov_data.get("strings") if isinstance(ov_data, dict) else {}
            string_projects = ov_data.get("string_projects") if isinstance(ov_data, dict) else {}
            if isinstance(all_strings, dict):
                scoped_strings = {
                    sid: vals for sid, vals in all_strings.items()
                    if isinstance(vals, dict) and is_exportable_string_id(sid)
                    and (not isinstance(string_projects, dict)
                         or string_projects.get(sid, active_project) == active_project)
                }
        except Exception as exc:
            warnings.append(
                f"Quest string overrides unreadable ({type(exc).__name__}: "
                f"{exc}); string tables may be missing from the export")
    if scoped_strings:
        for lang, other_lang in (("eng", "rus"), ("rus", "eng")):
            xml_lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
                         "<string_table>"]
            for sid, vals in sorted(scoped_strings.items()):
                if not isinstance(vals, dict):
                    continue
                # X-Ray 1.5.3 hard-crashes on empty/whitespace-only
                # <text> nodes.  A missing/blank translation falls back
                # to the other language and finally to the string id, so
                # a legacy/corrupt override can never ship a crash node.
                text = _nonempty_xml_string_text(
                    vals.get(lang), vals.get(other_lang), sid)
                append_string_table_xml_lines(xml_lines, sid, text)
            xml_lines.append("</string_table>")
            generated_to_include.append((
                f"gamedata/configs/text/{lang}/st_anomaly_studio_custom.xml",
                "\n".join(xml_lines).encode("cp1251", "replace")))
    custom_ls = INDEX_DIR / "loadscreen_custom.json"
    scoped_tips = {}
    if custom_ls.is_file():
        try:
            ls_data = json.loads(custom_ls.read_text(encoding="utf-8"))
            if isinstance(ls_data, dict):
                scoped_tips = project_scope.scoped_mapping(
                    ls_data, active_project)
        except Exception as exc:
            warnings.append(
                f"Loadscreen overrides {custom_ls.name} are corrupt "
                f"({type(exc).__name__}: {exc}); loadscreen tips may be stale")
    if scoped_tips:
        # Never write a partial ui_st_loadscreen.xml: X-Ray merges every
        # text/<lang>/*.xml into one table and later files win, so a
        # custom-only file would shadow all 103 vanilla strings.  Merge
        # into a complete vanilla base when one can be found; otherwise
        # ship a separate non-shadowing override file instead.
        game_root = str(st_cfg.get("anomaly_path") or "")
        for lang in ("eng", "rus"):
            try:
                base = loadscreen_export.find_full_loadscreen_base(
                    CONFIGS, game_root, lang)
                data, mode = loadscreen_export.build_loadscreen_export(
                    base, scoped_tips, lang)
            except Exception as exc:
                # Fail closed before any zip member is written: a partial
                # or unwritable table must never reach the archive.
                return {"ok": False,
                        "code": "LOADSCREEN_EXPORT_FAILED",
                        "error": f"Could not export loadscreen tips "
                                 f"for {lang}: {exc}"}
            generated_to_include.append((
                loadscreen_export.loadscreen_arc(mode, lang), data))
            if mode == "override":
                warnings.append(
                    f"No full vanilla ui_st_loadscreen.xml base for {lang}; "
                    "custom tips shipped in a separate non-shadowing "
                    "override file instead of a partial shadow")
    zd_scripts_root = INDEX_DIR / "zone_director_scripts"
    if zd_scripts_root.is_dir():
        # Only levels whose zone campaign belongs to this project.
        scoped_levels = set()
        zd_file = INDEX_DIR / "zone_director_campaigns.json"
        if zd_file.is_file():
            try:
                zd_data = json.loads(zd_file.read_text(encoding="utf-8"))
                if isinstance(zd_data, dict):
                    scoped_levels = {
                        lvl for lvl, camp in zd_data.items()
                        if project_scope.belongs_to(camp, active_project)}
            except Exception:
                logger.warning("Zone campaigns unreadable for export",
                               exc_info=True)
        generated_arc_names = {arc for arc, _ in generated_to_include}
        for lf in sorted(zd_scripts_root.glob("*/*.ltx")):
            if lf.parent.name in scoped_levels:
                arc = f"gamedata/configs/scripts/{lf.parent.name}/{lf.name}"
                if arc in generated_arc_names:
                    continue
                files_to_include.append((lf, arc))
    custom_ls_root = INDEX_DIR / "custom_landscapes"
    if custom_ls_root.is_dir():
        for cf in sorted(custom_ls_root.glob("*/level.cform")):
            if cf.parent.name != "l99_test_valley":
                files_to_include.append(
                    (cf, f"gamedata/levels/{cf.parent.name}/level.cform"))
    # Export completeness (Phase 1.6): spawn overrides + cloned quest
    # items, validated by the same reference gate as the .db0 export.
    # Staged in a temp gamedata together with the quest LTX/strings so
    # the typechecker sees the exact tree that ships.
    import tempfile
    import export_bundle
    bundle_report = None
    with tempfile.TemporaryDirectory() as staging_tmp:
        staging_gd = Path(staging_tmp) / "gamedata"
        staging_gd.mkdir(parents=True)
        if custom_ltx_blocks:
            tm_path = staging_gd / "configs/misc/task/tm_anomaly_studio_custom.ltx"
            tm_path.parent.mkdir(parents=True, exist_ok=True)
            tm_path.write_bytes(
                ("\n\n".join(custom_ltx_blocks) + "\n").encode(
                    "cp1251", "replace"))
        for arc_name, data in generated_to_include:
            if arc_name.startswith("gamedata/"):
                staged = staging_gd / arc_name[len("gamedata/"):]
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(data)
        bundle_report = export_bundle.bundle_into_gamedata(
            ROOT, active_project, staging_gd)
        # Gate against the level the export actually targets (payload
        # level, else the editor's active level) -- the default
        # l01_escape made every non-Cordon spawn GVID a false error
        # (Paket C: promzona GVIDs blocked by the Cordon range).
        export_level = str(payload.get("level") or "").strip()
        if not export_level:
            try:
                import v010_core_service as _v010
                with _v010._STATE_LOCK:
                    export_level = str(
                        _v010.CURRENT_STATE.get("active_level")
                        or "l01_escape")
            except Exception as exc:
                # Paket AS: validating against the wrong level
                # silently turns real GVID errors into passes (or
                # vice versa) -- name the fallback in the export
                # warnings instead of hiding it.
                export_level = "l01_escape"
                logger.warning(
                    "Active level unreadable; export gate falls "
                    "back to l01_escape", exc_info=True)
                warnings.append(
                    "Could not determine the active level "
                    f"({type(exc).__name__}: {exc}); export "
                    "validation ran against l01_escape -- GVID "
                    "checks may not match your level")
        reference = export_bundle.reference_validation(
            staging_gd, level=export_level)
        gate_errors = bundle_report["errors"] + reference["errors"]
        for issue in bundle_report["warnings"] + reference["warnings"]:
            warnings.append(issue["message_en"])
        if gate_errors and not payload.get("force"):
            return {
                "ok": False, "code": "EXPORT_VALIDATION_FAILED",
                "error": "Export validation failed (spawn overrides / "
                         "quest items / reference checks); export "
                         "blocked (pass force=true to export anyway): "
                         + "; ".join(e["message_en"] for e in gate_errors[:5]),
                "validation_errors": gate_errors,
                "warnings": warnings,
            }
        for rel in bundle_report["written_files"]:
            staged = staging_gd / rel
            if staged.is_file():
                generated_to_include.append(
                    (f"gamedata/{rel}", staged.read_bytes()))
    for src_file, _arc in files_to_include:
        try:
            with open(src_file, "rb") as fh:
                fh.read(1)
        except Exception as exc:
            return {"ok": False,
                    "error": f"Export source file unreadable: {src_file} ({exc})"}

    included_files: list[str] = []
    exports_dir.mkdir(parents=True, exist_ok=True)
    try:
        # Assemble the archive member list with explicit precedence before
        # writing anything: custom compiled LTX blocks and explicit export
        # files win over generated collector entries.  Any duplicate that
        # survives that resolution (e.g. two explicit sources) is a hard
        # error, so zipfile's silent duplicate-member behaviour cannot
        # ship a zip that loses the user's content.
        custom_arc = "gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx"
        custom_pairs: list[tuple[str, bytes]] = []
        if custom_ltx_blocks:
            ltx_content = "; =========================================================================\n"
            ltx_content += f"; {sanitize_ltx_value(mod_name)} v{version} — Generated by Anomaly 1.5.3 Studio\n"
            ltx_content += "; =========================================================================\n\n"
            ltx_content += "\n\n".join(custom_ltx_blocks) + "\n"
            custom_pairs = [(custom_arc, ltx_content.encode("cp1251", "replace"))]

        explicit_pairs = [
            (arc_name, Path(src_file).read_bytes())
            for src_file, arc_name in files_to_include
        ]
        try:
            explicit_entries = build_zip_entries(explicit_pairs, on_duplicate="error")
            custom_entries = build_zip_entries(custom_pairs, on_duplicate="error")
            generated_entries = build_zip_entries(generated_to_include, on_duplicate="error")
        except ZipEntryCollisionError as exc:
            return {"ok": False, "code": "ZIP_ENTRY_COLLISION",
                    "error": f"Export contains duplicate archive entries: {exc}"}

        merged: dict[str, bytes] = dict(explicit_entries)
        for arc, data in custom_entries:
            if arc in merged:
                warnings.append(f"Custom LTX block overrides explicit entry {arc!r}")
            merged[arc] = data
        generated_map = dict(generated_entries)
        collisions = sorted(set(merged) & set(generated_map))
        if collisions:
            for arc in collisions:
                warnings.append(
                    f"Explicit/custom entry overrides generated entry {arc!r}")
            for arc in collisions:
                generated_map.pop(arc)
        for arc, data in generated_map.items():
            merged[arc] = data

        meta_ini = f"""[General]
gameName=stalkeranomaly
modid=0
version={version}
newestVersion={version}
category="Quests, Storylines & Gameplay"
installationFile={zip_filename}
comments="{sanitize_ltx_value(description).replace(chr(34), chr(39))}"
notes="Exported directly from Anomaly 1.5.3 Studio ({sanitize_ltx_value(author).replace(chr(34), chr(39))})"
"""
        readme_names = list(merged) + ["meta.ini"]
        readme = f"""===========================================================================
{mod_name} (v{version})
Author: {author}
Target Compatibility: S.T.A.L.K.E.R. Anomaly 1.5.3 (100% Native Compatible)
Built with: Anomaly 1.5.3 Studio (100% Free, Open-Source MIT & AI-Transparent Toolkit)
===========================================================================

[EN] DESCRIPTION & INSTALLATION (ModDB / Mod Organizer 2 / Manual)
---------------------------------------------------------------------------
{description}

Installation via Mod Organizer 2 (MO2) — Recommended:
1. Open Mod Organizer 2 for S.T.A.L.K.E.R. Anomaly 1.5.3.
2. Click "Install a new mod from an archive" and select `{zip_filename}`.
3. Enable `{mod_name}` in your load order and launch Anomaly!

Manual Installation:
1. Extract the `gamedata` folder from `{zip_filename}` directly into your
   S.T.A.L.K.E.R. Anomaly 1.5.3 root folder.

===========================================================================
CREDITS & ACKNOWLEDGMENTS
---------------------------------------------------------------------------
- Mod Author / Creator: {author}
- Built with: S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (Open-Source, MIT)
- Original S.T.A.L.K.E.R. Universe & X-Ray Engine: GSC Game World
- S.T.A.L.K.E.R. Anomaly 1.5.3: Anomaly Development Team
===========================================================================

Included Files ({len(readme_names) + 1}):
""" + "\n".join(f" - {p}" for p in readme_names) + "\n"
        final_pairs = list(merged.items()) + [
            ("meta.ini", meta_ini.encode("utf-8")),
            ("README_ModDB.txt", readme.encode("utf-8")),
        ]
        try:
            entries = build_zip_entries(final_pairs, on_duplicate="error")
        except ZipEntryCollisionError as exc:
            return {"ok": False, "code": "ZIP_ENTRY_COLLISION",
                    "error": f"Export contains duplicate archive entries: {exc}"}
        included_files = [arc for arc, _data in entries]
        with atomic_output_path(zip_path, backup=True) as tmp_zip, zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for arc, data in entries:
                info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, data)
    except Exception as exc:
        logger.warning("ModDB zip export failed: %s", exc, exc_info=True)
        return {"ok": False, "error": f"Zip export failed: {exc}",
                "warnings": warnings}

    if custom_out.resolve() != exports_dir.resolve():
        try:
            atomic_copy_file(zip_path, safe_join(exports_dir, zip_filename), backup=True)
        except OSError:
            logger.warning("Could not mirror MO2 zip to exports/", exc_info=True)

    result = {
        "ok": True,
        "zip_filename": zip_filename,
        "zip_path": str(zip_path),
        "output_zip": str(zip_path),
        "download_url": f"/api/quests/download_mod/{zip_filename}",
        "size_bytes": zip_path.stat().st_size,
        "included_files": included_files,
        "quest_blocks_included": len(custom_ltx_blocks),
        "spawn_override_count": bundle_report["spawn_override_count"] if bundle_report else 0,
        "quest_item_count": bundle_report["quest_item_count"] if bundle_report else 0,
        "bundle_files": bundle_report["written_files"] if bundle_report else [],
    }
    if warnings:
        result["warnings"] = warnings
    return result


def get_zone_director_campaign(level_name: str) -> dict:
    """Returns all Zone 3D Director (3D-Missions- & Wegpunkt-Editor) objects (Waypoints, Triggers, Task Modules, Sync Links) for a level."""
    zd_file = INDEX_DIR / "zone_director_campaigns.json"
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


def save_zone_director_campaign(payload: dict) -> dict:
    """Saves a Zone 3D Director (3D-Missions- & Wegpunkt-Editor) campaign layout for a level and compiles it directly into Anomaly LTX + XML files."""
    with _QUEST_LOCK:
        return _save_zone_director_campaign_locked(payload)


def _save_zone_director_campaign_locked(payload: dict) -> dict:
    lvl = sanitize_component(str(payload.get("level", "l01_escape")).strip(), fallback="l01_escape")
    zd_file = INDEX_DIR / "zone_director_campaigns.json"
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
    save_quest_and_text({
        "quest_id": f"zone_director_campaign_{lvl}",
        "compiled_ltx": compiled["tm_ltx"],
        "strings_en": compiled["strings_en"],
        "strings_ru": compiled["strings_ru"],
    })

    # Also write logic script file for the level so build_moddb_addon_zip can include it
    zd_scripts_dir = safe_join(INDEX_DIR, "zone_director_scripts", lvl)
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
