"""Regression tests for console/placement P0 and UI declutter (Dec 2026)."""
import pathlib
import unittest
from frontend_shell_sources import read_shell_js
from v010_sources import read_v010_alpha_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read_fe(name):
    return (FE / name).read_text(encoding="utf-8")


V010 = read_v010_alpha_js()
CONSOLE = read_fe("modules/console_panel.js")
REDESIGN = read_fe("studio_redesign.js")
REDESIGN_CSS = read_fe("studio_redesign.css")
SEG = read_fe("modules/studio_segment_nav_core.js")
INDEX = read_shell_js()
INDEX_HTML = read_fe("index.html")


class TestConsoleUnified(unittest.TestCase):
    def test_single_collapse_api(self):
        # console panel lives in frontend/modules/console_panel.js now,
        # which re-exposes the legacy window.* name.
        self.assertIn("window.setStudioConsoleCollapsed = studioConsolePanel.setCollapsed", CONSOLE)
        self.assertIn("setStudioConsoleCollapsed", REDESIGN)
        self.assertNotIn(
            "document.body.classList.add('rd-console-collapsed')", REDESIGN)

    def test_console_exec_capability_and_guard(self):
        # console exec gating lives in frontend/modules/console_panel.js now.
        self.assertIn("refreshConsoleExecAvailability", CONSOLE)
        self.assertIn("capabilities.console_exec", CONSOLE)
        self.assertIn("studioConsoleExecEnabled", CONSOLE)
        guard = CONSOLE.index("if (!studioConsoleExecEnabled)")
        exec_idx = CONSOLE.index("/api/console_logs/exec")
        self.assertLess(guard, exec_idx)

    def test_log_poll_uses_studio_fetch(self):
        # pollConsoleLogs was renamed to poll() and moved to the console
        # panel module; it must still use studioFetchJson (never raw fetch).
        fn = CONSOLE[CONSOLE.index("async function poll()"):]
        fn = fn[: CONSOLE.index("async function appendLog(")]
        self.assertIn("_pollInFlight", fn)
        self.assertIn("studioFetchJson", fn)
        self.assertNotIn('fetch("/api/console_logs"', fn)

    def test_console_collapsed_by_default_status_bar(self):
        # M3.6: console starts collapsed as a slim status bar (UI design
        # system §Redesign) unless the user expands it; console_panel.js
        # inject() reads the body class and studio_redesign.js apply() re-applies it.
        self.assertIn('<body class="rd-console-collapsed">', INDEX_HTML)


class TestPlacementFixes(unittest.TestCase):
    def test_filtered_defined_in_render(self):
        fn = read_fe("modules/placement_render.js")
        fn = fn[fn.index("function renderPlaced3DObjectsOnMap"):]
        fn = fn[: fn.index("window.renderPlaced3DObjectsOnMap", 10)]
        self.assertIn("const filtered = window.filteredPlacedObjects()", fn)

    def test_shared_snap_point(self):
        self.assertIn("window.computePlacementSnapPoint", V010)
        # The World-tab interaction module consumes the shared snap helper.
        self.assertIn("window.computePlacementSnapPoint", read_fe("modules/map_viewport_interaction.js"))

    def test_ak74_preset_mapped(self):
        # §4.1 removed the preset <select> from the World toolbar; the
        # ak74 preset mapping now lives in the modular placement bar.
        self.assertIn('"ak74": "wpn_ak74', read_fe("modules/placement_bar.js"))

    def test_placement_uses_post_placement_helper(self):
        crud = read_fe("modules/placement_crud.js")
        self.assertIn("async function postPlacementAction", crud)
        mods = ("bar", "crud", "ghost", "gizmo", "group", "group_ops",
                "inspector", "level", "quest", "render", "state", "3d_workspace")
        total = sum(read_fe(f"modules/placement_{m}.js").count("postPlacementAction(")
                    for m in mods)
        self.assertGreaterEqual(total, 8)


class TestExperimentalLabsUi(unittest.TestCase):
    def test_ogf_only_in_core_tabs(self):
        self.assertIn("const CORE_TABS = new Set", SEG)
        self.assertIn("'ogf'", SEG)
        lab = SEG[SEG.index("const LAB_TABS"): SEG.index("let currentSegment")]
        self.assertNotIn("'ogf'", lab)

    def test_labs_hidden_by_default(self):
        self.assertIn("rd-show-experimental-labs", REDESIGN)
        self.assertIn("anomaly_studio_show_experimental_labs", REDESIGN)
        self.assertIn("studio-lab-stub", REDESIGN_CSS)
        self.assertIn("body:not(.rd-show-experimental-labs)", REDESIGN_CSS)

    def test_undo_redo_not_hidden_narrow(self):
        self.assertNotIn("#btnV010Undo,#btnV010Redo{display:none!important}", REDESIGN_CSS)


class TestNormalizePlacementCategory(unittest.TestCase):
    def test_weapon_section_and_category(self):
        import sys
        sys.path.insert(0, str(ROOT / "backend"))
        import v010_core_service as v010

        self.assertEqual(
            v010.normalize_placement_category("wpn_ak74", "npc"), "weapon")
        self.assertEqual(
            v010.normalize_placement_category("wpn_ak74", "weapon"), "weapon")
        self.assertEqual(
            v010.normalize_placement_category("medkit", ""), "item")

    def test_weapon_lua_uses_alife_create(self):
        import sys
        import tempfile
        from unittest import mock

        sys.path.insert(0, str(ROOT / "backend"))
        import project_service
        import autosave_service as autosave
        import v010_core_service as v010

        placed = [{
            "id": "w1",
            "level": "l01_escape",
            "section": "wpn_ak74",
            "category": "weapon",
            "x": 1.0, "y": 2.0, "z": 3.0,
            "rot_y": 90.0,
            "lvid": 1, "gvid": 2,
            "mesh": "dynamics\\weapons\\wpn_ak74\\wpn_ak74.ogf",
        }]
        with tempfile.TemporaryDirectory() as tmp:
            state = {"project": "default", "placed_objects": placed}
            with mock.patch.object(v010, "CURRENT_STATE", state), \
                 mock.patch.object(autosave, "CURRENT_STATE", state), \
                 mock.patch.object(project_service, "PROJECTS_DIR",
                                   pathlib.Path(tmp)):
                res = project_service.generate_lua_spawn_script(
                    "default", write_to_disk=False)
        self.assertTrue(res.get("ok"))
        code = res.get("lua_code") or ""
        self.assertIn("alife_create", code)
        self.assertIn("wpn_ak74", code)
        self.assertNotIn("create_squad", code)


class TestM36UiPolish(unittest.TestCase):
    def test_css_load_order_design_system_before_redesign(self):
        # M3.6: UI_DESIGN_SYSTEM.md requires the design system stylesheet to
        # underpin the redesign layer. studio_redesign.css redefines the
        # --ds-* design-system tokens in terms of its --rd-* palette (it must
        # load AFTER studio_design_system.css for the redesign theming to
        # take effect), so the design system must precede the redesign.
        i_ds = INDEX_HTML.index('studio_design_system.css')
        i_rd = INDEX_HTML.index('studio_redesign.css')
        self.assertLess(i_ds, i_rd,
                        "studio_design_system.css must load before studio_redesign.css")

    def test_lab_buttons_honestly_disabled(self):
        # M3.6: unbacked lab panels must present honest disabled/503 states,
        # never fake functionality. Every lab stub button must be disabled
        # (HTML attribute or JS property) with a 503/not-in-this-build title.
        html_buttons = [
            ("btnNavMeshTools", "backend 503"),
            ("btnPlaceStaticProp", "backend 503"),
            ("btnGenerateThmDds", "backend 503"),
            ("btnCompilePpeXr", "backend 503"),
        ]
        sdk = read_fe("modules/studio_segment_nav_sdk07.js")
        for btn_id, title_fragment in html_buttons:
            self.assertIn(f'id="{btn_id}"', sdk,
                          f"lab button {btn_id} missing from studio_segment_nav_sdk07.js")
            start = sdk.index(f'id="{btn_id}"')
            tag = sdk[start: sdk.index(">", start) + 1]
            self.assertIn("disabled", tag, f"lab button {btn_id} must be disabled")
            self.assertIn(title_fragment, sdk,
                          f"lab button {btn_id} needs an honest 503 title")
        # Imperatively-created lab buttons (id set via JS property).
        land = read_fe("modules/studio_segment_nav_landscape.js")
        self.assertIn("btn.id = 'btnPatch5Layers'", land)
        self.assertIn("btn.disabled = true", land)
        self.assertIn("level_5layer_patcher backend module is missing (HTTP 503)", land)
        sdk = read_fe("modules/studio_segment_nav_sdk07.js")
        self.assertIn('b.id = "btnPatchOgfBinary"', sdk)
        self.assertIn("b.disabled = true", sdk)
        self.assertIn("no backend endpoint for binary OGF patching", sdk)


class TestDefaultStartupTab(unittest.TestCase):
    def test_map_viewport_does_not_switch_to_map_when_tab_unset(self):
        mv = read_fe("modules/map_viewport.js")
        self.assertNotRegex(
            mv,
            r"!spInit\.get\('tab'\)[\s\S]{0,160}switchTab\('map'\)",
            "map init must not override the quests default tab",
        )

    def test_v010_defaults_to_quests_without_query_tab(self):
        self.assertRegex(V010, r'get\("tab"\)\s*\|\|\s*"quests"')


if __name__ == "__main__":
    unittest.main()
