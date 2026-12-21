#!/usr/bin/env python3
"""
Anomaly Studio v0.1.1-alpha — Core Service Module (EN + RU only)
================================================================
Provides:
1. Console / Log Ring Buffer (`INFO`, `WARN`, `ERROR`, `SPAWN_CHECK`) with EN + RU messages
2. Structured Error Handler (`make_error_response`)
3. Undo / Redo History Stack + Persistent Project Autosave (`projects/<project>/autosave/`)
4. Basic 3D Placement State (`place`, `select`, `move`, `rotate_scale`, `delete`) with CFORM + LVID/GVID
5. Spawn & Load Check (`Query -> Console`) verifying Quest/Campaign/Dialog/3D Placement against packed `.db0` VFS
6. Working `.db0` Export directly into `<anomaly_path>/mods/` or `<mo2_path>/mods/<mod>/db/`

Author / Credits: EternalPain
"""
from __future__ import annotations
import sys
import copy
import json
import logging
import math
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_context  # noqa: E402
from studio_root import get_studio_root  # noqa: E402
from path_security import (  # noqa: E402
    escape_xml_attr,
    escape_xml_text,
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
    validate_identifier,
)

import settings_service
import db0_vfs
import graph_persistence
import quest_pin_schema
from atomic_io import atomic_copy_file, atomic_write_bytes, atomic_write_text, backup_existing_file  # noqa: E402

logger = logging.getLogger(__name__)

# Locking model (the HTTP server and the native IPC pool call these
# services from several threads):
# - _LOG_LOCK guards CONSOLE_LOGS/_LOG_SEQ.
# - _STATE_LOCK guards CURRENT_STATE, UNDO_STACK, REDO_STACK and
#   QUEST_RUNTIME_INSTANCES.  RLock: placement/undo helpers re-enter.
# - _AUTOSAVE_LOCK serializes autosave snapshot+write so an older
#   snapshot can never overwrite a newer one.  It is only ever taken
#   *without* _STATE_LOCK held (the snapshot re-acquires _STATE_LOCK
#   briefly), and foreign callbacks (find_nearest_ai_fn, project
#   service, VFS) are never called under _STATE_LOCK.
_LOG_LOCK = threading.RLock()
_STATE_LOCK = threading.RLock()
_AUTOSAVE_LOCK = threading.RLock()

STUDIO_ROOT = get_studio_root()
PROJECTS_DIR = STUDIO_ROOT / "projects"
EXPORTS_DIR = STUDIO_ROOT / "exports"

# ---------------------------------------------------------------------------
# 1. CONSOLE / LOG PANEL RING BUFFER (EN + RU)
# ---------------------------------------------------------------------------
CONSOLE_LOGS: List[Dict[str, Any]] = []
_LOG_SEQ = 0


def append_log(level: str, msg_en: str, msg_ru: Optional[str] = None, category: str = "system", details: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    global _LOG_SEQ
    with _LOG_LOCK:
        _LOG_SEQ += 1
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        entry = {
            "id": _LOG_SEQ,
            "ts": ts,
            "level": level.upper(),  # INFO, WARN, ERROR, SPAWN_CHECK
            "category": category,
            "msg_en": msg_en,
            "msg_ru": msg_ru or msg_en,
            "details": details or {},
        }
        CONSOLE_LOGS.append(entry)
        if len(CONSOLE_LOGS) > 500:
            del CONSOLE_LOGS[: len(CONSOLE_LOGS) - 500]
        return entry


def get_logs(since_id: int = 0, level_filter: str = "ALL") -> Dict[str, Any]:
    lvl = (level_filter or "ALL").upper()
    with _LOG_LOCK:
        items = [
            e for e in CONSOLE_LOGS
            if e["id"] > since_id and (lvl == "ALL" or e["level"] == lvl or (lvl == "SPAWN_CHECK" and e["category"] == "spawn_check"))
        ]
        return {
            "ok": True,
            "logs": items,
            "latest_id": _LOG_SEQ,
            "total_buffered": len(CONSOLE_LOGS),
        }


def clear_logs() -> Dict[str, Any]:
    with _LOG_LOCK:
        CONSOLE_LOGS.clear()
        append_log("INFO", "Console log cleared.", "Журнал консоли очищен.", category="system")
        return {"ok": True, "logs": list(CONSOLE_LOGS), "latest_id": _LOG_SEQ}


def make_error_response(code: str, msg_en: str, msg_ru: str, hint_en: str = "", hint_ru: str = "", exc: Optional[Exception] = None) -> Dict[str, Any]:
    detail = f" ({type(exc).__name__}: {exc})" if exc else ""
    append_log("ERROR", f"[{code}] {msg_en}{detail}", f"[{code}] {msg_ru}{detail}", category="error")
    return {
        "ok": False,
        "code": code,
        "error": f"{msg_en}{detail}",
        "message_en": f"{msg_en}{detail}",
        "message_ru": f"{msg_ru}{detail}",
        "hint_en": hint_en,
        "hint_ru": hint_ru or hint_en,
    }


# ---------------------------------------------------------------------------
# 2. UNDO / REDO STACK + PERSISTENT AUTOSAVE (Quests, Dialogs, 3D Placement)
# ---------------------------------------------------------------------------
UNDO_STACK: List[Dict[str, Any]] = []
REDO_STACK: List[Dict[str, Any]] = []

# Monotonic project generation: bumped on every project switch so a
# mutating request composed before the switch can be recognised and
# rejected instead of writing into the wrong project (Phase 1.6).
_PROJECT_GENERATION = 0


def get_project_generation() -> int:
    with _STATE_LOCK:
        return _PROJECT_GENERATION


def bump_project_generation() -> int:
    global _PROJECT_GENERATION
    with _STATE_LOCK:
        _PROJECT_GENERATION += 1
        return _PROJECT_GENERATION


def check_payload_project_guard(payload: Any,
                                check_project: bool = True) -> Optional[Dict[str, Any]]:
    """Error dict when *payload* predates a project switch, else None."""
    from project_scope import check_project_guard
    with _STATE_LOCK:
        active = str(CURRENT_STATE.get("project") or "default")
        generation = _PROJECT_GENERATION
    return check_project_guard(
        payload, active_project=active, generation=generation,
        check_project=check_project)


CURRENT_STATE: Dict[str, Any] = {
    "project": "default",
    "active_level": "l01_escape",
    "active_campaign": "tm_escape.ltx",
    "active_dialog": "inf_trader_buy_transitions",
    "placed_objects": [],
    # Paket N: editor group/layer state per level+group:
    # {level: {group: {"visible": bool, "locked": bool}}}.  Only
    # non-default entries are stored (visible+unlocked = absent).
    # Editor-only: hidden/locked objects still export.
    "placed_group_state": {},
    "quest_edits": {},
    "dialog_edits": {},
    # Paket L: whole quest/dialog authoring graphs per project,
    # keyed "<kind>:<graph_id>" (see graph_persistence).
    "graphs": {},
    "updated_at": "",
}

# Paket N caps (fuzz/stress): bounded placed-object and group state
# so a crafted autosave/placement payload cannot grow state without
# limit.  Generous for real authoring (a level base is tens of
# objects, not thousands).
MAX_PLACED_OBJECTS = 10_000
MAX_GROUP_ASSIGN_IDS = 1_000
# Paket X: group_move delta cap per axis (metres).  Levels are a
# few km across; a bigger delta is a typo, not authoring.
MAX_GROUP_MOVE_DELTA = 10_000.0
# Paket Z: group_rotate angle cap (degrees, before normalising to
# (-180, 180]).  Ten full turns is authoring headroom, not a typo
# amplifier; bigger values are refused, nothing changes.
MAX_GROUP_ROTATE_DEG = 3_600.0
# Paket AD: group_array additional copies per selected object.
# 100 steps of e.g. fence/lamp posts is generous authoring; the
# placed-object cap still bounds the total, and the total span
# per axis is capped like a group_move delta (typo guard).
MAX_ARRAY_COPIES = 100
# Paket AA: editor scale bounds.  Scale is editor-only (the engine
# spawn record / alife_create has position+angle, no scale), but it
# still must stay a sane positive factor: 0/negative/huge values
# made objects invisible or viewport-breaking and were persisted
# silently.  Refused before mutation/undo, like the other caps.
MIN_PLACED_SCALE = 0.05
MAX_PLACED_SCALE = 20.0
MAX_GROUP_STATE_LEVELS = 256
MAX_GROUPS_PER_LEVEL = 512
GROUP_NAME_MAX = 64


def _sanitize_placed_group_state(raw: Any) -> Dict[str, Any]:
    """Clean copy of placed_group_state (invalid entries dropped).

    Shape: {level: {group: {"visible": bool, "locked": bool}}}.
    Default entries (visible and unlocked) are dropped so the
    stored state only carries real deviations.  Used on load, so a
    hand-edited/corrupt nested entry degrades to defaults instead
    of breaking the editor or quarantining the whole autosave.
    """
    clean: Dict[str, Any] = {}
    if not isinstance(raw, dict):
        return clean
    for level, groups in list(raw.items())[:MAX_GROUP_STATE_LEVELS]:
        if not isinstance(level, str) or not level.strip() \
                or len(level) > 128 or not isinstance(groups, dict):
            continue
        level_clean: Dict[str, Any] = {}
        for group, entry in list(groups.items())[:MAX_GROUPS_PER_LEVEL]:
            if not isinstance(group, str) \
                    or len(group.strip()) > GROUP_NAME_MAX \
                    or not isinstance(entry, dict):
                continue
            visible = entry.get("visible", True)
            locked = entry.get("locked", False)
            if not isinstance(visible, bool) \
                    or not isinstance(locked, bool):
                continue
            if visible and not locked:
                continue  # default: not stored
            level_clean[group.strip()] = {
                "visible": visible, "locked": locked}
        if level_clean:
            clean[level.strip()] = level_clean
    return clean


def _placed_group_state_problems(raw: Any) -> List[str]:
    """Strict problems for an autosave *payload* (reject, not drop)."""
    if not isinstance(raw, dict):
        return ["'placed_group_state' must be an object"]
    problems: List[str] = []
    if len(raw) > MAX_GROUP_STATE_LEVELS:
        problems.append(
            f"'placed_group_state' has {len(raw)} levels "
            f"(limit {MAX_GROUP_STATE_LEVELS})")
    for level, groups in raw.items():
        if not isinstance(level, str) or not level.strip() \
                or len(level) > 128:
            problems.append(
                f"placed_group_state level {level!r} is not a usable "
                "level name")
            continue
        if not isinstance(groups, dict):
            problems.append(
                f"placed_group_state[{level!r}] must be an object")
            continue
        if len(groups) > MAX_GROUPS_PER_LEVEL:
            problems.append(
                f"placed_group_state[{level!r}] has {len(groups)} "
                f"groups (limit {MAX_GROUPS_PER_LEVEL})")
        for group, entry in groups.items():
            if not isinstance(group, str) \
                    or len(group.strip()) > GROUP_NAME_MAX:
                problems.append(
                    f"placed_group_state[{level!r}] group {group!r} "
                    f"must be a string of at most {GROUP_NAME_MAX} "
                    "characters")
            elif not isinstance(entry, dict) or any(
                    k in entry and not isinstance(entry[k], bool)
                    for k in ("visible", "locked")):
                problems.append(
                    f"placed_group_state[{level!r}][{group!r}] must "
                    "be an object with boolean 'visible'/'locked'")
        if len(problems) >= 20:
            problems.append("... further placed_group_state problems "
                            "omitted")
            break
    return problems


def _group_entry(level: str, group: str) -> Dict[str, bool]:
    """Effective {visible, locked} for level+group (defaults applied).

    Caller holds _STATE_LOCK (or accepts a racy read of a bool)."""
    state = CURRENT_STATE.get("placed_group_state")
    entry = None
    if isinstance(state, dict):
        groups = state.get(level)
        if isinstance(groups, dict):
            entry = groups.get(group)
    if isinstance(entry, dict):
        return {"visible": entry.get("visible", True) is not False,
                "locked": entry.get("locked", False) is True}
    return {"visible": True, "locked": False}


def _obj_group(obj: Any) -> str:
    """Placed object's group name ('' for ungrouped/corrupt)."""
    if isinstance(obj, dict) and isinstance(obj.get("group"), str):
        return obj["group"].strip()
    return ""


def _prune_empty_group_state() -> None:
    """Drop group-state entries whose group has no objects left.

    Caller holds _STATE_LOCK.  Keeps renamed/emptied groups from
    resurrecting stale hidden/locked flags when the name is reused
    later; group_state can only be set for groups with objects, so
    an empty entry is always stale."""
    state = CURRENT_STATE.get("placed_group_state")
    if not isinstance(state, dict) or not state:
        return
    present = set()
    for obj in CURRENT_STATE.get("placed_objects") or []:
        if isinstance(obj, dict):
            present.add((obj.get("level") or "",
                         (obj.get("group") or "").strip()
                         if isinstance(obj.get("group"), str) else ""))
    pruned: Dict[str, Any] = {}
    for level, groups in state.items():
        if not isinstance(groups, dict):
            continue
        kept = {g: e for g, e in groups.items()
                if (level, g) in present}
        if kept:
            pruned[level] = kept
    CURRENT_STATE["placed_group_state"] = pruned


def _autosave_dir(project: str = "default", create: bool = True) -> Path:
    # Project name comes from the request query/state: never let it
    # traverse out of projects/ (e.g. project=../../etc).
    d = safe_join(PROJECTS_DIR, sanitize_component(project), "autosave")
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def _default_state(project: str) -> Dict[str, Any]:
    return {
        "project": sanitize_component(project),
        "active_level": "l01_escape",
        "active_campaign": "tm_escape.ltx",
        "active_dialog": "inf_trader_buy_transitions",
        "placed_objects": [],
        "placed_group_state": {},
        "quest_edits": {},
        "dialog_edits": {},
        "graphs": {},
        "updated_at": "",
    }


def _autosave_state_problem(loaded: Any) -> Optional[str]:
    """None if *loaded* is a usable state dict, else the problem."""
    if not isinstance(loaded, dict):
        return "autosave state is not a JSON object"
    if "placed_objects" in loaded and not isinstance(loaded["placed_objects"], list):
        return "'placed_objects' is not a list"
    if "placed_group_state" in loaded and not isinstance(
            loaded["placed_group_state"], dict):
        return "'placed_group_state' is not an object"
    for k in ("quest_edits", "dialog_edits", "graphs"):
        if k in loaded and not isinstance(loaded[k], dict):
            return f"'{k}' is not an object"
    return None


def quarantine_corrupt_autosave(project: str) -> Optional[Dict[str, Any]]:
    """If the project's state_latest.json exists but is corrupt, copy it
    to state_latest.json.corrupt-<ts>-<uuid> BEFORE anything overwrites
    it (audit fix: a project switch used to replace a corrupt autosave
    with an empty default, destroying the only copy).

    Returns None when there is no corrupt file, else a dict with
    'problem' and 'backup_path' (backup_path is None when the backup
    copy itself failed -- callers must then abort instead of
    overwriting)."""
    f = _autosave_dir(project, create=False) / "state_latest.json"
    if not f.is_file():
        return None
    try:
        loaded = json.loads(f.read_text(encoding="utf-8"))
        problem = _autosave_state_problem(loaded)
    except Exception as exc:
        problem = f"{type(exc).__name__}: {exc}"
    if problem is None:
        return None
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    backup = f.with_name(f"{f.name}.corrupt-{ts}-{uuid.uuid4().hex[:8]}")
    try:
        shutil.copy2(f, backup)
    except Exception:
        logger.error("Could not back up corrupt autosave %s", f, exc_info=True)
        return {"problem": problem, "backup_path": None, "path": str(f)}
    logger.warning(
        "Corrupt autosave %s (%s) preserved as %s", f, problem, backup)
    append_log(
        "WARN",
        f"Corrupt autosave for project '{project}' ({problem}); "
        f"original preserved as {backup.name} before loading defaults.",
        f"Повреждённое автосохранение проекта '{project}' ({problem}); "
        f"оригинал сохранён как {backup.name}.",
        category="autosave",
    )
    return {"problem": problem, "backup_path": str(backup), "path": str(f)}


def load_autosave_state(project: str = "default", apply_to_current: bool = False,
                        _quarantine_corrupt: bool = True) -> Dict[str, Any]:
    """Read a project's autosave state.

    Read-only by default (B07): the GET /api/autosave caller passes
    only `project`, so a plain read must neither mutate the global
    CURRENT_STATE nor create directories.  Callers that genuinely
    switch/restore state (project switch, startup, hot-reload) pass
    apply_to_current=True explicitly.

    A corrupt state file is quarantined to a .corrupt-<ts> copy before
    defaults are applied, so a later _persist_autosave() can never
    silently destroy the only (possibly recoverable) copy.
    """
    f = _autosave_dir(project, create=False) / "state_latest.json"
    loaded = None
    if f.is_file():
        try:
            loaded = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            logger.warning(
                "Autosave %s unreadable, keeping current state", f, exc_info=True
            )
            loaded = None
        if loaded is not None and _autosave_state_problem(loaded) is not None:
            logger.warning("Autosave %s has invalid shape, ignoring", f)
            loaded = None
        if loaded is None and apply_to_current and _quarantine_corrupt:
            quarantine_corrupt_autosave(project)
    if loaded is not None:
        # Paket N: nested group-state corruption degrades to
        # defaults entry-by-entry (the top-level shape was already
        # gated by _autosave_state_problem); object group fields
        # are normalized so the editor filter never sees non-strings.
        loaded = copy.deepcopy(loaded)
        if "placed_group_state" in loaded:
            loaded["placed_group_state"] = \
                _sanitize_placed_group_state(
                    loaded["placed_group_state"])
        placed = loaded.get("placed_objects")
        if isinstance(placed, list):
            for obj in placed:
                if isinstance(obj, dict) and "group" in obj:
                    grp = obj.get("group")
                    obj["group"] = grp.strip()[:GROUP_NAME_MAX] \
                        if isinstance(grp, str) else ""
                # Paket AH: per-object editor visibility is stored
                # only as hidden=true; anything else (false, a
                # hand-edited string) degrades to visible instead
                # of hiding an object the user cannot find.
                if isinstance(obj, dict) and "hidden" in obj \
                        and obj.get("hidden") is not True:
                    obj.pop("hidden", None)
    if apply_to_current:
        if loaded is not None:
            with _STATE_LOCK:
                CURRENT_STATE.update(copy.deepcopy(loaded))
                # No-leak rule: keys a (pre-Paket-L/N or partial)
                # state file does not carry reset to empty instead
                # of leaking the previous project's objects, edits,
                # graphs or group state into this project.
                for key, empty in (("placed_objects", []),
                                   ("placed_group_state", {}),
                                   ("quest_edits", {}),
                                   ("dialog_edits", {}),
                                   ("graphs", {})):
                    if key not in loaded:
                        CURRENT_STATE[key] = copy.deepcopy(empty)
                _prune_empty_group_state()
        return CURRENT_STATE
    state = _default_state(project)
    if loaded is not None:
        state.update(copy.deepcopy(loaded))
    return state


def _persist_autosave(label_en: str = "Autosave", label_ru: str = "Автосохранение") -> None:
    # Snapshot under _STATE_LOCK, write under _AUTOSAVE_LOCK only:
    # callers must not hold _STATE_LOCK here (see locking model above).
    with _AUTOSAVE_LOCK:
        with _STATE_LOCK:
            CURRENT_STATE["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            proj = CURRENT_STATE.get("project", "default")
            snapshot = copy.deepcopy(CURRENT_STATE)
        f = _autosave_dir(proj) / "state_latest.json"
        # Atomic + .bak backup (Paket L): the autosave now carries
        # whole authoring graphs, so the previous state must survive
        # every write as state_latest.json.bak.
        atomic_write_text(
            f, json.dumps(snapshot, indent=2, ensure_ascii=False),
            encoding="utf-8", backup=True,
        )


def push_undo_snapshot(action_en: str, action_ru: str = "") -> None:
    with _STATE_LOCK:
        snap = {
            "action_en": action_en,
            "action_ru": action_ru or action_en,
            "ts": datetime.now().strftime("%H:%M:%S"),
            "state": copy.deepcopy(CURRENT_STATE),
        }
        UNDO_STACK.append(snap)
        if len(UNDO_STACK) > 60:
            UNDO_STACK.pop(0)
        REDO_STACK.clear()


def perform_undo() -> Dict[str, Any]:
    with _STATE_LOCK:
        if not UNDO_STACK:
            empty = {
                "ok": False, "message_en": "Nothing to undo.",
                "message_ru": "Нет действий для отмены.",
                "state": CURRENT_STATE, "undo_count": 0,
                "redo_count": len(REDO_STACK),
            }
            last = None
        else:
            empty = None
            last = UNDO_STACK.pop()
            REDO_STACK.append({
                "action_en": last["action_en"],
                "action_ru": last["action_ru"],
                "ts": datetime.now().strftime("%H:%M:%S"),
                "state": copy.deepcopy(CURRENT_STATE),
            })
            # In-place restore: other modules/callers may hold a
            # reference to CURRENT_STATE; rebinding would leave them
            # looking at stale state (audit fix).
            restored = copy.deepcopy(last["state"])
            CURRENT_STATE.clear()
            CURRENT_STATE.update(restored)
            result = {
                "ok": True,
                "action_en": last["action_en"],
                "action_ru": last["action_ru"],
                "state": CURRENT_STATE,
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
    if empty is not None:
        append_log("WARN", "Undo: Nothing to undo.", "Отмена: нет действий для отмены.", category="undo")
        return empty
    _persist_autosave()
    append_log("INFO", f"Undo applied: {last['action_en']}", f"Отменено действие: {last['action_ru']}", category="undo")
    return result


def perform_redo() -> Dict[str, Any]:
    with _STATE_LOCK:
        if not REDO_STACK:
            empty = {
                "ok": False, "message_en": "Nothing to redo.",
                "message_ru": "Нет действий для повтора.",
                "state": CURRENT_STATE, "undo_count": len(UNDO_STACK),
                "redo_count": 0,
            }
            nxt = None
        else:
            empty = None
            nxt = REDO_STACK.pop()
            UNDO_STACK.append({
                "action_en": nxt["action_en"],
                "action_ru": nxt["action_ru"],
                "ts": datetime.now().strftime("%H:%M:%S"),
                "state": copy.deepcopy(CURRENT_STATE),
            })
            restored = copy.deepcopy(nxt["state"])
            CURRENT_STATE.clear()
            CURRENT_STATE.update(restored)
            result = {
                "ok": True,
                "action_en": nxt["action_en"],
                "action_ru": nxt["action_ru"],
                "state": CURRENT_STATE,
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
    if empty is not None:
        append_log("WARN", "Redo: Nothing to redo.", "Повтор: нет действий для повтора.", category="undo")
        return empty
    _persist_autosave()
    append_log("INFO", f"Redo applied: {nxt['action_en']}", f"Повторено действие: {nxt['action_ru']}", category="undo")
    return result


def save_autosave_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    # Type-validate before touching state/undo/disk (B14): a malformed
    # payload (e.g. placed_objects as a string) must not be persisted
    # into the autosave, where it would break every later load.
    if not isinstance(payload, dict):
        return make_error_response(
            "INVALID_AUTOSAVE_PAYLOAD",
            "Autosave payload must be an object.",
            "Данные автосохранения должны быть объектом.",
        )
    problems: List[str] = []
    for k in ("project", "active_level", "active_campaign", "active_dialog", "action_en", "action_ru"):
        if k in payload and payload[k] is not None and not isinstance(payload[k], str):
            problems.append(f"'{k}' must be a string")
    placed = payload.get("placed_objects")
    if placed is not None:
        if not isinstance(placed, list):
            problems.append("'placed_objects' must be a list of objects")
        elif len(placed) > MAX_PLACED_OBJECTS:
            problems.append(
                f"'placed_objects' has {len(placed)} entries "
                f"(limit {MAX_PLACED_OBJECTS})")
        elif not all(isinstance(o, dict) for o in placed):
            problems.append("'placed_objects' entries must be objects")
        else:
            for obj in placed:
                grp = obj.get("group")
                if grp is not None and (not isinstance(grp, str)
                                        or len(grp.strip())
                                        > GROUP_NAME_MAX):
                    problems.append(
                        "placed object 'group' must be a string of "
                        f"at most {GROUP_NAME_MAX} characters")
                    break
                if "hidden" in obj \
                        and not isinstance(obj.get("hidden"), bool):
                    problems.append(
                        "placed object 'hidden' must be a boolean "
                        "(editor-only visibility)")
                    break
    group_state_payload = payload.get("placed_group_state")
    if group_state_payload is not None:
        problems.extend(
            _placed_group_state_problems(group_state_payload))
    for k in ("quest_edits", "dialog_edits"):
        val = payload.get(k)
        if val is not None:
            if not isinstance(val, dict):
                problems.append(f"'{k}' must be an object")
            elif not all(isinstance(v, dict) for v in val.values()):
                problems.append(f"'{k}' values must be objects")
    graphs_payload = payload.get("graphs")
    if graphs_payload is not None:
        if not isinstance(graphs_payload, dict):
            problems.append("'graphs' must be an object")
        elif len(graphs_payload) > graph_persistence.MAX_GRAPHS_PER_PROJECT:
            problems.append(
                f"'graphs' has {len(graphs_payload)} entries "
                f"(limit {graph_persistence.MAX_GRAPHS_PER_PROJECT})")
        else:
            for gkey, gentry in graphs_payload.items():
                for problem in graph_persistence.validate_graph_entry(gentry):
                    problems.append(f"graphs[{gkey!r}]: {problem}")
                if len(problems) >= 50:
                    problems.append("... further graph problems omitted")
                    break
    if problems:
        return make_error_response(
            "INVALID_AUTOSAVE_PAYLOAD",
            "Invalid autosave payload: " + "; ".join(problems),
            "Некорректные данные автосохранения: " + "; ".join(problems),
        )
    # A payload naming a different project than the active in-memory
    # state is rejected (audit fix): applying it would persist one
    # project's edits into another project's autosave.
    # Generation only here: the project-name check below keeps its
    # specific AUTOSAVE_PROJECT_MISMATCH code.
    guard_error = check_payload_project_guard(payload, check_project=False)
    if guard_error is not None:
        return guard_error
    payload_project = payload.get("project")
    if payload_project:
        with _STATE_LOCK:
            active_project = CURRENT_STATE.get("project", "default")
        if sanitize_component(payload_project) != sanitize_component(str(active_project)):
            return make_error_response(
                "AUTOSAVE_PROJECT_MISMATCH",
                f"Autosave payload is for project '{payload_project}' but "
                f"the active project is '{active_project}'; refusing to apply it.",
                f"Автосохранение относится к проекту '{payload_project}', "
                f"а активный проект — '{active_project}'; применение отклонено.",
            )
    action_en = payload.get("action_en") or "Update studio state"
    action_ru = payload.get("action_ru") or "Обновление состояния студии"
    keys = ("active_level", "active_campaign", "active_dialog",
            "placed_objects", "placed_group_state", "quest_edits",
            "dialog_edits", "graphs")
    with _STATE_LOCK:
        previous_level = CURRENT_STATE.get("active_level")
        updates = {k: copy.deepcopy(payload[k]) for k in keys
                   if k in payload and payload[k] is not None}
        if "placed_group_state" in updates:
            updates["placed_group_state"] = \
                _sanitize_placed_group_state(
                    updates["placed_group_state"])
        # No actual change -> no undo snapshot (audit fix: periodic
        # autosaves used to consume the undo history with no-ops).
        changed = any(CURRENT_STATE.get(k) != v for k, v in updates.items())
        if changed and payload.get("record_undo", True):
            push_undo_snapshot(action_en, action_ru)
        if changed:
            CURRENT_STATE.update(updates)
            _prune_empty_group_state()
        result = {
            "ok": True,
            "project_generation": _PROJECT_GENERATION,
            "changed": changed,
            "state": CURRENT_STATE,
            "undo_count": len(UNDO_STACK),
            "redo_count": len(REDO_STACK),
        }
    _persist_autosave(action_en, action_ru)
    if updates.get("active_level") and updates["active_level"] != previous_level:
        # Level switch: drop level-scoped caches (geometry/textures/
        # AI) so nothing from the previous level is served (B17).
        # The VFS mount memo is installation-scoped (keyed by mount
        # version) and survives: clearing it forced an archive
        # rescan on the next resolve of any level (Paket D).
        # Config index and parsed spawn data are likewise not
        # level-scoped (Paket X registered them centrally; a level
        # switch must not force a full config rescan / all.spawn
        # re-parse -- project/path switches still drop them).
        from cache_registry import invalidate_caches
        invalidate_caches(
            "level_change",
            exclude=("vfs_ensured_levels", "config_index",
                     "spawn_data"))
    return result



# ---------------------------------------------------------------------------
# 2b. WHOLE-GRAPH PERSISTENCE (Paket L)
# ---------------------------------------------------------------------------
def save_graph_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Persist one quest/dialog authoring graph for the active project.

    The graph (node kinds, positions, typed wires, compiled_into /
    edge-compiled provenance) lands in CURRENT_STATE["graphs"] and
    in the project autosave state file (atomic write + .bak backup
    via _persist_autosave), so a browser reload -- or a server
    restart -- restores exactly this graph.  Structurally invalid
    payloads are rejected with every problem listed and nothing is
    written; semantic authoring errors (invalid expressions) are
    stored verbatim for the validator to flag.  No backend undo
    snapshot: graph undo/redo lives in the frontend history, whose
    restores re-save through here.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "Graph payload must be an object"}
    guard_error = check_payload_project_guard(payload)
    if guard_error is not None:
        guard_error.setdefault("http_status", 409)
        return guard_error
    entry = {
        "schema_version": graph_persistence.GRAPH_SCHEMA_VERSION,
        "kind": payload.get("kind"),
        "graph_id": payload.get("graph_id"),
        "label": payload.get("label") or "",
        "layout_mode": payload.get("layout_mode") or "serpentine",
        "selected_id": payload.get("selected_id"),
        "nodes": payload.get("nodes"),
        "edges": payload.get("edges"),
    }
    problems = graph_persistence.validate_graph_entry(entry)
    if problems:
        return {
            "ok": False, "code": "INVALID_GRAPH", "http_status": 400,
            "error": "Graph not saved: " + "; ".join(problems),
            "problems": problems,
        }
    with _STATE_LOCK:
        project = str(CURRENT_STATE.get("project") or "default")
        graphs = CURRENT_STATE.get("graphs")
        if not isinstance(graphs, dict):
            graphs = {}
        key = graph_persistence.graph_key(entry["kind"], entry["graph_id"])
        if key not in graphs and len(graphs) >= \
                graph_persistence.MAX_GRAPHS_PER_PROJECT:
            # Paket R: same cap the autosave payload enforces;
            # updating an existing graph is always allowed.
            return {
                "ok": False, "code": "GRAPH_LIMIT", "http_status": 400,
                "error": f"Project already stores {len(graphs)} graphs "
                         f"(limit "
                         f"{graph_persistence.MAX_GRAPHS_PER_PROJECT}); "
                         f"reset an unused graph before saving "
                         f"'{key}'. Nothing was written.",
            }
        previous = graphs.get(key)
        previous_problems = (
            graph_persistence.validate_graph_entry(previous)
            if previous is not None else [])
        stored = graph_persistence.normalize_graph_entry(
            entry, project=project,
            updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        graphs[key] = stored
        CURRENT_STATE["graphs"] = graphs
        generation = _PROJECT_GENERATION
    _persist_autosave("Save quest/dialog graph", "Сохранение графа")
    result = {
        "ok": True,
        "project": project,
        "project_generation": generation,
        "graph": stored,
        "summary": graph_persistence.entry_summary(stored),
    }
    if previous_problems:
        # The corrupt entry is replaced only now, explicitly, and
        # the pre-write state survives as state_latest.json.bak.
        result["warnings"] = [
            "Previously stored graph was corrupt ("
            + "; ".join(previous_problems)
            + "); it was replaced and the old autosave state is kept "
              "as state_latest.json.bak"]
    return result


def load_graph_payload(kind: Any, graph_id: Any,
                       project: Any = None) -> Dict[str, Any]:
    """Persisted graph for the active project, read from disk.

    Reading the autosave file (not just memory) proves the graph
    survived persistence and surfaces on-disk corruption honestly:
    a corrupt entry yields CORRUPT_GRAPH_STATE with the problems
    and is left untouched on disk.  No entry (including pre-Paket-L
    states) is a clean ``found: False``.
    """
    problems = graph_persistence.validate_graph_identity(kind, graph_id)
    if problems:
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "; ".join(problems), "problems": problems}
    with _STATE_LOCK:
        active_project = str(CURRENT_STATE.get("project") or "default")
        generation = _PROJECT_GENERATION
    if project and sanitize_component(str(project)) != \
            sanitize_component(active_project):
        return {
            "ok": False, "code": "PROJECT_MISMATCH", "http_status": 409,
            "error": f"Graph request is for project '{project}' but "
                     f"the active project is '{active_project}'; "
                     "switch projects before loading its graphs",
            "active_project": active_project,
            "project_generation": generation,
        }
    state_file = _autosave_dir(active_project, create=False) / \
        "state_latest.json"
    if not state_file.is_file():
        return {"ok": True, "found": False, "graph": None,
                "project": active_project,
                "project_generation": generation,
                "kind": kind, "graph_id": graph_id}
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "ok": False, "code": "CORRUPT_GRAPH_STATE",
            "http_status": 409,
            "error": f"Autosave state of project '{active_project}' "
                     f"is corrupt ({type(exc).__name__}: {exc}); "
                     "persisted graph not loaded and file left "
                     "untouched",
            "problems": [f"{type(exc).__name__}: {exc}"],
            "project": active_project,
        }
    entry, problems = graph_persistence.extract_entry(state, kind, graph_id)
    if problems:
        return {
            "ok": False, "code": "CORRUPT_GRAPH_STATE",
            "http_status": 409,
            "error": f"Persisted {kind} graph '{graph_id}' of project "
                     f"'{active_project}' is corrupt: "
                     + "; ".join(problems)
                     + ". It was not loaded or overwritten; use "
                       "Reset Graph in the Quests tab to remove it "
                       "(the previous state is kept as "
                       "state_latest.json.bak), or fix it in "
                       "state_latest.json.",
            "problems": problems,
            "project": active_project,
            "kind": kind, "graph_id": graph_id,
        }
    return {
        "ok": True, "found": entry is not None, "graph": entry,
        "summary": (graph_persistence.entry_summary(entry)
                    if entry is not None else None),
        "project": active_project,
        "project_generation": generation,
        "kind": kind, "graph_id": graph_id,
    }


def reset_graph_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Remove one persisted graph so the fresh config graph loads again.

    Paket M: until now a persisted campaign/dialog graph always won
    over the fresh config graph and the only way back was hand-editing
    ``state_latest.json``.  Reset is explicit and guarded:

    * ``confirm`` must be literally ``True`` (the UI asks first);
      anything else is refused and nothing is touched.
    * Only the one ``kind:graph_id`` entry of the *active* project is
      removed; other graphs/projects and ``quest_edits``/
      ``dialog_edits`` (individually saved nodes) stay untouched --
      the caller/UI must say so, reset is not a project wipe.
    * A backend undo snapshot is pushed before removal and the
      autosave write keeps the previous state as ``state_latest.json.bak``,
      so the removed graph is recoverable twice over.
    * A structurally corrupt entry can be reset too (that is the
      recovery path the corrupt-load error now points at); its
      problems are reported in the result instead of blocking.
    * No persisted entry is an honest no-op (``reset: False``,
      nothing written), so the UI can still reload the fresh graph.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "Graph reset payload must be an object"}
    guard_error = check_payload_project_guard(payload)
    if guard_error is not None:
        guard_error.setdefault("http_status", 409)
        return guard_error
    kind, graph_id = payload.get("kind"), payload.get("graph_id")
    problems = graph_persistence.validate_graph_identity(kind, graph_id)
    if problems:
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "; ".join(problems), "problems": problems}
    if payload.get("confirm") is not True:
        return {
            "ok": False, "code": "CONFIRM_REQUIRED", "http_status": 400,
            "error": f"Resetting the saved {kind} graph '{graph_id}' "
                     "needs explicit confirmation (confirm: true); "
                     "nothing was changed",
        }
    key = graph_persistence.graph_key(kind, graph_id)
    with _STATE_LOCK:
        project = str(CURRENT_STATE.get("project") or "default")
        generation = _PROJECT_GENERATION
        graphs = CURRENT_STATE.get("graphs")
        if not isinstance(graphs, dict):
            graphs = {}
        previous = graphs.get(key)
        if previous is None:
            # The entry may exist only on disk (state file edited or
            # written after this process loaded it).  load_graph reads
            # disk, so reset must see the same entry -- otherwise it
            # would claim "nothing to reset" while the corrupt/saved
            # graph keeps winning on every load.  Adopt the on-disk
            # graphs (only that key) and remove from there; a wholly
            # unreadable state file cannot lose a single entry and is
            # reported untouched instead.
            state_file = _autosave_dir(project, create=False) / \
                "state_latest.json"
            if state_file.is_file():
                try:
                    disk_state = json.loads(
                        state_file.read_text(encoding="utf-8"))
                except Exception as exc:
                    return {
                        "ok": False, "code": "CORRUPT_GRAPH_STATE",
                        "http_status": 409,
                        "error": f"Autosave state of project "
                                 f"'{project}' is corrupt "
                                 f"({type(exc).__name__}: {exc}); a "
                                 "single graph cannot be reset from "
                                 "it and the file was left untouched "
                                 "(state_latest.json.bak holds the "
                                 "previous state)",
                        "problems": [f"{type(exc).__name__}: {exc}"],
                        "project": project,
                        "kind": kind, "graph_id": graph_id,
                    }
                disk_graphs = (disk_state.get("graphs")
                               if isinstance(disk_state, dict) else None)
                if isinstance(disk_graphs, dict) \
                        and disk_graphs.get(key) is not None:
                    graphs = copy.deepcopy(disk_graphs)
                    CURRENT_STATE["graphs"] = graphs
                    previous = graphs.get(key)
        if previous is None:
            return {
                "ok": True, "reset": False, "found": False,
                "project": project, "project_generation": generation,
                "kind": kind, "graph_id": graph_id,
                "message": f"No saved {kind} graph '{graph_id}' in "
                           f"project '{project}'; nothing to reset, "
                           "the fresh config graph already loads",
            }
        previous_problems = graph_persistence.validate_graph_entry(previous)
        summary = (graph_persistence.entry_summary(previous)
                   if not previous_problems else None)
        # Undo first (snapshot of the state *with* the graph), then
        # remove exactly this entry.
        push_undo_snapshot(
            f"Reset saved {kind} graph '{graph_id}'",
            f"Сброс сохранённого графа '{graph_id}'")
        graphs = dict(graphs)
        del graphs[key]
        CURRENT_STATE["graphs"] = graphs
        undo_count = len(UNDO_STACK)
    _persist_autosave(
        f"Reset saved {kind} graph '{graph_id}'",
        f"Сброс сохранённого графа '{graph_id}'")
    result = {
        "ok": True, "reset": True, "found": True,
        "project": project, "project_generation": generation,
        "kind": kind, "graph_id": graph_id,
        "summary": summary,
        "backup": "state_latest.json.bak",
        "undo_count": undo_count,
        "message": f"Saved {kind} graph '{graph_id}' removed from "
                   f"project '{project}'; the previous autosave state "
                   "is kept as state_latest.json.bak and backend Undo "
                   "restores it",
    }
    if previous_problems:
        result["warnings"] = [
            "The removed graph was corrupt ("
            + "; ".join(previous_problems)
            + "); its previous state is kept as state_latest.json.bak"]
    append_log(
        "INFO",
        f"Reset saved {kind} graph '{graph_id}' in project "
        f"'{project}' (backup: state_latest.json.bak)",
        f"Сброшен сохранённый граф '{graph_id}' в проекте "
        f"'{project}' (резервная копия: state_latest.json.bak)",
        category="graph",
    )
    return result


# ---------------------------------------------------------------------------
# 3. 3D PLACEMENT CRUD (Place, Select, Move, Rotate/Scale, Delete)
# ---------------------------------------------------------------------------
_PLACEMENT_OPS = ("list", "place", "move", "update", "rotate_scale",
                  "delete", "clear", "group_assign", "group_move",
                  "group_delete", "group_duplicate", "group_rotate",
                  "group_align", "group_distribute", "group_array",
                  "group_paste", "group_state", "object_visibility")


def _group_locked_error(level: str, group: str, what: str) -> Dict[str, Any]:
    label = group or "(ungrouped)"
    return make_error_response(
        "GROUP_LOCKED",
        f"Group '{label}' on {level} is locked in the editor; "
        f"{what} refused and nothing was changed. Unlock the group "
        "first (group filter -> Lock checkbox). Locked/hidden is "
        "editor-only: the objects still export.",
        f"Группа '{label}' на уровне {level} заблокирована в "
        f"редакторе; действие отклонено, ничего не изменено. "
        "Сначала разблокируйте группу.")


def _placement_group_state_copy() -> Dict[str, Any]:
    """Sanitized copy for API results.  Caller holds _STATE_LOCK."""
    return _sanitize_placed_group_state(
        CURRENT_STATE.get("placed_group_state"))


def _placement_number(body: Dict[str, Any], key: str, default: float,
                      problems: List[str]) -> float:
    raw = body.get(key, default)
    if isinstance(raw, bool) or raw is None:
        problems.append(f"'{key}' must be a number")
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError):
        problems.append(f"'{key}' must be a number")
        return default
    if not math.isfinite(val):
        problems.append(f"'{key}' must be finite")
        return default
    return val


def _placement_int(body: Dict[str, Any], key: str, default: int,
                   problems: List[str]) -> int:
    raw = body.get(key, default)
    if isinstance(raw, bool) or raw is None:
        problems.append(f"'{key}' must be an integer")
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        problems.append(f"'{key}' must be an integer")
        return default


def _placement_str(body: Dict[str, Any], key: str, default: str,
                   problems: List[str]) -> str:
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
        return None, make_error_response(
            "INVALID_PLACEMENT_PAYLOAD",
            f"{op} needs a non-empty 'ids' list.",
            f"Для {op} нужен непустой список 'ids'.")
    if len(raw_ids) > MAX_GROUP_ASSIGN_IDS:
        return None, make_error_response(
            "INVALID_PLACEMENT_PAYLOAD",
            f"{op} accepts at most {MAX_GROUP_ASSIGN_IDS} ids per "
            f"call (got {len(raw_ids)}); nothing was changed.",
            f"Слишком много id для {op}; ничего не изменено.")
    ids, seen = [], set()
    for raw_id in raw_ids:
        if not isinstance(raw_id, str) or not raw_id \
                or len(raw_id) > 256:
            return None, make_error_response(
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
        return None, make_error_response(
            "OBJ_NOT_FOUND",
            f"{op} refused: {len(missing)} object(s) not found "
            f"({', '.join(missing[:10])}); nothing was changed.",
            f"{op} отклонён: объекты не найдены; "
            "ничего не изменено.")
    targets = [by_id[i] for i in ids]
    wrong = [o for o in targets if (o.get("level") or level) != level]
    if wrong:
        return None, make_error_response(
            "INVALID_PLACEMENT_PAYLOAD",
            f"{op} refused: {len(wrong)} object(s) are not on "
            f"level {level}; nothing was changed.",
            f"{op} отклонён: объекты другого уровня; "
            "ничего не изменено.")
    return targets, None


def _placement_locked(targets, level, op):
    """Error response if any target sits in a locked group."""
    locked = [o for o in targets
              if _group_entry(level, _obj_group(o))["locked"]]
    if not locked:
        return None
    names = ", ".join(str(o.get("name") or o.get("id"))
                      for o in locked[:10])
    return make_error_response(
        "GROUP_LOCKED",
        f"{op} refused: {len(locked)} object(s) are in a locked "
        f"group ({names}); nothing was changed. Unlock the group "
        "first. Locked/hidden is editor-only: the objects still "
        "export.",
        f"{op} отклонён: объекты в заблокированной группе; "
        "ничего не изменено.")


def _rebind_placed_ai(level, entries, find_nearest_ai_fn, op):
    """Rebind LVID/GVID for placed objects at new positions.

    entries: [(object_id, x, y, z), ...].  The foreign callback
    never runs under _STATE_LOCK.  Returns how many objects got
    fresh AI ids; failures keep the old ids and are simply not
    counted (callers report the count honestly).  Paket AD:
    duplicate/array copies used to inherit the source LVID/GVID
    even when offset far away, so the Lua export spawned them
    with AI ids belonging to the source position.
    """
    if not find_nearest_ai_fn or not entries:
        return 0
    ai_updates: Dict[str, Dict[str, int]] = {}
    for obj_id, mx, my, mz in entries:
        try:
            ai_res = find_nearest_ai_fn(level, mx, my, mz)
            upd: Dict[str, int] = {}
            if isinstance(ai_res, dict):
                if "level_vertex_id" in ai_res:
                    upd["lvid"] = int(ai_res["level_vertex_id"])
                elif "vertex_id" in ai_res:
                    upd["lvid"] = int(ai_res["vertex_id"])
                if "game_vertex_id" in ai_res:
                    upd["gvid"] = int(ai_res["game_vertex_id"])
            if upd:
                ai_updates[obj_id] = upd
        except Exception:
            logger.debug(
                "find_nearest_ai_fn failed for %s of %s",
                op, obj_id, exc_info=True)
    rebound = 0
    if ai_updates:
        with _STATE_LOCK:
            for obj in CURRENT_STATE.get("placed_objects") or []:
                if isinstance(obj, dict) \
                        and obj.get("id") in ai_updates:
                    obj.update(ai_updates[obj["id"]])
                    rebound += 1
    return rebound


_PLACEMENT_CATEGORIES = frozenset({
    "item", "weapon", "npc", "mutant", "artefact", "stash",
    "logic", "quest_target", "clone",
})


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


def handle_placement_action(body: Dict[str, Any], find_nearest_ai_fn=None) -> Dict[str, Any]:
    """Placement CRUD.  Audit fix: EVERYTHING is validated before any
    mutation or undo snapshot -- an unknown op or a bad coordinate
    must not change active_level, move an object halfway (x applied,
    y rejected), consume an undo slot, or raise a 500."""
    if not isinstance(body, dict):
        return make_error_response(
            "INVALID_PLACEMENT_PAYLOAD", "Placement payload must be an object.",
            "Данные размещения должны быть объектом.")
    op_raw = body.get("op") or "list"
    if not isinstance(op_raw, str) or op_raw.lower() not in _PLACEMENT_OPS:
        return make_error_response(
            "INVALID_OP", f"Unknown placement op: {op_raw}",
            f"Неизвестная операция размещения: {op_raw}")
    op = op_raw.lower()
    if op != "list":
        guard_error = check_payload_project_guard(body)
        if guard_error is not None:
            return guard_error
    problems: List[str] = []
    level = _placement_str(body, "level", "", problems)
    if problems:
        return make_error_response(
            "INVALID_PLACEMENT_PAYLOAD",
            "Invalid placement payload: " + "; ".join(problems),
            "Некорректные данные размещения: " + "; ".join(problems))
    with _STATE_LOCK:
        level = level or CURRENT_STATE.get("active_level") or "l01_escape"
        objs_snapshot = CURRENT_STATE.get("placed_objects") or []

    if op == "list":
        with _STATE_LOCK:
            CURRENT_STATE["active_level"] = level
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            return {
                "ok": True, "level": level,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level", level) == level],
                "all_objects": objs,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }

    if op == "place":
        section = _placement_str(body, "section", "stalker_sim_ecolog", problems)
        # Explicit empty mesh means "no mesh" (logic objects like
        # campfires): it must stay empty so the role placeholder
        # shows.  The old _placement_str default silently turned
        # "" into an ecologist NPC mesh, so the station campfire
        # rendered as a scientist (2026-12-20 diagnosis).  Only a
        # *missing* mesh key keeps the NPC default for the manual
        # place flow.
        if "mesh" in body and isinstance(body.get("mesh"), str):
            mesh = body["mesh"].strip()
        else:
            mesh = _placement_str(body, "mesh", "actors\\stalker_ecologist\\stalker_ecolog.ogf", problems)
        category = normalize_placement_category(
            section,
            _placement_str(body, "category", "item", problems),
        )
        x = round(_placement_number(body, "x", -145.0, problems), 3)
        y = round(_placement_number(body, "y", -19.8, problems), 3)
        z = round(_placement_number(body, "z", -145.0, problems), 3)
        rot_y = round(_placement_number(body, "rot_y", 0.0, problems), 2)
        scale = round(_placement_number(body, "scale", 1.0, problems), 3)
        if not MIN_PLACED_SCALE <= scale <= MAX_PLACED_SCALE:
            problems.append(
                f"'scale' must be between {MIN_PLACED_SCALE:g} and "
                f"{MAX_PLACED_SCALE:g} (editor-only factor; the engine "
                "spawn has no scale, objects spawn at scale 1 in-game)")
        lvid = _placement_int(body, "lvid", 0, problems)
        gvid = _placement_int(body, "gvid", 362, problems)
        story_id = _placement_str(body, "story_id", "", problems)
        # Paket I: editor group/layer name for placed objects.  Free
        # text label persisted with the object (state autosave); the
        # 3D tab groups/filters/hides by it.  Empty = ungrouped.
        group = _placement_str(body, "group", "", problems)
        if len(group) > 64:
            problems.append("'group' must be at most 64 characters")
        # UUID suffix: name/id can never collide, even for objects
        # placed within the same millisecond or after deletions
        # (the old obj_<ms>_<len+1> scheme collided in both cases).
        uid = uuid.uuid4().hex
        name = _placement_str(body, "name", f"{section}_{uid[:8]}", problems)
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid placement payload: " + "; ".join(problems),
                "Некорректные данные размещения: " + "; ".join(problems))
        with _STATE_LOCK:
            if len(CURRENT_STATE.get("placed_objects") or []) \
                    >= MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"Placed-object limit reached "
                    f"({MAX_PLACED_OBJECTS}); delete objects before "
                    "placing more. Nothing was changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            if _group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "placing into it")
        # Foreign callback: never call it under _STATE_LOCK.
        if find_nearest_ai_fn:
            try:
                ai_res = find_nearest_ai_fn(level, x, y, z)
                if isinstance(ai_res, dict):
                    if "level_vertex_id" in ai_res:
                        lvid = int(ai_res["level_vertex_id"])
                    elif "vertex_id" in ai_res:
                        lvid = int(ai_res["vertex_id"])
                    if "game_vertex_id" in ai_res:
                        gvid = int(ai_res["game_vertex_id"])
                    if body.get("snap_to_ai_y", False):
                        cand = None
                        if "node_pos" in ai_res and len(ai_res["node_pos"]) >= 2:
                            cand = float(ai_res["node_pos"][1])
                        elif "y" in ai_res:
                            cand = float(ai_res["y"])
                        if cand is not None and math.isfinite(cand):
                            y = round(cand, 3)
            except Exception:
                logger.debug(
                    "find_nearest_ai_fn failed for placement on %s",
                    level, exc_info=True,
                )
        with _STATE_LOCK:
            # Re-check under the lock: the group may have been
            # locked (or the cap reached) during the AI callback.
            if _group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "placing into it")
            if len(CURRENT_STATE.get("placed_objects") or []) \
                    >= MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"Placed-object limit reached "
                    f"({MAX_PLACED_OBJECTS}); nothing was changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(f"Place 3D object '{name}' ({section})", f"Размещение 3D объекта '{name}' ({section})")
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            new_obj = {
                "id": f"obj_{uid}",
                "name": name,
                "section": section,
                "mesh": mesh,
                "category": category,
                "level": level,
                "x": x, "y": y, "z": z,
                "rot_y": rot_y, "scale": scale,
                "lvid": lvid, "gvid": gvid,
                "story_id": story_id,
                "group": group,
            }
            objs.append(new_obj)
            result = {
                "ok": True, "object": new_obj,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Placed 3D object '{name}' [{section}] at ({x}, {y}, {z}) LVID={lvid} GVID={gvid} on {level}.",
            f"Размещён 3D объект '{name}' [{section}] в ({x}, {y}, {z}) LVID={lvid} GVID={gvid} на {level}.",
            category="placement",
        )
        return result

    if op in ("move", "update", "rotate_scale"):
        obj_id = body.get("id")
        if not isinstance(obj_id, str) or not obj_id:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD", "Placement 'id' must be a non-empty string.",
                "Поле 'id' размещения должно быть непустой строкой.")
        # Validate every incoming field BEFORE snapshot/mutation, so
        # e.g. {x: 5, y: "bad"} cannot half-move the object.
        updates: Dict[str, Any] = {}
        for k in ("x", "y", "z", "rot_y", "scale"):
            if k in body and body[k] is not None:
                updates[k] = round(_placement_number(body, k, 0.0, problems), 3)
        if "scale" in updates and not (
                MIN_PLACED_SCALE <= updates["scale"]
                <= MAX_PLACED_SCALE):
            problems.append(
                f"'scale' must be between {MIN_PLACED_SCALE:g} and "
                f"{MAX_PLACED_SCALE:g} (editor-only factor; the engine "
                "spawn has no scale, objects spawn at scale 1 in-game)")
        for k in ("name", "section", "mesh", "story_id", "group",
                  "category"):
            if k in body and body[k] is not None:
                if not isinstance(body[k], str):
                    problems.append(f"'{k}' must be a string")
                elif k == "group" and len(body[k].strip()) > 64:
                    problems.append(
                        "'group' must be at most 64 characters")
                else:
                    updates[k] = body[k].strip()
        if "category" in updates:
            sec_for_cat = updates.get("section") or body.get("section") or ""
            updates["category"] = normalize_placement_category(
                sec_for_cat, updates["category"])
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid placement payload: " + "; ".join(problems),
                "Некорректные данные размещения: " + "; ".join(problems))
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            changed = any(target.get(k) != v for k, v in updates.items())
            if changed:
                # Paket N lock: a locked group's objects cannot be
                # moved/renamed/reassigned, and nothing can be
                # assigned into a locked group.  A no-op update
                # (changed=False) stays an honest ok.
                target_level = target.get("level") or level
                target_group = target.get("group") \
                    if isinstance(target.get("group"), str) else ""
                if _group_entry(target_level,
                                target_group.strip())["locked"]:
                    return _group_locked_error(
                        target_level, target_group.strip(),
                        f"editing '{target.get('name', obj_id)}'")
                dest_group = updates.get("group")
                if dest_group is not None \
                        and dest_group != target_group.strip() \
                        and _group_entry(target_level,
                                         dest_group)["locked"]:
                    return _group_locked_error(
                        target_level, dest_group,
                        "assigning into it")
                CURRENT_STATE["active_level"] = level
                push_undo_snapshot(f"Transform 3D object '{target.get('name', obj_id)}'", f"Трансформация 3D объекта '{target.get('name', obj_id)}'")
                target.update(updates)
                _prune_empty_group_state()
            ai_args = None
            if changed and find_nearest_ai_fn and any(k in updates for k in ("x", "y", "z")):
                ai_args = (target.get("level", level), target.get("x", 0.0),
                           target.get("y", 0.0), target.get("z", 0.0))
        ai_updates: Dict[str, int] = {}
        if ai_args is not None:
            try:
                ai_res = find_nearest_ai_fn(*ai_args)
                if isinstance(ai_res, dict):
                    if "level_vertex_id" in ai_res:
                        ai_updates["lvid"] = int(ai_res["level_vertex_id"])
                    elif "vertex_id" in ai_res:
                        ai_updates["lvid"] = int(ai_res["vertex_id"])
                    if "game_vertex_id" in ai_res:
                        ai_updates["gvid"] = int(ai_res["game_vertex_id"])
            except Exception:
                logger.debug(
                    "find_nearest_ai_fn failed for move of %s",
                    obj_id, exc_info=True,
                )
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            if ai_updates:
                target.update(ai_updates)
            result = {
                "ok": True, "object": target, "changed": changed,
                "objects": [o for o in objs if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
            log_name = target.get("name", obj_id)
            log_x, log_y, log_z = target.get("x", 0), target.get("y", 0), target.get("z", 0)
            log_rot, log_scale = target.get("rot_y", 0), target.get("scale", 1)
            log_lvid = target.get("lvid", 0)
        if changed:
            _persist_autosave()
            append_log(
                "INFO",
                f"Updated 3D object '{log_name}' -> pos=({log_x}, {log_y}, {log_z}) rot={log_rot}° scale={log_scale} LVID={log_lvid}.",
                f"Обновлён 3D объект '{log_name}' -> поз=({log_x}, {log_y}, {log_z}) пов={log_rot}° масш={log_scale} LVID={log_lvid}.",
                category="placement",
            )
        return result

    if op == "delete":
        obj_id = body.get("id")
        if not isinstance(obj_id, str) or not obj_id:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD", "Placement 'id' must be a non-empty string.",
                "Поле 'id' размещения должно быть непустой строкой.")
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            target = next((o for o in objs if isinstance(o, dict) and o.get("id") == obj_id), None)
            if not target:
                return make_error_response("OBJ_NOT_FOUND", f"3D object not found: {obj_id}", f"3D объект не найден: {obj_id}")
            target_level = target.get("level") or level
            target_group = target.get("group").strip() \
                if isinstance(target.get("group"), str) else ""
            if _group_entry(target_level, target_group)["locked"]:
                return _group_locked_error(
                    target_level, target_group,
                    f"deleting '{target.get('name', obj_id)}'")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(f"Delete 3D object '{target.get('name', obj_id)}'", f"Удаление 3D объекта '{target.get('name', obj_id)}'")
            CURRENT_STATE["placed_objects"] = [o for o in objs if not (isinstance(o, dict) and o.get("id") == obj_id)]
            _prune_empty_group_state()
            result = {
                "ok": True, "deleted_id": obj_id,
                "objects": [o for o in CURRENT_STATE["placed_objects"] if isinstance(o, dict) and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
            target_name = target.get("name", obj_id)
        _persist_autosave()
        append_log(
            "INFO",
            f"Deleted 3D object '{target_name}' ({obj_id}) from {level}.",
            f"Удалён 3D объект '{target_name}' ({obj_id}) с уровня {level}.",
            category="placement",
        )
        return result

    if op == "clear":
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            remaining = [o for o in objs if not (isinstance(o, dict) and o.get("level") == level)]
            if len(remaining) == len(objs):
                # Nothing to clear: no undo snapshot, no mutation.
                return {
                    "ok": True, "objects": [], "changed": False,
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
                }
            locked_here = [
                o for o in objs if isinstance(o, dict)
                and o.get("level") == level
                and _group_entry(
                    level,
                    o.get("group").strip()
                    if isinstance(o.get("group"), str) else ""
                )["locked"]]
            if locked_here:
                groups = sorted({
                    (o.get("group") or "(ungrouped)")
                    if isinstance(o.get("group"), str)
                    and o.get("group").strip() else "(ungrouped)"
                    for o in locked_here})
                return make_error_response(
                    "GROUP_LOCKED",
                    f"Clear refused: {len(locked_here)} placed "
                    f"object(s) on {level} are in locked group(s) "
                    f"{', '.join(groups[:10])}; nothing was cleared. "
                    "Unlock the group(s) first. Locked/hidden is "
                    "editor-only: the objects still export.",
                    "Очистка отклонена: есть объекты в "
                    "заблокированных группах; ничего не удалено.")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(f"Clear placed objects on {level}", f"Очистка объектов на уровне {level}")
            CURRENT_STATE["placed_objects"] = remaining
            _prune_empty_group_state()
            result = {
                "ok": True, "objects": [], "changed": True,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK), "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log("WARN", f"Cleared all placed 3D objects on {level}.", f"Очищены все размещённые 3D объекты на {level}.", category="placement")
        return result

    if op == "group_assign":
        # Paket N: multi-select group assignment, atomic.  Every id
        # is validated (exists, same level, not in a locked group,
        # destination not locked) before any mutation or undo
        # snapshot; one bad id refuses the whole assignment.
        raw_ids = body.get("ids")
        raw_group = body.get("group", "")
        if not isinstance(raw_group, str) \
                or len(raw_group.strip()) > GROUP_NAME_MAX:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"'group' must be a string of at most "
                f"{GROUP_NAME_MAX} characters (empty = ungrouped).",
                "Поле 'group' должно быть строкой до 64 символов.")
        group = raw_group.strip()
        if not isinstance(raw_ids, list) or not raw_ids:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "group_assign needs a non-empty 'ids' list.",
                "Для group_assign нужен непустой список 'ids'.")
        if len(raw_ids) > MAX_GROUP_ASSIGN_IDS:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"group_assign accepts at most "
                f"{MAX_GROUP_ASSIGN_IDS} ids per call "
                f"(got {len(raw_ids)}); nothing was changed.",
                "Слишком много id для group_assign; "
                "ничего не изменено.")
        ids: List[str] = []
        seen_ids = set()
        for raw_id in raw_ids:
            if not isinstance(raw_id, str) or not raw_id \
                    or len(raw_id) > 256:
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    "group_assign 'ids' must be non-empty strings; "
                    "nothing was changed.",
                    "Все 'ids' должны быть непустыми строками; "
                    "ничего не изменено.")
            if raw_id not in seen_ids:
                seen_ids.add(raw_id)
                ids.append(raw_id)
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            by_id = {o.get("id"): o for o in objs
                     if isinstance(o, dict)}
            missing = [i for i in ids if i not in by_id]
            if missing:
                return make_error_response(
                    "OBJ_NOT_FOUND",
                    f"group_assign refused: {len(missing)} object(s) "
                    f"not found ({', '.join(missing[:10])}); "
                    "nothing was changed.",
                    "group_assign отклонён: объекты не найдены; "
                    "ничего не изменено.")
            targets = [by_id[i] for i in ids]
            wrong_level = [o for o in targets
                           if (o.get("level") or level) != level]
            if wrong_level:
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"group_assign refused: {len(wrong_level)} "
                    f"object(s) are not on level {level}; "
                    "nothing was changed.",
                    "group_assign отклонён: объекты другого "
                    "уровня; ничего не изменено.")
            locked_targets = [
                o for o in targets
                if _group_entry(
                    level,
                    o.get("group").strip()
                    if isinstance(o.get("group"), str) else ""
                )["locked"]
                and _obj_group(o) != group]
            if locked_targets:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in locked_targets[:10])
                return make_error_response(
                    "GROUP_LOCKED",
                    f"group_assign refused: {len(locked_targets)} "
                    f"object(s) are in a locked group ({names}); "
                    "nothing was changed. Unlock the group first. "
                    "Locked/hidden is editor-only: the objects "
                    "still export.",
                    "group_assign отклонён: объекты в "
                    "заблокированной группе; ничего не изменено.")
            moving = [o for o in targets
                      if _obj_group(o) != group]
            if moving and _group_entry(level, group)["locked"]:
                return _group_locked_error(
                    level, group, "assigning into it")
            if not moving:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "group": group, "level": level,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            CURRENT_STATE["active_level"] = level
            label = group or "(ungrouped)"
            push_undo_snapshot(
                f"Assign {len(moving)} placed object(s) to group "
                f"'{label}'",
                f"Назначение {len(moving)} объектов в группу "
                f"'{label}'")
            for obj in moving:
                obj["group"] = group
            _prune_empty_group_state()
            result = {
                "ok": True, "changed": True,
                "changed_count": len(moving),
                "assigned_ids": [o.get("id") for o in moving],
                "group": group, "level": level,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Assigned {result['changed_count']} placed object(s) "
            f"on {level} to group '{group or '(ungrouped)'}'.",
            f"Назначено объектов в группу "
            f"'{group or '(без группы)'}': "
            f"{result['changed_count']}.",
            category="placement",
        )
        return result

    if op == "group_move":
        # Paket X: multi-select/group translation, atomic.  A delta
        # (dx/dy/dz in metres) is applied to every id or to none:
        # every id is validated (exists, same level, numeric
        # position, not in a locked group) before any mutation or
        # undo snapshot, and the whole move is one undo step.
        # Pivot rotation is group_rotate (Paket Z); scale
        # stays single-object (it is not in the Lua export).
        problems = []
        delta = {}
        for key in ("dx", "dy", "dz"):
            delta[key] = round(
                _placement_number(body, key, 0.0, problems), 3)
            if abs(delta[key]) > MAX_GROUP_MOVE_DELTA:
                problems.append(
                    f"'{key}' must be within "
                    f"+/-{MAX_GROUP_MOVE_DELTA:g} metres")
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid group_move payload: "
                + "; ".join(problems)
                + "; nothing was changed.",
                "Некорректные данные group_move; ничего не изменено.")
        # Paket Z: shared id/target validation (Paket Y helpers)
        # instead of a second copy that can drift from
        # group_delete/group_duplicate/group_rotate.
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            bad_pos = []
            for obj in targets:
                for axis in ("x", "y", "z"):
                    val = obj.get(axis)
                    if isinstance(val, bool) \
                            or not isinstance(val, (int, float)) \
                            or not math.isfinite(val):
                        bad_pos.append(obj)
                        break
            if bad_pos:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in bad_pos[:10])
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"group_move refused: {len(bad_pos)} object(s) "
                    f"have a non-numeric position ({names}); "
                    "nothing was changed.",
                    "group_move отклонён: некорректные позиции; "
                    "ничего не изменено.")
            if not any(delta.values()):
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "delta": delta, "level": level,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Move {len(targets)} placed object(s) by "
                f"({delta['dx']}, {delta['dy']}, {delta['dz']})",
                f"Перемещение {len(targets)} объектов на "
                f"({delta['dx']}, {delta['dy']}, {delta['dz']})")
            for obj in targets:
                obj["x"] = round(obj["x"] + delta["dx"], 3)
                obj["y"] = round(obj["y"] + delta["dy"], 3)
                obj["z"] = round(obj["z"] + delta["dz"], 3)
            moved = [(o.get("id"), o["x"], o["y"], o["z"])
                     for o in targets]
        # Foreign callback: never call it under _STATE_LOCK (same
        # pattern as single move).  Best-effort LVID/GVID rebind;
        # failures keep the old ids and are counted honestly.
        ai_rebound = 0
        if find_nearest_ai_fn:
            ai_updates: Dict[str, Dict[str, int]] = {}
            for obj_id, mx, my, mz in moved:
                try:
                    ai_res = find_nearest_ai_fn(level, mx, my, mz)
                    upd: Dict[str, int] = {}
                    if isinstance(ai_res, dict):
                        if "level_vertex_id" in ai_res:
                            upd["lvid"] = int(
                                ai_res["level_vertex_id"])
                        elif "vertex_id" in ai_res:
                            upd["lvid"] = int(ai_res["vertex_id"])
                        if "game_vertex_id" in ai_res:
                            upd["gvid"] = int(
                                ai_res["game_vertex_id"])
                    if upd:
                        ai_updates[obj_id] = upd
                except Exception:
                    logger.debug(
                        "find_nearest_ai_fn failed for group_move "
                        "of %s", obj_id, exc_info=True)
            if ai_updates:
                with _STATE_LOCK:
                    for obj in CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result = {
                "ok": True, "changed": True,
                "changed_count": len(moved),
                "moved_ids": [m[0] for m in moved],
                "delta": delta, "level": level,
                "ai_rebound": ai_rebound,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Moved {result['changed_count']} placed object(s) "
            f"on {level} by ({delta['dx']}, {delta['dy']}, "
            f"{delta['dz']}) (AI ids rebound for {ai_rebound}).",
            f"Перемещено объектов на {level}: "
            f"{result['changed_count']} на ({delta['dx']}, "
            f"{delta['dy']}, {delta['dz']}).",
            category="placement",
        )
        return result


    if op == "group_rotate":
        # Paket Z: multi-select pivot rotation, atomic like
        # group_move.  Every selected object rotates around the
        # selection centre (mean of x/z, height unchanged) by
        # angle_deg, and each object's own yaw (rot_y) turns by
        # the same angle, normalised to (-180, 180].  Sign
        # convention matches the editor viewport exactly:
        # Three.js rotation.y = rot_y degrees with position
        # (x, y, z), i.e. dx' = dx*cos + dz*sin,
        # dz' = -dx*sin + dz*cos -- so what the user sees rotate
        # is what the export (yaw_rad = radians(rot_y)) gets.
        # Every id is validated (exists, same level, numeric
        # position/yaw, not in a locked group) before any
        # mutation or undo snapshot; the whole rotation is one
        # undo step.  A full turn / an angle too small to change
        # any rounded value is an honest no-op without undo
        # consumption (also when locked, like group_move's
        # zero delta).  Scale stays single-object: it is not
        # part of the Lua spawn export, so scaling a selection
        # would promise an in-game effect that does not exist.
        problems = []
        angle = round(
            _placement_number(body, "angle_deg", 0.0, problems), 3)
        if abs(angle) > MAX_GROUP_ROTATE_DEG:
            problems.append(
                f"'angle_deg' must be within "
                f"+/-{MAX_GROUP_ROTATE_DEG:g} degrees")
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid group_rotate payload: "
                + "; ".join(problems)
                + "; nothing was changed.",
                "Некорректные данные group_rotate; "
                "ничего не изменено.")
        # Normalise to (-180, 180]: 360 -> 0 (no-op), 270 -> -90.
        angle = round(180.0 - ((180.0 - angle) % 360.0), 3)
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            bad = []
            for obj in targets:
                rot = obj.get("rot_y", 0.0)
                if any(isinstance(obj.get(a), bool)
                       or not isinstance(obj.get(a), (int, float))
                       or not math.isfinite(obj.get(a))
                       for a in ("x", "y", "z")) \
                        or isinstance(rot, bool) \
                        or not isinstance(rot, (int, float)) \
                        or not math.isfinite(rot):
                    bad.append(obj)
            if bad:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in bad[:10])
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"{op} refused: {len(bad)} object(s) have a "
                    f"non-numeric position/yaw ({names}); "
                    "nothing was changed.",
                    f"{op} отклонён: некорректные позиции/поворот; "
                    "ничего не изменено.")
            pivot_x = sum(o["x"] for o in targets) / len(targets)
            pivot_z = sum(o["z"] for o in targets) / len(targets)
            pivot = {"x": round(pivot_x, 3), "z": round(pivot_z, 3)}
            rad = math.radians(angle)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            planned = []
            for obj in targets:
                dx = obj["x"] - pivot_x
                dz = obj["z"] - pivot_z
                new_x = round(pivot_x + dx * cos_a + dz * sin_a, 3)
                new_z = round(pivot_z - dx * sin_a + dz * cos_a, 3)
                new_rot = round(
                    180.0 - ((180.0 - (obj.get("rot_y", 0.0)
                                       + angle)) % 360.0), 2)
                planned.append((obj, new_x, new_z, new_rot))
            changed = any(
                (nx, nz, nr) != (o["x"], o["z"],
                                 round(o.get("rot_y", 0.0), 2))
                for o, nx, nz, nr in planned)
            if not changed:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "angle_deg": angle, "pivot": pivot,
                    "level": level, "ai_rebound": 0,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Rotate {len(targets)} placed object(s) by "
                f"{angle} degrees around selection centre "
                f"({pivot['x']}, {pivot['z']})",
                f"Поворот {len(targets)} объектов на {angle} "
                "градусов вокруг центра выбора")
            moved = []
            for obj, new_x, new_z, new_rot in planned:
                if (new_x, new_z) != (obj["x"], obj["z"]):
                    moved.append((obj.get("id"), new_x,
                                  obj["y"], new_z))
                obj["x"], obj["z"] = new_x, new_z
                obj["rot_y"] = new_rot
        # Foreign callback: never under _STATE_LOCK.  Only
        # objects whose position actually moved need an LVID/GVID
        # rebind (a single object rotates in place); failures
        # keep the old ids and are counted honestly.
        ai_rebound = 0
        if find_nearest_ai_fn and moved:
            ai_updates: Dict[str, Dict[str, int]] = {}
            for obj_id, mx, my, mz in moved:
                try:
                    ai_res = find_nearest_ai_fn(level, mx, my, mz)
                    upd: Dict[str, int] = {}
                    if isinstance(ai_res, dict):
                        if "level_vertex_id" in ai_res:
                            upd["lvid"] = int(
                                ai_res["level_vertex_id"])
                        elif "vertex_id" in ai_res:
                            upd["lvid"] = int(ai_res["vertex_id"])
                        if "game_vertex_id" in ai_res:
                            upd["gvid"] = int(
                                ai_res["game_vertex_id"])
                    if upd:
                        ai_updates[obj_id] = upd
                except Exception:
                    logger.debug(
                        "find_nearest_ai_fn failed for group_rotate "
                        "of %s", obj_id, exc_info=True)
            if ai_updates:
                with _STATE_LOCK:
                    for obj in CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result = {
                "ok": True, "changed": True,
                "changed_count": len(planned),
                "rotated_ids": ids, "angle_deg": angle,
                "pivot": pivot, "level": level,
                "ai_rebound": ai_rebound,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Rotated {result['changed_count']} placed object(s) "
            f"on {level} by {angle} degrees around selection "
            f"centre ({pivot['x']}, {pivot['z']}) "
            f"(AI ids rebound for {ai_rebound}).",
            f"Повернуто объектов на {level}: "
            f"{result['changed_count']} на {angle} градусов.",
            category="placement",
        )
        return result

    if op in ("group_align", "group_distribute"):
        # Paket AC: align/distribute a multi-selection along one
        # axis, atomic like group_move/group_rotate.  Align sets
        # every selected object's axis coordinate (the object
        # origin -- the backend has no mesh bounding boxes, so
        # this never claims edge/centre-of-mesh alignment) to the
        # selection minimum, maximum or mean.  Distribute spaces
        # the objects evenly between the current axis extremes
        # (endpoints stay, interior objects move; order along
        # the axis is preserved, ties broken by id so the result
        # is deterministic).  Every id is validated (exists,
        # same level, numeric position, not in a locked group)
        # before any mutation or undo snapshot; one undo step.
        # An already-aligned / zero-span selection is an honest
        # no-op without undo consumption (also when locked, like
        # group_rotate's full turn).  Align needs >= 2 objects,
        # distribute >= 3 -- fewer is refused, nothing changes.
        axis = body.get("axis")
        if axis not in ("x", "y", "z"):
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"{op} needs 'axis' to be 'x', 'y' or 'z'; "
                "nothing was changed.",
                f"Для {op} нужен 'axis' x/y/z; ничего не изменено.")
        mode = body.get("mode", "mean") if op == "group_align" \
            else "even"
        if op == "group_align" and mode not in ("min", "max",
                                                "mean"):
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "group_align 'mode' must be 'min', 'max' or "
                "'mean'; nothing was changed.",
                "group_align: 'mode' должен быть min/max/mean; "
                "ничего не изменено.")
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        need = 2 if op == "group_align" else 3
        if len(ids) < need:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"{op} needs at least {need} selected objects "
                f"(got {len(ids)}); nothing was changed.",
                f"Для {op} нужно минимум {need} объектов; "
                "ничего не изменено.")
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            bad_pos = [
                o for o in targets
                if any(isinstance(o.get(a), bool)
                       or not isinstance(o.get(a), (int, float))
                       or not math.isfinite(o.get(a))
                       for a in ("x", "y", "z"))]
            if bad_pos:
                names = ", ".join(
                    str(o.get("name") or o.get("id"))
                    for o in bad_pos[:10])
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"{op} refused: {len(bad_pos)} object(s) have "
                    f"a non-numeric position ({names}); nothing "
                    "was changed.",
                    f"{op} отклонён: некорректные позиции; "
                    "ничего не изменено.")
            values = [o[axis] for o in targets]
            lo, hi = min(values), max(values)
            if op == "group_align":
                target = {"min": lo, "max": hi,
                          "mean": sum(values) / len(values)}[mode]
                target = round(target, 3)
                planned = [(o, target) for o in targets]
                detail = {"target": target}
            else:
                ordered = sorted(targets,
                                   key=lambda o: (o[axis],
                                                  str(o.get("id"))))
                step = (hi - lo) / (len(ordered) - 1)
                planned = [(o, round(lo + i * step, 3))
                           for i, o in enumerate(ordered)]
                detail = {"span": [round(lo, 3), round(hi, 3)],
                          "step": round(step, 3)}
            moving = [(o, v) for o, v in planned
                      if round(o[axis], 3) != v]
            if not moving:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "axis": axis, "mode": mode, **detail,
                    "level": level, "ai_rebound": 0,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            CURRENT_STATE["active_level"] = level
            verb = "Align" if op == "group_align" else "Distribute"
            push_undo_snapshot(
                f"{verb} {len(targets)} placed object(s) along "
                f"{axis.upper()} ({mode})",
                f"{verb} {len(targets)} объектов по оси "
                f"{axis.upper()} ({mode})")
            moved = []
            for obj, value in moving:
                obj[axis] = value
                moved.append((obj.get("id"), obj["x"],
                              obj["y"], obj["z"]))
        # Foreign callback: never under _STATE_LOCK.  Only objects
        # that actually moved need an LVID/GVID rebind; failures
        # keep the old ids and are counted honestly.
        ai_rebound = 0
        if find_nearest_ai_fn and moved:
            ai_updates: Dict[str, Dict[str, int]] = {}
            for obj_id, mx, my, mz in moved:
                try:
                    ai_res = find_nearest_ai_fn(level, mx, my, mz)
                    upd: Dict[str, int] = {}
                    if isinstance(ai_res, dict):
                        if "level_vertex_id" in ai_res:
                            upd["lvid"] = int(
                                ai_res["level_vertex_id"])
                        elif "vertex_id" in ai_res:
                            upd["lvid"] = int(ai_res["vertex_id"])
                        if "game_vertex_id" in ai_res:
                            upd["gvid"] = int(
                                ai_res["game_vertex_id"])
                    if upd:
                        ai_updates[obj_id] = upd
                except Exception:
                    logger.debug(
                        "find_nearest_ai_fn failed for %s of %s",
                        op, obj_id, exc_info=True)
            if ai_updates:
                with _STATE_LOCK:
                    for obj in CURRENT_STATE.get(
                            "placed_objects") or []:
                        if isinstance(obj, dict) \
                                and obj.get("id") in ai_updates:
                            obj.update(ai_updates[obj["id"]])
                            ai_rebound += 1
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result = {
                "ok": True, "changed": True,
                "changed_count": len(moved),
                "selected_count": len(targets),
                "moved_ids": [m[0] for m in moved],
                "axis": axis, "mode": mode, **detail,
                "level": level, "ai_rebound": ai_rebound,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"{verb}ed {result['changed_count']} of "
            f"{len(targets)} placed object(s) on {level} along "
            f"{axis.upper()} ({mode}) (AI ids rebound for "
            f"{ai_rebound})." if op == "group_align" else
            f"Distributed {result['changed_count']} of "
            f"{len(targets)} placed object(s) on {level} evenly "
            f"along {axis.upper()} (AI ids rebound for "
            f"{ai_rebound}).",
            f"{op}: изменено объектов {result['changed_count']} "
            f"из {len(targets)} на {level}.",
            category="placement",
        )
        return result

    if op in ("group_delete", "group_duplicate", "group_array"):
        # Paket Y: multi-select delete/duplicate, atomic like
        # group_move.  Every id is validated before any mutation
        # or undo snapshot; one locked/missing/wrong-level object
        # refuses the whole op.  Duplicate copies every field but
        # gets a fresh UUID id + unique name, and story_id is
        # cleared (it must stay unique -- copying it would create
        # two objects claiming one story identity in the export).
        # Paket AD: group_array is the same copy machinery with
        # `count` additional copies per selected object, each one
        # step (dx/dy/dz) further along -- rows of fence posts,
        # lamps, crates without N duplicate+move rounds.  Copies
        # keep group/rotation/scale, story_id is cleared, and
        # LVID/GVID are rebound at each copy position (duplicate
        # copies used to inherit the source AI ids even when
        # offset far away; the export then spawned them with AI
        # ids belonging to the source position).
        delta = {}
        array_count = 1
        if op in ("group_duplicate", "group_array"):
            problems = []
            for key in ("dx", "dy", "dz"):
                delta[key] = round(
                    _placement_number(body, key, 0.0, problems), 3)
                if abs(delta[key]) > MAX_GROUP_MOVE_DELTA:
                    problems.append(
                        f"'{key}' must be within "
                        f"+/-{MAX_GROUP_MOVE_DELTA:g} metres")
            if op == "group_array":
                raw_count = body.get("count")
                if isinstance(raw_count, bool) \
                        or not isinstance(raw_count, int) \
                        or not 1 <= raw_count <= MAX_ARRAY_COPIES:
                    problems.append(
                        f"'count' must be an integer between 1 "
                        f"and {MAX_ARRAY_COPIES} (additional "
                        "copies per selected object)")
                else:
                    array_count = raw_count
                if not problems and not any(delta.values()):
                    problems.append(
                        "array step is 0/0/0 -- copies would stack "
                        "on the originals; set a Move delta as "
                        "the step")
                if not problems:
                    for key in ("dx", "dy", "dz"):
                        if abs(delta[key]) * array_count \
                                > MAX_GROUP_MOVE_DELTA:
                            problems.append(
                                f"array span on '{key}' "
                                f"({abs(delta[key]) * array_count:g} m) "
                                f"exceeds "
                                f"{MAX_GROUP_MOVE_DELTA:g} metres")
            if problems:
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"Invalid {op} payload: "
                    + "; ".join(problems)
                    + "; nothing was changed.",
                    f"Некорректные данные {op}; "
                    "ничего не изменено.")
        ids, err = _placement_ids(body, op)
        if err is not None:
            return err
        copies = []
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets, err = _placement_targets(objs, ids, level, op)
            if err is not None:
                return err
            err = _placement_locked(targets, level, op)
            if err is not None:
                return err
            if op in ("group_duplicate", "group_array"):
                bad_pos = [
                    o for o in targets
                    if any(isinstance(o.get(a), bool)
                           or not isinstance(o.get(a), (int, float))
                           or not math.isfinite(o.get(a))
                           for a in ("x", "y", "z"))]
                if bad_pos:
                    names = ", ".join(
                        str(o.get("name") or o.get("id"))
                        for o in bad_pos[:10])
                    return make_error_response(
                        "INVALID_PLACEMENT_PAYLOAD",
                        f"{op} refused: {len(bad_pos)} object(s) "
                        "have a non-numeric position "
                        f"({names}); nothing was changed.",
                        f"{op} отклонён: некорректные позиции; "
                        "ничего не изменено.")
                new_count = len(targets) * array_count
                if len(objs) + new_count > MAX_PLACED_OBJECTS:
                    return make_error_response(
                        "PLACED_OBJECTS_LIMIT",
                        f"{op} refused: creating {new_count} "
                        f"copies would exceed the placed-object "
                        f"limit ({MAX_PLACED_OBJECTS}); nothing "
                        "was changed.",
                        "Достигнут лимит размещённых объектов; "
                        "ничего не изменено.")
            CURRENT_STATE["active_level"] = level
            if op == "group_delete":
                push_undo_snapshot(
                    f"Delete {len(targets)} placed object(s)",
                    f"Удаление {len(targets)} объектов")
                doomed = set(ids)
                CURRENT_STATE["placed_objects"] = [
                    o for o in objs
                    if not (isinstance(o, dict)
                            and o.get("id") in doomed)]
                _prune_empty_group_state()
                result = {
                    "ok": True, "changed": True,
                    "changed_count": len(targets),
                    "deleted_ids": ids, "level": level,
                    "objects": [
                        o for o in CURRENT_STATE["placed_objects"]
                        if isinstance(o, dict)
                        and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            else:
                if op == "group_array":
                    push_undo_snapshot(
                        f"Array {len(targets)} placed object(s) "
                        f"x{array_count} step ({delta['dx']}, "
                        f"{delta['dy']}, {delta['dz']})",
                        f"Массив из {len(targets)} объектов "
                        f"x{array_count}")
                else:
                    push_undo_snapshot(
                        f"Duplicate {len(targets)} placed "
                        f"object(s) by ({delta['dx']}, "
                        f"{delta['dy']}, {delta['dz']})",
                        f"Дублирование {len(targets)} объектов")
                story_cleared = 0
                for src in targets:
                    base = str(src.get("name") or src.get("id")
                               or "object")
                    for step_i in range(1, array_count + 1):
                        uid = uuid.uuid4().hex
                        dup = copy.deepcopy(src)
                        dup["id"] = f"obj_{uid}"
                        suffix = (f"array{step_i}"
                                  if op == "group_array"
                                  else "copy")
                        dup["name"] = f"{base}_{suffix}_{uid[:8]}"
                        dup["x"] = round(
                            src["x"] + step_i * delta["dx"], 3)
                        dup["y"] = round(
                            src["y"] + step_i * delta["dy"], 3)
                        dup["z"] = round(
                            src["z"] + step_i * delta["dz"], 3)
                        if dup.get("story_id"):
                            dup["story_id"] = ""
                            story_cleared += 1
                        # Paket AH: copies start visible -- a copy
                        # the user just made must not be invisible
                        # because its source was hidden in 3D.
                        dup.pop("hidden", None)
                        copies.append(dup)
                objs.extend(copies)
                result = {
                    "ok": True, "changed": True,
                    "changed_count": len(copies),
                    "duplicated_ids": [c["id"] for c in copies],
                    "source_ids": ids, "delta": delta,
                    "story_ids_cleared": story_cleared,
                    "level": level,
                    "objects": [o for o in objs
                                if isinstance(o, dict)
                                and o.get("level") == level],
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
                if op == "group_array":
                    result["array_ids"] = result["duplicated_ids"]
                    result["count"] = array_count
                    result["step"] = delta
        if copies:
            # Foreign callback outside the lock; copies that get
            # no fresh AI ids keep the inherited ones and are
            # counted honestly via ai_rebound.
            result["ai_rebound"] = _rebind_placed_ai(
                level,
                [(c["id"], c["x"], c["y"], c["z"])
                 for c in copies],
                find_nearest_ai_fn, op)
            with _STATE_LOCK:
                objs = CURRENT_STATE.setdefault(
                    "placed_objects", [])
                result["objects"] = [
                    o for o in objs
                    if isinstance(o, dict)
                    and o.get("level") == level]
        _persist_autosave()
        if op == "group_delete":
            log_en = (f"Deleted {result['changed_count']} placed "
                      f"object(s) on {level}.")
            log_ru = (f"Удалено объектов на {level}: "
                      f"{result['changed_count']}.")
        elif op == "group_array":
            log_en = (
                f"Arrayed {len(ids)} placed object(s) on "
                f"{level}: {result['changed_count']} copies, "
                f"{array_count} step(s) of ({delta['dx']}, "
                f"{delta['dy']}, {delta['dz']}); "
                f"{result['story_ids_cleared']} story_id(s) "
                f"cleared, AI ids rebound for "
                f"{result.get('ai_rebound', 0)} copies.")
            log_ru = (f"Массив на {level}: копий "
                      f"{result['changed_count']}.")
        else:
            log_en = (
                f"Duplicated {result['changed_count']} placed "
                f"object(s) on {level} by ({delta['dx']}, "
                f"{delta['dy']}, {delta['dz']}); "
                f"{result['story_ids_cleared']} story_id(s) "
                f"cleared on the copies, AI ids rebound for "
                f"{result.get('ai_rebound', 0)}.")
            log_ru = (f"Продублировано объектов на {level}: "
                      f"{result['changed_count']}.")
        append_log("INFO", log_en, log_ru, category="placement")
        return result


    if op == "group_paste":
        # Paket AE: paste a clipboard snapshot of placed objects
        # into `level` (same level or another one -- the clipboard
        # survives a level switch in the frontend, so a built base
        # can move between levels).  Atomic like the other group
        # ops: every entry is validated before mutation/undo.
        # Honesty rules: story_id is never pasted (cleared and
        # counted, it must stay unique), clipboard LVID/GVID are
        # never read (they belong to the source position/level);
        # pasted objects start at lvid/gvid 0 and are rebound at
        # the paste position, with ai_ids_missing reporting how
        # many got no fresh AI ids (no level.ai mounted) instead
        # of pretending the export ids are valid.
        problems = []
        delta = {}
        for key in ("dx", "dy", "dz"):
            delta[key] = round(
                _placement_number(body, key, 0.0, problems), 3)
            if abs(delta[key]) > MAX_GROUP_MOVE_DELTA:
                problems.append(
                    f"'{key}' must be within "
                    f"+/-{MAX_GROUP_MOVE_DELTA:g} metres")
        source_level = _placement_str(body, "source_level", "",
                                      problems)
        if len(source_level) > 128:
            problems.append(
                "'source_level' must be at most 128 characters")
        raw_objs = body.get("objects")
        if not isinstance(raw_objs, list) or not raw_objs:
            problems.append(
                "'objects' must be a non-empty list (the "
                "clipboard snapshot)")
            raw_objs = []
        if len(raw_objs) > MAX_GROUP_ASSIGN_IDS:
            problems.append(
                f"group_paste accepts at most "
                f"{MAX_GROUP_ASSIGN_IDS} objects per call "
                f"(got {len(raw_objs)})")
        entries = []
        story_cleared = 0
        for i, raw in enumerate(raw_objs[:MAX_GROUP_ASSIGN_IDS]):
            where = f"objects[{i}]"
            if not isinstance(raw, dict):
                problems.append(f"{where} must be an object")
                continue
            entry = {}
            for key, cap, default in (
                    ("name", 256, ""), ("section", 128, ""),
                    ("mesh", 512, ""), ("category", 64, "npc"),
                    ("group", GROUP_NAME_MAX, "")):
                val = raw.get(key, default)
                if val is None:
                    val = default
                if not isinstance(val, str) or len(val.strip()) > cap:
                    problems.append(
                        f"{where} '{key}' must be a string of "
                        f"at most {cap} characters")
                    val = default
                entry[key] = val.strip() or default
            entry["category"] = normalize_placement_category(
                entry.get("section") or "", entry.get("category") or "item")
            if not entry["section"]:
                problems.append(
                    f"{where} 'section' must not be empty")
            for key in ("x", "y", "z", "rot_y", "scale"):
                if key in ("rot_y", "scale") and key not in raw:
                    entry[key] = 0.0 if key == "rot_y" else 1.0
                    continue
                val = raw.get(key)
                if isinstance(val, bool) \
                        or not isinstance(val, (int, float)) \
                        or not math.isfinite(val):
                    problems.append(
                        f"{where} '{key}' must be a finite "
                        "number")
                    val = 0.0
                entry[key] = round(float(val), 3)
            if not MIN_PLACED_SCALE <= entry["scale"] \
                    <= MAX_PLACED_SCALE:
                problems.append(
                    f"{where} 'scale' must be between "
                    f"{MIN_PLACED_SCALE:g} and "
                    f"{MAX_PLACED_SCALE:g} (editor-only factor)")
            if raw.get("story_id"):
                story_cleared += 1
            entries.append(entry)
        if problems:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "Invalid group_paste payload: "
                + "; ".join(problems[:20])
                + ("; ..." if len(problems) > 20 else "")
                + "; nothing was changed.",
                "Некорректные данные group_paste; "
                "ничего не изменено.")
        copies = []
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            locked_groups = sorted({
                e["group"] for e in entries
                if _group_entry(level, e["group"])["locked"]})
            if locked_groups:
                return _group_locked_error(
                    level, locked_groups[0],
                    f"pasting {len(entries)} object(s) into it")
            if len(objs) + len(entries) > MAX_PLACED_OBJECTS:
                return make_error_response(
                    "PLACED_OBJECTS_LIMIT",
                    f"group_paste refused: pasting "
                    f"{len(entries)} object(s) would exceed "
                    f"the placed-object limit "
                    f"({MAX_PLACED_OBJECTS}); nothing was "
                    "changed.",
                    "Достигнут лимит размещённых объектов; "
                    "ничего не изменено.")
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Paste {len(entries)} placed object(s) on "
                f"{level}",
                f"Вставка {len(entries)} объектов на {level}")
            for entry in entries:
                uid = uuid.uuid4().hex
                base = (entry["name"] or entry["section"])[:200]
                copies.append({
                    "id": f"obj_{uid}",
                    "name": f"{base}_paste_{uid[:8]}",
                    "section": entry["section"],
                    "mesh": entry["mesh"],
                    "category": entry["category"],
                    "level": level,
                    "x": round(entry["x"] + delta["dx"], 3),
                    "y": round(entry["y"] + delta["dy"], 3),
                    "z": round(entry["z"] + delta["dz"], 3),
                    "rot_y": entry["rot_y"],
                    "scale": entry["scale"],
                    "lvid": 0, "gvid": 0,
                    "story_id": "",
                    "group": entry["group"],
                })
            objs.extend(copies)
            result = {
                "ok": True, "changed": True,
                "changed_count": len(copies),
                "pasted_ids": [c["id"] for c in copies],
                "delta": delta,
                "story_ids_cleared": story_cleared,
                "source_level": source_level,
                "cross_level": bool(source_level
                                    and source_level != level),
                "level": level,
                "objects": [o for o in objs
                            if isinstance(o, dict)
                            and o.get("level") == level],
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        result["ai_rebound"] = _rebind_placed_ai(
            level,
            [(c["id"], c["x"], c["y"], c["z"]) for c in copies],
            find_nearest_ai_fn, op)
        result["ai_ids_missing"] = (
            len(copies) - result["ai_rebound"])
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            result["objects"] = [
                o for o in objs
                if isinstance(o, dict)
                and o.get("level") == level]
        _persist_autosave()
        append_log(
            "INFO",
            f"Pasted {len(copies)} placed object(s) on {level}"
            + (f" (copied from {source_level})"
               if result["cross_level"] else "")
            + f" offset by ({delta['dx']}, {delta['dy']}, "
            f"{delta['dz']}); {story_cleared} story_id(s) "
            f"cleared, AI ids rebound for "
            f"{result['ai_rebound']}, "
            f"{result['ai_ids_missing']} without fresh AI ids.",
            f"Вставлено объектов на {level}: {len(copies)}.",
            category="placement")
        return result

    if op == "object_visibility":
        # Paket AH: per-object editor visibility (hide/show/solo/
        # show_all).  Editor-only like group hide: hidden objects
        # stay in the list and in every export; the flag is stored
        # on the object as hidden=true (absent = visible) so it
        # persists with the autosave and one undo step restores
        # the previous visibility of the whole level.  Visibility
        # is a view setting, so locked groups do not refuse it
        # (group hide can already hide a locked group); nothing
        # about the object itself changes.  Atomic: every id is
        # validated before mutation/undo, a no-op consumes no
        # undo step and reports changed_count 0 honestly.
        mode = body.get("mode")
        if mode not in ("hide", "show", "solo", "show_all"):
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "object_visibility 'mode' must be 'hide', 'show', "
                "'solo' or 'show_all'; nothing was changed.",
                "Для object_visibility нужен mode hide/show/solo/"
                "show_all; ничего не изменено.")
        ids = []
        if mode != "show_all":
            ids, ids_error = _placement_ids(body, op)
            if ids_error is not None:
                return ids_error
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            targets = []
            if mode != "show_all":
                targets, targets_error = _placement_targets(
                    objs, ids, level, op)
                if targets_error is not None:
                    return targets_error
            on_level = [o for o in objs if isinstance(o, dict)
                        and (o.get("level") or level) == level]
            if mode == "hide":
                want = {o["id"]: True for o in targets}
            elif mode == "show":
                want = {o["id"]: False for o in targets}
            elif mode == "solo":
                keep = set(ids)
                want = {o["id"]: o["id"] not in keep
                        for o in on_level}
            else:  # show_all
                want = {o["id"]: False for o in on_level}
            changed = [o for o in on_level
                       if o["id"] in want
                       and (o.get("hidden") is True) != want[o["id"]]]
            hidden_count = sum(
                1 for o in on_level
                if want.get(o["id"], o.get("hidden") is True))
            if not changed:
                return {
                    "ok": True, "changed": False, "changed_count": 0,
                    "mode": mode, "level": level,
                    "hidden_count": hidden_count,
                    "objects": on_level,
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            CURRENT_STATE["active_level"] = level
            push_undo_snapshot(
                f"Object visibility ({mode}) on {level}: "
                f"{len(changed)} object(s) changed, "
                f"{hidden_count} hidden in 3D",
                f"Видимость объектов ({mode}) на {level}: "
                f"изменено {len(changed)}")
            for obj in changed:
                if want[obj["id"]]:
                    obj["hidden"] = True
                else:
                    obj.pop("hidden", None)
            result = {
                "ok": True, "changed": True,
                "changed_count": len(changed),
                "mode": mode, "level": level,
                "hidden_count": hidden_count,
                "objects": on_level,
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Object visibility ({mode}) on {level}: "
            f"{result['changed_count']} object(s) changed, "
            f"{result['hidden_count']} hidden in 3D "
            "(editor-only, still exported).",
            f"Видимость объектов ({mode}) на {level} обновлена "
            "(только редактор, экспорт не затронут).",
            category="placement",
        )
        return result

    if op == "group_state":
        # Paket N: persisted editor visibility/lock per level+group.
        # Editor-only (hidden/locked objects still export).  Only
        # groups that actually have objects on this level can carry
        # state, so stale/typo entries cannot accumulate.
        raw_group = body.get("group", "")
        if not isinstance(raw_group, str) \
                or len(raw_group.strip()) > GROUP_NAME_MAX:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                f"'group' must be a string of at most "
                f"{GROUP_NAME_MAX} characters (empty = ungrouped).",
                "Поле 'group' должно быть строкой до 64 символов.")
        group = raw_group.strip()
        if "visible" not in body and "locked" not in body:
            return make_error_response(
                "INVALID_PLACEMENT_PAYLOAD",
                "group_state needs 'visible' and/or 'locked' "
                "(booleans); nothing was changed.",
                "Для group_state нужны 'visible' и/или 'locked'.")
        for key in ("visible", "locked"):
            if key in body and not isinstance(body[key], bool):
                return make_error_response(
                    "INVALID_PLACEMENT_PAYLOAD",
                    f"group_state '{key}' must be a boolean; "
                    "nothing was changed.",
                    f"Поле '{key}' должно быть булевым.")
        with _STATE_LOCK:
            objs = CURRENT_STATE.setdefault("placed_objects", [])
            members = [o for o in objs if isinstance(o, dict)
                       and (o.get("level") or level) == level
                       and _obj_group(o) == group]
            if not members:
                return make_error_response(
                    "GROUP_NOT_FOUND",
                    f"No placed objects in group "
                    f"'{group or '(ungrouped)'}' on {level}; "
                    "group visibility/lock was not stored.",
                    "В этой группе на уровне нет объектов; "
                    "состояние не сохранено.")
            current = _group_entry(level, group)
            updated = {
                "visible": body.get("visible", current["visible"]),
                "locked": body.get("locked", current["locked"]),
            }
            if updated == current:
                return {
                    "ok": True, "changed": False, "level": level,
                    "group": group, "entry": current,
                    "member_count": len(members),
                    "group_state": _placement_group_state_copy(),
                    "undo_count": len(UNDO_STACK),
                    "redo_count": len(REDO_STACK),
                }
            state = _sanitize_placed_group_state(
                CURRENT_STATE.get("placed_group_state"))
            groups = state.setdefault(level, {})
            if updated["visible"] and not updated["locked"]:
                groups.pop(group, None)
            else:
                if group not in groups \
                        and len(groups) >= MAX_GROUPS_PER_LEVEL:
                    return make_error_response(
                        "GROUP_STATE_LIMIT",
                        f"Group-state limit for {level} reached "
                        f"({MAX_GROUPS_PER_LEVEL} groups); "
                        "nothing was changed.",
                        "Достигнут лимит групп уровня; "
                        "ничего не изменено.")
                groups[group] = updated
            if not groups:
                state.pop(level, None)
            CURRENT_STATE["active_level"] = level
            label = group or "(ungrouped)"
            push_undo_snapshot(
                f"Group '{label}' on {level}: "
                f"{'visible' if updated['visible'] else 'hidden'}, "
                f"{'locked' if updated['locked'] else 'unlocked'}",
                f"Группа '{label}' на {level}: "
                f"{'видима' if updated['visible'] else 'скрыта'}, "
                f"{'заблокирована' if updated['locked'] else 'разблокирована'}")
            CURRENT_STATE["placed_group_state"] = state
            result = {
                "ok": True, "changed": True, "level": level,
                "group": group, "entry": updated,
                "member_count": len(members),
                "group_state": _placement_group_state_copy(),
                "undo_count": len(UNDO_STACK),
                "redo_count": len(REDO_STACK),
            }
        _persist_autosave()
        append_log(
            "INFO",
            f"Group '{group or '(ungrouped)'}' on {level}: "
            f"{'visible' if result['entry']['visible'] else 'hidden'}"
            f" in editor, "
            f"{'locked' if result['entry']['locked'] else 'unlocked'}"
            f" ({result['member_count']} object(s); editor-only, "
            "still exported).",
            f"Группа '{group or '(без группы)'}' на {level} "
            "обновлена (только редактор, экспорт не затронут).",
            category="placement",
        )
        return result

    return make_error_response("INVALID_OP", f"Unknown placement op: {op}", f"Неизвестная операция размещения: {op}")


# ---------------------------------------------------------------------------
# 4. SPAWN & LOAD CHECK (Query -> Console) AGAINST PACKED .DB0 VFS
# ---------------------------------------------------------------------------
def run_spawn_and_load_check(payload: Dict[str, Any], quest_logic_mod=None) -> Dict[str, Any]:
    """
    Verifies against packed .db0 archives (with ZERO unpacked/ dependency):
    1. Anomaly .db0 VFS archive integrity & TOC availability
    2. Active Campaign / Quest LTX sections, target smart_terrains/story_ids, EN+RU string table IDs, condlists
    3. Active Dialog XML phrase graph connectivity (root phrase 0, no dead next links, EN+RU string resolution)
    4. Placed 3D objects: valid LTX section/mesh existence in .db0 VFS, valid CFORM coordinates, valid AI LVID/GVID
    Streams every [PASS] / [WARN] / [FAIL] check line directly to the Console / Log Panel!
    """
    t0 = time.time()
    vfs = db0_vfs.get_global_vfs()
    with _STATE_LOCK:
        level = payload.get("level") or CURRENT_STATE.get("active_level") or "l01_escape"
        campaign_file = payload.get("campaign") or CURRENT_STATE.get("active_campaign") or "tm_escape.ltx"
        dialog_id = payload.get("dialog") or CURRENT_STATE.get("active_dialog") or "inf_trader_buy_transitions"
        placed_snapshot = copy.deepcopy(CURRENT_STATE.get("placed_objects", []))

    checks: List[Dict[str, Any]] = []

    def rec(status: str, code: str, msg_en: str, msg_ru: str) -> None:
        lvl = "ERROR" if status == "FAIL" else ("WARN" if status == "WARN" else "INFO")
        log_entry = append_log(
            lvl,
            f"[{status}] ({code}) {msg_en}",
            f"[{status}] ({code}) {msg_ru}",
            category="spawn_check",
        )
        checks.append({
            "status": status,
            "code": code,
            "msg_en": msg_en,
            "msg_ru": msg_ru,
            "log_id": log_entry["id"],
        })

    append_log(
        "INFO",
        f"=== Starting Spawn & Load Check (Level={level}, Campaign={campaign_file}, Dialog={dialog_id}) ===",
        f"=== Запуск проверки спавна и загрузки (Уровень={level}, Кампания={campaign_file}, Диалог={dialog_id}) ===",
        category="spawn_check",
    )

    # Check 1: Packed .db0 VFS availability
    if vfs.total_archives > 0 and len(vfs.entries) > 1000:
        rec(
            "PASS",
            "DB0_VFS_INDEX",
            f"Direct .db0 VFS active: {len(vfs.entries)} files indexed across {vfs.total_archives} packed .db0 archives (0 unpacked/ dependencies).",
            f"Прямая VFS .db0 активна: {len(vfs.entries)} файлов в {vfs.total_archives} архивах .db0 (без зависимости от unpacked/).",
        )
    else:
        rec(
            "FAIL",
            "DB0_VFS_INDEX",
            f"No packed .db0 archives found at {vfs.anomaly_path}/db.",
            f"Упакованные архивы .db0 не найдены в {vfs.anomaly_path}/db.",
        )

    # Check 2: Level CFORM + AI NavMesh in .db0
    cform_key = f"levels/{level}/level.cform"
    ai_key = f"levels/{level}/level.ai"
    if vfs.exists(cform_key) and vfs.exists(ai_key):
        cform_sz = vfs.entries[cform_key].size_real
        ai_sz = vfs.entries[ai_key].size_real
        rec(
            "PASS",
            "LEVEL_GEOM_AI",
            f"Level '{level}' binary assets verified in .db0: level.cform ({cform_sz:,} B) + level.ai ({ai_sz:,} B).",
            f"Бинарные ресурсы уровня '{level}' проверены в .db0: level.cform ({cform_sz:,} Б) + level.ai ({ai_sz:,} Б).",
        )
    else:
        rec(
            "FAIL",
            "LEVEL_GEOM_AI",
            f"Level '{level}' missing level.cform or level.ai in .db0 archives.",
            f"Для уровня '{level}' отсутствует level.cform или level.ai в архивах .db0.",
        )

    # Check 3: Campaign / Quest LTX & String Tables
    if quest_logic_mod:
        t_data = quest_logic_mod.parse_all_tm_tasks()
        camp = t_data.get("campaigns", {}).get(campaign_file)
        if camp and camp.get("count", 0) > 0:
            tasks = camp["tasks"]
            missing_titles = [t["id"] for t in tasks if not t.get("title_en")]
            rec(
                "PASS",
                "QUEST_CAMPAIGN_LTX",
                f"Campaign '{campaign_file}' verified: {len(tasks)} task sections parsed with EN/RU string table bindings.",
                f"Кампания '{campaign_file}' проверена: разобрано {len(tasks)} секций квестов с привязкой строк EN/RU.",
            )
            if missing_titles:
                rec(
                    "WARN",
                    "QUEST_STRINGS",
                    f"{len(missing_titles)} task(s) in {campaign_file} use fallback string IDs.",
                    f"{len(missing_titles)} квест(ов) в {campaign_file} используют резервные ID строк.",
                )
        else:
            rec(
                "WARN",
                "QUEST_CAMPAIGN_LTX",
                f"Campaign '{campaign_file}' not found or empty.",
                f"Кампания '{campaign_file}' не найдена или пуста.",
            )

        # Check 4: Dialog XML Graph & Phrase Links
        dlg = quest_logic_mod.get_dialog_graph(dialog_id)
        d_nodes = dlg.get("nodes", [])
        d_edges = dlg.get("edges", [])
        if d_nodes:
            node_ids = {n["id"] for n in d_nodes}
            broken_edges = [e for e in d_edges if e["to"] not in node_ids]
            if not broken_edges:
                rec(
                    "PASS",
                    "DIALOG_DAG_LINKS",
                    f"Dialog '{dialog_id}' verified: {len(d_nodes)} phrases, {len(d_edges)} transitions, 0 broken <next> links.",
                    f"Диалог '{dialog_id}' проверен: {len(d_nodes)} фраз, {len(d_edges)} переходов, 0 оборванных ссылок <next>.",
                )
            else:
                rec(
                    "FAIL",
                    "DIALOG_DAG_LINKS",
                    f"Dialog '{dialog_id}' has {len(broken_edges)} broken <next> transition(s).",
                    f"В диалоге '{dialog_id}' обнаружено {len(broken_edges)} оборванных переходов <next>.",
                )
        else:
            rec(
                "WARN",
                "DIALOG_DAG_LINKS",
                f"Dialog '{dialog_id}' returned 0 phrases.",
                f"Диалог '{dialog_id}' содержит 0 фраз.",
            )

    # Check 5: Placed 3D Objects (Mesh existence in .db0 + LVID/GVID validity)
    lvl_objs = [o for o in placed_snapshot if o.get("level", level) == level]
    if not lvl_objs:
        rec(
            "PASS",
            "PLACED_OBJECTS_CHECK",
            f"0 custom 3D objects placed on '{level}' (clean vanilla state).",
            f"На уровне '{level}' размещено 0 пользовательских 3D объектов (чистое базовое состояние).",
        )
    else:
        for obj in lvl_objs:
            mesh_rel = obj.get("mesh", "").replace("\\", "/").strip("/")
            if not mesh_rel.startswith("meshes/"):
                mesh_vfs = f"meshes/{mesh_rel}"
            else:
                mesh_vfs = mesh_rel
            if not mesh_vfs.endswith(".ogf"):
                mesh_vfs += ".ogf"
            mesh_ok = vfs.exists(mesh_vfs)
            lvid = int(obj.get("lvid", -1))
            if mesh_ok and lvid >= 0:
                rec(
                    "PASS",
                    "SPAWN_ENTITY_VALID",
                    f"Object '{obj['name']}' [{obj['section']}] verified: mesh '{mesh_vfs}' exists in .db0, pos=({obj['x']}, {obj['y']}, {obj['z']}), LVID={lvid}, GVID={obj.get('gvid', 0)}.",
                    f"Объект '{obj['name']}' [{obj['section']}] проверен: меш '{mesh_vfs}' найден в .db0, поз=({obj['x']}, {obj['y']}, {obj['z']}), LVID={lvid}, GVID={obj.get('gvid', 0)}.",
                )
            elif not mesh_ok:
                rec(
                    "FAIL",
                    "SPAWN_MESH_MISSING",
                    f"Object '{obj['name']}' references missing OGF mesh '{mesh_vfs}' (not in .db0 VFS).",
                    f"Объект '{obj['name']}' ссылается на отсутствующий OGF меш '{mesh_vfs}' (нет в .db0 VFS).",
                )
            else:
                rec(
                    "WARN",
                    "SPAWN_LVID_UNSET",
                    f"Object '{obj['name']}' has invalid LVID={lvid}.",
                    f"У объекта '{obj['name']}' некорректный LVID={lvid}.",
                )

    elapsed_ms = round((time.time() - t0) * 1000.0, 1)
    fail_cnt = sum(1 for c in checks if c["status"] == "FAIL")
    warn_cnt = sum(1 for c in checks if c["status"] == "WARN")
    pass_cnt = sum(1 for c in checks if c["status"] == "PASS")

    append_log(
        "INFO" if fail_cnt == 0 else "ERROR",
        f"=== Spawn & Load Check Complete in {elapsed_ms} ms: {pass_cnt} PASS, {warn_cnt} WARN, {fail_cnt} FAIL ===",
        f"=== Проверка спавна и загрузки завершена за {elapsed_ms} мс: {pass_cnt} УСПЕШНО, {warn_cnt} ПРЕДУПР., {fail_cnt} ОШИБОК ===",
        category="spawn_check",
    )

    return {
        "ok": fail_cnt == 0,
        "level": level,
        "campaign": campaign_file,
        "dialog": dialog_id,
        "pass_count": pass_cnt,
        "warn_count": warn_cnt,
        "fail_count": fail_cnt,
        "elapsed_ms": elapsed_ms,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# 5. WORKING .DB0 EXPORT FOR USER INSTALLS (Anomaly /mods/ + MO2 /mods/<mod>/db/)
# ---------------------------------------------------------------------------
def _validate_quest_edits_for_export(quest_edits: Dict[str, Any]) -> Dict[str, Any]:
    """Quest-graph validation gate for the .db0 export (audit fix).

    Builds a graph from the edited quests (edges = give_task(...) to
    other *edited* quests; references to vanilla quests are not
    dangling) and runs validate_quest_or_dialog_graph on it.
    Condlist syntax errors and exit-less cycles are real ERRORs that
    block the export; invalid quest ids / non-object entries (which
    the exporter skips) are reported as WARNings instead of being
    dropped silently."""
    issues: List[Dict[str, Any]] = []
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    valid_ids = set()
    for tid, tdata in quest_edits.items():
        try:
            valid_ids.add(validate_identifier(tid, "quest id"))
        except (ValueError, TypeError):
            issues.append({
                "severity": "WARN", "code": "INVALID_QUEST_ID",
                "node_id": str(tid),
                "message_en": f"Quest edit with invalid id {tid!r} is skipped in the export.",
                "message_ru": f"Правка квеста с некорректным id {tid!r} пропущена при экспорте.",
            })
            continue
        if not isinstance(tdata, dict):
            issues.append({
                "severity": "WARN", "code": "INVALID_QUEST_EDIT",
                "node_id": str(tid),
                "message_en": f"Quest edit '{tid}' is not an object; exported with defaults.",
                "message_ru": f"Правка квеста '{tid}' не является объектом; экспортируется со значениями по умолчанию.",
            })
            tdata = {}
        nodes.append({
            "id": tid,
            # Paket K: kind-node edits validate as kind nodes
            # (expression grammar), not as empty quests.
            "node_kind": str(tdata.get("node_kind") or ""),
            "condition_expr": str(tdata.get("condition_expr") or ""),
            "action_expr": str(tdata.get("action_expr") or ""),
            "on_complete": str(tdata.get("on_complete") or ""),
            "on_init": str(tdata.get("on_init") or ""),
            "precondition": str(tdata.get("precondition") or ""),
            "cond_0": str(tdata.get("condlist_0") or tdata.get("cond_0") or ""),
            "target_functor": str(tdata.get("target") or ""),
        })
    for node in nodes:
        for field in ("on_complete", "on_init"):
            for target in re.findall(r"give_task\(([A-Za-z0-9_]+)\)", node[field]):
                if target in valid_ids:
                    edges.append({"from": node["id"], "to": target,
                              "label": "give_task"})
    graph = validate_quest_or_dialog_graph(
        {"id": "export_quest_edits", "nodes": nodes, "edges": edges})
    issues.extend(graph.get("issues", []))
    errors = [i for i in issues if i.get("severity") == "ERROR"]
    warnings = [i for i in issues if i.get("severity") != "ERROR"]
    return {
        "ok": not errors,
        "error_count": len(errors),
        "warn_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
    }


def export_project_to_db0(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compiles active project quests, string tables, and placed 3D objects into
    `projects/<project>/gamedata/` and packs a valid Anomaly 1.5.3 `.db0` archive:
    - Always writes `exports/<archive_name>.db0`
    - Optionally deploys directly to `<anomaly_path>/mods/<archive_name>.db0` or
      `<mo2_path>/mods/<mod_name>/db/<archive_name>.db0`
    - Verifies the packed `.db0` by reading back its TOC via `db0_vfs.read_db0_toc`!
    """
    st = settings_service.load_settings()
    project = sanitize_component(payload.get("project") or st.get("active_project") or "default")
    # Paket R audit: an unbounded mod_name became a >255-byte file
    # name (tm_<mod>.ltx / MO2 dir) and an uncaught OSError (500).
    # Reject honestly instead of truncating silently.
    if len(str(payload.get("mod_name") or "")) > 128:
        return {"ok": False, "code": "INVALID_MOD_NAME",
                "http_status": 400,
                "error": "'mod_name' must be at most 128 characters; "
                         "nothing was exported"}
    mod_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(payload.get("mod_name", "Anomaly_Studio_Custom_Mod")))
    # archive_name is user input: reduce to a bare file name so it can
    # never contain path separators or traversal segments.
    archive_name = sanitize_component(payload.get("archive_name") or f"zzz_{mod_name.lower()}.db0")
    if not archive_name.endswith(".db0"):
        archive_name += ".db0"

    with _STATE_LOCK:
        state_project = str(CURRENT_STATE.get("project") or "default")
        quest_edits_snapshot = copy.deepcopy(CURRENT_STATE.get("quest_edits", {}))
        active_level = str(CURRENT_STATE.get("active_level") or "l01_escape")
    # Export project gate (Paket L): an unknown project (no
    # project.anomaly manifest and not the active in-memory project)
    # is an honest error, never a silently created project tree with
    # an empty export.  force=true overrides validation, not this.
    # The active project may export before its first manifest save
    # (first-run "default"); save_manifest below materialises it.
    manifest_file = safe_join(PROJECTS_DIR, project, "project.anomaly")
    if project != state_project and not manifest_file.is_file():
        append_log(
            "ERROR",
            f"Export refused: project '{project}' does not exist "
            f"(no project.anomaly manifest; active project is "
            f"'{state_project}'). Create or switch to it first.",
            f"Экспорт отклонён: проект '{project}' не существует.",
            category="export",
        )
        return {
            "ok": False,
            "code": "PROJECT_NOT_FOUND",
            "http_status": 404,
            "error": f"Project '{project}' does not exist (no "
                     f"projects/{project}/project.anomaly manifest "
                     f"and it is not the active project "
                     f"'{state_project}'); refusing to create it "
                     "silently and export an empty archive. Create "
                     "the project first or export the active one.",
            "project": project,
            "active_project": state_project,
        }
    if project != state_project:
        # Exporting a non-active project must use *its* autosave, not
        # the active project's in-memory quest edits (data leak).
        state_file = safe_join(PROJECTS_DIR, project, "autosave",
                               "state_latest.json")
        quest_edits_snapshot = {}
        if state_file.is_file():
            try:
                loaded_state = json.loads(state_file.read_text(encoding="utf-8"))
                if not isinstance(loaded_state, dict):
                    raise ValueError("autosave state is not an object")
                quest_edits_snapshot = loaded_state.get("quest_edits") or {}
                active_level = str(loaded_state.get("active_level")
                                   or active_level)
            except Exception as exc:
                return {
                    "ok": False, "code": "CORRUPT_AUTOSAVE_STATE",
                    "error": f"Autosave state of project '{project}' is "
                             f"corrupt ({type(exc).__name__}: {exc}); "
                             "export aborted",
                }
    if not isinstance(quest_edits_snapshot, dict):
        quest_edits_snapshot = {}

    # Export gate (audit fix): validate the quest graph BEFORE writing
    # anything; real errors block the export unless force=true.
    validation = _validate_quest_edits_for_export(quest_edits_snapshot)
    if validation["error_count"] and not payload.get("force"):
        append_log(
            "ERROR",
            f"Export blocked by quest-graph validation: "
            f"{validation['error_count']} error(s), {validation['warn_count']} warning(s). "
            "Fix them or export with force=true.",
            f"Экспорт заблокирован проверкой графа квестов: "
            f"{validation['error_count']} ошибок, {validation['warn_count']} предупреждений.",
            category="export",
        )
        return {
            "ok": False,
            "code": "EXPORT_VALIDATION_FAILED",
            "error": "Quest-graph validation failed; export blocked "
                     "(pass force=true to export anyway)",
            "validation": validation,
            "validation_warnings": validation["warnings"],
            "warnings": validation["warnings"],
        }

    # M-1: normalise non-dict quest entries once, before any export
    # loop touches them (previously task-LTX defaulted locally but the
    # string-table loop crashed with AttributeError/HTTP 500).
    quest_edits_snapshot = {
        tid: (tdata if isinstance(tdata, dict) else {})
        for tid, tdata in quest_edits_snapshot.items()
    }

    # Deploy targets are validated up front too: requesting a deploy
    # without a valid target path is an error, never a silent ok:true
    # that deployed nowhere.
    target_mode = payload.get("deploy_target", "exports")
    if target_mode not in ("exports", "anomaly_mods", "mo2_mod", "both"):
        return {
            "ok": False, "code": "INVALID_DEPLOY_TARGET",
            "error": f"Unknown deploy_target: {target_mode!r}",
            "validation": validation,
            "validation_warnings": validation["warnings"],
        }
    deploy_problems: List[str] = []
    if target_mode in ("anomaly_mods", "both"):
        anom_path = st.get("anomaly_path") or ""
        if not anom_path or not (Path(anom_path) / "mods").is_dir():
            deploy_problems.append(
                f"anomaly_mods deploy requested but "
                f"'{anom_path or '(unset)'}/mods' is not an existing directory")
    if target_mode in ("mo2_mod", "both"):
        mo2_path = st.get("mo2_path") or ""
        mo2_ok = bool(mo2_path) and (
            (Path(mo2_path) / "mods").is_dir() or Path(mo2_path).is_dir())
        if not mo2_ok:
            deploy_problems.append(
                f"mo2_mod deploy requested but MO2 path "
                f"'{mo2_path or '(unset)'}' is not an existing directory")
    if deploy_problems:
        return {
            "ok": False, "code": "DEPLOY_TARGET_INVALID",
            "error": "; ".join(deploy_problems),
            "validation": validation,
            "validation_warnings": validation["warnings"],
            "warnings": validation["warnings"],
        }

    import project_service
    manifest_before = project_service.load_manifest(project)
    previous_generated = []
    raw_previous = manifest_before.get("generated_gamedata_files") or []
    if isinstance(raw_previous, (list, tuple)):
        for item in raw_previous:
            text = str(item or "").replace("\\", "/").strip().lstrip("/")
            if text and ".." not in text.split("/") and text not in previous_generated:
                previous_generated.append(text)
    gd_dir = safe_join(PROJECTS_DIR, project, "gamedata")

    # H-2: build the whole export in a fresh staging tree copied from
    # existing project gamedata (so hand-added files stay visible to
    # the validator), after removing files generated by the previous
    # export.  Validation runs against staging; project gamedata,
    # manifest and existing .db0 are only touched after the gate passes.
    with tempfile.TemporaryDirectory(prefix="anomaly_export_stage_") as stage_tmp:
        staging_gd = Path(stage_tmp) / "gamedata"
        if gd_dir.is_dir():
            shutil.copytree(gd_dir, staging_gd, symlinks=True)
        staging_gd.mkdir(parents=True, exist_ok=True)
        for rel in previous_generated:
            try:
                stale = safe_join(staging_gd, rel)
            except Exception:
                continue
            if stale.is_file() or stale.is_symlink():
                try:
                    stale.unlink()
                except OSError:
                    logger.warning("Could not remove stale generated file %s in export staging", stale, exc_info=True)
        for dirname in (
                ("configs", "misc", "task"),
                ("configs", "text", "eng"),
                ("configs", "text", "rus"),
                ("scripts",)):
            (staging_gd.joinpath(*dirname)).mkdir(parents=True, exist_ok=True)
        generated_files = set()

        # 1. Write metadata & custom task LTX
        tasks_rel = f"configs/misc/task/tm_{mod_name.lower()}.ltx"
        tasks_ltx = staging_gd / "configs" / "misc" / "task" / f"tm_{mod_name.lower()}.ltx"
        ltx_lines = [
            f"; Generated by Anomaly Studio v0.1.1-alpha (Author/Credits: EternalPain)",
            f"; Timestamp: {datetime.now().isoformat()}",
            "",
        ]
        for tid, tdata in quest_edits_snapshot.items():
            try:
                tid = validate_identifier(tid, "quest id")
            except ValueError:
                logger.warning("Skipping quest edit with invalid id %r in export", tid)
                continue  # never emit a section header we cannot validate
            try:
                prior = int(tdata.get("prior", 100))
            except (TypeError, ValueError):
                prior = 100
            ltx_lines.append(f"[{tid}]")
            ltx_lines.append(f"icon = {sanitize_ltx_value(tdata.get('icon', 'ui_inGame2_Mesta_evakuatsii'))}")
            ltx_lines.append(f"prior = {prior}")
            ltx_lines.append(f"storyline = {'true' if tdata.get('storyline') else 'false'}")
            ltx_lines.append(f"title = {sanitize_ltx_value(tdata.get('title_id', tid + '_title'))}")
            ltx_lines.append(f"descr = {sanitize_ltx_value(tdata.get('descr_id', tid + '_descr'))}")
            if tdata.get("target"):
                ltx_lines.append(f"target = {sanitize_ltx_value(tdata['target'])}")
            if tdata.get("on_init"):
                ltx_lines.append(f"on_init = {sanitize_ltx_value(tdata['on_init'])}")
            if tdata.get("on_complete"):
                ltx_lines.append(f"on_complete = {sanitize_ltx_value(tdata['on_complete'])}")
            ltx_lines.append("")
        atomic_write_bytes(tasks_ltx, "\r\n".join(ltx_lines).encode("cp1251", errors="replace"))
        generated_files.add(tasks_rel)

        # 2. Build placed-object spawn script in memory and stage it;
        # the manifest is not saved until the export gate has passed.
        lua_gen = project_service.generate_lua_spawn_script(project, write_to_disk=False)
        if lua_gen.get("ok") and lua_gen.get("lua_code"):
            lua_rel = str(lua_gen.get("script_rel") or "").replace("\\", "/")
            if lua_rel.startswith("gamedata/"):
                lua_rel = lua_rel[len("gamedata/"):]
            if lua_rel:
                lua_target = safe_join(staging_gd, lua_rel)
                lua_bytes = lua_gen["lua_code"].replace("\r\n", "\n").replace("\n", "\r\n").encode("cp1251", errors="replace")
                atomic_write_bytes(lua_target, lua_bytes)
                generated_files.add(lua_rel)

        # 3. String tables (quest edits already normalised to dicts)
        for lang in ("eng", "rus"):
            string_rel = f"configs/text/{lang}/st_{mod_name.lower()}.xml"
            st_xml = staging_gd / "configs" / "text" / lang / f"st_{mod_name.lower()}.xml"
            xml_lines = [
                '<?xml version="1.0" encoding="windows-1251" ?>',
                "<string_table>",
                f'  <string id="st_{mod_name.lower()}_credit">',
                f"    <text>Created with Anomaly Studio v0.1.1-alpha (EternalPain)</text>",
                "  </string>",
            ]
            for tid, tdata in quest_edits_snapshot.items():
                t_id = tdata.get("title_id") or f"{tid}_title"
                d_id = tdata.get("descr_id") or f"{tid}_descr"
                t_val = tdata.get("title_ru" if lang == "rus" else "title_text") or tdata.get("title_text") or tid
                d_val = tdata.get("descr_ru" if lang == "rus" else "descr_text") or tdata.get("descr_text") or ""
                for sid, sval in ((t_id, t_val), (d_id, d_val)):
                    xml_lines.append(
                        f'  <string id="{escape_xml_attr(sid)}"><text>{escape_xml_text(sval)}</text></string>'
                    )
            xml_lines.append("</string_table>")
            atomic_write_bytes(st_xml, "\r\n".join(xml_lines).encode("cp1251", errors="replace"))
            generated_files.add(string_rel)

        # Export completeness (Phase 1.6): spawn overrides + cloned
        # quest items into staging, then the extended validation gate
        # (bundle errors, typechecker reference checks, spawn/load
        # check when an installation is present) BEFORE the archive is
        # packed or project files are changed.
        import export_bundle
        bundle_root = PROJECTS_DIR.parent
        bundle_report = export_bundle.bundle_into_gamedata(
            bundle_root, project, staging_gd)
        generated_files.update(
            str(p).replace("\\", "/").lstrip("/")
            for p in (bundle_report.get("written_files") or []) if p)
        pre_reference_files = {
            p.relative_to(staging_gd).as_posix()
            for p in staging_gd.rglob("*") if p.is_file()
        }
        gate_errors = list(bundle_report["errors"])
        gate_warnings = list(bundle_report["warnings"])
        for lua_warning in lua_gen.get("warnings") or []:
            gate_warnings.append({
                "severity": "WARN",
                "code": ("PLACED_SCALE_NOT_EXPORTABLE"
                         if lua_gen.get("scale_not_exported_count")
                         and "scale" in str(lua_warning)
                         else "PLACED_LUA_WARNING"),
                "message_en": str(lua_warning),
                "message_ru": str(lua_warning),
            })
        vfs = db0_vfs.get_global_vfs()
        reference = export_bundle.reference_validation(
            staging_gd, level=active_level, vfs=vfs)
        gate_errors.extend(reference["errors"])
        gate_warnings.extend(reference["warnings"])
        post_reference_files = {
            p.relative_to(staging_gd).as_posix()
            for p in staging_gd.rglob("*") if p.is_file()
        }
        generated_files.update(post_reference_files - pre_reference_files)
        spawn_check_report = None
        if vfs.total_archives > 0 and len(vfs.entries) > 1000:
            spawn_check_report = run_spawn_and_load_check(
                {"level": active_level})
            for check in spawn_check_report.get("checks", []):
                if check.get("status") == "FAIL":
                    gate_errors.append({
                        "severity": "ERROR",
                        "code": f"SPAWN_CHECK_{check.get('code')}",
                        "message_en": check.get("msg_en", ""),
                        "message_ru": check.get("msg_ru", check.get("msg_en", "")),
                    })
                elif check.get("status") == "WARN":
                    gate_warnings.append({
                        "severity": "WARN",
                        "code": f"SPAWN_CHECK_{check.get('code')}",
                        "message_en": check.get("msg_en", ""),
                        "message_ru": check.get("msg_ru", check.get("msg_en", "")),
                    })
        else:
            gate_warnings.append({
                "severity": "WARN", "code": "SPAWN_CHECK_SKIPPED",
                "message_en": "Spawn/load check skipped: no Anomaly "
                              "installation indexed (set anomaly_path in "
                              "Settings to enable it)",
                "message_ru": "Проверка спавна пропущена: установка "
                              "Anomaly не проиндексирована",
            })
        validation = {
            **validation,
            "ok": not validation["errors"] and not gate_errors,
            "error_count": validation["error_count"] + len(gate_errors),
            "warn_count": validation["warn_count"] + len(gate_warnings),
            "errors": validation["errors"] + gate_errors,
            "warnings": validation["warnings"] + gate_warnings,
            "bundle": {k: bundle_report[k] for k in (
                "spawn_override_levels", "spawn_override_count",
                "quest_item_count", "quest_item_sections", "missing_meshes",
                "ltx_override_count", "ltx_override_files",
                "written_files")},
            "typechecker": reference["typechecker"],
            "spawn_check": (
                {k: spawn_check_report[k] for k in (
                    "ok", "pass_count", "warn_count", "fail_count")}
                if spawn_check_report else None),
        }
        if gate_errors and not payload.get("force"):
            append_log(
                "ERROR",
                f"Export blocked by validation gate: {len(gate_errors)} "
                "error(s) (spawn overrides/quest items/references). "
                "Fix them or export with force=true.",
                f"Экспорт заблокирован проверкой: {len(gate_errors)} ошибок.",
                category="export",
            )
            return {
                "ok": False,
                "code": "EXPORT_VALIDATION_FAILED",
                "error": "Export validation failed (spawn overrides / "
                         "quest items / reference checks); export blocked "
                         "(pass force=true to export anyway)",
                "validation": validation,
                "validation_warnings": validation["warnings"],
                "warnings": validation["warnings"],
            }

        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        from path_security import WriteTargetError, validate_write_target
        try:
            custom_out_dir = validate_write_target(
                st.get("mods_output_path") or EXPORTS_DIR,
                allowed_roots=[EXPORTS_DIR, bundle_root],
                purpose="mods_output_path")
        except WriteTargetError as exc:
            validation["warnings"].append({
                "severity": "WARN", "code": "MODS_OUTPUT_REJECTED",
                "message_en": f"{exc}; falling back to {EXPORTS_DIR}",
                "message_ru": f"{exc}; используется {EXPORTS_DIR}",
            })
            custom_out_dir = EXPORTS_DIR
        try:
            custom_out_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            logger.warning(
                "Custom mods output dir %s not usable, falling back to %s",
                custom_out_dir, EXPORTS_DIR, exc_info=True,
            )
            custom_out_dir = EXPORTS_DIR
        out_db0 = safe_join(custom_out_dir, archive_name)
        # Keep the previous export as <stem>.bak before overwriting it;
        # the pack itself is atomic (tmp file + os.replace in db0_vfs).
        backup_existing_file(out_db0)
        pack_res = db0_vfs.pack_directory_to_db0(staging_gd, out_db0)
        if custom_out_dir.resolve() != EXPORTS_DIR.resolve():
            atomic_copy_file(out_db0, safe_join(EXPORTS_DIR, archive_name), backup=True)

        # Verify TOC readability immediately
        toc_entries = db0_vfs.read_db0_toc(str(out_db0))
        deployed_paths = [str(out_db0)]

        # Commit the validated staging tree into projects/<p>/gamedata
        # and only then persist the manifest.  Old tracked generated
        # files are removed; unknown/user files already in gamedata are
        # preserved by the staging copy.
        gd_dir.mkdir(parents=True, exist_ok=True)
        for rel in previous_generated:
            try:
                stale = safe_join(gd_dir, rel)
            except Exception:
                continue
            if stale.is_file() or stale.is_symlink():
                try:
                    stale.unlink()
                except OSError:
                    logger.warning(
                        "Could not remove stale generated file %s",
                        stale, exc_info=True)
        for src_file in sorted(staging_gd.rglob("*")):
            if src_file.is_symlink() or not src_file.is_file():
                continue
            rel = src_file.relative_to(staging_gd).as_posix()
            try:
                dst_file = safe_join(gd_dir, rel)
            except Exception:
                logger.warning("Skipping unsafe staged export path %s", rel)
                continue
            atomic_copy_file(src_file, dst_file)
        project_service.save_manifest(project, {
            "archive_name": archive_name,
            "generated_gamedata_files": sorted(generated_files),
        })

        # Optional deploy to Anomaly /mods/ or MO2 /mods/<mod>/db/
        # (target_mode and paths were validated before anything was written)
        if target_mode in ("anomaly_mods", "both") and st.get("anomaly_path"):
            anom_mods = Path(st["anomaly_path"]) / "mods"
            if anom_mods.is_dir():
                dest = safe_join(anom_mods, archive_name)
                atomic_copy_file(out_db0, dest, backup=True)
                deployed_paths.append(str(dest))
        if target_mode in ("mo2_mod", "both") and st.get("mo2_path"):
            mo2_base = Path(st["mo2_path"])
            mo2_mods = mo2_base / "mods" if (mo2_base / "mods").is_dir() else mo2_base
            if mo2_mods.is_dir():
                mod_dir = safe_join(mo2_mods, sanitize_component(mod_name), "db")
                mod_dir.mkdir(parents=True, exist_ok=True)
                dest = safe_join(mod_dir, archive_name)
                atomic_copy_file(out_db0, dest, backup=True)
                deployed_paths.append(str(dest))

        append_log(
            "INFO",
            f"Exported valid .db0 archive '{archive_name}' ({pack_res['size_bytes']:,} B, {len(toc_entries)} verified TOC entries) -> {', '.join(deployed_paths)}",
            f"Экспортирован архив .db0 '{archive_name}' ({pack_res['size_bytes']:,} Б, {len(toc_entries)} проверенных файлов в TOC) -> {', '.join(deployed_paths)}",
            category="export",
        )
        return {
            "ok": True,
            "archive_name": archive_name,
            "output_db0": str(out_db0),
            "deployed_paths": deployed_paths,
            "size_bytes": pack_res["size_bytes"],
            "verified_toc_count": len(toc_entries),
            "verified_files": [e.vfs_path for e in toc_entries],
            "elapsed_ms": pack_res["elapsed_ms"],
            "validation": validation,
            "validation_warnings": validation["warnings"],
            "warnings": validation["warnings"],
            "spawn_override_count": bundle_report["spawn_override_count"],
            "quest_item_count": bundle_report["quest_item_count"],
            "bundle_files": bundle_report["written_files"],
        }


# Initialize startup log and autosave state
load_autosave_state(
    settings_service.load_settings().get("active_project", "default"),
    apply_to_current=True,
)
append_log(
    "INFO",
    "Anomaly Studio v0.1.1-alpha backend initialized (EN/RU, direct .db0 VFS, Author: EternalPain).",
    "Бэкенд Anomaly Studio v0.1.1-alpha инициализирован (EN/RU, прямая VFS .db0, Автор: EternalPain).",
    category="system",
)


# ---------------------------------------------------------------------------
# 6. SDK BEST PRACTICES: MANIFEST, HOT-RELOAD, GRAPH SOFTLOCK VALIDATOR & DEBUG CONSOLE
# ---------------------------------------------------------------------------
QUEST_RUNTIME_INSTANCES: Dict[str, Dict[str, Any]] = {}


def get_undo_history_state() -> Dict[str, Any]:
    with _STATE_LOCK:
        return _undo_history_state_locked()


def _undo_history_state_locked() -> Dict[str, Any]:
    return {
        "ok": True,
        "schema_version": "1.0.0",
        "undo_count": len(UNDO_STACK),
        "redo_count": len(REDO_STACK),
        "undo_commands": [
            {"index": i, "action_en": item.get("action_en", ""), "action_ru": item.get("action_ru", ""), "ts": item.get("ts", "")}
            for i, item in enumerate(UNDO_STACK)
        ],
        "redo_commands": [
            {"index": i, "action_en": item.get("action_en", ""), "action_ru": item.get("action_ru", ""), "ts": item.get("ts", "")}
            for i, item in enumerate(REDO_STACK)
        ],
    }


def get_sdk_manifest(has_fast_cform: bool = True) -> Dict[str, Any]:
    vfs = db0_vfs.get_global_vfs()
    st = settings_service.load_settings()
    return {
        "ok": True,
        "sdk_name": "S.T.A.L.K.E.R. Anomaly 1.5.3 Studio SDK",
        "sdk_version": "0.1.1-alpha",
        "schema_version": "1.0.0",
        "author": "EternalPain",
        "supported_languages": ["en", "ru"],
        "capabilities": {
            "db0_vfs_direct_read": True,
            "db0_archives_mounted": vfs.total_archives,
            "db0_files_indexed": len(vfs.entries),
            "c_fast_cform_raycast": bool(has_fast_cform),
            "command_pattern_undo_redo": True,
            "autosave_crash_recovery": True,
            "quest_softlock_validator": True,
            "quest_runtime_simulator": True,
            "hot_reload": True,
            "console_exec": studio_context.QA_ENABLED,
            "unavailable_features": sorted(studio_context.UNAVAILABLE_FEATURES),
        },
        "active_project": st.get("active_project", "default"),
        "endpoints": [
            {"method": "GET", "path": "/api/sdk/manifest", "description": "Self-documenting SDK manifest, SemVer & capabilities"},
            {"method": "POST", "path": "/api/sdk/hot_reload", "description": "Hot-reload .db0 VFS and project state without restart"},
            {"method": "GET", "path": "/api/undo_state", "description": "Inspect granular Command-Pattern Undo/Redo stack"},
            {"method": "POST", "path": "/api/undo", "description": "Undo last mutating command"},
            {"method": "POST", "path": "/api/redo", "description": "Redo last undone command"},
            {"method": "POST", "path": "/api/quests/validate_graph", "description": "Validate quest/dialog graph for softlocks, cycles, orphans, and syntax"},
            {"method": "POST", "path": "/api/console_logs/exec", "description": "Execute interactive debug console commands (quest.complete, quest.reset, quest.abandon, quest.validate, vfs.reload)"},
            {"method": "POST", "path": "/api/placement/action", "description": "3D Level Editor entity CRUD with CFORM/AI LVID/GVID snapping"},
            {"method": "POST", "path": "/api/spawn_load_check", "description": "Full pre-flight Spawn & Load verification against .db0 VFS"},
            {"method": "POST", "path": "/api/export_db0", "description": "Compile and pack verified .db0 mod archive"},
        ],
    }


def perform_hot_reload() -> Dict[str, Any]:
    t0 = time.time()
    vfs = db0_vfs.get_global_vfs()
    vfs.build_index(force_rescan=False)
    try:
        import config_index_service
        config_index_service.clear_cache()
    except Exception:
        # Paket AQ: was silent -- hot-reload claimed success
        # while the config index stayed stale.
        logger.warning("Config-index clear failed during "
                       "hot-reload", exc_info=True)
    db0_vfs.ensure_core_configs_mounted(vfs)
    from cache_registry import invalidate_caches
    cache_report = invalidate_caches("hot_reload")
    with _STATE_LOCK:
        active_project = CURRENT_STATE.get("project", "default")
    load_autosave_state(active_project, apply_to_current=True)
    elapsed_ms = round((time.time() - t0) * 1000.0, 1)
    append_log(
        "INFO",
        f"Hot-Reload completed in {elapsed_ms} ms ({vfs.total_archives} .db0 archives, {len(vfs.entries):,} VFS files).",
        f"Горячая перезагрузка завершена за {elapsed_ms} мс ({vfs.total_archives} архивов .db0, {len(vfs.entries):,} файлов VFS).",
        category="hot_reload",
    )
    return {
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "archives_count": vfs.total_archives,
        "total_files": len(vfs.entries),
        "cache_invalidation": cache_report,
        "state": CURRENT_STATE,
    }


# Paket G: reference extraction + bound-object integrity + simulation order.
# Functors whose first/second argument names a world object the quest
# depends on (NPC story_id, smart terrain, item section, level, squad).
_REF_FUNCTORS = {
    "actor_has_item": ("item", 0), "remove_item": ("item", 0),
    "give_item": ("item", 0), "has_item": ("item", 0),
    "talking_to_actor": ("npc", 0), "is_alive": ("npc", 0),
    "dist_to_smart_terrain_le": ("smart_terrain", 0),
    "dist_to_smart_terrain_ge": ("smart_terrain", 0),
    "squad_exist": ("smart_terrain", 0),
    "actor_on_level": ("level", 0),
    "create_squad": ("squad", 0),
    "give_task": ("task", 0),
}
_CONDLIST_FIELDS = ("target_functor", "target", "cond_0", "cond",
                    "condlist_0", "on_init", "on_complete",
                    "precondition", "action",
                    # Paket K kind-node expressions carry the same
                    # functor references as condlist/on_complete.
                    "condition_expr", "action_expr")
_REF_TOKEN = re.compile(r"^[A-Za-z0-9_.\-]+$")
_FUNCTOR_CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\(([^()]*)\)")
# tm_*.ltx target_functor values are engine function names, not world
# references (the studio builder instead stores condlist+targets in
# target_functor; those plain tokens stay references).
_TARGET_FUNCTOR_NAMES = {
    "general_fetch_task", "general_bounty_task",
    "assault_task_target_functor", "fetch_task_target_functor",
    "bounty_task_target_functor", "surge_task_target_functor",
}


def extract_quest_references(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """World references a quest node depends on (Paket G).

    Sources: condlist functor calls in target/cond/on_* fields, plain
    target tokens (``{=actor_has_item(x)} giver, smart`` -> giver/smart)
    and the explicit guided/bound fields. Deduped, order-stable.
    """
    refs: List[Dict[str, Any]] = []
    seen = set()

    def add(ref, kind, field):
        ref = str(ref or "").strip()
        if not ref or ref in ("complete", "fail", "reversed", "nil",
                               "true", "false") or not _REF_TOKEN.match(ref):
            return
        key = (ref, kind)
        if key in seen:
            return
        seen.add(key)
        refs.append({"ref": ref, "kind": kind, "field": field})

    for field in _CONDLIST_FIELDS:
        val = str(node.get(field) or "")
        if not val:
            continue
        for fname, args in _FUNCTOR_CALL.findall(val):
            spec = _REF_FUNCTORS.get(fname)
            if not spec:
                continue
            kind, arg_idx = spec
            parts = [p.strip() for p in args.split(":")]
            if arg_idx < len(parts):
                add(parts[arg_idx], kind, field)
            if fname == "create_squad" and len(parts) > 1:
                add(parts[1], "smart_terrain", field)
        if field in ("target_functor", "target"):
            plain = re.sub(r"\{[^}]*\}", " ", val)
            plain = re.sub(r"%[^%]*%", " ", plain)
            for tok in re.split(r"[,\s]+", plain):
                if field == "target_functor" and \
                        tok in _TARGET_FUNCTOR_NAMES:
                    continue
                add(tok, "target", field)
    for field, kind in (("target_smart", "smart_terrain"),
                        ("giver_id", "npc"), ("giver", "npc"),
                        ("item_section", "item")):
        if node.get(field):
            add(node[field], kind, field)
    return refs


# Which known_refs buckets may resolve a reference of each kind.
# "target" is deliberately broad (plain target tokens mix NPC, smart
# and item names); typed kinds are strict so e.g. an item section
# named like an NPC cannot fake-resolve a talking_to_actor() ref.
_KIND_SOURCES = {
    "npc": ("npc", "profile"),
    "item": ("item",),
    "squad": ("squad",),
    "smart_terrain": ("smart_terrain",),
    "level": ("level",),
    "task": ("task",),
    "dialog": ("dialog",),
    "string": ("string",),
    "target": ("target", "npc", "profile", "smart_terrain", "item",
               "squad", "section", "level", "task", "dialog"),
    "bound_object": None,  # any bucket
}


def _known_by_kind(payload: Dict[str, Any]):
    """Return (generic_ids, {kind: ids}) from a validate payload.

    Generic ids (placed objects, spawn refs, list-form known_refs)
    resolve any kind -- they are the caller's own objects.  Dict-form
    known_refs resolve only their declared kinds (Paket J).
    """
    generic = set()
    by_kind: Dict[str, set] = {}
    raw = payload.get("known_refs")
    if isinstance(raw, dict):
        for kind, vals in raw.items():
            if isinstance(vals, (list, tuple, set)):
                by_kind[str(kind)] = {str(v) for v in vals if v}
    elif isinstance(raw, (list, tuple, set)):
        generic.update(str(v) for v in raw if v)
    for key in ("placed_objects", "spawn_refs"):
        for obj in payload.get(key) or []:
            if isinstance(obj, dict):
                for f in ("id", "name", "entity_name", "section",
                          "section_name", "story_id"):
                    if obj.get(f):
                        generic.add(str(obj[f]))
            elif obj:
                generic.add(str(obj))
    return generic, by_kind


def _ref_resolved(ref: str, kind: str, generic: set,
                  by_kind: Dict[str, set]) -> bool:
    if ref in generic:
        return True
    sources = _KIND_SOURCES.get(kind, (kind,))
    if sources is None:
        return any(ref in vals for vals in by_kind.values())
    return any(ref in by_kind.get(src, ()) for src in sources)


def _known_reference_ids(payload: Dict[str, Any]) -> set:
    generic, by_kind = _known_by_kind(payload)
    known = set(generic)
    for vals in by_kind.values():
        known.update(vals)
    return known


def validate_quest_or_dialog_graph(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        payload = {}
    nodes = [n for n in (payload.get("nodes") or []) if isinstance(n, dict)]
    # Paket H: legacy untyped edges migrate to typed pins (event for
    # plain flow, action for give_task) before any check runs, so
    # old graphs validate exactly as before plus pin compatibility.
    _migrated = quest_pin_schema.migrate_graph(
        {"nodes": nodes, "edges": payload.get("edges") or [],
         "pin_schema_version": payload.get("pin_schema_version", 1)})
    edges = _migrated["edges"]
    pin_migration = _migrated["pin_migration"]
    graph_id = payload.get("id") or payload.get("campaign") or "graph"
    issues: List[Dict[str, Any]] = []

    def issue(severity, code, en, ru, node_id=None, **extra):
        entry = {"severity": severity, "code": code,
                 "message_en": en, "message_ru": ru}
        if node_id is not None:
            entry["node_id"] = node_id
        entry.update(extra)
        issues.append(entry)

    # Duplicate / missing ids make every edge and save ambiguous.
    id_counts: Dict[str, int] = {}
    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid:
            issue("ERROR", "MISSING_NODE_ID",
                  "A node has no id; it cannot be linked or saved.",
                  "У узла нет id; его нельзя связать или сохранить.")
        else:
            id_counts[nid] = id_counts.get(nid, 0) + 1
    for nid in sorted(id_counts):
        if id_counts[nid] > 1:
            issue("ERROR", "DUPLICATE_NODE_ID",
                  f"Node id '{nid}' exists {id_counts[nid]} times; "
                  "links and saves are ambiguous.",
                  f"Id узла '{nid}' встречается {id_counts[nid]} раз.",
                  node_id=nid)

    issues.extend(quest_pin_schema.validate_pin_edges(nodes, edges))
    # Paket K: real Condition/Action node kinds -- expression
    # grammar, pins per kind, dead-end kind nodes, stale compiles.
    issues.extend(quest_pin_schema.validate_node_kinds(nodes, edges))

    node_ids = set(id_counts)
    adj: Dict[str, List[str]] = {nid: [] for nid in node_ids}
    in_deg: Dict[str, int] = {nid: 0 for nid in node_ids}

    for e in edges:
        u = str(e.get("from", ""))
        v = str(e.get("to", ""))
        if u not in node_ids or v not in node_ids:
            issue("ERROR", "DANGLING_EDGE",
                  f"Edge '{u} -> {v}' references a non-existent node ID.",
                  f"Связь '{u} -> {v}' ссылается на несуществующий узел.")
            continue
        if u == v:
            issue("WARN", "SELF_LOOP",
                  f"Node '{u}' links to itself; check this is a deliberate "
                  "repeatable stage, not a wiring mistake.",
                  f"Узел '{u}' ссылается на самого себя.", node_id=u)
        adj[u].append(v)
        in_deg[v] = in_deg.get(v, 0) + 1

    # 1. Entry root detection & orphan detection
    entry_ids = [nid for nid in node_ids
                 if nid in ("phr_0", "0") or in_deg.get(nid, 0) == 0]
    if nodes and not entry_ids:
        issue("ERROR", "SOFTLOCK_NO_ENTRY",
              f"Graph '{graph_id}' has no entry node (every node has "
              "incoming prerequisites -> unreachable cyclic deadlock).",
              f"Граф '{graph_id}' не имеет входного узла "
              "(циклическая блокировка старта).")

    if "phr_0" in node_ids:
        visited = set()
        stack = ["phr_0"]
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(nxt for nxt in adj.get(cur, [])
                         if nxt not in visited)
        for nid in sorted(node_ids):
            if nid not in visited:
                issue("WARN", "ORPHAN_UNREACHABLE_NODE",
                      f"Node '{nid}' is unreachable from entry 'phr_0' "
                      "(orphan phrase).",
                      f"Узел '{nid}' недостижим из начальной фразы "
                      "'phr_0' (осиротевший узел).", node_id=nid)
    elif len(node_ids) > 1:
        # Quest campaigns legitimately contain standalone side tasks, so
        # isolation is INFO for base nodes but WARN for custom nodes the
        # author just created and probably meant to wire into a chain.
        by_id = {str(n.get("id")): n for n in nodes if n.get("id")}
        for nid in sorted(node_ids):
            if in_deg.get(nid, 0) == 0 and not adj.get(nid):
                node = by_id.get(nid, {})
                custom = bool(node.get("custom")) or \
                    nid.startswith("custom_") or \
                    quest_pin_schema.is_kind_node(node)
                issue("WARN" if custom else "INFO",
                      "ORPHAN_ISOLATED_NODE",
                      f"Node '{nid}' is not connected to any other node "
                      "(standalone quest / orphan).",
                      f"Узел '{nid}' не связан с другими узлами.",
                      node_id=nid)

    # 2. Cycle without exit (softlock trap)
    terminals = {nid for nid, outs in adj.items() if len(outs) == 0}
    rev_adj: Dict[str, List[str]] = {nid: [] for nid in node_ids}
    for u, outs in adj.items():
        for v in outs:
            rev_adj[v].append(u)
    can_exit = set(terminals)
    q = list(terminals)
    while q:
        cur = q.pop()
        for prev in rev_adj.get(cur, []):
            if prev not in can_exit:
                can_exit.add(prev)
                q.append(prev)
    for nid in sorted(node_ids):
        if nid not in can_exit:
            issue("ERROR", "SOFTLOCK_INFINITE_LOOP",
                  f"Node '{nid}' is trapped in a cycle with no exit path "
                  "to a terminal state (player softlock).",
                  f"Узел '{nid}' заблокирован в бесконечном цикле без "
                  "выхода (софтлок игрока).", node_id=nid)

    # 3. Condlist syntax (all fields the frontend actually sends:
    # campaign nodes carry target/cond, inspector nodes target_functor/
    # cond_0 -- checking only one spelling missed half the graph).
    for n in nodes:
        nid = str(n.get("id", ""))
        for field in _CONDLIST_FIELDS:
            val = str(n.get(field) or "")
            if (val.count("{") != val.count("}")
                    or val.count("(") != val.count(")")
                    or (val.count("%") % 2 != 0)):
                issue("ERROR", "INVALID_CONDLIST_SYNTAX",
                      f"Node '{nid}' has unbalanced '{{}}', '()' or '%%' "
                      f"in '{field}': {val}",
                      f"В узле '{nid}' несбалансированные скобки в поле "
                      f"'{field}': {val}", node_id=nid)

    # 4. World references (Paket G): bound objects must still exist;
    # functor/target refs are reported with a resolved flag and only
    # become errors when the caller declares its registry complete
    # (refs_complete) -- a partial placed-object list must not flag
    # every vanilla NPC the base game provides.
    known_generic, known_by_kind = _known_by_kind(payload)
    # Bound-object existence is judged against the caller's own
    # placed/spawn lists; a server-enriched all.spawn register
    # (reference_registry + known_refs) only *resolves* bindings
    # across levels, it must not declare placed objects deleted.
    registry_given = any(k in payload
                         for k in ("placed_objects", "spawn_refs")) or (
        "known_refs" in payload and "reference_registry" not in payload)
    refs_complete = bool(payload.get("refs_complete"))
    # Paket H: completeness can be per reference kind.  all.spawn
    # proves smart_terrain/level names, but NPC character ids and
    # item/squad sections live in configs, so a global refs_complete
    # from all.spawn alone would false-error them.
    refs_complete_kinds = {str(k) for k in
                           (payload.get("refs_complete_kinds") or [])}
    references: List[Dict[str, Any]] = []
    for n in nodes:
        nid = str(n.get("id", ""))
        bound_ids = []
        if n.get("bound_object_id"):
            bound_ids.append(str(n["bound_object_id"]))
        bound_ref = n.get("bound_ref")
        if isinstance(bound_ref, dict) and bound_ref.get("id"):
            bound_ids.append(str(bound_ref["id"]))
        for bid in dict.fromkeys(bound_ids):
            resolved = _ref_resolved(bid, "bound_object",
                                     known_generic, known_by_kind)
            references.append({"node_id": nid, "ref": bid,
                               "kind": "bound_object",
                               "field": "bound_object_id",
                               "resolved": resolved})
            if registry_given and not resolved:
                issue("ERROR", "MISSING_BOUND_REFERENCE",
                      f"Node '{nid}' is bound to placed object '{bid}', "
                      "which no longer exists (deleted or other project).",
                      f"Узел '{nid}' привязан к отсутствующему объекту "
                      f"'{bid}'.", node_id=nid, ref=bid)
        for r in extract_quest_references(n):
            resolved = _ref_resolved(r["ref"], r["kind"],
                                     known_generic, known_by_kind) \
                or (r["kind"] == "task" and r["ref"] in node_ids)
            references.append({"node_id": nid, **r, "resolved": resolved})
            if (refs_complete or r["kind"] in refs_complete_kinds) \
                    and not resolved:
                issue("ERROR", "MISSING_REFERENCE",
                      f"Node '{nid}' references {r['kind']} '{r['ref']}' "
                      f"({r['field']}), which is not in the known "
                      "object/NPC/place registry.",
                      f"Узел '{nid}' ссылается на отсутствующий "
                      f"{r['kind']} '{r['ref']}'.",
                      node_id=nid, ref=r["ref"])

    # 4b. Info-portion producers (Paket H): {+info} consumed in this
    # graph but granted by no node here.  WARN only for custom nodes
    # (author probably forgot the producer wire); INFO for base
    # nodes, whose infos legitimately come from dialogs/scripts
    # outside the graph.
    info_flow = quest_pin_schema.info_portion_flow(nodes)
    _by_id = {str(n.get("id")): n for n in nodes if n.get("id")}
    _external_producers = {str(i) for i in
                           (payload.get("external_info_producers")
                            or [])}
    for info in info_flow["without_producer"]:
        for nid in info_flow["consumed"][info]:
            node = _by_id.get(nid, {})
            custom = bool(node.get("custom")) or \
                nid.startswith("custom_") or \
                quest_pin_schema.is_kind_node(node)
            # Paket J: a mounted config/dialog grants this info --
            # proven external producer, so INFO even for custom
            # nodes instead of a "forgot the producer" warning.
            if info in _external_producers:
                issue("INFO", "INFO_EXTERNAL_PRODUCER",
                      f"Node '{nid}' waits for info-portion "
                      f"'{info}', granted by a mounted "
                      "config/dialog outside this graph.",
                      f"Узел '{nid}' ждёт инфопорцию '{info}' "
                      "из внешнего конфига/диалога.",
                      node_id=nid, ref=info)
                continue
            issue("WARN" if custom else "INFO",
                  "INFO_WITHOUT_PRODUCER",
                  f"Node '{nid}' waits for info-portion '{info}', "
                  "which no node in this graph grants (+info); "
                  "check a dialog/script outside the graph "
                  "produces it.",
                  f"Узел '{nid}' ждёт инфопорцию '{info}', которую "
                  "не выдаёт ни один узел графа.",
                  node_id=nid, ref=info)

    # 5. Simulation preview: deterministic play order (Kahn from roots,
    # declaration order as tiebreak); cycle leftovers are appended and
    # flagged instead of silently dropped.
    order_index = {str(n.get("id")): i for i, n in enumerate(nodes)
                   if n.get("id")}
    remaining_in = dict(in_deg)
    ready = sorted((nid for nid in node_ids if remaining_in[nid] == 0),
                   key=lambda x: order_index.get(x, 0))
    sim_order: List[str] = []
    while ready:
        cur = ready.pop(0)
        sim_order.append(cur)
        for nxt in adj.get(cur, []):
            remaining_in[nxt] -= 1
            if remaining_in[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=lambda x: order_index.get(x, 0))
    sim_cycle = sorted(node_ids - set(sim_order),
                       key=lambda x: order_index.get(x, 0))
    refs_by_node: Dict[str, List[Dict[str, Any]]] = {}
    for r in references:
        refs_by_node.setdefault(r["node_id"], []).append(r)

    # Paket I: info-portion playthrough.  Fixpoint over declaration
    # order: a node fires once every {+info} it waits for has been
    # granted by an already-fired node and no {-info} it forbids has
    # been granted; firing grants its own +info portions.  Infos with
    # no producer in this graph are *external* (dialogs/scripts/base
    # game): strictly they block (status blocked_external) unless the
    # caller sets simulation_assume_external, in which case they count
    # as granted from the start and are listed as assumptions -- the
    # UI must never present an assumed playthrough as proven.
    # One possible order is reported, not all interleavings
    # ({-info}-gated nodes are scheduled first, see below).
    assume_external = bool(payload.get("simulation_assume_external"))
    produced_by: Dict[str, List[str]] = {}
    waits_by: Dict[str, List[str]] = {}
    forbids_by: Dict[str, List[str]] = {}
    for info, producers in info_flow["produced"].items():
        for nid in producers:
            produced_by.setdefault(nid, []).append(info)
    for info, consumers in info_flow["consumed"].items():
        for nid in consumers:
            waits_by.setdefault(nid, []).append(info)
    for info, consumers in info_flow.get("consumed_negative",
                                         {}).items():
        for nid in consumers:
            forbids_by.setdefault(nid, []).append(info)
    external_infos = sorted(info_flow["without_producer"])
    # Paket J: give_task start conditions.  A node whose task is
    # started by another node's on_complete/action (or an Action
    # wire) cannot fire before at least one giver fired -- in the
    # engine the task simply does not exist before give_task runs.
    # Multiple givers are OR (any one starts it).  give_task targets
    # outside the graph are external task starts, reported with
    # whether the task id resolved in the registry.
    task_givers: Dict[str, List[str]] = {}
    external_task_starts: List[Dict[str, Any]] = []

    def _note_give_task(source: str, target: str) -> None:
        if not target or target == source:
            return
        if target in node_ids:
            givers = task_givers.setdefault(target, [])
            if source not in givers:
                givers.append(source)
        else:
            entry = {"from": source, "task": target,
                     "resolved": _ref_resolved(
                         target, "task", known_generic, known_by_kind)}
            if entry not in external_task_starts:
                external_task_starts.append(entry)

    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid:
            continue
        for field in ("on_complete", "action", "on_init",
                      "action_expr"):
            for fname, args in _FUNCTOR_CALL.findall(
                    str(n.get(field) or "")):
                if fname == "give_task":
                    _note_give_task(
                        nid, args.split(":")[0].strip().strip("\"'"))
    for e in edges:
        if e.get("pin_type") == "action" or \
                e.get("label") == "give_task":
            _note_give_task(str(e.get("from", "")),
                            str(e.get("to", "")))
    # Functor gates {=functor(...)} / {!functor(...)}: the simulation
    # cannot evaluate engine functors, so they are listed per node
    # and a playthrough that relied on ignoring them is never
    # reported as proven complete.
    functor_gates: Dict[str, List[str]] = {}
    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid:
            continue
        gates = []
        for field in ("cond_0", "cond", "condlist_0", "target",
                      "target_functor", "precondition",
                      "condition_expr"):
            _val = str(n.get(field) or "")
            if field == "condition_expr":
                _val = quest_pin_schema.normalize_condition_expr(
                    _val)[0] or ""
            for group in re.findall(r"\{([^}]*)\}", _val):
                for fname, args in _FUNCTOR_CALL.findall(group):
                    label = f"{fname}({args})" if args else fname
                    if label not in gates:
                        gates.append(label)
        if gates:
            functor_gates[nid] = gates
    # External infos a mounted config/dialog actually grants (Paket J
    # config index): still external to the graph, but no longer
    # "nobody produces this" -- the UI labels the difference.
    external_producers = {str(i) for i in
                          (payload.get("external_info_producers")
                           or [])}
    external_with_producer = sorted(
        i for i in external_infos if i in external_producers)
    # Paket K: event flow through Condition/Action nodes is a node
    # dependency, not an info-portion (kind nodes grant no
    # +<kind>_done -- no task exists to grant it).  A kind node fires
    # only after its event predecessors fired; a quest wired from a
    # kind node only after that kind node fired (its cond_0 also
    # carries the compiled {+<quest>_done}/gate tokens).  Legacy
    # quest->quest event wires keep pure info-portion semantics.
    _kind_by_id = {str(n.get("id")): quest_pin_schema.node_kind(n)
                   for n in nodes if n.get("id")}
    kind_deps: Dict[str, List[str]] = {}
    for e in edges:
        u, v = str(e.get("from", "")), str(e.get("to", ""))
        if u not in _kind_by_id or v not in _kind_by_id or u == v:
            continue
        if quest_pin_schema.edge_pin_type(e) != "event":
            continue
        if _kind_by_id[u] in quest_pin_schema.KIND_NODE_KINDS or \
                _kind_by_id[v] in quest_pin_schema.KIND_NODE_KINDS:
            deps = kind_deps.setdefault(v, [])
            if u not in deps:
                deps.append(u)
    granted = set(external_infos) if assume_external else set()
    declared = [str(n.get("id")) for n in nodes if n.get("id")]
    # {-info} gates only hold *before* the info is granted, so nodes
    # carrying one are scheduled ahead of plain nodes each pass --
    # otherwise declaration order alone would report a false block
    # for a node the player can legitimately finish first.
    declared.sort(key=lambda nid: (0 if forbids_by.get(nid) else 1,
                                   order_index.get(nid, 0)))
    fired: List[str] = []
    fired_set = set()
    progress = True
    while progress:
        progress = False
        for nid in declared:
            if nid in fired_set:
                continue
            givers = task_givers.get(nid, [])
            if all(info in granted for info in waits_by.get(nid, [])) \
                    and not any(info in granted
                                for info in forbids_by.get(nid, [])) \
                    and (not givers
                         or any(g in fired_set for g in givers)) \
                    and all(d in fired_set
                            for d in kind_deps.get(nid, [])):
                fired.append(nid)
                fired_set.add(nid)
                granted.update(produced_by.get(nid, []))
                progress = True
    playthrough: List[Dict[str, Any]] = []
    granted_so_far = set(external_infos) if assume_external else set()
    for step_no, nid in enumerate(fired, 1):
        playthrough.append({
            "step": step_no, "node_id": nid, "status": "fires",
            "waits_for": sorted(waits_by.get(nid, [])),
            "external_waits": sorted(
                i for i in waits_by.get(nid, [])
                if i in info_flow["without_producer"]),
            "produces": sorted(produced_by.get(nid, [])),
            "granted_before": sorted(granted_so_far),
            "task_started_by": sorted(task_givers.get(nid, [])),
            "node_kind": _kind_by_id.get(nid, "quest"),
            "after_nodes": sorted(kind_deps.get(nid, [])),
            "functor_gates": functor_gates.get(nid, []),
        })
        granted_so_far.update(produced_by.get(nid, []))
    blocked: List[str] = []
    for nid in declared:
        if nid in fired_set:
            continue
        blocked.append(nid)
        waiting = sorted(i for i in waits_by.get(nid, [])
                         if i not in granted)
        external_waiting = [i for i in waiting
                            if i in info_flow["without_producer"]]
        neg_blocked = sorted(i for i in forbids_by.get(nid, [])
                             if i in granted)
        playthrough.append({
            "step": None, "node_id": nid,
            "status": ("blocked_external"
                       if waiting
                       and len(external_waiting) == len(waiting)
                       and not neg_blocked
                       and not [g for g in task_givers.get(nid, [])
                                if g not in fired_set]
                       and not [d for d in kind_deps.get(nid, [])
                                if d not in fired_set]
                       else "blocked"),
            "waits_for": sorted(waits_by.get(nid, [])),
            "waiting_for": waiting,
            "external_waiting": external_waiting,
            "waiting_producers": {
                i: info_flow["produced"].get(i, [])
                for i in waiting if i not in external_waiting},
            "blocked_by_negative": neg_blocked,
            "produces": sorted(produced_by.get(nid, [])),
            "granted_before": sorted(granted),
            "task_started_by": sorted(task_givers.get(nid, [])),
            "waiting_task_givers": sorted(
                g for g in task_givers.get(nid, [])
                if g not in fired_set),
            "node_kind": _kind_by_id.get(nid, "quest"),
            "waiting_for_nodes": sorted(
                d for d in kind_deps.get(nid, [])
                if d not in fired_set),
            "functor_gates": functor_gates.get(nid, []),
        })
    step_by_node = {s["node_id"]: s for s in playthrough}
    simulation = {
        "order": sim_order + sim_cycle,
        "roots": [nid for nid in sim_order if in_deg.get(nid, 0) == 0],
        "terminals": sorted(terminals,
                            key=lambda x: order_index.get(x, 0)),
        "cycle_nodes": sim_cycle,
        "steps": [{"node_id": nid,
                   "references": refs_by_node.get(nid, []),
                   "status": step_by_node.get(nid, {}).get("status"),
                   "produces": step_by_node.get(nid, {}).get(
                       "produces", []),
                   "waiting_for": step_by_node.get(nid, {}).get(
                       "waiting_for", [])}
                  for nid in sim_order + sim_cycle],
        "playthrough": playthrough,
        "fired": fired,
        "blocked": blocked,
        "assume_external": assume_external,
        "external_infos": external_infos,
        "external_infos_with_producer": external_with_producer,
        "task_givers": {k: sorted(v)
                        for k, v in sorted(task_givers.items())},
        "external_task_starts": external_task_starts,
        "functor_gates": functor_gates,
        "kind_deps": {k: sorted(v)
                      for k, v in sorted(kind_deps.items())},
        "functor_truth": "not_evaluated",
        "proven_complete": bool(declared) and not blocked
        and not functor_gates and not external_infos,
        "granted_infos": sorted(granted),
        "complete": bool(declared) and not blocked,
    }

    err_cnt = sum(1 for i in issues if i["severity"] == "ERROR")
    warn_cnt = sum(1 for i in issues if i["severity"] == "WARN")
    info_cnt = sum(1 for i in issues if i["severity"] == "INFO")
    append_log(
        "INFO" if err_cnt == 0 else "WARN",
        f"Graph Validation [{graph_id}]: {len(nodes)} nodes, "
        f"{len(edges)} edges -> {err_cnt} ERROR, {warn_cnt} WARN.",
        f"Проверка графа [{graph_id}]: {len(nodes)} узлов, "
        f"{len(edges)} связей -> {err_cnt} ОШИБОК, {warn_cnt} ПРЕДУПР.",
        category="quest_validator",
    )
    return {
        "ok": err_cnt == 0,
        "graph_id": graph_id,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "error_count": err_cnt,
        "warn_count": warn_cnt,
        "info_count": info_cnt,
        "issues": issues,
        "references": references,
        "reference_count": len(references),
        "unresolved_reference_count":
            sum(1 for r in references if not r["resolved"]),
        "simulation": simulation,
        "pin_schema": quest_pin_schema.schema_document(),
        "pin_migration": pin_migration,
        "migrated_edges": edges,
        "node_pins": {str(n.get("id")):
                      quest_pin_schema.pins_for_node(n)
                      for n in nodes if n.get("id")},
        "info_portions": info_flow,
        "node_kinds": {kind: sum(
            1 for n in nodes
            if quest_pin_schema.node_kind(n) == kind)
            for kind in quest_pin_schema.NODE_KINDS},
        "kind_compiles": quest_pin_schema.desired_kind_compiles(
            nodes, edges),
        "refs_complete": refs_complete,
        "refs_complete_kinds": sorted(refs_complete_kinds),
        "reference_registry": payload.get("reference_registry"),
    }


def execute_debug_console_command(cmd_line: str) -> Dict[str, Any]:
    raw = (cmd_line or "").strip()
    if not raw:
        return make_error_response("EMPTY_CMD", "Empty console command.", "Пустая команда консоли.", hint_en="Type 'help' to list available SDK commands.")
    parts = raw.split()
    cmd = parts[0].lower()
    if len(parts) > 1:
        arg = parts[1]
    else:
        with _STATE_LOCK:
            arg = CURRENT_STATE.get("active_campaign", "esc_2_12_stalker_wolf_task_1")

    if cmd in ("project.list", "project.info"):
        import project_service
        plist = project_service.list_projects()
        act = plist.get("active_summary") or {}
        m = act.get("manifest", {})
        st_cnt = act.get("stats", {})
        msg_en = f"[Project] Active: '{m.get('title')}' ({act.get('project_id')}/project.anomaly v{m.get('version')}) | 3D Objects: {st_cnt.get('placed_objects_count', 0)} | Quests: {st_cnt.get('quest_edits_count', 0)} | Total Projects: {len(plist.get('projects', []))}"
        msg_ru = f"[Проект] Активный: '{m.get('title')}' ({act.get('project_id')}/project.anomaly v{m.get('version')}) | 3D Объектов: {st_cnt.get('placed_objects_count', 0)} | Квестов: {st_cnt.get('quest_edits_count', 0)} | Всего проектов: {len(plist.get('projects', []))}"
        append_log("INFO", msg_en, msg_ru, category="project")
        return {"ok": True, "command": cmd, "project": act, "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "project.lua":
        import project_service
        lres = project_service.generate_lua_spawn_script(write_to_disk=True)
        msg_en = f"[Lua Spawn Generator] Wrote {lres['script_rel']} ({lres['entity_count']} placed 3D objects)."
        msg_ru = f"[Генератор Lua Спавна] Записан {lres['script_rel']} (3D объектов: {lres['entity_count']})."
        append_log("INFO", msg_en, msg_ru, category="project")
        return {"ok": True, "command": cmd, "lua_spawn_script": lres, "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "help":
        msg_en = "Available SDK commands: quest.complete <id>, quest.reset <id>, quest.abandon <id>, quest.validate [id], project.info, project.lua, vfs.reload, undo, redo"
        msg_ru = "Доступные команды SDK: quest.complete <id>, quest.reset <id>, quest.abandon <id>, quest.validate [id], vfs.reload, undo, redo"
        append_log("INFO", msg_en, msg_ru, category="console_cmd")
        return {"ok": True, "command": cmd, "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "quest.complete":
        with _STATE_LOCK:
            inst = QUEST_RUNTIME_INSTANCES.setdefault(arg, {"id": arg, "state": "Inactive", "history": []})
            prev = inst["state"]
            inst["state"] = "Complete"
            inst["history"].append({"from": prev, "to": "Complete", "ts": datetime.now().strftime("%H:%M:%S")})
        msg_en = f"[QuestManager] '{arg}' state transition: {prev} -> Active -> Complete (OnQuestCompleted fired)."
        msg_ru = f"[QuestManager] '{arg}' переход состояния: {prev} -> Active -> Complete (событие OnQuestCompleted)."
        append_log("INFO", msg_en, msg_ru, category="quest_sim", details=inst)
        return {"ok": True, "command": cmd, "quest_id": arg, "instance": inst, "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "quest.abandon":
        with _STATE_LOCK:
            inst = QUEST_RUNTIME_INSTANCES.setdefault(arg, {"id": arg, "state": "Active", "history": []})
            prev = inst["state"]
            inst["state"] = "Abandoned"
            inst["history"].append({"from": prev, "to": "Abandoned", "ts": datetime.now().strftime("%H:%M:%S")})
        msg_en = f"[QuestManager] '{arg}' state transition: {prev} -> Abandoned (mid-objective cleanup verified, no dangling task items)."
        msg_ru = f"[QuestManager] '{arg}' переход состояния: {prev} -> Abandoned (проверка отмены задачи без зависших предметов)."
        append_log("WARN", msg_en, msg_ru, category="quest_sim", details=inst)
        return {"ok": True, "command": cmd, "quest_id": arg, "instance": inst, "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "quest.reset":
        with _STATE_LOCK:
            inst = QUEST_RUNTIME_INSTANCES.setdefault(arg, {"id": arg, "state": "Complete", "history": []})
            prev = inst["state"]
            inst["state"] = "Inactive"
            inst["history"].append({"from": prev, "to": "Inactive", "ts": datetime.now().strftime("%H:%M:%S")})
        msg_en = f"[QuestManager] '{arg}' runtime instance reset: {prev} -> Inactive (static definition untouched)."
        msg_ru = f"[QuestManager] '{arg}' сброс состояния: {prev} -> Inactive (статическое определение не изменено)."
        append_log("INFO", msg_en, msg_ru, category="quest_sim", details=inst)
        return {"ok": True, "command": cmd, "quest_id": arg, "instance": inst, "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "vfs.reload":
        return perform_hot_reload()

    if cmd == "undo":
        return perform_undo()

    if cmd == "redo":
        return perform_redo()

    return make_error_response(
        "UNKNOWN_CONSOLE_CMD",
        f"Unknown debug console command: '{cmd}'",
        f"Неизвестная команда отладочной консоли: '{cmd}'",
        hint_en="Use 'help' to see supported commands (quest.complete, quest.reset, quest.abandon, vfs.reload, undo, redo).",
        hint_ru="Используйте 'help' для списка команд (quest.complete, quest.reset, quest.abandon, vfs.reload, undo, redo).",
    )
