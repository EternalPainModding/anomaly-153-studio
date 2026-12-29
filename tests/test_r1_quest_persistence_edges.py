"""R1 bug hunt: quest persistence edge/error paths.

Subsystem: backend/quest_logic_save.py (the /api/quests/save and
/api/quests/save_node persistence path), reached through
quest_logic_service.save_quest_and_text.

Genuine bugs probed before the fix (see the regression tests below):

1. Silent cp1251 replacement on save.  The per-project custom string
   table was written with ``.encode("cp1251", "replace")``.  A title/string
   containing a character the legacy encoding cannot represent (emoji, CJK,
   some symbols) was rewritten as "?" in the XML while the override JSON
   kept the real text and the save still returned ok=True.  The project's
   game files were corrupted with no error.

2. XML write failure was swallowed and the JSON had already been written.
   The save wrote quests_custom_overrides.json first, then tried to rewrite
   the per-project string tables inside a try/except that only logged.
   If that write failed (e.g. the eng text component is a regular file, a
   permission problem, a full disk) the function fell through and then
   indexed xml_paths["eng"]/xml_paths["rus"], which were never populated
   -> KeyError -> HTTP 500, after the override JSON had already been
   updated.  The caller saw a 500 and the store was half-updated.

The tests prove both: before the fix the unencodable save reports ok=True
and writes "?" into the XML, and the unwritable-XML save raises KeyError
after updating the JSON.  After the fix both fail closed with a typed code,
write nothing (or roll the JSON back), and leave the XML byte-identical.
All cp1251-representable text still saves exactly as before.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import project_scope  # noqa: E402
import project_service  # noqa: E402
import quest_logic_service as quest  # noqa: E402
import settings_service  # noqa: E402

TAG = project_scope.PROJECT_TAG


class QuestPersistenceEdgeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.index = self.root / "index"
        self.projects = self.root / "projects"
        self.active = "default"
        self.project_gamedata = self.projects / self.active / "gamedata"
        self.text_dir = self.project_gamedata / "configs" / "text"

        # Isolate every filesystem global the save path touches.
        quest.ROOT = self.root
        quest.INDEX_DIR = self.index
        quest.CONFIGS = self.root / "configs"
        quest.STRING_CACHE = {"eng": {}, "rus": {}}
        quest.TASKS_CACHE = None
        project_service.PROJECTS_DIR = self.projects
        settings_service.SETTINGS_FILE = self.root / "settings.json"
        self.settings_file = settings_service.SETTINGS_FILE
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        self.settings_file.write_text(
            json.dumps({"active_project": self.active}), encoding="utf-8")

        self.overrides_path = self.index / "quests_custom_overrides.json"
        self.eng_xml = self.text_dir / "eng" / "st_anomaly_studio_custom.xml"
        self.rus_xml = self.text_dir / "rus" / "st_anomaly_studio_custom.xml"

    def _seed_store(self, strings, tasks=None):
        """Seed a project-tagged overrides store and its XML."""
        self.index.mkdir(parents=True, exist_ok=True)
        store = {
            "tasks": tasks or {},
            "strings": strings,
            "string_projects": {sid: self.active for sid in strings},
        }
        self.overrides_path.write_text(
            json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
        self._write_xml(self.eng_xml, {"st_known": "Known English"})
        self._write_xml(self.rus_xml, {"st_known": "Известный русский"})

    @staticmethod
    def _write_xml(path: Path, values: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
                 "<string_table>"]
        for sid, text in values.items():
            lines.append(
                f'<string id="{sid}"><text>{text}</text></string>')
        lines.append("</string_table>")
        path.write_bytes("\n".join(lines).encode("cp1251"))

    def _read_json(self):
        return json.loads(self.overrides_path.read_text(encoding="utf-8"))

    def test_cp1251_representable_save_still_works(self):
        """Regression: no over-refusal for legitimate legacy text."""
        res = quest.save_quest_and_text({
            "task_id": "q_cyrillic",
            "title_id": "st_cyrillic",
            "title_text": "Привет, мир",
            "title_ru": "Привет, мир",
        })
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["saved_string_ids"], ["st_cyrillic"])
        eng = self.eng_xml.read_bytes().decode("cp1251")
        self.assertIn("Привет, мир", eng)
        self.assertNotIn("?", eng.split("st_cyrillic")[1].split("</string>")[0])

    def test_unencodable_new_string_refuses_and_writes_nothing(self):
        """Bug 1: emoji in a new string must not become '?' with ok=True."""
        self._seed_store({"st_known": {"eng": "Known", "rus": "Известный"}})
        before_json = self.overrides_path.read_bytes()
        before_eng = self.eng_xml.read_bytes()
        before_rus = self.rus_xml.read_bytes()

        res = quest.save_quest_and_text({
            "task_id": "q_emoji",
            "title_id": "st_emoji",
            "title_text": "Meet the 😀 trader",
            "title_ru": "Meet the 😀 trader",
        })

        self.assertFalse(
            res["ok"],
            f"unencodable text was accepted: {res!r}")
        self.assertEqual(
            res.get("code"), "STRING_ENCODING_NOT_REPRESENTABLE")
        # Nothing may be half-written: no new task/string, XML untouched.
        self.assertEqual(self.overrides_path.read_bytes(), before_json)
        self.assertEqual(self.eng_xml.read_bytes(), before_eng)
        self.assertEqual(self.rus_xml.read_bytes(), before_rus)

    def test_unencodable_existing_string_refuses_and_writes_nothing(self):
        """Bug 1 (existing data): a store that cannot be encoded is not
        silently rewritten with '?' on an unrelated save."""
        self._seed_store({"st_emoji": {"eng": "😀 existing", "rus": "😀 существующий"}})
        before_json = self.overrides_path.read_bytes()
        before_eng = self.eng_xml.read_bytes()

        res = quest.save_quest_and_text({
            "task_id": "q_normal",
            "title_id": "st_normal",
            "title_text": "Normal Latin text",
            "title_ru": "Normal Russian text",
        })

        self.assertFalse(res["ok"], res)
        self.assertEqual(
            res.get("code"), "STRING_ENCODING_NOT_REPRESENTABLE")
        self.assertEqual(self.overrides_path.read_bytes(), before_json)
        self.assertEqual(self.eng_xml.read_bytes(), before_eng)

    def test_xml_write_failure_returns_typed_error_and_leaves_json_untouched(self):
        """Bug 2: a string-table write failure must be a clean typed error,
        not a KeyError/500, and must not leave the JSON ahead of the XML."""
        self._seed_store({"st_known": {"eng": "Known", "rus": "Известный"}})
        before_json = self.overrides_path.read_bytes()

        # Make the per-language directory unwritable by replacing the eng
        # directory with a regular file, so the XML write fails.
        eng_dir = self.text_dir / "eng"
        shutil.rmtree(eng_dir)
        eng_dir.write_text("not a directory", encoding="utf-8")

        res = quest.save_quest_and_text({
            "task_id": "q_write_fail",
            "title_id": "st_write_fail",
            "title_text": "Should not persist",
            "title_ru": "Не должно сохраняться",
        })

        self.assertFalse(
            res["ok"], f"unwritable string table was reported as ok: {res!r}")
        self.assertEqual(res.get("code"), "STRING_TABLE_WRITE_FAILED")
        # The override JSON must not have been updated (no half-written save).
        self.assertEqual(self.overrides_path.read_bytes(), before_json)
        # The XML that could not be replaced must still be the original.
        self.assertIn("st_known", self.rus_xml.read_text(encoding="cp1251"))

    def test_xml_write_failure_midway_rolls_back_english_xml(self):
        """Bug 2 (rollback): if the second XML write fails after the first
        succeeded, the already-written XML must be restored and the JSON
        must not be updated."""
        self._seed_store({"st_known": {"eng": "Known", "rus": "Известный"}})
        before_json = self.overrides_path.read_bytes()
        before_eng = self.eng_xml.read_bytes()
        before_rus = self.rus_xml.read_bytes()

        original_write_bytes = quest.atomic_write_bytes
        rus_failed = {"done": False}

        def flaky_write_bytes(path, data, *args, **kwargs):
            if "text/rus" in str(path) and not rus_failed["done"]:
                rus_failed["done"] = True
                raise OSError("simulated rus write failure")
            return original_write_bytes(path, data, *args, **kwargs)

        quest.atomic_write_bytes = flaky_write_bytes
        self.addCleanup(setattr, quest, "atomic_write_bytes",
                        original_write_bytes)

        res = quest.save_quest_and_text({
            "task_id": "q_midway",
            "title_id": "st_midway",
            "title_text": "Midway failure",
            "title_ru": "Промежуточная ошибка",
        })

        self.assertFalse(res["ok"], res)
        self.assertEqual(res.get("code"), "STRING_TABLE_WRITE_FAILED")
        self.assertEqual(self.overrides_path.read_bytes(), before_json)
        self.assertEqual(self.eng_xml.read_bytes(), before_eng)
        self.assertEqual(self.rus_xml.read_bytes(), before_rus)


if __name__ == "__main__":
    unittest.main()