#!/usr/bin/env python3
"""M3.2 regression: entity-category visibility toggles for 3D markers/meshes.

The World tab must allow showing/hiding 3D spawn markers per entity category
(NPCs, Mutants, Items, Smart Terrains, Anomaly Zones, Logic/Restrictors,
Transitions, Props & Objects, Other) so the viewport stays uncluttered
(``docs/EDITOR_UX_GUIDELINES.md`` §4.1 view layer).  The category visibility
state and toggle/getter helpers live in
``frontend/modules/map_viewport_spawn_categories.js`` (wired from
``map_viewport.js``).  The toggle checkboxes live in ``frontend/index.html``.

The module is headless-Node loadable, so its logic is executed for real by
``tests/m23_map_viewport_spawn_categories_node_test.js``; this file runs that
suite (classification, toggle/getter, unknown keys, copy semantics, chip
refresh, menu show/hide, and window globals).  A separate Node suite,
``tests/m23_marker_category_wiring_node_test.js``, loads the real
``frontend/modules/map_viewport.js`` shell and asserts the Marker Categories
window hooks are actually installed and drive the marker rebuild (the
extraction must not leave index.html's onclick/onchange handlers as no-ops).
The ``TestM32MarkerCategoryVisibility`` tests below pin the structural wiring
that needs a browser: the module exports/UI presence and the render gating in
``map_viewport_render.js``.  Runtime behaviour of ``map_viewport.js`` itself is
verified by the two Node suites plus studio-browser-check.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE_TEST = ROOT / "tests" / "m23_map_viewport_spawn_categories_node_test.js"
CATEGORIES = (
    ROOT / "frontend" / "modules" / "map_viewport_spawn_categories.js"
).read_text(encoding="utf-8")
STATE = (ROOT / "frontend" / "modules" / "map_viewport_state.js").read_text(
    encoding="utf-8"
)
MAP_VIEWPORT = (ROOT / "frontend" / "modules" / "map_viewport.js").read_text(
    encoding="utf-8"
)
INDEX = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


class TestM32MarkerCategoryVisibility(unittest.TestCase):
    def test_marker_category_visibility_state_present(self):
        # All entity-category visibility keys are registered and default visible.
        self.assertIn("export const MARKER_CATEGORY_KEYS = [", CATEGORIES)
        self.assertIn("const markerCategoryVisibility = Object.fromEntries(", CATEGORIES)
        self.assertIn("MARKER_CATEGORY_KEYS.map((key) => [key, true])", CATEGORIES)
        for key in [
            "transitions", "smart", "anomalies", "logic", "npcs", "mutants",
            "items", "props", "other",
        ]:
            self.assertIn(f"'{key}'", CATEGORIES)

    def test_marker_category_pure_helpers_present(self):
        self.assertIn("export function markerCategoryKey(sp)", CATEGORIES)
        self.assertIn("export function isMarkerCategoryVisible(sp)", CATEGORIES)
        self.assertIn("markerCategoryVisibility[markerCategoryKey(sp)]", CATEGORIES)

    def test_toggle_and_getter_exposed_on_window(self):
        self.assertIn("window.toggleMarkerCategory = function (key)", CATEGORIES)
        self.assertIn("window.getMarkerCategoryVisibility = getMarkerCategoryVisibility", CATEGORIES)
        self.assertIn("window.refreshMarkerCategoryChips = refreshMarkerCategoryChips", CATEGORIES)
        # installMarkerCategoryGlobals() is defined in the categories module
        # (wired live from map_viewport_state.js), not inline in the shell.
        self.assertIn("export function installMarkerCategoryGlobals", CATEGORIES)

    def test_visibility_wired_into_marker_rendering(self):
        # Both marker creation sites AND the highlight pass must respect the
        # entity-category visibility gate (map_viewport_render.js).
        render = (ROOT / "frontend" / "modules" / "map_viewport_render.js").read_text(
            encoding="utf-8")
        self.assertIn("&& isMarkerCategoryVisible(sp)", render)
        self.assertEqual(
            render.count("&& isMarkerCategoryVisible(sp)"),
            2,
            "visibility gate must apply in rebuildSpawnMarkers and updateSpawnMarkerHighlight",
        )

    def test_marker_category_ui_present_in_index(self):
        self.assertIn('id="markerCategory"', INDEX)
        self.assertIn("Marker Categories", INDEX)
        # One checkbox per entity category, wired to toggleMarkerCategory.
        for key in [
            "transitions", "smart", "anomalies", "logic", "npcs", "mutants",
            "items", "props", "other",
        ]:
            self.assertIn(f'id="chkMarker-{key}"', INDEX)
            self.assertIn(f"toggleMarkerCategory?.('{key}')", INDEX)

    def test_toggle_flips_category_state(self):
        # toggleMarkerCategory toggles the keyed entry and rebuilds markers.
        self.assertIn(
            "markerCategoryVisibility[key] = !markerCategoryVisibility[key]",
            CATEGORIES)
        insp = (ROOT / "frontend" / "modules" / "map_viewport_inspector.js"
                ).read_text(encoding="utf-8")
        self.assertIn("rebuildSpawnMarkers();", insp)
        # Menu toggle shows/hides the category panel.
        self.assertIn("window.toggleMarkerCategoryMenu = toggleMarkerCategoryMenu", CATEGORIES)


class TestMarkerCategoryNodeExecution(unittest.TestCase):
    def test_node_logic_suite_executes_real_module(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("all checks passed", proc.stdout)
        # Assert the new checks actually ran, so reverting the Node suite to
        # its old four checks fails this test instead of passing silently.
        for name in (
            "spawnCategory classifies every entity group",
            "toggleMarkerCategory ignores unknown keys",
            "getMarkerCategoryVisibility returns a copy",
            "refreshMarkerCategoryChips mirrors the visibility state",
            "toggleMarkerCategoryMenu toggles the panel and refreshes on hide",
            "installMarkerCategoryGlobals exposes and wires the toggle",
        ):
            self.assertIn("ok " + name, proc.stdout, name)


class TestMarkerCategoryWiringNodeExecution(unittest.TestCase):
    def test_wiring_suite_loads_real_map_viewport_shell(self):
        node_test = ROOT / "tests" / "m23_marker_category_wiring_node_test.js"
        self.assertTrue(node_test.is_file(), node_test.name)
        proc = subprocess.run(
            ["node", str(node_test)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("MARKER_CATEGORY_WIRING_NODE_TESTS_PASS", proc.stdout)
        # Assert the key wiring checks ran, so reverting the test to a
        # trivial pass fails instead of silently skipping coverage.
        for name in (
            "ok hooks installed by map_viewport.js",
            "ok toggle rebuilds markers and hides category",
            "ok menu show/hide refreshes chips on hide",
            "ok refreshMarkerCategoryChips mirrors state",
        ):
            self.assertIn(name, proc.stdout, name)


if __name__ == "__main__":
    unittest.main()
