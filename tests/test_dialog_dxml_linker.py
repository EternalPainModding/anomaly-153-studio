"""dialog_dxml_linker_service: currently unwired (see module docstring),
kept and tested so wiring it into export later starts from green."""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import dialog_dxml_linker_service as linker  # noqa: E402
import studio_context  # noqa: E402


class TestDialogLinker(unittest.TestCase):
    def test_bundle_builds_verifies_and_writes_inside_output(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "out"
            res = linker.build_safe_dialog_bundle({
                "level_name": "l01_escape",
                "mod_slug": "my_quest",
                "root_dir": td,
                "output_dir": str(out),
                "dialogs": [{
                    "id": "dlg_my_quest_start",
                    "phrases": [
                        {"id": "0", "text_en": "Hello <stalker> & friend",
                         "text_ru": "Privet", "next": ["1", "99"]},
                        {"id": "1", "text_en": "Bye", "give_info": ["my_quest_started"]},
                    ],
                }],
            })
            self.assertTrue(res["ok"], res["verification"])
            self.assertTrue(res["verified"])
            written = [pathlib.Path(p) for p in res["written_files"]]
            self.assertEqual(len(written), 5)
            for path in written:
                self.assertTrue(path.is_file())
                self.assertIn(out.resolve(), path.resolve().parents)
            fragment = res["fragment_xml"]
            self.assertIn('<dialog id="dlg_my_quest_start">', fragment)
            self.assertIn('<phrase id="0">', fragment)
            # Dangling <next>99</next> must be dropped, valid one kept.
            self.assertNotIn("<next>99</next>", fragment)
            self.assertIn("<next>1</next>", fragment)
            # XML escaping of prose.
            self.assertIn("Hello &lt;stalker&gt; &amp; friend",
                          res["string_table_eng_xml"])
            self.assertIn('#include "gameplay\\dialogs_my_quest.xml"',
                          res["patched_level_xml"])

    def test_missing_root_phrase_synthesised(self):
        res = linker.build_safe_dialog_bundle({
            "mod_slug": "x",
            "write_files": False,
            "dialogs": [{"id": "dlg_x", "phrases": [
                {"id": "5", "text_en": "Only phrase"}]}],
        })
        phrase_ids = [p["id"] for p in res["dialogs"][0]["phrases"]]
        self.assertEqual(phrase_ids[0], "0")
        self.assertIn("5", phrase_ids)

    def test_slug_and_level_traversal_sanitised(self):
        self.assertEqual(linker.sanitize_mod_slug("../../evil"), "evil")
        self.assertNotIn("/", linker.resolve_level_short("../../etc/passwd"))
        with tempfile.TemporaryDirectory() as td:
            res = linker.build_safe_dialog_bundle({
                "level_name": "../../evil",
                "mod_slug": "../../../evil",
                "root_dir": td,
                "output_dir": td,
            })
            for path in res["written_files"]:
                self.assertIn(pathlib.Path(td).resolve(),
                              pathlib.Path(path).resolve().parents)

    def test_invalid_payload_type(self):
        with self.assertRaises(TypeError):
            linker.build_safe_dialog_bundle("nope")


class TestStudioContextIndexTolerance(unittest.TestCase):
    def test_missing_and_corrupt_levels_index(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            self.assertEqual(studio_context._load_levels_index(d), [])
            (d / "levels_index_anomaly153.json").write_text("{corrupt", encoding="utf-8")
            (d / "levels_index.json").write_text(
                '{"levels": [{"level": "l01_escape"}]}', encoding="utf-8")
            self.assertEqual(studio_context._load_levels_index(d),
                             [{"level": "l01_escape"}])
            (d / "levels_index.json").write_text('["not", "a", "dict"]', encoding="utf-8")
            self.assertEqual(studio_context._load_levels_index(d), [])


if __name__ == "__main__":
    unittest.main()
