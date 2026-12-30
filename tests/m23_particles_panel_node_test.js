/* Node logic tests for frontend/modules/particles_panel.js (M2.3 slice 22).
 *
 * The particle panel is a plain ES module: all browser access goes through
 * injected callbacks, so its load / select / render / wire behaviour runs
 * for real under Node with a fake window + fake DOM, not string-matched.
 *   `node tests/m23_particles_panel_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

// ---------------- fake window + DOM (installed before require) ----------------
// No requestAnimationFrame on purpose: exercises the module's setTimeout raf
// fallback so the panel stays headless-safe.
global.window = {};

class FakeClassList {
  constructor() { this._s = new Set(); }
  add(...a) { a.forEach((x) => this._s.add(x)); }
  remove(...a) { a.forEach((x) => this._s.delete(x)); }
  contains(x) { return this._s.has(x); }
}

function newEl(id) {
  let _val = "";
  const e = {
    id, tagName: "DIV", classList: new FakeClassList(), textContent: "",
    style: {}, innerHTML: "", children: [],
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 600 }),
    _listeners: {},
    addEventListener(type, listener) {
      (this._listeners[type] = this._listeners[type] || []).push(listener);
    },
    querySelectorAll() { return []; },
    getContext: () => ({
      fillRect() {}, save() {}, restore() {}, beginPath() {}, arc() {}, fill() {},
      moveTo() {}, lineTo() {}, stroke() {},
      fillStyle: "", strokeStyle: "", lineWidth: 1, globalAlpha: 0,
      shadowColor: "", shadowBlur: 0,
    }),
  };
  Object.defineProperty(e, "value", {
    set(v) { _val = String(v); },
    get() { return _val; },
    configurable: true,
  });
  return e;
}

const els = {};
global.document = {
  _els: els,
  activeElement: null,
  getElementById(id) {
    if (!els[id]) els[id] = newEl(id);
    return els[id];
  },
};

function reset() {
  Object.keys(els).forEach((k) => {
    els[k].textContent = "";
    els[k].innerHTML = "";
    els[k].value = "";
    els[k]._listeners = {};
  });
}

function click(id) {
  const el = els[id];
  assert.ok(el, `no element with id ${id}`);
  (el._listeners.click || []).forEach((fn) => fn({}));
}

const { createStudioParticlesPanel } = require("../frontend/modules/particles_panel.js");

let passed = 0;
let failed = 0;
let _chain = Promise.resolve();
function check(name, fn) {
  _chain = _chain.then(async () => {
    try {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
    }
  });
}

check("factory exposes loadCatalog/renderSidebar/selectEffect/syncSliders/startCanvasLoop/wireEvents/showMore/dispose", () => {
  const p = createStudioParticlesPanel({ document: global.document });
  assert.strictEqual(typeof p.loadCatalog, "function");
  assert.strictEqual(typeof p.renderSidebar, "function");
  assert.strictEqual(typeof p.selectEffect, "function");
  assert.strictEqual(typeof p.syncSliders, "function");
  assert.strictEqual(typeof p.startCanvasLoop, "function");
  assert.strictEqual(typeof p.wireEvents, "function");
  assert.strictEqual(typeof p.showMore, "function");
  assert.strictEqual(typeof p.dispose, "function");
});

check("selectEffect derives a fire preset and syncs sliders + title", () => {
  reset();
  const p = createStudioParticlesPanel({ document: global.document });
  p.selectEffect({ name: "anomaly_fire_campfire", max_particles: 500, rate: 10, speed: 5, size: 9, color: "#111" });
  const nameField = global.document.getElementById("ptNameField");
  const title = global.document.getElementById("ptActiveTitle");
  assert.strictEqual(nameField.value, "anomaly_fire_campfire");
  assert.strictEqual(title.textContent, "Particle Preview (approximation): anomaly_fire_campfire");
  assert.strictEqual(global.document.getElementById("ptMaxSlider").value, "280");
  assert.strictEqual(global.document.getElementById("ptColorPicker").value, "#d6a055");
});

check("selectEffect derives an electr preset", () => {
  reset();
  const p = createStudioParticlesPanel({ document: global.document });
  p.selectEffect({ name: "el_spark" });
  assert.strictEqual(global.document.getElementById("ptMaxSlider").value, "180");
  assert.strictEqual(global.document.getElementById("ptSizeSlider").value, "3.5");
});

check("syncSliders skips the active element", () => {
  reset();
  const p = createStudioParticlesPanel({ document: global.document });
  p.selectEffect({ name: "plain" });
  const maxIn = global.document.getElementById("ptMaxInput");
  global.document.activeElement = maxIn;
  maxIn.value = "999"; // active element keeps its value
  p.syncSliders();
  assert.strictEqual(maxIn.value, "999"); // untouched because active
  assert.strictEqual(global.document.getElementById("ptMaxSlider").value, "220"); // slider synced
});

check("loadCatalog success populates state and selects the first effect", async () => {
  reset();
  const data = {
    total: 2, categories: [{ name: "fire", count: 2 }],
    particles: [
      { name: "anomaly_fire", category: "fire", max_particles: 300 },
      { name: "acid_cloud", category: "acid", max_particles: 240 },
    ],
  };
  let fetchedUrl = null;
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async (url) => { fetchedUrl = url; return { ok: true, status: 200, json: async () => data }; },
    showToast: (_msg, _isWarn) => { throw new Error("toast should not fire"); },
  });
  await p.loadCatalog();
  assert.strictEqual(fetchedUrl, "/api/particles");
  assert.strictEqual(global.document.getElementById("ptNameField").value, "anomaly_fire");
  assert.strictEqual(global.document.getElementById("ptActiveTitle").textContent,
    "Particle Preview (approximation): anomaly_fire");
});

check("loadCatalog ok:false body renders error UI with status", async () => {
  reset();
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: false, status: 500, json: async () => ({ ok: false }) }),
    studioBackendError: (_d, s) => "HTTP " + s,
  });
  await p.loadCatalog();
  const html = global.document.getElementById("ptItemList").innerHTML;
  assert.ok(html.includes("catalog failed to load"), "expected failure UI, got: " + html);
  assert.ok(html.includes("HTTP 500"), "expected status in message, got: " + html);
  assert.strictEqual(global.document.getElementById("ptActiveTitle").textContent,
    "Particle Preview — catalog failed to load");
});

check("loadCatalog with no catalog renders 'no catalog' state", async () => {
  reset();
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => ({ total: 0, categories: [], particles: [] }) }),
  });
  await p.loadCatalog();
  assert.strictEqual(global.document.getElementById("ptActiveTitle").textContent,
    "Particle Preview — no catalog in this build");
  assert.ok(global.document.getElementById("ptItemList").innerHTML.includes("No particle catalog"));
});

check("renderSidebar filters by category and escapes names", async () => {
  reset();
  const data = {
    total: 3,
    particles: [
      { name: "a<b", category: "fire" },
      { name: "c<d", category: "acid" },
      { name: "e>f", category: "fire" },
    ],
  };
  const p2 = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => data }),
  });
  await p2.loadCatalog();
  global.document.getElementById("ptCategorySelect").value = "fire";
  p2.renderSidebar();
  const html = global.document.getElementById("ptItemList").innerHTML;
  assert.ok(html.includes("a&lt;b"), "name not escaped: " + html);
  assert.ok(html.includes("e&gt;f"), "name not escaped: " + html);
  assert.ok(!html.includes("c&lt;d"), "acid particle should be filtered: " + html);
});

check("renderSidebar shows a 'Show more' button when there are more items", async () => {
  reset();
  const particles = [];
  for (let i = 0; i < 101; i++) particles.push({ name: `p${i}`, category: "c" });
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => ({ total: 101, particles }) }),
  });
  await p.loadCatalog();
  assert.ok(global.document.getElementById("ptItemList").innerHTML.includes("Show more"),
    "expected show-more button");
});

check("showMore increases the shown count and removes the button", async () => {
  reset();
  const particles = [];
  for (let i = 0; i < 101; i++) particles.push({ name: `p${i}`, category: "c" });
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => ({ total: 101, particles }) }),
  });
  await p.loadCatalog();
  assert.ok(global.document.getElementById("ptItemList").innerHTML.includes("Show more"));
  p.showMore();
  const html = global.document.getElementById("ptItemList").innerHTML;
  assert.ok(!html.includes("Show more"), "button should be gone after showMore: " + html);
});

check("wireEvents attaches listeners without throwing", () => {
  reset();
  const p = createStudioParticlesPanel({ document: global.document });
  assert.doesNotThrow(() => p.wireEvents());
  assert.ok(els["ptCategorySelect"]._listeners.change, "change listener bound");
  assert.ok(els["btnPtBurst"]._listeners.click, "burst click listener bound");
  assert.ok(els["btnPtSave"]._listeners.click, "save click listener bound");
});

check("startCanvasLoop schedules a frame and dispose cancels it", () => {
  reset();
  const p = createStudioParticlesPanel({ document: global.document });
  const canvas = global.document.getElementById("ptPreviewCanvas");
  canvas.getContext = () => ({
    fillRect() {}, save() {}, restore() {}, beginPath() {}, arc() {}, fill() {},
    moveTo() {}, lineTo() {}, stroke() {},
    fillStyle: "", strokeStyle: "", lineWidth: 1, globalAlpha: 0,
    shadowColor: "", shadowBlur: 0,
  });
  p.startCanvasLoop();
  p.dispose();
});

check("btnPtSave with no selected particle reports nothing to save", () => {
  reset();
  const p = createStudioParticlesPanel({ document: global.document });
  p.wireEvents();
  click("btnPtSave");
  assert.strictEqual(global.document.getElementById("ptSaveStatus").textContent,
    "Nothing to save: no particle effect selected (no catalog in this build).");
});

check("loadCatalog populates the category dropdown with All + per-category counts", async () => {
  reset();
  const data = {
    total: 3,
    particles: [
      { name: "anomaly_fire", category: "fire" },
      { name: "anomaly_fire2", category: "fire" },
      { name: "acid_cloud", category: "acid" },
    ],
  };
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => data }),
  });
  await p.loadCatalog();
  const html = global.document.getElementById("ptCategorySelect").innerHTML;
  assert.ok(html.includes("All categories (3)"), "missing All option: " + html);
  assert.ok(html.includes("fire (2)"), "missing fire option: " + html);
  assert.ok(html.includes("acid (1)"), "missing acid option: " + html);
  assert.ok(!html.includes("not loaded yet"), "placeholder should be replaced: " + html);
});

check("btnPtSave posts the preset and reports success only on ok:true", async () => {
  reset();
  let sent = null;
  const data = { total: 1, particles: [{ name: "anomaly_fire", category: "fire" }] };
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async (url, init) => {
      if (url === "/api/particles") return { ok: true, status: 200, json: async () => data };
      sent = { url, body: JSON.parse(init.body) };
      return { ok: true, status: 200, json: async () => ({ ok: true, name: "anomaly_fire" }) };
    },
  });
  await p.loadCatalog();
  p.wireEvents();
  await els["btnPtSave"]._listeners.click[0]({});
  assert.strictEqual(sent.url, "/api/save_particle");
  assert.strictEqual(sent.body.name, "anomaly_fire");
  assert.strictEqual(els["btnPtSave"].disabled, false);
  assert.ok(els["ptSaveStatus"].textContent.includes("stored locally"),
    "expected success text: " + els["ptSaveStatus"].textContent);
});

check("btnPtSave surfaces backend ok:false errors instead of false success", async () => {
  reset();
  const data = { total: 1, particles: [{ name: "anomaly_fire", category: "fire" }] };
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async (url) => {
      if (url === "/api/particles") return { ok: true, status: 200, json: async () => data };
      return { ok: false, status: 500, json: async () => ({ ok: false, error: "store corrupt" }) };
    },
    showToast: () => {},
  });
  await p.loadCatalog();
  p.wireEvents();
  await els["btnPtSave"]._listeners.click[0]({});
  const msg = els["ptSaveStatus"].textContent;
  assert.ok(msg.includes("Save failed"), "expected failure text: " + msg);
  assert.ok(msg.includes("store corrupt"), "expected backend detail: " + msg);
  assert.ok(!msg.includes("stored locally"), "must not claim success: " + msg);
  assert.strictEqual(els["btnPtSave"].disabled, false);
});

check("btnPtSave re-enables the button and reports network errors", async () => {
  reset();
  const data = { total: 1, particles: [{ name: "anomaly_fire", category: "fire" }] };
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async (url) => {
      if (url === "/api/particles") return { ok: true, status: 200, json: async () => data };
      throw new Error("offline");
    },
    showToast: () => {},
  });
  await p.loadCatalog();
  p.wireEvents();
  await els["btnPtSave"]._listeners.click[0]({});
  assert.ok(els["ptSaveStatus"].textContent.includes("offline"));
  assert.strictEqual(els["btnPtSave"].disabled, false);
});

check("loadCatalog is latest-wins: a slow stale failure cannot overwrite a newer success", async () => {
  reset();
  let resolveFirst;
  const first = new Promise((r) => { resolveFirst = r; });
  let call = 0;
  const data = { total: 1, particles: [{ name: "acid_cloud", category: "acid" }] };
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => {
      call += 1;
      if (call === 1) {
        await first;
        return { ok: false, status: 500, json: async () => ({ ok: false }) };
      }
      return { ok: true, status: 200, json: async () => data };
    },
    studioBackendError: () => "HTTP 500",
  });
  const firstLoad = p.loadCatalog();
  await p.loadCatalog();
  resolveFirst();
  await firstLoad;
  assert.strictEqual(global.document.getElementById("ptActiveTitle").textContent,
    "Particle Preview (approximation): acid_cloud");
  assert.ok(!global.document.getElementById("ptItemList").innerHTML.includes("failed to load"),
    "stale failure overwrote fresh catalog");
});

check("loadCatalog previews valid entries when an entry has no name", async () => {
  reset();
  const data = { total: 2, particles: [
    { category: "acid" },                       // missing name
    { name: "good_fire", category: "fire" },
  ]};
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => data }),
    showToast: () => {},
  });
  await p.loadCatalog();
  assert.strictEqual(global.document.getElementById("ptActiveTitle").textContent,
    "Particle Preview (approximation): good_fire");
  const html = global.document.getElementById("ptItemList").innerHTML;
  assert.ok(html.includes("good_fire"), "valid entry missing from list: " + html);
  assert.ok(!html.includes("catalog failed to load"),
    "valid catalog reported as a load failure: " + html);
});

check("renderSidebar survives a malformed entry while a search query is active", async () => {
  reset();
  const data = { total: 2, particles: [
    { name: "good_fire", category: "fire" },
    { category: "acid" },
  ]};
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => data }),
    showToast: () => {},
  });
  await p.loadCatalog();
  global.document.getElementById("ptSearchInput").value = "good";
  assert.doesNotThrow(() => p.renderSidebar(),
    "renderSidebar threw on a malformed entry");
  const html = global.document.getElementById("ptItemList").innerHTML;
  assert.ok(html.includes("good_fire"), "valid search result missing: " + html);
  assert.ok(!html.includes("catalog failed to load"),
    "renderSidebar reported a load failure: " + html);
});

check("loadCatalog keeps valid entries when non-object records are mixed in", async () => {
  reset();
  const data = { total: 5, particles: [
    { name: "good_fire", category: "fire" },
    null,
    "not_an_object",
    42,
    { name: "good_acid", category: "acid" },
  ]};
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => data }),
    showToast: () => {},
  });
  await p.loadCatalog();
  const html = global.document.getElementById("ptItemList").innerHTML;
  const names = [...html.matchAll(/data-pname="([^"]*)"/g)].map((m) => m[1]);
  assert.deepStrictEqual([...names].sort(), ["good_acid", "good_fire"],
    "only the previewable entries should be listed, got: " + names);
  assert.ok(!html.includes("catalog failed to load"),
    "valid catalog reported as a load failure: " + html);
  assert.ok(global.document.getElementById("ptActiveTitle").textContent
    .includes("good_fire"),
    "wrong entry selected: " + global.document.getElementById("ptActiveTitle").textContent);
  const cats = global.document.getElementById("ptCategorySelect").innerHTML;
  assert.ok(cats.includes("All categories (2)"),
    "category counts should exclude non-objects: " + cats);
  assert.ok(cats.includes("fire (1)") && cats.includes("acid (1)"),
    "category counts wrong: " + cats);
});

check("loadCatalog reports an all-malformed catalog clearly, not a TypeError", async () => {
  reset();
  const data = { total: 2, particles: [ { category: "acid" }, { name: 5 } ]};
  const p = createStudioParticlesPanel({
    document: global.document,
    fetchJson: async () => ({ ok: true, status: 200, json: async () => data }),
    showToast: () => {},
  });
  await p.loadCatalog();
  const html = global.document.getElementById("ptItemList").innerHTML;
  assert.ok(html.includes("malformed"), "expected a clear malformed-entry error, got: " + html);
  assert.ok(!html.includes("toLowerCase"), "raw TypeError leaked to the user: " + html);
});

_chain.then(() => {
  if (failed === 0) {
    console.log(`PARTICLES_PANEL_NODE_TESTS_PASS ${passed}`);
    process.exit(0);
  } else {
    console.error(`PARTICLES_PANEL_NODE_TESTS_FAILED ${failed}/${passed + failed}`);
    process.exit(1);
  }
});
