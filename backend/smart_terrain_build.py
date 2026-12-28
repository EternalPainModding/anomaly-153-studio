#!/usr/bin/env python3
"""Smart-terrain / waypoint-chain service -- generation orchestration.

Owns payload validation/coercion, the per-waypoint resolution (LVID/GVID
snapping plus the SDK .way representation) and the final result assembly.
The pure content rendering and the gated filesystem writes live in their
own modules; this file only wires the pipeline together.
"""
from __future__ import annotations

from typing import Any

from path_security import (  # noqa: E402
    sanitize_component,
    sanitize_ltx_value,
)
from smart_terrain_chains import _normalize_chains  # noqa: E402
from smart_terrain_payload import (  # noqa: E402
    coerce_int,
    coerce_vector3,
    invalid_payload,
    validate_chains_payload,
    validate_respawn_params,
)
from smart_terrain_paths import _safe_ltx_name  # noqa: E402
from smart_terrain_render import _build_ltx_contents  # noqa: E402
from smart_terrain_resolution import (  # noqa: E402
    _level_position_bounds,
    _position_inside_bounds,
    resolve_lvid_and_gvid,
)
from smart_terrain_write import _resolve_output_root, _write_bundle_files  # noqa: E402


def _resolve_chains(
        chains: list[dict[str, Any]],
        center_pos: list[float],
        level_name: str,
        smart_name: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Resolve every waypoint and build the .way / patrol JSON entries."""
    resolved_chains: list[dict[str, Any]] = []
    patrol_json_entries: list[dict[str, Any]] = []
    way_ltx_blocks: list[str] = []

    for c_idx, chain in enumerate(chains):
        chain.pop("_generated", None)
        role = chain.get("role", "patrol_walk")
        cname = chain.get("name", f"{smart_name}_{role}_{c_idx + 1}")
        raw_pts = chain.get("points", [])
        if not raw_pts:
            raw_pts = [{"name": "wp00", "position": center_pos, "flags": 0}]

        res_pts = []
        edges = []
        for p_idx, pt in enumerate(raw_pts):
            if isinstance(pt, (list, tuple)):
                p_pos = [float(pt[0]), float(pt[1]), float(pt[2])]
                p_name = f"wp{p_idx:02d}|a=patrol"
                p_flags = 0
            else:
                p_pos = pt.get("position") or pt.get("pos") or [pt.get("x", center_pos[0]), pt.get("y", center_pos[1]), pt.get("z", center_pos[2])]
                p_pos = [float(p_pos[0]), float(p_pos[1]), float(p_pos[2])]
                # Waypoint names may carry flags (wp00|a=patrol) but
                # never newlines: name = <value> is a single LTX line.
                p_name = sanitize_ltx_value(pt.get("name") or f"wp{p_idx:02d}")
                p_flags = int(pt.get("flags", 1 if "look" in role or "sniper" in role else 0))

            nav = resolve_lvid_and_gvid(level_name, p_pos)
            pt_obj = {
                "id": p_idx,
                "name": p_name,
                "position": [round(p_pos[0], 4), round(p_pos[1], 4), round(p_pos[2], 4)],
                "snapped_node_pos": nav["node_pos"],
                "lvid": nav["level_vertex_id"],
                "gvid": nav["game_vertex_id"],
                "flags": p_flags,
            }
            res_pts.append(pt_obj)
            if p_idx + 1 < len(raw_pts):
                edges.append({"from": p_idx, "to": p_idx + 1, "probability": 1.0})
            elif len(raw_pts) > 2 and "walk" in role:
                edges.append({"from": p_idx, "to": 0, "probability": 1.0})

        resolved_chains.append(
            {
                "role": role,
                "name": cname,
                "points": res_pts,
                "edges": edges,
            }
        )
        patrol_json_entries.append(
            {
                "name": cname,
                "role": role,
                "points": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "position": p["position"],
                        "flags": p["flags"],
                        "lvid": p["lvid"],
                        "gvid": p["gvid"],
                    }
                    for p in res_pts
                ],
                "edges": edges,
            }
        )

        # Build SDK 0.7 / all.spawn compatible .way / LTX representation
        way_lines = [
            f"[{cname}]",
            "points = " + ", ".join("p" + str(p["id"]) for p in res_pts),
        ]
        for p in res_pts:
            links_for_p = [f"p{e['to']}(1)" for e in edges if e["from"] == p["id"]]
            way_lines.extend(
                [
                    f"[p{p['id']}]",
                    f"name = {p['name']}",
                    f"flags = {hex(p['flags'])}",
                    f"position = {p['position'][0]:.4f}, {p['position'][1]:.4f}, {p['position'][2]:.4f}",
                    f"level_vertex_id = {p['lvid']}",
                    f"game_vertex_id = {p['gvid']}",
                ]
            )
            if links_for_p:
                way_lines.append(f"links = {', '.join(links_for_p)}")
        way_ltx_blocks.append("\n".join(way_lines))

    return resolved_chains, patrol_json_entries, way_ltx_blocks


def generate_smart_terrain_and_waypoints(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Generates a complete S.T.A.L.K.E.R. Anomaly 1.5.3 Smart-Terrain + Gulag-Job + 3D-Waypoint-Chain bundle:
    - Resolves exact LVID (level.ai) and GVID (game_graph_gvids.json) for center_pos and every waypoint.
    - Generates:
      a) configs/scripts/<level>/smart/<smart_name>.ltx ([smart_terrain], squad_id, max_population, [exclusive] jobs)
      b) configs/scripts/<level>/<smart_name>_logic.ltx ([logic@...], [walker@...], [camper@...], [animpoint@...])
      c) Waypoint definitions (SDK 0.7 / all.spawn patrol format + JSON patrol graph) and Lua registration script.
    """
    level_name = sanitize_component(str(payload.get("level_name") or payload.get("level") or "l01_escape").strip(), fallback="l01_escape")
    smart_name = sanitize_component(str(payload.get("smart_name") or payload.get("name") or "esc_smart_terrain_convoy_outpost").strip(), fallback="esc_smart_terrain")
    problems = []
    max_population = coerce_int(payload, "max_population", 5, problems, minimum=0)
    squad_id = coerce_int(payload, "squad_id", 55, problems)
    respawn_idle = coerce_int(payload, "respawn_idle", 86400, problems, minimum=0)
    arrival_dist = coerce_int(payload, "arrive_dist", 45, problems, minimum=0)

    if "center_pos" in payload:
        center_raw = payload["center_pos"]
    elif "position" in payload:
        center_raw = payload["position"]
    else:
        center_raw = [-145.0, -12.0, -110.0]
    center_pos = coerce_vector3(center_raw, problems, "center_pos")

    validate_chains_payload(payload, problems)

    respawn_params = validate_respawn_params(payload, problems)
    if isinstance(respawn_params, str):
        respawn_sec_name = respawn_params.strip() or f"respawn@{smart_name}"
        spawn_subsec = "spawn_stalker@advanced"
        spawn_squads = payload.get("spawn_squads", "stalker_sim_squad_novice, stalker_sim_squad_advanced")
        spawn_num = coerce_int(payload, "spawn_num", 2, problems, minimum=0)
    elif isinstance(respawn_params, dict):
        respawn_sec_name = respawn_params.get("section_name") or f"respawn@{smart_name}"
        spawn_subsec = respawn_params.get("preset") or "spawn_stalker@advanced"
        spawn_squads = respawn_params.get("spawn_squads") or "stalker_sim_squad_novice, stalker_sim_squad_advanced"
        spawn_num = coerce_int(respawn_params, "spawn_num", 2, problems, minimum=0,
                                     label="respawn_params.spawn_num")
        if "respawn_idle" in respawn_params:
            respawn_idle = coerce_int(
                respawn_params, "respawn_idle", respawn_idle, problems, minimum=0,
                label="respawn_params.respawn_idle")
    else:
        respawn_sec_name = f"respawn@{smart_name}"
        spawn_subsec = "spawn_stalker@advanced"
        spawn_squads = "stalker_sim_squad_novice, stalker_sim_squad_advanced"
        spawn_num = 2

    # Reject disallowed write targets before level resolution/bounds
    # checks: the allowlist must be enforced even when the level (or its
    # level.ai) is not installed, and nothing is written before here.
    _, output_rejection = _resolve_output_root(
        payload, smart_name, level_name)
    if output_rejection is not None:
        return output_rejection

    # Reject positions outside the level before resolving them: the
    # resolver always snaps to the nearest vertex, so an out-of-bounds
    # point would otherwise be silently moved and reported ok=True.
    bounds: tuple[list[float], list[float]] | None = None
    if center_pos is not None:
        bounds, bounds_error = _level_position_bounds(level_name)
        if bounds_error is not None:
            problems.append(bounds_error)
        elif (bounds is not None
              and not _position_inside_bounds(center_pos, *bounds)):
            problems.append(
                f"center_pos {center_pos} is outside the bounds of level "
                f"{level_name!r} (x [{bounds[0][0]:.3f}..{bounds[1][0]:.3f}], "
                f"y [{bounds[0][1]:.3f}..{bounds[1][1]:.3f}], "
                f"z [{bounds[0][2]:.3f}..{bounds[1][2]:.3f}]); "
                f"refusing to snap to a vertex")
    if problems:
        return invalid_payload(problems)

    respawn_sec_name = _safe_ltx_name(respawn_sec_name, f"respawn@{smart_name}")
    spawn_subsec = _safe_ltx_name(spawn_subsec, "spawn_stalker@advanced")
    spawn_squads = sanitize_ltx_value(spawn_squads)

    # Resolve center_pos LVID & GVID
    center_resolved = resolve_lvid_and_gvid(level_name, center_pos)

    # Normalize & resolve all waypoint chains
    chains = _normalize_chains(payload, smart_name, center_pos)

    # Validate every waypoint before resolving/building anything: a malformed
    # point must be a structured 400, not an IndexError/ValueError/TypeError
    # that would surface as HTTP 500 (and never write half a bundle).
    for c_idx, chain in enumerate(chains):
        raw_pts = chain.get("points", [])
        if not isinstance(raw_pts, list):
            problems.append(f"waypoint_chains[{c_idx}].points must be a list")
            continue
        # Defaults synthesised by _normalize_chains are generated layout,
        # not caller positions: skip the caller-bounds check for them
        # (they still get resolved/snapped like any generated chain).
        generated = bool(chain.get("_generated"))
        for p_idx, pt in enumerate(raw_pts):
            label = f"waypoint_chains[{c_idx}].points[{p_idx}]"
            if isinstance(pt, (list, tuple)):
                coords = coerce_vector3(pt, problems, label)
                if (coords is not None and not generated
                        and bounds is not None
                        and not _position_inside_bounds(coords, *bounds)):
                    problems.append(
                        f"{label} {coords} is outside the bounds of level "
                        f"{level_name!r}; refusing to snap to a vertex")
            elif isinstance(pt, dict):
                pos = pt.get("position")
                if pos is None:
                    pos = pt.get("pos")
                if pos is None:
                    if all(key in pt for key in ("x", "y", "z")):
                        pos = [pt["x"], pt["y"], pt["z"]]
                    else:
                        problems.append(
                            f"{label} must provide a position/pos list "
                            f"or x/y/z coordinates")
                        continue
                coords = coerce_vector3(pos, problems, f"{label}.position")
                if (coords is not None and not generated
                        and bounds is not None
                        and not _position_inside_bounds(coords, *bounds)):
                    problems.append(
                        f"{label} {coords} is outside the bounds of level "
                        f"{level_name!r}; refusing to snap to a vertex")
                if "flags" in pt:
                    coerce_int(
                        pt, "flags", 0, problems,
                        label=f"{label}.flags")
            else:
                problems.append(
                    f"{label} must be a coordinate list or an object")
    if problems:
        return invalid_payload(problems)

    resolved_chains, patrol_json_entries, way_ltx_blocks = _resolve_chains(
        chains, center_pos, level_name, smart_name)
    contents = _build_ltx_contents(
        resolved_chains,
        center_pos,
        center_resolved,
        level_name,
        smart_name,
        squad_id,
        max_population,
        respawn_sec_name,
        spawn_subsec,
        spawn_squads,
        spawn_num,
        respawn_idle,
        arrival_dist,
        way_ltx_blocks,
    )
    written_files, rejection = _write_bundle_files(
        contents, payload, level_name, smart_name)
    if rejection is not None:
        return rejection

    return {
        "ok": True,
        "level_name": level_name,
        "smart_name": smart_name,
        "center_pos": [round(float(center_pos[0]), 4), round(float(center_pos[1]), 4), round(float(center_pos[2]), 4)],
        "center_lvid": center_resolved["level_vertex_id"],
        "center_gvid": center_resolved["game_vertex_id"],
        "gvid_range": [center_resolved["gvid_min"], center_resolved["gvid_max"]],
        "max_population": max_population,
        "squad_id": squad_id,
        "jobs": contents["jobs"],
        "waypoint_chains": resolved_chains,
        "patrols_json": patrol_json_entries,
        "files": {
            contents["smart_rel"]: contents["smart_ltx"],
            contents["logic_rel"]: contents["logic_ltx"],
            contents["waypoints_rel"]: contents["waypoints_ltx"],
            contents["lua_rel"]: contents["lua_script"],
        },
        "smart_ltx_path": contents["smart_rel"],
        "logic_ltx_path": contents["logic_rel"],
        "waypoints_ltx_path": contents["waypoints_rel"],
        "lua_script_path": contents["lua_rel"],
        "smart_ltx": contents["smart_ltx"],
        "logic_ltx": contents["logic_ltx"],
        "waypoints_ltx": contents["waypoints_ltx"],
        "lua_script": contents["lua_script"],
        "written_files": written_files,
    }