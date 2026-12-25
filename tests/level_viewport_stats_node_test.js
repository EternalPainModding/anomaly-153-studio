/* Node test: Props triangle HUD uses groupsMeta sums, not geometry-cap index buffers. */
"use strict";

const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");

(async () => {
  const mod = await import(
    pathToFileURL(path.join(__dirname, "..", "frontend", "modules", "level_viewport_stats.js")).href
  );
  const { computePropsTriangleCount, formatTriangleThousands } = mod;

  // Full index buffer at geometry cap (8M tris) vs small groupsMeta sum.
  const bogusIndex = { count: 24_000_000 };
  const groupsMeta = [
    { tex: "a", start: 0, count: 3000 },
    { tex: "b", start: 3000, count: 6000 },
  ];
  assert.strictEqual(
    computePropsTriangleCount({
      meshes: [{}, { geometry: { index: bogusIndex } }],
      groupsMeta,
      catCounts: [0, 8_000_000, 0, 0, 0, 0],
    }),
    3000,
  );

  assert.strictEqual(
    computePropsTriangleCount({
      meshes: [{}, { geometry: { index: { count: 9000 } } }],
      catCounts: [0, 100, 0, 0, 0, 0],
    }),
    3000,
  );

  assert.strictEqual(
    computePropsTriangleCount({
      meshes: [{}],
      catCounts: [0, 42, 0, 0, 0, 0],
    }),
    42,
  );

  assert.strictEqual(formatTriangleThousands(1_234_567), "1234.6k");
  assert.strictEqual(formatTriangleThousands(8_000_000), "8000.0k");

  console.log("level_viewport_stats_node_test: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});