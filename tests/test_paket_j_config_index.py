from pro_tabs_sources import read_pro_tabs_js
"""Paket J: config index for NPC/item/squad/task/dialog/string
references, per-kind validator resolution, give_task simulation
start conditions, functor-gate honesty, Promzone base validation
against the index.

All fixtures are synthetic config texts (no game data); the real
New Levels mount is exercised manually and documented in AUDIT.md.
"""
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import config_index_service as ci  # noqa: E402
import promzone_base_service as promzone  # noqa: E402
import spawn_data_service  # noqa: E402
import v010_core_service as v010  # noqa: E402


ADDON_TEXTS = {
    "mod_system_addon.ltx": (
        "![dialogs]\n>files = dialogs_addon\n\n"
        "[addon_trader]:sim_default_stalker_trader\n"
        "story_id = addon_trader\n"
        "character_profile = addon_trader\n"
        "spec_rank = regular\ncommunity = stalker\n"),
    "misc/squad_descr/squad_descr_addon.ltx": (
        "[addon_trader_squad]:online_offline_group\n"
        "npc = addon_trader\ntarget_smart = addon_smart\n"),
    "misc/task/tm_addon.ltx": (
        "[addon_trader_task_1]\n"
        "job_descr = addon_task_about\n"
        "target_functor = general_fetch_task\n"
        "status_functor = actor_has_fetch_item\n"
        "on_complete = %=give_task(addon_trader_task_2)% "
        "+addon_task_done\n"),
    "items/items/items_addon.ltx": (
        "[addon_case]:tch_quest\nkind = i_quest\n"
        "inv_name = st_addon_case\n"),
    "misc/mod_simulation_addon.ltx": (
        "[addon_smart]\naddon_trader_squad = 1\n"
        "stalker_sim_squad_novice = 1\n"),
    "misc/mod_simulation_objects_addon.ltx": (
        "[addon_smart]:default_base\nstalker = 1\nfreedom = 1\n"),
    "gameplay/dialogs_addon.xml": (
        '<game_dialogs><dialog id="addon_intro"><phrase_list>'
        '<phrase id="0"><text>st_addon_intro</text>'
        "<give_info>addon_intro_done</give_info></phrase>"
        "</phrase_list></dialog></game_dialogs>"),
    "gameplay/character_desc_addon.xml": (
        '<xml><specific_character id="addon_trader">'
        "<actor_dialog>addon_intro</actor_dialog>"
        "<actor_dialog>dm_init_trader</actor_dialog>"
        "</specific_character></xml>"),
    "gameplay/npc_profile_addon.xml": (
        '<xml><character id="addon_trader">'
        "<class>addon_trader</class></character></xml>"),
    "text/eng/st_addon.xml": (
        '<string_table><string id="st_addon_case">'
        "<text>Case</text></string></string_table>"),
    "scripts/dialogs_addon.script": (
        'task_manager.get_task_manager():give_task('
        '"addon_trader_task_1")\n'),
}

FULL_TEXTS = dict(ADDON_TEXTS)
FULL_TEXTS.update({
    "system.ltx": "[system]\n",
    "game.ltx": "[game]\n",
    "gameplay/character_desc_general.xml": (
        '<xml><specific_character id="esc_2_12_stalker_wolf">'
        "</specific_character></xml>"),
    "gameplay/npc_profiles.xml": (
        '<xml><character id="sim_default_stalker_trader">'
        "</character></xml>"),
    "items/items.ltx": "[medkit]\nkind = i_medical\n"
                       "inv_name = st_medkit\n",
    "misc/squad_descr/squad_descr.ltx": (
        "[stalker_sim_squad_novice]:online_offline_group\n"),
    "misc/task/tm_general.ltx": (
        "[general_task]\njob_descr = general_about\n"
        "target_functor = general_fetch_task\n"),
    "gameplay/dialogs.xml": (
        '<game_dialogs><dialog id="dm_init_trader">'
        "</dialog></game_dialogs>"),
    "text/eng/st_general.xml": (
        '<string_table><string id="st_medkit"><text>Medkit'
        "</text></string></string_table>"),
    "creatures/spawn_sections_general.ltx": (
        "[sim_default_stalker_trader]:stalker\n"
        "character_profile = sim_default_stalker_trader\n"),
})


class TestConfigIndexClassification(unittest.TestCase):
    def test_addon_index_kinds(self):
        idx = ci.build_index_from_texts(ADDON_TEXTS)
        known = idx["known_refs"]
        self.assertIn("addon_trader", known["npc"])
        self.assertIn("addon_trader", known["profile"])
        self.assertIn("addon_case", known["item"])
        self.assertIn("addon_trader_squad", known["squad"])
        self.assertIn("addon_trader_task_1", known["task"])
        self.assertIn("addon_intro", known["dialog"])
        self.assertIn("st_addon_case", known["string"])
        self.assertIn("addon_trader", known["section"])
        # DLTX merge header is not a section definition.
        self.assertNotIn("dialogs", known["section"])
        # simulation_objects faction keys are not squad refs, and
        # default_base does not make addon_smart an item.
        self.assertNotIn("stalker", idx["simulation_squad_refs"])
        self.assertIn("addon_trader_squad",
                      idx["simulation_squad_refs"])
        self.assertNotIn("addon_smart", known["item"])
        # Info producers + give_task targets from configs/scripts.
        self.assertIn("addon_intro_done", idx["info_producers"])
        self.assertIn("addon_task_done", idx["info_producers"])
        self.assertEqual(
            sorted(idx["give_task_targets"]),
            ["addon_trader_task_1", "addon_trader_task_2"])

    def test_addon_mount_proves_nothing_complete(self):
        idx = ci.build_index_from_texts(ADDON_TEXTS)
        self.assertEqual(idx["refs_complete_kinds"], [])
        self.assertEqual(idx["core_anchors_missing"],
                         ["system.ltx", "game.ltx"])
        for kind in ("npc", "item", "squad", "task", "dialog",
                     "string"):
            self.assertIn(kind, idx["incomplete_kinds"])

    def test_full_mount_proves_config_kinds(self):
        idx = ci.build_index_from_texts(FULL_TEXTS)
        for kind in ("npc", "profile", "item", "squad", "task",
                     "dialog", "string", "section"):
            self.assertIn(kind, idx["refs_complete_kinds"], kind)
        self.assertIn("esc_2_12_stalker_wolf",
                      idx["known_refs"]["npc"])
        self.assertIn("medkit", idx["known_refs"]["item"])
        self.assertIn("stalker_sim_squad_novice",
                      idx["known_refs"]["squad"])

    def test_skipped_file_downgrades_completeness(self):
        idx = ci.build_index_from_texts(
            FULL_TEXTS, skipped=["items/items.ltx"])
        self.assertEqual(idx["refs_complete_kinds"], [])
        self.assertEqual(idx["skipped_count"], 1)

    def test_commented_sections_and_dialogs_ignored(self):
        idx = ci.build_index_from_texts({
            "x.ltx": ";[fake_section]\n[real_section]\n",
            "gameplay/dialogs_x.xml": (
                '<game_dialogs><!-- <dialog id="fake"> -->'
                '<dialog id="real"></dialog></game_dialogs>'),
        })
        self.assertNotIn("fake_section",
                         idx["known_refs"]["section"])
        self.assertIn("real_section", idx["known_refs"]["section"])
        self.assertNotIn("fake", idx["known_refs"]["dialog"])
        self.assertIn("real", idx["known_refs"]["dialog"])


class TestValidatorPerKind(unittest.TestCase):
    def validate(self, nodes, **kw):
        payload = {"nodes": nodes, "edges": [], "placed_objects": []}
        payload.update(kw)
        return v010.validate_quest_or_dialog_graph(payload)

    def test_item_name_does_not_resolve_npc_ref(self):
        r = self.validate(
            [{"id": "a", "custom": True,
              "cond_0": "{=talking_to_actor(medkit) "
                        "=actor_has_item(medkit)} complete"}],
            known_refs={"item": ["medkit"]},
            refs_complete_kinds=["npc", "item"])
        by_kind = {x["kind"]: x["resolved"]
                   for x in r["references"]}
        self.assertFalse(by_kind["npc"])
        self.assertTrue(by_kind["item"])
        missing = [i for i in r["issues"]
                   if i["code"] == "MISSING_REFERENCE"]
        self.assertEqual(len(missing), 1)
        self.assertIn("npc", missing[0]["message_en"])

    def test_missing_item_errors_only_when_item_complete(self):
        node = {"id": "a", "custom": True,
                "cond_0": "{=actor_has_item(no_such_item)} complete"}
        r = self.validate([node], known_refs={"item": ["medkit"]})
        self.assertFalse([i for i in r["issues"]
                          if i["code"] == "MISSING_REFERENCE"])
        r = self.validate([node], known_refs={"item": ["medkit"]},
                          refs_complete_kinds=["item"])
        self.assertTrue([i for i in r["issues"]
                         if i["code"] == "MISSING_REFERENCE"])

    def test_give_task_is_task_reference(self):
        refs = v010.extract_quest_references(
            {"on_complete": "%=give_task(next_task)%",
             "target_functor": "general_fetch_task"})
        self.assertIn({"ref": "next_task", "kind": "task",
                       "field": "on_complete"}, refs)
        # tm target_functor function names are not world refs.
        self.assertNotIn("general_fetch_task",
                         {r["ref"] for r in refs})

    def test_give_task_to_graph_node_resolves(self):
        r = self.validate(
            [{"id": "a", "custom": True,
              "on_complete": "%=give_task(b)%"},
             {"id": "b", "custom": True}],
            known_refs={"task": []}, refs_complete_kinds=["task"])
        self.assertFalse([i for i in r["issues"]
                          if i["code"] == "MISSING_REFERENCE"])


class TestSimulationGiveTask(unittest.TestCase):
    def sim(self, nodes, **kw):
        payload = {"nodes": nodes, "edges": kw.pop("edges", []),
                   "placed_objects": []}
        payload.update(kw)
        return v010.validate_quest_or_dialog_graph(
            payload)["simulation"]

    def test_give_task_orders_target_after_giver(self):
        s = self.sim([
            {"id": "b", "custom": True},
            {"id": "a", "custom": True,
             "on_complete": "%=give_task(b)%"},
        ])
        self.assertEqual(s["fired"], ["a", "b"])
        self.assertEqual(s["task_givers"], {"b": ["a"]})
        steps = {p["node_id"]: p for p in s["playthrough"]}
        self.assertEqual(steps["b"]["task_started_by"], ["a"])

    def test_blocked_giver_blocks_target(self):
        s = self.sim([
            {"id": "a", "custom": True,
             "cond_0": "{+ext_info} complete",
             "on_complete": "%=give_task(b)%"},
            {"id": "b", "custom": True},
        ])
        self.assertEqual(s["fired"], [])
        steps = {p["node_id"]: p for p in s["playthrough"]}
        self.assertEqual(steps["a"]["status"], "blocked_external")
        self.assertEqual(steps["b"]["status"], "blocked")
        self.assertEqual(steps["b"]["waiting_task_givers"], ["a"])

    def test_action_wire_is_start_condition(self):
        s = self.sim(
            [{"id": "b", "custom": True},
             {"id": "a", "custom": True}],
            edges=[{"from": "a", "to": "b", "label": "give_task"}])
        self.assertEqual(s["fired"], ["a", "b"])

    def test_external_task_start_reported_with_resolution(self):
        s = self.sim(
            [{"id": "a", "custom": True,
              "on_complete": "%=give_task(vanilla_task) "
                             "=give_task(unknown_task)%"}],
            known_refs={"task": ["vanilla_task"]})
        starts = {t["task"]: t["resolved"]
                  for t in s["external_task_starts"]}
        self.assertEqual(starts, {"vanilla_task": True,
                                  "unknown_task": False})

    def test_functor_gates_listed_not_proven(self):
        s = self.sim([{"id": "a", "custom": True,
                       "cond_0": "{=actor_has_item(medkit)} "
                                 "complete"}])
        self.assertEqual(s["fired"], ["a"])
        self.assertTrue(s["complete"])
        self.assertFalse(s["proven_complete"])
        self.assertEqual(s["functor_truth"], "not_evaluated")
        self.assertEqual(s["functor_gates"],
                         {"a": ["actor_has_item(medkit)"]})

    def test_external_info_with_config_producer_labelled(self):
        s = self.sim(
            [{"id": "a", "custom": True,
              "cond_0": "{+addon_intro_done} complete"}],
            external_info_producers=["addon_intro_done"])
        self.assertEqual(s["external_infos_with_producer"],
                         ["addon_intro_done"])
        self.assertEqual(s["blocked"], ["a"])  # still strict
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "custom_1", "custom": True,
                       "cond_0": "{+addon_intro_done} complete"}],
            "edges": [],
            "external_info_producers": ["addon_intro_done"]})
        codes = {(i["severity"], i["code"]) for i in r["issues"]}
        self.assertIn(("INFO", "INFO_EXTERNAL_PRODUCER"), codes)
        self.assertNotIn(("WARN", "INFO_WITHOUT_PRODUCER"), codes)


class TestCombinedRegistry(unittest.TestCase):
    def setUp(self):
        spawn_data_service.clear_cache()
        ci.clear_cache()

    def tearDown(self):
        spawn_data_service.clear_cache()
        ci.clear_cache()

    def test_config_only_when_all_spawn_unavailable(self):
        fake_config = ci.build_index_from_texts(ADDON_TEXTS)
        with mock.patch.object(
                spawn_data_service, "get_all_spawn",
                return_value=(None, {"code": "ALL_SPAWN_NOT_FOUND",
                                     "error": "nope"})), \
                mock.patch.object(ci, "config_index",
                                  return_value=fake_config):
            body = spawn_data_service.enrich_validation_payload(
                {"nodes": [], "edges": []})
        self.assertIn("addon_trader", body["known_refs"]["npc"])
        self.assertEqual(body["refs_complete_kinds"], [])
        self.assertIn("addon_intro_done",
                      body["external_info_producers"])
        summary = body["reference_registry"]
        self.assertFalse(summary["available"])
        self.assertTrue(summary["config_index"]["available"])
        self.assertIn("npc", summary["not_proven_kinds"])

    def test_full_config_extends_complete_kinds(self):
        fake_config = ci.build_index_from_texts(FULL_TEXTS)
        with mock.patch.object(
                spawn_data_service, "get_all_spawn",
                return_value=(None, {"code": "X", "error": "no"})), \
                mock.patch.object(ci, "config_index",
                                  return_value=fake_config):
            combined = spawn_data_service.combined_reference_registry()
        for kind in ("npc", "item", "squad", "task", "dialog"):
            self.assertIn(kind, combined["refs_complete_kinds"])
        self.assertNotIn("npc",
                         combined["summary"]["not_proven_kinds"])


class TestPromzoneAgainstIndex(unittest.TestCase):
    def test_own_refs_resolve_external_unresolved_warn(self):
        external = ci.build_index_from_texts(ADDON_TEXTS)
        r = promzone.validate_against_config_index(
            external_known=external["known_refs"],
            external_complete_kinds=external["refs_complete_kinds"])
        self.assertTrue(r["ok"], r["errors"])
        self.assertGreater(r["resolved_own"], 50)
        self.assertEqual(r["own_counts"]["task"], 5)
        self.assertEqual(r["own_counts"]["dialog"], 4)
        unresolved_refs = {u["ref"] for u in r["unresolved"]}
        # Vanilla parents/squad/items are not in the addon fixture:
        # warnings, not errors, while kinds are unproven.
        self.assertIn("sim_default_stalker_trader", unresolved_refs)
        self.assertIn("stalker_sim_squad_novice", unresolved_refs)
        self.assertTrue(r["warnings"])
        # Own quest/dialog/string ids never unresolved.
        self.assertFalse(
            [u for u in r["unresolved"] if u["own_expected"]])

    def test_complete_external_kind_turns_missing_into_error(self):
        r = promzone.validate_against_config_index(
            external_known={"squad": [], "smart_terrain": ["prom_9"]},
            external_complete_kinds=["squad", "smart_terrain"])
        self.assertFalse(r["ok"])
        self.assertTrue(any("stalker_sim_squad_novice" in e
                            for e in r["errors"]))


class TestFrontendWiring(unittest.TestCase):
    def test_config_index_ui_present(self):
        validation = (ROOT / "frontend" / "modules" / "quest_graph_validation.js"
                      ).read_text(encoding="utf-8")
        for needle in ("config_index", "Config index:",
                       "functor gates not evaluated",
                       "waiting for give_task",
                       "external_infos_with_producer",
                       "proven_complete"):
            self.assertIn(needle, validation)


if __name__ == "__main__":
    unittest.main()
