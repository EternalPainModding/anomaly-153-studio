"""Loadscreen tip listing and writes."""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_scope  # noqa: E402
from atomic_io import atomic_write_bytes, atomic_write_text
from parser_caps import read_text_capped
from path_security import (  # noqa: E402
    escape_xml_attr,
    escape_xml_text,
    validate_identifier,
)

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
    svc = _service()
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

    custom_ls = svc.INDEX_DIR / "loadscreen_custom.json"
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
        xf = svc.CONFIGS / "text" / lang / "ui_st_loadscreen.xml"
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
