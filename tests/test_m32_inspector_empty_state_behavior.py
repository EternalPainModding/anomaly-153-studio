"""M3.2 §5.2: execute the real Inspector clear/select/level-reset code.

The previous ``test_m32_inspector_empty_state.py`` only grepped function bodies
for the show/hide assignments. A grep stays green when the behaviour behind the
string is broken (wrong element id, early return, swapped show/hide) as long as
the literal survives. These tests import the real ES modules and call the real
``clearInspector()``, ``selectSpawn()`` and ``finalizeLevelLoad()`` against a
minimal DOM, so those regressions fail here.

The DOM is a deliberate boundary fake: it implements the tiny subset the
modules touch (getElementById/querySelectorAll/createElement, style/value/
textContent/classList/appendChild). All production logic under test is the
real module code; only browser objects are faked at the boundary.
"""
import json
import pathlib
import subprocess
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
INSPECTOR = (ROOT / "frontend" / "modules" / "map_viewport_inspector.js").resolve().as_uri()
RENDER = (ROOT / "frontend" / "modules" / "map_viewport_render.js").resolve().as_uri()
STATE = (ROOT / "frontend" / "modules" / "map_viewport_state_core.js").resolve().as_uri()
LEVEL_ENTITIES = (ROOT / "frontend" / "modules" / "map_viewport_level_entities.js").resolve().as_uri()

# Shared headless DOM + THREE boundary. Runs before the real modules are imported
# so their top-level code sees the same globals the browser provides.
COMMON = r"""
const __els = new Map();
function __makeEl(id) {
  return {
    id, value: "", textContent: "", innerHTML: "", disabled: false, checked: false,
    style: {}, dataset: {}, children: [],
    classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } },
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {}, removeEventListener() {},
    querySelectorAll() { return []; }, querySelector() { return null; },
    setAttribute(k, v) { this[k] = v; },
  };
}
const __doc = {
  getElementById(id) { if (!__els.has(id)) __els.set(id, __makeEl(id)); return __els.get(id); },
  querySelectorAll() { return []; },
  querySelector() { return null; },
  createElement(tag) { return __makeEl("created-" + tag); },
  addEventListener() {}, removeEventListener() {},
  body: __makeEl("body"),
};
globalThis.window = globalThis;
globalThis.document = __doc;
globalThis.THREE = {
  Vector3: class { constructor(...a) { this.a = a; } set(x, y, z) { this.x = x; this.y = y; this.z = z; } },
  Object3D: class { constructor() { this.children = []; this.visible = true; this.userData = {}; } add(c) { this.children.push(c); } remove(c) {} traverse(cb) { this.children.forEach((c) => { cb(c); c.traverse && c.traverse(cb); }); } },
  Group: class { constructor() { this.children = []; this.visible = true; this.userData = {}; } add(c) { this.children.push(c); } remove(c) {} traverse(cb) { this.children.forEach((c) => { cb(c); c.traverse && c.traverse(cb); }); } },
  Mesh: class { constructor() { this.children = []; this.visible = true; this.userData = {}; this.material = null; this.position = { set() {} }; } add(c) {} },
  Points: class { constructor() { this.children = []; this.visible = true; this.userData = {}; this.position = { set() {} }; } add(c) {} },
  OctahedronGeometry: class { constructor() {} },
  BufferGeometry: class { setAttribute() {} },
  Float32BufferAttribute: class { constructor() {} },
  PointsMaterial: class { constructor() {} },
  MeshLambertMaterial: class { constructor() {} },
  DoubleSide: 2,
};
const failures = [];
function check(name, cond, actual, expected) {
  if (!cond) failures.push(`${name}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
}
function finish(payload) {
  payload.ok = failures.length === 0;
  payload.failures = failures.slice();
  console.log(JSON.stringify(payload));
}
"""

CLEAR_JS = COMMON + r"""
const insp = await import("__INSPECTOR__");
const ids = [
  "inspName", "inspSection", "inspVisual", "inspPosX", "inspPosY", "inspPosZ",
  "inspRotX", "inspRotY", "inspRotZ", "inspGvid", "inspLvid",
  "pickTypeBadge", "pickCoordBadge", "pickTitle", "pickSubtitle", "pickDeepBody",
  "saveSpawnStatus", "btnDeleteSpawn", "inspectorEditFields", "inspectorEmptyState",
  "universalPickCard",
];
for (const id of ids) {
  const e = __doc.getElementById(id);
  e.value = "keep"; e.textContent = "keep"; e.disabled = false; e.style.display = "block";
}
__doc.getElementById("sentinelPanel").value = "keep";
insp.clearInspector();
const obs = {
  editHidden: __doc.getElementById("inspectorEditFields").style.display,
  emptyShown: __doc.getElementById("inspectorEmptyState").style.display,
  delDisabled: __doc.getElementById("btnDeleteSpawn").disabled,
  badge: __doc.getElementById("pickTypeBadge").textContent,
  coord: __doc.getElementById("pickCoordBadge").textContent,
  title: __doc.getElementById("pickTitle").textContent,
  subtitle: __doc.getElementById("pickSubtitle").textContent,
  deep: __doc.getElementById("pickDeepBody").textContent,
  status: __doc.getElementById("saveSpawnStatus").textContent,
  nameCleared: __doc.getElementById("inspName").value,
  posXCleared: __doc.getElementById("inspPosX").value,
  pickCardHidden: __doc.getElementById("universalPickCard").style.display,
  sentinelKept: __doc.getElementById("sentinelPanel").value,
};
check("empty state is revealed", obs.emptyShown === "", obs.emptyShown, "");
check("edit fields are hidden", obs.editHidden === "none", obs.editHidden, "none");
check("delete button is disabled", obs.delDisabled === true, obs.delDisabled, true);
check("type badge reads No selection", obs.badge === "No selection", obs.badge, "No selection");
check("coordinate badge reset", obs.coord === "—", obs.coord, "—");
check("pick title reset", obs.title === "Click an object in the 3D viewport", obs.title, "Click an object in the 3D viewport");
check("pick subtitle reset", obs.subtitle === "Spawns, 3D models, patrol points, AI NavMesh, or buildings/terrain", obs.subtitle, "Spawns, 3D models, patrol points, AI NavMesh, or buildings/terrain");
check("deep body reset", obs.deep === "Nothing selected yet.", obs.deep, "Nothing selected yet.");
check("save status cleared", obs.status === "", obs.status, "");
check("name field cleared", obs.nameCleared === "", obs.nameCleared, "");
check("position field cleared", obs.posXCleared === "", obs.posXCleared, "");
check("pick card hidden", obs.pickCardHidden === "none", obs.pickCardHidden, "none");
check("unrelated panel left alone", obs.sentinelKept === "keep", obs.sentinelKept, "keep");
finish(obs);
"""

SELECT_JS = COMMON + r"""
const state = await import("__STATE__");
const render = await import("__RENDER__");
const storeCalls = [];
window.studioStore = {
  select: (ids, opts) => storeCalls.push([ids, opts]),
  clearSelection: () => storeCalls.push(["clearSelection"]),
};
window.studioStaticLevelVisual = {
  clearSelectedStaticVisual() {},
  applyInspectorTransformFieldsReadOnly() {},
};
window.renderPlacedList = () => {};
window.refreshPlacedQuestBinding = () => {};
window.selectionRingMesh = { position: { set() {} }, visible: false };

state.setCurrentSpawns([{
  idx: 0, spawn_id: 0, entity_name: "Bob", section_name: "z",
  position: [1, 2, 3], rotation: [0, 0, 0],
  game_vertex_id: 5, level_vertex_id: 6, visual: "",
}]);
state.setSelectedSpawnIndex(-1);
state.setEditorMode("select");
for (const id of ["inspName", "inspSection", "inspVisual", "inspPosX", "inspPosY", "inspPosZ",
                 "inspRotX", "inspRotY", "inspRotZ", "inspGvid", "inspLvid"]) {
  __doc.getElementById(id).value = "stale";
}
__doc.getElementById("inspectorEditFields").style.display = "none";
__doc.getElementById("inspectorEmptyState").style.display = "block";
__doc.getElementById("universalPickCard").style.display = "none";

render.selectSpawn(0, false);
const level = state.getCurrentLevel();
const expectedId = `spawn:${level}:0`;
const obs = {
  editShown: __doc.getElementById("inspectorEditFields").style.display,
  emptyHidden: __doc.getElementById("inspectorEmptyState").style.display,
  pickShown: __doc.getElementById("universalPickCard").style.display,
  name: __doc.getElementById("inspName").value,
  section: __doc.getElementById("inspSection").value,
  posX: String(__doc.getElementById("inspPosX").value),
  posY: String(__doc.getElementById("inspPosY").value),
  posZ: String(__doc.getElementById("inspPosZ").value),
  rotX: String(__doc.getElementById("inspRotX").value),
  gvid: String(__doc.getElementById("inspGvid").value),
  lvid: String(__doc.getElementById("inspLvid").value),
  selectedIndex: state.getSelectedSpawnIndex(),
  storeSelects: storeCalls.filter((c) => c[0] !== "clearSelection"),
  ringVisible: window.selectionRingMesh.visible,
};
check("edit fields are shown", obs.editShown === "", obs.editShown, "");
check("empty state is hidden", obs.emptyHidden === "none", obs.emptyHidden, "none");
check("pick card is shown", obs.pickShown === "", obs.pickShown, "");
check("spawn name populated", obs.name === "Bob", obs.name, "Bob");
check("section populated", obs.section === "z", obs.section, "z");
check("position X populated", obs.posX === "1", obs.posX, "1");
check("position Y populated", obs.posY === "2", obs.posY, "2");
check("position Z populated", obs.posZ === "3", obs.posZ, "3");
check("rotation populated", obs.rotX === "0", obs.rotX, "0");
check("GVID populated", obs.gvid === "5", obs.gvid, "5");
check("LVID populated", obs.lvid === "6", obs.lvid, "6");
check("selection index set", obs.selectedIndex === 0, obs.selectedIndex, 0);
check("store selection made", obs.storeSelects.length === 1 && obs.storeSelects[0][0][0] === expectedId, obs.storeSelects, [[ [expectedId], { active: expectedId, mode: "translate", kind: "spawn" } ]]);
check("selection ring visible", obs.ringVisible === true, obs.ringVisible, true);
finish(obs);
"""

FINALIZE_JS = COMMON + r"""
const state = await import("__STATE__");
const entities = await import("__LEVEL_ENTITIES__");

const storeCalls = [];
window.studioStore = { select: () => {}, clearSelection: () => storeCalls.push("clearSelection") };
window.studioStaticLevelVisual = { clearSelectedStaticVisual() {}, applyInspectorTransformFieldsReadOnly() {} };
window.renderPlacedList = () => {};
window.refreshPlacedQuestBinding = () => {};
window.selectionRingMesh = { position: { set() {} }, visible: true };
window.transformControl = { detach() {}, attach() {} };
window.mapScene = { add() {}, traverse() {} };
window.mapControls = { target: { set() {} }, update() {} };
window.mapCamera = { position: { set() {} } };
window.showStudioToast = () => {};
window.refreshPlacedObjectsForLevel = () => Promise.resolve();
window._realTexturesEnabled = false;

state.setCurrentSpawns([{
  idx: 0, spawn_id: 0, entity_name: "Bob", section_name: "z",
  position: [1, 2, 3], rotation: [0, 0, 0],
  game_vertex_id: 5, level_vertex_id: 6, visual: "",
}]);
state.setSelectedSpawnIndex(0);
for (const id of ["inspName", "inspectorEditFields", "inspectorEmptyState", "universalPickCard", "btnDeleteSpawn"]) {
  const e = __doc.getElementById(id);
  e.value = "keep"; e.textContent = "keep"; e.disabled = false; e.style.display = "block";
}

await entities.finalizeLevelLoad({
  levelName: "test_level",
  loadToken: 1,
  geomState: {},
  aiState: {},
  aiData: { total_nodes: 0, positions: [], covers: [] },
  spData: { spawns: [], patrols: {} },
  meshes: [],
  geomEarly: null,
  catCounts: [0, 0, 0, 0, 0],
  totalTriangles: 0,
  bounds: { minX: 0, minY: 0, minZ: 0, maxX: 10, maxY: 10, maxZ: 10 },
  tracker: { setFinalMeta() {} },
  isCurrent: () => true,
  describePartialLoad: () => ({ notes: [], toast: null }),
});

const obs = {
  selectedIndex: state.getSelectedSpawnIndex(),
  editHidden: __doc.getElementById("inspectorEditFields").style.display,
  emptyShown: __doc.getElementById("inspectorEmptyState").style.display,
  delDisabled: __doc.getElementById("btnDeleteSpawn").disabled,
  nameCleared: __doc.getElementById("inspName").value,
  clearCalls: storeCalls.slice(),
};
check("level load clears the selection", obs.selectedIndex === -1, obs.selectedIndex, -1);
check("level load hides the edit fields", obs.editHidden === "none", obs.editHidden, "none");
check("level load reveals the empty state", obs.emptyShown === "", obs.emptyShown, "");
check("level load disables delete", obs.delDisabled === true, obs.delDisabled, true);
check("level load clears inspector fields", obs.nameCleared === "", obs.nameCleared, "");
check("level load clears the shared store selection", obs.clearCalls.includes("clearSelection"), obs.clearCalls, ["clearSelection"]);
finish(obs);
"""


def run_js(template: str, **tokens) -> dict:
    js = template
    for key, value in tokens.items():
        js = js.replace(f"__{key.upper()}__", value)
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", js],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = [line for line in proc.stdout.splitlines() if line.startswith("{")]
    assert lines, proc.stdout + proc.stderr
    return json.loads(lines[-1])


class InspectorRealBehaviorTests(unittest.TestCase):
    def test_clear_inspector_resets_the_whole_panel(self):
        r = run_js(CLEAR_JS, INSPECTOR=INSPECTOR)
        self.assertTrue(r["ok"], "\n".join(r["failures"]))
        self.assertEqual(r["emptyShown"], "", "clearInspector must reveal the empty state")

    def test_select_spawn_shows_fields_and_populates_them(self):
        r = run_js(
            SELECT_JS,
            STATE=STATE,
            RENDER=RENDER,
        )
        self.assertTrue(r["ok"], "\n".join(r["failures"]))
        self.assertEqual(r["selectedIndex"], 0)
        self.assertEqual(r["emptyHidden"], "none")

    def test_level_load_finalization_resets_selection_inspector_and_store(self):
        r = run_js(
            FINALIZE_JS,
            STATE=STATE,
            LEVEL_ENTITIES=LEVEL_ENTITIES,
        )
        self.assertTrue(r["ok"], "\n".join(r["failures"]))
        self.assertEqual(r["selectedIndex"], -1, "a fresh level must not auto-select spawn 0")
        self.assertEqual(r["emptyShown"], "", "level load must reveal the empty state")


if __name__ == "__main__":
    unittest.main()
