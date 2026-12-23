/* M2.4: deferred autosave UI binding in studio_v010_alpha.js */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();

function loadV010AlphaIife() {
  const src = fs.readFileSync(
    path.join(__dirname, "../frontend/studio_v010_alpha.js"),
    "utf8",
  );
  const win = {
    location: { search: "?qa_auto=v010" },
    studioStorageGet: () => "en",
    document: {
      readyState: "complete",
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener: () => {},
      getElementById: () => null,
    },
    I18N_V010: { en: { autosave_ready: "ready" } },
    studioFetchJson: async () => ({ ok: true }),
    showStudioToast: () => {},
    pollConsoleLogs: async () => {},
    setInterval: () => 0,
    clearInterval: () => {},
  };
  win.window = win;
  const sandbox = {
    window: win,
    document: win.document,
    localStorage: {
      getItem: () => null,
      setItem: () => {},
    },
    setTimeout: (fn) => { fn(); return 0; },
    clearTimeout: () => {},
    setInterval: global.setInterval,
    clearInterval: global.clearInterval,
    fetch: async () => ({ ok: true, json: async () => ({}) }),
    URLSearchParams: global.URLSearchParams,
  };
  vm.runInContext(src, vm.createContext(sandbox));
  return win;
}

check("ensureStudioAutosaveUIBound wires globals after module factory appears", async () => {
  const w = loadV010AlphaIife();
  assert.strictEqual(w.studioAutosaveUI, undefined);
  assert.strictEqual(typeof w.ensureStudioAutosaveUIBound, "function");

  let periodicStarted = false;
  w.createStudioAutosaveUI = () => ({
    isEnabled: () => true,
    syncBadgeUI: () => {},
    runAutosaveNow: async () => true,
    toggleAutosave: () => true,
    startPeriodic: () => { periodicStarted = true; },
    stopPeriodic: () => {},
  });

  assert.strictEqual(w.ensureStudioAutosaveUIBound(), true);
  assert.ok(w.studioAutosaveUI);
  assert.strictEqual(typeof w.toggleStudioAutosave, "function");
  assert.strictEqual(typeof w.runStudioAutosaveNow, "function");
  assert.strictEqual(periodicStarted, true);
});

check("toggleStudioAutosave stub exists before module bind and lazy-inits", async () => {
  const w = loadV010AlphaIife();
  assert.strictEqual(typeof w.toggleStudioAutosave, "function");
  assert.strictEqual(w.studioAutosaveUI, undefined);
  w.createStudioAutosaveUI = () => ({
    isEnabled: () => true,
    syncBadgeUI: () => {},
    runAutosaveNow: async () => true,
    toggleAutosave: (force) => force !== false,
    startPeriodic: () => {},
    stopPeriodic: () => {},
  });
  const next = w.toggleStudioAutosave(true);
  assert.strictEqual(next, true);
  assert.ok(w.studioAutosaveUI);
});

finish("M24_V010_AUTOSAVE_WIRING_PASS");