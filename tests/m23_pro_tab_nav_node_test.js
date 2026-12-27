/* Node logic tests for frontend/modules/pro_tab_nav.js (M2.3 slice 27).
 *
 * The header tabs and the global switchTab patch run for real under Node with
 * a fake DOM/window: button creation, active-state bookkeeping, map resize,
 * per-tab side effects, the broken-original fallback, and dispose.
 *   `node tests/m23_pro_tab_nav_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");
const {
  createProTabNav,
  PRO_TABS,
} = require("../frontend/modules/pro_tab_nav.js");
const { makeHarness } = require("./m23_dom_fakes.js");

let passed = 0;
function ok(name, fn) {
  fn();
  passed += 1;
  console.log("  ok -", name);
}

function setup(opts = {}) {
  const { doc, win } = makeHarness();
  const bar = doc.createElement("div");
  bar.className = "nav-tabs";
  doc.body.appendChild(bar);

  const workspaces = {};
  for (const id of ["map", "quests", "particles", "sdk07", "howto", "ogf", "ltx", "pack"]) {
    const w = doc.createElement("div");
    w.id = "tab-" + id;
    w.className = "workspace";
    if (id === "map") w.style.display = "block";
    doc.body.appendChild(w);
    workspaces[id] = w;
  }

  const calls = [];
  const original = (tabId) => {
    calls.push(["original", tabId]);
    if (opts.originalThrows) throw new Error("original boom");
  };
  win.switchTab = original;

  const events = [];
  win.addEventListener("resize", () => events.push("resize"));

  const switches = [];
  const nav = createProTabNav({
    window: win,
    document: doc,
    onSwitch: (tabId) => switches.push(tabId),
    getMapCanvas: () => doc.getElementById("mapCanvas"),
    getMapRenderer: () => win.mapRenderer,
    getMapCamera: () => win.mapCamera,
    getMapControls: () => win.mapControls,
    getMapScene: () => win.mapScene,
    showToast: (msg, isWarn) => switches.push(["toast", msg, isWarn]),
    warn: (...args) => switches.push(["warn", ...args]),
  });

  return { doc, win, bar, nav, calls, switches, events, original, workspaces };
}

function navButtons(doc) {
  return doc.querySelectorAll(".nav-btn[data-tab]");
}

ok("exports the four pro tabs in order", () => {
  assert.deepStrictEqual(PRO_TABS.map((t) => t.id), [
    "quests", "particles", "sdk07", "howto",
  ]);
  assert.deepStrictEqual(PRO_TABS.map((t) => t.btnId), [
    "tabBtnQuests", "tabBtnParticles", "tabBtnSdk07", "tabBtnHowto",
  ]);
});

ok("install adds the four buttons and patches switchTab once", () => {
  const h = setup();
  assert.strictEqual(h.nav.install(), true);
  assert.strictEqual(h.nav.installed, true);
  assert.strictEqual(navButtons(h.doc).length, 4);
  for (const t of PRO_TABS) {
    const btn = h.doc.getElementById(t.btnId);
    assert.ok(btn, t.btnId);
    assert.strictEqual(btn.textContent, t.label);
    assert.strictEqual(btn.dataset.tab, t.id);
    assert.strictEqual(btn.className, "nav-btn");
    assert.strictEqual(h.bar.children.includes(btn), true);
  }
  assert.notStrictEqual(h.win.switchTab, h.original);
  // idempotent: second install does not duplicate or repatch
  const patched = h.win.switchTab;
  assert.strictEqual(h.nav.install(), true);
  assert.strictEqual(navButtons(h.doc).length, 4);
  assert.strictEqual(h.win.switchTab, patched);
});

ok("patched switchTab runs the original, active UI, onSwitch and resize", () => {
  const h = setup();
  h.nav.install();
  h.win.switchTab("quests");

  assert.deepStrictEqual(h.calls, [["original", "quests"]]);
  assert.deepStrictEqual(h.switches, ["quests"]);
  assert.strictEqual(h.events.length, 1);
  for (const [id, w] of Object.entries(h.workspaces)) {
    assert.strictEqual(
      w.classList.contains("active"),
      id === "quests",
      "workspace " + id,
    );
  }
  assert.strictEqual(h.doc.getElementById("tabBtnQuests").classList.contains("active"), true);
  assert.strictEqual(h.doc.getElementById("tabBtnHowto").classList.contains("active"), false);
});

ok("map tab resizes the viewport and renders", () => {
  const h = setup();
  h.nav.install();
  const canvas = h.doc.createElement("div");
  canvas.id = "mapCanvas";
  canvas.clientWidth = 1280;
  canvas.clientHeight = 720;
  h.doc.body.appendChild(canvas);

  const calls2 = [];
  const camera = {
    aspect: 0,
    updateProjectionMatrix() { calls2.push("projection"); },
  };
  const renderer = {
    setSize(w, h2, update) { calls2.push(["setSize", w, h2, update]); },
    render(scene, cam) { calls2.push(["render", scene, cam]); },
  };
  const controls = { update() { calls2.push("controls"); } };
  const scene = { name: "scene" };
  Object.assign(h.win, { mapRenderer: renderer, mapCamera: camera, mapControls: controls, mapScene: scene });

  h.win.switchTab("map");
  assert.deepStrictEqual(calls2, [
    "projection",
    ["setSize", 1280, 720, false],
    "controls",
    ["render", scene, camera],
  ]);
  assert.strictEqual(camera.aspect, 1280 / 720);
  assert.deepStrictEqual(h.switches, ["map"]);
});

ok("broken original falls back to DOM navigation and toasts once", () => {
  const h = setup({ originalThrows: true });
  h.nav.install();
  h.win.switchTab("particles");
  h.win.switchTab("howto");

  const toasts = h.switches.filter((s) => s[0] === "toast");
  assert.strictEqual(toasts.length, 1, "toast shown once");
  assert.match(toasts[0][1], /fallback navigation used/);
  assert.strictEqual(toasts[0][2], true);
  // UI still applied for the last tab, original attempts happened
  assert.deepStrictEqual(h.calls, [["original", "particles"], ["original", "howto"]]);
  assert.deepStrictEqual(h.switches.filter((s) => typeof s === "string"), ["particles", "howto"]);
  assert.strictEqual(h.doc.getElementById("tab-howto").classList.contains("active"), true);
});

ok("dispose restores the original switchTab and removes buttons", () => {
  const h = setup();
  h.nav.install();
  assert.strictEqual(navButtons(h.doc).length, 4);
  h.nav.dispose();
  assert.strictEqual(h.win.switchTab, h.original);
  assert.strictEqual(h.nav.installed, false);
  assert.strictEqual(navButtons(h.doc).length, 0);
});

ok("install without a nav tab bar is a no-op", () => {
  const { doc, win } = makeHarness();
  const original = () => {};
  win.switchTab = original;
  const nav = createProTabNav({ window: win, document: doc });
  assert.strictEqual(nav.install(), false);
  assert.strictEqual(win.switchTab, original);
  assert.strictEqual(nav.installed, false);
});

ok("existing quest tab prevents duplicate buttons/patching", () => {
  const h = setup();
  const existing = h.doc.createElement("button");
  existing.id = "tabBtnQuests";
  existing.className = "nav-btn";
  existing.dataset.tab = "quests";
  h.bar.appendChild(existing);
  h.nav.install();
  assert.strictEqual(navButtons(h.doc).length, 1);
  assert.strictEqual(h.win.switchTab, h.original);
});

console.log(`PRO_TAB_NAV_NODE_TESTS_PASS ${passed}`);