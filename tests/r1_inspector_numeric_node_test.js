/* Node logic tests for frontend/modules/inspector_numeric.js (R1 World-tab polish).
 *
 * The legacy inspector used parseFloat(value) || 0, so clearing/invalidating a
 * coordinate silently wrote 0 and could autosave a wrong spawn.  These tests
 * assert the strict parser rejects that input (no 0 substitution) and that the
 * reader blocks the commit, marking the invalid field red.
 *
 *   node tests/r1_inspector_numeric_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

const elements = new Map();
function el(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      id, value: "0", style: {}, classList: { add() {}, remove() {} },
    });
  }
  return elements.get(id);
}
global.document = { getElementById: (id) => el(id) };

let passed = 0;
let failed = 0;
const checks = [];
function check(name, fn) {
  checks.push({ name, fn });
}

function reset(values) {
  elements.clear();
  for (const [id, value] of Object.entries(values || {})) el(id).value = String(value);
}

check("parseInspectorNumber accepts finite decimals/exponents/zero", async () => {
  const { parseInspectorNumber } = await import("../frontend/modules/inspector_numeric.js");
  for (const [raw, expected] of [["0", 0], ["-2.5", -2.5], ["1e3", 1000],
    [".5", 0.5], ["+3", 3], ["1.", 1], ["-0.25e-2", -0.0025]]) {
    const r = parseInspectorNumber(raw);
    assert.strictEqual(r.ok, true, `should accept ${raw}`);
    assert.strictEqual(r.value, expected, `value for ${raw}`);
  }
});

check("parseInspectorNumber rejects empty/hex/comma/non-finite (no 0 substitution)", async () => {
  const { parseInspectorNumber } = await import("../frontend/modules/inspector_numeric.js");
  for (const raw of ["", "   ", "abc", "0x10", "1,5", "Infinity", "-Infinity",
    "NaN", "1e", "1e+", "1e999", "--1", "1 2"]) {
    const r = parseInspectorNumber(raw);
    assert.strictEqual(r.ok, false, `should reject ${JSON.stringify(raw)}`);
    assert.strictEqual(r.value, null, `no value for ${JSON.stringify(raw)}`);
  }
});

check("readSpawnInspectorNumbers commits a valid full edit", async () => {
  const { readSpawnInspectorNumbers } = await import("../frontend/modules/inspector_numeric.js");
  reset({
    inspPosX: "1.5", inspPosY: "-2", inspPosZ: "0",
    inspRotX: "0", inspRotY: "90", inspRotZ: "180",
  });
  const r = readSpawnInspectorNumbers();
  assert.strictEqual(r.ok, true);
  assert.deepStrictEqual(r.position, [1.5, -2, 0]);
  assert.deepStrictEqual(r.rotation, [0, 90, 180]);
});

check("readSpawnInspectorNumbers blocks an invalid Y and marks only that field", async () => {
  const { readSpawnInspectorNumbers } = await import("../frontend/modules/inspector_numeric.js");
  reset({
    inspPosX: "3", inspPosY: "", inspPosZ: "4",
    inspRotX: "0", inspRotY: "0", inspRotZ: "0",
  });
  const r = readSpawnInspectorNumbers();
  assert.strictEqual(r.ok, false, "invalid Y must block the commit (no 0 substitution)");
  assert.ok(el("inspPosY").style.borderColor.includes("#d29a86"), "invalid Y should be marked red");
  assert.strictEqual(el("inspPosX").style.borderColor, "", "valid X should not be marked");
  // After fixing Y, the reader succeeds and clears the marking.
  el("inspPosY").value = "7";
  const r2 = readSpawnInspectorNumbers();
  assert.strictEqual(r2.ok, true);
  assert.deepStrictEqual(r2.position, [3, 7, 4]);
  assert.strictEqual(el("inspPosY").style.borderColor, "", "fixed Y should clear the marking");
});

check("readSpawnInspectorNumbers rejects a hex rotation", async () => {
  const { readSpawnInspectorNumbers } = await import("../frontend/modules/inspector_numeric.js");
  reset({
    inspPosX: "0", inspPosY: "0", inspPosZ: "0",
    inspRotX: "0x10", inspRotY: "0", inspRotZ: "0",
  });
  assert.strictEqual(readSpawnInspectorNumbers().ok, false);
});

let _chain = Promise.resolve();
for (const c of checks) {
  _chain = _chain.then(async () => {
    try {
      await c.fn();
      passed += 1;
      console.log(`ok - ${c.name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${c.name}: ${err && err.stack ? err.stack : String(err)}`);
    }
  });
}
_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("INSPECTOR_NUMERIC_NODE_TESTS_PASS");
});