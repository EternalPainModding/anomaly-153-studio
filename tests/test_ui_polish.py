"""Quest toolbar grouping + UI polish (2026-12-20).

Static checks: the redesign layer groups the quest toolbar like the
3D toolbar (Nodes/Check/Layout/History/Export + More overflow),
moves existing nodes only, and styles it in the zone palette.
Behaviour is verified by Playwright runs documented in docs/AUDIT.md.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = (ROOT / "frontend" / "studio_redesign.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend" / "studio_redesign.css").read_text(encoding="utf-8")


class QuestToolbarGroupingTest(unittest.TestCase):
    def test_groups_exist(self):
        for label in ("'Nodes'", "'Check'", "'Layout'", "'History'",
                      "'Export'", "'More'"):
            self.assertIn(label, JS)

    def test_known_controls_moved_not_cloned(self):
        for btn in ("btnAddQuestNode", "btnAddConditionNode",
                    "btnAddActionNode", "qValidationBadge",
                    "btnRunXrayTypecheck", "btnAutoLayoutGraph",
                    "btnSnapAllNodesToGrid", "btnGraphUndo",
                    "btnGraphRedo", "btnExportSingleQuestMo2Zip",
                    "btnExportModZip", "btnOpenQuestLogicGuide",
                    "btnOpenItemCloner", "chkQuestAutoStart",
                    "btnResetGraph"):
            self.assertIn(btn, JS)
        self.assertNotIn("cloneNode", JS)

    def test_overflow_menu_accessible(self):
        self.assertIn("rd-overflow-menu", JS)
        self.assertIn("Escape", JS)
        self.assertIn("aria-haspopup", JS)

    def test_palette_roles(self):
        self.assertIn(".rd-q-status", CSS)
        self.assertIn("var(--rd-petrol-soft)", CSS)
        self.assertIn("#btnExportSingleQuestMo2Zip", CSS)
        self.assertIn("background:var(--rd-accent)", CSS)
        self.assertIn(".rd-overflow-menu", CSS)


if __name__ == "__main__":
    unittest.main()
