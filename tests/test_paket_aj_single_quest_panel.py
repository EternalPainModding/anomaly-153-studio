"""Paket AJ: single-quest export name/version/author editable."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = (ROOT / "frontend" / "studio_pro_tabs.js").read_text(
    encoding="utf-8", errors="replace")


class SingleQuestPanelTests(unittest.TestCase):
    def test_panel_opener_exists(self):
        MOD = (ROOT / "frontend" / "modules" / "mod_archive_panel.js").read_text(
            encoding="utf-8", errors="replace")
        # The panel opener definition now lives entirely in the extracted
        # module (single source of truth), not as an inline copy in the monolith.
        self.assertIn("window.openSingleQuestExportPanel = function", MOD)
        self.assertIn("Export Single Quest (.zip)", MOD)
        # studio_pro_tabs.js only delegates to it at call time.
        self.assertIn("window.openSingleQuestExportPanel(", JS)

    def test_single_quest_uses_panel_not_hardcoded(self):
        start = JS.index("window.exportSingleQuestMo2Zip = async")
        body = JS[start:start + 6000]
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
        # The monolith keeps only thin delegates + call sites.
        self.assertIn("window.openSingleQuestExportPanel", JS)
        self.assertIn("buildPayload", JS)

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
