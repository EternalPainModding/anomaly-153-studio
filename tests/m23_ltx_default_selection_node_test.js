/* Node test: the World bootstrap must not probe a hardcoded LTX path that
 * is absent from the current mount (it used to emit a 404 and a misleading
 * load error on every boot).
 * Run: node tests/m23_ltx_default_selection_node_test.js */
"use strict";
const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();
const repoRoot = path.join(__dirname, "..");
const helperUrl = pathToFileURL(
  path.join(repoRoot, "frontend/modules/ltx_default_selection.js")
).href;

check("selectDefaultLtx opens the canonical path when it is in the mount", async () => {
  const { selectDefaultLtx } = await import(helperUrl);
  assert.strictEqual(
    selectDefaultLtx(["configs/alife.ltx", "items/weapons/w_ak74.ltx"]),
    "items/weapons/w_ak74.ltx"
  );
});

check("selectDefaultLtx accepts another w_ak74.ltx in the mount", async () => {
  const { selectDefaultLtx } = await import(helperUrl);
  assert.strictEqual(
    selectDefaultLtx(["libs/r1_base.ltx", "addons/weapons/w_ak74.ltx"]),
    "addons/weapons/w_ak74.ltx"
  );
});

check("selectDefaultLtx returns empty instead of guessing an unmounted path", async () => {
  const { selectDefaultLtx } = await import(helperUrl);
  assert.strictEqual(
    selectDefaultLtx(["configs/alife.ltx", "libs/r1_base.ltx"]),
    ""
  );
});

check("selectDefaultLtx tolerates empty/non-array input", async () => {
  const { selectDefaultLtx } = await import(helperUrl);
  assert.strictEqual(selectDefaultLtx([]), "");
  assert.strictEqual(selectDefaultLtx(undefined), "");
  assert.strictEqual(selectDefaultLtx(null), "");
  assert.strictEqual(selectDefaultLtx("items/weapons/w_ak74.ltx"), "");
});

check("selectDefaultLtx honours an explicit preferred path", async () => {
  const { selectDefaultLtx } = await import(helperUrl);
  assert.strictEqual(
    selectDefaultLtx(["items/weapons/w_ak74.ltx"], "items/weapons/w_ak74.ltx"),
    "items/weapons/w_ak74.ltx"
  );
  assert.strictEqual(
    selectDefaultLtx(["addons/weapons/w_ak74.ltx"], "items/weapons/w_ak74.ltx"),
    "addons/weapons/w_ak74.ltx"
  );
  assert.strictEqual(
    selectDefaultLtx(["libs/r1_base.ltx"], "items/weapons/w_ak74.ltx"),
    ""
  );
});

finish("LTX_DEFAULT_SELECTION_NODE_TESTS_PASS");