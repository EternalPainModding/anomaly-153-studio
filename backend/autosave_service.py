#!/usr/bin/env python3
"""
backend/autosave_service.py — Undo/Redo Stack + Persistent Project Autosave.

Extracted from backend/v010_core_service.py (M2.1 slice 3: autosave/undo/redo).
Provides:
1. Undo / Redo history stacks (`push_undo_snapshot`, `perform_undo`,
   `perform_redo`, `get_undo_history_state`).
2. Persistent project autosave (`projects/<project>/autosave/state_latest.json`)
   with load/save, corrupt-state quarantine (`quarantine_corrupt_autosave`),
   and whole-graph persistence (`save_graph_payload`, `load_graph_payload`,
   `reset_graph_payload`).
3. Placement state caps + group-state helpers
   (`_sanitize_placed_group_state`, `_group_entry`, `_obj_group`,
   `_prune_empty_group_state`, `_placed_group_state_problems`).

This module owns its module-level globals
(`CURRENT_STATE`, `UNDO_STACK`, `REDO_STACK`, `_PROJECT_GENERATION`,
`_STATE_LOCK`, `_AUTOSAVE_LOCK`, ...).  `v010_core_service` imports these
names and re-defines shim functions in its own scope closing over v010's own
module-level globals, so the names stay patchable via
`mock.patch.object(v010, "NAME")` (used by
tests/test_qa_fixes_20261220.py and the tests/test_paket_*.py suite).
"""

from __future__ import annotations

import copy
import json
import logging
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from studio_root import get_studio_root  # noqa: E402
from path_security import safe_join, sanitize_component  # noqa: E402
from atomic_io import atomic_write_text  # noqa: E402
from console_log import append_log, make_error_response  # noqa: E402
import graph_persistence  # noqa: E402
import project_scope  # noqa: E402
import cache_registry  # noqa: E402

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Locking model (the HTTP server and the native IPC pool call these services
# from several threads):
# - _STATE_LOCK guards CURRENT_STATE, UNDO_STACK, REDO_STACK and
#   QUEST_RUNTIME_INSTANCES.  RLock: placement/undo helpers re-enter.
# - _AUTOSAVE_LOCK serializes autosave snapshot+write so an older
#   snapshot can never overwrite a newer one.  It is only ever taken
#   *without* _STATE_LOCK held (the snapshot re-acquires _STATE_LOCK
#   briefly), and foreign callbacks (find_nearest_ai_fn, project
#   service, VFS) are never called under _STATE_LOCK.
# ---------------------------------------------------------------------------
_STATE_LOCK = threading.RLock()
_AUTOSAVE_LOCK = threading.RLock()

STUDIO_ROOT = get_studio_root()
PROJECTS_DIR = STUDIO_ROOT / "projects"
EXPORTS_DIR = STUDIO_ROOT / "exports"

# ---------------------------------------------------------------------------
# 1. UNDO / REDO STACK + PERSISTENT AUTOSAVE STATE
# ---------------------------------------------------------------------------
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


# Paket N caps (fuzz/stress): bounded placed-object and group state
# so a crafted autosave/placement payload cannot grow state without
# limit.  Generous for real authoring (a level base is tens of
# objects, not thousands).
MAX_PLACED_OBJECTS = 10_000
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
        with _STATE_LOCK:
            if loaded is not None:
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
            else:
                # Corrupt or missing state file with an explicit
                # restore: install the project defaults into
                # CURRENT_STATE so the previous project's objects,
                # edits and graphs cannot leak into this project.
                CURRENT_STATE.clear()
                CURRENT_STATE.update(
                    copy.deepcopy(_default_state(project)))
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
            "Previously stored graph was corrupt ("
            + "; ".join(previous_problems)
            + "); the reset removed it and the old autosave state is "
              "kept as state_latest.json.bak"]
    return result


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
