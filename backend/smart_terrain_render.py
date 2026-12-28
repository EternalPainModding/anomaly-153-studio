#!/usr/bin/env python3
"""Smart-terrain / waypoint-chain service -- LTX/Lua bundle rendering.

Pure content builders: given the resolved chains and generation
parameters they produce the four file bodies (smart LTX, logic LTX,
waypoints LTX and the Lua registration script) plus the logical paths
inside the gamedata tree.  No filesystem writes and no payload parsing
happen here.
"""
from __future__ import annotations

import json
from typing import Any


def _build_jobs_and_logic(
        resolved_chains: list[dict[str, Any]],
        center_resolved: dict[str, Any],
        level_name: str,
        smart_name: str,
) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Build the Gulag job definitions and the logic LTX sections."""
    logic_rel_path = f"{level_name}\\{smart_name}_logic.ltx"
    exclusive_lines: list[str] = []
    logic_blocks = [
        "; ============================================================================",
        f"; Smart-Terrain Exclusive Gulag Logic: {smart_name} ({level_name})",
        f"; Center LVID={center_resolved['level_vertex_id']}, GVID={center_resolved['game_vertex_id']}",
        "; ============================================================================",
        "",
    ]

    # Lookup helper for guard_look chain if paired with guard_walk
    look_chains = {c["role"]: c["name"] for c in resolved_chains if "look" in c["role"]}
    default_look_path = look_chains.get("guard_look")

    job_definitions: list[dict[str, Any]] = []
    guard_idx = 0
    patrol_idx = 0
    sniper_idx = 0
    camp_idx = 0

    for c in resolved_chains:
        role = c["role"]
        cname = c["name"]
        first_pt = c["points"][0]

        if role == "guard_look":
            # Look chain is paired with guard_walk or sniper_walk
            continue

        if role == "guard_walk" or role.startswith("guard"):
            guard_idx += 1
            job_sec = f"{smart_name}_guard_{guard_idx}"
            look_path = default_look_path or f"{cname}_look"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = walker@{job_sec}",
                    "prior = 110",
                    "",
                    f"[walker@{job_sec}]",
                    f"path_walk = {cname}",
                    f"path_look = {look_path}",
                    "def_state_standing = guard",
                    "def_state_moving = patrol",
                    f"meet = meet@{smart_name}",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "walker",
                    "role": "guard_walk",
                    "prior": 110,
                    "path_walk": cname,
                    "path_look": look_path,
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

        elif role == "sniper_walk" or role.startswith("sniper"):
            sniper_idx += 1
            job_sec = f"{smart_name}_sniper_{sniper_idx}"
            look_path = default_look_path or f"{cname}_look"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = camper@{job_sec}",
                    "prior = 120",
                    "",
                    f"[camper@{job_sec}]",
                    f"path_walk = {cname}",
                    f"path_look = {look_path}",
                    "radius = 25",
                    "def_state_moving = sneak",
                    "def_state_campering = hide_na",
                    "def_state_campering_fire = hide_sniper_fire",
                    "sniper = true",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "camper",
                    "role": "sniper_walk",
                    "prior": 120,
                    "path_walk": cname,
                    "path_look": look_path,
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

        elif role == "camp_work" or role.startswith("camp") or role.startswith("animpoint"):
            camp_idx += 1
            job_sec = f"{smart_name}_camp_work_{camp_idx}"
            cover_name = f"{smart_name}_animpoint_kamp{camp_idx}"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = animpoint@{job_sec}",
                    "prior = 75",
                    "",
                    f"[animpoint@{job_sec}]",
                    f"cover_name = {cover_name}",
                    "use_camp = true",
                    f"meet = meet@{smart_name}",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "animpoint",
                    "role": "camp_work",
                    "prior": 75,
                    "cover_name": cover_name,
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

        else:
            patrol_idx += 1
            job_sec = f"{smart_name}_patrol_{patrol_idx}"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = walker@{job_sec}",
                    "prior = 95",
                    "",
                    f"[walker@{job_sec}]",
                    f"path_walk = {cname}",
                    *([f"path_look = {default_look_path}"] if default_look_path else []),
                    "def_state_moving1 = patrol",
                    "def_state_moving2 = assault",
                    f"meet = meet@{smart_name}",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "walker",
                    "role": "patrol_walk",
                    "prior": 95,
                    "path_walk": cname,
                    "path_look": default_look_path or "",
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

    logic_blocks.extend(
        [
            f"[meet@{smart_name}]",
            "close_anim = nil",
            "close_victim = nil",
            "far_anim = nil",
            "far_victim = nil",
            "close_distance = 0",
            "far_distance = 0",
            "use = true",
            "allow_break = true",
            "meet_on_talking = false",
            "",
        ]
    )
    return logic_blocks, exclusive_lines, job_definitions


def _build_smart_ltx(
        exclusive_lines: list[str],
        respawn_sec_name: str,
        spawn_subsec: str,
        spawn_squads: str,
        spawn_num: int,
        squad_id: int,
        max_population: int,
        respawn_idle: int,
        arrival_dist: int,
) -> str:
    smart_ltx_lines = [
        "[smart_terrain]",
        f"squad_id = {squad_id}",
        f"max_population = {max_population}",
        f"respawn_params = {respawn_sec_name}",
        f"respawn_idle = {respawn_idle}",
        f"arrive_dist = {arrival_dist}",
        "",
        f"[{respawn_sec_name}]",
        f"{spawn_subsec}",
        "",
        f"[{spawn_subsec}]",
        f"spawn_squads = {spawn_squads}",
        f"spawn_num = {spawn_num}",
        "",
        "[exclusive]",
        *exclusive_lines,
        "",
    ]
    return "\n".join(smart_ltx_lines)


def _build_waypoints_ltx(way_ltx_blocks: list[str]) -> str:
    return "\n\n".join(way_ltx_blocks) + "\n"


def _build_lua_script(
        resolved_chains: list[dict[str, Any]],
        center_pos: list[float],
        center_resolved: dict[str, Any],
        level_name: str,
        smart_name: str,
        max_population: int,
) -> str:
    lua_waypoints_entries = []
    for c in resolved_chains:
        pts_lua = ", ".join(
            f"{{name={json.dumps(p['name'])}, pos={{x={p['position'][0]:.3f}, y={p['position'][1]:.3f}, z={p['position'][2]:.3f}}}, lvid={p['lvid']}, gvid={p['gvid']}, flags={p['flags']}}}"
            for p in c["points"]
        )
        lua_waypoints_entries.append(f"    [{json.dumps(c['name'])}] = {{ role = {json.dumps(c['role'])}, points = {{ {pts_lua} }} }}")

    lua_chains_joined = ",\n".join(lua_waypoints_entries)
    return f"""-- ============================================================================
-- Anomaly 1.5.3 Studio — Smart-Terrain & 3D Waypoint Registration Script
-- Smart Terrain: {smart_name} ({level_name})
-- Center Pos   : ({center_pos[0]:.3f}, {center_pos[1]:.3f}, {center_pos[2]:.3f})
-- Center LVID  : {center_resolved['level_vertex_id']} | Center GVID: {center_resolved['game_vertex_id']}
-- ============================================================================

local SMART_NAME = {json.dumps(smart_name)}
local LEVEL_NAME = {json.dumps(level_name)}
local CENTER_POS = vector():set({center_pos[0]:.3f}, {center_pos[1]:.3f}, {center_pos[2]:.3f})
local CENTER_LVID = {center_resolved['level_vertex_id']}
local CENTER_GVID = {center_resolved['game_vertex_id']}
local MAX_POPULATION = {max_population}

SMART_WAYPOINT_CHAINS = {{
{lua_chains_joined}
}}

function get_smart_terrain_descriptor()
    return {{
        name = SMART_NAME,
        level = LEVEL_NAME,
        lvid = CENTER_LVID,
        gvid = CENTER_GVID,
        max_population = MAX_POPULATION,
        chains = SMART_WAYPOINT_CHAINS,
    }}
end

local function on_game_load()
    if level.name() ~= LEVEL_NAME then return end
    printf("[Anomaly Studio] Registered Smart Terrain %s on %s (LVID=%s, GVID=%s, chains=%s)",
        SMART_NAME, LEVEL_NAME, tostring(CENTER_LVID), tostring(CENTER_GVID), tostring(#SMART_WAYPOINT_CHAINS))
end

function on_game_start()
    RegisterScriptCallback("on_game_load", on_game_load)
end
"""


def _build_ltx_contents(
        resolved_chains: list[dict[str, Any]],
        center_pos: list[float],
        center_resolved: dict[str, Any],
        level_name: str,
        smart_name: str,
        squad_id: int,
        max_population: int,
        respawn_sec_name: str,
        spawn_subsec: str,
        spawn_squads: str,
        spawn_num: int,
        respawn_idle: int,
        arrival_dist: int,
        way_ltx_blocks: list[str],
) -> dict[str, Any]:
    logic_blocks, exclusive_lines, job_definitions = _build_jobs_and_logic(
        resolved_chains, center_resolved, level_name, smart_name)
    smart_ltx_content = _build_smart_ltx(
        exclusive_lines,
        respawn_sec_name,
        spawn_subsec,
        spawn_squads,
        spawn_num,
        squad_id,
        max_population,
        respawn_idle,
        arrival_dist,
    )
    logic_ltx_content = "\n".join(logic_blocks)
    waypoints_ltx_content = _build_waypoints_ltx(way_ltx_blocks)
    lua_script_content = _build_lua_script(
        resolved_chains,
        center_pos,
        center_resolved,
        level_name,
        smart_name,
        max_population,
    )

    smart_rel = f"configs/scripts/{level_name}/smart/{smart_name}.ltx"
    logic_rel = f"configs/scripts/{level_name}/{smart_name}_logic.ltx"
    waypoints_rel = f"configs/scripts/{level_name}/{smart_name}_waypoints.ltx"
    lua_rel = f"scripts/{smart_name}_register.script"

    return {
        "smart_ltx": smart_ltx_content,
        "logic_ltx": logic_ltx_content,
        "waypoints_ltx": waypoints_ltx_content,
        "lua_script": lua_script_content,
        "smart_rel": smart_rel,
        "logic_rel": logic_rel,
        "waypoints_rel": waypoints_rel,
        "lua_rel": lua_rel,
        "jobs": job_definitions,
    }