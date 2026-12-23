"""Paket L: whole-graph persistence + export project gate.

Graph round-trip (node kinds, positions, typed wires, compiled_into
provenance) through the project autosave state, reload after a
simulated restart, backwards compatibility with pre-Paket-L states,
honest corruption errors (nothing silently dropped/overwritten),
project isolation, the 22-node Promzone base, and /api/export_db0
refusing unknown projects instead of creating + exporting empty.

Fixtures are synthetic; all state is redirected to a temp dir.
"""
import copy
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import graph_persistence  # noqa: E402
import project_service  # noqa: E402
import promzone_base_service as promzone  # noqa: E402
import settings_service  # noqa: E402
import v010_core_service as v010  # noqa: E402


def ev(a, b):
    return {"from": a, "to": b, "pin_type": "event",
            "from_pin": "event_out", "to_pin": "event_in"}


def chain_payload():
    """quest a -> condition c -> action x -> quest b, compiled."""
    return {
        "kind": "quest", "graph_id": "custom",
        "layout_mode": "serpentine", "selected_id": "c",
        "nodes": [
            {"id": "a", "x": 48, "y": 48, "cond_0": "complete",
             "on_complete": "%=give_task(b)% +a_done +gate_open",
             "compiled_into": [
                 {"node_id": "b", "field": "cond_0",
                  "token": "{+a_done}", "added": True}]},
            {"id": "c", "node_kind": "condition", "custom": True,
             "x": 360, "y": 48,
             "condition_expr": "{=actor_has_item(medkit)}",
             "compiled_into": [
                 {"node_id": "b", "field": "cond_0",
                  "token": "{=actor_has_item(medkit)}", "added": True}]},
            {"id": "x", "node_kind": "action", "custom": True,
             "x": 672, "y": 48,
             "action_expr": "%=give_task(b)% +gate_open",
             "compiled_into": [
                 {"node_id": "a", "field": "on_complete",
                  "token": "%=give_task(b)%", "added": True},
                 {"node_id": "a", "field": "on_complete",
                  "token": "+gate_open", "added": True}]},
            {"id": "b", "x": 984, "y": 48,
             "cond_0": "{+a_done} {=actor_has_item(medkit)} complete",
             "on_complete": ""},
        ],
        "edges": [ev("a", "c"), ev("c", "x"), ev("x", "b"),
                  {"from": "c", "to": "b", "pin_type": "condition",
                   "from_pin": "condition_out",
                   "to_pin": "condition_in"}],
    }


class IsolatedGraphTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        patch(project_service, "PROJECTS_DIR", self.root / "projects")
        patch(v010, "PROJECTS_DIR", self.root / "projects")
        patch(v010, "EXPORTS_DIR", self.root / "exports")
        patch(v010, "CURRENT_STATE", {
            "project": "default", "active_level": "l01_escape",
            "active_campaign": "tm_escape.ltx",
            "active_dialog": "inf_trader_buy_transitions",
            "placed_objects": [], "quest_edits": {},
            "dialog_edits": {}, "graphs": {}, "updated_at": "",
        })
        patch(v010, "UNDO_STACK", [])
        patch(v010, "REDO_STACK", [])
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

    def state_file(self, project="default"):
        return (self.root / "projects" / project / "autosave"
                / "state_latest.json")


class GraphRoundTripTests(IsolatedGraphTestCase):
    def test_kind_chain_roundtrip_with_provenance_and_positions(self):
        payload = chain_payload()
        payload["nodes"][0]["pins"] = [{"id": "event_out"}]  # derived
        res = v010.save_graph_payload(payload)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["summary"]["node_kinds"],
                         {"quest": 2, "condition": 1, "action": 1,
                          "dialog": 0})
        # On disk, inside the project autosave state.
        state = json.loads(self.state_file().read_text(encoding="utf-8"))
        entry = state["graphs"]["quest:custom"]
        self.assertEqual(entry["project"], "default")
        self.assertNotIn("pins", entry["nodes"][0])

        loaded = v010.load_graph_payload("quest", "custom")
        self.assertTrue(loaded["ok"], loaded)
        self.assertTrue(loaded["found"])
        graph = loaded["graph"]
        self.assertEqual([n["id"] for n in graph["nodes"]],
                         ["a", "c", "x", "b"])
        self.assertEqual(graph["selected_id"], "c")
        by_id = {n["id"]: n for n in graph["nodes"]}
        self.assertEqual(by_id["c"]["node_kind"], "condition")
        self.assertEqual(by_id["x"]["node_kind"], "action")
        self.assertEqual((by_id["x"]["x"], by_id["x"]["y"]), (672, 48))
        self.assertEqual(by_id["c"]["compiled_into"][0]["token"],
                         "{=actor_has_item(medkit)}")
        self.assertEqual(len(graph["edges"]), 4)
        self.assertEqual(graph["edges"][3]["pin_type"], "condition")
        # Restored graph still validates clean (no stale compile).
        validation = v010.validate_quest_or_dialog_graph(
            {"nodes": graph["nodes"], "edges": graph["edges"]})
        self.assertEqual(validation["error_count"], 0, validation)

    def test_reload_after_restart_and_backup(self):
        self.assertTrue(v010.save_graph_payload(chain_payload())["ok"])
        moved = chain_payload()
        moved["nodes"][1]["x"] = 384
        self.assertTrue(v010.save_graph_payload(moved)["ok"])
        # Previous autosave state survives as .bak (atomic + backup).
        backup = self.state_file().with_name(
            self.state_file().name + ".bak")
        self.assertTrue(backup.is_file())
        bak_entry = json.loads(
            backup.read_text(encoding="utf-8"))["graphs"]["quest:custom"]
        self.assertEqual(bak_entry["nodes"][1]["x"], 360)
        # Simulated restart: wipe memory, load state from disk.
        v010.CURRENT_STATE["graphs"] = {}
        v010.load_autosave_state("default", apply_to_current=True)
        self.assertIn("quest:custom", v010.CURRENT_STATE["graphs"])
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertEqual(loaded["graph"]["nodes"][1]["x"], 384)

    def test_dialog_graph_and_legacy_edge_migration(self):
        res = v010.save_graph_payload({
            "kind": "dialog", "graph_id": "dm_test",
            "nodes": [
                {"id": "phr_0", "x": 48, "y": 48, "title_text": "Hi"},
                {"id": "phr_1", "x": 360, "y": 48, "title_text": "Yo"},
            ],
            # Legacy untyped wire migrates to typed event pins.
            "edges": [{"from": "phr_0", "to": "phr_1", "label": "next"}],
        })
        self.assertTrue(res["ok"], res)
        edge = res["graph"]["edges"][0]
        self.assertEqual(edge["pin_type"], "event")
        self.assertEqual(edge["from_pin"], "event_out")
        self.assertEqual(edge["label"], "next")  # lossless
        loaded = v010.load_graph_payload("dialog", "dm_test")
        self.assertTrue(loaded["found"])
        self.assertEqual(len(loaded["graph"]["nodes"]), 2)

    def test_invalid_expr_is_wip_not_corruption(self):
        payload = chain_payload()
        payload["nodes"][1]["condition_expr"] = "not a gate"
        self.assertTrue(v010.save_graph_payload(payload)["ok"])
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertTrue(loaded["found"])
        self.assertEqual(loaded["graph"]["nodes"][1]["condition_expr"],
                         "not a gate")
        validation = v010.validate_quest_or_dialog_graph(
            {"nodes": loaded["graph"]["nodes"],
             "edges": loaded["graph"]["edges"]})
        self.assertIn("CONDITION_EXPR_INVALID",
                      [i["code"] for i in validation["issues"]])

    def test_promzone_base_graph_unchanged(self):
        graph = promzone.quest_dialog_graph()
        self.assertEqual(len(graph["nodes"]), 22)
        res = v010.save_graph_payload({
            "kind": "quest", "graph_id": "prom_station_base",
            "nodes": graph["nodes"], "edges": graph["edges"]})
        self.assertTrue(res["ok"], res)
        loaded = v010.load_graph_payload("quest", "prom_station_base")
        self.assertEqual(len(loaded["graph"]["nodes"]), 22)
        self.assertEqual(len(loaded["graph"]["edges"]),
                         len(graph["edges"]))
        validation = v010.validate_quest_or_dialog_graph(
            {"nodes": loaded["graph"]["nodes"],
             "edges": loaded["graph"]["edges"]})
        self.assertEqual(validation["error_count"], 0, validation)
        self.assertEqual(validation["warn_count"], 0, validation)


class GraphCorruptionTests(IsolatedGraphTestCase):
    def _write_state(self, state):
        path = self.state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
        return path

    def test_pre_paket_l_state_has_no_graph(self):
        self._write_state({"project": "default", "placed_objects": [],
                           "quest_edits": {}, "dialog_edits": {}})
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertTrue(loaded["ok"], loaded)
        self.assertFalse(loaded["found"])
        v010.CURRENT_STATE["graphs"] = {"quest:custom": {"stale": 1}}
        v010.load_autosave_state("default", apply_to_current=True)
        self.assertEqual(v010.CURRENT_STATE["graphs"], {})

    def test_corrupt_entry_is_honest_and_untouched(self):
        entry = graph_persistence.normalize_graph_entry(
            chain_payload(), project="default", updated_at="t")
        entry["edges"].append(ev("a", "ghost"))       # dangling wire
        entry["nodes"].append(dict(entry["nodes"][0]))  # duplicate id
        path = self._write_state(
            {"project": "default", "graphs": {"quest:custom": entry}})
        before = path.read_text(encoding="utf-8")
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertFalse(loaded["ok"])
        self.assertEqual(loaded["code"], "CORRUPT_GRAPH_STATE")
        self.assertTrue(any("ghost" in p for p in loaded["problems"]))
        self.assertTrue(any("duplicate" in p for p in loaded["problems"]))
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_corrupt_state_json_is_honest(self):
        path = self.state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{corrupt", encoding="utf-8")
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertFalse(loaded["ok"])
        self.assertEqual(loaded["code"], "CORRUPT_GRAPH_STATE")
        self.assertEqual(path.read_text(encoding="utf-8"), "{corrupt")

    def test_save_over_corrupt_warns_and_keeps_backup(self):
        entry = {"kind": "quest", "graph_id": "custom",
                 "nodes": [{"id": "a"}, {"id": "a"}], "edges": []}
        v010.CURRENT_STATE["graphs"] = {"quest:custom": entry}
        self._write_state({"project": "default",
                           "graphs": {"quest:custom": entry}})
        res = v010.save_graph_payload(chain_payload())
        self.assertTrue(res["ok"], res)
        self.assertTrue(any("corrupt" in w for w in res["warnings"]))
        backup = self.state_file().with_name(
            self.state_file().name + ".bak")
        self.assertIn("quest:custom",
                      json.loads(backup.read_text(encoding="utf-8"))
                      ["graphs"])

    def test_invalid_payload_rejected_nothing_written(self):
        cases = []
        dangling = chain_payload()
        dangling["edges"] = [ev("a", "ghost")]
        cases.append(dangling)
        duplicate = chain_payload()
        duplicate["nodes"].append(dict(duplicate["nodes"][0]))
        cases.append(duplicate)
        unknown_kind = chain_payload()
        unknown_kind["nodes"][0]["node_kind"] = "branch"
        cases.append(unknown_kind)
        bad_pin = chain_payload()
        bad_pin["edges"] = [{"from": "a", "to": "b",
                             "from_pin": "event_out",
                             "to_pin": "condition_in",
                             "pin_type": "event"}]
        cases.append(bad_pin)
        bad_pos = chain_payload()
        bad_pos["nodes"][0]["x"] = float("nan")
        cases.append(bad_pos)
        bad_provenance = chain_payload()
        bad_provenance["nodes"][1]["compiled_into"] = [
            {"node_id": "ghost", "field": "cond_0", "token": "{+x}"}]
        cases.append(bad_provenance)
        for payload in cases:
            res = v010.save_graph_payload(payload)
            self.assertFalse(res["ok"], res)
            self.assertEqual(res["code"], "INVALID_GRAPH")
            self.assertTrue(res["problems"])
        self.assertFalse(self.state_file().exists())
        self.assertEqual(v010.CURRENT_STATE["graphs"], {})

    def test_autosave_payload_rejects_corrupt_graphs(self):
        res = v010.save_autosave_payload({
            "record_undo": False,
            "graphs": {"quest:custom": {
                "kind": "quest", "graph_id": "custom",
                "nodes": [{"id": "a"}, {"id": "a"}], "edges": []}}})
        self.assertFalse(res["ok"], res)
        self.assertEqual(v010.CURRENT_STATE["graphs"], {})


class GraphProjectIsolationTests(IsolatedGraphTestCase):
    def test_graph_is_per_project(self):
        self.assertTrue(v010.save_graph_payload(chain_payload())["ok"])
        # Other project: no graph, and asking for it by name while
        # default is active is a mismatch, not a leak.
        mismatch = v010.load_graph_payload(
            "quest", "custom", project="beta")
        self.assertFalse(mismatch["ok"])
        self.assertEqual(mismatch["code"], "PROJECT_MISMATCH")
        v010.CURRENT_STATE["project"] = "beta"
        v010.CURRENT_STATE["graphs"] = {}
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertTrue(loaded["ok"], loaded)
        self.assertFalse(loaded["found"])
        # Saving in beta does not touch default's graph.
        payload = chain_payload()
        payload["nodes"] = payload["nodes"][:1]
        payload["nodes"][0]["compiled_into"] = []
        payload["edges"] = []
        payload["selected_id"] = "a"
        self.assertTrue(v010.save_graph_payload(payload)["ok"])
        v010.CURRENT_STATE["project"] = "default"
        loaded = v010.load_graph_payload("quest", "custom")
        self.assertEqual(len(loaded["graph"]["nodes"]), 4)


class ExportProjectGateTests(IsolatedGraphTestCase):
    def test_unknown_project_refused_not_created(self):
        for extra in ({}, {"force": True}):
            res = v010.export_project_to_db0(
                {"project": "nope_mod", "mod_name": "Nope", **extra})
            self.assertFalse(res["ok"], res)
            self.assertEqual(res["code"], "PROJECT_NOT_FOUND")
            self.assertEqual(res["http_status"], 404)
            self.assertIn("does not exist", res["error"])
            self.assertFalse((self.root / "projects" / "nope_mod")
                             .exists())
        self.assertFalse(list((self.root / "exports").glob("*.db0"))
                         if (self.root / "exports").exists() else False)

    def test_traversal_project_name_refused_and_contained(self):
        res = v010.export_project_to_db0(
            {"project": "../../evilproj", "mod_name": "Evil"})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "PROJECT_NOT_FOUND")
        self.assertFalse((self.root.parent / "evilproj").exists())
        self.assertFalse((self.root / "projects" / "evilproj").exists())

    def test_existing_non_active_project_exports_its_own_state(self):
        beta = self.root / "projects" / "beta"
        (beta / "autosave").mkdir(parents=True)
        (beta / "project.anomaly").write_text(json.dumps(
            {"project_id": "beta", "title": "Beta"}), encoding="utf-8")
        (beta / "autosave" / "state_latest.json").write_text(json.dumps({
            "project": "beta", "active_level": "l01_escape",
            "placed_objects": [],
            "quest_edits": {"beta_quest": {
                "title_text": "B",
                "on_complete": "%=give_task(vanilla)%"}},
            "dialog_edits": {}, "graphs": {},
        }), encoding="utf-8")
        v010.CURRENT_STATE["quest_edits"] = {
            "default_quest": {"title_text": "D"}}
        res = v010.export_project_to_db0(
            {"project": "beta", "mod_name": "BetaMod"})
        self.assertTrue(res["ok"], res)
        ltx = next((beta / "gamedata").rglob("tm_*.ltx")).read_bytes(
        ).decode("cp1251")
        self.assertIn("[beta_quest]", ltx)
        self.assertNotIn("[default_quest]", ltx)

    def test_active_project_without_manifest_still_exports(self):
        # First-run default: active in memory, manifest materialises
        # on export instead of refusing the user's own project.
        res = v010.export_project_to_db0({"mod_name": "FirstRun"})
        self.assertTrue(res["ok"], res)
        self.assertTrue((self.root / "projects" / "default"
                         / "project.anomaly").is_file())


class FrontendWiringTests(unittest.TestCase):
    def test_frontend_persistence_wiring(self):
        pro = (ROOT / "frontend" / "studio_pro_tabs.js").read_text(
            encoding="utf-8")
        for needle in ("/api/quests/graph", "restorePersistedGraph",
                       "scheduleGraphPersistence",
                       "flushQuestGraphPersistence",
                       "resetQuestGraphForProjectSwitch",
                       "sendBeacon", "renameGraphNode",
                       "_graphPersistDisabled = true"):
            self.assertIn(needle, pro)
        alpha = (ROOT / "frontend" / "studio_v010_alpha.js").read_text(
            encoding="utf-8")
        self.assertIn("flushQuestGraphPersistence", alpha)
        self.assertIn("resetQuestGraphForProjectSwitch", alpha)
        qd = (ROOT / "backend" / "routes" / "quest_dialog.py").read_text(
            encoding="utf-8")
        self.assertIn('path == "/api/quests/graph"', qd)


if __name__ == "__main__":
    unittest.main()
