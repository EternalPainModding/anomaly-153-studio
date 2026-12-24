/* Node logic tests for the level-load-wait window accessors exposed by
 * frontend/modules/map_viewport_store.js (M2.3 map viewport state slice).
 *
 * waitForLevelLoaded (browser E2E, used by tests/m51_responsive_matrix.mjs
 * and studio-browser-check/check.mjs) relies on window.__loadedLevelName and
 * window.__cformMeshCount to prove a level actually loaded with real level
 * geometry, rather than passing on an empty grid or a page that never began a
 * level load. These accessors are executed for real under Node here, not
 * string-matched. Run directly: `node tests/m23_level_load_wait_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const assert = require("assert");
const { installMapSpawnWindowAccessors } = require("../frontend/modules/map_viewport_store.js");
const {
  getLoadedLevelName, setLoadedLevelName,
  getCformMeshes, setCformMeshes,
} = require("../frontend/modules/map_viewport_state_core.js");

let passed = 0;
let failed = 0;
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`ok - ${name}`);
  } catch (err) {
    failed += 1;
    console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
  }
}

// Minimal fake window (Object.defineProperty is the standard one and works on any object).
function mkWindow() { return {}; }

check("installs read-only __loadedLevelName getter reflecting loaded-level state", () => {
  const win = mkWindow();
  const saved = globalThis.window;
  globalThis.window = win;
  try {
    installMapSpawnWindowAccessors();
    assert.ok(Object.prototype.hasOwnProperty.call(win, "__loadedLevelName"), "__loadedLevelName installed");
    const desc = Object.getOwnPropertyDescriptor(win, "__loadedLevelName");
    assert.ok(desc && typeof desc.get === "function", "getter present");
    assert.strictEqual(desc.set, undefined, "read-only (no setter)");
    assert.strictEqual(win.__loadedLevelName, null, "initial null (no level loaded)");
    setLoadedLevelName("l01_escape");
    assert.strictEqual(win.__loadedLevelName, "l01_escape", "reflects loaded level name");
    setLoadedLevelName(null);
  } finally {
    globalThis.window = saved;
  }
});

check("installs read-only __cformMeshCount getter reflecting geometry mesh count", () => {
  const win = mkWindow();
  const saved = globalThis.window;
  globalThis.window = win;
  try {
    installMapSpawnWindowAccessors();
    assert.ok(Object.prototype.hasOwnProperty.call(win, "__cformMeshCount"), "__cformMeshCount installed");
    const desc = Object.getOwnPropertyDescriptor(win, "__cformMeshCount");
    assert.ok(desc && typeof desc.get === "function", "getter present");
    assert.strictEqual(desc.set, undefined, "read-only (no setter)");
    assert.strictEqual(win.__cformMeshCount, 0, "initial zero (all-null cformMeshes)");
    setCformMeshes(0, { geometry: {} });
    setCformMeshes(2, { geometry: {} });
    setCformMeshes(4, { geometry: {} });
    assert.strictEqual(win.__cformMeshCount, 3, "counts non-null cform meshes");
    setCformMeshes(0, null);
    setCformMeshes(2, null);
    setCformMeshes(4, null);
  } finally {
    globalThis.window = saved;
  }
});

check("missing window is a safe no-op", () => {
  const saved = globalThis.window;
  delete globalThis.window;
  try {
    installMapSpawnWindowAccessors(); // must not throw without a window
  } finally {
    globalThis.window = saved;
  }
});

console.log(`\n${passed} passed, ${failed} failed`);
console.log(`LEVEL_LOAD_WAIT_NODE_TESTS_PASS ${passed}`);
process.exitCode = failed === 0 ? 0 : 1;
