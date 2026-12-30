from pro_tabs_sources import read_pro_tabs_js
"""Paket AP: honest partial loads / silent caps / storage failures.

Next layer after Paket AO, found by scanning the remaining
catch-to-null and silent-cap sites: (1) level.geom/level.ai fetch
failures were catch(() => null) -- a dead backend read exactly
like a level without those files ("plain buildings, 0 AI", no
reason, sampled AI points uncounted); (2) a corrupt
particles_custom.json was swallowed server-side (except: pass),
saved preview presets silently vanished; (3) meta-autosave wrote
its browser backup before the backend fetch, so a throwing
localStorage blocked the real save, and the autosave toggle died
on a throwing setItem; (4) the quest bind dropdown silently
capped level spawns at 400 (a bound spawn past the cap vanished
from the select) and the typecheck toast silently capped error
lines at 5.

Cores are extracted from the shipped frontend and executed for
real under Node; the particles payload is tested against the
real backend helper in a temp dir.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def extract(text, start, end):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def run_node(code):
    proc = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


class TestLevelPartialLoad(unittest.TestCase):
    def test_helper_under_node(self):
        lvl = read("modules/map_viewport_level.js")
        helper = extract(
            lvl, "function describeLevelPartialLoad",
            "async function loadLevel3DInner")
        code = f"""
global.window = {{}};
{helper}
const out = {{}};
out.ok = describeLevelPartialLoad(
  {{status: "ok"}}, {{status: "ok"}},
  {{total_nodes: 100, sampled_nodes: 100}});
out.missing = describeLevelPartialLoad(
  {{status: "missing"}}, {{status: "missing"}}, null);
out.errors = describeLevelPartialLoad(
  {{status: "error", detail: "Failed to fetch"}},
  {{status: "error", detail: "HTTP 500"}}, null);
out.sampled = describeLevelPartialLoad(
  {{status: "ok"}}, {{status: "ok"}},
  {{total_nodes: 893360, sampled_nodes: 25000}});
console.log(JSON.stringify(out));
"""
        out = json.loads(run_node(code))
        self.assertEqual(out["ok"], {"notes": [], "toast": None})
        self.assertIsNone(out["missing"]["toast"])
        self.assertIn("no level.geom", out["missing"]["notes"][0])
        self.assertIn("no level.ai", out["missing"]["notes"][1])
        self.assertIn("level.geom unavailable: Failed to fetch",
                      out["errors"]["toast"])
        self.assertIn("level.ai unavailable: HTTP 500",
                      out["errors"]["toast"])
        self.assertIn("Reload the level to retry",
                      out["errors"]["toast"])
        self.assertIn("sampled 25,000/893,360",
                      out["sampled"]["notes"][0])

    def test_wiring(self):
        lvl = read("modules/map_viewport_level.js")
        ent = read("modules/map_viewport_level_entities.js")
        mesh = read("modules/map_viewport_level_meshes.js")
        # No more reason-swallowing catches on the optional overlays.
        self.assertNotIn(
            "fetch(`/api/level_geom/${lvlEnc}`, { signal: loadSignal })"
            ".catch(() => null)", lvl)
        self.assertNotIn(
            "fetch(`/api/level_ai/${lvlEnc}?max_nodes=25000`, "
            "{ signal: loadSignal }).catch(() => null)", lvl)
        self.assertIn("_optionalFetch", lvl)
        self.assertIn("geomRes.status === 404", lvl)
        self.assertIn("aiRes.status === 404", lvl)
        self.assertIn("invalid response (no positions)", lvl)
        self.assertIn("empty/truncated response", lvl)
        self.assertIn("_partialNote", ent)
        # Corrupt geom payload lands in the meta line too (mesh decoder).
        self.assertIn("corrupt payload (${e.message})", mesh)


class TestParticlesOverridesWarning(unittest.TestCase):
    def test_corrupt_custom_warns_and_catalog_loads(self):
        import server
        with tempfile.TemporaryDirectory() as td:
            idx = pathlib.Path(td)
            (idx / "particles_index.json").write_text(json.dumps({
                "total": 1, "categories": [],
                "particles": [{"name": "fire", "color": "#111"}]}), encoding="utf-8")
            (idx / "particles_custom.json").write_text("{broken", encoding="utf-8")
            data = server._particles_catalog_payload(idx)
            self.assertEqual(data["particles"][0]["color"], "#111")
            self.assertIn("could not be loaded",
                          data["custom_overrides_warning"])
            self.assertIn("not", data["custom_overrides_warning"])

    def test_non_object_custom_warns(self):
        import server
        with tempfile.TemporaryDirectory() as td:
            idx = pathlib.Path(td)
            (idx / "particles_custom.json").write_text("[1, 2]", encoding="utf-8")
            data = server._particles_catalog_payload(idx)
            self.assertEqual(data["particles"], [])
            self.assertIn("custom_overrides_warning", data)

    def test_valid_custom_merges_without_warning(self):
        import server
        with tempfile.TemporaryDirectory() as td:
            idx = pathlib.Path(td)
            (idx / "particles_index.json").write_text(json.dumps({
                "total": 1, "categories": [],
                "particles": [{"name": "fire", "color": "#111"}]}), encoding="utf-8")
            (idx / "particles_custom.json").write_text(json.dumps(
                {"fire": {"color": "#f00"}}), encoding="utf-8")
            data = server._particles_catalog_payload(idx)
            self.assertEqual(data["particles"][0]["color"], "#f00")
            self.assertNotIn("custom_overrides_warning", data)

    def test_frontend_surfaces_warning(self):
        module = read("modules/particles_panel.js")
        pro = read_pro_tabs_js()
        # The particle panel now lives in frontend/modules/particles_panel.js
        # (M2.3 slice 22); studio_pro_tabs.js only delegates to it.
        self.assertIn("data.custom_overrides_warning", module)
        self.assertIn("particlesData.custom_overrides_warning", module)
        self.assertNotIn("particlesData.custom_overrides_warning", pro)


class TestAutosaveStorage(unittest.TestCase):
    def test_cores_under_node(self):
        # The autosave core logic now lives in frontend/modules/autosave_ui.js
        # (M2.3 slice 12). Run it under Node with a fake env: backup throws ->
        # backend save still runs; toast once per session; toggle with throwing
        # storage is safe and never crashes.
        mod_path = str(ROOT / "frontend" / "modules" / "autosave_ui.js")
        code = f'''
const {{ createStudioAutosaveUI }} = require({mod_path!r});
let toasts = [];
let fetchCalls = 0;
let storageThrows = true;
const storage = {{
  getItem: () => null,
  setItem: (k, v) => {{ if (storageThrows) throw new Error("quota"); }},
}};
global.document = {{ getElementById: () => null }};
const ui = createStudioAutosaveUI({{
  storage,
  getBadgeEl: () => null,
  getCampaignSelect: () => null,
  getCurrentLevel: () => "l01_escape",
  isLevelLoading: () => false,
  fetchJson: async () => {{ fetchCalls += 1; return {{ ok: true }}; }},
  showToast: (m, e) => toasts.push([m, e]),
  t: (k) => k,
  lang: () => "en",
}});
let out = {{}};
ui.runAutosaveNow().then((first) => {{
  out.first = first;
  out.fetchCalls = fetchCalls;
  out.toast1 = toasts[toasts.length - 1];
  return ui.runAutosaveNow();
}}).then(() => {{
  out.toastCountAfterSecond = toasts.length;
  ui.toggleAutosave(false);
  out.enabled = ui.isEnabled();
  out.toggleToast = toasts[toasts.length - 1];
  storageThrows = false;
  ui.toggleAutosave(true);
  out.toggleOkToast = toasts[toasts.length - 1];
  console.log(JSON.stringify(out));
}});
'''
        out = json.loads(run_node(code))
        self.assertTrue(out["first"])
        self.assertGreaterEqual(out["fetchCalls"], 1)
        self.assertIn("browser backup could not be written", out["toast1"][0])
        self.assertTrue(out["toast1"][1])
        # Second run: no toast spam (once per session).
        self.assertEqual(out["toastCountAfterSecond"], 1)
        self.assertFalse(out["enabled"])
        self.assertIn("session only", out["toggleToast"][0])
        self.assertNotIn("session only", out["toggleOkToast"][0])

    def test_init_getitem_guarded(self):
        # The localStorage read at init is wrapped in try/catch so a blocked
        # or full store never kills the autosave toggle / init; it now lives
        # in the extracted module (frontend/modules/autosave_ui.js).
        mod = read("modules/autosave_ui.js")
        self.assertIn('storage.getItem("anomaly_studio_autosave_enabled")', mod)
        self.assertIn("catch (e)", mod)
        self.assertIn("enabled = true", mod)


class TestSilentCaps(unittest.TestCase):
    def test_bind_dropdown_cap_and_bound_kept(self):
        # The 400-spawn cap and the kept bound-spawn option live in the
        # extracted builder form; the shell only delegates to it.
        form = read("modules/quest_graph_inspector_builder_form.js")
        self.assertIn("allBoundSpawns", form)
        self.assertIn("boundSpawnExtra", form)
        self.assertIn("Showing first 400 of", form)
        self.assertIn("${boundSpawnNote}", form)
        shell = read("modules/quest_graph_inspector_quest.js")
        self.assertIn("buildQuestBuilderInspector(n, presets)", shell)

    def test_typecheck_error_cap_named(self):
        seg = read("modules/studio_segment_nav_typecheck.js")
        self.assertIn("more error(s)", seg)
        self.assertIn("/api/preflight", seg)
        self.assertIn("data.errors", seg)

    def test_shortcuts_tab_only_no_handbook(self):
        # Handbook removed 2026-12-21 (shortcuts only, per Nils).
        pro = read_pro_tabs_js()
        self.assertIn("Keyboard & Mouse Shortcuts", pro)
        self.assertNotIn("Complete Handbook", pro)


if __name__ == "__main__":
    unittest.main()
