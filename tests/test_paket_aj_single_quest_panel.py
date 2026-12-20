"""Paket AJ: single-quest export name/version/author editable."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = (ROOT / "frontend" / "studio_pro_tabs.js").read_text(
    encoding="utf-8", errors="replace")


class SingleQuestPanelTests(unittest.TestCase):
    def test_panel_opener_exists(self):
        self.assertIn("window.openSingleQuestExportPanel", JS)
        self.assertIn("Export Single Quest (.zip)", JS)

    def test_single_quest_uses_panel_not_hardcoded(self):
        start = JS.index("window.exportSingleQuestMo2Zip = async")
        body = JS[start:start + 6000]
        self.assertIn("openSingleQuestExportPanel", body)
        self.assertIn("buildPayload", body)
        # hardcoded values only remain as QA-automation defaults
        self.assertIn('qa_auto', body)

    def test_panel_payload_callback(self):
        self.assertIn("panel._buildPayload", JS)
        self.assertIn("panel._onExported", JS)
        # all-custom opener resets callbacks
        start = JS.index("function openModArchivePanel()")
        self.assertIn("panel._buildPayload = null", JS[start:start + 800])

    def test_backend_accepts_version_author(self):
        from backend.quest_logic_service import build_moddb_addon_zip
        out = build_moddb_addon_zip({
            "mod_name": "QA AJ Quest", "version": "2.5 beta",
            "author": "Nils", "single_quest_id": "qa_aj_quest",
            "single_quest_node": {"id": "qa_aj_quest",
                                  "title_text": "QA AJ",
                                  "descr_text": "test"}})
        self.assertTrue(out.get("ok"), out)
        self.assertIn("_v2.5_beta.zip", out["zip_filename"])


if __name__ == "__main__":
    unittest.main()
