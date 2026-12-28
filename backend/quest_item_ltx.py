"""LTX/DLTX/string-table rendering and quest-item cloning.

Extracted from ``quest_item_cloner_service.py``.  Owns the block
renderers and ``clone_quest_item_to_ltx``; storage/constants live in
``quest_item_store`` and payload coercion in
``quest_item_validation``.  The monolith facade re-exports every name
here.  Gamedata bundling lives in ``quest_item_bundle``.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape

from path_security import sanitize_ltx_value  # noqa: E402

import quest_item_store as _store  # noqa: E402
import project_scope  # noqa: E402
from quest_item_templates import get_vanilla_quest_item_templates  # noqa: E402
from quest_item_validation import (  # noqa: E402
    _PayloadError,
    _coerce_bool,
    _coerce_float,
    _coerce_int,
    _coerce_text,
    _sanitize_section_id,
)


def _render_item_ltx_block(item: dict) -> str:
    sec = _sanitize_section_id(str(item["section_id"]))
    parent = _sanitize_section_id(str(item.get("parent_section", "tch_quest")))
    quest_flag = "true" if item.get("quest_item", True) else "false"
    trade_flag = "true" if item.get("can_trade", False) else "false"
    lines = [
        f"; --- Custom Quest Item: {sanitize_ltx_value(item.get('name_en') or sec)} (Template: {sanitize_ltx_value(item.get('template_id'))}) ---",
        f"[{sec}]:{parent}",
        f'$spawn                                   = "quest_items\\{sec}"',
        f"kind                                     = {sanitize_ltx_value(item.get('kind', 'i_quest'))}",
        f"visual                                   = {sanitize_ltx_value(item['visual'])}",
        f"story_id                                 = {sanitize_ltx_value(item.get('story_id', sec))}",
        f"quest_item                               = {quest_flag}",
        f"can_trade                                = {trade_flag}",
        f"inv_weight                               = {float(item.get('weight', 1.0)):.2f}",
        f"cost                                     = {int(item.get('cost', 0))}",
        f"inv_grid_width                           = {int(item['inv_grid_width'])}",
        f"inv_grid_height                          = {int(item['inv_grid_height'])}",
        f"inv_grid_x                               = {int(item['inv_grid_x'])}",
        f"inv_grid_y                               = {int(item['inv_grid_y'])}",
        f"inv_name                                 = {sanitize_ltx_value(item['inv_name'])}",
        f"inv_name_short                           = {sanitize_ltx_value(item['inv_name_short'])}",
        f"description                              = {sanitize_ltx_value(item['description'])}",
    ]
    return "\n".join(lines)


def _render_item_dltx_block(item: dict) -> str:
    sec = _sanitize_section_id(str(item["section_id"]))
    parent = _sanitize_section_id(str(item.get("parent_section", "tch_quest")))
    quest_flag = "true" if item.get("quest_item", True) else "false"
    trade_flag = "true" if item.get("can_trade", False) else "false"
    lines = [
        f"; --- DLTX Override/Autoload for [{sec}] ---",
        f"![{sec}]",
        f"@[{sec}]:{parent}",
        f'$spawn                                   = "quest_items\\{sec}"',
        f"kind                                     = {sanitize_ltx_value(item.get('kind', 'i_quest'))}",
        f"visual                                   = {sanitize_ltx_value(item['visual'])}",
        f"story_id                                 = {sanitize_ltx_value(item.get('story_id', sec))}",
        f"quest_item                               = {quest_flag}",
        f"can_trade                                = {trade_flag}",
        f"inv_weight                               = {float(item.get('weight', 1.0)):.2f}",
        f"cost                                     = {int(item.get('cost', 0))}",
        f"inv_grid_width                           = {int(item['inv_grid_width'])}",
        f"inv_grid_height                          = {int(item['inv_grid_height'])}",
        f"inv_grid_x                               = {int(item['inv_grid_x'])}",
        f"inv_grid_y                               = {int(item['inv_grid_y'])}",
        f"inv_name                                 = {sanitize_ltx_value(item['inv_name'])}",
        f"inv_name_short                           = {sanitize_ltx_value(item['inv_name_short'])}",
        f"description                              = {sanitize_ltx_value(item['description'])}",
    ]
    return "\n".join(lines)


def _render_item_string_xml(item: dict, lang: str = "eng") -> str:
    if lang == "rus":
        title = item.get("name_ru") or item.get("name_en") or item["section_id"]
        descr = item.get("descr_ru") or item.get("descr_en") or ""
    elif lang == "ger" or lang == "de":
        title = item.get("name_de") or item.get("name_en") or item["section_id"]
        descr = item.get("descr_de") or item.get("descr_en") or ""
    else:
        title = item.get("name_en") or item.get("name_de") or item["section_id"]
        descr = item.get("descr_en") or item.get("descr_de") or ""
    return (
        f'  <string id="{xml_escape(str(item["inv_name"]), {chr(34): "&quot;"})}">\n'
        f"    <text>{xml_escape(str(title))}</text>\n"
        f"  </string>\n"
        f'  <string id="{xml_escape(str(item["description"]), {chr(34): "&quot;"})}">\n'
        f"    <text>{xml_escape(str(descr))}</text>\n"
        f"  </string>"
    )


def clone_quest_item_to_ltx(payload: dict) -> dict:
    """
    Clones a custom quest item from one of the 5 verified Base-Anomaly templates (:tch_quest),
    generates its LTX block, DLTX block, and string-table XML snippets, persists it in
    index/custom_quest_items.json, and optionally bundles into gamedata_dir.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "code": "INVALID_INPUT",
                "error": "payload must be a dict"}

    try:
        raw_sec = None
        sec_key = "section_id"
        for key in ("section_id", "id", "section"):
            if key in payload and payload[key] is not None:
                raw_sec = payload[key]
                sec_key = key
                break
        if raw_sec is None or (isinstance(raw_sec, str)
                               and not raw_sec.strip()):
            return {"ok": False, "code": "INVALID_INPUT",
                    "field": "section_id",
                    "error": "section_id is required"}
        if not isinstance(raw_sec, str):
            raise _PayloadError(
                sec_key,
                f"expected a string, got {type(raw_sec).__name__}")
        section_id = _sanitize_section_id(raw_sec)

        templates_info = get_vanilla_quest_item_templates()
        by_id = templates_info["by_id"]
        template_id = _coerce_text(
            payload, ("template_id", "template"), "safe_container",
            max_len=128).strip()
        if not template_id:
            template_id = "safe_container"
        if template_id == "pda_quest":
            template_id = "safe_container"
        if template_id not in by_id:
            return {
                "ok": False,
                "code": "INVALID_INPUT",
                "field": "template_id",
                "error": f"Unknown template_id '{template_id}'. Valid templates: {list(by_id.keys())}",
            }

        tpl = by_id[template_id]

        name_en = _coerce_text(
            payload, ("name_en", "title_en", "title", "name"),
            tpl["label_en"])
        name_de = _coerce_text(
            payload, ("name_de", "title_de"), name_en)
        name_ru = _coerce_text(
            payload, ("name_ru", "title_ru"), name_en)

        descr_en = _coerce_text(
            payload,
            ("descr_en", "description_en", "description", "descr"),
            tpl["descr_en"])
        descr_de = _coerce_text(
            payload, ("descr_de", "description_de"), descr_en)
        descr_ru = _coerce_text(
            payload, ("descr_ru", "description_ru"), descr_en)

        weight = _coerce_float(
            payload, ("weight", "inv_weight"), tpl["default_weight"],
            minimum=0.0, maximum=1_000_000.0)
        cost = _coerce_int(
            payload, "cost", tpl["default_cost"],
            minimum=0, maximum=1_000_000_000)
        inv_grid_width = _coerce_int(
            payload, "inv_grid_width", tpl["inv_grid_width"],
            minimum=1, maximum=64)
        inv_grid_height = _coerce_int(
            payload, "inv_grid_height", tpl["inv_grid_height"],
            minimum=1, maximum=64)
        inv_grid_x = _coerce_int(
            payload, "inv_grid_x", tpl["inv_grid_x"],
            minimum=0, maximum=64)
        inv_grid_y = _coerce_int(
            payload, "inv_grid_y", tpl["inv_grid_y"],
            minimum=0, maximum=64)

        story_id = _sanitize_section_id(
            _coerce_text(payload, "story_id", section_id, max_len=128))
        quest_item = _coerce_bool(payload, "quest_item", True)
        can_trade = _coerce_bool(payload, "can_trade", False)

        inv_name = _coerce_text(
            payload, "inv_name", f"st_{section_id}_name", max_len=256)
        inv_name_short = _coerce_text(
            payload, "inv_name_short", inv_name, max_len=256)
        description_id = _coerce_text(
            payload, "description_id", f"st_{section_id}_descr",
            max_len=256)
        parent_section = _sanitize_section_id(_coerce_text(
            payload, "parent_section", tpl["parent_section"], max_len=128))
    except _PayloadError as exc:
        return {
            "ok": False,
            "code": "INVALID_INPUT",
            "field": exc.field,
            "error": str(exc),
        }

    item_record = {
        "section_id": section_id,
        "template_id": template_id,
        "parent_section": parent_section,
        "visual": tpl["visual"],
        "mesh_rel_posix": tpl["mesh_rel_posix"],
        "mesh_source_path": tpl["mesh_source_path"],
        "mesh_exists": tpl["mesh_exists"],
        "kind": tpl.get("kind", "i_quest"),
        "story_id": story_id,
        "quest_item": quest_item,
        "can_trade": can_trade,
        "weight": round(weight, 3),
        "cost": cost,
        "inv_grid_width": inv_grid_width,
        "inv_grid_height": inv_grid_height,
        "inv_grid_x": inv_grid_x,
        "inv_grid_y": inv_grid_y,
        "inv_name": inv_name,
        "inv_name_short": inv_name_short,
        "description": description_id,
        "name_en": name_en,
        "name_de": name_de,
        "name_ru": name_ru,
        "descr_en": descr_en,
        "descr_de": descr_de,
        "descr_ru": descr_ru,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    ltx_block = _render_item_ltx_block(item_record)
    dltx_block = _render_item_dltx_block(item_record)
    xml_snippet_en = _render_item_string_xml(item_record, "eng")
    xml_snippet_ru = _render_item_string_xml(item_record, "rus")

    item_record["ltx_block"] = ltx_block
    item_record["dltx_block"] = dltx_block
    item_record["string_xml_en"] = xml_snippet_en
    item_record["string_xml_ru"] = xml_snippet_ru

    active_project = project_scope.active_project_id()
    item_record[project_scope.PROJECT_TAG] = active_project
    with _store._ITEMS_LOCK:
        items, store_warning, store_corrupt = _store._load_stored_items_status()
        if store_corrupt:
            return {"ok": False, "code": "CUSTOM_QUEST_ITEMS_CORRUPT",
                    "error": store_warning + "; nothing was cloned"}
        if any(isinstance(it, dict)
               and project_scope.entry_project(it) is None for it in items):
            project_scope.backup_before_migration(_store.CUSTOM_QUEST_ITEMS_PATH)
            project_scope.migrate_legacy_entries(items, active_project)
        replaced = False
        for idx, existing in enumerate(items):
            if not isinstance(existing, dict):
                continue
            if (existing.get("section_id") == section_id
                    and project_scope.entry_project(existing) == active_project):
                items[idx] = item_record
                replaced = True
                break
        if not replaced:
            items.append(item_record)
        index_path = _store._save_stored_items(items)
        scoped_for_bundle = [
            it for it in project_scope.scoped_list(items, active_project)
            if isinstance(it, dict)
        ]

    bundle_result = None
    gamedata_dir = payload.get("gamedata_dir")
    if gamedata_dir:
        # Lazy import: quest_item_bundle owns the writer (avoids a cycle).
        from quest_item_bundle import bundle_quest_items_into_gamedata
        bundle_result = bundle_quest_items_into_gamedata(
            gamedata_dir, items=scoped_for_bundle,
            project_id=active_project)
    return {
        "ok": bundle_result is None or bool(bundle_result.get("ok")),
        "section_id": section_id,
        "template_id": template_id,
        "parent_section": item_record["parent_section"],
        "visual": item_record["visual"],
        "mesh_exists": item_record["mesh_exists"],
        "replaced": replaced,
        "item": item_record,
        "ltx_block": ltx_block,
        "dltx_block": dltx_block,
        "string_xml_en": xml_snippet_en,
        "string_xml_ru": xml_snippet_ru,
        "index_path": index_path,
        "store_warning": store_warning,
        "total_custom_items": len(items),
        "bundle": bundle_result,
        "error": None if bundle_result is None or bundle_result.get("ok") else (bundle_result.get("error") or "Bundling into gamedata failed; see bundle.missing_meshes"),
    }
