#!/usr/bin/env python3
"""R1 hardening: Zone 3D Director (Eden) save validation.

Bugs proven before the fix (tests below fail on the old code):

1. POST /api/eden/save with a malformed entity (``pos`` containing a
   non-numeric string, ``radius`` non-numeric, ``prior`` fractional, a
   non-list entities/links array, a non-object link, or an unhashable
   link endpoint) raised ValueError inside the compiler and the HTTP
   layer answered 500 BACKEND_POST_ERROR instead of a structured 400.
   Malformed input could also leave a campaign JSON behind without the
   compiled logic script (the old code wrote the JSON first).
2. POST /api/eden/save with a traversal/lossy level (``../../etc/passwd``,
   ``l01_escape/../../l01_escape``, ``C:\\Windows\\evil.ogf``, ``..``,
   non-strings, ...) was silently rewritten by ``sanitize_component`` to
   its last path segment and stored under that key/script directory.
   ``../../etc/passwd`` and ``passwd`` therefore collided and could
   overwrite each other, while the compiled LTX used a third spelling
   (``etc_passwd``).  The level must be a single lossless component.
3. A corrupt/non-object zone campaign store was silently replaced by the
   next save (data loss).  It is now backed up and the save is refused.

Valid campaigns still compile to byte-identical LTX and still round-trip
through GET /api/eden/<level>.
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


class EdenZoneDirectorTests(unittest.TestCase):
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

    def _post(self, path, payload):
        raw = json.dumps(payload, allow_nan=True).encode()
        return server.dispatch_inprocess_request("POST", path, raw)

    def _save(self, payload):
        status, _ctype, body = self._post("/api/eden/save", payload)
        try:
            return status, json.loads(body)
        except Exception:
            return status, body

    def _valid_campaign(self, level="l01_escape"):
        return {
            "level": level,
            "entities": [
                {"id": "e1", "type": "waypoint",
                 "pos": [1.0, 2.0, 3.0], "lvid": 1, "gvid": 1},
                {"id": "e2", "type": "trigger",
                 "pos": [-1.5, 0.0, 4.25], "radius": 7.5,
                 "lvid": 2, "gvid": 2},
            ],
            "links": [{"from": "e1", "to": "e2"}],
        }

    def _assert_nothing_written(self):
        self.assertFalse((self.index / "zone_director_campaigns.json").exists())
        self.assertFalse((self.index / "zone_director_scripts").exists())

    # --- malformed input: structured 400, no partial writes -----------------

    def test_malformed_entities_and_links_return_400_not_500(self):
        bad_payloads = [
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": ["not-a-number", 0, 0]}], "links": []},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0]}], "links": []},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, 0], "radius": "huge"}], "links": []},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, 0], "prior": 1.5}], "links": []},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, 0], "prior": "abc"}], "links": []},
            {"level": "l01_escape", "entities": {}, "links": []},
            {"level": "l01_escape", "entities": [], "links": {}},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, 0]}], "links": [1]},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, 0]}],
             "links": [{"from": "e1", "to": []}]},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, 0]}], "links": [{"from": [], "to": "e1"}]},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, float("nan")]}], "links": []},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, float("inf")]}], "links": []},
            {"level": "l01_escape",
             "entities": [{"id": "e1", "type": "waypoint",
                           "pos": [0, 0, 0]}], "links": "nope"},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                status, data = self._save(payload)
                self.assertEqual(status, 400)
                self.assertFalse(data.get("ok"))
                self.assertEqual(data.get("code"), "INVALID_ENTITY")
                self.assertIn("error", data)
                self._assert_nothing_written()

    def test_malformed_campaign_does_not_partially_write(self):
        # Even when the JSON store is writable, a compile failure must
        # happen before any disk write (old code wrote the JSON first).
        status, data = self._save(self._valid_campaign() | {
            "entities": [
                {"id": "ok", "type": "waypoint",
                 "pos": [0, 0, 0], "lvid": 1, "gvid": 1},
                {"id": "bad", "type": "waypoint",
                 "pos": ["oops", 0, 0]},
            ],
            "links": [],
        })
        self.assertEqual(status, 400)
        self.assertEqual(data.get("code"), "INVALID_ENTITY")
        self._assert_nothing_written()

    # --- level identity: traversal/lossy levels rejected ----------------------

    def test_traversal_and_lossy_levels_return_400_and_write_nothing(self):
        bad_levels = [
            "../../etc/passwd",
            "l01_escape/../../l01_escape",
            "l01_escape/../passwd",
            "C:\\Windows\\evil.ogf",
            "..",
            ".",
            "",
            "a/b",
            "a b",
            "l01_escape\x00",
            "l01_escape\n",
            123,
            1.5,
            True,
            False,
            [],
            {},
            None,
        ]
        for level in bad_levels:
            with self.subTest(level=level):
                status, data = self._save({
                    "level": level,
                    "entities": [{"id": "e1", "type": "waypoint",
                                  "pos": [0, 0, 0], "lvid": 1, "gvid": 1}],
                    "links": [],
                })
                self.assertEqual(status, 400)
                self.assertFalse(data.get("ok"))
                self.assertEqual(data.get("code"), "INVALID_LEVEL")
                self._assert_nothing_written()

    def test_distinct_valid_levels_do_not_collide(self):
        status1, data1 = self._save(self._valid_campaign("l01_escape"))
        self.assertEqual(status1, 200)
        self.assertTrue(data1["ok"])
        self.assertEqual(data1["level"], "l01_escape")

        status2, data2 = self._save(self._valid_campaign("passwd"))
        self.assertEqual(status2, 200)
        self.assertTrue(data2["ok"])
        self.assertEqual(data2["level"], "passwd")

        campaigns = json.loads(
            (self.index / "zone_director_campaigns.json").read_text(
                encoding="utf-8"))
        self.assertEqual(set(campaigns), {"l01_escape", "passwd"})
        self.assertEqual(campaigns["l01_escape"]["level"], "l01_escape")
        self.assertEqual(campaigns["passwd"]["level"], "passwd")
        l01_logic = (self.index / "zone_director_scripts/l01_escape/"
                     "zone_mission_logic.ltx").read_text("cp1251")
        passwd_logic = (self.index / "zone_director_scripts/passwd/"
                        "zone_mission_logic.ltx").read_text("cp1251")
        self.assertIn("FOR LEVEL: l01_escape", l01_logic)
        self.assertIn("zone_l01_escape_e1_walk", l01_logic)
        self.assertIn("FOR LEVEL: passwd", passwd_logic)
        self.assertIn("zone_passwd_e1_walk", passwd_logic)
        # the traversal spelling must not have been used as a key/dir
        self.assertFalse((self.index / "zone_director_scripts/etc_passwd"
                          ).exists())

    # --- valid round-trip / GET ------------------------------------------------

    def test_valid_save_roundtrips_through_get(self):
        status, data = self._save(self._valid_campaign("l01_escape"))
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["level"], "l01_escape")
        self.assertEqual(data["entities_count"], 2)
        self.assertEqual(data["links_count"], 1)
        # compile output is stable: pt0 is still emitted, links preserved
        self.assertIn("pt0 = 1.000,2.000,3.000", data["logic_ltx"])
        self.assertIn("[logic@zone_e2]", data["logic_ltx"])
        # GET returns the stored campaign for the same level
        status2, _ctype, body = server.dispatch_inprocess_request(
            "GET", "/api/eden/l01_escape", b"")
        self.assertEqual(status2, 200)
        campaign = json.loads(body)
        self.assertEqual(campaign["level"], "l01_escape")
        self.assertEqual([e["id"] for e in campaign["entities"]],
                         ["e1", "e2"])
        self.assertEqual(campaign["links"],
                         [{"from": "e1", "to": "e2"}])

    def test_get_rejects_invalid_level_with_400(self):
        for level in ("../../etc/passwd", "a/b", "..", ".", "l01_escape%00"):
            with self.subTest(level=level):
                status, _ctype, body = server.dispatch_inprocess_request(
                    "GET", f"/api/eden/{level}", b"")
                self.assertEqual(status, 400)
                payload = json.loads(body)
                self.assertEqual(payload["code"], "INVALID_LEVEL")

    # --- corrupt store is backed up and refused --------------------------------

    def test_corrupt_campaign_store_is_backed_up_and_refused(self):
        corrupt = "{ this is not json"
        (self.index / "zone_director_campaigns.json").write_text(
            corrupt, encoding="utf-8")
        status, data = self._save(self._valid_campaign("l01_escape"))
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))
        self.assertEqual(data.get("code"), "ZONE_CAMPAIGNS_CORRUPT")
        # original content preserved (not silently replaced) + backup exists
        self.assertEqual(
            (self.index / "zone_director_campaigns.json").read_text(
                encoding="utf-8"), corrupt)
        backup = self.index / "zone_director_campaigns.json.pre-save.bak"
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_text(encoding="utf-8"), corrupt)

    def test_non_object_campaign_store_is_backed_up_and_refused(self):
        (self.index / "zone_director_campaigns.json").write_text(
            "[]", encoding="utf-8")
        status, data = self._save(self._valid_campaign("l01_escape"))
        self.assertEqual(status, 400)
        self.assertEqual(data.get("code"), "ZONE_CAMPAIGNS_CORRUPT")
        self.assertEqual(
            (self.index / "zone_director_campaigns.json").read_text(
                encoding="utf-8"), "[]")
        self.assertTrue(
            (self.index / "zone_director_campaigns.json.pre-save.bak"
             ).is_file())


if __name__ == "__main__":
    unittest.main()