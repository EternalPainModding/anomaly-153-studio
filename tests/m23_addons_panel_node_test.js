/* Node test: renderAddonsPanel honest NOT MOUNTED label (Stage 1). */
"use strict";

const container = {
  innerHTML: "",
  children: [],
  appendChild(row) {
    this.children.push(row);
  },
};

global.document = {
  getElementById(id) {
    return id === "addonsListContainer" ? container : null;
  },
  createElement() {
    return {
      style: {},
      innerHTML: "",
      appendChild() {},
      setAttribute() {},
    };
  },
};
global.window = global;
global.window.addEventListener = () => {};
global.window.requestAnimationFrame = (cb) => { if (typeof cb === "function") cb(); };
global.window.dispatchEvent = () => {};

(async () => {
  const assert = (await import("node:assert")).default;
  container.innerHTML = "";
  container.children.length = 0;
  const { renderAddonsPanel } = await import("../frontend/modules/map_viewport_ui.js");
  renderAddonsPanel([{
    name: "exports",
    path: "/exports",
    ready: false,
    levels_count: 0,
  }]);
  assert.strictEqual(container.children.length, 1);
  const rowHtml = container.children[0].innerHTML;
  assert.ok(rowHtml.includes("NOT MOUNTED — set Anomaly path in Paths & Settings"));
  assert.ok(!rowHtml.includes("SEPARATED / MODULAR"));
  console.log("m23_addons_panel_node_test: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});