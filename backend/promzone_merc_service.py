#!/usr/bin/env python3
"""Promzone mercenary base + living ecosystem (Garbage-density).

Site: ``prom_12`` "Promzone. Gas station" (-17.5,-28.7,-334.5),
~380 m south of the Yuzhniy station base (prom_9).  Collision check
against New Levels 0.53 (verified in its loose configs + parsed
all.spawn, 2026-12-20):

* Redemption storyline uses prom_1/5/6/7/8/10/15 in promzona --
  prom_12 is never referenced by its tasks/dialogs/scripts.
* prom_12 is a ``default_base`` smart terrain (max_population 1, no
  respawn entry, no simulation squad in mod_simulation_newlevels),
  with existing guard/walker/surge patrols and a surge hide -- the
  same complement pattern as the station base at prom_9.
* Nearest anomaly/radiation hazard is ~95 m away; level changer to
  Trucks Cemetery is ~59 m south (guards watch the north/west, the
  changer approach stays clear).
* Every new id lives in the ``prom_merc_*`` namespace; registration
  is additive DLTX (``mod_system_prom_merc.ltx``,
  ``mod_simulation_prom_merc.ltx``,
  ``mod_simulation_objects_props_prom_merc.ltx``) plus own
  ``tm_prom_merc.ltx`` / dialog / profile / string files.  No New
  Levels or station-base file is overwritten; quest/dialog/info ids
  do not intersect ``redemption_*`` or ``prom_station_*``
  (``collision_check`` proves it against supplied id sets).

Ecosystem (Nils: alive like Garbage / Wild Territory, normal-PC
density, not APU-optimised, not absurd): station base (prom_9,
loners+Freedom) <-> wagon camp (prom_11, bandit vs loner conflict
point like the Garbage hangar) <-> gas station (prom_12, mercs),
radar camp/station (prom_13/14, loner/bandit pressure), mutant
lairs (prom_1..8/10/13/15 respawns already in New Levels) and
anomaly fields stay as the mutant/artefact layer.  Simulation
squads roam between smart terrains via the simulation props
(killer/stalker/bandit availability); the merc patrol route crosses
the wagon camp and map centre toward the station outskirts, where
it can meet the station patrol.  Respawn comes from simulation
squads (merc/bandit/loner), story NPCs do not respawn -- neither
base can be permanently wiped by simulation alone.

Honest limits: not run in-engine; DLTX merge semantics, beh routes
over ~300 m, faction relations (killer vs stalker) and balancing
are pattern-based and unverified until Nils' playtest.  No
all.spawn writing; no new smart-terrain entity.

Thin, backward-compatible facade for the Promzone mercenary base build.

The implementation lives in cohesive modules so no single file owns the
whole generator:

  promzone_merc_data.py           constants, placements, quests, dialogs,
                                 ecosystem tables and profiles
  promzone_merc_validation.py     id/namespace collision, spawn normalization,
                                 site analysis and the definition gate
  promzone_merc_rendering.py      DLTX/XML/string-table renderers
  promzone_merc_build.py          dialog bundles, smart-terrain design and
                                 the full generated-file map
  promzone_merc_config_gate.py    external config-reference validation

All historical names remain importable from this facade so the build tool,
tests and callers keep working.  The public entry points (:func:`apply_to_studio_project`,
:func:`export_base`, :func:`write_mo2_zip`) delegate live to their owning modules.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from promzone_merc_build import (  # noqa: E402
    build_dialog_bundles,
    build_files,
    build_smart_terrain_design,
    _dialogs_and_strings,
    _own_config_texts,
)
from promzone_merc_config_gate import validate_against_config_index  # noqa: E402
from promzone_merc_apply_export import (  # noqa: E402
    apply_to_studio_project,
    export_base,
    write_mo2_zip,
)
from promzone_merc_data import (  # noqa: E402
    BASE_CENTER,
    BASE_RADIUS,
    DIALOGS,
    ECOSYSTEM_PROPS,
    ECOSYSTEM_SIMULATION,
    EXISTING_SIMULATION_SECTIONS,
    EXTRA_STRINGS,
    LEVEL,
    MIN_HAZARD_DISTANCE,
    NPC_SECTIONS,
    PATROL_ROUTE,
    PLACEMENTS,
    PROJECT_ID,
    QUESTS,
    REDEMPTION_SMARTS,
    SMART_TERRAIN,
    STATION_CENTER,
    WAYPOINT_CHAINS,
)
from promzone_merc_rendering import (  # noqa: E402
    _PROFILES,
    _render_character_desc,
    _render_mod_system_ltx,
    _render_npc_logic,
    _render_npc_profile,
    _render_props_patch,
    _render_simulation_patch,
    _render_string_table,
    _render_task_ltx,
    _quest_strings,
)
from promzone_merc_validation import (  # noqa: E402
    _dist,
    _finite_pos,
    _site_index,
    all_own_ids,
    analyse_site,
    collision_check,
    quest_dialog_graph,
    validate_definition,
    validate_quests_and_dialogs,
)

__all__ = [
    "BASE_CENTER",
    "BASE_RADIUS",
    "DIALOGS",
    "ECOSYSTEM_PROPS",
    "ECOSYSTEM_SIMULATION",
    "EXISTING_SIMULATION_SECTIONS",
    "EXTRA_STRINGS",
    "LEVEL",
    "MIN_HAZARD_DISTANCE",
    "NPC_SECTIONS",
    "PATROL_ROUTE",
    "PLACEMENTS",
    "PROJECT_ID",
    "QUESTS",
    "REDEMPTION_SMARTS",
    "SMART_TERRAIN",
    "STATION_CENTER",
    "WAYPOINT_CHAINS",
    "_PROFILES",
    "_dialogs_and_strings",
    "_dist",
    "_finite_pos",
    "_own_config_texts",
    "_render_character_desc",
    "_render_mod_system_ltx",
    "_render_npc_logic",
    "_render_npc_profile",
    "_render_props_patch",
    "_render_simulation_patch",
    "_render_string_table",
    "_render_task_ltx",
    "_site_index",
    "_quest_strings",
    "all_own_ids",
    "analyse_site",
    "build_dialog_bundles",
    "build_files",
    "build_smart_terrain_design",
    "collision_check",
    "export_base",
    "apply_to_studio_project",
    "quest_dialog_graph",
    "validate_against_config_index",
    "validate_definition",
    "validate_quests_and_dialogs",
    "write_mo2_zip",
]
