#!/usr/bin/env python3
"""R1 hardening: spawn overrides with numbers that are not float-representable.

Bug (proved before the fix): valid JSON allows arbitrary-precision
integers, and Python's json decodes them as int.  ``POST /api/save_spawns``
persisted them verbatim into ``projects/<id>/spawns/<level>_spawns.json``
(and the cache).  ``collect_spawn_overrides`` then computed a spawn
signature / Lua script with ``float()``/``int()`` on those values and
raised an unhandled OverflowError; the export layer could only report a
generic "bundle check failed".  A value such as ``10**400`` is valid JSON
but cannot be converted to a float.

Fix:
  * ``POST /api/save_spawns`` rejects non-finite / out-of-float-range
    numbers with a structured 400 and writes nothing (both the cache and
    the project copy).
  * ``collect_spawn_overrides`` rejects an override (or parsed base) with
    ``SPAWN_OVERRIDE_INVALID_NUMBER`` instead of crashing, so the export
    gate names the offending file and blocks.
  * The numeric coercion helpers catch OverflowError and fall back to the
    same 0.0 path used for NaN/inf, so a file that bypasses the save
    endpoint can no longer take the exporter down.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import export_service  # noqa: E402
import server  # noqa: E402
import spawn_overrides  # noqa: E402
import project_scope  # noqa: E402

HUGE = 10 ** 400


def call(method, path, body):
    raw = json.dumps(body).encode("utf-8")
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    try:
        return status, json.loads(payload.decode("utf-8"))
    except Exception:
        return status, {}


def _spawn(level_vertex_id=1, position=(0.0, 0.0, 0.0)):
    return {
        "entity_name": "s_exam1_01",
        "section_name": "stalker_sim_ecolog",
        "position": list(position),
        "rotation": [0.0, 0.0, 0.0],
        "level_vertex_id": level_vertex_id,
        "game_vertex_id": 1,
        "visual": "v_stalker",
        "story_id": "spawn_1",
    }


class SaveSpawnsNumberValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.project = "p"
        self.project_dir = self.root / "projects" / self.project
        self.project_dir.mkdir(parents=True)
        patcher = mock.patch.multiple(
            server, SPAWNS_CACHE_DIR=self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)
        active = mock.patch.object(
            project_scope, "active_project_id", return_value=self.project)
        active.start()
        self.addCleanup(active.stop)

    def test_huge_integer_is_rejected_and_writes_nothing(self):
        status, data = call("POST", "/api/save_spawns", {
            "level": "l01_escape",
            "spawns": [_spawn(level_vertex_id=HUGE)],
        })
        self.assertEqual(status, 400, msg=data)
        self.assertEqual(data.get("code"), "INVALID_SPAWN_INPUT")
        self.assertIn("level_vertex_id", data.get("error", ""))
        self.assertFalse((self.cache / "l01_escape_spawns.json").exists())
        self.assertFalse(
            (self.project_dir / "spawns" / "l01_escape_spawns.json").exists())

    def test_non_finite_literal_is_rejected_and_writes_nothing(self):
        body = {
            "level": "l01_escape",
            "spawns": [_spawn(position=(0.0, float("inf"), 0.0))],
        }
        status, data = call("POST", "/api/save_spawns", body)
        self.assertEqual(status, 400, msg=data)
        self.assertEqual(data.get("code"), "INVALID_SPAWN_INPUT")
        self.assertFalse((self.cache / "l01_escape_spawns.json").exists())

    def test_finite_large_integer_still_saves(self):
        # 10**18 is a valid JSON integer and finite as a float; it must
        # not be rejected by the new guard (no over-rejection).
        status, data = call("POST", "/api/save_spawns", {
            "level": "l01_escape",
            "spawns": [_spawn(level_vertex_id=10 ** 18)],
        })
        self.assertEqual(status, 200, msg=data)
        self.assertTrue(data.get("ok"))
        saved = json.loads(
            (self.cache / "l01_escape_spawns.json").read_text(encoding="utf-8"))
        self.assertEqual(saved[0]["level_vertex_id"], 10 ** 18)


class CollectSpawnOverrideNumberTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.project = "p"
        (self.root / "projects" / self.project / "spawns").mkdir(parents=True)
        (self.root / "index" / "spawns_parsed").mkdir(parents=True)

    def _write(self, override, base=None):
        (self.root / "projects" / self.project / "spawns"
         / "l01_escape_spawns.json").write_text(
            json.dumps(override), encoding="utf-8")
        if base is not None:
            (self.root / "index" / "spawns_parsed"
             / "l01_escape_spawns.json").write_text(
                json.dumps(base), encoding="utf-8")

    def test_huge_integer_override_is_rejected_with_typed_error(self):
        self._write([_spawn(level_vertex_id=HUGE)],
                    base=[_spawn(level_vertex_id=1)])
        res = spawn_overrides.collect_spawn_overrides(self.root, self.project)
        codes = {e.get("code") for e in res["errors"]}
        self.assertIn("SPAWN_OVERRIDE_INVALID_NUMBER", codes)
        self.assertNotIn("l01_escape", res["levels"],
                         "the bad override must not be exported as a delta")
        self.assertIn("l01_escape_spawns.json",
                      res["errors"][0]["message_en"])

    def test_huge_integer_in_parsed_base_is_rejected(self):
        self._write([_spawn(level_vertex_id=1)],
                    base=[_spawn(level_vertex_id=HUGE)])
        res = spawn_overrides.collect_spawn_overrides(self.root, self.project)
        codes = {e.get("code") for e in res["errors"]}
        self.assertIn("SPAWN_OVERRIDE_INVALID_NUMBER", codes)
        self.assertNotIn("l01_escape", res["levels"])

    def test_huge_integer_without_base_is_rejected(self):
        self._write([_spawn(level_vertex_id=HUGE)])
        res = spawn_overrides.collect_spawn_overrides(self.root, self.project)
        codes = {e.get("code") for e in res["errors"]}
        self.assertIn("SPAWN_OVERRIDE_INVALID_NUMBER", codes)

    def test_finite_override_still_collects(self):
        self._write([_spawn(level_vertex_id=10 ** 18)],
                    base=[_spawn(level_vertex_id=2)])
        res = spawn_overrides.collect_spawn_overrides(self.root, self.project)
        self.assertEqual(res["errors"], [])
        self.assertIn("l01_escape", res["levels"])

    def test_render_does_not_raise_on_huge_numbers(self):
        # Defense in depth: a file that bypasses the save endpoint (old
        # cache, external tool) must degrade to the documented 0.0
        # fallback instead of raising OverflowError.
        levels = {"l01_escape": {
            "added": [_spawn(level_vertex_id=HUGE,
                            position=(HUGE, HUGE, HUGE))],
            "changed": [], "deleted": [], "total": 1}}
        lua = spawn_overrides.render_spawn_override_lua(levels, self.project)
        self.assertIn("x = 0.0", lua)
        self.assertIn("lvid = 0", lua)


class ExportPreflightReportsTheCauseTests(unittest.TestCase):
    def test_preflight_blocks_with_specific_spawn_number_error(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        project = "p"
        (root / "projects" / project / "spawns").mkdir(parents=True)
        (root / "projects" / project / "project.anomaly").write_text(
            json.dumps({"project_id": project}), encoding="utf-8")
        (root / "index" / "spawns_parsed").mkdir(parents=True)
        (root / "projects" / project / "spawns"
         / "l01_escape_spawns.json").write_text(
            json.dumps([_spawn(level_vertex_id=HUGE)]), encoding="utf-8")
        (root / "index" / "spawns_parsed"
         / "l01_escape_spawns.json").write_text(
            json.dumps([_spawn(level_vertex_id=1)]), encoding="utf-8")

        report = export_service.run_preflight_check(
                {"project": project, "level": "l01_escape"},
                state={"project": project, "quest_edits": {}, "graphs": {}},
                projects_dir=root / "projects",
                exports_dir=root / "exports",
            )
        self.assertFalse(report.get("ok"), msg=report)
        codes = {e.get("code") for e in report.get("errors", [])}
        self.assertIn("SPAWN_OVERRIDE_INVALID_NUMBER", codes, msg=report)
        messages = " ".join(
            e.get("message_en", "") for e in report.get("errors", []))
        self.assertIn("l01_escape_spawns.json", messages)


if __name__ == "__main__":
    unittest.main()