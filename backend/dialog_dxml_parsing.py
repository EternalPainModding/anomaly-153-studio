"""Parsing and normalization for crash-proof dialog bundles.

This module owns all input normalization: string-table ids, slug/level
resolution, loading base string tables, and the CPhraseDialog graph
normalization (root phrase id 0, resolved ``<next>`` targets, and string
registration).  Rendering and verification live in their own modules.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from parser_caps import glob_capped, read_text_capped
from path_security import xml_safe_text

from dialog_dxml_constants import (
    _IDENTIFIER_RX,
    _LEVEL_PREFIX_RX,
    _SLUG_CLEAN_RX,
    _STRING_ID_MAX,
    LEVEL_SHORT_FALLBACKS,
    LEVEL_TO_SHORT_MAP,
)

logger = logging.getLogger(__name__)


def _nonempty_text(value: object, *fallbacks: object) -> str:
    """Return stripped XML-legal text; never blank (X-Ray crash guard)."""
    for candidate in (value, *fallbacks):
        if candidate is None:
            continue
        text = xml_safe_text(candidate).strip()
        if text:
            return text
    return " "


def _valid_string_id(value: object) -> str:
    """Reduce *value* to a legal X-Ray string-table id (never blank)."""
    text = xml_safe_text(value).strip()
    if text and len(text) <= _STRING_ID_MAX and _IDENTIFIER_RX.match(text):
        return text
    cleaned = _SLUG_CLEAN_RX.sub("_", text.lower()).strip("_")
    if not cleaned:
        cleaned = "st_dialog"
    return cleaned[:_STRING_ID_MAX].rstrip("_") or "st_dialog"


def _as_str_list(val: Any) -> List[str]:
    """Normalize a string, iterable of strings, or comma/semicolon-separated value into a clean list."""
    if val is None:
        return []
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return []
        if "," in s and "(" not in s:
            return [item.strip() for item in s.split(",") if item.strip()]
        return [s]
    if isinstance(val, (list, tuple, set)):
        out: List[str] = []
        for item in val:
            out.extend(_as_str_list(item))
        return out
    s = str(val).strip()
    return [s] if s else []


def sanitize_mod_slug(raw_slug: Optional[str], default: str = "anomaly_studio_custom") -> str:
    """Normalize a mod/bundle slug for `dialogs_<mod_slug>.xml` and `st_dialogs_<mod_slug>.xml`."""
    s = (raw_slug or "").strip().lower()
    for prefix in ("st_dialogs_", "dialogs_", "st_"):
        if s.startswith(prefix) and len(s) > len(prefix):
            s = s[len(prefix) :]
    if s.endswith(".xml"):
        s = s[:-4]
    s = _SLUG_CLEAN_RX.sub("_", s).strip("_")
    return s or default


def resolve_level_short(
    level_name: Optional[str],
    unpacked_gameplay_dir: Optional[Path] = None,
    explicit_level_short: Optional[str] = None,
) -> str:
    """
    Resolve an Anomaly 1.5.3 level name (e.g. `l01_escape`) to its `dialogs_<level_short>.xml` stem
    (e.g. `escape`). Checks `unpacked_gameplay_dir` when available to pick an existing file stem.
    """
    if explicit_level_short:
        clean_explicit = _SLUG_CLEAN_RX.sub("_", explicit_level_short.strip().lower()).strip("_")
        if clean_explicit.startswith("dialogs_"):
            clean_explicit = clean_explicit[len("dialogs_") :]
        if clean_explicit.endswith("_xml"):
            clean_explicit = clean_explicit[:-4]
        if clean_explicit:
            return clean_explicit

    raw = (level_name or "l01_escape").strip().lower()
    if ":" in raw:
        raw = raw.split(":", 1)[1].strip()
    if raw.startswith("dialogs_") and raw.endswith(".xml"):
        raw = raw[len("dialogs_") : -4]
    # The stem becomes part of file names (dialogs_<stem>.xml) on both
    # the read and the write side: reduce it to a plain slug so a
    # crafted level name ("../../evil") can never traverse.
    raw = _SLUG_CLEAN_RX.sub("_", raw).strip("_") or "l01_escape"

    primary = LEVEL_TO_SHORT_MAP.get(raw)
    if not primary:
        stripped = _LEVEL_PREFIX_RX.sub("", raw)
        primary = LEVEL_TO_SHORT_MAP.get(stripped, stripped or "escape")
    primary = _SLUG_CLEAN_RX.sub("_", primary).strip("_") or "escape"

    if unpacked_gameplay_dir and unpacked_gameplay_dir.is_dir():
        candidates = LEVEL_SHORT_FALLBACKS.get(primary, [primary])
        if raw not in candidates:
            candidates = [primary, _LEVEL_PREFIX_RX.sub("", raw), raw]
        for cand in candidates:
            cand = _SLUG_CLEAN_RX.sub("_", cand).strip("_")
            if cand and (unpacked_gameplay_dir / f"dialogs_{cand}.xml").is_file():
                return cand

    return primary


def _looks_like_string_id(value: str) -> bool:
    """Return True if `value` is a valid X-Ray string-table identifier rather than prose text."""
    s = (value or "").strip()
    if not s or len(s) > 96:
        return False
    if any(ch.isspace() for ch in s):
        return False
    return bool(_IDENTIFIER_RX.match(s))


def _load_base_string_table_lookup(root_dir: Path) -> Dict[str, Dict[str, str]]:
    """Load existing string IDs from unpacked configs if available for fallback resolution."""
    result: Dict[str, Dict[str, str]] = {"eng": {}, "rus": {}}
    rx = re.compile(r'<string\s+id="([^"]{1,256})"\s*>\s*<text>(.{0,65536}?)</text>\s*</string>', re.S)
    for lang in ("eng", "rus"):
        candidates = [
            root_dir / "tools" / "_unpacked" / "configs" / "text" / lang,
            root_dir / "anomaly_studio" / "tools" / "_unpacked" / "configs" / "text" / lang,
        ]
        for st_dir in candidates:
            if not st_dir.is_dir():
                continue
            for xf in glob_capped(st_dir, "*.xml"):
                try:
                    raw = read_text_capped(xf)
                    if raw is None:
                        continue
                    for sid, txt in rx.findall(raw):
                        result[lang][sid.strip()] = txt.strip()
                except Exception:
                    logger.debug(
                        "Could not read string table %s", xf, exc_info=True
                    )
                    continue
    return result


def _normalize_phrases(
    dialog_id: str,
    raw_phrases: Any,
    dialog_level_action: List[str],
    dialog_level_give_info: List[str],
    strings_en: Dict[str, str],
    strings_ru: Dict[str, str],
    base_lookup: Dict[str, Dict[str, str]],
) -> List[Dict[str, Any]]:
    """
    Normalize a dialog's phrase list into a crash-proof X-Ray `CPhraseDialog` DAG:
    - Guarantees phrase `id="0"` exists.
    - Guarantees every phrase has a valid `<text>` string ID registered in `strings_en` & `strings_ru`.
    - Guarantees every `<next>` points to an existing phrase ID within the dialog.
    """
    phrase_items: List[Dict[str, Any]] = []
    if isinstance(raw_phrases, dict):
        for k, v in raw_phrases.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("id", str(k))
                phrase_items.append(item)
            else:
                phrase_items.append({"id": str(k), "text": str(v)})
    elif isinstance(raw_phrases, list):
        for idx, item in enumerate(raw_phrases):
            if isinstance(item, dict):
                cp = dict(item)
                cp.setdefault("id", str(cp.get("phrase_id", idx)))
                phrase_items.append(cp)
            elif isinstance(item, str):
                phrase_items.append({"id": str(idx), "text": item})

    # If no phrases were supplied, create a default root phrase 0 and response phrase 1
    if not phrase_items:
        phrase_items = [
            {
                "id": "0",
                "text_id": f"st_{dialog_id}_0",
                "text_en": f"[{dialog_id}] Talk to NPC.",
                "text_ru": f"[{dialog_id}] Поговорить с НПС.",
                "next": ["1"],
            },
            {
                "id": "1",
                "text_id": f"st_{dialog_id}_1",
                "text_en": f"[{dialog_id}] Understood.",
                "text_ru": f"[{dialog_id}] Понял.",
                "next": [],
            },
        ]

    # Ensure phrase IDs are strings and root phrase "0" exists
    normalized_by_id: Dict[str, Dict[str, Any]] = {}
    ordered_ids: List[str] = []

    for idx, p in enumerate(phrase_items):
        raw_pid = p.get("id", p.get("phrase_id", idx))
        pid = str(raw_pid).strip()
        if not pid:
            pid = str(idx)
        if pid not in normalized_by_id:
            ordered_ids.append(pid)
        normalized_by_id[pid] = dict(p, id=pid)

    if "0" not in normalized_by_id:
        first_id = ordered_ids[0]
        synth_root = {
            "id": "0",
            "text_id": f"st_{dialog_id}_0",
            "text_en": f"[{dialog_id}] Start conversation.",
            "text_ru": f"[{dialog_id}] Начать разговор.",
            "next": [first_id],
        }
        normalized_by_id["0"] = synth_root
        ordered_ids.insert(0, "0")

    valid_ids: Set[str] = set(ordered_ids)
    out_phrases: List[Dict[str, Any]] = []

    for pid in ordered_ids:
        p = normalized_by_id[pid]
        default_sid = _valid_string_id(f"st_{dialog_id}_{pid}")

        raw_text_id = (
            p.get("text_id")
            or p.get("string_id")
            or (p.get("text") if _looks_like_string_id(str(p.get("text") or "")) else None)
            or default_sid
        )
        text_id = _valid_string_id(raw_text_id)

        # Resolve English & Russian string table texts.  The resolver
        # treats whitespace-only values as absent so no caller field
        # can emit an empty <text> node (an X-Ray crash).
        def pick(*candidates: object) -> str:
            for candidate in candidates:
                if candidate is None:
                    continue
                cleaned = xml_safe_text(candidate).strip()
                if cleaned:
                    return cleaned
            return ""

        raw_text_field = xml_safe_text(p.get("text")).strip()
        prose_from_text = raw_text_field if (raw_text_field and raw_text_field != text_id) else ""

        en_val = pick(
            p.get("text_en"),
            p.get("eng"),
            p.get("text_eng"),
            p.get("title_en"),
            prose_from_text,
            strings_en.get(text_id),
            base_lookup["eng"].get(text_id),
        )
        if not en_val:
            # If caller passed a string ID with no prose, provide a readable non-empty text
            en_val = pick(raw_text_field, f"{dialog_id} (phrase {pid})", text_id)

        ru_val = pick(
            p.get("text_ru"),
            p.get("rus"),
            p.get("text_rus"),
            p.get("title_ru"),
            strings_ru.get(text_id),
            base_lookup["rus"].get(text_id),
            en_val,
        )
        if not ru_val:
            ru_val = en_val or text_id

        strings_en[text_id] = en_val
        strings_ru[text_id] = ru_val

        # Normalize `<next>` links and keep only valid targets within this dialog (no self-loops)
        raw_next = p.get("next", p.get("next_ids", p.get("links", [])))
        next_ids: List[str] = []
        for nx in _as_str_list(raw_next):
            nx_clean = str(nx).strip()
            if nx_clean.startswith("phr_"):
                nx_clean = nx_clean[4:]
            if nx_clean and nx_clean in valid_ids and nx_clean != pid and nx_clean not in next_ids:
                next_ids.append(nx_clean)

        out_phrases.append(
            {
                "id": pid,
                "text": text_id,
                "text_en": strings_en[text_id],
                "text_ru": strings_ru[text_id],
                "has_info": _as_str_list(p.get("has_info")),
                "dont_has_info": _as_str_list(p.get("dont_has_info")),
                "give_info": _as_str_list(p.get("give_info")),
                "disable_info": _as_str_list(p.get("disable_info")),
                "precondition": _as_str_list(p.get("precondition")),
                "action": _as_str_list(p.get("action")),
                "script_text": str(p.get("script_text") or "").strip(),
                "next": next_ids,
            }
        )

    # Ensure root phrase "0" links to phrase "1" (or second phrase) if multi-phrase dialog has no outgoing link from "0"
    if len(out_phrases) > 1:
        root_phr = next((ph for ph in out_phrases if ph["id"] == "0"), None)
        if root_phr is not None and not root_phr["next"]:
            for candidate in out_phrases:
                if candidate["id"] != "0":
                    root_phr["next"].append(candidate["id"])
                    break

    # If dialog-level `action` or `give_info` was provided on the dialog object and not yet present on any phrase,
    # attach it to the terminal phrase (last phrase with no `next`, or last phrase in list) so X-Ray executes it.
    if dialog_level_action:
        any_phrase_has_action = any(bool(ph["action"]) for ph in out_phrases)
        if not any_phrase_has_action and out_phrases:
            leaf_phrases = [ph for ph in out_phrases if not ph["next"]]
            target_phr = leaf_phrases[-1] if leaf_phrases else out_phrases[-1]
            for act in dialog_level_action:
                if act not in target_phr["action"]:
                    target_phr["action"].append(act)

    if dialog_level_give_info:
        any_phrase_has_give = any(bool(ph["give_info"]) for ph in out_phrases)
        if not any_phrase_has_give and out_phrases:
            leaf_phrases = [ph for ph in out_phrases if not ph["next"]]
            target_phr = leaf_phrases[-1] if leaf_phrases else out_phrases[-1]
            for gi in dialog_level_give_info:
                if gi not in target_phr["give_info"]:
                    target_phr["give_info"].append(gi)

    return out_phrases