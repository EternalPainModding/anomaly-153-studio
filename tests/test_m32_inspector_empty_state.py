"""M3.2 §5.2 regression: Inspector empty state when nothing is selected.

Per ``docs/EDITOR_UX_GUIDELINES.md`` §5.2 table, row "Nothing selected":
the World-tab Inspector must show a "No selection" title with a one-sentence
body and hide the transform/edit fields until an object is selected.
``map_viewport.js`` is not headless-Node loadable (top-level THREE/DOM), so
this test pins the real modular wiring in source (HTML structure in
``index.html`` + show/hide wiring in ``map_viewport.js``).
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
INDEX = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
MAP = (ROOT / "frontend" / "modules" / "map_viewport.js").read_text(encoding="utf-8")


class TestM32InspectorEmptyState(unittest.TestCase):
    def test_inspector_empty_state_html_present(self):
        # The empty-state panel must exist with a "No selection" title and a
        # one-sentence body, hidden by default.
        self.assertIn('id="inspectorEmptyState"', INDEX)
        self.assertIn("No selection", INDEX)
        self.assertIn(
            "Click an object in the 3D viewport to inspect its identity, "
            "transform, and AI node ids.",
            INDEX,
        )
        m = re.search(r'<div[^>]*id="inspectorEmptyState"[^>]*>', INDEX)
        self.assertIsNotNone(m)
        self.assertIn("display:none", m.group(0))

    def test_inspector_edit_fields_wrapped_for_hide_show(self):
        # The transform/edit fields must live in a single wrapper so they can
        # be shown/hidden as a unit.
        self.assertIn('id="inspectorEditFields"', INDEX)
        self.assertIn('id="inspName"', INDEX)
        self.assertIn('id="inspPosX"', INDEX)
        self.assertIn('id="inspRotX"', INDEX)
        self.assertIn('id="btnDeleteSpawn"', INDEX)

    def test_clear_selector_hides_fields_shows_empty_state(self):
        # clearInspector() must hide the edit fields and reveal the empty state.
        self.assertIn("editFields.style.display = 'none'", MAP)
        self.assertIn("emptyState.style.display = ''", MAP)
        self.assertIn("btnDel.disabled = true", MAP)

    def test_select_spawn_shows_fields_hides_empty_state(self):
        # selectSpawn() must show the edit fields and hide the empty state.
        self.assertIn("editFields.style.display = ''", MAP)
        self.assertIn("emptyState.style.display = 'none'", MAP)

    def test_level_load_resets_selection_inspector_and_store(self):
        # Switching levels must reset selectedSpawnIndex, clear the Inspector,
        # and clear the shared studioStore selection so no stale spawn from the
        # previous level leaks onto the newly loaded level (P1 review fix).
        self.assertIn("selectedSpawnIndex = -1;", MAP)
        self.assertIn("clearInspector();", MAP)
        self.assertIn("window.studioStore?.clearSelection();", MAP)
        # The level-load finalization must NOT auto-select spawn 0.
        self.assertNotIn("selectSpawn(0", MAP)


if __name__ == "__main__":
    unittest.main()
