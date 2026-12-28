/**
 * tests/quest_reward_input_node_test.js
 *
 * Regression test for the Story-tab quest inspector Goodwill field.
 *
 * The backend accepts whole numbers, including 0, and preserves them in
 * custom quest templates.  The UI must not substitute the default 50 for 0
 * or truncate decimals.  This test covers the shared parser that both the
 * guided expression builder and the "Save as Template" payload use.
 */
import assert from "node:assert/strict";
import { parseRewardGoodwill } from "../frontend/modules/quest_reward_input.js";

let passed = 0;
let failed = 0;
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`ok - ${name}`);
  } catch (err) {
    failed += 1;
    console.error(`FAIL - ${name}: ${err && err.message ? err.message : err}`);
  }
}

check("parses 0 as 0 (no default substitution)", () => {
  const r = parseRewardGoodwill("0");
  assert.equal(r.ok, true);
  assert.equal(r.value, 0);
});

check("parses padded/whitespace 0 as 0", () => {
  const r = parseRewardGoodwill("  0  ");
  assert.equal(r.ok, true);
  assert.equal(r.value, 0);
});

check("parses positive whole numbers", () => {
  assert.equal(parseRewardGoodwill("50").value, 50);
  assert.equal(parseRewardGoodwill("+50").value, 50);
  assert.equal(parseRewardGoodwill("007").value, 7);
});

check("parses integral decimal/scientific forms like the backend", () => {
  assert.equal(parseRewardGoodwill("50.0").value, 50);
  assert.equal(parseRewardGoodwill("1e2").value, 100);
  assert.equal(parseRewardGoodwill("-5").value, -5);
});

check("rejects empty/whitespace with a clear error", () => {
  for (const raw of ["", "   "]) {
    const r = parseRewardGoodwill(raw);
    assert.equal(r.ok, false);
    assert.match(r.error, /whole number/i);
  }
});

check("rejects non-numeric input", () => {
  const r = parseRewardGoodwill("abc");
  assert.equal(r.ok, false);
  assert.match(r.error, /whole number/i);
});

check("rejects fractional input instead of truncating", () => {
  for (const raw of ["50.5", "0.1", "1e-1", "50.0001"]) {
    const r = parseRewardGoodwill(raw);
    assert.equal(r.ok, false, `expected rejection for ${raw}`);
  }
});

check("rejects hex/binary literals and non-finite tokens", () => {
  for (const raw of ["0x10", "0b101", "0o17", "Infinity", "-Infinity", "NaN"]) {
    const r = parseRewardGoodwill(raw);
    assert.equal(r.ok, false, `expected rejection for ${raw}`);
  }
});

check("never returns the default 50 for invalid input", () => {
  for (const raw of ["", "abc", "50.5"]) {
    assert.equal(parseRewardGoodwill(raw).ok, false);
  }
});

if (failed === 0) {
  console.log(`QUEST_REWARD_INPUT_NODE_TESTS_PASS ${passed}`);
} else {
  process.exit(1);
}