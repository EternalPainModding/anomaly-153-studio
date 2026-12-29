#!/usr/bin/env python3
"""
backend/export_db0_string_table.py — X-Ray string-table helpers for the .db0 export.

Extracted from backend/export_db0.py (R1 monolith split).  Behaviour is
unchanged: same helpers, same regex, same XML escaping, same return shapes.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from path_security import escape_xml_attr, escape_xml_text

# X-Ray Monolith CStringTable::Load hard-crashes on empty <text></text> nodes.
_EMPTY_TEXT_RE = re.compile(r"<text>\s*</text>", re.IGNORECASE)


def _nonempty_xml_string_text(value: Any, *fallbacks: Any) -> str:
    """Return stripped text for a string-table <text> node; never whitespace-only."""
    if value is not None:
        text = str(value).strip()
        if text:
            return text
    for fb in fallbacks:
        if fb is None:
            continue
        text = str(fb).strip()
        if text:
            return text
    return " "


def quest_string_table_entries(
    quest_tid: str,
    tdata: Dict[str, Any],
    lang: str,
) -> List[tuple[str, str]]:
    """Resolve quest title/descr string ids and non-empty texts for *lang*."""
    t_id = str(tdata.get("title_id") or f"{quest_tid}_title")
    d_id = str(tdata.get("descr_id") or f"{quest_tid}_descr")
    if lang == "rus":
        title = _nonempty_xml_string_text(
            tdata.get("title_ru"),
            tdata.get("title_en"),
            tdata.get("title_text"),
            quest_tid,
        )
        title_en = _nonempty_xml_string_text(
            tdata.get("title_en"), tdata.get("title_text"), quest_tid)
        descr = _nonempty_xml_string_text(
            tdata.get("descr_ru"),
            tdata.get("descr_en"),
            tdata.get("descr_text"),
            title,
            title_en,
            quest_tid,
        )
    else:
        title = _nonempty_xml_string_text(
            tdata.get("title_en"), tdata.get("title_text"), quest_tid)
        descr = _nonempty_xml_string_text(
            tdata.get("descr_en"),
            tdata.get("descr_text"),
            title,
            quest_tid,
        )
    return [(t_id, title), (d_id, descr)]


def append_string_table_xml_lines(
    xml_lines: List[str],
    string_id: str,
    text_value: str,
    *,
    indent: str = "  ",
) -> None:
    """Append one <string> row; *text_value* is coerced to non-empty."""
    safe_text = _nonempty_xml_string_text(text_value, string_id)
    xml_lines.append(
        f'{indent}<string id="{escape_xml_attr(string_id)}">'
        f"<text>{escape_xml_text(safe_text)}</text></string>"
    )


def string_table_xml_has_empty_text_nodes(xml_text: str) -> bool:
    """True when *xml_text* contains whitespace-only <text></text> (X-Ray crash)."""
    return _EMPTY_TEXT_RE.search(xml_text) is not None


def is_exportable_string_id(value: Any) -> bool:
    """True when *value* is safe to use as a string-table id/fallback.

    Rejects blank ids and XML 1.0 forbidden control characters (NUL and
    other C0 controls except tab/LF/CR).  Such ids cannot be represented
    in valid XML; emitting them would produce a corrupt string table (or
    an invalid document) instead of a clear export error.
    """
    text = value if isinstance(value, str) else str(value)
    if not text.strip():
        return False
    return all(ord(ch) >= 0x20 or ch in "\t\n\r" for ch in text)