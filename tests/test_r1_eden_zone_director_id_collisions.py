#!/usr/bin/env python3
"""R1 regression: Zone 3D Director entity ids must not collide after LTX sanitization.

Bug: entity ids are reduced to LTX-safe identifiers before being embedded
in section headers (``[zd_task_<level>_<id>]``, ``[logic@zone_<id>]``) and
string-table keys.  Two raw ids such as ``a b`` and ``a_b`` sanitize to the
same identifier, so the compiler emitted duplicate LTX sections and collapsed
string keys: the second entity silently overwrote the first, and the save
returned ``ok: true`` while the exported campaign lost one task/trigger.

The compiler now refuses such campaigns, the Zone Director save returns a
structured 400 without writing anything, and the unified export fails closed
with a typed error instead of shipping corrupted LTX.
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

import export_collector  # noqa: E402
import project_scope  # noqa: E402
import project_service  # noqa: E402
import quest_logic_service  # noqa: E402
import server  # noqa: E402
import settings_service  # noqa: E402
from eden_zone_validation import (  # noqa: E402
    compile_zone_director_to_anomaly_files,
)


def _campaign(entities, links=None, level="l01_escape"):
    return {
        "level": level,
        "entities": entities,
        "links": links or [],
    }


def _task(eid, title="Task"):
    return {"id": eid, "type": "task", "pos": [0.0, 0.0, 0.0],
            "title_en": title}


def _waypoint(eid):
    return {"id": eid, "type": "waypoint", "pos": [1.0, 2.0, 3.0]}


class EdenZoneIdCollisionTests(unittest.TestCase):
    def test_compile_rejects_colliding_entity_ids(self):
        cases = {
            "task/task": [_task("a b", "First"), _task("a_b", "Second")],
            "waypoint/waypoint": [_waypoint("c d"), _waypoint("c_d")],
            "task/trigger": [_task("e f"), {"id": "e_f", "type": "trigger",
                                           "pos": [0, 0, 0], "radius": 3.0}],
            "duplicate raw id": [_task("same"), _task("same")],
            "unsafe vs safe underscore": [_waypoint("a/b"), _waypoint("a_b")],
        }
        for name, entities in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError) as ctx:
                    compile_zone_director_to_anomaly_files(
                        _campaign(entities))
                self.assertIn("collide", str(ctx.exception))
                self.assertIn("LTX sanitization", str(ctx.exception))

    def test_compile_accepts_distinct_ids_that_need_sanitizing(self):
        out = compile_zone_director_to_anomaly_files(
            _campaign([_task("wp 1", "First"), _task("wp_2", "Second")]))
        self.assertIn("[zd_task_l01_escape_wp_1]", out["tm_ltx"])
        self.assertIn("[zd_task_l01_escape_wp_2]", out["tm_ltx"])
        # Both task string pairs survive (no collapsed keys).
        self.assertEqual(len(out["strings_en"]), 4)

    def test_save_rejects_colliding_ids_without_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            index = root / "index"
            projects = root / "projects"
            index.mkdir()
            projects.mkdir()
            patches = [
                mock.patch.object(quest_logic_service, "INDEX_DIR", index),
                mock.patch.object(project_service, "PROJECTS_DIR", projects),
                mock.patch.object(
                    settings_service, "load_settings",
                    return_value={"active_project": "default"}),
            ]
            for patcher in patches:
                patcher.start()
            self.addCleanup(lambda: [p.stop() for p in patches])

            status, _ctype, body = server.dispatch_inprocess_request(
                "POST", "/api/eden/save",
                json.dumps(_campaign([_task("a b", "First"),
                                     _task("a_b", "Second")])).encode())
            data = json.loads(body)
            self.assertEqual(status, 400)
            self.assertFalse(data.get("ok"))
            self.assertEqual(data.get("code"), "INVALID_ENTITY")
            self.assertIn("collide", data.get("error", ""))
            # No campaign JSON, no compiled script, no overrides.
            self.assertFalse((index / "zone_director_campaigns.json").exists())
            self.assertFalse((index / "zone_director_scripts").exists())

    def test_save_accepts_distinct_sanitized_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            index = root / "index"
            projects = root / "projects"
            index.mkdir()
            projects.mkdir()
            patches = [
                mock.patch.object(quest_logic_service, "INDEX_DIR", index),
                mock.patch.object(project_service, "PROJECTS_DIR", projects),
                mock.patch.object(
                    settings_service, "load_settings",
                    return_value={"active_project": "default"}),
            ]
            for patcher in patches:
                patcher.start()
            self.addCleanup(lambda: [p.stop() for p in patches])

            status, _ctype, body = server.dispatch_inprocess_request(
                "POST", "/api/eden/save",
                json.dumps(_campaign([_task("wp 1", "First"),
                                     _task("wp_2", "Second")])).encode())
            data = json.loads(body)
            self.assertEqual(status, 200)
            self.assertTrue(data.get("ok"), data)
            self.assertIn("[zd_task_l01_escape_wp_1]", data["tm_ltx"])
            self.assertIn("[zd_task_l01_escape_wp_2]", data["tm_ltx"])

    def test_export_fails_closed_on_colliding_campaign(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            index = root / "index"
            projects = root / "projects" / "p1"
            index.mkdir(parents=True)
            projects.mkdir(parents=True)
            camp = _campaign([_task("a b", "First"), _task("a_b", "Second")])
            camp[project_scope.PROJECT_TAG] = "p1"
            (index / "zone_director_campaigns.json").write_text(
                json.dumps({"l01_escape": camp}), encoding="utf-8")

            out = export_collector.collect_project_export_payload(
                project="p1", state={}, projects_dir=projects,
                mod_name="test_mod", level="l01_escape", root_dir=root)

            self.assertFalse(out["ok"])
            codes = {e.get("code") for e in out["errors"]}
            self.assertIn("ZONE_DIRECTOR_ID_COLLISION", codes)
            self.assertEqual(out["gamedata_files"], {})


if __name__ == "__main__":
    unittest.main()