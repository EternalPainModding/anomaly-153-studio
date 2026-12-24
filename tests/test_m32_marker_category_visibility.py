#!/usr/bin/env python3
"""M3.2 regression: entity-category visibility toggles for 3D markers/meshes.

The World tab must allow showing/hiding 3D spawn markers per entity category
(NPCs, Mutants, Items, Smart Terrains, Anomaly Zones, Logic/Restrictors,
Transitions, Props & Objects, Other) so the viewport stays uncluttered
(``docs/EDITOR_UX_GUIDELINES.md`` §4.1 view layer).  The category visibility
state and toggle/getter helpers live in
``frontend/modules/map_viewport_spawn_categories.js`` (wired from
``map_viewport.js``).  The toggle checkboxes live in ``frontend/index.html``.
map_viewport.js is not headless-Node loadable (top-level THREE/DOM), so this
test pins the real modular wiring in source; runtime behavior is verified by
studio-browser-check.
"""
from __future__ import annotations

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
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


if __name__ == "__main__":
    unittest.main()
