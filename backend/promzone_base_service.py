#!/usr/bin/env python3
"""Promzone Yuzhniy station base -- thin, backward-compatible facade.

The implementation lives in cohesive modules so no single file owns the
whole Paket C showcase:

  promzone_base_data.py          static definitions (placements, NPCs,
                                 quests, dialogs, strings, zip denylist)
  promzone_base_render.py        LTX/XML renderers + dialog bundles
  promzone_base_validation.py    site analysis, definition and graph checks
  promzone_base_build.py         export-tree assembly + reference checks
  promzone_base_export.py        studio project application + gated export

All historical names remain importable from ``promzone_base_service`` so
production routes and existing tests keep working without dead sidecar
copies.  Public functions delegate to their owning module at call time,
so patching the facade or the owner is unambiguous.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import promzone_base_build as _build  # noqa: E402
import promzone_base_export as _export  # noqa: E402
import promzone_base_render as _render  # noqa: E402
import promzone_base_validation as _validation  # noqa: E402
# Historical private render helpers stay importable from the facade (the
# pre-refactor module owned them); the public API still delegates to the
# owning modules so patch targets remain unambiguous.
from promzone_base_render import (  # noqa: E402,F401
    _quest_strings,
    _render_character_desc,
    _render_mod_system_ltx,
    _render_npc_logic,
    _render_npc_profile,
    _render_string_table,
    _render_task_ltx,
)
from promzone_base_data import (  # noqa: E402
    DIALOGS,
    EXTRA_STRINGS,
    LEVEL,
    MIN_HAZARD_DISTANCE,
    MO2_ZIP_FORBIDDEN_SUFFIXES,
    NPC_SECTIONS,
    PLACEMENTS,
    PROJECT_ID,
    QUESTS,
    SMART_TERRAIN,
    STATION_CENTER,
    STATION_RADIUS,
    WAYPOINT_CHAINS,
)
# Historical helper aliases: callers/tests that imported these from the
# monolithic service module must keep working after the split.
from atomic_io import atomic_write_bytes  # noqa: E402,F401
from path_security import (  # noqa: E402,F401
    escape_xml_attr,
    escape_xml_text,
    safe_join,
    validate_write_target,
)


def analyse_station(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Summarise the prom_9 station area from a parse_all_spawn result."""
    return _validation.analyse_station(parsed)


def validate_definition(
        parsed: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Validate the base definition and, optionally, against parsed data."""
    return _validation.validate_definition(parsed)


def validate_quests_and_dialogs() -> Dict[str, Any]:
    """Validate the quest/dialog infoportion graph for softlocks."""
    return _validation.validate_quests_and_dialogs()


def quest_dialog_graph() -> Dict[str, Any]:
    """Return the node/edge graph used by the softlock validator."""
    return _validation.quest_dialog_graph()


def build_dialog_bundles() -> Dict[str, Any]:
    """Run the studio dialog-bundle API for trader + mechanic."""
    return _render.build_dialog_bundles()


def build_smart_terrain_design() -> Dict[str, Any]:
    """Run the smart-terrain generator over the base waypoint chains."""
    return _build.build_smart_terrain_design()


def build_files(spawn_lua_code: str) -> Dict[str, str]:
    """Assemble the export gamedata tree (relpath -> text)."""
    return _build.build_files(spawn_lua_code)


def _own_config_texts() -> Dict[str, str]:
    """Rendered base files as configs-relative texts for indexing."""
    return _build._own_config_texts()


def validate_against_config_index(
        external_known: Optional[Dict[str, Any]] = None,
        external_complete_kinds: Optional[Any] = None
        ) -> Dict[str, Any]:
    """Check every base reference against own files + mounted data."""
    return _build.validate_against_config_index(
        external_known, external_complete_kinds)


def apply_to_studio_project(switch_back: bool = True) -> Dict[str, Any]:
    """Create/refresh the prom_station_base project via studio APIs."""
    return _export.apply_to_studio_project(switch_back)


def export_base(output_dir: str | Path, spawn_lua_code: str,
                parsed: Optional[Dict[str, Any]] = None
                ) -> Dict[str, Any]:
    """Write the validated export tree outside the repo (gated)."""
    return _export.export_base(output_dir, spawn_lua_code, parsed)


def write_mo2_zip(export_dir: str | Path, zip_path: str | Path,
                  version: str = "0.1.0",
                  comments: str = "Promzone Yuzhniy station base "
                  "(prom_9) built with Anomaly Studio; see "
                  "docs/promzone-base.md") -> Dict[str, Any]:
    """Package a gated export tree as an MO2-installable zip."""
    return _export.write_mo2_zip(
        export_dir, zip_path, version=version, comments=comments)


def _render_simulation_patch() -> str:
    """Render the smart-terrain simulation DLTX override."""
    return _render._render_simulation_patch()


def _dist(a, b) -> float:
    """Euclidean distance between two 3-vectors."""
    return _validation._dist(a, b)


def _finite_pos(value) -> bool:
    """True if *value* is a 3-vector of finite real numbers."""
    return _validation._finite_pos(value)


def _site_index(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise a parse_all_spawn-style dict for analysis/validation."""
    return _validation._site_index(parsed)


__all__ = [
    "DIALOGS",
    "EXTRA_STRINGS",
    "LEVEL",
    "MIN_HAZARD_DISTANCE",
    "MO2_ZIP_FORBIDDEN_SUFFIXES",
    "NPC_SECTIONS",
    "PLACEMENTS",
    "PROJECT_ID",
    "QUESTS",
    "SMART_TERRAIN",
    "STATION_CENTER",
    "STATION_RADIUS",
    "WAYPOINT_CHAINS",
    "analyse_station",
    "apply_to_studio_project",
    "build_dialog_bundles",
    "build_files",
    "build_smart_terrain_design",
    "export_base",
    "quest_dialog_graph",
    "validate_against_config_index",
    "validate_definition",
    "validate_quests_and_dialogs",
    "write_mo2_zip",
]