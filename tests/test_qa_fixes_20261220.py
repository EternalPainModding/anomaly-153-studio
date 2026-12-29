from pro_tabs_sources import read_pro_tabs_js
"""Regressionstests fuer den QA-Bericht vom 20.12.2026 (Paket A).

Frontend-Module sind Browser-Skripte ohne Harness; wie in
test_audit_frontend.py sichern Struktur-Invarianten die verifizierten
Befunde ab. Backend-Verhalten wird echt getestet.
"""
import pathlib
import re
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
BE = ROOT / "backend"


def read_fe(name):
    return (FE / name).read_text(encoding="utf-8")


def read_be(name):
    return (BE / name).read_text(encoding="utf-8")


INDEX = read_shell_js()
INDEX_HTML = read_fe("index.html")
V010 = read_v010_alpha_js()
CONSOLE = read_fe("modules/console_panel.js")
PRO = read_pro_tabs_js()
SEG = read_fe("modules/studio_segment_nav_grass.js")
CSS = read_fe("studio_responsive.css")


class TestB08DefaultPlacement(unittest.TestCase):
    def test_topbar_no_preset_dropdown_per_ux_41(self):
        # §4.1 forbids a preset <select> on the World toolbar: preset comes
        # from the palette / Assets handoff, not a toolbar dropdown.
        self.assertNotIn('id="placePresetSelect"', INDEX_HTML)
        # The placement bar still owns selPlacePreset (packets N / QA-06),
        # which the toolbar removal must not disturb.
        self.assertIn('id="selPlacePreset"', read_fe("modules/placement_bar.js"))
        # Clone wiring lives in the placement bar module (modular, not v010 inline).
        self.assertIn('topKey === "clone"', read_fe("modules/placement_bar.js"))

    def test_clone_only_when_explicitly_chosen(self):
        bar = read_fe("modules/placement_bar.js")
        fn = bar[bar.index("function getActivePlacementSpec"):]
        self.assertIn('topKey === "clone"', fn)
        # Fallback ist das rechte Inspector-Preset (Quest Box Default).
        self.assertIn("selPlacePreset", fn)
        self.assertIn("quest_case_01", fn)

    def test_clone_unavailable_message_is_actionable(self):
        crud = read_fe("modules/placement_crud.js")
        self.assertIn("nothing selected to clone — select", crud)
        self.assertIn("pick a preset", crud)


class TestB09B10ImmediateUiSync(unittest.TestCase):
    def test_place_is_optimistic_with_rollback(self):
        crud = read_fe("modules/placement_crud.js")
        fn = crud[crud.index("window.placeStudio3DObject = async"):]
        fn = fn[: crud.index("window.moveSelectedStudio3DObject = async")]
        # Optimistischer Eintrag + Sync VOR dem Fetch, Rollback danach.
        self.assertLess(fn.index("pendingObj"), fn.index("postPlacementAction("))
        self.assertIn("syncPlacedObjectUI(pendingObj)", fn)
        self.assertIn("o.id !== pendingObj.id", fn)

    def test_move_and_rotate_sync_before_fetch_and_roll_back(self):
        crud = read_fe("modules/placement_crud.js")
        for name, nxt in (
            ("window.moveSelectedStudio3DObject = async", "window.rotateSelectedStudio3DObject = async"),
            ("window.rotateSelectedStudio3DObject = async", "window.deleteSelectedStudio3DObject = async"),
        ):
            fn = crud[crud.index(name):]
            fn = fn[: crud.index(nxt)]
            self.assertLess(
                fn.index("syncPlacedObjectUI(obj)"),
                fn.index("postPlacementAction("),
                name,
            )
            self.assertIn("Object.assign(obj, prev)", fn, name)

    def test_response_object_upserted_despite_level_filter(self):
        self.assertIn("function mergePlacedObjects", read_fe("modules/placement_state.js"))
        self.assertGreaterEqual(
            read_fe("modules/placement_crud.js").count("mergePlacedObjects(res.objects, res.object)"), 3)

    def test_undo_redo_syncs_inspector_and_clears_stale_selection(self):
        # R1: backendHistorySteps lives in frontend/modules/studio_v010_history.js.
        history = read_fe("modules/studio_v010_history.js")
        fn = history[history.index("async function backendHistorySteps"):]
        fn = fn[: fn.index("window.recordPlacedObjectHistory")]
        self.assertIn("window.syncInspectorToStudioObject?.(sel)", fn)
        self.assertIn("window.selectedStudioObjectId = null", fn)
        self.assertNotIn("async function backendHistorySteps", V010)


class TestB11UndoLogDuplicates(unittest.TestCase):
    def test_poll_is_single_flight_and_dedupes_by_id(self):
        # pollConsoleLogs became poll() in frontend/modules/console_panel.js.
        fn = CONSOLE[CONSOLE.index("async function poll()"):]
        fn = fn[: CONSOLE.index("async function appendLog(")]
        self.assertIn("_pollInFlight", fn)
        self.assertIn("_pollQueued", fn)
        self.assertIn("l.id > lastLogId", fn)
        self.assertIn("_logGeneration", fn)

    def test_one_backend_undo_is_one_step_and_one_log_entry(self):
        import sys
        import tempfile
        from unittest import mock

        sys.path.insert(0, str(ROOT / "backend"))
        import autosave_service as autosave
        import console_log as cl
        import v010_core_service as v010

        with tempfile.TemporaryDirectory() as tmp:
            state = {
                "project": "default",
                "active_level": "l01_escape",
                "placed_objects": [{"id": "o1", "level": "l01_escape"}],
            }
            undo_stack, redo_stack = [], []
            state = dict(state)
            cl.CONSOLE_LOGS.clear()
            with mock.patch.object(v010, "CURRENT_STATE", state), \
                 mock.patch.object(autosave, "CURRENT_STATE", state), \
                 mock.patch.object(v010, "UNDO_STACK", undo_stack), \
                 mock.patch.object(autosave, "UNDO_STACK", undo_stack), \
                 mock.patch.object(v010, "REDO_STACK", redo_stack), \
                 mock.patch.object(autosave, "REDO_STACK", redo_stack), \
                 mock.patch.object(autosave, "PROJECTS_DIR", pathlib.Path(tmp)):
                v010.push_undo_snapshot("Place 3D object 'o1'")
                autosave.CURRENT_STATE["placed_objects"] = []
                res = v010.perform_undo()
                self.assertTrue(res["ok"])
                self.assertEqual(len(undo_stack), 0)
                self.assertEqual(len(redo_stack), 1)
                undo_logs = [l for l in cl.CONSOLE_LOGS
                             if l["msg_en"].startswith("Undo applied")]
                self.assertEqual(len(undo_logs), 1)
                res = v010.perform_redo()
                self.assertTrue(res["ok"])
                redo_logs = [l for l in cl.CONSOLE_LOGS
                             if l["msg_en"].startswith("Redo applied")]
                self.assertEqual(len(redo_logs), 1)


class TestB03DialogCampaignEmptyState(unittest.TestCase):
    def test_no_hardcoded_counts_in_badge(self):
        ov = read_fe("modules/quest_graph_overview.js")
        self.assertNotIn("611 Quests | 1,016 Dialogs", ov)
        self.assertIn("total_tasks", ov)
        self.assertIn("total_dialogs", ov)

    def test_empty_states_and_disabled_campaign_select(self):
        ov = read_fe("modules/quest_graph_overview.js")
        sb = read_fe("modules/quest_graph_sidebar.js")
        self.assertIn("No campaigns — base-game configs not mounted", ov)
        self.assertIn("No dialogs found.", sb)
        self.assertIn("No campaign loaded.", sb)
        self.assertIn("sel.disabled = true", ov)

    def test_dialog_preview_field_used(self):
        # Backend liefert "preview", nicht "sample_en".
        sb = read_fe("modules/quest_graph_sidebar.js")
        self.assertIn("d.preview || d.sample_en", sb)

    def test_overview_reports_base_availability(self):
        # M3.1: /api/quests/overview (base_data_available / dialogs_returned)
        # now lives in the modular quest/dialog route home, not inline
        # server.py; server.py delegates via routes.quest_dialog.handle_get.
        qd = read_be("routes/quest_dialog.py")
        self.assertIn("base_data_available", qd)
        self.assertIn("dialogs_returned", qd)


class TestB12SmallLayout(unittest.TestCase):
    def test_1024_keeps_row_layout_with_inflow_toolbar(self):
        block = CSS[CSS.index("@media (max-width: 1024px)"):]
        block = block[: block.index("@media (max-width: 760px)")]
        self.assertNotIn("flex-direction: column", block)
        self.assertIn("min-width: 0", block)
        wide = CSS[CSS.index("@media (max-width: 1280px)"):]
        wide = wide[: wide.index("@media (max-width: 1024px)")]
        self.assertIn("position: static !important", wide)
        self.assertIn("overflow-y: auto", wide)

    def test_stacking_only_below_760(self):
        block = CSS[CSS.index("@media (max-width: 760px)"):]
        self.assertIn("flex-direction: column", block)


class TestB01B02B05B06B07HonestMessages(unittest.TestCase):
    def test_b01_start_level_from_available_levels(self):
        boot = read_fe("modules/map_viewport_bootstrap.js")
        ui = read_fe("modules/map_viewport_ui.js")
        self.assertIn("getLoadableLevelKeys()", boot)
        self.assertIn("l01_escape", boot)
        self.assertIn("l.available !== false", ui)
        # The "not in mounted data" level-list badge now lives in the
        # ui module (map_viewport_ui.js), wired from the shell.
        self.assertIn("not in mounted data", ui)
        self.assertIn("No levels found in the mounted data", ui)
        self.assertNotIn("spInit.get('level') || 'l01_escape'", boot)

    def test_b02_ltx_missing_vs_invalid(self):
        ltx_routes = read_be("routes/ltx_override_routes.py")
        self.assertIn("LTX_NOT_FOUND", ltx_routes)
        self.assertIn("LTX file not found in mounted data", ltx_routes)
        self.assertIn("INVALID_LTX_PATH", ltx_routes)
        self.assertIn("silent: true", INDEX)  # kein Fehler-Toast beim Start

    def test_b05_ogf_empty_state(self):
        self.assertIn("Model not available in the mounted data", INDEX)
        self.assertIn("Pick a model from the list on the left", INDEX)

    def test_b07_grass_label_not_contradictory(self):
        self.assertNotIn("terrain splat unchanged\"", SEG)
        self.assertIn("3D Grass (level.details): ON", SEG)
        self.assertIn("3D Grass (level.details): OFF", SEG)

    def test_b06_cache_folders_not_offered_as_mods(self):
        import sys
        import tempfile
        from unittest import mock

        sys.path.insert(0, str(ROOT / "backend"))
        import settings_service as settings

        self.assertTrue(settings._is_cache_folder_name("[MO2]_tex_cache"))
        self.assertTrue(settings._is_cache_folder_name("_tex_cache"))
        self.assertFalse(settings._is_cache_folder_name("My Cool Mod"))

        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            (base / "[MO2]_tex_cache").mkdir()
            (base / "[MO2]_tex_cache" / "x.dds").write_bytes(b"x")
            (base / "empty_folder").mkdir()
            mod = base / "Real Mod" / "gamedata" / "configs"
            mod.mkdir(parents=True)
            (mod / "mod.ltx").write_text("[section]\n", encoding="utf-8")
            with mock.patch.object(settings, "load_settings", return_value={}), \
                 mock.patch.object(settings, "validate_paths", return_value={
                     "mo2_mods_dir": "", "addons_input_path": str(base),
                     "mods_output_path": ""}):
                res = settings.list_importable_mods()
            names = [m["name"] for m in res["mods"]]
            self.assertEqual(names, ["Real Mod"])


if __name__ == "__main__":
    unittest.main()
