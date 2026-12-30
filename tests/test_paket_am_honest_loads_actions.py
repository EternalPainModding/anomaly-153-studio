from pro_tabs_sources import read_pro_tabs_js
"""Paket AM: honest loads/actions, next layer after Paket AL.

Found scanning for the largest remaining solvable items:
(1) the startup level overview was console-only on failure and
then read as "No levels found -- set the Anomaly path", and the
OGF/LTX list searches treated ok:false as an empty mount (plus
unhandled rejections on network failure); (2) Spawn & Load Check
toasted "complete: undefined PASS..." as success for an ok:false
body and the Lua placer badge printed "PASS: undefined/undefined"
before its ok check, while Lua regeneration was silent on
ok:false; (3) both .db0 export paths left "Compiling..." standing
or did nothing visible on a network failure; (4) the settings
folder picker / native browse / importable-mods list / language
save / project badge all failed silently (stale or misleading
state), and the picker hid its 250-subdirectory cap; (5) quest
overview ok:false rendered fake zero counts, quest presets and
the particle catalog failed silently / as "no catalog".

Index cores are extracted from the shipped frontend and executed
for real under Node; the rest is wiring-pinned.
"""
import json
import pathlib
import re
import subprocess
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def read_export_workflow_js():
    """R1 split: the Tab 5 implementation lives in export_workflow.js.

    Strip ESM export keywords so the existing extraction harness (plain
    concatenated script executed with node -e) can run the real logic.
    """
    return re.sub(r"^export ", "", read("modules/export_workflow.js"), flags=re.M)


def extract(text, start, end):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def run_node(code):
    proc = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


class TestIndexListAndExportHonesty(unittest.TestCase):
    def _run(self, fetch_impl):
        index = read_shell_js()
        impl = read_export_workflow_js()
        helper = extract(index, "const pathListState",
                         "async function searchOgfList")
        ogf = extract(index, "async function searchOgfList",
                      "function reloadCurrentOgf")
        ltx = extract(index, "function ensureLtxLazyTree",
                      "async function loadLtxFile")
        preflight_ui = extract(impl, "function formatPreflightReportLines",
                               "async function buildDbArchive")
        db0 = extract(impl, "async function buildDbArchive",
                      "// === TAB 5: unified pre-flight")
        code = f"""
let ogfLazyTree = null;
let ltxLazyTree = null;
function createVfsLazyTree() {{
  return {{ load: async () => {{}}, resetToRoot: async () => {{}}, getPrefix: () => "" }};
}}
const els = {{}};
function mkEl(id) {{
  return els[id] || (els[id] = {{
    id, value: "", textContent: "", innerHTML: "",
    className: "", style: {{}}, children: [],
    appendChild(c) {{ this.children.push(c); }}, setAttribute() {{}},
  }});
}}
global.document = {{
  getElementById: mkEl,
  createElement: () => ({{className: "", style: {{}}, children: [],
    textContent: "", innerHTML: "", onclick: null, title: "",
    appendChild(c) {{ this.children.push(c); }}, setAttribute() {{}},
    append(...c) {{ this.children.push(...c); }}}}),
}};
let toasts = [];
global.window = {{showStudioToast: (m, e) => toasts.push([m, e])}};
global.escapeHtml = (s) => String(s).replace(/&/g, "&amp;")
  .replace(/</g, "&lt;");
global.loadOgfModel = () => {{}};
global.loadLtxFile = () => {{}};
global.fetch = {fetch_impl};
{helper}
{ogf}
{ltx}
{preflight_ui}
{db0}
els.packModNameInput = mkEl("packModNameInput"); els.packModNameInput.value = "TestMod";
els.packOutputName = mkEl("packOutputName"); els.packOutputName.value = "out.db0";
els.preflightSummaryPanel = mkEl("preflightSummaryPanel");
(async () => {{
  const ogfRes = await searchOgfList();
  const ltxRes = await searchLtxList();
  await buildDbArchive();
  console.log(JSON.stringify({{
    ogfRes, ltxRes, toasts,
    ogfChild: (els.ogfList.children[0] || {{}}).textContent || "",
    ltxHeader: els.ltxFilesHeader.textContent,
    ltxHtml: els.ltxList.innerHTML,
    packLog: els.packResultLog.textContent,
  }}));
}})();
"""
        return json.loads(run_node(code).strip().splitlines()[-1])

    def test_ok_false_is_not_an_empty_mount(self):
        out = self._run(
            "async () => ({ok: false, status: 500, json: async () => "
            "({ok: false, error: 'index corrupt'})})")
        self.assertEqual(out["ogfRes"], [])
        self.assertIn("could not be loaded (index corrupt)",
                      out["ogfChild"])
        self.assertIn("not an empty mount", out["ogfChild"])
        self.assertEqual(out["ltxHeader"], "LTX Configs (?)")
        self.assertIn("could not be loaded (index corrupt)",
                      out["ltxHtml"])
        self.assertIn("index corrupt", out["packLog"])
        self.assertIn(".db0 export failed", out["packLog"])
        self.assertNotIn("Compiling", out["packLog"])

    def test_network_failure_is_not_silent(self):
        out = self._run(
            "async () => { throw new Error('Failed to fetch'); }")
        self.assertIn("could not be loaded (Failed to fetch)",
                      out["ogfChild"])
        self.assertIn("could not be loaded (Failed to fetch)",
                      out["ltxHtml"])
        self.assertIn("Nothing was packed", out["packLog"])
        self.assertTrue(any("export failed" in m
                            for m, _e in out["toasts"]))

    def test_real_empty_and_truncated_stay_honest(self):
        out = self._run(
            "async (url) => ({ok: true, status: 200, json: async () => "
            "url.includes('ltx_list') "
            "? {matches: ['a.ltx'], total: 900, truncated: true} "
            ": url.includes('export_db0') "
            "? {ok: true, output_db0: 'x.db0', size_bytes: 10, "
            "verified_toc_count: 1, verified_files: ['a']} "
            ": {matches: [], total: 0, truncated: false}})")
        self.assertIn("No OGF models in the mounted data",
                      out["ogfChild"])
        self.assertEqual(
            out["ltxHeader"],
            "LTX Configs (1 of 900 shown, refine search)")
        self.assertIn("SUCCESS!", out["packLog"])


class TestDirPickerTruncation(unittest.TestCase):
    def test_backend_reports_cap(self):
        import sys
        sys.path.insert(0, str(ROOT / "backend"))
        import settings_service
        with tempfile.TemporaryDirectory() as td:
            for i in range(260):
                pathlib.Path(td, f"sub{i:03d}").mkdir()
            res = settings_service.list_filesystem_dirs(td)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["subdirs"]), 250)
        self.assertEqual(res["total_subdirs"], 260)
        self.assertTrue(res["truncated"])


class TestWiringPins(unittest.TestCase):
    def test_overview_failure_not_empty_installation(self):
        index = read_shell_js()
        ui = read("modules/map_viewport_ui.js")
        self.assertIn("Level overview could not be loaded", index)
        self.assertIn("do not change paths for this", ui)
        self.assertIn("!Array.isArray(data.levels)", index)

    def test_spawn_check_and_lua_sim_no_fake_pass(self):
        v010 = read_v010_alpha_js()
        MOD = read("modules/project_actions.js")
        SPAWN = read("modules/spawn_load_check.js")
        # M2.3 slice 21: the moved module keeps the endpoint and the
        # call-time delegate; the ok:false guard itself is executed below
        # (a token grep cannot see a removed guard).
        self.assertIn("/api/spawn_load_check", SPAWN)
        self.assertIn("window.studioSpawnLoadCheck", SPAWN)
        # Executed counterpart: real module + ok:false body with valid counts.
        from test_paket_am_moved_logic_executed import (
            TestMovedSpawnLuaHonesty as _MovedLogic)
        _MovedLogic("test_spawn_ok_false_with_valid_counts_does_not_show_pass"
                    ).test_spawn_ok_false_with_valid_counts_does_not_show_pass()
        self.assertRegex(
            v010,
            r"window\.runStudioSpawnLoadCheck[\s\S]{0,160}window\.studioSpawnLoadCheck\?\.run\(\)",
        )
        self.assertNotIn("pass_count", v010)
        self.assertNotIn('fetch("/api/spawn_load_check"', v010)
        self.assertNotIn("Spawn & Load Check complete:", v010)
        # M2.3 slice 18: window.runLuaPlacerSimulation moved to
        # frontend/modules/project_actions.js; v010 keeps only a thin
        # call-time delegate. The ok-check-before-PASS-badge ordering (no
        # fake PASS for an ok:false body) survives in the module.
        self.assertIn("async function runLuaPlacerSimulation", MOD)
        self.assertIn('if (!r.ok || !d || d.ok === false)', MOD)
        self.assertIn("No PASS result", MOD)
        self.assertLess(MOD.index("d.ok === false"),
                        MOD.index("PASS: ${res.spawned_first_update}"))
        # v010 keeps only the thin delegate to the module singleton; no
        # inline fetch payload or badge logic remains.
        self.assertRegex(v010, r"window\.runLuaPlacerSimulation[\s\S]{0,120}window\.studioProjectActions")
        self.assertNotIn("simulate_lua_spawns", v010)

    def test_silent_settings_paths_now_speak(self):
        v010 = read_v010_alpha_js()
        MOD = read("modules/settings_modal.js")
        DIR = read("modules/dir_picker.js")
        PM = read("modules/project_manager.js")
        PA = read("modules/project_actions.js")
        UI = read("modules/studio_v010_ui.js")
        BADGE = read("modules/studio_v010_project_badge.js")
        # R1: the language-save and badge honesty strings moved with their
        # modules; v010 keeps only thin delegates.
        for needle in ("saving it failed", "Project: ?", "may be stale"):
            self.assertIn(needle, UI + "\n" + BADGE)
            self.assertNotIn(needle, v010)
        # M2.3 slice 19: the settings modal (Mod list could not be loaded /
        # Native folder dialog failed) moved to
        # frontend/modules/settings_modal.js; v010 keeps only the thin lazy
        # delegate.
        for needle in ("Mod list could not be loaded", "Native folder dialog failed"):
            self.assertIn(needle, MOD)
        self.assertNotIn("Mod list could not be loaded", v010)
        self.assertNotIn("Native folder dialog failed", v010)
        self.assertIn("modules/settings_modal.js", read("index.html"))
        self.assertIn("window.createStudioSettingsModal", v010)
        self.assertRegex(v010, r"window\.studioSettingsModal\.open\(")
        self.assertIn("settings module failed to load", v010)
        # M2.3 slice 18: "Nothing was packed" (.db0 export error honesty)
        # moved with window.openExportDb0Modal to
        # frontend/modules/project_actions.js; v010 keeps only the thin
        # call-time delegate.
        self.assertIn("Nothing was packed", PA)
        self.assertNotIn("Nothing was packed", v010)
        # M2.3 slice 15: the Lua spawn regenerate honesty string moved with
        # the Project Workspace Manager modal into project_manager.js;
        # v010 keeps only the thin call-time delegate.
        self.assertIn("Lua spawn script was NOT regenerated", PM)
        # Paket AM: the folder-picker error UI and the truncation notice
        # were extracted from v010 into frontend/modules/dir_picker.js
        # (M2.3 slice 9); v010 keeps only the thin call-time delegate.
        for needle in (
                "Folder list could not be loaded",
                "Showing first ${subdirs.length} of ",
                "${res.total_subdirs} subdirectories"):
            self.assertIn(needle, DIR)
        self.assertRegex(v010, r"window\.openCrossPlatformDirPicker[\s\S]{0,120}window\.studioDirPicker")

    def test_quest_and_particle_loads(self):
        pro = read("modules/quest_graph_overview.js")
        module = read("modules/particles_panel.js")
        self.assertIn("overview.ok === false", pro)
        self.assertIn("Quest presets could not be loaded", pro)
        # Particle load/failure UI moved to the module (M2.3 slice 22).
        self.assertIn("!Array.isArray(data.particles)", module)
        self.assertIn("catalog failed to load", module)
        self.assertNotIn("!Array.isArray(data.particles)", pro)
        self.assertNotIn("catalog failed to load", pro)


if __name__ == "__main__":
    unittest.main()
