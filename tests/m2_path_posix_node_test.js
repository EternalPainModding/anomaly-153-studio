/* Node regression test for POSIX mesh-path normalization (M2 live walk).
 *
 * The .db0 VFS / pre-flight validator resolve POSIX paths, but legacy preset
 * and data strings used Windows separators ("dynamics\equipments\quest\...").
 * Storing those paths produced SPAWN_MESH_MISSING errors and blocked export.
 * toPosixMeshPath() is used by the placement presets and the placement
 * create payload before the object is stored.
 *
 * Run: node tests/m2_path_posix_node_test.js
 * Exits non-zero on any failed assertion. No skips.
 */
"use strict";
const assert = require("assert");
const { toPosixMeshPath, toPosixSection } = require("../frontend/modules/path_utils.js");

let passed = 0;
let failed = 0;
function check(name, fn) {
  try { fn(); passed++; console.log(`ok - ${name}`); }
  catch (e) { failed++; console.error(`NOT ok - ${name}: ${e.message}`); }
}

check("converts backslashes to forward slashes", () =>
  assert.strictEqual(toPosixMeshPath("dynamics\\equipments\\quest\\box_black.ogf"), "dynamics/equipments/quest/box_black.ogf"));
check("leaves POSIX paths unchanged", () =>
  assert.strictEqual(toPosixMeshPath("dynamics/equipments/quest/box_black.ogf"), "dynamics/equipments/quest/box_black.ogf"));
check("is idempotent", () =>
  assert.strictEqual(toPosixMeshPath(toPosixMeshPath("a\\b/c.ogf")), "a/b/c.ogf"));
check("handles empty/null/undefined", () => {
  assert.strictEqual(toPosixMeshPath(""), "");
  assert.strictEqual(toPosixMeshPath(null), "");
  assert.strictEqual(toPosixMeshPath(undefined), "");
});
check("normalizes a full preset string mesh", () => {
  const preset = "quest_case_01|dynamics\\equipments\\quest\\box_black.ogf|item".split("|");
  assert.strictEqual(toPosixMeshPath(preset[1]), "dynamics/equipments/quest/box_black.ogf");
});
check("toPosixSection mirrors the path normalization", () =>
  assert.strictEqual(toPosixSection("a\\b"), "a/b"));

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);