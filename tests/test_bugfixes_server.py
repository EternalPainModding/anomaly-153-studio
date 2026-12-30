from pro_tabs_sources import read_pro_tabs_js
"""Regression tests for bug-fix batch E (server.py + frontend).

Covers B01 (save_spawns empty/invalid), B03 (POST /api/quests/save),
B10/B25 (frontend, static checks), B12 (ogf_list/ltx_list totals),
B13 (query number parsing -> 400), B15 (save_particle without name).

Runs fully in-process via dispatch_inprocess_request with patched
directories/lists, so no real studio data is touched.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from v010_sources import read_v010_alpha_js
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
import server  # noqa: E402


def call(method, path, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


class SaveSpawnsTests(unittest.TestCase):
    """B01: empty list deletes, invalid payloads are 400, never fake-ok."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cache = root / "cache"
        self.parsed = root / "parsed"
        self.cache.mkdir()
        self.parsed.mkdir()
        patcher = mock.patch.multiple(
            server, SPAWNS_CACHE_DIR=self.cache, SPAWNS_PARSED_DIR=self.parsed)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_empty_list_writes_empty_file_and_wins_over_base(self):
        # Parsed base file has spawns; saving [] must override it.
        (self.parsed / "l01_escape_spawns.json").write_text(
            json.dumps([{"id": "base1"}]), encoding="utf-8")
        (self.parsed / "l01_escape_patrols.json").write_text("[]", encoding="utf-8")

        status, data = call("POST", "/api/save_spawns",
                            {"level": "l01_escape", "spawns": []})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["count"], 0)
        saved = json.loads(
            (self.cache / "l01_escape_spawns.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, [])

        status, data = call("GET", "/api/level_spawns/l01_escape")
        self.assertEqual(status, 200)
        self.assertEqual(data["spawns"], [],
                         "deleted spawns must not resurrect from the base file")

    def test_nonempty_list_roundtrip(self):
        status, data = call("POST", "/api/save_spawns",
                            {"level": "l02_garbage", "spawns": [{"id": "a"}]})
        self.assertEqual((status, data["count"]), (200, 1))
        status, data = call("GET", "/api/level_spawns/l02_garbage")
        self.assertEqual(data["spawns"], [{"id": "a"}])

    def test_invalid_payloads_are_400(self):
        for body in (
            {"level": "l01_escape", "spawns": "not-a-list"},
            {"level": "l01_escape", "spawns": {"id": 1}},
            {"level": "l01_escape"},                      # spawns missing
            {"spawns": []},                               # level missing
            {"level": "", "spawns": []},                  # level empty
            {"level": "   ", "spawns": []},               # level blank
            {"level": 42, "spawns": []},                  # level not a string
        ):
            with self.subTest(body=body):
                status, data = call("POST", "/api/save_spawns", body)
                self.assertEqual(status, 400)
                self.assertFalse(data["ok"])


class QuestsSaveRouteTests(unittest.TestCase):
    """B03: POST /api/quests/save exists and maps to save_quest_and_text."""

    def test_dialog_phrase_payload_reaches_save_handler(self):
        seen = {}

        def fake_save(payload):
            seen.update(payload)
            return {"ok": True, "task_id": payload.get("task_id")}

        stub = SimpleNamespace(save_quest_and_text=fake_save)
        with mock.patch.object(server, "quest_logic_service", stub):
            status, data = call("POST", "/api/quests/save", {
                "id": "phr_1",
                "task_id": "some_dialog:1",
                "title_id": "some_dialog_1",
                "descr_id": "some_dialog_1",
                "descr_text": "Hello, stalker.",
                "descr_ru": "Привет, сталкер.",
            })
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(seen["task_id"], "some_dialog:1")
        self.assertEqual(seen["descr_text"], "Hello, stalker.")

    def test_empty_payload_is_400_not_fake_ok(self):
        stub = SimpleNamespace(
            save_quest_and_text=lambda payload: {"ok": True})
        with mock.patch.object(server, "quest_logic_service", stub):
            status, data = call("POST", "/api/quests/save", {})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])

    def test_handler_failure_is_not_200(self):
        stub = SimpleNamespace(save_quest_and_text=lambda payload: {
            "ok": False, "error": "disk full"})
        with mock.patch.object(server, "quest_logic_service", stub):
            status, data = call("POST", "/api/quests/save",
                                {"task_id": "dlg:0"})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])


class QueryParsingTests(unittest.TestCase):
    """B13: bad numbers in the query string are 400, never 500."""

    def test_bad_int_params(self):
        for path in (
            "/api/console_logs?since_id=abc",
            "/api/console_logs?since_id=1.5",
            "/api/level_ai/l01_escape?max_nodes=many",
            "/api/level_details/l01_escape?max_instances=xyz",
            "/api/ogf_list?limit=lots",
            "/api/ltx_list?limit=1e3",
        ):
            with self.subTest(path=path):
                status, data = call("GET", path)
                self.assertEqual(status, 400)
                self.assertFalse(data["ok"])
                self.assertEqual(data["code"], "BAD_PARAM")

    def test_bad_float_params(self):
        for path in (
            "/api/nearest_ai_node/l01_escape?x=abc&y=1&z=2",
            "/api/nearest_ai_node/l01_escape?x=1&y=nan&z=2",
            "/api/nearest_ai_node/l01_escape?x=1&y=2&z=inf",
        ):
            with self.subTest(path=path):
                status, data = call("GET", path)
                self.assertEqual(status, 400)
                self.assertEqual(data["code"], "BAD_PARAM")

    def test_good_params_still_work(self):
        status, data = call("GET", "/api/console_logs?since_id=0")
        self.assertEqual(status, 200)
        self.assertIn("logs", data)


class ListEndpointTests(unittest.TestCase):
    """B12: total = hit count, limit clamped, truncated flag present."""

    def setUp(self):
        ogf = [f"dynamics/item_{i}.ogf" for i in range(10)] + \
              ["actors/stalker.ogf"]
        ltx = [f"misc/task/tm_{i}.ltx" for i in range(4)] + ["system.ltx"]
        patcher = mock.patch.multiple(server, OGF_FILES=ogf, LTX_FILES=ltx)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_ogf_total_is_hits_not_catalog_size(self):
        status, data = call("GET", "/api/ogf_list?q=item_&limit=3")
        self.assertEqual(status, 200)
        self.assertEqual(data["total"], 10)
        self.assertEqual(len(data["matches"]), 3)
        self.assertEqual(data["returned"], 3)
        self.assertTrue(data["truncated"])

    def test_ltx_total_and_not_truncated(self):
        status, data = call("GET", "/api/ltx_list?q=tm_&limit=250")
        self.assertEqual(status, 200)
        self.assertEqual(data["total"], 4)
        self.assertEqual(len(data["matches"]), 4)
        self.assertFalse(data["truncated"])

    def test_nonpositive_limit_falls_back_to_default(self):
        for limit in ("0", "-5"):
            with self.subTest(limit=limit):
                status, data = call(
                    "GET", f"/api/ogf_list?q=item_&limit={limit}")
                self.assertEqual(status, 200)
                self.assertEqual(data["limit"], 300)
                self.assertEqual(len(data["matches"]), 10)
                self.assertFalse(data["truncated"])


class SaveParticleTests(unittest.TestCase):
    """B15: save_particle without a name is 400, not ok:true."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(
            server, "INDEX_DIR", Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_missing_or_empty_name_is_400(self):
        for body in ({}, {"name": ""}, {"name": "   "}, {"name": 7}):
            with self.subTest(body=body):
                status, data = call("POST", "/api/save_particle", body)
                self.assertEqual(status, 400)
                self.assertFalse(data["ok"])

    def test_named_particle_is_saved(self):
        status, data = call("POST", "/api/save_particle",
                            {"name": "test_fx", "count": 5})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        saved = json.loads((Path(self.tmp.name) /
                            "particles_custom.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["test_fx"]["count"], 5)


class FrontendStaticTests(unittest.TestCase):
    """B03/B10/B25 frontend halves (no JS runtime in unittest)."""

    def _read(self, name):
        return (REPO / "frontend" / name).read_text(encoding="utf-8")

    def test_dialog_save_checks_response_and_shows_error(self):
        # The dialog save handler moved to the extracted dialog module;
        # the shell only dispatches to it.
        src = self._read("modules/quest_graph_inspector_dialog.js")
        self.assertIn('fetch("/api/quests/dialog/save"', src)
        self.assertIn("Save failed:", src)
        shell = self._read("modules/quest_graph_inspector_quest.js")
        self.assertIn("renderDialogPhraseInspector(n)", shell)
        self.assertIn("bindDialogPhraseInspectorEvents(n)", shell)

    def test_item_cloner_offers_only_valid_templates(self):
        src = self._read("modules/studio_segment_nav_cloner.js")
        self.assertNotIn("'detector_elite'", src)
        self.assertIn("/api/quests/item_templates", src)
        for tid in ("safe_container", "box_black", "box_toolkit_3",
                    "notes_writing_book_2", "item_merger"):
            self.assertIn(tid, src)

    def test_autosave_badge_checks_response(self):
        mod = self._read("modules/autosave_ui.js")
        src = read_v010_alpha_js()
        # The badge/gate logic now lives in the extracted module (M2.3 slice 12).
        self.assertIn("autosave_error", mod)
        self.assertIn("if (!res.ok)", mod)
        self.assertIn("syncBadgeUI(null, true)", mod)
        # v010 delegates to the module instead of carrying inline logic.
        self.assertIn("window.createStudioAutosaveUI(", src)
        self.assertIn("window.studioAutosaveUI.runAutosaveNow()", src)


if __name__ == "__main__":
    unittest.main()


class ServiceStatusMappingTests(unittest.TestCase):
    """B15/B16: service failures must not be HTTP 200."""

    def test_status_mapping(self):
        self.assertEqual(server._service_status({"ok": True}), 200)
        self.assertEqual(server._service_status({"nodes": []}), 200)
        self.assertEqual(server._service_status("nope"), 200)
        self.assertEqual(
            server._service_status({"ok": False, "code": "PROJECT_EXISTS",
                                    "http_status": 409}), 409)
        self.assertEqual(
            server._service_status({"ok": False, "code": "DIALOG_NOT_FOUND"}), 404)
        self.assertEqual(
            server._service_status({"ok": False, "code": "PROJECT_NOT_ACTIVE"}), 409)
        self.assertEqual(
            server._service_status({"ok": False, "code": "NOTHING_SAVED"}), 400)
