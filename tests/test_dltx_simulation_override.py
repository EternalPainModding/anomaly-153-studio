"""DLTX override-prefix regression tests (playtest crash 2026-12-21).

The engine aborted with: Duplicate section 'prom_9' wasn't marked
as override in simulation.ltx.  Rule: a mod_simulation_*.ltx
section that already exists in the merged simulation.ltx (base
game + New Levels' mod_simulation_newlevels.ltx) must use the
![section] override form; a genuinely new section must stay
plain.  Same for simulation_objects_props, where New Levels
already defines prom_1..prom_15.

Base section lists below were taken from New Levels 0.53
(gamedata/configs/misc/mod_simulation_newlevels.ltx and
mod_simulation_objects_props_newlevels.ltx); no game files are
needed to run this test.
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import promzone_base_service as station  # noqa: E402
import promzone_merc_service as merc  # noqa: E402

# Sections present in simulation.ltx after New Levels merges.
BASE_SIMULATION_SECTIONS = {
    "prom_9", "grim_2",
    "posug_1", "posug_2", "posug_10", "posug_13", "posug_14",
    "posug_16", "posug_17", "posug_22", "posug_23", "posug_28",
    "posug_32", "posug_35", "posug_36", "posug_37",
    "collaider_1", "collaider_2", "collaider_3", "collaider_5",
    "collaider_6",
}
# Sections present in simulation_objects_props.ltx (New Levels).
BASE_PROPS_SECTIONS = {f"prom_{i}" for i in range(1, 16)}

SECTION_RE = re.compile(r"^(!?)\[([^\]:]+)\]", re.MULTILINE)


def sections(text):
    return [(bool(bang), name) for bang, name in SECTION_RE.findall(text)]


class DltxSimulationOverrideTests(unittest.TestCase):
    def assert_prefix_rule(self, text, base_sections):
        found = sections(text)
        self.assertTrue(found, "no sections rendered")
        for is_override, name in found:
            if name in base_sections:
                self.assertTrue(
                    is_override,
                    f"[{name}] already exists in base config; "
                    f"DLTX requires ![{name}] (duplicate-section "
                    "engine crash otherwise)")
            else:
                self.assertFalse(
                    is_override,
                    f"![{name}] overrides a section that does not "
                    "exist in the base config; new sections must "
                    f"be plain [{name}]")

    def test_station_simulation_patch_overrides_prom_9(self):
        text = station._render_simulation_patch()
        self.assertIn("![prom_9]", text)
        self.assert_prefix_rule(text, BASE_SIMULATION_SECTIONS)

    def test_merc_simulation_patch_prefixes(self):
        # prom_11..prom_14 are new in simulation.ltx -> plain.
        text = merc._render_simulation_patch()
        self.assert_prefix_rule(text, BASE_SIMULATION_SECTIONS)
        self.assertEqual(
            {name for _, name in sections(text)},
            {"prom_11", "prom_12", "prom_13", "prom_14"})

    def test_merc_props_patch_overrides_existing_props(self):
        # prom_11..prom_14 DO exist in simulation_objects_props.
        text = merc._render_props_patch()
        self.assert_prefix_rule(text, BASE_PROPS_SECTIONS)
        self.assertTrue(all(bang for bang, _ in sections(text)))

    def test_merc_existing_sections_constant_matches_base(self):
        self.assertEqual(set(merc.EXISTING_SIMULATION_SECTIONS),
                         BASE_SIMULATION_SECTIONS)


if __name__ == "__main__":
    unittest.main()
