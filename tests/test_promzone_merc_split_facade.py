#!/usr/bin/env python3
"""R1 refactor guard: promzone_merc_service is a thin, delegating facade.

The 1144-line monolith was split into focused data/validation/rendering/
build/config-gate/apply-export modules.  This test locks the public surface
(historical names importable from the facade), proves the facade owns no
implementation, and proves facade outputs equal their owning modules.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import promzone_merc_apply_export as apply_export  # noqa: E402
import promzone_merc_build as build  # noqa: E402
import promzone_merc_config_gate as config_gate  # noqa: E402
import promzone_merc_data as data  # noqa: E402
import promzone_merc_rendering as rendering  # noqa: E402
import promzone_merc_service as merc  # noqa: E402
import promzone_merc_validation as validation  # noqa: E402

SPAWN_LUA = ("function alife_create(entity_id, ...) "
             "local x = alife_create(e_entity, ...) return x end")


def _parsed():
    return {
        "entities": [
            dict(section="smart_terrain", name=data.SMART_TERRAIN,
                 position=list(data.BASE_CENTER), level=data.LEVEL,
                 game_vertex_id=5441, story_id=1),
        ],
        "patrols": [],
        "graph": {"vertices": [
            dict(level=data.LEVEL, game_vertex_id=g)
            for g in range(5441, 5447)]},
    }


class TestPromzoneMercSplitFacade(unittest.TestCase):
    def test_historical_names_are_owned_by_focused_modules(self):
        pairs = [
            (merc.PLACEMENTS, data.PLACEMENTS),
            (merc.NPC_SECTIONS, data.NPC_SECTIONS),
            (merc.QUESTS, data.QUESTS),
            (merc.DIALOGS, data.DIALOGS),
            (merc.EXTRA_STRINGS, data.EXTRA_STRINGS),
            (merc.ECOSYSTEM_SIMULATION, data.ECOSYSTEM_SIMULATION),
            (merc.ECOSYSTEM_PROPS, data.ECOSYSTEM_PROPS),
            (merc.EXISTING_SIMULATION_SECTIONS,
             data.EXISTING_SIMULATION_SECTIONS),
            (merc.WAYPOINT_CHAINS, data.WAYPOINT_CHAINS),
            (merc.PATROL_ROUTE, data.PATROL_ROUTE),
            (merc._PROFILES, rendering._PROFILES),
            (merc._dist, validation._dist),
            (merc._finite_pos, validation._finite_pos),
            (merc._site_index, validation._site_index),
            (merc.all_own_ids, validation.all_own_ids),
            (merc.collision_check, validation.collision_check),
            (merc.analyse_site, validation.analyse_site),
            (merc.validate_definition, validation.validate_definition),
            (merc.quest_dialog_graph, validation.quest_dialog_graph),
            (merc.validate_quests_and_dialogs,
             validation.validate_quests_and_dialogs),
            (merc._render_task_ltx, rendering._render_task_ltx),
            (merc._quest_strings, rendering._quest_strings),
            (merc._render_string_table, rendering._render_string_table),
            (merc._render_npc_logic, rendering._render_npc_logic),
            (merc._render_mod_system_ltx, rendering._render_mod_system_ltx),
            (merc._render_character_desc, rendering._render_character_desc),
            (merc._render_npc_profile, rendering._render_npc_profile),
            (merc._render_simulation_patch, rendering._render_simulation_patch),
            (merc._render_props_patch, rendering._render_props_patch),
            (merc.build_dialog_bundles, build.build_dialog_bundles),
            (merc.build_smart_terrain_design,
             build.build_smart_terrain_design),
            (merc._dialogs_and_strings, build._dialogs_and_strings),
            (merc.build_files, build.build_files),
            (merc._own_config_texts, build._own_config_texts),
            (merc.validate_against_config_index,
             config_gate.validate_against_config_index),
            (merc.apply_to_studio_project, apply_export.apply_to_studio_project),
            (merc.export_base, apply_export.export_base),
            (merc.write_mo2_zip, apply_export.write_mo2_zip),
        ]
        for got, expected in pairs:
            self.assertIs(got, expected)

    def test_facade_is_a_pure_re_export_shell(self):
        src = (BACKEND / "promzone_merc_service.py").read_text(
            encoding="utf-8")
        self.assertIsNone(
            re.search(r"^def ", src, re.M),
            "facade must not define functions")
        self.assertLess(len(src.splitlines()), 250)
        for marker in ("def build_files(", "def _render_task_ltx(",
                       "QUESTS: List[Dict", "PLACEMENTS: List[Dict",
                       "def collision_check(", "def analyse_site("):
            self.assertNotIn(marker, src)
        impl = (BACKEND / "promzone_merc_apply_export.py").read_text(
            encoding="utf-8")
        for entry in ("def apply_to_studio_project(", "def export_base(",
                      "def write_mo2_zip("):
            self.assertIn(entry, impl)

    def test_facade_outputs_match_owning_modules(self):
        self.assertEqual(merc.build_files(SPAWN_LUA), build.build_files(SPAWN_LUA))
        self.assertEqual(merc._own_config_texts(), build._own_config_texts())
        self.assertEqual(merc.validate_definition(),
                         validation.validate_definition())
        self.assertEqual(merc.validate_against_config_index(),
                         config_gate.validate_against_config_index())
        self.assertEqual(merc.validate_quests_and_dialogs(),
                         validation.validate_quests_and_dialogs())
        self.assertEqual(merc.analyse_site(_parsed()),
                         validation.analyse_site(_parsed()))
        self.assertEqual(merc.collision_check(["prom_9"]),
                         validation.collision_check(["prom_9"]))
        self.assertEqual(merc.build_dialog_bundles(),
                         build.build_dialog_bundles())
        self.assertEqual(merc.build_smart_terrain_design(),
                         build.build_smart_terrain_design())


if __name__ == "__main__":
    unittest.main()