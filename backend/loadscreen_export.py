#!/usr/bin/env python3
"""Safe loadscreen string-table export for Anomaly Studio.

X-Ray's ``CStringTable::Init`` merges every ``text/<lang>/*.xml`` file into
one global string table, and files loaded later win for duplicate ids.
That makes a partial ``ui_st_loadscreen.xml`` a hard regression: it shadows
all 103 vanilla strings (``ls_header``, ``ls_tip_number``, ``ls_tip_1`` ...
``ls_tip_101``) and raw ids show up on the loading screen.

These helpers therefore never ship a partial ``ui_st_loadscreen.xml``:

* when a complete vanilla base is available, the custom tips are merged
  into a full copy of that table (same arc, no lost strings, no duplicate
  ids inside the file);
* when no complete base can be found, the custom tips go into a separate
  ``zz_...overrides.xml`` file.  The engine still loads it alongside
  vanilla, so vanilla strings are never replaced by a partial table.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple

# Vanilla Anomaly 1.5.3 ships exactly 103 strings: ls_header,
# ls_tip_number and ls_tip_1..ls_tip_101.  Requiring every one of
# them (plus allowing extra modded ids) rejects the partial
# single-tip export that caused the P1 regression and any base that
# is missing a vanilla tip.
VANILLA_BASE_IDS = ("ls_header", "ls_tip_number",
                   *(f"ls_tip_{i}" for i in range(1, 102)))
FULL_BASE_MIN_ENTRIES = len(VANILLA_BASE_IDS)

MERGED_ARC = "gamedata/configs/text/{lang}/ui_st_loadscreen.xml"
# "zz_" sorts after ui_st_loadscreen.xml in the engine's file listing and
# makes the override intent obvious to modders.  This file is only used
# when a full base is unavailable.
OVERRIDE_ARC = (
    "gamedata/configs/text/{lang}/zz_anomaly_studio_loadscreen_overrides.xml"
)


class LoadscreenExportError(ValueError):
    """Raised when a loadscreen source cannot be exported safely."""


def parse_string_table(raw: bytes) -> Dict[str, str]:
    """Parse a string-table XML document into ordered ``id -> text``.

    Duplicate ids keep the last value, matching X-Ray's last-file-wins
    behavior for a single document.  Pass bytes so the declared encoding
    (``windows-1251`` for the vanilla files) is honored; a decoded ``str``
    is accepted only when the caller already applied the right codec.
    """
    if isinstance(raw, str):
        # Already-decoded text: drop the encoding declaration so ElementTree
        # does not re-decode the Unicode string with the stale codec.
        raw = re.sub(r"^\s*<\?xml[^>]*\?>", "", raw, count=1)
        root = ET.fromstring(raw)
    else:
        root = ET.fromstring(raw)
    if root.tag != "string_table":
        raise LoadscreenExportError(
            f"expected <string_table> root, got <{root.tag}>")
    entries: Dict[str, str] = {}
    for node in root.findall("string"):
        string_id = node.get("id")
        if string_id is None:
            continue
        text_node = node.find("text")
        text = "" if text_node is None or text_node.text is None \
            else text_node.text
        entries[string_id] = text
    return entries


def is_full_loadscreen_base(entries: Mapping[str, str]) -> bool:
    """True when *entries* look like the full vanilla loadscreen table."""
    if len(entries) < FULL_BASE_MIN_ENTRIES:
        return False
    return all(string_id in entries for string_id in VANILLA_BASE_IDS)


def _is_full_base(raw: Optional[bytes]) -> bool:
    if not raw:
        return False
    try:
        return is_full_loadscreen_base(parse_string_table(raw))
    except Exception:
        return False


def merge_loadscreen_entries(
    base_entries: Mapping[str, str],
    overrides: Mapping[str, Mapping[str, str]],
    lang: str,
) -> Dict[str, str]:
    """Return a full string table: vanilla base plus non-empty overrides.

    Base ids keep their original order; new ids are appended in sorted id
    order so repeated exports are deterministic.
    """
    merged: Dict[str, str] = dict(base_entries)
    for string_id in sorted(overrides):
        values = overrides[string_id]
        if not isinstance(values, dict):
            continue
        text = values.get(lang) or ""
        if text:
            merged[string_id] = text
    return merged


def build_override_entries(
    overrides: Mapping[str, Mapping[str, str]],
    lang: str,
) -> Dict[str, str]:
    """Return only the non-empty *lang* entries for the fallback file."""
    entries: Dict[str, str] = {}
    for string_id in sorted(overrides):
        values = overrides[string_id]
        if not isinstance(values, dict):
            continue
        text = values.get(lang) or ""
        if text:
            entries[string_id] = text
    return entries


def _xml_text(text: str) -> str:
    """Normalize line endings the way XML parsers do (CR/CRLF -> LF)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def serialize_string_table(entries: Mapping[str, str]) -> bytes:
    """Serialize an ordered string table to XML bytes.

    cp1251 matches the vanilla files; if custom text contains a character
    cp1251 cannot represent, the whole document is written as UTF-8 with a
    matching declaration instead of losing characters via replacement.
    The result is round-trip validated so invalid control characters fail
    closed instead of producing XML the engine cannot parse.
    """
    root = ET.Element("string_table")
    effective: Dict[str, str] = {}
    for string_id, text in entries.items():
        node = ET.SubElement(root, "string", {"id": string_id})
        # X-Ray Monolith hard-crashes on empty <text></text> nodes.
        value = _xml_text(text) or " "
        effective[string_id] = value
        ET.SubElement(node, "text").text = value
    try:
        body = ET.tostring(root, encoding="cp1251",
                           xml_declaration=False)
        encoding = "cp1251"
    except UnicodeEncodeError:
        body = ET.tostring(root, encoding="utf-8", xml_declaration=False)
        encoding = "utf-8"
    raw = (f'<?xml version="1.0" encoding="{encoding}"?>\n'
           .encode(encoding)) + body
    try:
        parsed = parse_string_table(raw)
    except Exception as exc:
        raise LoadscreenExportError(
            f"serialized string table is not valid XML: {exc}") from exc
    if parsed != effective:
        raise LoadscreenExportError(
            "serialized string table did not round-trip cleanly")
    return raw


def build_loadscreen_export(
    base_bytes: Optional[bytes],
    overrides: Mapping[str, Mapping[str, str]],
    lang: str,
) -> Tuple[bytes, str]:
    """Build one language's loadscreen payload.

    Returns ``(xml_bytes, mode)`` where *mode* is ``"merged"`` when a full
    vanilla base was supplied and merged, or ``"override"`` when the tips
    must ship in a separate non-shadowing file.
    """
    if _is_full_base(base_bytes):
        merged = merge_loadscreen_entries(
            parse_string_table(base_bytes), overrides, lang)
        return serialize_string_table(merged), "merged"
    entries = build_override_entries(overrides, lang)
    return serialize_string_table(entries), "override"


def _read_candidate(path: Path) -> Optional[bytes]:
    try:
        return path.read_bytes()
    except OSError:
        return None


def find_full_loadscreen_base(
    configs_dir: Path,
    game_root: Optional[str],
    lang: str,
) -> Optional[bytes]:
    """Find a complete vanilla ``ui_st_loadscreen.xml`` for *lang*.

    Checks the mounted studio configs first (the normal case: the VFS mount
    already contains the vanilla file), then loose files in the configured
    Anomaly installation.  Partial/foreign bases are rejected so they can
    never be merged as if they were the full vanilla table.
    """
    candidates = [
        Path(configs_dir) / "text" / lang / "ui_st_loadscreen.xml",
    ]
    if game_root:
        root = Path(game_root)
        candidates.extend((
            root / "gamedata" / "configs" / "text" / lang
            / "ui_st_loadscreen.xml",
            root / "configs" / "text" / lang / "ui_st_loadscreen.xml",
        ))
    for path in candidates:
        raw = _read_candidate(path)
        if _is_full_base(raw):
            return raw
    return None


def loadscreen_arc(mode: str, lang: str) -> str:
    """Return the archive member name for *mode*/*lang*."""
    if mode == "merged":
        return MERGED_ARC.format(lang=lang)
    if mode == "override":
        return OVERRIDE_ARC.format(lang=lang)
    raise LoadscreenExportError(f"unknown loadscreen mode {mode!r}")