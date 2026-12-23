#!/usr/bin/env python3
"""
backend/autosave_persistence.py — Autosave I/O, undo/redo, and save_autosave_payload.

Load/quarantine/persist project state and command-pattern undo/redo. Uses
module-level state from autosave_state.
"""
from __future__ import annotations

import copy
import json
import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from path_security import sanitize_component
from console_log import append_log, make_error_response
import graph_persistence

import autosave_access as ag

from autosave_state import (
    GROUP_NAME_MAX,
    MAX_GROUP_STATE_LEVELS,
    MAX_GROUPS_PER_LEVEL,
    MAX_PLACED_OBJECTS,
    _autosave_dir,
    _autosave_state_problem,
    _default_state,
    _placed_group_state_problems,
    _prune_empty_group_state,
    _sanitize_placed_group_state,
    check_payload_project_guard,
    get_project_generation,
)

logger = logging.getLogger(__name__)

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
    ag.CURRENT_STATE nor create directories.  Callers that genuinely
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
        with ag._STATE_LOCK:
            if loaded is not None:
                ag.CURRENT_STATE.update(copy.deepcopy(loaded))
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
                        ag.CURRENT_STATE[key] = copy.deepcopy(empty)
                _prune_empty_group_state()
            else:
                # Corrupt or missing state file with an explicit
                # restore: install the project defaults into
                # ag.CURRENT_STATE so the previous project's objects,
                # edits and graphs cannot leak into this project.
                ag.CURRENT_STATE.clear()
                ag.CURRENT_STATE.update(
                    copy.deepcopy(_default_state(project)))
        return ag.CURRENT_STATE
    state = _default_state(project)
    if loaded is not None:
        state.update(copy.deepcopy(loaded))
    return state


def _persist_autosave(label_en: str = "Autosave", label_ru: str = "Автосохранение") -> None:
    # Snapshot under ag._STATE_LOCK, write under ag._AUTOSAVE_LOCK only:
    # callers must not hold ag._STATE_LOCK here (see locking model above).
    with ag._AUTOSAVE_LOCK:
        with ag._STATE_LOCK:
            ag.CURRENT_STATE["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            proj = ag.CURRENT_STATE.get("project", "default")
            snapshot = copy.deepcopy(ag.CURRENT_STATE)
        f = _autosave_dir(proj) / "state_latest.json"
        # Atomic + .bak backup (Paket L): the autosave now carries
        # whole authoring graphs, so the previous state must survive
        # every write as state_latest.json.bak.
        ag.atomic_write_text(
            f, json.dumps(snapshot, indent=2, ensure_ascii=False),
            encoding="utf-8", backup=True,
        )


def push_undo_snapshot(action_en: str, action_ru: str = "") -> None:
    with ag._STATE_LOCK:
        snap = {
            "action_en": action_en,
            "action_ru": action_ru or action_en,
            "ts": datetime.now().strftime("%H:%M:%S"),
            "state": copy.deepcopy(ag.CURRENT_STATE),
        }
        ag.UNDO_STACK.append(snap)
        if len(ag.UNDO_STACK) > 60:
            ag.UNDO_STACK.pop(0)
        ag.REDO_STACK.clear()


def perform_undo() -> Dict[str, Any]:
    with ag._STATE_LOCK:
        if not ag.UNDO_STACK:
            empty = {
                "ok": False, "message_en": "Nothing to undo.",
                "message_ru": "Нет действий для отмены.",
                "state": ag.CURRENT_STATE, "undo_count": 0,
                "redo_count": len(ag.REDO_STACK),
            }
            last = None
        else:
            empty = None
            last = ag.UNDO_STACK.pop()
            ag.REDO_STACK.append({
                "action_en": last["action_en"],
                "action_ru": last["action_ru"],
                "ts": datetime.now().strftime("%H:%M:%S"),
                "state": copy.deepcopy(ag.CURRENT_STATE),
            })
            # In-place restore: other modules/callers may hold a
            # reference to ag.CURRENT_STATE; rebinding would leave them
            # looking at stale state (audit fix).
            restored = copy.deepcopy(last["state"])
            ag.CURRENT_STATE.clear()
            ag.CURRENT_STATE.update(restored)
            result = {
                "ok": True,
                "action_en": last["action_en"],
                "action_ru": last["action_ru"],
                "state": ag.CURRENT_STATE,
                "undo_count": len(ag.UNDO_STACK),
                "redo_count": len(ag.REDO_STACK),
            }
    if empty is not None:
        append_log("WARN", "Undo: Nothing to undo.", "Отмена: нет действий для отмены.", category="undo")
        return empty
    _persist_autosave()
    append_log("INFO", f"Undo applied: {last['action_en']}", f"Отменено действие: {last['action_ru']}", category="undo")
    return result


def perform_redo() -> Dict[str, Any]:
    with ag._STATE_LOCK:
        if not ag.REDO_STACK:
            empty = {
                "ok": False, "message_en": "Nothing to redo.",
                "message_ru": "Нет действий для повтора.",
                "state": ag.CURRENT_STATE, "undo_count": len(ag.UNDO_STACK),
                "redo_count": 0,
            }
            nxt = None
        else:
            empty = None
            nxt = ag.REDO_STACK.pop()
            ag.UNDO_STACK.append({
                "action_en": nxt["action_en"],
                "action_ru": nxt["action_ru"],
                "ts": datetime.now().strftime("%H:%M:%S"),
                "state": copy.deepcopy(ag.CURRENT_STATE),
            })
            restored = copy.deepcopy(nxt["state"])
            ag.CURRENT_STATE.clear()
            ag.CURRENT_STATE.update(restored)
            result = {
                "ok": True,
                "action_en": nxt["action_en"],
                "action_ru": nxt["action_ru"],
                "state": ag.CURRENT_STATE,
                "undo_count": len(ag.UNDO_STACK),
                "redo_count": len(ag.REDO_STACK),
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
        with ag._STATE_LOCK:
            active_project = ag.CURRENT_STATE.get("project", "default")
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
    with ag._STATE_LOCK:
        previous_level = ag.CURRENT_STATE.get("active_level")
        updates = {k: copy.deepcopy(payload[k]) for k in keys
                   if k in payload and payload[k] is not None}
        if "placed_group_state" in updates:
            updates["placed_group_state"] = \
                _sanitize_placed_group_state(
                    updates["placed_group_state"])
        # No actual change -> no undo snapshot (audit fix: periodic
        # autosaves used to consume the undo history with no-ops).
        changed = any(ag.CURRENT_STATE.get(k) != v for k, v in updates.items())
        if changed and payload.get("record_undo", True):
            push_undo_snapshot(action_en, action_ru)
        if changed:
            ag.CURRENT_STATE.update(updates)
            _prune_empty_group_state()
        result = {
            "ok": True,
            "project_generation": get_project_generation(),
            "changed": changed,
            "state": ag.CURRENT_STATE,
            "undo_count": len(ag.UNDO_STACK),
            "redo_count": len(ag.REDO_STACK),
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
def get_undo_history_state() -> Dict[str, Any]:
    with ag._STATE_LOCK:
        return _undo_history_state_locked()


def _undo_history_state_locked() -> Dict[str, Any]:
    return {
        "ok": True,
        "schema_version": "1.0.0",
        "undo_count": len(ag.UNDO_STACK),
        "redo_count": len(ag.REDO_STACK),
        "undo_commands": [
            {"index": i, "action_en": item.get("action_en", ""), "action_ru": item.get("action_ru", ""), "ts": item.get("ts", "")}
            for i, item in enumerate(ag.UNDO_STACK)
        ],
        "redo_commands": [
            {"index": i, "action_en": item.get("action_en", ""), "action_ru": item.get("action_ru", ""), "ts": item.get("ts", "")}
            for i, item in enumerate(ag.REDO_STACK)
        ],
    }
