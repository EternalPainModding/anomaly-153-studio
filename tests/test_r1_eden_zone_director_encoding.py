#!/usr/bin/env python3
"""R1 bughunt: Zone 3D Director save must fail closed, never silently corrupt.

Bugs proven before the fix (tests below fail on the old code):

1. A campaign with a task whose ``title_en``/``descr_en`` contains a
   character that cp1251 cannot represent made
   ``save_quest_and_text`` fail (STRING_ENCODING_NOT_REPRESENTABLE), but
   ``save_zone_director_campaign_locked`` ignored that result.  The endpoint
   answered ``ok:true`` and persisted ``zone_director_campaigns.json`` while
   the compiled task LTX and both string tables were never written.  A later
   export/export preflight sees a campaign whose strings do not exist.
2. The on-disk logic LTX was written with
   ``logic_ltx.encode("cp1251", "replace")``, so an unencodable character in
   an entity name/comment silently became ``"?"`` on disk even when the
   in-memory compiled text (and the HTTP response) still had the original.
3. An entity with a non-string ``id`` (e.g. a list) was not validated:
   building the entity map raised ``TypeError`` and the caller surfaced the
   raw Python text ("unhashable type: 'list'") instead of a field-oriented
   400.  Links are strings, so a non-string id is malformed input.

Valid campaigns still save byte-identically (the logic file equals the
compiled logic encoded cp1251) and still round-trip through GET.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import project_service  # noqa: E402
import quest_logic_service  # noqa: E402
import server  # noqa: E402
import settings_service  # noqa: E402


class EdenZoneDirectorEncodingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        self.index = self.root / "index"
        self.projects = self.root / "projects"
        self.index.mkdir()
        self.projects.mkdir()
        self._patches = [
            mock.patch.object(quest_logic_service, "INDEX_DIR", self.index),
            mock.patch.object(project_service, "PROJECTS_DIR", self.projects),
            mock.patch.object(
                settings_service, "load_settings",
                return_value={"active_project": "default"}),
        ]
        for patcher in self._patches:
            patcher.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    def _save(self, payload):
        raw = json.dumps(payload, allow_nan=True).encode()
        status, _ctype, body = server.dispatch_inprocess_request(
            "POST", "/api/eden/save", raw)
        try:
            return status, json.loads(body)
        except Exception:
            return status, body

    def _logic_path(self, level="l01_escape"):
        return (self.index / "zone_director_scripts" / level
                / "zone_mission_logic.ltx")

    def _nothing_written(self):
        self.assertFalse((self.index / "zone_director_campaigns.json").exists())
        self.assertFalse((self.index / "quests_custom_overrides.json").exists())
        self.assertFalse(self._logic_path().exists())
        for lang in ("eng", "rus"):
            self.assertFalse(
                (self.projects / "default" / "gamedata" / "configs" / "text"
                 / lang / "st_anomaly_studio_custom.xml").exists())

    # --- bug 1: unencodable strings must refuse, not report ok --------------

    def test_non_cp1251_task_strings_refuse_and_write_nothing(self):
        payload = {
            "level": "l01_escape",
            "entities": [
                {"id": "e1", "type": "task", "pos": [0, 0, 0],
                 "title_en": "Snowman \u2603 here", "descr_en": "Desc"},
            ],
            "links": [],
        }
        status, data = self._save(payload)
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))
        self.assertEqual(
            data.get("code"), "STRING_ENCODING_NOT_REPRESENTABLE")
        self._nothing_written()

    # --- bug 2: on-disk logic LTX must be exactly the compiled text --------

    # --- bug 2: unencodable logic text must refuse, not write "?" -------------

    def test_non_cp1251_logic_name_refuses_and_writes_nothing(self):
        payload = {
            "level": "l01_escape",
            "entities": [
                {"id": "e1", "type": "waypoint", "name": "Snowman \u2603",
                 "pos": [1, 2, 3]},
            ],
            "links": [],
        }
        status, data = self._save(payload)
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))
        self.assertEqual(
            data.get("code"), "STRING_ENCODING_NOT_REPRESENTABLE")
        self._nothing_written()

    def test_logic_file_is_strictly_cp1251_encoded(self):
        # cp1251-encodable non-ASCII (Cyrillic) must survive verbatim:
        # the on-disk logic LTX equals the compiled text, no replacement.
        payload = {
            "level": "l01_escape",
            "entities": [
                {"id": "e1", "type": "waypoint", "name": "Привет",
                 "pos": [1, 2, 3]},
            ],
            "links": [],
        }
        status, data = self._save(payload)
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        self.assertIn("Привет", data["logic_ltx"])
        logic_path = self._logic_path()
        self.assertTrue(logic_path.is_file())
        on_disk = logic_path.read_bytes().decode("cp1251")
        self.assertEqual(on_disk, data["logic_ltx"])
        self.assertIn("Привет", on_disk)

    # --- bug 3: non-string entity id is a clean 400, not a raw TypeError -----

    def test_failed_overwrite_does_not_corrupt_existing_campaign(self):
        good = {
            "level": "l01_escape",
            "entities": [
                {"id": "e1", "type": "waypoint", "name": "Good",
                 "pos": [1, 2, 3]},
            ],
            "links": [],
        }
        status, data = self._save(good)
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        campaign_path = self.index / "zone_director_campaigns.json"
        logic_path = self._logic_path()
        overrides_path = self.index / "quests_custom_overrides.json"
        campaign_before = campaign_path.read_bytes()
        logic_before = logic_path.read_bytes()
        overrides_before = (overrides_path.read_bytes()
                            if overrides_path.is_file() else None)

        # A task with an unencodable string but cp1251-safe compiled
        # artifacts: the campaign JSON and logic file are written first,
        # then the quest/string write fails, so this exercises rollback
        # (not just the pre-write refusal).
        bad = {
            "level": "l01_escape",
            "entities": [
                {"id": "e1", "type": "task", "name": "Bad", "pos": [0, 0, 0],
                 "title_en": "Snowman \u2603 here", "descr_en": "Desc"},
            ],
            "links": [],
        }
        status, data = self._save(bad)
        self.assertEqual(status, 400)
        self.assertEqual(
            data.get("code"), "STRING_ENCODING_NOT_REPRESENTABLE")
        # The rejected overwrite must leave the previous save untouched.
        self.assertEqual(campaign_path.read_bytes(), campaign_before)
        self.assertEqual(logic_path.read_bytes(), logic_before)
        if overrides_before is not None:
            self.assertEqual(overrides_path.read_bytes(), overrides_before)
        status2, _ctype, body = server.dispatch_inprocess_request(
            "GET", "/api/eden/l01_escape", b"")
        self.assertEqual(status2, 200)
        self.assertEqual(json.loads(body)["entities"], good["entities"])

    def test_unhashable_entity_id_returns_clean_400(self):
        payload = {
            "level": "l01_escape",
            "entities": [
                {"id": ["x"], "type": "waypoint", "pos": [0, 0, 0]},
            ],
            "links": [],
        }
        status, data = self._save(payload)
        self.assertEqual(status, 400)
        self.assertEqual(data.get("code"), "INVALID_ENTITY")
        error = data.get("error", "")
        self.assertNotIn("unhashable", error.lower())
        self.assertIn("id", error.lower())
        self._nothing_written()


if __name__ == "__main__":
    unittest.main()