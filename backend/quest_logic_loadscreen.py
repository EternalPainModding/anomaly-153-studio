"""Loadscreen tip listing and writes."""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_scope  # noqa: E402
from parser_caps import read_text_capped

logger = logging.getLogger(__name__)


def _service():
    """Resolve the live service module for shared paths."""
    import quest_logic_service
    return quest_logic_service


def get_loadscreen_tips():
    """Returns all loading screen header + tips (ls_header, ls_tip_number, ls_tip_1..100+) in ENG and RUS."""
    svc = _service()
    en_file = svc.CONFIGS / "text" / "eng" / "ui_st_loadscreen.xml"
    ru_file = svc.CONFIGS / "text" / "rus" / "ui_st_loadscreen.xml"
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
    custom_ls = svc.INDEX_DIR / "loadscreen_custom.json"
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
    # The shared quest lock lives on the service module; acquire it there so
    # a standalone call serializes against other quest override writers.
    svc = _service()
    with svc._QUEST_LOCK:
        return _save_loadscreen_tip_locked(payload)


def _save_loadscreen_tip_locked(payload: dict):
    """Validate, then commit the override index and both XMLs together.

    Strict cp1251 encoding and rollback-on-failure live in
    quest_logic_loadscreen_write so an unencodable character can never
    reach the game XML with a silent "?" or a ok=True result.
    """
    from quest_logic_loadscreen_write import (
        prepare_tip, write_tip_transactionally,
    )

    prepared = prepare_tip(_service(), payload)
    if not prepared.get("ok"):
        return prepared
    result = write_tip_transactionally(
        _service().INDEX_DIR / "loadscreen_custom.json",
        prepared["custom_json"], prepared["payloads"],
    )
    if result.get("ok"):
        result.update({k: prepared[k] for k in ("id", "eng", "rus")})
    return result
