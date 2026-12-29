"""M3.2 §5.2 regression: multi-edit numeric tools live in a collapsed Inspector section.

The World tab's placed-objects multi-edit tools (delta move/rotate, align,
distribute, array) must be in a collapsed ``<details>`` section inside the
Inspector so the default-open Inspector stays uncluttered
(``docs/EDITOR_UX_GUIDELINES.md`` §5.2 table, row "Multi placed").
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLACEMENT = (ROOT / "frontend" / "modules" / "placement_bar.js").read_text(
    encoding="utf-8"
)


class TestM32CollapsedMultiEdit(unittest.TestCase):
    def test_multi_edit_section_is_collapsed_details(self):
        # The multi-edit numeric tools must be wrapped in a details element.
        self.assertIn('id="placedMultiEdit"', PLACEMENT)
        self.assertIn("Multi-edit (collapsed)", PLACEMENT)
        # Collapsed by default: no `open` attribute on the details element.
        import re

        m = re.search(r'<details[^>]*id="placedMultiEdit"[^>]*>', PLACEMENT)
        self.assertIsNotNone(m)
        self.assertNotIn("open", m.group(0))
        self.assertIn("inpPlacedMoveDx", PLACEMENT)
        self.assertIn("inpPlacedArrayCount",
                      (ROOT / "frontend" / "modules" / "placement_group_ops.js"
                       ).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
