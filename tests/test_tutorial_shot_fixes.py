"""Tutorial-shot fixes: invisible visuals, F framing, zoom.

Executed logic (Node, real ES modules + a minimal THREE stub):
  - the selection cage is an EdgesGeometry/LineSegments wireframe, not a
    filled box;
  - framePlacedSelection uses the analytic fit*1.35 distance (not the old
    span*0.9+10 formula) for a known bounds/FOV;
  - alphaTest is 0.5 only for aref shaders and 0 otherwise;
  - an all-glow_ghost model is an invisible visual with a basic wireframe
    material, a mixed model is not, and the invisible OGF is disposed while
    the role placeholder is kept.

Static configuration invariants (no browser): the min/max zoom distances,
zoom speed, gizmo size and dynamic near plane in map_viewport_init.js.
The zoom/gizmo constants are configuration values, not executable logic, so
they stay static (documented here rather than claimed as executed).

Break-proven: replacing `fit * 1.35` with the old `radius * 0.9 + 10`,
making alphaTest unconditional, or breaking the glow_ghost detection makes
the executed test fail; the pristine sources pass 6/6.
"""
import os
import pathlib
import shutil
import subprocess
import unittest
from frontend_shell_sources import read_shell_js
from v010_sources import read_v010_alpha_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


# Executed coverage for the tutorial-shot rendering logic.  It loads the real
# placement_render.js / map_viewport_ogf.js under Node with a minimal THREE
# stub (real geometry bounds, real module functions), not string-matched.
NODE_SCRIPT = r"""
"use strict";
const assert = require("assert");
const path = require("path");

const REPO = process.env.TUTORIAL_REPO || process.cwd();

// ---- minimal THREE stub with real-ish geometry bounds ----
class Vec3 {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
  clone() { return new Vec3(this.x, this.y, this.z); }
  copy(v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; }
  sub(v) { this.x -= v.x; this.y -= v.y; this.z -= v.z; return this; }
  addScaledVector(v, s) { this.x += v.x * s; this.y += v.y * s; this.z += v.z * s; return this; }
  normalize() { const l = this.length() || 1; this.x /= l; this.y /= l; this.z /= l; return this; }
  lengthSq() { return this.x ** 2 + this.y ** 2 + this.z ** 2; }
  length() { return Math.hypot(this.x, this.y, this.z); }
  toArray() { return [this.x, this.y, this.z]; }
}
class Box3 {
  constructor() {
    this.min = new Vec3(Infinity, Infinity, Infinity);
    this.max = new Vec3(-Infinity, -Infinity, -Infinity);
  }
  setFromObject(obj) {
    this.min.set(Infinity, Infinity, Infinity);
    this.max.set(-Infinity, -Infinity, -Infinity);
    obj.traverse((o) => {
      if (!o.isMesh || !o.geometry || !o.geometry.boundingBox) return;
      const b = o.geometry.boundingBox;
      const px = o.position.x, py = o.position.y, pz = o.position.z;
      this.min.x = Math.min(this.min.x, px + b.min.x);
      this.min.y = Math.min(this.min.y, py + b.min.y);
      this.min.z = Math.min(this.min.z, pz + b.min.z);
      this.max.x = Math.max(this.max.x, px + b.max.x);
      this.max.y = Math.max(this.max.y, py + b.max.y);
      this.max.z = Math.max(this.max.z, pz + b.max.z);
    });
    return this;
  }
  union(b) {
    this.min.x = Math.min(this.min.x, b.min.x);
    this.min.y = Math.min(this.min.y, b.min.y);
    this.min.z = Math.min(this.min.z, b.min.z);
    this.max.x = Math.max(this.max.x, b.max.x);
    this.max.y = Math.max(this.max.y, b.max.y);
    this.max.z = Math.max(this.max.z, b.max.z);
    return this;
  }
  isEmpty() { return this.min.x > this.max.x; }
  getSize(t) { return t.set(this.max.x - this.min.x, this.max.y - this.min.y, this.max.z - this.min.z); }
  getCenter(t) { return t.set((this.min.x + this.max.x) / 2, (this.min.y + this.max.y) / 2, (this.min.z + this.max.z) / 2); }
}
class Geometry {
  constructor(params) { this.params = params || {}; this.computeBoundingBox(); }
  computeBoundingBox() {
    const p = this.params;
    if (p.width !== undefined) {
      this.boundingBox = {
        min: new Vec3(-p.width / 2, -p.height / 2, -p.depth / 2),
        max: new Vec3(p.width / 2, p.height / 2, p.depth / 2),
      };
    } else if (p.radius !== undefined) {
      const r = p.radius;
      this.boundingBox = { min: new Vec3(-r, -r, 0), max: new Vec3(r, r, p.height || r * 2) };
    } else if (p.innerRadius !== undefined) {
      const r = p.outerRadius;
      this.boundingBox = { min: new Vec3(-r, -r, 0), max: new Vec3(r, r, 1) };
    } else {
      this.boundingBox = { min: new Vec3(-1, -1, -1), max: new Vec3(1, 1, 1) };
    }
  }
  rotateX() {}
  dispose() {}
}
class EdgesGeometry extends Geometry {
  constructor(inner) { super({}); this.inner = inner; this.isEdgesGeometry = true; }
}
class LineSegments {
  constructor(geo, mat) { this.geometry = geo; this.material = mat; this.position = new Vec3(); this.rotation = { y: 0 }; this.scale = new Vec3(); this.isLineSegments = true; this.children = []; }
}
class Mesh {
  constructor(geo, mat) { this.geometry = geo; this.material = mat; this.position = new Vec3(); this.isMesh = true; this.children = []; }
  add(...o) { o.forEach((x) => this.children.push(x)); return this; }
  traverse(fn) { fn(this); this.children.forEach((c) => c.traverse && c.traverse(fn)); }
}
class Group {
  constructor() { this.children = []; this.userData = {}; this.position = new Vec3(); this.rotation = { y: 0 }; this.scale = new Vec3(); this.isGroup = true; }
  add(...o) { o.forEach((x) => this.children.push(x)); return this; }
  remove(o) { this.children = this.children.filter((c) => c !== o); return this; }
  traverse(fn) { fn(this); this.children.forEach((c) => c.traverse && c.traverse(fn)); }
}
class Material { constructor(opts) { Object.assign(this, opts || {}); } }
class MeshBasicMaterial extends Material {}
class MeshStandardMaterial extends Material {}
class LineBasicMaterial extends Material {}
class CanvasTexture { constructor(canvas) { this.canvas = canvas; } }
class Sprite {
  constructor(mat) { this.material = mat; this.position = new Vec3(); this.scale = new Vec3(); this.isSprite = true; this.children = []; }
}
class SpriteMaterial extends Material {}
const THREE = {
  Vector3: Vec3, Box3,
  Color: class { constructor() {} },
  Scene: class { constructor() { this.children = []; } add(...o) { this.children.push(...o); } remove(o) { this.children = this.children.filter((c) => c !== o); } },
  Group, Mesh, LineSegments, EdgesGeometry,
  RingGeometry: function (i, o) { return new Geometry({ innerRadius: i, outerRadius: o }); },
  ConeGeometry: function (r, h) { return new Geometry({ radius: r, height: h }); },
  BoxGeometry: function (w, h, d) { return new Geometry({ width: w, height: h, depth: d }); },
  SphereGeometry: function (r) { return new Geometry({ radius: r }); },
  CylinderGeometry: function (r1, r2, h) { return new Geometry({ radius: r1, height: h }); },
  BufferGeometry: class { constructor() { this.attributes = {}; } setAttribute(n, v) { this.attributes[n] = v; } setIndex(i) { this.index = i; } computeVertexNormals() {} },
  Float32BufferAttribute: class { constructor(arr, itemSize) { this.array = arr; this.itemSize = itemSize; } },
  MeshBasicMaterial, MeshStandardMaterial, LineBasicMaterial, CanvasTexture, Sprite, SpriteMaterial,
  MathUtils: { degToRad: (d) => d * Math.PI / 180 },
};

const canvas = {
  width: 0, height: 0,
  getContext: () => ({
    fillStyle: "", strokeStyle: "", lineWidth: 0, font: "", textAlign: "", textBaseline: "",
    fillRect() {}, strokeRect() {}, fillText() {},
  }),
};
global.window = {
  THREE,
  document: {
    createElement: (tag) => (tag === "canvas" ? canvas : { style: {}, children: [], appendChild() {}, setAttribute() {} }),
  },
};
global.window.window = global.window;
global.THREE = THREE;

const pr = require(path.join(REPO, "frontend/modules/placement_render.js"));
const og = require(path.join(REPO, "frontend/modules/map_viewport_ogf.js"));

let passed = 0;
let _chain = Promise.resolve();
function check(name, fn) {
  _chain = _chain.then(async () => {
    try { await fn(); passed += 1; console.log("ok -", name); }
    catch (e) { console.error("FAIL -", name, e && e.stack ? e.stack : e); process.exitCode = 1; }
  });
}

check("cage is an EdgesGeometry wireframe, not a filled box", () => {
  const shared = pr.placedSharedAssets(THREE);
  assert.strictEqual(shared.cageGeom.isEdgesGeometry, true, "cage must be EdgesGeometry");
  assert.strictEqual(shared.cageGeom.inner.isEdgesGeometry, undefined);
  assert.deepStrictEqual(shared.cageGeom.inner.params,
    { width: 0.75, height: 1.2, depth: 0.75 });
  assert.strictEqual(shared.cageMat.isLineSegments, undefined);
  // The cage material is a line material (LineBasicMaterial path).
  assert.strictEqual(shared.cageMat.transparent, true);
});

check("F-frame distance uses fit*1.35, not span*0.9+10", () => {
  const inner = new Group();
  const mesh = new Mesh(new THREE.BoxGeometry(10, 10, 10), new MeshBasicMaterial());
  inner.add(mesh);
  const group = new Group();
  group.userData.studioObjectId = "o1";
  group.add(inner);
  const container = new Group();
  container.add(group);
  const cam = new Vec3(0, 50, 200);
  const target = new Vec3(0, 0, 0);
  global.window.mapCamera = { fov: 60, aspect: 1.6, position: cam };
  global.window.mapControls = { target, update() {} };
  global.window.studioPlacementGroup3D = container;
  global.window.placedStudioObjects = [{ id: "o1", x: 0, y: 0, z: 0 }];
  global.window.effectiveSelectedPlacedIds = () => ["o1"];

  const res = pr.framePlacedSelection({ id: "o1" });
  const vFov = THREE.MathUtils.degToRad(60);
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * 1.6);
  const radius = Math.hypot(10, 10, 10) / 2; // box size 10 cube
  const fit = radius / Math.sin(Math.min(vFov, hFov) / 2);
  const expected = Math.min(600, Math.max(4.2, fit * 1.35));
  assert.ok(Math.abs(res.distance - expected) < 1e-9,
    `distance ${res.distance} != analytic ${expected}`);
  const oldFormula = Math.min(600, Math.max(4.2, radius * 0.9 + 10));
  assert.notStrictEqual(res.distance, oldFormula,
    "distance must not be the pre-fix span*0.9+10 formula");
});

check("alphaTest applies only to aref shaders", () => {
  const data = {
    children: [
      { positions: [0, 0, 0, 1, 0, 0], indices: [0, 1], normals: [0, 0, 0, 0, 0, 0],
        uvs: [0, 0, 1, 0], texture: "textures/normal.dds", shader: "standard" },
      { positions: [0, 0, 0, 1, 0, 0], indices: [0, 1], normals: [0, 0, 0, 0, 0, 0],
        uvs: [0, 0, 1, 0], texture: "textures/aref.dds", shader: "aref_material" },
    ],
  };
  const group = og.createThreeObjectFromOgfData(data, "l01_escape", true, false);
  const mats = group.children.map((m) => m.material);
  assert.strictEqual(mats.length, 2);
  assert.strictEqual(mats[0].alphaTest, 0, "non-aref must be 0");
  assert.strictEqual(mats[1].alphaTest, 0.5, "aref must be 0.5");
});

check("all-glow_ghost models are invisible visuals with basic wireframe material", () => {
  const data = {
    children: [
      { positions: [0, 0, 0, 1, 0, 0], indices: [0, 1], normals: [0, 0, 0, 0, 0, 0],
        uvs: [0, 0, 1, 0], texture: "glow/glow_ghost" },
    ],
  };
  const group = og.createThreeObjectFromOgfData(data, "l01_escape", true, false);
  assert.strictEqual(group.userData.invisibleVisual, true);
  const mat = group.children[0].material;
  assert.strictEqual(mat.isMeshStandardMaterial, undefined);
  assert.strictEqual(mat.wireframe, true);
  assert.strictEqual(mat.transparent, true);
  assert.strictEqual(mat.opacity, 0.85);
  assert.strictEqual(mat.color, 0xc58a3a);
});

check("mixed normal+ glow model is not an invisible visual", () => {
  const data = {
    children: [
      { positions: [0, 0, 0, 1, 0, 0], indices: [0, 1], normals: [0, 0, 0, 0, 0, 0],
        uvs: [0, 0, 1, 0], texture: "textures/normal.dds", shader: "standard" },
      { positions: [0, 0, 0, 1, 0, 0], indices: [0, 1], normals: [0, 0, 0, 0, 0, 0],
        uvs: [0, 0, 1, 0], texture: "glow/glow_ghost" },
    ],
  };
  const group = og.createThreeObjectFromOgfData(data, "l01_escape", true, false);
  assert.strictEqual(group.userData.invisibleVisual, false);
  assert.ok(group.children[0].material instanceof MeshStandardMaterial);
  assert.strictEqual(group.children[0].material.alphaTest, 0);
});

check("invisible OGF is disposed and the role placeholder is kept", async () => {
  const obj = { id: "o1", x: 0, y: 0, z: 0, mesh: "models/glow.ogf", level: "l01_escape" };
  const invisibleData = {
    children: [{
      positions: [0, 0, 0, 1, 0, 0], indices: [0, 1],
      normals: [0, 0, 0, 0, 0, 0], uvs: [0, 0, 1, 0],
      texture: "glow/glow_ghost",
    }],
  };
  const disposed = [];
  const placeholder = new Group();
  placeholder.userData.isPlaceholder = true;
  global.window.mapScene = new THREE.Scene();
  global.window.transformControl = undefined;
  global.window.studioPlacementGroup3D = undefined;
  global.window.refreshPlacedEntityListDropdown = () => {};
  global.window.filteredPlacedObjects = () => [obj];
  global.window.placedFilterState = () => ({ hideNonMatching: false });
  global.window.placedStudioObjects = [obj];
  global.window.selectedStudioObjectId = "o1";
  global.window.isPlacedLockedUI = () => false;
  global.window.buildPlacedPlaceholder = () => placeholder;
  global.window.fetchOgfCached = async () => invisibleData;
  global.window.createThreeObjectFromOgfData = og.createThreeObjectFromOgfData;
  global.window.disposeStudioObject3D = (o) => { if (o) disposed.push(o); };
  global.window.showStudioToast = () => {};
  global.window.toggleMapLayers = () => {};
  global.window.editorMode = "translate";
  global.isPlacedLockedUI = () => false;

  pr.renderPlaced3DObjectsOnMap();
  // let the fetchOgfCached().then(...) microtask chain run
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  assert.strictEqual(disposed.length, 1, "invisible OGF group must be disposed exactly once");
  assert.strictEqual(disposed[0].userData.invisibleVisual, true);
  const placedGroup = global.window.studioPlacementGroup3D;
  assert.ok(placedGroup, "placed group must exist");
  assert.strictEqual(placedGroup.children.length, 1,
    "exactly one placed group is built per object");
  const g = placedGroup.children[0];
  assert.ok(g.children.includes(placeholder),
    "role placeholder must be kept for an invisible visual");
  assert.ok(!g.children.includes(disposed[0]),
    "the disposed invisible OGF group must not be attached");
  assert.strictEqual(g.children.filter((c) => c === placeholder).length, 1);
});

_chain.then(() => {
  console.log(`\n${passed} checks passed`);
  if (process.exitCode) process.exit(1);
  console.log("TUTORIAL_SHOT_EXECUTED_PASS");
});
"""


class TutorialShotFixesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read_shell_js()
        cls.js = read_v010_alpha_js()
        cls.render = read("modules/placement_render.js")
        cls.ogf = read("modules/map_viewport_ogf.js")
        cls.init = read("modules/map_viewport_init.js")

    # ---- executed behavior (real modules under Node) ----
    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_tutorial_shot_logic_executes_under_node(self):
        env = dict(os.environ, TUTORIAL_REPO=str(ROOT))
        proc = subprocess.run(
            ["node", "-e", NODE_SCRIPT],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120, env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("6 checks passed", proc.stdout, proc.stdout)
        self.assertIn("TUTORIAL_SHOT_EXECUTED_PASS", proc.stdout, proc.stdout)

    # ---- static wiring invariants (the module still contains the logic) ----
    def test_invisible_visual_flagged_and_placeholder_kept(self):
        self.assertIn("invisibleVisual", self.ogf)
        self.assertIn("glow_ghost", self.ogf)
        self.assertIn("ogfObj.userData.invisibleVisual", self.render)
        self.assertIn("keep the", self.render)

    def test_alpha_test_only_for_aref(self):
        self.assertIn("/aref/i.test(ch.shader", self.ogf)
        self.assertNotIn("alphaTest: 0.1", self.html)

    def test_f_frames_from_bounds_and_fov(self):
        self.assertIn("Box3", self.render)
        self.assertIn("fit * 1.35", self.render)
        self.assertNotIn("span * 0.9 + 10", self.render)

    def test_zoom_limits_and_gizmo_size(self):
        # Configuration lives in map_viewport_init.js (the shell no longer
        # carries these literals); the pre-fix 500/12 clamp must be gone.
        for token in ("mapControls.minDistance = 0.4",
                      "mapControls.maxDistance = 2500",
                      "mapControls.zoomSpeed = 0.9",
                      "transformControl.setSize(1.15)",
                      "orbitDist / 200"):
            self.assertIn(token, self.init, token)
        self.assertNotIn("Math.min(500, Math.max(12,", self.init)

    def test_selection_cage_clean_edges(self):
        self.assertIn("EdgesGeometry", self.render)
        self.assertIn("LineSegments", self.render)


if __name__ == "__main__":
    unittest.main()