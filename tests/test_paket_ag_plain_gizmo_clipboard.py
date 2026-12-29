"""Paket AG: plain (no-texture) mode, gizmo world/local,
clipboard persistence across browser restarts.

The three logic cores are extracted from the shipped frontend
files and executed for real under Node (fake materials /
localStorage stubs), so the tests prove behaviour, not just
that strings exist.  Wiring that needs a browser (checkbox,
select, late-OGF re-apply) is pinned by string checks, and the
headless sight check is documented in docs/AUDIT.md (Paket AG).
"""
import pathlib
import subprocess
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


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


class TestPlainModeLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.index_html = read("index.html")
        cls.view = read("modules/map_viewport_view.js")
        cls.core = extract(
            cls.view, "const _plainMaterialStash",
            "export function applyGizmoSpace")

    def test_plain_stash_and_exact_restore(self):
        out = run_node(self.core + """
const tex = {id: "atlas"};
function mat(map, hex, vc) {
  return {map, vertexColors: vc, needsUpdate: false,
    color: {h: hex, getHex() { return this.h; },
            setHex(v) { this.h = v; }}};
}
const atlas = mat(tex, 0xffffff, false);
const tinted = mat(tex, 0x88aa66, false);
const marker = mat(null, 0x42c87a, false);
applyPlainToMaterial(atlas, true);
applyPlainToMaterial(tinted, true);
applyPlainToMaterial(marker, true);
console.log(JSON.stringify({
  atlasMap: atlas.map, atlasColor: atlas.color.h,
  tintedColor: tinted.color.h, markerColor: marker.color.h,
  markerTouched: _plainMaterialStash.has(marker)}));
applyPlainToMaterial(atlas, true);  // idempotent, no re-stash
applyPlainToMaterial(atlas, false);
applyPlainToMaterial(tinted, false);
applyPlainToMaterial(marker, false);
console.log(JSON.stringify({
  restored: atlas.map === tex, atlasColor: atlas.color.h,
  tintedColor: tinted.color.h, vc: atlas.vertexColors}));
""")
        lines = out.strip().splitlines()
        self.assertIn('"atlasMap":null', lines[0])
        self.assertIn('"atlasColor":10132114', lines[0])  # 0x9a9a92 plain
        self.assertIn('"tintedColor":10132114', lines[0])  # plain view mode overrides tint
        self.assertIn('"markerTouched":false', lines[0])
        self.assertIn('"restored":true', lines[1])
        self.assertIn('"atlasColor":16777215', lines[1])  # white back

    def test_wiring_checkbox_and_late_materials(self):
        self.assertIn('id="chkPlainTextures"', self.index_html)
        self.assertIn("Plain (no textures)", self.index_html)
        # Late atlas/splat/spawn-OGF arrivals re-run the layer pass, so they
        # join plain/wireframe instead of popping in textured.
        self.assertGreaterEqual(
            self.index.count("toggleMapLayers()"), 3)
        # toggleMapLayers now lives in map_viewport_view.js (no dead inline
        # copy left in v010); the shell delegates to it live.  v010 may
        # still *call* window.toggleMapLayers?.() but must not define it.
        v010 = read_v010_alpha_js()
        self.assertNotIn("function toggleMapLayers", v010)
        self.assertNotIn("toggleMapLayers =", v010)
        self.assertNotIn("const toggleMapLayers", v010)
        self.assertNotIn("let toggleMapLayers", v010)
        self.assertIn("export function toggleMapLayers", self.view)
        # Honest scope in the tooltip: markers/ghost excluded.
        self.assertIn("Markers, rings and the placement ghost",
                      self.index_html)


class TestGizmoSpaceLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.index_html = read("index.html")
        cls.view = read("modules/map_viewport_view.js")
        cls.core = extract(
            cls.view, "export function applyGizmoSpace",
            "export function toggleMapLayers")

    def test_world_local_and_corrupt_value(self):
        out = run_node("""
let transformControl = {space: "world",
  setSpace(s) { this.space = s; }};
let stored = {};
global.localStorage = {setItem(k, v) { stored[k] = v; }};
// Paket AR: persistence goes through studioStorageSet now.
global.window = {studioStorageSet(k, v) { stored[k] = v; return true; },
                 transformControl};
global.document = {getElementById: () => sel};
let sel = {value: "world"};
""" + self.core + """
console.log(applyGizmoSpace("local"), transformControl.space,
            sel.value, stored.anomaly_studio_gizmo_space);
console.log(applyGizmoSpace("sideways"), transformControl.space);
console.log(applyGizmoSpace(undefined), transformControl.space);
""")
        lines = out.strip().splitlines()
        self.assertEqual(lines[0], "local local local local")
        self.assertEqual(lines[1], "world world")
        self.assertEqual(lines[2], "world world")

    def test_wiring_select_persisted_and_honest_scale_note(self):
        self.assertIn('id="gizmoSpaceSelect"', self.index_html)
        self.assertIn("Gizmo: World", self.index_html)
        self.assertIn("Gizmo: Local", self.index_html)
        self.assertIn("Scale is always local", self.index_html)
        self.assertIn("anomaly_studio_gizmo_space", self.index)


class TestClipboardPersistenceLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = read("modules/placement_state.js")
        cls.core = extract(
            cls.state, "function validatedStoredClipboard",
            "window.studioPlacedClipboard = null;")

    def test_valid_restore_and_story_id_dropped(self):
        out = run_node(self.core + """
const good = JSON.stringify({source_level: "l03_agroprom",
  objects: [{name: "crate", section: "box", mesh: "m.ogf",
             category: "item", group: "base", x: 1, y: 2, z: 3,
             rot_y: 90, scale: 1, story_id: "secret_unique"}]});
const r = validatedStoredClipboard(good);
console.log(r.source_level, r.objects.length,
            JSON.stringify(r.objects[0].story_id));
""")
        self.assertEqual(out.strip(), 'l03_agroprom 1 ""')

    def test_corrupt_or_oversized_never_half_restores(self):
        out = run_node(self.core + """
const cases = [
  "not json", "null", "[]", "{}",
  JSON.stringify({source_level: "x", objects: []}),
  JSON.stringify({source_level: "x", objects: [{section: ""}]}),
  JSON.stringify({source_level: "x",
    objects: [{section: "s", x: "1", y: 0, z: 0}]}),
  JSON.stringify({source_level: "x",
    objects: [{section: "s", x: 0, y: 0, z: 0, scale: 99}]}),
  JSON.stringify({source_level: "x",
    objects: [{section: "s".repeat(129), x: 0, y: 0, z: 0}]}),
  JSON.stringify({source_level: "x",
    objects: Array.from({length: 1001},
      () => ({section: "s", x: 0, y: 0, z: 0}))}),
];
console.log(cases.map(c => String(validatedStoredClipboard(c))).join(","));
""")
        self.assertEqual(out.strip(), ",".join(["null"] * 10))

    def test_wiring_persist_and_honest_failure_toast(self):
        state = read("modules/placement_state.js")
        grp = read("modules/placement_group_clipboard.js")
        self.assertIn("anomaly_studio_placed_clipboard_v1", state)
        self.assertIn('story_id: ""', state)
        self.assertIn("survives a restart", grp)
        self.assertIn("only lives for this session", grp)
        # Handbook prose removed 2026-12-21 (shortcuts only); the
        # persistence wiring above is the real pin.


if __name__ == "__main__":
    unittest.main()
