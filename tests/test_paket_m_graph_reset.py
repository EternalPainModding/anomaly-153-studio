from pro_tabs_sources import read_pro_tabs_js
"""Paket M: graph reset to fresh config + custom-graph selection.

A persisted campaign/dialog/custom graph always won on load (Paket L)
with no way back short of hand-editing state_latest.json, and
quest:custom was unreachable once a base installation was mounted
(only campaigns were listed).  Reset must be explicit (confirm),
remove exactly one identity, keep the .bak backup + backend undo,
handle corrupt entries as the recovery path, and be an honest no-op
when nothing is saved.  Fixtures are synthetic; state is redirected
to a temp dir.
"""
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import v010_core_service as v010  # noqa: E402

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


def graph_payload(graph_id, node_id="a"):
    return {
        "kind": "quest", "graph_id": graph_id,
        "layout_mode": "serpentine", "selected_id": node_id,
        "nodes": [{"id": node_id, "x": 48, "y": 48,
                   "cond_0": "complete", "on_complete": ""}],
        "edges": [],
    }


class IsolatedResetTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        patch_shared_autosave_globals(
            patch, self.root,
            extra_state={"quest_edits": {"kept": {"id": "kept"}}})

    def state_file(self, project="default"):
        return (self.root / "projects" / project / "autosave"
                / "state_latest.json")

    def read_state(self):
        return json.loads(self.state_file().read_text(encoding="utf-8"))


class GraphResetTests(IsolatedResetTestCase):
    def test_reset_requires_explicit_confirm(self):
        self.assertTrue(v010.save_graph_payload(
            graph_payload("tm_escape.ltx"))["ok"])
        for payload in (
                {"kind": "quest", "graph_id": "tm_escape.ltx"},
                {"kind": "quest", "graph_id": "tm_escape.ltx",
                 "confirm": False},
                {"kind": "quest", "graph_id": "tm_escape.ltx",
                 "confirm": "yes"}):
            res = v010.reset_graph_payload(payload)
            self.assertFalse(res["ok"], res)
            self.assertEqual(res["code"], "CONFIRM_REQUIRED")
        # Nothing removed, no undo snapshot consumed.
        self.assertTrue(v010.load_graph_payload(
            "quest", "tm_escape.ltx")["found"])
        self.assertEqual(v010.UNDO_STACK, [])

    def test_reset_removes_only_target_with_backup_and_undo(self):
        v010.save_graph_payload(graph_payload("tm_escape.ltx", "esc_a"))
        v010.save_graph_payload(graph_payload("custom", "my_a"))
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "tm_escape.ltx",
             "confirm": True})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["reset"])
        self.assertEqual(res["summary"]["node_count"], 1)
        self.assertEqual(res["backup"], "state_latest.json.bak")
        # Target gone (fresh config loads next), custom + edits kept.
        self.assertFalse(v010.load_graph_payload(
            "quest", "tm_escape.ltx")["found"])
        self.assertTrue(v010.load_graph_payload(
            "quest", "custom")["found"])
        state = self.read_state()
        self.assertNotIn("quest:tm_escape.ltx", state["graphs"])
        self.assertIn("quest:custom", state["graphs"])
        self.assertIn("kept", state["quest_edits"])
        # Previous state survives as .bak, with the removed graph.
        bak = self.state_file().with_name(
            self.state_file().name + ".bak")
        self.assertTrue(bak.is_file())
        bak_state = json.loads(bak.read_text(encoding="utf-8"))
        self.assertIn("quest:tm_escape.ltx", bak_state["graphs"])
        # Backend undo restores the removed graph.
        self.assertEqual(len(v010.UNDO_STACK), 1)
        undo = v010.perform_undo()
        self.assertTrue(undo["ok"], undo)
        self.assertTrue(v010.load_graph_payload(
            "quest", "tm_escape.ltx")["found"])

    def test_reset_without_saved_graph_is_honest_noop(self):
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "tm_escape.ltx",
             "confirm": True})
        self.assertTrue(res["ok"], res)
        self.assertFalse(res["reset"])
        self.assertFalse(res["found"])
        # No state file invented for a no-op.
        self.assertFalse(self.state_file().exists())
        self.assertEqual(v010.UNDO_STACK, [])

    def test_reset_corrupt_entry_is_recovery_path(self):
        v010.save_graph_payload(graph_payload("tm_escape.ltx"))
        # Corrupt the stored entry in memory + on disk (dangling wire).
        entry = v010.CURRENT_STATE["graphs"]["quest:tm_escape.ltx"]
        entry["edges"] = [{"from": "a", "to": "ghost"}]
        v010._persist_autosave()
        loaded = v010.load_graph_payload("quest", "tm_escape.ltx")
        self.assertFalse(loaded["ok"])
        self.assertEqual(loaded["code"], "CORRUPT_GRAPH_STATE")
        self.assertIn("Reset Graph", loaded["error"])
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "tm_escape.ltx",
             "confirm": True})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["reset"])
        self.assertIsNone(res["summary"])
        self.assertTrue(any("corrupt" in w for w in res["warnings"]))
        after = v010.load_graph_payload("quest", "tm_escape.ltx")
        self.assertTrue(after["ok"], after)
        self.assertFalse(after["found"])

    def test_reset_disk_only_entry(self):
        # Entry exists only in the state file (edited/written after
        # this process loaded its state): load sees it, reset must too.
        v010.save_graph_payload(graph_payload("custom", "disk_a"))
        v010.CURRENT_STATE["graphs"] = {}
        self.assertTrue(v010.load_graph_payload(
            "quest", "custom")["found"])
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "custom", "confirm": True})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["reset"])
        self.assertFalse(v010.load_graph_payload(
            "quest", "custom")["found"])

    def test_reset_corrupt_state_file_refused_untouched(self):
        self.state_file().parent.mkdir(parents=True)
        self.state_file().write_text("{not json", encoding="utf-8")
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "custom", "confirm": True})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "CORRUPT_GRAPH_STATE")
        self.assertEqual(
            self.state_file().read_text(encoding="utf-8"), "{not json")

    def test_reset_invalid_identity_and_project_guard(self):
        res = v010.reset_graph_payload(
            {"kind": "bogus", "graph_id": "x", "confirm": True})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "BAD_REQUEST")
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "  ", "confirm": True})
        self.assertFalse(res["ok"])
        v010.save_graph_payload(graph_payload("custom"))
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "custom", "confirm": True,
             "project": "other_project"})
        self.assertFalse(res["ok"], res)
        self.assertTrue(v010.load_graph_payload(
            "quest", "custom")["found"])

    def test_custom_and_campaign_graphs_coexist(self):
        # The custom graph stays saved/reachable next to campaigns;
        # resetting one never touches the other (selection is UI, the
        # identities are independent in the store).
        v010.save_graph_payload(graph_payload("tm_escape.ltx", "esc_a"))
        v010.save_graph_payload(graph_payload("custom", "my_a"))
        custom = v010.load_graph_payload("quest", "custom")
        self.assertEqual(custom["graph"]["nodes"][0]["id"], "my_a")
        res = v010.reset_graph_payload(
            {"kind": "quest", "graph_id": "custom", "confirm": True})
        self.assertTrue(res["reset"])
        self.assertTrue(v010.load_graph_payload(
            "quest", "tm_escape.ltx")["found"])

    def test_reset_dialog_graph(self):
        payload = graph_payload("dm_test")
        payload["kind"] = "dialog"
        v010.save_graph_payload(payload)
        res = v010.reset_graph_payload(
            {"kind": "dialog", "graph_id": "dm_test", "confirm": True})
        self.assertTrue(res["ok"] and res["reset"], res)
        self.assertFalse(v010.load_graph_payload(
            "dialog", "dm_test")["found"])


class FrontendWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read_pro_tabs_js()
        # The guarded POST table and the reset endpoint live in the handler
        # module; server.py is the thin shell that re-exports it.
        cls.server = (ROOT / "backend" / "server_handler.py").read_text(
            encoding="utf-8")
        cls.server_shell = (ROOT / "backend" / "server.py").read_text(
            encoding="utf-8")

    def test_reset_ui_wired(self):
        pers = (ROOT / "frontend" / "modules" / "quest_graph_persistence.js"
                ).read_text(encoding="utf-8")
        # HTML buttons + modal stay in the monolith (thin shell keeps the
        # window aliases for confirmGraphReset/openGraphResetConfirm).
        for needle in ('id="btnResetGraph"', 'id="qGraphResetModal"',
                       'id="btnGraphResetConfirm"',
                       'id="btnGraphResetCancel"',
                       "openGraphResetConfirm", "confirmGraphReset"):
            self.assertIn(needle, self.js)
        # Reset endpoint, confirm flag and .bak backup now live in the
        # persistence module.
        for needle in ("/api/quests/graph/reset", "confirm: true",
                       "state_latest.json.bak"):
            self.assertIn(needle, pers)
        self.assertIn('"/api/quests/graph/reset"', self.server)
        # Guarded like other mutations (project-generation check).
        self.assertIn('"/api/quests/graph", "/api/quests/graph/reset"',
                      self.server)
        # The thin shell re-exports the handler that owns the endpoint.
        self.assertIn("from server_handler import StudioRequestHandler",
                      self.server_shell)

    def test_custom_graph_selectable(self):
        ov = (ROOT / "frontend" / "modules" / "quest_graph_overview.js"
              ).read_text(encoding="utf-8")
        self.assertIn('<option value="custom" title="Custom graph (your own nodes, no campaign)">Custom graph (no campaign)</option>', ov)
        self.assertIn("Custom graph (your own nodes, no campaign)", ov)
        self.assertIn("loadCustomGraph", self.js)
        self.assertIn('e.target.value === "custom"', self.js)

    def test_reset_disarms_persistence_before_removal(self):
        # The old canvas must never re-save itself after the reset:
        # confirmGraphReset disarms before POSTing and loads fresh
        # (not via the restore path) afterwards.
        pers = (ROOT / "frontend" / "modules" / "quest_graph_persistence.js"
                ).read_text(encoding="utf-8")
        body = pers.split("async function confirmGraphReset()")[1]
        body = body.split("export function renameGraphNode")[0]
        self.assertLess(body.index("_graphPersistReady = false"),
                        body.index("/api/quests/graph/reset"))
        self.assertIn("loadFreshCampaignGraph", body)
        self.assertIn("loadFreshDialogGraph", body)
        self.assertNotIn("restorePersistedGraph", body)


if __name__ == "__main__":
    unittest.main()
