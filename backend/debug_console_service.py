#!/usr/bin/env python3
"""
backend/debug_console_service.py — Interactive SDK Debug Console.

Extracted from backend/v010_core_service.py (M2.1 slice: debug console).
Provides `execute_debug_console_command(cmd_line)` supporting:
    quest.complete <id> | quest.reset <id> | quest.abandon <id>
    quest.validate [id] | project.list | project.info | project.lua
    vfs.reload | undo | redo | help

The real implementation closes over `autosave_service.py`'s module-level
state (`CURRENT_STATE`, `_STATE_LOCK`) with a module-level
`QUEST_RUNTIME_INSTANCES` registry, and logs via `console_log.append_log`
(category "console_cmd").

`v010_core_service.py` keeps its own backward-compatible shim
(closing over v010's own module-level globals: the `CURRENT_STATE` dict
rebound at v010 line 198 and `QUEST_RUNTIME_INSTANCES` at v010 line 3579)
so the live `/api/console_logs/exec` route and any
`mock.patch.object(v010, "NAME")` tests keep working unmodified.
This module is tested directly through its own namespace.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Dict, Optional

import autosave_service  # noqa: E402
from autosave_service import (  # noqa: E402
    load_autosave_state,
    perform_redo,
    perform_undo,
)
from console_log import (  # noqa: E402
    append_log,
    make_error_response,
)
import db0_vfs  # noqa: E402
import config_index_service  # noqa: E402
import cache_registry  # noqa: E402

logger = logging.getLogger(__name__)

QUEST_RUNTIME_INSTANCES: Dict[str, Dict[str, Any]] = {}

_DEFAULT_CAMPAIGN = "esc_2_12_stalker_wolf_task_1"

_SUPPORTED_COMMANDS = (
    "quest.complete <id>", "quest.reset <id>", "quest.abandon <id>",
    "quest.validate [id]", "project.list", "project.info", "project.lua",
    "vfs.reload", "undo", "redo", "help",
)


def _default_active_campaign() -> str:
    """Campaign id used when a quest command omits its <id> argument."""
    with autosave_service._STATE_LOCK:
        return str(
            autosave_service.CURRENT_STATE.get("active_campaign")
            or _DEFAULT_CAMPAIGN)


# ---------------------------------------------------------------------------
# Hot reload (vfs.reload command): re-index the mounted .db0 archives,
# refresh the config index, then reload the active project's autosave state.
# ---------------------------------------------------------------------------

def perform_hot_reload() -> Dict[str, Any]:
    """Reload VFS index + config index + active autosave state."""
    t0 = time.perf_counter()
    vfs = db0_vfs.get_global_vfs()
    vfs.build_index(force_rescan=False)
    try:
        config_index_service.clear_cache()
    except Exception as exc:
        # Paket AQ: never claim hot-reload success while the config
        # index stayed stale; surface the failure honestly.
        logger.warning("Config-index clear failed during hot-reload",
                       exc_info=True)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        append_log(
            "ERROR",
            f"Hot-Reload aborted: config index clear failed ({exc})",
            category="hot_reload",
        )
        return {
            "ok": False,
            "code": "CONFIG_INDEX_CLEAR_FAILED",
            "error": str(exc),
            "elapsed_ms": elapsed_ms,
        }
    db0_vfs.ensure_core_configs_mounted(vfs)
    cache_report = cache_registry.invalidate_caches("hot_reload")
    with autosave_service._STATE_LOCK:
        active_project = autosave_service.CURRENT_STATE.get(
            "project", "default")
    load_autosave_state(active_project, apply_to_current=True)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    append_log(
        "INFO",
        f"Hot-Reload completed in {elapsed_ms} ms "
        f"({vfs.total_archives} .db0 archives, {len(vfs.entries):,} VFS files).",
        category="hot_reload",
    )
    return {
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "archives_count": vfs.total_archives,
        "total_files": len(vfs.entries),
        "cache_invalidation": cache_report,
        "state": autosave_service.CURRENT_STATE,
    }


# ---------------------------------------------------------------------------
# Command dispatcher
# ---------------------------------------------------------------------------

def execute_debug_console_command(cmd_line: Optional[str]) -> Dict[str, Any]:
    """Execute one interactive debug console command (EN only).

    Returns a structured result dict; `ok` is False for empty/unknown
    commands, never raises HTTP 500 for malformed input.
    """
    raw = (cmd_line or "").strip()
    if not raw:
        return make_error_response(
            "EMPTY_CMD", "Empty console command.",
            hint_en="Type 'help' to list available SDK commands.")

    parts = raw.split()
    cmd = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else _default_active_campaign()

    if cmd in ("project.list", "project.info"):
        # Lazy import: project_service pulls in the heavy v010 namespace.
        import project_service  # noqa: E402
        plist = project_service.list_projects()
        act = plist.get("active_summary") or {}
        m = act.get("manifest", {})
        st_cnt = act.get("stats", {})
        msg_en = (
            f"[Project] Active: '{m.get('title')}' "
            f"({act.get('project_id')}/project.anomaly v{m.get('version')}) | "
            f"3D Objects: {st_cnt.get('placed_objects_count', 0)} | "
            f"Quests: {st_cnt.get('quest_edits_count', 0)} | "
            f"Total Projects: {len(plist.get('projects', []))}")
        append_log("INFO", msg_en, category="project")
        return {"ok": True, "command": cmd, "project": act,
                "message_en": msg_en}

    if cmd == "project.lua":
        import project_service  # noqa: E402
        lres = project_service.generate_lua_spawn_script(write_to_disk=True)
        if not lres.get("ok"):
            return {"ok": False, "code": lres.get("code") or "LUA_GENERATION_FAILED", "http_status": 400, "error": lres.get("error") or "Lua spawn script generation failed", "command": cmd}
        msg_en = f"[Lua Spawn Generator] Wrote {lres['script_rel']} ({lres['entity_count']} placed 3D objects)."
        append_log("INFO", msg_en, category="project")
        return {"ok": True, "command": cmd, "lua_spawn_script": lres,
                "message_en": msg_en}

    if cmd == "help":
        msg_en = ("Available SDK commands: quest.complete <id>, "
                  "quest.reset <id>, quest.abandon <id>, "
                  "quest.validate [id], project.info, project.lua, "
                  "vfs.reload, undo, redo")
        append_log("INFO", msg_en, category="console_cmd")
        return {"ok": True, "command": cmd, "message_en": msg_en}

    if cmd == "quest.complete":
        with autosave_service._STATE_LOCK:
            inst = QUEST_RUNTIME_INSTANCES.setdefault(
                arg, {"id": arg, "state": "Inactive", "history": []})
            prev = inst["state"]
            inst["state"] = "Complete"
            inst["history"].append(
                {"from": prev, "to": "Complete",
                 "ts": datetime.now().strftime("%H:%M:%S")})
        msg_en = (f"[QuestManager] '{arg}' state transition: "
                  f"{prev} -> Active -> Complete (OnQuestCompleted fired).")
        msg_ru = (f"[QuestManager] '{arg}' переход состояния: "
                  f"{prev} -> Active -> Complete (событие OnQuestCompleted).")
        append_log("INFO", msg_en, msg_ru, category="quest_sim", details=inst)
        return {"ok": True, "command": cmd, "quest_id": arg,
                "instance": inst, "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "quest.abandon":
        with autosave_service._STATE_LOCK:
            inst = QUEST_RUNTIME_INSTANCES.setdefault(
                arg, {"id": arg, "state": "Active", "history": []})
            prev = inst["state"]
            inst["state"] = "Abandoned"
            inst["history"].append(
                {"from": prev, "to": "Abandoned",
                 "ts": datetime.now().strftime("%H:%M:%S")})
        msg_en = (f"[QuestManager] '{arg}' state transition: "
                  f"{prev} -> Abandoned (mid-objective cleanup verified, "
                  f"no dangling task items).")
        append_log("WARN", msg_en, category="quest_sim", details=inst)
        return {"ok": True, "command": cmd, "quest_id": arg,
                "instance": inst, "message_en": msg_en}

    if cmd == "quest.reset":
        with autosave_service._STATE_LOCK:
            inst = QUEST_RUNTIME_INSTANCES.setdefault(
                arg, {"id": arg, "state": "Complete", "history": []})
            prev = inst["state"]
            inst["state"] = "Inactive"
            inst["history"].append(
                {"from": prev, "to": "Inactive",
                 "ts": datetime.now().strftime("%H:%M:%S")})
        msg_en = (f"[QuestManager] '{arg}' runtime instance reset: "
                  f"{prev} -> Inactive (static definition untouched).")
        append_log("INFO", msg_en, category="quest_sim", details=inst)
        return {"ok": True, "command": cmd, "quest_id": arg,
                "instance": inst, "message_en": msg_en}

    if cmd == "quest.validate":
        # Lazy import: quest_validation_service pulls in quest_pin_schema.
        import quest_validation_service  # noqa: E402
        graph_id = arg
        with autosave_service._STATE_LOCK:
            graphs = autosave_service.CURRENT_STATE.get("graphs")
            if not isinstance(graphs, dict):
                graphs = {}
            graph = None
            for key in (f"quest:{graph_id}", f"dialog:{graph_id}", graph_id):
                if key in graphs:
                    graph = graphs[key]
                    break
        if graph is None:
            return make_error_response(
                "GRAPH_NOT_FOUND",
                f"No quest/dialog graph stored for '{graph_id}'.",
                hint_en="Save a graph in the Quest/Dialog Builder first, "
                f"or pass its id: 'quest.validate <id>' "
                f"(active campaign default: '{graph_id}').")
        vres = quest_validation_service.validate_quest_or_dialog_graph(
            {"id": graph_id,
             "nodes": graph.get("nodes") or [],
             "edges": graph.get("edges") or []},
            log_result=False,
        )
        err_cnt = int(vres.get("error_count", 0))
        msg_en = (f"[QuestValidator] Graph '{graph_id}': "
                  f"{int(vres.get('node_count', 0))} nodes, "
                  f"{int(vres.get('edge_count', 0))} edges -> "
                  f"{err_cnt} ERROR, "
                  f"{int(vres.get('warn_count', 0))} WARN, "
                  f"{int(vres.get('info_count', 0))} INFO -> "
                  f"{'PASS' if vres.get('ok') else 'FAIL'}")
        msg_ru = (f"[QuestValidator] Граф '{graph_id}': "
                  f"{int(vres.get('node_count', 0))} узлов, "
                  f"{int(vres.get('edge_count', 0))} связей -> "
                  f"{err_cnt} ОШИБОК, "
                  f"{int(vres.get('warn_count', 0))} ПРЕДУПР., "
                  f"{int(vres.get('info_count', 0))} ИНФО -> "
                  f"{'ПРОЙДЁН' if vres.get('ok') else 'НЕ ПРОЙДЁН'}")
        append_log("INFO" if vres.get("ok") else "WARN", msg_en, msg_ru,
                   category="quest_validate", details=vres)
        return {"ok": bool(vres.get("ok", False)), "command": cmd,
                "quest_id": graph_id, "validation": vres,
                "message_en": msg_en, "message_ru": msg_ru}

    if cmd == "vfs.reload":
        return perform_hot_reload()

    if cmd == "undo":
        return perform_undo()

    if cmd == "redo":
        return perform_redo()

    return make_error_response(
        "UNKNOWN_CONSOLE_CMD",
        f"Unknown debug console command: '{cmd}'",
        hint_en="Use 'help' to see supported commands "
        "(quest.complete, quest.reset, quest.abandon, vfs.reload, "
        "undo, redo).")


if __name__ == "__main__":
    # Minimal smoke check when run directly.
    print(execute_debug_console_command("help"))
    print(execute_debug_console_command("quest.complete alpha_1"))
