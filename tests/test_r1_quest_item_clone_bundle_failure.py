#!/usr/bin/env python3
"""R1 bug hunt: a requested gamedata bundle that fails must not be reported ok.

Bug: clone_quest_item_to_ltx() persisted the item and then bundled it into
gamedata.  When the bundle step failed (write target rejected, or the item's
vanilla mesh missing from the VFS) the function still returned ok=True and
the route returned HTTP 200, so the caller/UI could not tell that the item
was not actually available in gamedata.  These tests fail on the current
code and pass after the fix.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import project_scope  # noqa: E402
import quest_item_cloner_service as cloner  # noqa: E402
import quest_item_store as store  # noqa: E402


class QuestItemCloneBundleFailureTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.index = self.root / "index"
        self.index.mkdir()
        self.gamedata = self.root / "projects" / "alpha" / "gamedata"
        self.gamedata.mkdir(parents=True)
        self.meshes = self.root / ".studio_cache" / "vfs_mount" / "meshes"
        self.patches = [
            mock.patch.object(store, "ROOT", self.root),
            mock.patch.object(store, "UNPACKED_MESHES_DIR", self.meshes),
            mock.patch.object(store, "CUSTOM_QUEST_ITEMS_PATH",
                              self.index / "custom_quest_items.json"),
            mock.patch.object(store, "MIRROR_QUEST_ITEMS_PATH",
                              self.index / "mirror.json"),
            mock.patch.object(store, "TOOLS_RE_INDEX_DIR", self.index),
            mock.patch.object(store, "MAIN_RE_INDEX_DIR", self.index),
            mock.patch.object(store, "INDEX_DIR", self.index),
            mock.patch.object(project_scope, "active_project_id",
                              return_value="alpha"),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def _clone(self, **extra):
        payload = {
            "section_id": "bundle_fail_item",
            "template_id": "safe_container",
            "name_en": "Bundle Fail Item",
            "gamedata_dir": str(self.gamedata),
        }
        payload.update(extra)
        return cloner.clone_quest_item_to_ltx(payload)

    def test_missing_mesh_is_not_reported_as_ok(self):
        # The gamedata target is valid, but the template's vanilla mesh is
        # absent from the VFS mount, so the bundle cannot succeed.
        res = self._clone()
        self.assertIn("bundle", res)
        self.assertFalse(res["bundle"]["ok"], res["bundle"])
        self.assertTrue(res["bundle"]["missing_meshes"], res["bundle"])
        # A requested bundle that failed must not be reported as success.
        self.assertFalse(res["ok"], res)
        self.assertFalse(res["bundle"]["ok"], res["bundle"])
        self.assertIn("missing_meshes", res["error"].lower(), res)

    def test_rejected_write_target_is_not_reported_as_ok(self):
        res = self._clone(gamedata_dir="/etc/evil")
        self.assertFalse(res["ok"], res)
        self.assertFalse(res["bundle"]["ok"], res["bundle"])
        self.assertEqual(res["bundle"]["code"], "WRITE_TARGET_REJECTED",
                         res["bundle"])
        self.assertTrue(res["error"], res)

    def test_successful_bundle_still_reports_ok(self):
        mesh = (self.meshes / "dynamics" / "equipments" / "quest"
                / "safe_container.ogf")
        mesh.parent.mkdir(parents=True)
        mesh.write_bytes(b"OGF" + b"x" * 64)
        res = self._clone()
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["bundle"]["ok"], res["bundle"])
        self.assertEqual(len(res["bundle"]["copied_meshes"]), 1,
                         res["bundle"])
        self.assertTrue((self.gamedata / "meshes" / "dynamics" / "equipments"
                         / "quest" / "safe_container.ogf").is_file())
        # The item is still persisted in the index.
        data = json.loads(
            (self.index / "custom_quest_items.json").read_text("utf-8"))
        self.assertEqual(len(data["items"]), 1, data)


class QuestItemCloneRouteStatusTests(unittest.TestCase):
    """The HTTP route must surface a failed bundle as 400, not 200/ok:true."""

    class _Handler:
        def __init__(self):
            self.sent = []

        def send_json(self, payload, status=200):
            self.sent.append((payload, status))

    def _call(self, clone_result):
        import routes.quest_dialog as quest_dialog
        fake = mock.MagicMock()
        fake.clone_quest_item_to_ltx.return_value = clone_result
        with mock.patch.object(quest_dialog,
                               "quest_item_cloner_service", fake):
            handler = self._Handler()
            quest_dialog.handle_post(
                handler, "/api/quests/clone_item", {"section_id": "route_item"})
        return handler.sent[0]

    def test_bundle_failure_is_400_not_200(self):
        payload, status = self._call({
            "ok": False,
            "error": "Bundling into gamedata failed; see bundle.missing_meshes",
            "bundle": {"ok": False, "code": "WRITE_TARGET_REJECTED",
                       "error": "refusing to write into system directory"},
        })
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

    def test_success_is_200(self):
        payload, status = self._call({"ok": True, "bundle": {"ok": True}})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])


if __name__ == "__main__":
    unittest.main()