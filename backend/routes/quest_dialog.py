"""Quest/dialog route group (M2.2 slice 2).

Owns: GET /api/quests/graph, /api/quests/campaign/<file>,
      /api/quests/dialog/<id>, /api/loadscreen_tips and
      POST /api/quests/graph, /api/quests/graph/reset,
      /api/quests/validate_graph, /api/quests/save_node,
      /api/quests/save, /api/quests/export_mod,
      /api/quests/clone_item, /api/save_loadscreen_tip.

Logic is delegated to ``v010_core_service`` (graph persistence and
quest/dialog graph validation), ``quest_logic_service`` (campaign and
dialog graphs, quest/node saves, loadscreen tips, mod zip export) and
``quest_item_cloner_service`` (quest item cloning).  Each handler sends
its own JSON response via the request ``handler`` and returns ``True``
when the route was handled; unknown paths return ``False`` so
``server.py`` can fall through to its own chains.

``quest_item_cloner_service`` is optional: when it cannot be imported
the clone route reports an honest 503 instead of crashing, mirroring
``server.py``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import unquote

from path_security import sanitize_component
from eden_zone_validation import send_eden_get, send_eden_save
from studio_context import ROOT, STUDIO_DIR
import autosave_service
import export_service
import v010_core_service
import spawn_data_service

try:  # optional service; absent installations degrade to an honest 503
    import spawn_catalog_service
except Exception:  # pragma: no cover - depends on the mounted install
    spawn_catalog_service = None


def _quest_logic_service():
    """quest_logic_service lives in server.py; fetched lazily so tests that
    patch ``server.quest_logic_service`` take effect (server.py imports this
    package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.quest_logic_service


def _xray_typechecker_service():
    """xray_typechecker_service lives in server.py; fetched lazily so tests
    that patch ``server.xray_typechecker_service`` take effect."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.xray_typechecker_service


def _story_campaign_presets_service():
    """story_campaign_presets_service lives in server.py; fetched lazily so
    tests that patch ``server.story_campaign_presets_service`` take effect."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.story_campaign_presets_service


try:  # optional service; absent installations degrade to an honest 503
    import quest_item_cloner_service
except Exception:  # pragma: no cover - depends on the mounted install
    quest_item_cloner_service = None


# Arrays accepted by the quest validator.  Enrichment fields are
# optional (absent/None means not supplied); the graph arrays are
# required.  A bare scalar/string is a client bug; rejecting it here
# keeps the public endpoint honest (400) instead of letting the
# validator iterate it and either crash (500) or resolve
# single-character ids from a string (false OK).
_VALIDATION_LIST_FIELDS = (
    "placed_objects",
    "spawn_refs",
    "external_info_producers",
    "refs_complete_kinds",
    # The graph itself must be arrays.  A scalar/string here used to
    # become an empty graph and report ok=True.
    "nodes",
    "edges",
)


def _invalid_validation_list_fields(body: Dict[str, Any]) -> List[str]:
    bad = []
    for key in _VALIDATION_LIST_FIELDS:
        value = body.get(key)
        if value is None:
            continue
        if not isinstance(value, (list, tuple, set)):
            bad.append(key)
    return bad


def handle_get(handler, path, qs) -> bool:
    if path == "/api/quests/graph":
        # Paket L: persisted whole quest/dialog graph of the active project
        # (found:false = none saved yet, corrupt entries are an honest 409).
        handler.send_service_json(
            autosave_service.load_graph_payload(
                qs.get("kind", ["quest"])[0],
                qs.get("graph_id", ["custom"])[0],
                project=qs.get("project", [None])[0],
            )
        )
        return True

    if path.startswith("/api/quests/campaign/"):
        fname = unquote(path.split("/api/quests/campaign/")[1])
        handler.send_service_json(_quest_logic_service().build_campaign_graph(fname))
        return True

    if path.startswith("/api/quests/dialog/"):
        did = unquote(path.split("/api/quests/dialog/")[1])
        handler.send_service_json(_quest_logic_service().get_dialog_graph(did))
        return True

    if path == "/api/loadscreen_tips":
        handler.send_json({"tips": _quest_logic_service().get_loadscreen_tips()})
        return True

    # ---- M3.1: quest overview + preset route group (delegated from server.py) ----
    if path == "/api/quests/item_templates":
        if quest_item_cloner_service is None:
            handler.send_json(
                {"ok": False, "error": "quest_item_cloner_service not loaded"}, 503)
            return True
        handler.send_json(quest_item_cloner_service.get_vanilla_quest_item_templates())
        return True

    if path == "/api/quests/custom_items":
        if quest_item_cloner_service is None:
            handler.send_json(
                {"ok": False, "error": "quest_item_cloner_service not loaded"}, 503)
            return True
        handler.send_json(quest_item_cloner_service.list_custom_quest_items())
        return True

    if path == "/api/spawns/catalog":
        if spawn_catalog_service is None or not hasattr(
                spawn_catalog_service, "get_verified_spawn_catalog"):
            handler.send_json(
                {"ok": False, "error": "spawn_catalog_service not loaded"}, 503)
            return True
        cat = qs.get("category", [None])[0]
        q = qs.get("q", [""])[0]
        handler.send_json(
            spawn_catalog_service.get_verified_spawn_catalog(
                category=cat, query=q))
        return True

    if path == "/api/quests/campaign_templates":
        scp = _story_campaign_presets_service()
        if scp is None or not hasattr(scp, "get_quest_campaign_templates"):
            handler.send_json(
                {"ok": False, "error": "story_campaign_presets_service not loaded"}, 503)
            return True
        handler.send_json(scp.get_quest_campaign_templates())
        return True

    if path == "/api/quests/overview":
        qls = _quest_logic_service()
        if qls is None:
            handler.send_json({"ok": False, "error": "quest_logic_service not loaded"}, 503)
            return True
        t_data = qls.parse_all_tm_tasks()
        dlgs = qls.list_all_dialogs()
        tips = qls.get_loadscreen_tips()
        camps = [
            {"file": k, "label": v["label"], "count": v["count"]}
            for k, v in t_data["campaigns"].items()
        ]
        base_available = bool(camps or dlgs)
        handler.send_json({
            "ok": True,
            "campaigns": camps,
            "total_tasks": len(t_data["tasks"]),
            "dialogs": dlgs[:250],
            "dialogs_returned": min(len(dlgs), 250),
            "total_dialogs": len(dlgs),
            "loadscreen_tips": tips,
            "base_data_available": base_available,
            "message_en": None if base_available else (
                "No base-game quest/dialog configs found. "
                "Set the Anomaly installation path in Settings "
                "(addon-only data has no tm_*.ltx / dialogs*.xml)."
            ),
        })
        return True

    if path.startswith("/api/quests/download_mod/"):
        zname = sanitize_component(
            Path(unquote(path.split("/api/quests/download_mod/")[1])).name)
        zpath = ROOT / "exports" / zname
        if zpath.is_file():
            raw = zpath.read_bytes()
            handler.send_response(200)
            handler.send_header("Content-Type", "application/zip")
            handler.send_header(
                "Content-Disposition", f'attachment; filename="{zname}"')
            handler.send_header("Content-Length", str(len(raw)))
            handler.end_headers()
            handler.wfile.write(raw)
            return True
        handler.send_json({"ok": False, "error": "Archive not found"}, 404)
        return True

    if path.startswith("/api/eden/"):
        lvl = unquote(path.split("/api/eden/")[1])
        return send_eden_get(handler, lvl, lambda: _quest_logic_service().get_eden_campaign(lvl))

    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/quests/graph":
        # Paket L: persist the whole authoring graph (kinds, positions,
        # typed wires, provenance) per project.
        handler.send_service_json(autosave_service.save_graph_payload(body))
        return True

    if path == "/api/quests/graph/reset":
        # Paket M: explicitly remove one persisted graph (confirm
        # required, .bak + backend undo).
        handler.send_service_json(autosave_service.reset_graph_payload(body))
        return True

    if path == "/api/quests/validate_graph":
        # Reject malformed enrichment arrays before any registry
        # work: they used to reach the validator and raise TypeError
        # -> HTTP 500 (or, for a string placed_objects, silently
        # resolve single-character ids and report a false OK).
        bad = _invalid_validation_list_fields(body)
        if bad:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_VALIDATION_PAYLOAD",
                    "error": ("'placed_objects', 'spawn_refs', "
                              "'external_info_producers', "
                              "'refs_complete_kinds', 'nodes' and 'edges' "
                              "must be JSON arrays; "
                              f"invalid: {', '.join(bad)}"),
                },
                400,
            )
            return True
        # Paket H: enrich with the cross-level all.spawn reference
        # registry unless the caller supplied its own registry or
        # opted out (use_spawn_registry: false).
        body = spawn_data_service.enrich_validation_payload(body)
        handler.send_json(v010_core_service.validate_quest_or_dialog_graph(body))
        return True

    if path == "/api/quests/save_node":
        handler.send_service_json(_quest_logic_service().save_quest_and_text(body))
        return True

    if path == "/api/quests/dialog/save":
        handler.send_service_json(_quest_logic_service().save_project_dialog(body))
        return True

    if path == "/api/quests/save":
        # Dialog-phrase inspector (studio_pro_tabs.js) posts the whole
        # dialog node; map it onto the existing save path instead of
        # 404ing (B03).  Require an identity so an empty payload can
        # never report a fake success.
        if not any(
            isinstance(body.get(k), str) and body.get(k).strip()
            for k in ("task_id", "title_id", "descr_id")
        ):
            handler.send_json(
                {
                    "ok": False,
                    "code": "BAD_REQUEST",
                    "error": "Dialog/quest save needs task_id, title_id or descr_id",
                },
                400,
            )
            return True
        res = _quest_logic_service().save_quest_and_text(body)
        if not isinstance(res, dict):
            res = {"ok": False, "error": "Save handler returned no result"}
        handler.send_json(res, 200 if res.get("ok") else 400)
        return True

    if path == "/api/quests/export_mod":
        # M3.5: unified pre-flight gate — same as /api/export_db0 so broken
        # quest graphs or FAIL/LVL_MISSING spawns never become a MO2 .zip.
        pre = export_service.run_preflight_check(body)
        if not pre.get("ok"):
            handler.send_json(pre, 400)
            return True
        # Paket R audit: failures used to return HTTP 200 with
        # ok:false; report the honest status like export_db0.
        res = _quest_logic_service().build_moddb_addon_zip(body)
        handler.send_json(
            res, 200 if res.get("ok") else int(res.get("http_status") or 400))
        return True

    if path == "/api/quests/clone_item":
        if quest_item_cloner_service is None:
            handler.send_json(
                {"ok": False, "error": "quest_item_cloner_service not loaded"}, 503)
            return True
        # Field-name normalization mirrors server.py so older frontend
        # builds keep working.
        if "new_section" in body and "section_id" not in body:
            body["section_id"] = body["new_section"]
        bsec = body.get("base_section") or body.get("template_id") or "device_pda_1"
        if "template_id" not in body:
            body["template_id"] = bsec
        if "inv_name" in body and "name_en" not in body:
            body["name_en"] = body["inv_name"]
            body["name_de"] = body["inv_name"]
        if "description" in body and "descr_en" not in body:
            body["descr_en"] = body["description"]
            body["descr_de"] = body["description"]
        res = quest_item_cloner_service.clone_quest_item_to_ltx(body)
        status = 400 if isinstance(res, dict) and (
            res.get("code") == "INVALID_INPUT" or res.get("ok") is False) else 200
        handler.send_json(res, status)
        return True

    if path == "/api/quests/instantiate_template":
        scp = _story_campaign_presets_service()
        if scp is None or not hasattr(scp, "instantiate_quest_template"):
            handler.send_json(
                {"ok": False, "error": "story_campaign_presets_service not loaded"}, 503)
            return True
        handler.send_service_json(scp.instantiate_quest_template(body))
        return True

    if path in ("/api/quests/save_template", "/api/quest_templates/save_custom"):
        scp = _story_campaign_presets_service()
        if scp is None or not hasattr(scp, "save_custom_template"):
            handler.send_json(
                {"ok": False, "error": "story_campaign_presets_service not loaded"}, 503)
            return True
        handler.send_service_json(scp.save_custom_template(body))
        return True

    if path == "/api/save_loadscreen_tip":
        handler.send_service_json(_quest_logic_service().save_loadscreen_tip(body))
        return True

    if path == "/api/quests/typecheck":
        # Wave 1: same VFS-backed engine as POST /api/preflight (Tab 5).
        res = export_service.run_preflight_check(body)
        handler.send_json(res, 200)
        return True

    if path == "/api/eden/save":
        return send_eden_save(
            handler, _quest_logic_service().save_eden_campaign(body))

    return False
