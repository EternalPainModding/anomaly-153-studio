"""M3.2 §5.2 regression: multi-edit numeric tools live in a collapsed Inspector section.

The World tab's placed-objects multi-edit tools (delta move/rotate, align,
distribute, array, duplicate, delete) must be in a collapsed ``<details>``
section inside the Inspector so the default-open Inspector stays uncluttered
(``docs/EDITOR_UX_GUIDELINES.md`` §5.2 table, row "Multi placed").

Two layers:
  * markup contract (this file, static assertions on the real markup): the
    collapsed block exists, is collapsed by default, and every control it
    exposes lives inside it with unique ids;
  * command logic (tests/m32_collapsed_multi_edit_node_test.js, EXECUTED under
    Node): the real frontend/modules/placement_group_ops.js is loaded with a
    stub DOM and driven — payload construction, arity, validation, selection
    sync and honest backend refusals are asserted, not grepped.

A source line such as the rotate full-turn guard or the array integer guard
fails the executed layer; the old markup-only test passed it.
"""
import pathlib
import re
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLACEMENT = (ROOT / "frontend" / "modules" / "placement_bar.js").read_text(
    encoding="utf-8"
)
OPS = (ROOT / "frontend" / "modules" / "placement_group_ops.js").read_text(
    encoding="utf-8"
)
NODE_TEST = ROOT / "tests" / "m32_collapsed_multi_edit_node_test.js"

# Controls that are actually rendered inside the collapsed section.
EXPECTED_BUTTONS = [
    "btnMovePlacedGroup",
    "btnRotatePlacedGroup",
    "btnAlignPlacedGroup",
    "btnDistributePlacedGroup",
    "btnDuplicatePlacedGroup",
    "btnDeletePlacedGroup",
]
EXPECTED_INPUTS = ["inpPlacedMoveDx", "inpPlacedRotateDeg"]


def _details_block():
    m = re.search(
        r'<details[^>]*id="placedMultiEdit"[^>]*>(.*?)</details>',
        PLACEMENT,
        re.S,
    )
    assert m, "placedMultiEdit <details> block not found in placement_bar.js"
    return m.group(0), m.group(1)


class TestM32CollapsedMultiEditMarkup(unittest.TestCase):
    def test_multi_edit_section_is_collapsed_details_with_controls(self):
        open_tag, body = _details_block()
        self.assertIn('id="placedMultiEdit"', open_tag)
        # Collapsed by default: no open attribute on the details element.
        self.assertIsNone(
            re.search(r"<details[^>]*\bopen\b", open_tag),
            f"multi-edit section must start collapsed, got: {open_tag[:120]}",
        )
        self.assertIn("Multi-edit (collapsed)", open_tag)
        # Every control the section exposes lives inside the collapsed block.
        for bid in EXPECTED_BUTTONS:
            self.assertIn(f'id="{bid}"', body, f"missing button {bid}")
        for iid in EXPECTED_INPUTS:
            self.assertIn(f'id="{iid}"', body, f"missing input {iid}")
        self.assertIn('id="selPlacedAlignAxis"', body)
        self.assertIn('id="selPlacedAlignMode"', body)
        # Duplicate ids inside the section would make getElementById target
        # the wrong control; assert they are unique.
        ids = re.findall(r'id="([^"]+)"', body)
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        self.assertEqual(dupes, [], f"duplicate ids in multi-edit block: {dupes}")

    def test_array_count_is_actually_read_by_the_ops_module(self):
        # The array command must read the count input; a missing read would
        # silently default and refuse/accept the wrong count.
        self.assertIn('getElementById("inpPlacedArrayCount")', OPS)
        self.assertIn("group_array", OPS)


class TestM32CollapsedMultiEditExecuted(unittest.TestCase):
    def test_multi_edit_commands_execute_and_validate(self):
        # Executed behaviour: the real ops module under Node with a stub DOM.
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"executed multi-edit node suite failed:\n{proc.stdout}\n{proc.stderr}",
        )
        self.assertIn("12 passed, 0 failed", proc.stdout)
        self.assertIn("M32_COLLAPSED_MULTI_EDIT_EXECUTED_PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()