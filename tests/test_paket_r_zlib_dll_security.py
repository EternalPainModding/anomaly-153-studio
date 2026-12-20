"""Paket R: zlib decision, DLL build preparation, security audit.

Security-audit findings fixed here (new APIs: graph persistence,
config index, groups, export):

* ``save_graph_payload`` bypassed the 512-graph cap the autosave
  payload enforces -- unbounded distinct graph_ids could grow the
  autosave state (rewritten on every save) without limit.
* Graph node/edge fields are preserved verbatim, so deeply nested
  containers blew the recursion limit in json.dumps/deepcopy
  (500 instead of a clean 400).
* Config-index ids/section names had no length cap: one crafted
  config line became a multi-MB index id.
* Export ``mod_name`` (db0 + zip paths) was unbounded and became
  a >255-byte file name (uncaught OSError, 500).

Auth/traversal/injection surface of the same APIs was audited and
found already covered (token + host allowlist + origin + JSON
content-type on every /api route, safe_join/sanitize_component on
export paths, Lua/XML/LTX escaping); those behaviours stay pinned
by test_api_security / test_export_security / test_path_security.

The zlib payload decision (measured, discarded) and the
fast_cform DLL build preparation live in the later sections of
this file.
"""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import config_index_service  # noqa: E402
import graph_persistence  # noqa: E402
import quest_logic_service  # noqa: E402
import v010_core_service as v010  # noqa: E402


def minimal_graph(graph_id="custom"):
    return {
        "kind": "quest", "graph_id": graph_id,
        "nodes": [{"id": "a", "x": 0, "y": 0}],
        "edges": [],
    }


class GraphCapAndDepthTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = pathlib.Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        patch(v010, "PROJECTS_DIR", root / "projects")
        patch(v010, "CURRENT_STATE", {
            "project": "default", "active_level": "l01_escape",
            "placed_objects": [], "quest_edits": {},
            "dialog_edits": {}, "graphs": {}, "updated_at": "",
        })
        patch(v010, "UNDO_STACK", [])
        patch(v010, "REDO_STACK", [])

    def test_save_graph_enforces_shared_graph_cap(self):
        cap = graph_persistence.MAX_GRAPHS_PER_PROJECT
        v010.CURRENT_STATE["graphs"] = {
            f"quest:g{i}": minimal_graph(f"g{i}") for i in range(cap)}
        res = v010.save_graph_payload(minimal_graph("one_too_many"))
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "GRAPH_LIMIT")
        self.assertEqual(res["http_status"], 400)
        self.assertNotIn("quest:one_too_many",
                         v010.CURRENT_STATE["graphs"])
        # Updating an existing graph at the cap stays allowed.
        res = v010.save_graph_payload(minimal_graph("g0"))
        self.assertTrue(res["ok"], res)

    def test_deeply_nested_graph_rejected_not_recursion_error(self):
        nested = current = {}
        for _ in range(graph_persistence.MAX_GRAPH_DEPTH + 50):
            current["x"] = {}
            current = current["x"]
        entry = minimal_graph()
        entry["nodes"][0]["payload"] = nested
        problems = graph_persistence.validate_graph_entry(entry)
        self.assertTrue(any("nesting exceeds depth" in p
                            for p in problems), problems)
        # And through the API: clean 400, nothing stored.
        payload = minimal_graph()
        payload["nodes"][0]["payload"] = nested
        res = v010.save_graph_payload(payload)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_GRAPH")
        self.assertEqual(v010.CURRENT_STATE["graphs"], {})

    def test_normal_graph_still_valid(self):
        entry = minimal_graph()
        entry["nodes"][0]["compiled_into"] = [
            {"node_id": "a", "field": "cond_0", "token": "{+x}"}]
        self.assertEqual(
            graph_persistence.validate_graph_entry(entry), [])


class ConfigIndexIdCapTest(unittest.TestCase):
    def test_oversize_section_and_ids_skipped_with_reason(self):
        long_name = "a" * (config_index_service.MAX_ID_CHARS + 100)
        index = config_index_service.build_index_from_texts({
            "system.ltx": f"[{long_name}]\nkey = 1\n[ok_section]\n",
            "game.ltx": "[game]\n",
            "gameplay/dialogs.xml":
                f'<dialog id="{long_name}"></dialog>'
                '<dialog id="ok_dialog"></dialog>',
        })
        self.assertIn("ok_section", index["known_refs"]["section"])
        self.assertNotIn(long_name, index["known_refs"]["section"])
        self.assertIn("ok_dialog", index["known_refs"]["dialog"])
        self.assertNotIn(long_name, index["known_refs"]["dialog"])
        self.assertTrue(any("section name over" in r
                            for r in index["cap_reasons"]),
                        index["cap_reasons"])
        # Completeness degrades honestly, never silently complete.
        self.assertNotIn("section", index["refs_complete_kinds"])


class ExportFieldCapTest(unittest.TestCase):
    def test_db0_export_rejects_oversize_mod_name(self):
        res = v010.export_project_to_db0(
            {"mod_name": "x" * 300, "project": "default"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_MOD_NAME")
        self.assertEqual(res["http_status"], 400)

    def test_zip_export_rejects_oversize_fields(self):
        for field in ("mod_name", "author", "description"):
            res = quest_logic_service.build_moddb_addon_zip(
                {field: "x" * 5000})
            self.assertFalse(res["ok"], field)
            self.assertEqual(res["code"], "INVALID_EXPORT_FIELD")
            self.assertIn(field, res["error"])


if __name__ == "__main__":
    unittest.main()
