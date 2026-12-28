#!/usr/bin/env python3
"""Project application and export entry points for the Promzone merc base.

:func:`apply_to_studio_project` creates/switches to the generated project,
places every base object and writes the spawn script.  :func:`export_base`
runs all gates and writes the gamedata bundle; :func:`write_mo2_zip`
wraps it in a Mod2 archive.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from atomic_io import atomic_write_bytes  # noqa: E402
from path_security import safe_join, validate_write_target  # noqa: E402

from promzone_merc_build import (  # noqa: E402
    build_files,
    build_smart_terrain_design,
)
from promzone_merc_config_gate import validate_against_config_index  # noqa: E402
from promzone_merc_data import LEVEL, PLACEMENTS, PROJECT_ID  # noqa: E402
from promzone_merc_validation import (  # noqa: E402
    collision_check,
    validate_definition,
    validate_quests_and_dialogs,
)


def apply_to_studio_project(switch_back: bool = True) -> Dict[str, Any]:
    import project_service
    import settings_service
    import v010_core_service
    previous = settings_service.load_settings().get("active_project") \
        or "default"
    created = False
    if not project_service._project_exists(PROJECT_ID):
        res = project_service.create_project({
            "project_id": PROJECT_ID,
            "title": "Promzone Mercenary Gas Station Base",
            "version": "0.1.0",
            "description": "Merc base at prom_12 gas station + living "
                           "Promzone ecosystem (Garbage density).",
            "switch_to": False})
        if res.get("ok") is False:
            return {"ok": False, "code": res.get("code"),
                    "error": res.get("error")}
        created = True
    project_service.save_manifest(PROJECT_ID, {
        "entry_level": LEVEL, "entry_campaign": "tm_prom_merc.ltx",
        "entry_dialog": "prom_merc_commander_intro",
        "archive_name": "zzz_prom_merc_base.db0"})
    switch = project_service.switch_project({"project_id": PROJECT_ID})
    if switch.get("ok") is False:
        return {"ok": False, "code": switch.get("code"),
                "error": switch.get("error")}
    try:
        clear = v010_core_service.handle_placement_action(
            {"op": "clear", "level": LEVEL})
        if clear.get("ok") is False:
            return {"ok": False, "error": f"placement clear failed: {clear}"}
        placed = []
        for p in PLACEMENTS:
            res = v010_core_service.handle_placement_action({
                "op": "place", "level": LEVEL, "name": p["name"],
                "section": p["section"], "mesh": p["mesh"],
                "category": p["category"], "x": p["pos"][0],
                "y": p["pos"][1], "z": p["pos"][2], "rot_y": p["rot_y"],
                "scale": 1.0, "lvid": p["lvid"], "gvid": p["gvid"],
                "story_id": p["story_id"]})
            if res.get("ok") is False:
                return {"ok": False,
                        "error": f"placement {p['name']} failed: {res}"}
            placed.append(res["object"]["name"])
        save = project_service.save_project_and_snapshot({
            "project_id": PROJECT_ID, "create_snapshot": True,
            "snapshot_label": "prom_merc_base"})
        lua = project_service.generate_lua_spawn_script(
            PROJECT_ID, write_to_disk=True)
    finally:
        if switch_back and previous != PROJECT_ID:
            project_service.switch_project({"project_id": previous})
    return {"ok": bool(lua.get("ok")), "project_id": PROJECT_ID,
            "created": created, "placed": placed,
            "placed_count": len(placed),
            "lua_entity_count": lua.get("entity_count"),
            "lua_code": lua.get("lua_code", ""),
            "lua_warnings": lua.get("warnings", []),
            "snapshot": save.get("snapshot_created"),
            "restored_project": previous if switch_back else None}


def export_base(output_dir, spawn_lua_code: str,
                parsed: Optional[Dict[str, Any]] = None,
                external_ids: Optional[Iterable[str]] = None
                ) -> Dict[str, Any]:
    definition = validate_definition(parsed)
    config_refs = validate_against_config_index()
    graph = validate_quests_and_dialogs()
    smart = build_smart_terrain_design()
    collision = collision_check(external_ids or [])
    gate_errors = list(definition["errors"]) + list(config_refs["errors"])
    if not collision["ok"]:
        gate_errors.append(f"collision check failed: {collision}")
    if not graph.get("ok"):
        gate_errors.append(
            f"quest/dialog graph failed: {graph.get('issues')}")
    if not smart.get("ok"):
        gate_errors.append(f"smart-terrain design failed: {smart}")
    files = {}
    if not gate_errors:
        try:
            files = build_files(spawn_lua_code)
        except ValueError as exc:
            gate_errors.append(str(exc))
    target = validate_write_target(
        output_dir, purpose="promzone merc base export output_dir")
    written, reference = [], None
    if not gate_errors:
        for rel, text in sorted(files.items()):
            dest = safe_join(target, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dest, text.encode("cp1251", "replace"))
            written.append(rel)
        import export_bundle
        reference = export_bundle.reference_validation(
            target / "gamedata", level=LEVEL)
        gate_errors.extend(e["message_en"] for e in reference["errors"])
    warnings = list(definition["warnings"]) + list(config_refs["warnings"])
    if reference:
        warnings.extend(w["message_en"] for w in reference["warnings"])
    return {"ok": not gate_errors, "output_dir": str(target),
            "written_files": written, "gate_errors": gate_errors,
            "warnings": warnings, "definition": definition,
            "collision": collision,
            "graph_validation": {k: graph.get(k) for k in
                                 ("ok", "node_count", "edge_count",
                                  "error_count", "warn_count")},
            "smart_design": {"ok": smart.get("ok"),
                             "jobs": len(smart.get("jobs", [])),
                             "chains": len(smart.get("waypoint_chains", [])),
                             "center_gvid": smart.get("center_gvid")},
            "reference_gate": (reference or {}).get("typechecker"),
            "config_references": {
                k: config_refs.get(k) for k in
                ("ok", "reference_count", "resolved_own",
                 "resolved_external", "unresolved", "own_counts",
                 "external_complete_kinds")}}


def write_mo2_zip(export_dir, zip_path, version: str = "0.1.0"):
    import promzone_base_service as station
    return station.write_mo2_zip(
        export_dir, zip_path, version=version,
        comments="Promzone mercenary gas station base (prom_12) + "
                 "living ecosystem built with Anomaly Studio; "
                 "see docs/promzone-merc-base.md")