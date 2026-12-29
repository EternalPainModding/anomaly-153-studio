"""Dialog list, graph and project-dialog persistence."""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_scope  # noqa: E402
import quest_pin_schema  # noqa: E402
import dialog_save_write  # noqa: E402
from parser_caps import glob_capped, read_text_capped  # noqa: E402
from path_security import PathTraversalError, safe_join
from quest_graph_layout import (  # noqa: E402
    apply_hierarchical_dag_layout,
    clean_stalker_color_codes,
)

logger = logging.getLogger(__name__)


def _service():
    """Resolve the live service module for shared paths/caches/overrides."""
    import quest_logic_service
    return quest_logic_service


def list_all_dialogs():
    svc = _service()
    en_st = svc.load_string_tables("eng")
    ru_st = svc.load_string_tables("rus")
    gp_dir = svc.CONFIGS / "gameplay"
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
    svc = _service()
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
    svc = _service()
    en_st = svc.load_string_tables("eng")
    ru_st = svc.load_string_tables("rus")
    gp_dir = svc.CONFIGS / "gameplay"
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
    svc = _service()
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
    write_error = None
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
        proj_gd = safe_join(svc.ROOT / "projects", active_project, "gamedata")
        write_error = dialog_save_write.write_dialog_bundle(
            dialog_bundle.get("files") or {}, proj_gd)
    except Exception as exc:
        logger.warning("Dialog bundle build/write for %s failed: %s",
                       dialog_id, exc, exc_info=True)
        write_error = {"ok": False, "code": "DIALOG_BUNDLE_FAILED",
                       "error": str(exc)}
    base = {"dialog_id": dialog_id, "project": active_project,
            "phrase_count": len(nodes),
            "dialog_bundle_ok": bool(dialog_bundle and dialog_bundle.get("ok"))}
    if write_error is not None:
        return {**base, "ok": False,
                "error": write_error.get("error") or "Dialog bundle write failed",
                "code": write_error.get("code", "DIALOG_WRITE_FAILED")}
    svc._invalidate_config_index_cache("dialog save")

    return {**base, "ok": True}
