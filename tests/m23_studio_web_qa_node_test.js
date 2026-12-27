/* Node tests for frontend/modules/studio_web_qa.js URL/QA boot logic (M2.3 slice 27).
 *
 * Covers the parameter routing (tab/drawer/cam/grass/play), the QA hold
 * image, the one-shot qa_auto scheduling, and the window.runStudioWebQA
 * report. The 14-step browser flow itself is an E2E script and is exercised
 * against the real app, not with fake DOMs.
 *   `node tests/m23_studio_web_qa_node_test.js`
 */
"use strict";
const assert = require("assert");
const { createStudioWebQa } = require("../frontend/modules/studio_web_qa.js");
const { makeHarness } = require("./m23_dom_fakes.js");

let passed = 0;
function ok(name, fn) {
  fn();
  passed += 1;
  console.log("  ok -", name);
}

function createTimers() {
  const timeouts = new Map();
  const intervals = new Map();
  let next = 1;
  return {
    timeouts,
    intervals,
    timeoutCalls: [],
    intervalCalls: [],
    setTimeout(fn, ms) {
      const id = next++;
      timeouts.set(id, { fn, ms });
      this.timeoutCalls.push(ms);
      return id;
    },
    clearTimeout(id) { timeouts.delete(id); },
    setInterval(fn, ms) {
      const id = next++;
      intervals.set(id, { fn, ms });
      this.intervalCalls.push(ms);
      return id;
    },
    clearInterval(id) { intervals.delete(id); },
    runTimeout(id) {
      const t = timeouts.get(id);
      timeouts.delete(id);
      if (t) t.fn();
    },
  };
}

function setupQa(search = "", opts = {}) {
  const { doc, win } = makeHarness();
  const timers = createTimers();
  const calls = [];
  const runtime = win;
  runtime.location = { search };
  runtime.switchTab = (id) => calls.push(["switch", id]);
  runtime.loadQuestsAndTipsOverview = () => calls.push(["quests"]);
  runtime.studioParticlesPanel = { loadCatalog: () => calls.push(["particles"]) };
  runtime.loadSdk07ParityTab = () => calls.push(["sdk07"]);
  runtime.appendStudioLog = (...args) => calls.push(["log", ...args]);
  runtime.showStudioToast = (msg, isWarn) => calls.push(["toast", msg, isWarn]);
  runtime.toggleRealTexturesAndGrass = (v) => calls.push(["grass", v]);
  runtime.mapCamera = {
    position: { set(...args) { calls.push(["camPos", ...args]); } },
    target: { set(...args) { calls.push(["camTarget", ...args]); } },
    updateProjectionMatrix() {},
  };
  runtime.mapControls = {
    target: { set(...args) { calls.push(["camTargetCtrl", ...args]); } },
    update() { calls.push(["controlsUpdate"]); },
  };

  const qa = createStudioWebQa({
    runtime,
    document: doc,
    fetch: async () => ({ ok: true, json: async () => ({}) }),
    timers,
    URLSearchParams,
    getComputedStyle: (el) => ({
      display: el.style.display === "none" ? "none" : "block",
    }),
    getCformMeshes: () => opts.cformMeshes || [],
  });

  function addDrawer() {
    const d = doc.createElement("div");
    d.id = "landscapeDrawer";
    d.style.display = "none";
    doc.body.appendChild(d);
    return d;
  }

  return { doc, win, runtime, qa, timers, calls, addDrawer };
}

ok("?tab= quests/particles/sdk07 activates the tab and its loader", () => {
  const h = setupQa("?tab=quests");
  h.qa.handleUrlParamsAndQA();
  assert.deepStrictEqual(h.calls, [["switch", "quests"], ["quests"]]);

  h.calls.length = 0;
  h.runtime.location.search = "?tab=particles";
  h.qa.handleUrlParamsAndQA();
  assert.deepStrictEqual(h.calls, [["switch", "particles"], ["particles"]]);

  h.calls.length = 0;
  h.runtime.location.search = "?tab=sdk07";
  h.qa.handleUrlParamsAndQA();
  assert.deepStrictEqual(h.calls, [["switch", "sdk07"], ["sdk07"]]);

  h.calls.length = 0;
  h.runtime.location.search = "?tab=nope";
  h.qa.handleUrlParamsAndQA();
  // Unknown tabs still go through switchTab (original behaviour); only the
  // per-tab loaders are conditional.
  assert.deepStrictEqual(h.calls, [["switch", "nope"]]);
});

ok("?drawer=landscape opens the drawer and does not otherwise change it", () => {
  const h = setupQa("");
  const drawer = h.addDrawer();
  h.qa.handleUrlParamsAndQA();
  assert.strictEqual(drawer.style.display, "none");

  h.runtime.location.search = "?drawer=landscape";
  h.qa.handleUrlParamsAndQA();
  assert.strictEqual(drawer.style.display, "block");
});

ok("?wait_sec adds the timer-only hold image and does not start the QA flow", () => {
  const h = setupQa("?wait_sec=5");
  h.qa.handleUrlParamsAndQA();
  assert.strictEqual(h.win._qaAutoStarted, true);
  const img = h.doc.body.children.find((c) => c.tagName === "IMG");
  assert.ok(img, "hold image appended");
  assert.match(img.src, /\/api\/qa_hold_until_done\?timer_only=1&wait=5&t=/);
  assert.strictEqual(h.timers.timeoutCalls.length, 0, "no auto-QA 900ms timer");
  assert.ok(!h.calls.some((c) => c[0] === "log"), "no QA harness run");
});

ok("?qa_auto=1 schedules the harness once and guards repeat boots", () => {
  const h = setupQa("?qa_auto=1");
  h.qa.handleUrlParamsAndQA();
  assert.strictEqual(h.win._qaAutoStarted, true);
  const img = h.doc.body.children.find((c) => c.tagName === "IMG");
  assert.ok(img);
  assert.match(img.src, /\/api\/qa_hold_until_done\?t=/);
  assert.ok(!img.src.includes("timer_only"));
  assert.deepStrictEqual(h.timers.timeoutCalls, [900]);
  const scheduled = h.timers.timeouts.get([...h.timers.timeouts.keys()][0]);
  assert.strictEqual(typeof scheduled.fn, "function");

  // second boot must not reschedule or restart the guard
  h.qa.handleUrlParamsAndQA();
  assert.strictEqual(h.timers.timeoutCalls.length, 1);
});

ok("runStudioWebQA reports the DOM contract and the canvas size", () => {
  const h = setupQa("");
  const ws = h.doc.createElement("div");
  ws.className = "workspace";
  ws.id = "tab-map";
  h.doc.body.appendChild(ws);
  const hidden = h.doc.createElement("div");
  hidden.className = "workspace";
  hidden.id = "tab-quests";
  hidden.style.display = "none";
  h.doc.body.appendChild(hidden);
  for (const id of ["map", "ogf", "ltx", "pack", "quests", "particles", "sdk07", "howto"]) {
    const b = h.doc.createElement("button");
    b.className = "nav-btn";
    b.dataset.tab = id;
    b.textContent = id;
    h.doc.body.appendChild(b);
  }
  const canvas = h.doc.createElement("div");
  canvas.id = "mapCanvas";
  canvas._rect = { left: 0, top: 0, width: 1280, height: 720 };
  h.doc.body.appendChild(canvas);
  h.doc.getElementById("btnToggleDirector") || (() => {
    const b = h.doc.createElement("button");
    b.id = "btnToggleDirector";
    h.doc.body.appendChild(b);
  })();
  h.doc.getElementById("btnToggleLandscape") || (() => {
    const b = h.doc.createElement("button");
    b.id = "btnToggleLandscape";
    h.doc.body.appendChild(b);
  })();
  h.addDrawer();

  const report = h.qa.runStudioWebQA();
  assert.strictEqual(report.ok, true);
  assert.strictEqual(report.totalWorkspaces, 2);
  assert.strictEqual(report.visibleWorkspaceCount, 1);
  assert.strictEqual(report.activeWorkspaceId, "tab-map");
  assert.strictEqual(report.navButtonsCount, 8);
  assert.deepStrictEqual(report.navButtonLabels, [
    "map", "ogf", "ltx", "pack", "quests", "particles", "sdk07", "howto",
  ]);
  assert.deepStrictEqual(report.mapCanvasSize, { width: 1280, height: 720 });
  assert.strictEqual(report.hasEdenToolbar, true);
  assert.strictEqual(report.hasLandscapeToolbar, true);
  assert.strictEqual(report.hasLandscapeDrawer, true);

  // Contract violation: two visible workspaces => ok:false
  hidden.style.display = "block";
  assert.strictEqual(h.qa.runStudioWebQA().ok, false);
});

ok("cam/grass/play params apply once the CFORM is ready", () => {
  const h = setupQa("?cam=1,2,3,4,5,6&grass=1&play=1", { cformMeshes: [{}] });
  h.qa.handleUrlParamsAndQA();
  assert.deepStrictEqual(h.timers.intervalCalls, [150]);
  assert.strictEqual(h.timers.intervals.size, 1);

  const poll = h.timers.intervals.get([...h.timers.intervals.keys()][0]);
  poll.fn();

  assert.deepStrictEqual(h.calls.filter((c) => c[0] === "camPos"), [["camPos", 1, 2, 3]]);
  assert.deepStrictEqual(h.calls.filter((c) => c[0] === "camTargetCtrl"), [["camTargetCtrl", 4, 5, 6]]);
  assert.ok(h.calls.some((c) => c[0] === "controlsUpdate"));
  assert.ok(h.calls.some((c) => c[0] === "grass" && c[1] === true));
  assert.ok(h.calls.some((c) => c[0] === "toast" && /Play-in-Engine UI was removed/.test(c[1])));
  assert.strictEqual(h.timers.intervals.size, 0, "polling stopped");
});

console.log(`STUDIO_WEB_QA_NODE_TESTS_PASS ${passed}`);