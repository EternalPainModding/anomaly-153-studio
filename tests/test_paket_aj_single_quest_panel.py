"""Paket AJ: single-quest export name/version/author editable."""
import pathlib
import unittest

from pro_tabs_sources import read_pro_tabs_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = read_pro_tabs_js()


class SingleQuestPanelTests(unittest.TestCase):
    def test_panel_opener_exists(self):
        MOD = (ROOT / "frontend" / "modules" / "mod_archive_panel.js").read_text(
            encoding="utf-8", errors="replace")
        # The panel opener definition now lives entirely in the extracted
        # module (single source of truth), not as an inline copy in the monolith.
        self.assertIn("window.openSingleQuestExportPanel = function", MOD)
        self.assertIn("Export Single Quest (.zip)", MOD)
        # The opener definition (and its call-time use) live in the
        # extracted module; studio_pro_tabs.js only delegates to it.
        self.assertIn("window.openSingleQuestExportPanel", MOD)

    def test_single_quest_uses_panel_not_hardcoded(self):
        EVT = (ROOT / "frontend" / "modules" / "quest_graph_events.js").read_text(
            encoding="utf-8", errors="replace")
        start = EVT.index("window.exportSingleQuestMo2Zip = async function")
        body = EVT[start:start + 6000]
        self.assertIn("openSingleQuestExportPanel", body)
        self.assertIn("buildPayload", body)
        # hardcoded values only remain as QA-automation defaults
        self.assertIn('qa_auto', body)

    def test_panel_payload_callback(self):
        module = (ROOT / "frontend" / "modules" / "mod_archive_panel.js").read_text(
            encoding="utf-8", errors="replace")
        # The panel's build/export callbacks now live in the extracted module.
        self.assertIn("panel._buildPayload", module)
        self.assertIn("panel._onExported", module)
        # The monolith keeps only thin delegates + call sites; the
        # opener name lives in the extracted module.
        self.assertIn("window.openSingleQuestExportPanel", module)
        self.assertIn("buildPayload", module)

    def test_backend_accepts_version_author(self):
        # Paket AK: import the top-level module like every other
        # suite (backend.quest_logic_service loads a second module
        # instance whose cache invalidator stole the registration)
        # and redirect all writes to a temp dir -- this test used
        # to write qa_aj_quest into the real index/ overrides and
        # a zip into the real exports/.
        import sys
        import tempfile
        sys.path.insert(0, str(ROOT / "backend"))
        import quest_logic_service as quest
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        for name, value in (("ROOT", root),
                            ("INDEX_DIR", root / "index"),
                            ("CONFIGS", root / "configs")):
            old = getattr(quest, name)
            setattr(quest, name, value)
            self.addCleanup(setattr, quest, name, old)
        out = quest.build_moddb_addon_zip({
            "mod_name": "QA AJ Quest", "version": "2.5 beta",
            "author": "Nils", "single_quest_id": "qa_aj_quest",
            "single_quest_node": {"id": "qa_aj_quest",
                                  "title_text": "QA AJ",
                                  "descr_text": "test"}})
        self.assertTrue(out.get("ok"), out)
        self.assertIn("_v2.5_beta.zip", out["zip_filename"])


if __name__ == "__main__":
    unittest.main()
