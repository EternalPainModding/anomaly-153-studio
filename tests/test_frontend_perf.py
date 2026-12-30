"""Frontend performance hardening (Phase 1.6, Nils: 'bissl auf
Performance achten'): bounded caches, history byte budget, shared
geometries/materials, dispose paths. Logic parts run under Node."""
import pathlib
import shutil
import subprocess
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"

NODE_SCRIPT = r"""
const assert = require("assert");
const { createLruCache } = require(process.argv[1] + "/frontend/studio_utils.js");
const { createStudioHistory } = require(process.argv[1] + "/frontend/studio_history.js");

// LRU: recency refresh + eviction callback + hard bound
const evicted = [];
const c = createLruCache(3, (k) => evicted.push(k));
c.set("a", 1); c.set("b", 2); c.set("c", 3);
assert.strictEqual(c.get("a"), 1);       // a now most-recent
c.set("d", 4);                            // evicts b (least recent)
assert.deepStrictEqual(evicted, ["b"]);
assert.strictEqual(c.size, 3);
assert.strictEqual(c.has("b"), false);
for (let i = 0; i < 1000; i++) c.set("k" + i, i);
assert.strictEqual(c.size, 3);            // never grows past the cap

// History byte budget: many large snapshots trim oldest first
const h = createStudioHistory({ limit: 200, maxBytes: 10000 });
const world = { value: "x".repeat(2000) };
for (let i = 0; i < 20; i++) {
  world.value = String(i) + "x".repeat(2000);
  h.recordSnapshot({
    kind: "spawn", label: "edit " + i,
    before: world.value,
    capture: () => world.value,
    restore: (snap) => { world.value = snap; },
  });
}
const st = h.state();
assert.ok(st.snapshotBytes <= 10000, "bytes " + st.snapshotBytes);
assert.ok(st.undoCount >= 1 && st.undoCount < 20, "count " + st.undoCount);
assert.strictEqual(st.undoLabel, "edit 19");  // newest survives
console.log("PERF_NODE_TESTS_PASS");
"""


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestPerfLogicNode(unittest.TestCase):
    def test_lru_and_history_byte_budget(self):
        proc = subprocess.run(
            ["node", "-e", NODE_SCRIPT, str(ROOT)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PERF_NODE_TESTS_PASS", proc.stdout)


class TestPerfWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.v010 = read_v010_alpha_js()

    def test_caches_bounded(self):
        mtc = (ROOT / "frontend" / "modules" / "map_texture_cache.js").read_text(encoding="utf-8")
        # The bounded texture/OGF caches were extracted from map_viewport.js
        # into map_texture_cache.js (live delegation), so they live in the
        # module now, not inline in the index shell.
        self.assertIn("createLruCache(256", mtc)   # textures
        self.assertIn("createLruCache(128", mtc)   # OGF data
        self.assertNotIn("const loadedTexCache = {}", self.index)
        self.assertNotIn("const loadedOgfPromiseCache = {}", self.index)
        # map_viewport.js delegates the cache consumers to the module
        # (map_viewport_render.js is the live consumer of map_texture_cache.js).
        self.assertIn("from \"./map_texture_cache.js\"", (ROOT / "frontend" / "modules" / "map_viewport_render.js").read_text(encoding="utf-8"))

    def test_no_quadratic_marker_highlight(self):
        # Highlight/rebuild loops must use the O(N) index set, not a
        # per-marker .some() scan over loaded OGF children (O(N*M)).
        # These helpers now live in map_viewport_render.js (live delegation).
        st = (ROOT / "frontend" / "modules" / "map_viewport_render.js").read_text(encoding="utf-8")
        for fn in ("export function updateSpawnMarkerHighlight() {",
                   "export function rebuildSpawnMarkers() {"):
            body = st.split(fn)[1].split("\n}\n")[0]
            self.assertNotIn(".some(", body, fn)
            self.assertIn("loadedSpawnOgfIndexSet()", body, fn)

    def test_shared_marker_and_placed_assets(self):
        mv_state = (ROOT / "frontend" / "modules" / "map_viewport_state.js").read_text(encoding="utf-8")
        self.assertIn("spawnMarkerMaterial", mv_state)
        render = (ROOT / "frontend" / "modules" / "placement_render.js").read_text(encoding="utf-8")
        self.assertIn("placedSharedAssets", render)
        # Per-object allocation in the placed render loop is gone.
        body = render[render.index("function renderPlaced3DObjectsOnMap()"):]
        body = body.split("\nwindow.renderPlaced3DObjectsOnMap = renderPlaced3DObjectsOnMap;")[0]
        self.assertNotIn("new THREE.RingGeometry", body)
        self.assertNotIn("new THREE.ConeGeometry", body)
        self.assertNotIn("new THREE.BoxGeometry", body)

    def test_project_generation_wired(self):
        utils = (FE / "studio_utils.js").read_text(encoding="utf-8")
        self.assertIn("activeStudioProjectGeneration", utils)
        self.assertIn("project_generation", utils)
        # R1: the active-project badge (and its generation write) lives in
        # frontend/modules/studio_v010_project_badge.js.
        badge = (FE / "modules" / "studio_v010_project_badge.js").read_text(encoding="utf-8")
        self.assertIn("data.project_generation", badge)
        self.assertNotIn("data.project_generation", self.v010)
        # Tab-4 export must use the active project, not hard-coded default.
        # The implementation lives in export_workflow.js (R1 split); the
        # legacy shim is kept in the check so the contract is pinned either way.
        packer = ((FE / "modules" / "db0_packer_tab.js").read_text(encoding="utf-8")
                  + "\n"
                  + (FE / "modules" / "export_workflow.js").read_text(encoding="utf-8"))
        self.assertNotIn("{ project: 'default', mod_name:", packer)
        self.assertIn("window.activeStudioProjectId || 'default'", packer)

    def test_dispose_paths_present(self):
        rnd = (ROOT / "frontend" / "modules" / "map_viewport_render.js").read_text(encoding="utf-8")
        lvl = (ROOT / "frontend" / "modules" / "map_viewport_level.js").read_text(encoding="utf-8")
        insp = (ROOT / "frontend" / "modules" / "map_viewport_inspector.js").read_text(encoding="utf-8")
        total = rnd.count("disposeStudioObject3D(") + lvl.count("disposeStudioObject3D(") + insp.count("disposeStudioObject3D(")
        self.assertGreaterEqual(total, 8)
        mods = ("render", "ghost", "gizmo", "crud", "group", "state", "bar", "inspector", "level", "quest", "3d_workspace")
        total = sum((ROOT / "frontend" / "modules" / f"placement_{m}.js").read_text(encoding="utf-8").count("disposeStudioObject3D") for m in mods)
        self.assertGreaterEqual(total, 2)


if __name__ == "__main__":
    unittest.main()
