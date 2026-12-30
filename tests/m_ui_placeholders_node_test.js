/* Executed behaviour for the placed-object role placeholders and their
 * lifecycle in frontend/modules/placement_render.js (M2.3 placement split).
 * The ES module is loaded for real under Node with a minimal THREE/DOM stub;
 * the builder, role labels and show/remove lifecycle are executed, not matched.
 * Run: node tests/m_ui_placeholders_node_test.js  (non-zero on first failure).
 */
"use strict";

const assert = require("assert");
const path = require("path");

const MODULE = path.join(__dirname, "..", "frontend", "modules", "placement_render.js");

/* ------------------------------------------------------------------ */
/* Minimal THREE stub: enough for buildPlacedPlaceholder and the       */
/* render lifecycle (shared assets, cage, real-object swap).            */
/* ------------------------------------------------------------------ */
class Vec3 {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
  copy(v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; }
}

class Geom {
  constructor(type, ...args) { this.type = type; this.args = args; this.userData = {}; }
  rotateX() { return this; }
  rotateY() { return this; }
  rotateZ() { return this; }
}

class Material {
  constructor(opts = {}) { Object.assign(this, opts); this.userData = {}; }
}

class Mesh extends Geom {
  constructor(geo, mat) {
    super("Mesh");
    this.geometry = geo;
    this.material = mat;
    this.children = [];
    this.isMesh = true;
    this.position = new Vec3();
    this.rotation = { x: 0, y: 0, z: 0 };
    this.scale = new Vec3();
    this.userData = {};
    this.renderOrder = 0;
  }
  add(...objs) {
    for (const o of objs) {
      if (o.parentElement) o.parentElement.removeChild(o);
      o.parentElement = this;
      this.children.push(o);
    }
    return this;
  }
  remove(obj) {
    this.children = this.children.filter((c) => c !== obj);
    if (obj) obj.parentElement = null;
    return this;
  }
  traverse(fn) {
    fn(this);
    this.children.forEach((c) => c.traverse(fn));
  }
}

class Group extends Mesh {
  constructor() {
    super(null, null);
    this.isGroup = true;
    this.name = "";
  }
}

class LineSegments extends Mesh {
  constructor(geo, mat) {
    super(geo, mat);
    this.isLineSegments = true;
  }
}

class Sprite extends Mesh {
  constructor(mat) {
    super(null, mat);
    this.isSprite = true;
  }
}

class Box3 {
  constructor() {
    this.min = new Vec3(-Infinity, -Infinity, -Infinity);
    this.max = new Vec3(Infinity, Infinity, Infinity);
    this.empty = true;
  }
  setFromObject() { this.empty = true; return this; }
  isEmpty() { return this.empty; }
  getSize(target) { return target.set(1, 1, 1); }
  getCenter(target) { return target.set(0, 0, 0); }
  union() { return this; }
}

class CanvasTexture {
  constructor(canvas) { this.canvas = canvas; this.image = canvas; }
}

const THREE = {
  Group,
  Mesh,
  LineSegments,
  Sprite,
  SpriteMaterial: Material,
  MeshBasicMaterial: Material,
  LineBasicMaterial: Material,
  BoxGeometry: function BoxGeometry(...a) { return new Geom("BoxGeometry", ...a); },
  SphereGeometry: function SphereGeometry(...a) { return new Geom("SphereGeometry", ...a); },
  ConeGeometry: function ConeGeometry(...a) { return new Geom("ConeGeometry", ...a); },
  CylinderGeometry: function CylinderGeometry(...a) { return new Geom("CylinderGeometry", ...a); },
  RingGeometry: function RingGeometry(...a) { return new Geom("RingGeometry", ...a); },
  EdgesGeometry: function EdgesGeometry(...a) { return new Geom("EdgesGeometry", ...a); },
  Box3,
  Vector3: Vec3,
  CanvasTexture,
  DoubleSide: 2,
};

/* ------------------------------------------------------------------ */
/* Minimal canvas/DOM: the label sprite only needs a 2d context that    */
/* records the text it draws.                                          */
/* ------------------------------------------------------------------ */
function makeCanvas() {
  const ctx = {
    fillStyle: "",
    strokeStyle: "",
    lineWidth: 0,
    font: "",
    textAlign: "",
    textBaseline: "",
    texts: [],
    fillRect() {},
    strokeRect() {},
    fillText(text) { this.texts.push(String(text)); },
  };
  return { width: 0, height: 0, __ctx: ctx, getContext() { return ctx; } };
}

const document = {
  createElement(tag) {
    if (tag === "canvas") return makeCanvas();
    return {
      tagName: String(tag).toUpperCase(),
      children: [],
      style: {},
      setAttribute() {},
      appendChild(child) { this.children.push(child); return child; },
    };
  },
};

global.window = {
  THREE,
  document,
  mapScene: new Group(),
  studioPlacementGroup3D: null,
  placedStudioObjects: [],
  effectiveSelectedPlacedIds: () => [],
  selectedStudioObjectId: null,
  isPlacedLockedUI: () => false,
  filteredPlacedObjects: () => [],
  placedFilterState: () => ({ hideNonMatching: false }),
  refreshPlacedEntityListDropdown: () => {},
  toggleMapLayers: () => {},
  showStudioToast: () => {},
  disposeStudioObject3D: () => {},
  fetchOgfCached: () => Promise.resolve({}),
  createThreeObjectFromOgfData: () => ({}),
  transformControl: undefined,
  editorMode: "place",
  currentLevel: "l01_escape",
  toasts: [],
  disposed: [],
  fetchCalls: [],
  createCalls: [],
  layersToggles: 0,
};
global.document = document;

const {
  placedRoleLabel,
  buildPlacedPlaceholder,
  renderPlaced3DObjectsOnMap,
} = require(MODULE);
const moduleExports = require(MODULE);

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

function makeRealObject() {
  const real = new Group();
  real.name = "RealOGF";
  const mesh = new Mesh(new Geom("BoxGeometry", 1, 1, 1), new Material({}));
  real.add(mesh);
  return real;
}

function makeWindow() {
  const win = global.window;
  win.mapScene = new Group();
  win.studioPlacementGroup3D = null;
  win.placedStudioObjects = [];
  win.toasts = [];
  win.disposed = [];
  win.fetchCalls = [];
  win.createCalls = [];
  win.layersToggles = 0;
  win._placedModelToastLevel = undefined;
  win.lastReal = null;
  win.fetchOgfCached = (p, l) => {
    win.fetchCalls.push({ path: p, level: l });
    return Promise.resolve(win.ogfResult === undefined ? { ok: true } : win.ogfResult);
  };
  win.createThreeObjectFromOgfData = (data, l, ...rest) => {
    win.createCalls.push({ data, level: l, rest });
    win.lastReal = makeRealObject();
    return win.lastReal;
  };
  win.showStudioToast = (msg, sticky) => win.toasts.push({ msg, sticky });
  win.disposeStudioObject3D = (obj) => win.disposed.push(obj);
  win.toggleMapLayers = () => { win.layersToggles += 1; };
  return win;
}

function geomTypeCounts(group) {
  const counts = {};
  group.traverse((c) => {
    if (c.isSprite) counts.Sprite = (counts.Sprite || 0) + 1;
    else if (c.isMesh && c.geometry && c.geometry.type) {
      counts[c.geometry.type] = (counts[c.geometry.type] || 0) + 1;
    }
  });
  return counts;
}

function spriteOf(group) {
  let found = null;
  group.traverse((c) => { if (c.isSprite) found = c; });
  return found;
}

function placeholderGroup(object) {
  return buildPlacedPlaceholder(THREE, object);
}

function assertPlaceholderShape(object, expectedCounts, expectedLabel, expectedY) {
  const g = placeholderGroup(object);
  assert.strictEqual(g.name, "PlacedPlaceholder");
  assert.strictEqual(g.userData.studioObjectId, object.id);
  assert.deepStrictEqual(geomTypeCounts(g), expectedCounts);
  const sprite = spriteOf(g);
  assert.ok(sprite, "placeholder must carry a label sprite");
  const texts = sprite.material.map.canvas.__ctx.texts;
  assert.strictEqual(texts[0], expectedLabel);
  assert.strictEqual(sprite.position.y, expectedY);
  return g;
}

/* ------------------------------------------------------------------ */
/* Checks                                                              */
/* ------------------------------------------------------------------ */
let passed = 0;
let failed = 0;
let chain = Promise.resolve();

function check(name, fn) {
  chain = chain.then(async () => {
    try {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}:`, err && err.stack ? err.stack : String(err));
    }
  });
}

function finish(marker) {
  return chain.then(() => {
    console.log(`\n${passed} passed, ${failed} failed`);
    if (failed === 0) console.log(marker);
    process.exit(failed === 0 ? 0 : 1);
  });
}

check("module exports the public placeholder/render API", () => {
  for (const name of ["placedSharedAssets", "placedRoleLabel", "placedLabelSprite",
    "buildPlacedPlaceholder", "renderPlaced3DObjectsOnMap", "framePlacedSelection"]) {
    assert.strictEqual(typeof moduleExports[name], "function", `missing export ${name}`);
  }
});

check("window wiring points at the real module functions", () => {
  assert.strictEqual(global.window.buildPlacedPlaceholder, buildPlacedPlaceholder);
  assert.strictEqual(global.window.placedRoleLabel, placedRoleLabel);
  assert.strictEqual(global.window.renderPlaced3DObjectsOnMap, renderPlaced3DObjectsOnMap);
});

check("placedRoleLabel maps every documented role", () => {
  const cases = [
    [{ role: "trader" }, "NPC · Trader"],
    [{ role: "mechanic" }, "NPC · Mechanic"],
    [{ role: "guard" }, "NPC · Guard"],
    [{ role: "patrol" }, "NPC · Patrol"],
    [{ role: "campfire" }, "Campfire"],
    [{ role: "personal_box" }, "Personal stash"],
    [{ role: "sleeping_place" }, "Sleeping place"],
    [{ role: "workbench" }, "Workbench"],
    [{ role: "camp_stalker", category: "npc" }, "NPC · Stalker"],
    [{ category: "item", name: "bandage" }, "Item"],
  ];
  for (const [object, expected] of cases) {
    assert.strictEqual(placedRoleLabel(object), expected,
      `label for ${JSON.stringify(object)}`);
  }
});

check("NPC placeholder builds the humanoid silhouette + label", () => {
  assertPlaceholderShape(
    { id: "npc1", role: "trader" },
    { BoxGeometry: 7, SphereGeometry: 1, ConeGeometry: 1, Sprite: 1 },
    "NPC · Trader",
    2.2,
  );
});

check("campfire placeholder builds 5 logs + 2 fire cones + label", () => {
  assertPlaceholderShape(
    { id: "fire1", role: "campfire" },
    { CylinderGeometry: 5, ConeGeometry: 2, Sprite: 1 },
    "Campfire",
    1.15,
  );
});

check("stash placeholder builds the crate + amber lid + label", () => {
  assertPlaceholderShape(
    { id: "stash1", role: "personal_box" },
    { BoxGeometry: 3, Sprite: 1 },
    "Personal stash",
    1.15,
  );
});

check("sleeping-place and workbench placeholders build their shapes", () => {
  assertPlaceholderShape(
    { id: "sleep1", role: "sleeping_place" },
    { BoxGeometry: 3, Sprite: 1 },
    "Sleeping place",
    1.15,
  );
  assertPlaceholderShape(
    { id: "bench1", role: "workbench" },
    { BoxGeometry: 6, Sprite: 1 },
    "Workbench",
    1.15,
  );
});

check("render: placeholder shown while the real OGF loads, then removed/replaced",
  async () => {
    const win = makeWindow();
    win.ogfResult = { ok: true };
    win.placedStudioObjects = [{
      id: "obj1", x: 0, y: 0, z: 0,
      mesh: "dynamics/campfires/fireplace_1.ogf",
      role: "campfire", level: "l01_escape",
    }];
    renderPlaced3DObjectsOnMap();
    // Before the promise settles the placeholder must already be attached.
    let group = win.studioPlacementGroup3D.children[0];
    const loadingPlaceholder = group.children.find((c) => c.name === "PlacedPlaceholder");
    assert.ok(loadingPlaceholder, "placeholder must be attached before the OGF resolves");
    assert.strictEqual(win.fetchCalls.length, 1);
    assert.strictEqual(win.fetchCalls[0].path, "dynamics/campfires/fireplace_1.ogf");
    assert.strictEqual(win.fetchCalls[0].level, "l01_escape");
    await tick();
    group = win.studioPlacementGroup3D.children[0];
    assert.strictEqual(group.children.includes(loadingPlaceholder), false,
      "placeholder must be removed once the real OGF is attached");
    assert.ok(win.disposed.includes(loadingPlaceholder),
      "placeholder must be disposed");
    assert.ok(group.children.includes(win.lastReal),
      "real OGF object must be added to the placed group");
    assert.strictEqual(win.toasts.length, 0, "healthy load must not toast");
    assert.strictEqual(win.layersToggles, 1, "layer pass must run after a real load");
  });

check("render: empty mesh keeps the placeholder and fetches nothing", async () => {
  const win = makeWindow();
  win.placedStudioObjects = [{
    id: "obj2", x: 0, y: 0, z: 0, mesh: "", role: "trader",
  }];
  renderPlaced3DObjectsOnMap();
  await tick();
  const group = win.studioPlacementGroup3D.children[0];
  const placeholder = group.children.find((c) => c.name === "PlacedPlaceholder");
  assert.ok(placeholder, "empty mesh must keep the role placeholder");
  assert.strictEqual(win.fetchCalls.length, 0,
    "empty mesh must not fetch a model");
  assert.strictEqual(win.createCalls.length, 0,
    "empty mesh must not build a default/empty real object");
  assert.strictEqual(win.toasts.length, 0,
    "empty mesh is not a failed model and must not toast");
});

check("render: failed OGF keeps the placeholder and warns honestly", async () => {
  const win = makeWindow();
  win.ogfResult = { error: "boom" };
  win.placedStudioObjects = [{
    id: "obj3", x: 0, y: 0, z: 0,
    mesh: "actors\\stalker\\stalker.ogf", role: "npc",
  }];
  renderPlaced3DObjectsOnMap();
  await tick();
  assert.strictEqual(win.fetchCalls.length, 1);
  assert.strictEqual(win.fetchCalls[0].path, "actors/stalker/stalker.ogf",
    "backslash mesh paths must be normalized to slashes");
  assert.strictEqual(win.createCalls.length, 0);
  const group = win.studioPlacementGroup3D.children[0];
  const placeholder = group.children.find((c) => c.name === "PlacedPlaceholder");
  assert.ok(placeholder, "failed model must keep the role placeholder");
  assert.ok(win.toasts.length === 1, "failed model must toast once per level");
  assert.match(win.toasts[0].msg, /failed to load/i);
  assert.strictEqual(win.toasts[0].sticky, true);
});

check("render: one toast per level when several models fail", async () => {
  const win = makeWindow();
  win.ogfResult = { error: "boom" };
  win.placedStudioObjects = [
    { id: "obj4a", x: 0, y: 0, z: 0, mesh: "a.ogf", role: "npc" },
    { id: "obj4b", x: 1, y: 0, z: 0, mesh: "b.ogf", role: "npc" },
  ];
  renderPlaced3DObjectsOnMap();
  await tick();
  assert.strictEqual(win.toasts.length, 1,
    "failure toast must be de-duplicated per level, not per object");
});

finish("PLACEHOLDER_LIFECYCLE_NODE_TESTS_PASS");