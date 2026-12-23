/* Node test: studio_bootstrap instantiates window.studioStore (P0-3).
 * Run: node tests/m23_studio_bootstrap_node_test.js */
"use strict";
const assert = require("assert");
const path = require("path");
const { spawnSync } = require("child_process");
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();
const repoRoot = path.join(__dirname, "..");

check("studio_bootstrap creates window.studioStore with getState", async () => {
  const script = `
import { createStudioStore } from "./frontend/modules/store.js";
const w = globalThis;
w.window = {
  createStudioStore,
  studioStorageGet: (_k, def) => def,
  studioStorageSet: () => {},
  addEventListener: () => {},
};
await import("./frontend/modules/studio_bootstrap.js");
if (typeof w.window.studioStore !== "object") process.exit(2);
if (typeof w.window.studioStore.getState !== "function") process.exit(3);
if (w.window.studioStore.getState().project.id !== "default") process.exit(4);
`;
  const r = spawnSync(process.execPath, ["--input-type=module", "-e", script], {
    cwd: repoRoot,
    encoding: "utf8",
  });
  if (r.status !== 0) {
    throw new Error(
      `bootstrap subprocess failed (code ${r.status}): ${r.stderr || r.stdout}`,
    );
  }
  assert.strictEqual(r.status, 0);
});

finish("STUDIO_BOOTSTRAP_NODE_TESTS_PASS");