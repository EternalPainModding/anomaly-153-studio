"""Paket I: editor search/groups + 3D-inspector quest binding +
info-portion simulation playthrough + disconnect token retraction.

Backend: simulation fixpoint in validate_quest_or_dialog_graph and
the persisted `group` field on placed objects.  Frontend pure logic
(wire compile/retract provenance, placed search/groups) runs under
Node (tests/quest_wire_node_test.js), not string matching; the
remaining frontend checks only pin the wiring into the tabs.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import quest_pin_schema as pins  # noqa: E402
import v010_core_service as v010  # noqa: E402


def validate(nodes, **kw):
    payload = {"nodes": nodes, "edges": [], "placed_objects": []}
    payload.update(kw)
    return v010.validate_quest_or_dialog_graph(payload)


def sim(nodes, **kw):
    return validate(nodes, **kw)["simulation"]


class TestSimulationPlaythrough(unittest.TestCase):
    def test_chain_fires_in_order_with_grants(self):
        s = sim([
            {"id": "a", "custom": True, "on_complete": "+a_done"},
            {"id": "b", "custom": True, "cond_0": "{+a_done} complete",
             "on_complete": "+b_done"},
            {"id": "c", "custom": True, "cond_0": "{+b_done} complete"},
        ])
        self.assertEqual(s["fired"], ["a", "b", "c"])
        self.assertEqual(s["blocked"], [])
        self.assertTrue(s["complete"])
        steps = {p["node_id"]: p for p in s["playthrough"]}
        self.assertEqual(steps["b"]["step"], 2)
        self.assertEqual(steps["b"]["waits_for"], ["a_done"])
        self.assertEqual(steps["b"]["produces"], ["b_done"])
        self.assertEqual(steps["b"]["granted_before"], ["a_done"])

    def test_external_info_blocks_strictly_and_assumption_is_labelled(self):
        nodes = [
            {"id": "a", "custom": True, "cond_0": "{+ext_info} complete",
             "on_complete": "+a_done"},
            {"id": "b", "custom": True, "cond_0": "{+a_done} complete"},
        ]
        s = sim(nodes)
        self.assertEqual(s["fired"], [])
        self.assertEqual(s["blocked"], ["a", "b"])
        steps = {p["node_id"]: p for p in s["playthrough"]}
        self.assertEqual(steps["a"]["status"], "blocked_external")
        self.assertEqual(steps["a"]["external_waiting"], ["ext_info"])
        # b waits for an in-graph producer that is itself blocked.
        self.assertEqual(steps["b"]["status"], "blocked")
        self.assertEqual(steps["b"]["waiting_producers"],
                         {"a_done": ["a"]})
        self.assertEqual(s["external_infos"], ["ext_info"])
        self.assertFalse(s["assume_external"])

        s2 = sim(nodes, simulation_assume_external=True)
        self.assertEqual(s2["fired"], ["a", "b"])
        self.assertTrue(s2["complete"])
        self.assertTrue(s2["assume_external"])
        self.assertIn("ext_info", s2["granted_infos"])

    def test_info_cycle_blocks_both_with_producers(self):
        s = sim([
            {"id": "a", "custom": True, "cond_0": "{+b_done} complete",
             "on_complete": "+a_done"},
            {"id": "b", "custom": True, "cond_0": "{+a_done} complete",
             "on_complete": "+b_done"},
        ])
        self.assertEqual(s["fired"], [])
        self.assertEqual(sorted(s["blocked"]), ["a", "b"])
        steps = {p["node_id"]: p for p in s["playthrough"]}
        self.assertEqual(steps["a"]["waiting_producers"],
                         {"b_done": ["b"]})

    def test_negative_gate_fires_before_producer(self):
        s = sim([
            {"id": "a", "custom": True, "on_complete": "+a_done"},
            {"id": "e", "custom": True, "cond_0": "{-a_done} complete"},
        ])
        self.assertEqual(s["fired"], ["e", "a"])
        self.assertTrue(s["complete"])

    def test_negative_gate_blocked_when_info_already_external_assumed(self):
        s = sim([
            {"id": "e", "custom": True, "cond_0": "{-ext_info} complete"},
            {"id": "a", "custom": True, "cond_0": "{+ext_info} complete"},
        ], simulation_assume_external=True)
        steps = {p["node_id"]: p for p in s["playthrough"]}
        self.assertEqual(steps["e"]["status"], "blocked")
        self.assertEqual(steps["e"]["blocked_by_negative"], ["ext_info"])
        self.assertEqual(s["fired"], ["a"])

    def test_self_wait_blocks(self):
        s = sim([{"id": "a", "custom": True,
                  "cond_0": "{+a_done} complete",
                  "on_complete": "+a_done"}])
        self.assertEqual(s["blocked"], ["a"])

    def test_legacy_simulation_keys_unchanged(self):
        s = sim([{"id": "a", "custom": True},
                 {"id": "b", "custom": True}])
        for key in ("order", "roots", "terminals", "cycle_nodes",
                    "steps"):
            self.assertIn(key, s)
        self.assertEqual(s["order"], ["a", "b"])

    def test_info_flow_reports_negative_consumers(self):
        flow = pins.info_portion_flow([
            {"id": "a", "cond_0": "{-x_done +y_done} complete"}])
        self.assertEqual(flow["consumed_negative"], {"x_done": ["a"]})
        self.assertEqual(flow["consumed"], {"y_done": ["a"]})

    def test_multi_info_group_all_consumers_seen(self):
        # "{+a_done +b_done}" -- only the first info carries the "{";
        # missing b_done would call the node fireable too early.
        s = sim([
            {"id": "a", "custom": True, "on_complete": "+a_done"},
            {"id": "c", "custom": True,
             "cond_0": "{+a_done +b_done} complete"},
        ])
        self.assertEqual(s["fired"], ["a"])
        steps = {p["node_id"]: p for p in s["playthrough"]}
        self.assertEqual(steps["c"]["status"], "blocked_external")
        self.assertEqual(steps["c"]["waiting_for"], ["b_done"])


class TestPlacedGroupPersistence(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = pathlib.Path(self._tmp.name)

        def patch(name, value):
            old = getattr(v010, name)
            setattr(v010, name, value)
            self.addCleanup(setattr, v010, name, old)

        patch("PROJECTS_DIR", root / "projects")
        patch("EXPORTS_DIR", root / "exports")
        patch("CURRENT_STATE", {
            "project": "default", "active_level": "l01_escape",
            "active_campaign": "tm_escape.ltx",
            "active_dialog": "inf_trader_buy_transitions",
            "placed_objects": [], "quest_edits": {},
            "dialog_edits": {}, "updated_at": "",
        })
        patch("UNDO_STACK", [])
        patch("REDO_STACK", [])

    def _place(self, **kw):
        body = {"op": "place", "section": "quest_case_01",
                "x": 1.0, "y": 2.0, "z": 3.0, "level": "promzona"}
        body.update(kw)
        return v010.handle_placement_action(body)

    def test_group_persisted_on_place_and_update(self):
        res = self._place(group="Promzone Base")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["group"], "Promzone Base")
        oid = res["object"]["id"]
        listed = v010.handle_placement_action(
            {"op": "list", "level": "promzona"})
        self.assertEqual(listed["objects"][0]["group"], "Promzone Base")

        res2 = v010.handle_placement_action(
            {"op": "update", "id": oid, "level": "promzona",
             "group": "Station"})
        self.assertTrue(res2["ok"] and res2["changed"], res2)
        self.assertEqual(
            v010.CURRENT_STATE["placed_objects"][0]["group"], "Station")

        res3 = v010.handle_placement_action(
            {"op": "update", "id": oid, "level": "promzona",
             "group": ""})
        self.assertTrue(res3["ok"], res3)
        self.assertEqual(
            v010.CURRENT_STATE["placed_objects"][0]["group"], "")

    def test_place_without_group_defaults_ungrouped(self):
        res = self._place()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["group"], "")

    def test_invalid_group_rejected_without_mutation(self):
        for body in ({"group": 42}, {"group": "x" * 65}):
            res = self._place(**body)
            self.assertFalse(res["ok"], body)
        self.assertEqual(v010.CURRENT_STATE["placed_objects"], [])
        placed = self._place(group="Base")
        oid = placed["object"]["id"]
        v010.UNDO_STACK.clear()
        res = v010.handle_placement_action(
            {"op": "update", "id": oid, "group": "y" * 65})
        self.assertFalse(res["ok"])
        self.assertEqual(
            v010.CURRENT_STATE["placed_objects"][0]["group"], "Base")
        self.assertEqual(v010.UNDO_STACK, [])


class TestFrontendWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = (ROOT / "frontend" / "index.html").read_text(
            encoding="utf-8", errors="replace")
        cls.pro = (ROOT / "frontend" / "studio_pro_tabs.js").read_text(
            encoding="utf-8", errors="replace")
        cls.v010js = (ROOT / "frontend" / "studio_v010_alpha.js").read_text(
            encoding="utf-8", errors="replace")

    def test_wire_module_loaded_before_tabs(self):
        self.assertIn("studio_quest_wire.js", self.index)
        self.assertLess(self.index.index("studio_quest_wire.js"),
                        self.index.index("studio_pro_tabs.js"))

    def test_disconnect_retracts_via_module(self):
        self.assertIn("compileWire", self.pro)
        self.assertIn("retractWires", self.pro)
        self.assertIn("edge.compiled", self.pro)
        self.assertIn("removeBlueprintEdges", self.pro)

    def test_simulation_playthrough_ui(self):
        self.assertIn("Simulation playthrough", self.pro)
        self.assertIn("qSimAssumeExternal", self.pro)
        self.assertIn("simulation_assume_external", self.pro)
        self.assertIn("blocked_external", self.pro)

    def test_3d_search_groups_binding_ui(self):
        for token in ("inpPlacedSearch", "selPlacedGroupFilter",
                      "chkPlacedHideFiltered", "inpPlacedGroup",
                      "btnSetPlacedGroup", "placedQuestBindBox",
                      "selBindQuestNode", "btnBindQuestToSelected",
                      "filterPlacedObjects", "refreshPlacedQuestBinding",
                      "bindSelectedObjectToQuest"):
            self.assertIn(token, self.v010js)
        for token in ("questNodesBoundTo", "questNodesForBinding",
                      "bindQuestNodeToObject", "openQuestNodeInQuestTab",
                      "applyQuestBinding"):
            self.assertIn(token, self.pro)

    def test_spawn_search_multi_token(self):
        self.assertIn("story_id", self.index)
        self.assertIn("tokens.every", self.index)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestQuestWireNodeLogic(unittest.TestCase):
    def test_node_suite(self):
        res = subprocess.run(
            ["node", str(ROOT / "tests" / "quest_wire_node_test.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("checks passed", res.stdout)


if __name__ == "__main__":
    unittest.main()
