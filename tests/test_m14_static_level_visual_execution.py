"""Executes the real static-level visual selection instead of grepping it.

The old ``test_m14_viewport_gizmo_bugfixes.py`` asserted the static-level
selection by searching ``frontend/modules/static_level_visual.js`` for
literals.  It never asserts the bounding-box axis computation, so a one-line
behaviour break that leaves every asserted token intact still passes: swapping
``maxX - minX`` for ``maxY - minY`` changes the bbox from [10,2,4] to
[2,2,4] while all old greps stay green.

``static_level_visual.js`` already injects all browser/Three.js/DOM access
through its options and loads headless under Node.  This file therefore runs
the real ``createStudioStaticLevelVisual`` factory with a minimal geometry,
a fake THREE and a fake scene, and asserts the observable result: the proxy
is a wireframe with depthTest false and render order 995, its bbox and box
size come from the clicked component's true bounds, the inspector is
read-only and populated, the pick card and ring update, and clearing detaches
the gizmo, removes the proxy and restores the inspector.

Both scenarios are executed through the real module; no behaviour is asserted
by matching source text.  Run with:
    python3 -m unittest tests.test_m14_static_level_visual_execution
"""
from __future__ import annotations

import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "frontend" / "modules" / "static_level_visual.js"

NODE_SCRIPT = r"""
import assert from "assert";
import { createStudioStaticLevelVisual } from "__MODULE_URI__";

const scenario = process.argv[2];

const positions = [0,0,0, 10,0,0, 10,2,4, 0,2,4];
const indices = [0,1,2,0,2,3];
const geom = {
  index: { array: indices },
  getAttribute: (name) => name === "position" ? {
    getX: (i) => positions[i*3],
    getY: (i) => positions[i*3+1],
    getZ: (i) => positions[i*3+2],
  } : undefined,
};
const groups = [{ start: 0, count: 6, draws: [[0,6]], tex: "textures/ground.dds" }];

const fields = {};
const els = {};
for (const id of ["inspName","inspSection","inspPosX","inspPosY","inspPosZ",
                  "inspRotX","inspRotY","inspRotZ"]) {
  els[id] = { readOnly: false, value: "" };
}
const scene = {
  added: [],
  removed: null,
  add(o) { this.added.push(o); },
  remove(o) { this.removed = o; },
};
const ring = {
  pos: null,
  visible: false,
  position: { set: (...a) => { ring.pos = a; } },
};
const tc = { detached: false, object: null, detach() { this.detached = true; } };
const statusEl = { style: {}, textContent: "" };
let pick = null;

const fakeTHREE = {
  Mesh: class { constructor(geo, mat) { this.geometry = geo; this.material = mat; } },
  Group: class {
    constructor() {
      this.children = [];
      this.position = { set: (...a) => { this.pos = a; } };
      this.userData = {};
    }
    add(c) { this.children.push(c); }
  },
  BoxGeometry: class { constructor(w,h,d) { this.w = w; this.h = h; this.d = d; } },
  MeshBasicMaterial: class { constructor(opts) { Object.assign(this, opts); } },
};

const api = createStudioStaticLevelVisual({
  THREE: fakeTHREE,
  getGeomGroups: () => groups,
  getMapScene: () => scene,
  getTransformControl: () => tc,
  getSelectedStudioObjectId: () => null,
  setSelectedStudioObjectId: () => {},
  setSelectedStudioObjectIds: () => {},
  renderPlacedList: () => {},
  renderPlaced3DObjectsOnMap: () => {},
  setSelectedSpawnIndex: () => {},
  setInspectorField: (id, value) => {
    fields[id] = value;
    if (els[id]) els[id].value = value;
  },
  getSaveSpawnStatusEl: () => statusEl,
  getSelectionRingMesh: () => ring,
  updateUniversalPickCard: (...args) => { pick = args; },
  getEl: (id) => els[id],
  disposeObject3D: () => {},
});

const hit = {
  object: { geometry: geom },
  faceIndex: 0,
  point: { x: 5, y: 1, z: 2 },
};

function assertSelection(selected) {
  assert.ok(selected, "selection should be stored");
  assert.equal(selected.proxyGroup.children.length, 1, "proxy must contain one child");
  const mesh = selected.proxyGroup.children[0];
  assert.equal(mesh.material.wireframe, true, "proxy must be wireframe");
  assert.equal(mesh.material.depthTest, false, "proxy must disable depth test");
  assert.equal(mesh.material.color, 0x7d8a5f, "proxy colour wrong");
  assert.equal(mesh.material.opacity, 0.9, "proxy opacity wrong");
  assert.equal(mesh.renderOrder, 995, "proxy render order");
  // Component bounds are x[0,10], y[0,2], z[0,4]; a width/height swap or a
  // wrong axis must change this.
  assert.deepEqual(selected.bboxSize, [10, 2, 4],
    `bbox width/height/depth wrong: ${JSON.stringify(selected.bboxSize)}`);
  assert.deepEqual(selected.proxyGroup.userData.bboxSize, [10, 2, 4],
    "proxy userData bbox wrong");
  assert.deepEqual(
    [mesh.geometry.w, mesh.geometry.h, mesh.geometry.d],
    [10.08, 2.08, 4.08],
    "box size wrong",
  );
  assert.equal(els.inspName.readOnly, true, "inspector must be read-only");
  assert.equal(els.inspName.value, "level_visual_ground.dds_0", "inspector name wrong");
  assert.equal(els.inspSection.value, "static_level_visual");
  assert.ok(pick && pick[0] === "STATIC LEVEL GEOMETRY (read-only)",
    "pick card title wrong");
  assert.equal(statusEl.textContent.includes("Read-only: static level.geom"), true,
    "read-only notice missing");
  assert.equal(ring.visible, true, "selection ring must be shown");
  assert.deepEqual(ring.pos, [5, 0.08, 2], `ring position wrong: ${JSON.stringify(ring.pos)}`);
  assert.deepEqual(scene.added, [selected.proxyGroup], "proxy not added to scene");
}

function select() {
  assert.equal(api.selectStaticLevelVisualFromHit(hit), true, "selection should succeed");
  return api.getSelectedStaticVisual();
}

if (scenario === "select") {
  assertSelection(select());
  console.log("SELECTION_PASS");
} else if (scenario === "clear") {
  const selected = select();
  tc.object = selected.proxyGroup;
  api.clearSelectedStaticVisual();
  assert.equal(api.getSelectedStaticVisual(), null, "selection not cleared");
  assert.equal(scene.removed, selected.proxyGroup, "proxy not removed from scene");
  assert.equal(tc.detached, true, "gizmo not detached");
  assert.equal(els.inspName.readOnly, false, "inspector not restored to editable");
  for (const id of ["inspName","inspSection","inspPosX","inspPosY","inspPosZ",
                    "inspRotX","inspRotY","inspRotZ"]) {
    assert.equal(els[id].readOnly, false, `${id} not restored to editable`);
  }
  console.log("CLEAR_PASS");
} else {
  throw new Error("unknown scenario: " + scenario);
}
"""


def run_scenario(scenario: str) -> subprocess.CompletedProcess:
    script = NODE_SCRIPT.replace("__MODULE_URI__", MODULE.as_uri())
    with tempfile.TemporaryDirectory() as td:
        path = pathlib.Path(td) / "run_static_visual.mjs"
        path.write_text(script, encoding="utf-8")
        return subprocess.run(
            ["node", str(path), scenario],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60,
        )


class TestStaticLevelVisualExecution(unittest.TestCase):
    def test_selection_executes_wireframe_bbox_inspector_pick_and_ring(self):
        proc = run_scenario("select")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SELECTION_PASS", proc.stdout)

    def test_clear_detaches_gizmo_removes_proxy_and_restores_inspector(self):
        proc = run_scenario("clear")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("CLEAR_PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()