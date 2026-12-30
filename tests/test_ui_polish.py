"""Quest toolbar grouping + UI polish (2026-12-20).

Two layers:
  * source/style contract (this file, static): the redesign source defines the
    five quest groups (Nodes/Check/Layout/History/Export) and the More overflow
    menu, moves the real controls (never clones them), and styles them with the
    zone-palette roles in studio_redesign.css;
  * executed behaviour (tests/r1_ui_polish_node_test.js, Node): the real
    frontend/studio_redesign.js is loaded under a DOM and driven — group
    membership, move-not-clone, overflow open/close/position, short labels
    keeping their original text, idempotent re-apply, and late-injected controls
    cleaning up the old clusters.

The executed layer is the behavioural proof.  On the pre-strengthening file the
four greps passed while three deliberate source mutations went undetected:
Undo moved into Layout, the overflow close-on-button handler disabled, and the
late-control cluster cleanup disabled.  The executed harness fails all three
(84/2, 85/1, 85/1) while the old static suite stayed 4/4 OK.

Static CSS tokens are inherently source assertions; every behavioural claim is
executed above.
"""
from __future__ import annotations

import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
NODE_TEST = ROOT / "tests" / "r1_ui_polish_node_test.js"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


JS = read("studio_redesign.js")
CSS = read("studio_redesign.css")


class TestQuestToolbarGroupingStatic(unittest.TestCase):
    def test_groups_exist(self):
        for label in ("'Nodes'", "'Check'", "'Layout'", "'History'",
                      "'Export'"):
            self.assertIn(label, JS)
        # The five groups are created by questGroup() with role/aria wiring.
        self.assertIn("questGroup(bar, 'nodes', 'Nodes')", JS)
        self.assertIn("questGroup(bar, 'check', 'Check')", JS)
        self.assertIn("questGroup(bar, 'layout', 'Layout')", JS)
        self.assertIn("questGroup(bar, 'history', 'History')", JS)
        self.assertIn("questGroup(bar, 'export', 'Export')", JS)

    def test_known_controls_moved_not_cloned(self):
        for btn in ("btnAddQuestNode", "btnAddConditionNode",
                    "btnAddActionNode", "qValidationBadge",
                    "btnRunXrayTypecheck", "btnAutoLayoutGraph",
                    "btnSnapAllNodesToGrid", "btnGraphUndo",
                    "btnGraphRedo", "btnExportSingleQuestMo2Zip",
                    "btnExportModZip", "btnOpenQuestLogicGuide",
                    "btnOpenItemCloner", "chkQuestAutoStart", "btnResetGraph"):
            self.assertIn(btn, JS)
        self.assertNotIn("cloneNode", JS)
        # Pin the actual move targets, not just the ids: a control left in the
        # old cluster or moved to the wrong group would otherwise pass a grep.
        self.assertIn("move(byId('btnGraphUndo'), groups.history)", JS)
        self.assertIn("move(byId('btnGraphRedo'), groups.history)", JS)
        self.assertIn("move(byId('btnExportSingleQuestMo2Zip'), groups.export)", JS)
        self.assertIn("move(byId('btnAddQuestNode'), groups.nodes)", JS)
        self.assertIn("move(byId('btnAutoLayoutGraph'), groups.layout)", JS)

    def test_overflow_menu_accessible(self):
        self.assertIn("rd-overflow-menu", JS)
        self.assertIn("Escape", JS)
        self.assertIn("aria-haspopup", JS)
        # Pin the close paths: button inside menu and outside document click.
        self.assertIn("if (ev.target.closest('button')) more.open = false;", JS)
        self.assertIn(
            "if (more.open && !more.contains(ev.target)) more.open = false;", JS)
        self.assertIn("if (ev.key === 'Escape' && more.open)", JS)
        # Pin the positioning math (bottom + 6, clamp to innerWidth - 248).
        self.assertIn("r.bottom + 6", JS)
        self.assertIn("window.innerWidth - 248", JS)

    def test_palette_roles(self):
        self.assertIn(".rd-q-status", CSS)
        self.assertIn("var(--rd-petrol-soft)", CSS)
        self.assertIn("#btnExportSingleQuestMo2Zip", CSS)
        self.assertIn("background:var(--rd-accent)", CSS)
        self.assertIn(".rd-overflow-menu", CSS)
        # The JS adds the class whose styling is asserted here.
        self.assertIn("rd-qgroup-export", JS)


class TestUiPolishExecuted(unittest.TestCase):
    def test_quest_toolbar_grouping_executes_under_node(self):
        # Executed behaviour: load the real studio_redesign.js under a DOM and
        # drive the auto-apply.  Fails if grouping/move/overflow/short-label /
        # re-apply / late-control logic breaks, which the greps above cannot.
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"executed UI-polish node suite failed:\n{proc.stdout}\n{proc.stderr}",
        )
        self.assertIn("R1_UI_POLISH_EXECUTED_PASS", proc.stdout)
        self.assertRegex(proc.stdout, r"\d+ passed, 0 failed")


if __name__ == "__main__":
    unittest.main()