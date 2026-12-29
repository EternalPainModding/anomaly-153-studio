from pro_tabs_sources import read_pro_tabs_js
"""Paket AT: corrupt stores must not be overwritten silently.

Next layer after Paket AS.  AS fixed the export path for a corrupt
legacy spawn-claim meta, but the level-load read path still counted
it as "unclaimed" and served another project's legacy spawns to the
active project.  Corrupt custom quest-template / quest-item stores
read as empty (log only) and the next save/clone/delete overwrote
them; a corrupt project manifest read as defaults and the next
save overwrote it with those defaults.  Service-missing fallbacks
for custom items / campaign templates / spawn catalog were fake-ok
empty payloads.
"""
import json
import pathlib
import sys
import tempfile
import unittest
from frontend_shell_sources import read_shell_js
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))

import quest_item_store as store  # noqa: E402  (owner of the patched constants)


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class TestLegacyClaimReadPath(unittest.TestCase):
    def _claim(self, td, meta_content):
        import server
        base = pathlib.Path(td)
        if meta_content is not None:
            (base / "l01_escape_spawns.meta.json").write_text(
                meta_content, encoding="utf-8")
        with mock.patch.object(server, "SPAWNS_CACHE_DIR", base):
            return server._legacy_spawn_claim("l01_escape")

    def test_missing_meta_is_unclaimed(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self._claim(td, None), (None, None))

    def test_corrupt_and_non_object_meta_are_corrupt_not_unclaimed(self):
        with tempfile.TemporaryDirectory() as td:
            claim, reason = self._claim(td, "{corrupt")
            self.assertIsNone(claim)
            self.assertIn("JSONDecodeError", reason)
        with tempfile.TemporaryDirectory() as td:
            claim, reason = self._claim(td, "[1, 2]")
            self.assertIsNone(claim)
            self.assertIn("not a JSON object", reason)

    def test_valid_claim_and_no_claim_dict(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(
                self._claim(td, json.dumps({"project": "other"})),
                ("other", None))
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(
                self._claim(td, json.dumps({"level": "l01_escape"})),
                (None, None))

    def test_same_dir_base_does_not_bypass_claim(self):
        # QA find: SPAWNS_PARSED_DIR falls back to the cache dir
        # when index/spawns_parsed is missing, so the "base"
        # candidate was the legacy cache file itself.
        import server
        for meta in ("{corrupt", json.dumps({"project": "other"})):
            with tempfile.TemporaryDirectory() as td:
                cache = pathlib.Path(td)
                (cache / "l01_escape_spawns.json").write_text(
                    json.dumps([{"name": "foreign_spawn"}]),
                    encoding="utf-8")
                (cache / "l01_escape_spawns.meta.json").write_text(
                    meta, encoding="utf-8")
                fake = {"ok": False, "error": "no parsed data"}
                with mock.patch.multiple(
                        server, SPAWNS_CACHE_DIR=cache,
                        SPAWNS_PARSED_DIR=cache), \
                        mock.patch.object(
                            server.project_scope, "active_project_id",
                            return_value="mine"), \
                        mock.patch.object(
                            server.spawn_data_service, "level_spawns",
                            return_value=fake):
                    server._SPAWN_RESPONSE_CACHE.clear()
                    status, _ct, body = \
                        server.dispatch_inprocess_request(
                            "GET", "/api/level_spawns/l01_escape", b"")
                    server._SPAWN_RESPONSE_CACHE.clear()
                data = json.loads(body)
                self.assertEqual(status, 200)
                self.assertEqual(data["spawns"], [])
                if meta == "{corrupt":
                    self.assertIn("legacy_spawn_claim_warning", data)

    def test_wiring_excludes_and_warns(self):
        src = (
            ROOT / "backend" / "routes" / "level_spawns_read.py").read_text(
            encoding="utf-8")
        self.assertIn("legacy_spawn_claim_warning", src)
        self.assertIn("legacy_claim_corrupt is None", src)
        # Claim meta stat is part of the response cache key, so
        # fixing the meta invalidates a cached exclusion.
        self.assertIn("claim_meta", src)
        # Parsed-path warning must reach the meta line too.
        self.assertIn(
            "spData.warning",
            (ROOT / "frontend" / "modules" / "map_viewport_level_entities.js"
             ).read_text(encoding="utf-8"))


class TestCustomTemplatesStore(unittest.TestCase):
    def _svc(self, td, content):
        import story_campaign_presets_service as story
        f = pathlib.Path(td) / "custom_quest_templates.json"
        if content is not None:
            f.write_text(content, encoding="utf-8")
        return story, f

    def test_corrupt_store_warns_and_save_refuses_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            story, f = self._svc(td, "{corrupt")
            with mock.patch.object(story, "CUSTOM_TEMPLATES_FILE", f):
                out = story.get_quest_campaign_templates()
                self.assertIn("corrupt", out["custom_templates_warning"])
                self.assertTrue(out["templates"])  # builtins still shown
                res = story.save_custom_template({"name_en": "New"})
                self.assertFalse(res["ok"])
                self.assertEqual(res["code"], "CUSTOM_TEMPLATES_CORRUPT")
            self.assertEqual(f.read_text(encoding="utf-8"), "{corrupt")

    def test_non_list_store_is_corrupt_not_empty(self):
        with tempfile.TemporaryDirectory() as td:
            story, f = self._svc(td, '{"a": 1}')
            with mock.patch.object(story, "CUSTOM_TEMPLATES_FILE", f):
                _tpls, warning = story._load_custom_templates_status()
                self.assertIn("not a JSON list", warning)

    def test_missing_and_valid_store_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            story, f = self._svc(td, None)
            with mock.patch.object(story, "CUSTOM_TEMPLATES_FILE", f):
                self.assertIsNone(
                    story.get_quest_campaign_templates()
                    ["custom_templates_warning"])
                res = story.save_custom_template({"name_en": "Mine"})
                self.assertTrue(res["ok"])
                self.assertEqual(res["total_custom"], 1)


class TestCustomQuestItemsStore(unittest.TestCase):
    def _paths(self, td, primary, mirror=None):
        import quest_item_cloner_service as cloner
        base = pathlib.Path(td)
        p = base / "custom_quest_items.json"
        m = base / "mirror.json"
        if primary is not None:
            p.write_text(primary, encoding="utf-8")
        if mirror is not None:
            m.write_text(mirror, encoding="utf-8")
        return cloner, p, m

    def test_corrupt_store_warns_and_writes_refuse_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            cloner, p, m = self._paths(td, "{corrupt")
            with mock.patch.object(store, "CUSTOM_QUEST_ITEMS_PATH", p), \
                    mock.patch.object(store, "MIRROR_QUEST_ITEMS_PATH", m):
                out = cloner.list_custom_quest_items()
                self.assertIn("corrupt", out["store_warning"])
                self.assertEqual(out["count"], 0)
                res = cloner.delete_custom_quest_item("whatever")
                self.assertFalse(res["ok"])
                self.assertEqual(
                    res["code"], "CUSTOM_QUEST_ITEMS_CORRUPT")
                res = cloner.clone_quest_item_to_ltx(
                    {"section_id": "at_item", "template_id": "box_black"})
                self.assertFalse(res["ok"])
                self.assertEqual(
                    res["code"], "CUSTOM_QUEST_ITEMS_CORRUPT")
            self.assertEqual(p.read_text(encoding="utf-8"), "{corrupt")

    def test_mirror_recovery_is_named(self):
        with tempfile.TemporaryDirectory() as td:
            good = json.dumps({"items": [
                {"section_id": "kept", "project": "default"}]})
            cloner, p, m = self._paths(td, "{corrupt", mirror=good)
            with mock.patch.object(store, "CUSTOM_QUEST_ITEMS_PATH", p), \
                    mock.patch.object(store, "MIRROR_QUEST_ITEMS_PATH", m):
                items, warning, corrupt = \
                    cloner._load_stored_items_status()
                self.assertFalse(corrupt)
                self.assertEqual(len(items), 1)
                self.assertIn("recovered 1 item(s)", warning)


class TestCorruptManifest(unittest.TestCase):
    def test_summary_warns_and_save_refuses_untouched(self):
        import project_service
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proj = base / "projqa"
            proj.mkdir()
            (proj / "project.anomaly").write_text(
                "{corrupt", encoding="utf-8")
            with mock.patch.object(project_service, "PROJECTS_DIR", base):
                out = project_service.get_project_summary("projqa")
                self.assertIn("corrupt", out["manifest_warning"])
                with self.assertRaises(ValueError) as ctx:
                    project_service.save_manifest(
                        "projqa", {"title": "New"})
                self.assertIn("refusing to overwrite", str(ctx.exception))
            self.assertEqual(
                (proj / "project.anomaly").read_text(encoding="utf-8"),
                "{corrupt")

    def test_missing_manifest_no_warning_save_works(self):
        import project_service
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            with mock.patch.object(project_service, "PROJECTS_DIR", base):
                out = project_service.get_project_summary("freshqa")
                self.assertIsNone(out["manifest_warning"])
                saved = project_service.save_manifest(
                    "freshqa", {"title": "Fresh"})
                self.assertEqual(saved["title"], "Fresh")


class TestWiringPins(unittest.TestCase):
    def test_frontend_surfaces_warnings(self):
        PM = read("modules/project_manager.js")
        # M2.3 slice 15: the project-list manifest-warning rendering moved
        # with the Project Workspace Manager modal into project_manager.js;
        # v010 keeps only the thin call-time delegate.
        self.assertIn("p.manifest_warning", PM)
        self.assertIn("custom_templates_warning",
                      read("modules/quest_graph_overview.js"))

    def test_no_fake_ok_service_fallbacks(self):
        server_src = (ROOT / "backend" / "server.py").read_text(encoding="utf-8")
        qd_src = (ROOT / "backend" / "routes" / "quest_dialog.py").read_text(encoding="utf-8")
        self.assertNotIn('{"ok": True, "items": []}', server_src)
        self.assertNotIn('{"ok": True, "templates": []}', server_src)
        self.assertNotIn('{"ok": True, "catalog": {}}', server_src)
        # M3.1: the honest 503 fallback for the spawn-catalog route now lives
        # in the quest/dialog route module (its modular home), not inline in
        # server.py.
        self.assertNotIn("spawn_catalog_service not loaded", server_src)
        self.assertIn("spawn_catalog_service not loaded", qd_src)
        self.assertIn("get_verified_spawn_catalog", qd_src)


if __name__ == "__main__":
    unittest.main()
