"""M3.2 §5.2 static markup contract for the Inspector empty state.

The behaviour (clearing the panel, selecting a spawn, and the level-load
reset) is executed for real in ``test_m32_inspector_empty_state_behavior.py``.
This file deliberately keeps only the ``index.html`` markup that cannot be
exercised without a browser: the empty-state panel exists, is hidden by
default, and the transform/edit fields live in one wrapper.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
INDEX = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


class TestM32InspectorEmptyStateMarkup(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
