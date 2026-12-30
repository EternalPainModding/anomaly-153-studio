from pro_tabs_sources import read_pro_tabs_js
"""Paket AL: honest saves/loads in quest, Eden, particle,
landscape and SDK07 panels.

Found scanning for the largest remaining solvable items after
Paket AK: (1) campaign/dialog graph loads treated an ok:false
"not found" body as an empty graph, armed it as the persistence
baseline (reset claimed success, next edit saved empty over
real) and a network failure left the old graph on screen under
the new identity with autosave disarmed, console-only;
(2) quest template/node/tip saves, quest-item spawn, particle
preset and Zone Director save were silent on ok:false and
unhandled rejections on network failure (Eden also held the
last native alert() fallback); (3) Zone Director placement
invented LVID/GVID 1 when level.ai was missing and the Eden
level sync silently kept the previous level's entities;
(4) landscape steps left "Loading..." standing on a network
throw, compile with no heights did nothing at all, and the
SDK07 tab rendered on null data after a network failure.

Graph-load cores are extracted from the shipped frontend and
executed for real under Node with the real studioFetchJson.
"""
import json
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def read_inspector_sources():
    """The M3b inspector shell plus its focused behavior modules."""
    return "".join(
        (FE / "modules" / name).read_text(encoding="utf-8")
        for name in (
            "quest_graph_inspector.js",
            "quest_graph_inspector_quest.js",
            "quest_graph_inspector_dialog.js",
            "quest_graph_inspector_builder_form.js",
            "quest_graph_inspector_builder_events.js",
            "quest_graph_inspector_tips.js",
        )
    )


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


class TestGraphLoadHonesty(unittest.TestCase):
    def _run_loads(self, fetch_impl):
        ov = (ROOT / "frontend" / "modules" / "quest_graph_overview.js"
              ).read_text(encoding="utf-8")
        campaign = extract(ov, "export async function loadFreshCampaignGraph",
                           "export async function loadCampaignGraph")
        dialog = extract(ov, "export async function loadFreshDialogGraph",
                         "function questEmptyStateHtml")
        # Module `export` is not valid under `node -e` (CommonJS).
        campaign = campaign.replace("export async function", "async function")
        dialog = dialog.replace("export async function", "async function")
        code = f"""
const u = require({json.dumps(str(FE / "studio_utils.js"))});
const state = {{
  currentGraph: {{nodes: [{{id: "keep"}}], edges: []}},
  currentLayoutMode: "tree",
  selectedQuestNode: null,
  _graphIdentity: {{kind: "quest", graph_id: "custom"}},
  _graphPersistReady: true,
  _graphPersistDisabled: false,
}};
global.state = state;
let historyClears = 0, arms = 0, renders = 0;
global.window = {{
  studioFetchJson: u.studioFetchJson,
  studioHistory: {{clearKinds: () => historyClears++}},
}};
global.fetch = {fetch_impl};
function computeHierarchicalGraphLayout() {{}}
function renderQuestSidebarList() {{ renders++; }}
function renderBlueprintGraph() {{ renders++; }}
async function selectBlueprintNode(n) {{ state.selectedQuestNode = n; }}
function armGraphPersistenceBaseline() {{ arms++; }}
{campaign}
{dialog}
(async () => {{
  const results = {{}};
  for (const [name, fn] of [["campaign", loadFreshCampaignGraph],
                            ["dialog", loadFreshDialogGraph]]) {{
    try {{ await fn("nope"); results[name] = "resolved"; }}
    catch (e) {{ results[name] = "threw:" + e.message; }}
  }}
  console.log(JSON.stringify({{results, currentGraph: state.currentGraph,
    currentLayoutMode: state.currentLayoutMode, historyClears, arms, renders}}));
}})();
"""
        out = run_node(code)
        return json.loads(out.strip().splitlines()[-1])

    def test_not_found_body_throws_and_keeps_canvas(self):
        r = self._run_loads(
            "async () => ({ok: true, status: 200, json: async () => "
            "({ok: false, error: 'Campaign not found: nope', "
            "nodes: [], edges: []})})")
        self.assertTrue(r["results"]["campaign"].startswith("threw:"))
        self.assertIn("not found", r["results"]["campaign"])
        self.assertTrue(r["results"]["dialog"].startswith("threw:"))
        # Canvas, layout, history and baseline untouched.
        self.assertEqual(r["currentGraph"]["nodes"][0]["id"], "keep")
        self.assertEqual(r["currentLayoutMode"], "tree")
        self.assertEqual(r["historyClears"], 0)
        self.assertEqual(r["arms"], 0)
        self.assertEqual(r["renders"], 0)

    def test_network_failure_throws_and_keeps_canvas(self):
        r = self._run_loads(
            "async () => { throw new Error('Failed to fetch'); }")
        self.assertIn("Failed to fetch", r["results"]["campaign"])
        self.assertIn("Failed to fetch", r["results"]["dialog"])
        self.assertEqual(r["currentGraph"]["nodes"][0]["id"], "keep")
        self.assertEqual(r["arms"], 0)

    def test_malformed_graph_throws(self):
        r = self._run_loads(
            "async () => ({ok: true, status: 200, "
            "json: async () => ({ok: true})})")
        self.assertIn("no nodes/edges", r["results"]["campaign"])
        self.assertIn("no nodes/edges", r["results"]["dialog"])
        self.assertEqual(r["currentGraph"]["nodes"][0]["id"], "keep")

    def test_failed_load_restores_previous_identity(self):
        ov = (ROOT / "frontend" / "modules" / "quest_graph_overview.js"
              ).read_text(encoding="utf-8")
        sb = (ROOT / "frontend" / "modules" / "quest_graph_sidebar.js"
              ).read_text(encoding="utf-8")
        self.assertIn("const prevIdentity = { ...state._graphIdentity };", ov)
        self.assertIn("state._graphIdentity = prevIdentity;", ov)
        self.assertIn("previous graph kept", ov)
        self.assertIn("Dialog '${el.dataset.did}' could not be loaded", sb)


class TestHonestSaveSites(unittest.TestCase):
    def test_quest_saves_report_failure(self):
        insp = read_inspector_sources()
        for marker in ("Template NOT saved:",
                       "Quest item NOT spawned:",
                       "Quest node NOT saved to LTX/XML:",
                       "Tip NOT saved:",
                       "backend returned no object"):
            self.assertIn(marker, insp, marker)
        for url in ("/api/quests/save_template",
                    "/api/quests/save_node",
                    "/api/save_loadscreen_tip"):
            self.assertIn(f'window.studioFetchJson("{url}"', insp, url)

    def test_particle_and_eden_save_report_failure(self):
        pro = read_pro_tabs_js()
        module = read("modules/particles_panel.js")
        # The particle save flow now lives in frontend/modules/particles_panel.js
        # (M2.3 slice 22); studio_pro_tabs.js only delegates to it.
        self.assertIn('fetchJson("/api/save_particle"', module)
        self.assertIn("(preset not stored)", module)
        self.assertNotIn('window.studioFetchJson("/api/save_particle"', pro)
        self.assertNotIn("(preset not stored)", pro)
        # Eden save lives in eden_editor.js (M2.3 slice 27) behind the
        # injected fetchJson; the monolith only builds the instance.
        eden = read("modules/eden_editor.js")
        self.assertIn('fetchJson("/api/eden/save"', eden)
        self.assertIn("was NOT saved:", eden)
        self.assertNotIn('window.studioFetchJson("/api/eden/save"', pro)
        self.assertNotIn("function showEdenEntityInspector", pro)
        # Last native alert fallback is gone from the frontend.
        for name in ("studio_pro_tabs.js", "studio_v010_alpha.js",
                     "studio_segment_nav.js",
                     "index.html"):
            self.assertNotIn("|| alert)", read(name), name)

    def test_eden_never_invents_ai_ids(self):
        pro = read_pro_tabs_js()
        self.assertNotIn("let lvid = 1, gvid = 1", pro)
        self.assertNotIn("nd.game_vertex_id || 1", pro)
        self.assertIn("let lvid = 0, gvid = 0;", pro)
        self.assertIn("entity placed with LVID/GVID 0", pro)
        # Level sync: malformed/failed load says so and retries.
        self.assertIn("Eden campaign response is malformed", pro)
        self.assertIn("lastCheckedLevel = \"\";", pro)
        self.assertIn("previous state; it will retry", pro)

    def test_landscape_and_sdk07_failures_are_visible(self):
        pro = read_pro_tabs_js()
        for url in ("/api/landscape/fetch_opentopomap",
                    "/api/landscape/import_heightmap",
                    "/api/landscape/preset",
                    "/api/landscape/compile_cform"):
            self.assertIn(f'"{url}"', pro, url)
        self.assertIn("Nothing to compile:", pro)
        self.assertIn("could not be read in the browser", pro)
        # M2.3 slice 16: the SDK07 load-failure messages moved verbatim into
        # frontend/modules/sdk07_tab.js; the monolith keeps only a thin
        # delegate wired to window.createStudioSdk07Tab.
        sdk07 = read("modules/sdk07_tab.js")
        self.assertIn("SDK 0.7 preview index could not be loaded", sdk07)
        self.assertIn("reopen the tab to retry", sdk07)
        self.assertIn("window.createStudioSdk07Tab", pro)

    def test_shortcuts_tab_only_no_handbook(self):
        # Handbook removed 2026-12-21 (shortcuts only, per Nils).
        pro = read_pro_tabs_js()
        self.assertIn("Keyboard & Mouse Shortcuts", pro)
        self.assertNotIn("Complete Handbook", pro)


if __name__ == "__main__":
    unittest.main()
