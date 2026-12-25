"use strict";
const assert = require("assert");
const vm = require("vm");
const fs = require("fs");
const path = require("path");
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();

function bootUtils(initial) {
  const settings = { style: { display: initial.settingsDisplay || "none" } };
  let popoversClosed = false;
  const sandbox = {
    window: {
      editorMode: "translate",
      closeAllStudioPopovers() {
        popoversClosed = true;
      },
    },
    document: {
      body: {},
      readyState: "complete",
      getElementById(id) {
        if (id === "studioConfirmOverlay") return null;
        if (id === "v010SettingsModal") return settings;
        return null;
      },
      querySelector() {
        return null;
      },
      querySelectorAll() {
        return [];
      },
      addEventListener() {},
    },
    getComputedStyle(el) {
      return { display: el.style.display };
    },
    module: { exports: {} },
  };
  sandbox.global = sandbox.window;
  const src = fs.readFileSync(path.join(__dirname, "../frontend/studio_utils.js"), "utf8");
  vm.runInNewContext(src, sandbox, { filename: "studio_utils.js" });
  return { api: sandbox.module.exports, settings, getPopoversClosed: () => popoversClosed };
}

check("studioDismissOverlays returns true when a modal was visible", () => {
  const { api, settings, getPopoversClosed } = bootUtils({ settingsDisplay: "flex" });
  const dismissed = api.studioDismissOverlays({});
  assert.strictEqual(dismissed, true);
  assert.strictEqual(settings.style.display, "none");
  assert.strictEqual(getPopoversClosed(), true);
});

check("studioDismissOverlays leaves confirm overlay to its own Esc handler", () => {
  const { api, settings } = bootUtils({ settingsDisplay: "flex" });
  const sandbox = {
    window: { closeAllStudioPopovers() {} },
    document: {
      body: {},
      getElementById(id) {
        if (id === "studioConfirmOverlay") return { style: { display: "flex" } };
        if (id === "v010SettingsModal") return settings;
        return null;
      },
      querySelector() {
        return null;
      },
      querySelectorAll() {
        return [];
      },
      addEventListener() {},
      readyState: "complete",
    },
    getComputedStyle() {
      return { display: "flex" };
    },
    module: { exports: {} },
  };
  sandbox.global = sandbox.window;
  const src = fs.readFileSync(path.join(__dirname, "../frontend/studio_utils.js"), "utf8");
  vm.runInNewContext(src, sandbox, { filename: "studio_utils.js" });
  const dismissed = sandbox.module.exports.studioDismissOverlays({});
  assert.strictEqual(dismissed, false);
  assert.strictEqual(settings.style.display, "flex");
});

finish("WAVE4_OVERLAY_DISMISS_NODE_TESTS_PASS");