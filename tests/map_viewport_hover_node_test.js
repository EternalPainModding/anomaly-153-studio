/* Node test: hover path must not select on orbit and must skip CFORM without Alt. */
"use strict";

const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(
  path.join(__dirname, "..", "frontend/modules/map_viewport_interaction.js"),
  "utf8",
);

const moveFn = (src.match(/export function onMapPointerMove[\s\S]*?^}/m) || [""])[0];
const upFn = (src.match(/export function onMapPointerUp[\s\S]*?^}/m) || [""])[0];
const hoverFn = (src.match(/function runHoverRaycast[\s\S]*?^}/m) || [""])[0];

const checks = [
  ["orbitOrFlyActive early return in onMapPointerMove", /if \(orbitOrFlyActive\(\)\)/.test(moveFn)],
  ["hover uses requestAnimationFrame coalescing", /requestAnimationFrame/.test(moveFn)],
  ["selectSpawn only in onMapPointerUp", !/selectSpawn/.test(hoverFn) && /selectSpawn/.test(upFn)],
  ["no building CFORM pick in hover raycast", !/intersectObject\(cformMeshes\[1\]/.test(hoverFn)],
  ["CFORM hover only when altKey", /if \(e\.altKey\)/.test(hoverFn)],
];

let failed = 0;
for (const [label, ok] of checks) {
  if (!ok) {
    console.error(`FAIL: ${label}`);
    failed += 1;
  }
}
if (failed) process.exit(1);
console.log(`map_viewport_hover_node_test: ${checks.length} checks passed`);