#!/usr/bin/env python3
"""
backend/placement_validation.py — Pure placement payload validation.

Extracted from backend/v010_core_service.py (de-monolith slice 1).
Everything in this module is a pure function: no global state, no locks,
no console side effects, and no circular imports (it imports nothing
from the studio backend).  Error results are plain dicts in the same
shape as v010_core_service.make_error_response (ok=False plus code,
error/message_en/message_ru, hint_en, hint_ru); callers in
v010_core_service return them unchanged, so API behavior is identical
except that these validation results no longer append to the console
log ring buffer.

Backward compatibility: v010_core_service re-exports
normalize_placement_category (and MAX_GROUP_ASSIGN_IDS), so existing
importers and tests keep working through the v010 namespace.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

# Paket Y cap: an 'ids' list for multi-object placement ops may not
# exceed this many entries; it keeps crafted payloads from scanning
# state without limit.
MAX_GROUP_ASSIGN_IDS = 1_000

# Engine-safe spawn kinds an editor category can map to
# (alife_create section in the Lua spawn export).
_PLACEMENT_CATEGORIES = frozenset({
    "item", "weapon", "npc", "mutant", "artefact", "stash",
    "logic", "quest_target", "clone",
})


def _placement_error(code: str, msg_en: str, msg_ru: str) -> Dict[str, Any]:
    """Pure error dict, same fields as make_error_response (no hints,
    no exception detail, no console side effect)."""
    return {
        "ok": False,
        "code": code,
        "error": msg_en,
        "message_en": msg_en,
        "message_ru": msg_ru,
        "hint_en": "",
        "hint_ru": msg_ru,
    }


def normalize_placement_category(section: str, category: str) -> str:
    """Map editor categories to engine-safe spawn kinds (alife_create section)."""
    sec = (section or "").strip().lower()
    cat = (category or "").strip().lower()
    if sec.startswith("wpn_"):
        return "weapon"
    if sec.startswith(("ammo_", "grenade_")):
        return "item"
    if sec.startswith("af_"):
        return "artefact"
    if cat in _PLACEMENT_CATEGORIES:
        if cat == "npc" and sec.startswith("wpn_"):
            return "weapon"
        return cat
    if sec.startswith(("dev_", "medkit", "bandage", "quest_", "device_", "box_",
                       "inv_")):
        return "item"
    if "stalker" in sec or sec.startswith("sim_"):
        return "npc"
    if sec.startswith(("boar_", "dog_", "cat_", "tushkano_", "rat_", "crow_")):
        return "mutant"
    return cat or "item"


def _placement_number(body: Dict[str, Any], key: str, default: float,
                      problems: List[str]) -> float:
    """Coerce body[key] to a finite float, recording problems otherwise."""
    raw = body.get(key, default)
    if isinstance(raw, bool) or raw is None:
        problems.append(f"'{key}' must be a number")
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError, OverflowError):
        problems.append(f"'{key}' must be a number")
        return default
    if not math.isfinite(val):
        problems.append(f"'{key}' must be finite")
        return default
    return val


def _placement_int(body: Dict[str, Any], key: str, default: int,
                   problems: List[str]) -> int:
    """Coerce body[key] to an int, recording problems otherwise."""
    raw = body.get(key, default)
    if isinstance(raw, bool) or raw is None:
        problems.append(f"'{key}' must be an integer")
        return default
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        problems.append(f"'{key}' must be an integer")
        return default


def _placement_str(body: Dict[str, Any], key: str, default: str,
                   problems: List[str]) -> str:
    """Coerce body[key] to a stripped string, recording problems otherwise."""
    raw = body.get(key, default)
    if raw is None:
        return default
    if not isinstance(raw, str):
        problems.append(f"'{key}' must be a string")
        return default
    return raw.strip() or default


def _placement_ids(body, op):
    """Validate/dedupe an 'ids' list for multi-object ops (Paket Y).
    Returns (ids, error_response_or_None)."""
    raw_ids = body.get("ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return None, _placement_error(
            "INVALID_PLACEMENT_PAYLOAD",
            f"{op} needs a non-empty 'ids' list.",
            f"Для {op} нужен непустой список 'ids'.")
    if len(raw_ids) > MAX_GROUP_ASSIGN_IDS:
        return None, _placement_error(
            "INVALID_PLACEMENT_PAYLOAD",
            f"{op} accepts at most {MAX_GROUP_ASSIGN_IDS} ids per "
            f"call (got {len(raw_ids)}); nothing was changed.",
            f"Слишком много id для {op}; ничего не изменено.")
    ids, seen = [], set()
    for raw_id in raw_ids:
        if not isinstance(raw_id, str) or not raw_id \
                or len(raw_id) > 256:
            return None, _placement_error(
                "INVALID_PLACEMENT_PAYLOAD",
                f"{op} 'ids' must be non-empty strings; "
                "nothing was changed.",
                "Все 'ids' должны быть непустыми строками; "
                "ничего не изменено.")
        if raw_id not in seen:
            seen.add(raw_id)
            ids.append(raw_id)
    return ids, None


def _placement_targets(objs, ids, level, op):
    """Resolve ids to objects on `level` (caller holds _STATE_LOCK).
    Returns (targets, error_response_or_None); atomic: any missing
    or wrong-level id refuses the whole op."""
    by_id = {o.get("id"): o for o in objs if isinstance(o, dict)}
    missing = [i for i in ids if i not in by_id]
    if missing:
        return None, _placement_error(
            "OBJ_NOT_FOUND",
            f"{op} refused: {len(missing)} object(s) not found "
            f"({', '.join(missing[:10])}); nothing was changed.",
            f"{op} отклонён: объекты не найдены; "
            "ничего не изменено.")
    targets = [by_id[i] for i in ids]
    wrong = [o for o in targets if (o.get("level") or level) != level]
    if wrong:
        return None, _placement_error(
            "INVALID_PLACEMENT_PAYLOAD",
            f"{op} refused: {len(wrong)} object(s) are not on "
            f"level {level}; nothing was changed.",
            f"{op} отклонён: объекты другого уровня; "
            "ничего не изменено.")
    return targets, None
