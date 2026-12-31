from pro_tabs_sources import read_pro_tabs_js
"""String/structure regression tests for the frontend audit (Fix Team C).

Frontend modules are browser scripts without a test harness; these tests
pin the verified audit findings as structural invariants
(load tokens, ok checks, no fake success/fixture numbers).
"""
import pathlib
import re
import subprocess
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def _exported_names(src):
    """Return the set of names a JS module actually exports (ESM syntax)."""
    names = set()
    # export { a, b as c } from "..." / export { a, b }
    for m in re.finditer(r"export\s*\{\s*([^}]*)\s*\}", src):
        for part in m.group(1).split(","):
            part = part.strip()
            if not part:
                continue
            names.add(part.split(" as ")[-1].strip())
    # export function foo / export const foo / export let foo / export class foo
    for m in re.finditer(
        r"export\s+(?:async\s+)?(?:function\s+(\w+)|const\s+(\w+)|let\s+(\w+)|class\s+(\w+))",
        src,
    ):
        name = next(g for g in m.groups() if g)
        names.add(name)
    return names


def _run_esm_import(module):
    """Really import a frontend ESM module headless under Node.

    Node resolves every `import { x } from "./y.js"` binding against the real
    exports of the target module: a missing/mismatched symbol throws
    "x is not exported" at import time. Returns the Node exit code.
    """
    script = (
        "(async () => {\n"
        "  globalThis.window = {};\n"
        "  globalThis.THREE = {};\n"
        "  globalThis.document = { getElementById: () => null, createElement: () => ({}) };\n"
        "  globalThis.performance = { now: () => 0 };\n"
        f"  await import('{(ROOT / module).as_uri()}');\n"
        "  process.exit(0);\n"
        "})().catch((e) => { console.error('ESM resolution failed:', e && e.stack || e); process.exit(1); });"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return proc.returncode, proc.stdout + proc.stderr


INDEX_HTML = read("index.html")
INDEX = read_shell_js()
PRO = read_pro_tabs_js()
V010 = read_v010_alpha_js()
CONSOLE = read("modules/console_panel.js")
UTILS = read("studio_utils.js")


class TestLevelLoadRace(unittest.TestCase):
    def test_monotonic_load_token_and_stale_checks(self):
        MOD = read("modules/map_viewport_state_core.js")
        self.assertIn("levelLoadToken", MOD)
        self.assertRegex(MOD, r"\+\+levelLoadToken")
        # The mesh builder re-checks the token after every await (atlas and
        # shader/splat attaches); the shell uses the same isCurrent guard.
        LVL = read("modules/map_viewport_level_meshes.js")
        # Nach den Awaits muss der Token geprueft werden (mind. 2 Stellen).
        self.assertGreaterEqual(LVL.count("loadToken !== getLevelLoadToken()"), 2)

    def test_responses_validated(self):
        LVL = read("modules/map_viewport_level.js")
        self.assertIn("cformRes.ok", LVL)
        self.assertIn("spRes.ok", LVL)
        self.assertRegex(LVL, r"Array\.isArray\(spData\.spawns\)")

    def test_level_load_imports_resolve_to_real_exports(self):
        """The level modules must import cform/tri symbols from
        map_viewport_state.js and studioPlainTexturesActive from
        map_viewport_view.js, and those target modules must actually export
        them.  A real Node ESM import() resolves the imports against the real
        exports: any missing/mismatched symbol throws "X is not exported" at
        import time (no ReferenceError, no silent undefined global).
        """
        LVL = read("modules/map_viewport_level.js")
        MESH = read("modules/map_viewport_level_meshes.js")
        STATE = read("modules/map_viewport_state.js")
        VIEW = read("modules/map_viewport_view.js")

        # 1. The symbols must live inside the matching import { ... } from
        #    block, not as a loose substring somewhere in the file.  The shell
        #    owns the live C-form array, the mesh module the tri mats/sectors
        #    and the atlas toggle.
        self.assertRegex(
            LVL,
            r'import\s*\{\s*[^}]*\bgetCformMeshes\b[^}]*\}\s*from\s*"\./map_viewport_state\.js"\s*;',
            "getCformMeshes must be imported from ./map_viewport_state.js",
        )
        self.assertRegex(
            MESH,
            r'import\s*\{\s*[^}]*\bgetCformTriMats\b[^}]*\bgetCformTriSectors\b[^}]*\}\s*from\s*"\./map_viewport_state\.js"\s*;',
            "getCformTriMats / getCformTriSectors must be imported from ./map_viewport_state.js",
        )
        self.assertRegex(
            MESH,
            r'import\s*\{\s*[^}]*\bstudioPlainTexturesActive\b[^}]*\}\s*from\s*"\./map_viewport_view\.js"\s*;',
            "studioPlainTexturesActive must be imported from ./map_viewport_view.js",
        )

        # 2. Target modules must actually export every imported symbol.
        state_exports = _exported_names(STATE)
        view_exports = _exported_names(VIEW)
        for sym in ("getCformMeshes", "getCformTriMats", "getCformTriSectors"):
            self.assertIn(
                sym, state_exports, f"map_viewport_state.js does not export {sym}"
            )
        self.assertIn(
            "studioPlainTexturesActive",
            view_exports,
            "map_viewport_view.js does not export studioPlainTexturesActive",
        )

        # 3. Real Node ESM resolution: importing the shell and the mesh module
        #    must succeed headless; a missing export throws here before any
        #    ReferenceError can surface at runtime.
        for module in ("frontend/modules/map_viewport_level.js",
                       "frontend/modules/map_viewport_level_meshes.js"):
            rc, out = _run_esm_import(module)
            self.assertEqual(
                rc, 0,
                f"{module} failed to resolve its imports headless:\n{out}",
            )

    def test_save_blocked_while_loading_or_level_mismatch(self):
        MOD = read("modules/map_viewport_state_core.js")
        self.assertIn("loadedLevelName", MOD)
        self.assertRegex(MOD, r"levelLoading")
        self.assertIn("btnSaveSpawns", INDEX_HTML)

    def test_autosave_bound_to_level_and_snapshot(self):
        MOD = read("modules/map_viewport_inspector.js")
        self.assertIn("boundLevel", MOD)
        self.assertIn("boundSnapshot", MOD)

    def test_spawn_ogf_batch_bound_to_token(self):
        MOD = read("modules/map_viewport_render.js")
        self.assertRegex(MOD, r"loadSpawn3DModelsBatch\(batchSize = 25, loadToken")
        self.assertRegex(MOD, r"spawnSingle3DOgfInMap\(sp, index, loadToken")

    def test_map_viewport_render_imports_level_and_spawn_mutators(self):
        """M5.1: prevent ReferenceError regressions during level load (M2.3 split)."""
        MOD = read("modules/map_viewport_render.js")
        for sym in (
            "setSpawnGroup",
            "getLevelLoadToken",
            "setSpawnOgfLoadedCount",
        ):
            self.assertRegex(
                MOD,
                rf"import\s*{{[^}}]*\b{sym}\b",
                msg=f"{sym} must be imported from map_viewport_state_core.js",
            )

    def test_ogf_errors_not_cached_forever(self):
        MOD = read("modules/map_viewport_ogf.js")
        self.assertRegex(MOD, r"loadedOgfPromiseCache\.delete\(key\)")


class TestLtxEditor(unittest.TestCase):
    def test_path_set_only_after_success(self):
        fn = INDEX[INDEX.index("async function loadLtxFile"):]
        fn = fn[: fn.index("\n}\n")]
        self.assertLess(fn.index("res.ok"), fn.index("currentLtxRel = rel"))
        self.assertIn("ltxLoadToken", INDEX)

    def test_save_error_shown_and_guarded(self):
        fn = INDEX[INDEX.index("async function saveCurrentLtx"):]
        fn = fn[: fn.index("\n}\n")]
        self.assertIn("ltxLoadedRel", fn)
        self.assertIn("res.ok", fn)
        self.assertRegex(fn, r"Save failed|Speichern fehlgeschlagen")


class TestShortcutsUndo(unittest.TestCase):
    def test_single_central_undo_handler(self):
        # v010 darf keinen eigenen Ctrl+Z/Y-Handler mehr registrieren.
        self.assertNotRegex(V010, r'addEventListener\("keydown"[^}]*triggerStudioUndo')
        self.assertIn("tab-map", INDEX_HTML)

    def test_json_content_type_for_undo_redo_clear(self):
        # R1: /api/undo and /api/redo live in frontend/modules/studio_v010_history.js.
        history = read("modules/studio_v010_history.js")
        for endpoint in ("/api/undo", "/api/redo"):
            idx = history.index(endpoint)
            snippet = history[idx: idx + 220]
            self.assertIn("Content-Type", snippet, endpoint)
            self.assertIn("application/json", snippet, endpoint)
        self.assertNotIn("/api/undo", read("studio_v010_alpha.js"))
        self.assertNotIn("/api/redo", read("studio_v010_alpha.js"))
        # console_logs/clear lives in the extracted console panel module now.
        idx = CONSOLE.index("/api/console_logs/clear")
        snippet = CONSOLE[idx: idx + 220]
        self.assertIn("Content-Type", snippet)
        self.assertIn("application/json", snippet)

    def test_shortcuts_scoped_to_map_tab_and_not_text_fields(self):
        self.assertRegex(INDEX, r"isEditableTarget|contentEditable")
        self.assertRegex(INDEX, r"mapTabActive")

    def test_qe_place_conflict_and_s_scale(self):
        self.assertRegex(INDEX, r"editorMode === 'place'")
        self.assertRegex(INDEX, r"keyLower === 's'.*setGizmoMode\('scale'\)|setGizmoMode\('scale'\)")
        self.assertNotRegex(V010, r'addEventListener\("keydown"[^}]*studioGhostRotY')


class TestSettingsProjectFakeSuccess(unittest.TestCase):
    def test_settings_modal_extracted_to_settings_modal_js(self):
        MOD = read("modules/settings_modal.js")
        self.assertIn("window.createStudioSettingsModal = createStudioSettingsModal", MOD)
        # settingsLoaded save-blocking gate + Save button live in the module.
        self.assertIn("settingsLoaded", MOD)
        self.assertRegex(MOD, r"btnSaveSettingsModal[^\n]*disabled|disabled[^\n]*btnSaveSettingsModal")
        # The module owns the settings endpoints.
        for endpoint in ("/api/settings", "/api/settings/importable_mods", "/api/settings/import_mod", "/api/settings/browse_dir"):
            self.assertIn(endpoint, MOD)
        # Module is loaded by index.html before the monoliths.
        self.assertIn('modules/settings_modal.js', INDEX_HTML)
        # Monolith keeps only a thin lazy delegate (no inline modal body).
        self.assertIn("window.createStudioSettingsModal", V010)
        self.assertRegex(V010, r"window\.studioSettingsModal\.open\(")
        self.assertIn("settings module failed to load", V010)
        self.assertNotIn("inpSettingAnomalyPath", V010)
        self.assertNotRegex(V010, r"modal\.innerHTML = `")

    def test_project_actions_check_ok(self):
        # Paket AM / M2.3 slice 15: the project create/switch/save actions
        # moved with the Project Workspace Manager modal into
        # frontend/modules/project_manager.js, which fetches through the
        # injected fetchJson (wired to window.studioFetchJson by the monolith
        # delegate) and handles failures honestly via try/catch -- no fake
        # success. Pin that here instead of v010.
        MOD = read("modules/project_manager.js")
        for endpoint in ("/api/projects/create", "/api/projects/switch",
                         "/api/projects/save"):
            idx = MOD.index(endpoint)
            snippet = MOD[max(0, idx - 120): idx + 200]
            self.assertRegex(snippet, r"fetchJson", endpoint)


class TestUnavailable503Ui(unittest.TestCase):
    def test_landscape_disabled_honestly(self):
        self.assertIn("not in this build", PRO)
        self.assertRegex(PRO, r"querySelectorAll\(\"button, input, select\"\)[\s\S]{0,300}el\.disabled = true")

    def test_no_invented_sdk07_fallback_numbers(self):
        for fake in ("|| 397", "|| 115", "|| 192", "|| 39", "|| 18", "|| 200"):
            self.assertNotIn(fake, PRO)

    def test_handlerless_buttons_disabled(self):
        sdk = read("modules/studio_segment_nav_sdk07.js")
        self.assertRegex(sdk, r"btnPatchOgfBinary[\s\S]{0,400}disabled")
        self.assertRegex(sdk, r"btnGenerateThmDds[\s\S]{0,200}disabled|disabled[\s\S]{0,200}btnGenerateThmDds")

    def test_no_fake_segment_numbers(self):
        seg = read("modules/studio_segment_nav_core.js")
        for fake in ("|| 764", ": 21)", '"1404 Sections"', "1,404"):
            self.assertNotIn(fake, seg)

    def test_console_exec_error_shown(self):
        # console_logs/exec lives in the extracted console panel module now and
        # goes through studioFetchJson (wired in as the local fetchJson), never
        # a raw fetch with no ok-check.
        idx = CONSOLE.index("/api/console_logs/exec")
        window = CONSOLE[max(0, idx - 120): idx + 600]
        self.assertIn("fetchJson", window)
        self.assertIn("studioFetchJson", CONSOLE)
        self.assertNotIn('fetch("/api/console_logs/exec"', CONSOLE)


class TestSdk07TabExtracted(unittest.TestCase):
    """M2.3 slice 16: the SDK07 preview tab lives in frontend/modules/sdk07_tab.js;
    studio_pro_tabs.js keeps only thin call-time delegates (zero dead inline copy)."""

    def test_sdk07_module_owns_backend_endpoints(self):
        MOD = read("modules/sdk07_tab.js")
        self.assertIn("export function createStudioSdk07Tab", MOD)
        self.assertIn("/api/sdk07/overview", MOD)
        self.assertIn("/api/sdk07/inspect", MOD)
        self.assertIn("/api/sdk07/validate", MOD)
        # Honest 503/absence handling, no invented fallback numbers.
        self.assertIn("backend 503", MOD)
        self.assertNotIn("|| 397", MOD)
        self.assertNotIn("|| 115", MOD)

    def test_sdk07_monolith_delegates_only(self):
        self.assertIn("window.createStudioSdk07Tab", PRO)
        self.assertIn("sdk07TabInstance", PRO)
        # No inline SDK07 state or implementation remains in the monolith --
        # only thin call-time delegates (wiring) do.
        self.assertNotIn("sdk07Data", PRO)
        self.assertNotIn("sdk07SubMode", PRO)
        self.assertNotIn("window._currentSdk07Items", PRO)
        self.assertNotIn('fetch("/api/sdk07/overview"', PRO)
        self.assertNotIn("fetch(`/api/sdk07/inspect", PRO)
        self.assertNotIn("fetch(\"/api/sdk07/validate\"", PRO)
        # German label removed from the UI (English-only rule); English label
        # lives in the module.
        self.assertNotIn("Skelett-Animationen", PRO)
        self.assertIn("Skeletal Animations", read("modules/sdk07_tab.js"))

    def test_sdk07_module_script_tag_in_index(self):
        self.assertIn('src="/modules/sdk07_tab.js?v=m23_slice_16"', INDEX_HTML)


class TestQuestPresetsAndPick(unittest.TestCase):
    def test_promise_cached_and_awaited(self):
        ov = read("modules/quest_graph_overview.js")
        self.assertIn("_questPresetsPromise", ov)
        self.assertNotIn("_questPresetsFetched = true;\n    fetch(", ov)
        self.assertRegex(ov, r"cachedQuestPresets = null;\s*_questPresetsPromise = null;")

    def test_pick_success_only_on_ok(self):
        ev = read("modules/quest_graph_events.js")
        fn = ev[ev.index("completeQuest3DPickAtPoint"):]
        fn = fn[: fn.index("toggleQuestLogicGuideModal")]
        self.assertRegex(fn, r"r\.ok && d && d\.ok|d\.ok && d\.object")
        self.assertRegex(fn, r"Pick failed|fehlgeschlagen|error", )


class TestPayloadMismatches(unittest.TestCase):
    def test_typecheck_summary_object(self):
        seg = read("modules/studio_segment_nav_typecheck.js")
        self.assertIn("data.summary", seg)
        self.assertRegex(seg, r"summary\.checks_passed|checksPassed")
        self.assertIn("/api/preflight", seg)
        self.assertIn("failed", seg[seg.index("triggerXrayPreFlightTypecheck"):][:2500])

    def test_cloner_section_id_no_invented_dltx(self):
        seg = read("modules/studio_segment_nav_cloner.js")
        self.assertIn("section_id:", seg)
        self.assertNotIn("new_section:", seg)
        self.assertNotIn("mod_system_quest_items.ltx", seg)

    def test_console_log_msg_fields(self):
        self.assertNotIn("message_en:", PRO)
        self.assertNotIn("message_ru:", PRO)
        # Paket AO: pro tabs log through appendStudioLog (delegated to
        # frontend/modules/console_panel.js, which owns the msg_en payload);
        # no silent raw console_logs/append fetch remains in pro_tabs or the
        # extracted QA harness (which uses the injected rt.appendStudioLog).
        self.assertNotIn('fetch("/api/console_logs/append"', PRO)
        QA = read("modules/studio_web_qa.js")
        self.assertIn("appendStudioLog", QA)
        self.assertNotIn('fetch("/api/console_logs/append"', QA)
        self.assertIn("msg_en, msg_ru:", CONSOLE)


class TestPlayMode(unittest.TestCase):
    def test_play_in_engine_backend_honest_launch_errors(self):
        eng = (ROOT / "backend" / "play_in_engine.py").read_text(encoding="utf-8")
        self.assertIn("launch_error", eng)
        self.assertIn("FORBIDDEN_PATH", eng)
        self.assertIn("STUDIO_FORBIDDEN_GAME_ROOT", eng)


class Test3dBugs(unittest.TestCase):
    def test_toolbar_presets_mapped(self):
        PL = read("modules/placement_bar.js")
        for key in ('"bandit"', '"boar"', '"medkit"', '"box"',
                    '"smart_terrain"', '"anomaly"', '"clone"'):
            self.assertIn(key, PL)

    def test_marquee_real_selection(self):
        MOD = read("modules/box_select.js")
        # The marquee selection call now lives in the extracted box_select
        # module (frontend/modules/box_select.js), which invokes the global
        # window.applyMarqueeSpawnSelection handler defined in index.html.
        self.assertIn("applyMarqueeSpawnSelection", MOD)
        self.assertIn("window.applyMarqueeSpawnSelection(hits)", MOD)
        # The global marquee handler lives in map_viewport_render.js (live
        # delegation from the shell), not inline in index.html.
        REND = read("modules/map_viewport_render.js")
        self.assertIn("window.applyMarqueeSpawnSelection = function (indices)", REND)
        # studio_pro_tabs.js no longer carries the inline box-select logic;
        # it only delegates at call time via the module factory.
        self.assertNotIn("function setupShiftDragBoxSelection", PRO)
        self.assertRegex(PRO, r"window\.createStudioBoxSelect[\s\S]{0,220}window\.studioBoxSelect\.attach\(\)")

    def test_wireframe_state_reapplied_after_atlas(self):
        # Atlas-/Splat-Callbacks rufen toggleMapLayers() erneut auf.
        MOD = read("modules/map_viewport_view.js")
        fn = MOD[MOD.index("export function toggleMapLayers"):]
        fn = fn[: fn.index("\n}\n")]
        self.assertIn("getSpawnOgfGroup()", fn)
        self.assertIn("studioPlacementGroup3D", fn)
        # Shell still invokes toggleMapLayers() from the keydown/QA handlers,
        # now living in the extracted init modules.
        MVP_INIT = read("modules/map_viewport_init.js")
        MVP_BOOT = read("modules/map_viewport_bootstrap.js")
        self.assertIn("toggleMapLayers();", MVP_INIT)
        self.assertIn("toggleMapLayers();", MVP_BOOT)
        # Shell delegates live to the module.
        MVP = read("modules/map_viewport.js")
        self.assertIn("window.toggleMapLayers = toggleMapLayers", MVP)

    def test_texture_toggle_honest_label(self):
        seg = read("modules/studio_segment_nav_grass.js")
        self.assertNotIn("Click for Original Grass & Detail DDS", seg)
        self.assertRegex(seg, r"Grass \(level\.details\)")

    def test_reset_camera_level_center(self):
        MOD = read("modules/map_viewport_view.js")
        fn = MOD[MOD.index("export function resetCamera"):]
        fn = fn[: fn.index("\n}\n")]
        self.assertIn("getLevelBoundsCenter", fn)
        self.assertNotIn("target.set(0, 0, 0)", fn)
        # Shell delegates live to the module.
        MVP = read("modules/map_viewport.js")
        self.assertIn("window.resetCamera = resetCamera", MVP)

    def test_select_spawn_syncs_list(self):
        MOD = read("modules/map_viewport_render.js")
        self.assertIn("dataset.spawnIndex", MOD)
        fn = MOD[MOD.index("export function selectSpawn(index"):]
        fn = fn[: fn.index("\nexport function openSelectedSpawnInOgfViewer")]
        self.assertIn("spawnList", fn)
        # Shell delegates live to the module.
        MVP = read("modules/map_viewport.js")
        self.assertIn("window.selectSpawn = selectSpawn", MVP)

    def test_rotation_degrees_in_inspector(self):
        self.assertIn("in degrees", INDEX_HTML)
        self.assertRegex(INDEX, r"180 / Math\.PI|Math\.PI / 180")

    def test_snap_defaults_unified(self):
        self.assertRegex(INDEX_HTML, r'<option value="0\.5"[^>]*selected')
        MOD = read("modules/map_viewport_render.js")
        self.assertIn("chkGridSnap3D", MOD[MOD.index("export function applyGridSnap"):][:900])
        # Shell delegates live to the module.
        MVP = read("modules/map_viewport.js")
        self.assertIn("window.applyGridSnap = applyGridSnap", MVP)

    def test_export_deploy_default_exports(self):
        PA = read("modules/project_actions.js")
        self.assertNotIn('deploy_target: "both"', V010)
        self.assertNotIn('deploy_target: "exports"', V010)
        # M2.3 slice 18: deploy_target: "exports" moved with
        # window.openExportDb0Modal to frontend/modules/project_actions.js;
        # v010 keeps only the thin call-time delegate.
        self.assertIn('deploy_target: "exports"', PA)


class TestModArchivePanelExtracted(unittest.TestCase):
    def test_mod_archive_panel_lives_in_its_own_module(self):
        MOD = read("modules/mod_archive_panel.js")
        PRO = read_pro_tabs_js()
        INDEX_HTML = read("index.html")
        # Single implementation: factory + singleton + legacy names live in the module.
        self.assertIn("export function createStudioModArchivePanel", MOD)
        self.assertIn("window.studioModArchivePanel", MOD)
        self.assertIn("window.openModArchivePanel", MOD)
        self.assertIn("window.openSingleQuestExportPanel", MOD)
        self.assertIn("/api/quests/export_mod", MOD)
        self.assertIn("Will write exports/", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/mod_archive_panel.js', INDEX_HTML)
        # The monolith no longer carries the inline panel DOM or its handlers.
        self.assertNotIn("modArchivePanel", PRO)
        self.assertNotIn("ensureModArchivePanel", PRO)
        self.assertNotIn("panel.id = \"modArchivePanel\"", PRO)
        self.assertNotIn("Will write exports/", PRO)


class TestDirPickerExtracted(unittest.TestCase):
    def test_dir_picker_lives_in_its_own_module(self):
        MOD = read("modules/dir_picker.js")
        V010 = read_v010_alpha_js()
        INDEX = read_shell_js()
        # Single implementation: factory + singleton + legacy delegate live in the module.
        self.assertIn("export function createStudioDirPicker", MOD)
        self.assertIn("window.studioDirPicker", MOD)
        self.assertIn("window.openCrossPlatformDirPicker", MOD)
        self.assertIn("/api/settings/list_dirs", MOD)
        self.assertIn("v010CrossDirPickerModal", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/dir_picker.js', INDEX_HTML)
        # The monolith no longer carries the inline picker DOM or render loop.
        self.assertNotIn("renderDirView", V010)
        self.assertNotIn("v010CrossDirPickerModal", V010)
        self.assertNotIn("btnSelectThisFolder", V010)
        self.assertNotIn("No subdirectories in this folder.", V010)
        # The legacy name stays wired as a thin delegate to the module (call-time).
        self.assertRegex(V010, r"window\.openCrossPlatformDirPicker[\s\S]{0,120}window\.studioDirPicker")


class TestRulerToolExtracted(unittest.TestCase):
    def test_ruler_tool_lives_in_its_own_module(self):
        MOD = read("modules/ruler_tool.js")
        TOOLBAR = read("modules/pro_toolbar.js")
        PRO = read_pro_tabs_js()
        INDEX = read_shell_js()
        # Single implementation: factory lives in the module.
        self.assertIn("export function createStudioRulerTool", MOD)
        self.assertIn("window.createStudioRulerTool", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/ruler_tool.js', INDEX_HTML)
        # The monolith no longer carries inline ruler state or drawing logic.
        self.assertNotIn("let rulerActive", PRO)
        self.assertNotIn("let rulerPoints", PRO)
        self.assertNotIn("let rulerGroup", PRO)
        self.assertNotIn("draw3DRulerLine", PRO)
        self.assertNotIn("Punkt 2 klicken", PRO)
        # The ruler wiring now lives in pro_toolbar.js (M2.3 slice 14), which
        # builds the ruler tool at call time and wires the canvas click to it.
        self.assertRegex(TOOLBAR, r"createStudioRulerTool[\s\S]{0,220}getCamera")
        self.assertIn("rulerTool.handleCanvasClick(ev)", TOOLBAR)
        # UI strings are English (regression guard for the ruler readout).
        self.assertIn("Click point 1...", MOD)
        self.assertIn("Click point 2...", MOD)


class TestBoxSelectExtracted(unittest.TestCase):
    def test_box_select_lives_in_its_own_module(self):
        MOD = read("modules/box_select.js")
        PRO = read_pro_tabs_js()
        INDEX = read_shell_js()
        # Single implementation: factory + window registration live in the module.
        self.assertIn("export function createStudioBoxSelect", MOD)
        self.assertIn("window.createStudioBoxSelect", MOD)
        self.assertIn("boxSelectOverlay", MOD)
        self.assertIn("getMarqueeSpawnPositions", MOD)
        self.assertIn("applyMarqueeSpawnSelection", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/box_select.js', INDEX_HTML)
        # The monolith no longer carries the inline box-select DOM or handlers.
        self.assertNotIn("function setupShiftDragBoxSelection", PRO)
        self.assertNotIn("overlay.id = \"boxSelectOverlay\"", PRO)
        self.assertNotIn("Echte Auswahl", PRO)
        self.assertNotIn("hinter der Kamera", PRO)
        # The thin call-time delegate wires the viewport + camera to the module.
        self.assertRegex(PRO, r"window\.createStudioBoxSelect[\s\S]{0,220}window\.studioBoxSelect\.attach\(\)")


class TestAutosaveUiExtracted(unittest.TestCase):
    def test_autosave_ui_lives_in_its_own_module(self):
        MOD = read("modules/autosave_ui.js")
        V010 = read_v010_alpha_js()
        INDEX = read_shell_js()
        # Single implementation: factory + window registration live in the module.
        self.assertIn("export function createStudioAutosaveUI", MOD)
        self.assertIn("window.createStudioAutosaveUI", MOD)
        # The module owns the /api/autosave fetch, the backup payload, the badge
        # styling, and the 15s periodic timer.
        self.assertIn("/api/autosave", MOD)
        self.assertIn("anomaly_studio_autosave_backup", MOD)
        self.assertIn("startPeriodic", MOD)
        self.assertIn("stopPeriodic", MOD)
        self.assertIn("15000", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/autosave_ui.js', INDEX_HTML)
        # The monolith delegates at call time instead of carrying inline logic.
        self.assertRegex(V010, r"window\.createStudioAutosaveUI[\s\S]{0,220}window\.studioAutosaveUI")
        self.assertIn("window.studioAutosaveUI.startPeriodic()", V010)
        self.assertIn("window.studioAutosaveEnabled = window.studioAutosaveUI.isEnabled()", V010)
        # Inline badge styling, the localStorage init read, the backup write and
        # the inline /api/autosave fetch moved to the module (zero dead inline copy).
        self.assertNotIn('badge.style.color = "#d29a86"', V010)
        self.assertNotIn('localStorage.getItem("anomaly_studio_autosave_enabled")', V010)
        self.assertNotIn("anomaly_studio_autosave_backup", V010)
        self.assertNotIn('fetch("/api/autosave"', V010)


class TestProToolbarExtracted(unittest.TestCase):
    def test_pro_toolbar_lives_in_its_own_module(self):
        MOD = read("modules/pro_toolbar.js")
        PRO = read_pro_tabs_js()
        INDEX = read_shell_js()
        # Single implementation: factory + window registration live in the module,
        # which delegates to ruler_tool.js and camera_bookmarks.js.
        self.assertIn("export function createStudioPro3DToolbar", MOD)
        self.assertIn("window.createStudioPro3DToolbar = createStudioPro3DToolbar;", MOD)
        self.assertIn("createStudioRulerTool", MOD)
        self.assertIn("createStudioCameraBookmarks", MOD)
        self.assertIn("Ruler: ", MOD)
        self.assertIn("Camera bookmarks...", MOD)
        self.assertIn("Save view", MOD)
        self.assertIn("Delete view", MOD)
        self.assertIn("Click point 2...", MOD)
        self.assertIn("getCamera", MOD)
        self.assertIn("getScene", MOD)
        self.assertIn("getControls", MOD)
        self.assertIn("containerEl", MOD)
        self.assertIn("viewportEl", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/pro_toolbar.js', INDEX_HTML)
        # The monolith no longer carries the inline toolbar DOM or the
        # ruler/camera wiring logic.
        self.assertNotIn("wrap.innerHTML = `", PRO)
        self.assertNotIn("window.createStudioRulerTool", PRO)
        self.assertNotIn("window.createStudioCameraBookmarks", PRO)
        self.assertNotIn("window.studioRulerTool = rulerTool", PRO)
        self.assertNotIn("window.studioCameraBookmarks = camBookmarks", PRO)
        self.assertNotIn("handleCanvasClick(ev)", PRO)
        self.assertNotIn("camBookmarks.save(", PRO)
        self.assertNotIn("camBookmarks?.deleteSelected()", PRO)
        self.assertNotIn("camBookmarks?.applySelected()", PRO)
        # The thin call-time delegate builds the module instance and mounts it.
        self.assertRegex(PRO, r"window\.createStudioPro3DToolbar[\s\S]{0,700}window\.studioPro3DToolbar\?\.inject\(\)")


class TestParticlesPanelExtracted(unittest.TestCase):
    def test_particles_panel_lives_in_its_own_module(self):
        MOD = read("modules/particles_panel.js")
        PRO = read_pro_tabs_js()
        INDEX = read_shell_js()
        # Single implementation: factory + window registration live in the module.
        self.assertIn("export function createStudioParticlesPanel", MOD)
        self.assertIn("window.createStudioParticlesPanel = createStudioParticlesPanel;", MOD)
        # The module owns the particle catalog fetch, preset presets, slider sync,
        # 2D canvas preview loop, and pt* DOM wiring.
        self.assertIn("/api/particles", MOD)
        self.assertIn('/api/save_particle', MOD)
        self.assertIn("ptPreviewCanvas", MOD)
        self.assertIn("Particle Preview", MOD)
        self.assertIn("Nothing to save: no particle effect selected", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/particles_panel.js', INDEX_HTML)
        # The monolith no longer carries inline particle state or logic.
        self.assertNotIn("let ptAnimId", PRO)
        self.assertNotIn("let ptParticles", PRO)
        self.assertNotIn("let ptConfig", PRO)
        self.assertNotIn("let particlesData", PRO)
        self.assertNotIn("let selectedParticle", PRO)
        self.assertNotIn("function loadParticlesCatalog", PRO)
        self.assertNotIn("function renderParticlesSidebar", PRO)
        self.assertNotIn("function wireParticleTabEvents", PRO)
        self.assertNotIn("particleShown", PRO)
        # The thin call-time delegate builds the module instance at call time.
        self.assertRegex(PRO, r"createStudioParticlesPanel[\s\S]{0,220}window\.studioParticlesPanel")
        self.assertRegex(PRO, r"window\.studioParticlesPanel\?\.loadCatalog\(\)")
        self.assertRegex(PRO, r"window\.studioParticlesPanel\?\.wireEvents\(\)")


class TestProjectManagerExtracted(unittest.TestCase):
    def test_project_manager_lives_in_its_own_module(self):
        MOD = read("modules/project_manager.js")
        V010 = read_v010_alpha_js()
        INDEX = read_shell_js()
        # Single implementation: factory + window registration live in the module.
        self.assertIn("export function createStudioProjectManager", MOD)
        self.assertIn("window.createStudioProjectManager = createStudioProjectManager;", MOD)
        self.assertIn("return { open };", MOD)
        # The module owns the project manifest/save/create/switch/export fetches.
        self.assertIn("/api/projects/save", MOD)
        self.assertIn("/api/projects/create", MOD)
        self.assertIn("/api/projects/switch", MOD)
        self.assertIn("/api/projects/generate_lua_spawns", MOD)
        self.assertIn("openExportDb0Modal", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/project_manager.js', INDEX_HTML)
        # The monolith no longer carries the inline modal DOM or handlers.
        self.assertNotIn("btnSaveProjManifest", V010)
        self.assertNotIn("btnCreateNewProj", V010)
        self.assertNotIn("btnRegenLuaSpawn", V010)
        self.assertNotIn("v010ProjectModal", V010)
        self.assertNotIn("Save project.anomaly & Generate Lua", V010)
        # The legacy name stays wired as a thin call-time delegate to the module.
        # The delegate comment block pushes createStudioProjectManager beyond
        # 200 chars after openProjectManagerModal (283 chars), so allow 700.
        self.assertRegex(V010, r"window\.openProjectManagerModal[\s\S]{0,700}window\.createStudioProjectManager")
        self.assertRegex(V010, r"await mgr\.open\(\)")


class TestProjectActionsExtracted(unittest.TestCase):
    def test_project_actions_live_in_their_own_module(self):
        MOD = read("modules/project_actions.js")
        V010 = read_v010_alpha_js()
        INDEX = read_shell_js()
        # Single implementation: factory + window registration live in the module.
        self.assertIn("export function createStudioProjectActions", MOD)
        self.assertIn("window.createStudioProjectActions = createStudioProjectActions;", MOD)
        self.assertIn("const api = { runLuaPlacerSimulation, openExportDb0Modal };", MOD)
        # The module owns both fetch payloads, the badge write and the toasts.
        self.assertIn("/api/projects/simulate_lua_spawns", MOD)
        self.assertIn("/api/export_db0", MOD)
        self.assertIn("Lua Placer simulation failed", MOD)
        self.assertIn(".db0 export failed", MOD)
        self.assertIn("Exported ", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/project_actions.js', INDEX_HTML)
        # The monolith no longer carries the inline fetch bodies or badge logic.
        self.assertNotIn("simulate_lua_spawns", V010)
        self.assertNotIn("PASS: ${res.spawned_first_update}", V010)
        self.assertNotIn("No PASS result", V010)
        self.assertNotIn("Exported ", V010)
        # The legacy names stay wired as thin call-time delegates to the module singleton.
        self.assertRegex(V010, r"window\.runLuaPlacerSimulation[\s\S]{0,120}window\.studioProjectActions")
        self.assertRegex(V010, r"window\.openExportDb0Modal[\s\S]{0,120}window\.studioProjectActions")
        self.assertIn("if (arguments.length === 0)", V010)
        self.assertIn("return pa.openExportDb0Modal();", V010)


class TestQuestInspectorExtracted(unittest.TestCase):
    def test_quest_inspector_lives_in_its_own_module(self):
        MOD = read("modules/quest_inspector.js")
        V010 = read_v010_alpha_js()
        INDEX = read_shell_js()
        # Single implementation: factory + window registration live in the module.
        self.assertIn("export function createStudioQuestInspector", MOD)
        self.assertIn("window.createStudioQuestInspector", MOD)
        self.assertIn("window.studioQuestInspector", MOD)
        # The module owns the persisted width key and the 280/780 clamp bounds.
        self.assertIn('STORAGE_KEY = "anomaly_qinspector_width"', MOD)
        self.assertIn("Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, n))", MOD)
        self.assertIn("280px", MOD)
        self.assertIn("780px", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/quest_inspector.js', INDEX_HTML)
        # The monolith no longer carries the inspector DOM or drag logic
        # (the two remaining ".sidebar-right"/"tab-quests" mentions in v010
        # belong to the map inspector and the QA harness, not this splitter).
        self.assertNotIn("qInspectorSplitter", V010)
        self.assertNotIn('storageSet("anomaly_qinspector_width"', V010)
        # The legacy name stays wired as a thin call-time delegate to the module.
        self.assertRegex(
            V010,
            r"function setupResizableQuestInspector[\s\S]{0,700}window\.studioQuestInspector\?\.init\(\)",
        )


class TestSpawnLoadCheckExtracted(unittest.TestCase):
    def test_spawn_load_check_lives_in_its_own_module(self):
        MOD = read("modules/spawn_load_check.js")
        V010 = read_v010_alpha_js()
        INDEX = read_shell_js()
        # Single implementation: factory + singleton live in the module.
        self.assertIn("export function createStudioSpawnLoadCheck", MOD)
        self.assertIn("window.createStudioSpawnLoadCheck", MOD)
        self.assertIn("window.studioSpawnLoadCheck", MOD)
        # The module owns the /api endpoint, the PASS/WARN/FAIL toast, the
        # console-panel reveal, and the pack-tab result-log write.
        self.assertIn("/api/spawn_load_check", MOD)
        self.assertIn("Spawn & Load Check complete:", MOD)
        self.assertIn("document.getElementById(\"packResultLog\")", MOD)
        self.assertIn("showStudioToast", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/spawn_load_check.js', INDEX_HTML)
        # The monolith no longer carries the inline fetch / toast / pack-log logic.
        self.assertNotIn('fetch("/api/spawn_load_check"', V010)
        self.assertNotIn("pass_count", V010)
        self.assertNotIn("Spawn & Load Check complete:", V010)
        self.assertNotIn("setStudioConsoleCollapsed", V010)
        # The legacy name stays wired as a thin call-time delegate to the module.
        self.assertRegex(
            V010,
            r"window\.runStudioSpawnLoadCheck[\s\S]{0,160}window\.studioSpawnLoadCheck\?\.run\(\)",
        )


class TestGizmoTransformExtracted(unittest.TestCase):
    def test_gizmo_transform_lives_in_its_own_module(self):
        MOD = read("modules/gizmo_transform.js")
        MVP = read("modules/map_viewport.js")
        MVP_INIT = read("modules/map_viewport_init.js")
        # Single implementation: factory + gizmo helpers live in the module.
        self.assertIn("export function createStudioGizmoTransform", MOD)
        self.assertIn("applySdkAxisLock", MOD)
        self.assertIn("setGizmoMode", MOD)
        self.assertIn("raycastGroundAt", MOD)
        self.assertIn("alignThreeObjectToNormal", MOD)
        self.assertIn("alignSpawnRotationToNormal", MOD)
        self.assertIn("fetchAiNodeSnap", MOD)
        self.assertIn("/api/nearest_ai_node", MOD)
        self.assertIn("AI_NODE_SNAP_MAX_DIST", MOD)
        # All browser/3D access is injected (no bare window/THREE at load).
        self.assertNotIn("window._sdkAxisLock = 'XYZ';", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/gizmo_transform.js', INDEX_HTML)
        # The viewport no longer carries the inline gizmo/normal/ground definitions.
        self.assertNotIn("function applySdkAxisLock", MVP)
        self.assertNotIn("function setGizmoMode", MVP)
        self.assertNotIn("function raycastGroundAt", MVP)
        self.assertNotIn("function alignThreeObjectToNormal", MVP)
        self.assertNotIn("function alignSpawnRotationToNormal", MVP)
        self.assertNotIn("function fetchAiNodeSnap", MVP)
        self.assertNotIn("window._sdkAxisLock = 'XYZ';", MVP)
        # The legacy window names stay wired as thin delegates to the module.
        # setGizmoMode delegates to gizmo.setGizmoMode (guarded; it no longer
        # references the removed local `setGizmoMode` binding).
        self.assertIn("window.applySdkAxisLock = gizmo.applySdkAxisLock", MVP_INIT)
        self.assertIn("window.setGizmoMode = (mode) => {", MVP_INIT)
        self.assertIn("gizmo?.setGizmoMode", MVP_INIT)
        self.assertIn("gizmo.setGizmoMode(mode)", MVP_INIT)
        self.assertNotIn("window.setGizmoMode = setGizmoMode;", MVP)
        self.assertIn("window.raycastGroundAt = gizmo.raycastGroundAt", MVP_INIT)
        self.assertIn("window.alignThreeObjectToNormal = gizmo.alignThreeObjectToNormal", MVP_INIT)
        self.assertIn("window.fetchAiNodeSnap = gizmo.fetchAiNodeSnap", MVP_INIT)
        # snapSelectedSpawnToGround (kept in the viewport) delegates to the
        # module's window.gizmo helpers; the viewport itself calls raycastGroundAt
        # and alignThreeObjectToNormal on the live gizmo instance during drag.
        self.assertIn("gizmo.raycastGroundAt(", MVP_INIT)
        self.assertIn("gizmo.alignThreeObjectToNormal(", MVP_INIT)
        # The state module consumes window.gizmo.raycastGroundAt for snap-to-ground.
        MOD_STATE = read("modules/map_viewport_inspector.js")
        self.assertIn("window.gizmo.raycastGroundAt(", MOD_STATE)


class TestXssAndMisc(unittest.TestCase):
    def test_eden_numeric_fields_coerced(self):
        # M2.3 slice 27: the Eden inspector lives in eden_editor.js; it must
        # coerce numeric fields before interpolating them (no raw values).
        eden = read("modules/eden_editor.js")
        self.assertNotIn("${ent.lvid}", eden)
        self.assertNotIn("${ent.gvid}", eden)
        self.assertNotIn("${ent.pos.join", eden)
        self.assertNotIn('value="${ent.radius', eden)
        self.assertIn("Number(ent.lvid)", eden)
        self.assertIn("Number(ent.gvid)", eden)
        self.assertIn("Number(ent.radius)", eden)
        self.assertIn("Number(v) || 0", eden)
        # The inline monolith inspector is gone (delegation only).
        self.assertNotIn("function showEdenEntityInspector", PRO)

    def test_autosave_badge_honest(self):
        # R1: the badge label moved with the header UI into
        # frontend/modules/studio_v010_ui.js.
        ui = read("modules/studio_v010_ui.js")
        self.assertRegex(ui, r"Meta-Autosave|Level/Campaign")
        self.assertNotIn("Meta-Autosave", read("studio_v010_alpha.js"))
        self.assertNotIn('autosave_ready: "Autosave: ON"', V010)

    def test_bookmarks_defensive_parse(self):
        pro = read_pro_tabs_js()
        toolbar = read("modules/pro_toolbar.js")
        mod = read("modules/camera_bookmarks.js")
        iv = read("modules/input_validation.js")
        # Camera-bookmark state, CRUD and persistence now live entirely in
        # frontend/modules/camera_bookmarks.js (M2.3 slice 13). The toolbar
        # module (frontend/modules/pro_toolbar.js, M2.3 slice 14) builds the
        # camera-bookmarks instance at call time and wires the buttons/dropdown
        # to it; the monolith only builds the pro-toolbar instance
        # (zero dead inline copy; the old loadCameraBookmarks/persistCameraBookmarks wrappers are gone).
        self.assertIn("createStudioCameraBookmarks({", toolbar)
        self.assertIn("window.studioCameraBookmarks = camBookmarks;", toolbar)
        self.assertIn("getCamera: get3DCamera,", pro)
        self.assertIn("getControls: get3DControls,", pro)
        self.assertIn("camBookmarks.save(", toolbar)
        self.assertIn("camBookmarks.deleteSelected()", toolbar)
        self.assertIn("camBookmarks.applySelected()", toolbar)
        self.assertNotIn("function loadCameraBookmarks()", pro)
        self.assertNotIn("function persistCameraBookmarks()", pro)
        self.assertNotIn("cameraBookmarkLoad(localStorage)", pro)
        self.assertNotIn("cameraBookmarkSave(localStorage, cameraBookmarks)", pro)
        self.assertNotIn("window.studioInputValidation.cameraBookmarkValidateName(", pro)
        self.assertNotIn("anomaly_cam_bookmarks_v1", pro)
        # The storage key, factory and all CRUD live in the module, which
        # reuses the pure validators from input_validation.js.
        self.assertIn("export function createStudioCameraBookmarks", mod)
        self.assertIn("anomaly_cam_bookmarks_v1", mod)
        self.assertIn("cameraBookmarkLoad(", mod)
        self.assertIn("cameraBookmarkSave(", mod)
        self.assertIn("cameraBookmarkValidateName(", mod)
        self.assertIn("function save(nameRaw) {", mod)
        self.assertIn("function deleteSelected() {", mod)
        self.assertIn("function applySelected() {", mod)
        self.assertIn("function refreshDropdown() {", mod)
        self.assertIn("window.createStudioCameraBookmarks = createStudioCameraBookmarks;", mod)
        # The pure validators themselves remain in input_validation.js.
        self.assertIn("export function cameraBookmarkLoad", iv)
        self.assertIn("export function cameraBookmarkSave", iv)
        self.assertIn("if (!Array.isArray(parsed)) return [];", iv)


class TestPlacePalette(unittest.TestCase):
    """M3.2: World left outliner gains a Place palette; palette spec is the
    primary preset source in placement_3d_workspace.getActivePlacementSpec."""

    def test_place_palette_section_in_index(self):
        self.assertIn('id="placePalette"', INDEX_HTML)
        self.assertIn('onclick="window.togglePlacePalette?.()"', INDEX_HTML)
        for chip in ("Quest Box", "Stalker", "Boar", "Medkit", "Stash", "Anomaly", "Smart Terrain"):
            self.assertIn(chip, INDEX_HTML)
        self.assertIn('window.placePalettePick?.(', INDEX_HTML)

    def test_place_palette_pick_exposed_in_map_viewport(self):
        MOD = read("modules/map_viewport_ui.js")
        self.assertIn("export function placePalettePick(section, mesh, category)", MOD)
        self.assertIn("export function togglePlacePalette()", MOD)
        self.assertIn("window.studioPlacePaletteSpec", MOD)
        self.assertIn("setGizmoMode('place')", MOD)
        # Shell delegates live to the module.
        MVP = read("modules/map_viewport.js")
        self.assertIn("window.placePalettePick = placePalettePick", MVP)
        self.assertIn("window.togglePlacePalette = togglePlacePalette", MVP)

    def test_ghost_spec_reads_palette_first(self):
        PL = read("modules/placement_bar.js")
        self.assertIn("M3.2 Place palette: palette pick wins over every other preset source.", PL)
        self.assertIn("const palette = window.studioPlacePaletteSpec;", PL)
        self.assertIn("if (palette && palette.mesh) {", PL)


if __name__ == "__main__":
    unittest.main()
