"""R1 bug hunt: autosave graph store key/identity consistency.

The graphs mapping is keyed ``"<kind>:<graph_id>"``.  The loader treats a
key/identity mismatch as corruption (graph_persistence.extract_entry
appends "stored graph identity ... does not match its key"), so the
writer must reject the same inconsistency instead of persisting an entry
that can never be loaded cleanly.
"""
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import graph_persistence  # noqa: E402
import graph_store_validation  # noqa: E402
import settings_service  # noqa: E402
import v010_core_service as v010  # noqa: E402

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


def entry(kind: str, graph_id: str) -> dict:
    return {
        "kind": kind,
        "graph_id": graph_id,
        "nodes": [{"id": "a", "x": 0, "y": 0, "cond_0": "complete"}],
        "edges": [],
    }


def invalid_entry(graph_id: str = "custom") -> dict:
    bad = entry("quest", graph_id)
    bad["nodes"] = [{"id": "a"}, {"id": "a"}]
    return bad


class GraphStoreValidationHelperTests(unittest.TestCase):
    def test_non_dict_mapping(self):
        self.assertEqual(
            graph_store_validation.validate_graphs_mapping([], 10),
            ["'graphs' must be an object"])

    def test_mapping_too_large(self):
        graphs = {f"quest:g{i}": entry("quest", f"g{i}") for i in range(11)}
        problems = graph_store_validation.validate_graphs_mapping(graphs, 10)
        self.assertEqual(len(problems), 1)
        self.assertIn("limit 10", problems[0])

    def test_identity_and_entry_problems_reported(self):
        graphs = {
            "quest:custom": entry("quest", "other"),
            "quest:bad": invalid_entry("bad"),
        }
        problems = graph_store_validation.validate_graphs_mapping(graphs, 100)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("identity" in p for p in problems))
        self.assertTrue(any("duplicate node id" in p for p in problems))

    def test_cap_counts_prior_problems(self):
        graphs = {f"quest:g{i}": invalid_entry(f"g{i}") for i in range(60)}
        problems = graph_store_validation.validate_graphs_mapping(
            graphs, 1000, already=49)
        self.assertEqual(len(problems), 2)  # one entry + omission
        self.assertIn("omitted", problems[-1])

    def test_clean_mapping_has_no_problems(self):
        graphs = {f"quest:g{i}": entry("quest", f"g{i}") for i in range(60)}
        self.assertEqual(
            graph_store_validation.validate_graphs_mapping(graphs, 1000), [])


class GraphStoreKeyIdentityTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        import project_service
        patch(project_service, "PROJECTS_DIR", self.root / "projects")
        patch_shared_autosave_globals(patch, self.root)
        patch(settings_service, "PROJECTS_DIR", self.root / "projects")
        patch(settings_service, "SETTINGS_FILE",
              self.root / "config" / "studio_settings.local.json")
        patch(settings_service, "SETTINGS_TEMPLATE_FILE",
              self.root / "config" / "studio_settings.json")
        patch(settings_service, "ADDONS_INPUT_DIR",
              self.root / "addons_input")
        patch(settings_service, "EXPORTS_DIR", self.root / "exports")
        patch(settings_service, "ensure_dirs", lambda: None)
        patch(settings_service, "auto_detect_paths", lambda: {
            "anomaly_path": "", "mo2_path": "",
            "addons_input_path": "", "mods_output_path": "",
        })
        defaults = dict(settings_service.DEFAULT_SETTINGS)
        defaults["addons_input_path"] = str(self.root / "addons_input")
        defaults["mods_output_path"] = str(self.root / "exports")
        patch(settings_service, "DEFAULT_SETTINGS", defaults)

    def test_loader_reports_key_identity_mismatch_as_corrupt(self):
        # Documents the loader contract this writer must respect.
        state = {"graphs": {"quest:custom": entry("quest", "other")}}
        _, problems = graph_persistence.extract_entry(
            state, "quest", "custom")
        self.assertTrue(problems)
        self.assertTrue(any("does not match its key" in p for p in problems))

    def test_save_autosave_rejects_key_identity_mismatch(self):
        res = v010.save_autosave_payload({
            "record_undo": False,
            "graphs": {"quest:custom": entry("quest", "other")},
        })
        self.assertFalse(res["ok"], res)
        reported = " ".join(
            [str(res.get("error", ""))] + [str(p) for p in res.get("problems", [])])
        self.assertTrue(
            any("key" in p or "identity" in p for p in [reported]),
            res)
        # Nothing was persisted: the corrupt entry must not reach the store.
        self.assertEqual(v010.CURRENT_STATE.get("graphs"), {})

    def test_save_autosave_accepts_matching_key(self):
        res = v010.save_autosave_payload({
            "record_undo": False,
            "graphs": {"quest:custom": entry("quest", "custom")},
        })
        self.assertTrue(res["ok"], res)
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertTrue(loaded["ok"], loaded)
        self.assertTrue(loaded["found"])
        self.assertEqual(loaded["graph"]["graph_id"], "custom")


if __name__ == "__main__":
    unittest.main()