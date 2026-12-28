/* Node regression test for the M4 World-tab load retry (M4).
 *
 * Bug: switchTab('map') latched window.__level3DLoadedOnce = true before a
 * level load finished. If the first World activation happened while the
 * Anomaly .db0 VFS/levels were still mounting (or the overview had no
 * loadable levels), the tab showed "not mounted / no levels" and every later
 * World activation skipped the load because the latch was set.
 *
 * The fix routes the decision through selectWorldLevelToLoad(), which keys
 * off the actual loaded/loading state and therefore retries. This test fails
 * without the helper/behaviour and passes with it.
 */
"use strict";
const assert = require("assert");
const { selectWorldLevelToLoad } = require("../frontend/modules/world_level_load_plan.js");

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

check("returns null when a level is already loaded", () => {
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: "l01_escape",
      levelLoading: false,
      loadableLevels: ["l01_escape"],
      currentLevel: "l01_escape",
    }),
    null,
    "no reload while a level is loaded",
  );
});

check("returns null while a load is already running (no duplicate load)", () => {
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: null,
      levelLoading: true,
      loadableLevels: ["l01_escape"],
      currentLevel: null,
    }),
    null,
    "does not start a second load",
  );
});

check("retries when the latch is set but no level is loaded (VFS not ready)", () => {
  // Regression: the old switchTab latched __level3DLoadedOnce and skipped.
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: null,
      levelLoading: false,
      loadableLevels: ["l01_escape", "l02_garbage"],
      currentLevel: null,
    }),
    "l01_escape",
    "loads once the VFS/levels are available",
  );
});

check("returns undefined when the overview is ready but nothing is loadable", () => {
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: null,
      levelLoading: false,
      loadableLevels: [],
      currentLevel: null,
    }),
    undefined,
    "caller shows the honest empty state",
  );
});

check("prefers the current level, then l01_escape, then the first loadable", () => {
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: null,
      levelLoading: false,
      loadableLevels: ["l02_garbage", "l01_escape"],
      currentLevel: "l02_garbage",
    }),
    "l02_garbage",
    "current level wins",
  );
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: null,
      levelLoading: false,
      loadableLevels: ["l02_garbage", "l01_escape"],
      currentLevel: "not_loaded",
    }),
    "l01_escape",
    "falls back to l01_escape",
  );
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: null,
      levelLoading: false,
      loadableLevels: ["l02_garbage", "l03_agroprom"],
      currentLevel: null,
    }),
    "l02_garbage",
    "falls back to the first loadable level",
  );
});

check("tolerates a missing/null loadable list", () => {
  assert.strictEqual(
    selectWorldLevelToLoad({
      loadedLevelName: null,
      levelLoading: false,
      loadableLevels: null,
      currentLevel: null,
    }),
    undefined,
    "honest empty state instead of throwing",
  );
});

console.log(`\n${passed} passed, ${failed} failed`);
console.log("WORLD_RETRY_NODE_TESTS_PASS " + passed);
process.exitCode = failed === 0 ? 0 : 1;