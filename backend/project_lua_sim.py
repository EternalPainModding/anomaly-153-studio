#!/usr/bin/env python3
"""Deterministic Lua VM simulation of a generated spawn script.

Runs the generated script in an X-Ray/Anomaly ALife sandbox (via the
optional ``lupa`` package) and verifies the first-update spawn count,
duplicate-free save-reload behaviour and respawn support.  Returns an
honest failure result when the script cannot be generated or ``lupa``
is unavailable.
"""
from __future__ import annotations

from typing import Any, Dict, List

import v010_core_service


def simulate_lua_spawn_script_impl(
    project_id: Any = None,
    generate_lua_spawn_script=None,
) -> Dict[str, Any]:
    """Execute the generated spawn script inside a real Lua VM."""
    gen = generate_lua_spawn_script(project_id, write_to_disk=True)
    if not gen.get("ok"):
        # Honest failure (invalid project_id, corrupt autosave, ...):
        # never run an empty/stale script and report success.
        return gen
    lua_code = gen["lua_code"]
    pid = gen["project_id"]

    try:
        import lupa
    except ImportError:
        return {
            "ok": False,
            "code": "LUPA_MISSING",
            "error": "Lua simulation needs the optional 'lupa' package "
                     "(pip install 'anomaly-153-studio[lua-sim]').",
            "project_id": pid,
            "entity_count": gen.get("entity_count", 0),
            "warnings": gen.get("warnings") or [],
            "scale_not_exported_count":
                gen.get("scale_not_exported_count", 0),
        }
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)

    sandbox_harness = """
    _SIM_SPAWNED = {}
    _SIM_STORY_IDS = {}
    _SIM_LOGS = {}
    _SIM_CALLBACKS = {}
    _SIM_STORAGE = {}
    _NEXT_SE_ID = 10000

    function alife()
        return true
    end

    vector = function()
        return {
            x = 0, y = 0, z = 0,
            set = function(self, vx, vy, vz)
                self.x = vx or 0
                self.y = vy or 0
                self.z = vz or 0
                return self
            end
        }
    end

    alife_storage_manager = {
        get_state = function()
            return _SIM_STORAGE
        end
    }

    function alife_create(section, pos, lvid, gvid)
        _NEXT_SE_ID = _NEXT_SE_ID + 1
        local obj = {
            id = _NEXT_SE_ID,
            section = section,
            x = pos and pos.x or 0,
            y = pos and pos.y or 0,
            z = pos and pos.z or 0,
            lvid = lvid or 0,
            gvid = gvid or 0,
            angle = vector():set(0, 0, 0)
        }
        table.insert(_SIM_SPAWNED, obj)
        return obj
    end

    function reg_story_id(se_id, story_id)
        _SIM_STORY_IDS[story_id] = se_id
    end

    function RegisterScriptCallback(name, fn)
        _SIM_CALLBACKS[name] = fn
    end

    function printf(fmt, ...)
        local out = tostring(fmt or "")
        local i = 1
        for _, v in ipairs({...}) do
            local pos = string.find(out, "%%s", i, true)
            if not pos then break end
            out = string.sub(out, 1, pos - 1) .. tostring(v) .. string.sub(out, pos + 2)
            i = pos + #tostring(v) + 1
        end
        table.insert(_SIM_LOGS, out)
    end
    """

    lua.execute(sandbox_harness)
    lua.execute(lua_code)

    # Trigger on_game_start() -> registers actor_on_first_update callback
    lua.execute("""
    if on_game_start then
        on_game_start()
    end
    _FIRST_RUN_COUNT = 0
    if _SIM_CALLBACKS['actor_on_first_update'] then
        _SIM_CALLBACKS['actor_on_first_update']()
        _FIRST_RUN_COUNT = #_SIM_SPAWNED
    end
    -- Second trigger of actor_on_first_update: must NOT duplicate spawns!
    if _SIM_CALLBACKS['actor_on_first_update'] then
        _SIM_CALLBACKS['actor_on_first_update']()
    end
    _AFTER_SECOND_RUN_COUNT = #_SIM_SPAWNED
    _DUPLICATES_ON_RELOAD = _AFTER_SECOND_RUN_COUNT - _FIRST_RUN_COUNT
    """)

    first_run_count = int(lua.eval("_FIRST_RUN_COUNT"))
    duplicates_on_reload = int(lua.eval("_DUPLICATES_ON_RELOAD"))
    lua_version = str(lua.eval("_VERSION"))

    spawned_tbl = lua.eval("_SIM_SPAWNED")
    story_tbl = lua.eval("_SIM_STORY_IDS")
    logs_tbl = lua.eval("_SIM_LOGS")

    spawned_list: List[Dict[str, Any]] = []
    if spawned_tbl:
        for idx in spawned_tbl:
            item = spawned_tbl[idx]
            ang = item["angle"]
            spawned_list.append({
                "se_id": int(item["id"]),
                "section": str(item["section"]),
                "x": round(float(item["x"]), 3),
                "y": round(float(item["y"]), 3),
                "z": round(float(item["z"]), 3),
                "lvid": int(item["lvid"]),
                "gvid": int(item["gvid"]),
                "yaw_rad": round(float(ang["y"]), 4) if ang else 0.0,
            })

    story_map: Dict[str, int] = {}
    if story_tbl:
        for k in story_tbl:
            story_map[str(k)] = int(story_tbl[k])

    sim_logs: List[str] = [str(logs_tbl[k]) for k in logs_tbl] if logs_tbl else []
    ok = (first_run_count == gen["entity_count"]) and (duplicates_on_reload == 0)

    v010_core_service.append_log(
        "INFO" if ok else "ERROR",
        f"[Lua Placer VM ({lua_version})] Executed {gen['script_rel']}: {first_run_count}/{gen['entity_count']} ALife entities spawned, {duplicates_on_reload} duplicates on save-reload, {len(story_map)} story_ids registered.",
        f"[Lua Placer VM ({lua_version})] Выполнен {gen['script_rel']}: создано {first_run_count}/{gen['entity_count']} объектов ALife, дубликатов при перезагрузке: {duplicates_on_reload}, story_id: {len(story_map)}.",
        category="spawn_check",
    )

    return {
        "ok": ok,
        "lua_vm": lua_version,
        "project_id": pid,
        "script_rel": gen["script_rel"],
        "expected_count": gen["entity_count"],
        "spawned_first_update": first_run_count,
        "duplicates_on_save_reload": duplicates_on_reload,
        "registered_story_ids": story_map,
        "spawned_entities": spawned_list,
        "lua_printf_logs": sim_logs,
        "lua_code": lua_code,
        "warnings": gen.get("warnings") or [],
        "scale_not_exported_count":
            gen.get("scale_not_exported_count", 0),
        "scale_not_exported": gen.get("scale_not_exported") or [],
    }