/* M2.4 Node tests: frontend/modules/project_state_sync.js */
"use strict";

const assert = require("assert");
const { createNodeTestRunner } = require("./node_test_harness.js");
const { createStudioStore } = require("../frontend/modules/store.js");
const {
  applyActiveProjectSnapshot,
  captureProjectSwitchEpoch,
  rejectIfStaleProjectResponse,
} = require("../frontend/modules/project_state_sync.js");

const { check, finish } = createNodeTestRunner();

function installWindow() {
  global.window = {
    activeStudioProjectId: "default",
    activeStudioProjectGeneration: null,
    studioStore: createStudioStore({ now: () => 1000 }),
    selectedStudioObjectIds: ["x"],
    selectedStudioObjectId: "x",
    placedStudioObjects: [{ id: "x" }],
    studioHistory: {
      clear() {
        this.cleared = true;
      },
      cleared: false,
    },
  };
}

check("projectSwitch clears globals and store", async () => {
  installWindow();
  const out = applyActiveProjectSnapshot(
    { active_project: "mod_a", project_generation: 3 },
    { projectSwitch: true },
  );
  assert.strictEqual(out.switched, true);
  assert.strictEqual(window.activeStudioProjectId, "mod_a");
  assert.strictEqual(window.activeStudioProjectGeneration, 3);
  assert.deepStrictEqual(window.studioStore.getSelection().ids, []);
  assert.strictEqual(window.studioStore.getState().mapSpawn.level, null);
  assert.strictEqual(window.selectedStudioObjectId, null);
  assert.strictEqual(window.studioHistory.cleared, true);
});

check("first generation fill null to 0 does not bump epoch or wipe placed", async () => {
  installWindow();
  window.placedStudioObjects = [{ id: "keep-me" }];
  assert.strictEqual(window.activeStudioProjectGeneration, null);
  const epoch = captureProjectSwitchEpoch();
  const out = applyActiveProjectSnapshot(
    { active_project: "default", project_generation: 0 },
  );
  assert.strictEqual(out.switched, false);
  assert.strictEqual(captureProjectSwitchEpoch(), epoch);
  assert.strictEqual(window.activeStudioProjectGeneration, 0);
  assert.deepStrictEqual(window.placedStudioObjects, [{ id: "keep-me" }]);
});

check("badge refresh without identity change does not bump epoch", async () => {
  installWindow();
  applyActiveProjectSnapshot(
    { active_project: "default", project_generation: 1 },
    { projectSwitch: true },
  );
  const epoch = captureProjectSwitchEpoch();
  const out = applyActiveProjectSnapshot(
    { active_project: "default", project_generation: 1 },
  );
  assert.strictEqual(out.switched, false);
  assert.strictEqual(captureProjectSwitchEpoch(), epoch);
});

check("stale async responses rejected after switch", async () => {
  installWindow();
  const epoch = captureProjectSwitchEpoch();
  applyActiveProjectSnapshot(
    { active_project: "other", project_generation: 2 },
    { projectSwitch: true },
  );
  const stale = rejectIfStaleProjectResponse(epoch, "autosave");
  assert.strictEqual(stale.code, "PROJECT_SWITCH_STALE");
});

finish("M24_PROJECT_STATE_SYNC_PASS");