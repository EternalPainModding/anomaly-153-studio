/**
 * frontend/modules/project_state_sync.js  (M2.4)
 *
 * Single frontend coordinator for active project identity, generation
 * token, and cross-tab UI reset on project switch.  Plain ES module:
 * no fetch at load time.  Wired from studio_bootstrap.js and called
 * after project create/switch and when /api/projects refreshes the badge.
 */

"use strict";

let _switchEpoch = 0;

export function getProjectSwitchEpoch() {
  return _switchEpoch;
}

export function captureProjectSwitchEpoch() {
  return _switchEpoch;
}

export function isProjectSwitchEpochCurrent(epoch) {
  return epoch === _switchEpoch;
}

/**
 * Ignore in-flight async results composed before a project switch.
 * Returns an error object when stale, else null.
 */
export function rejectIfStaleProjectResponse(epoch, context = "request") {
  if (epoch !== undefined && epoch !== null && !isProjectSwitchEpochCurrent(epoch)) {
    return {
      ok: false,
      stale: true,
      code: "PROJECT_SWITCH_STALE",
      error: `${context} response ignored: the active project changed while the request was in flight`,
    };
  }
  return null;
}

function _resetCrossTabUi(store) {
  if (store && typeof store.syncMapSpawn === "function") {
    store.syncMapSpawn({
      level: null,
      spawns: [],
      selectedIndex: -1,
      spawnGroup: null,
      spawnOgfGroup: null,
    });
  }
  if (store && typeof store.clearNotifications === "function") {
    store.clearNotifications();
  }
  if (typeof window !== "undefined") {
    if (window.studioHistory && typeof window.studioHistory.clear === "function") {
      window.studioHistory.clear();
    } else {
      window.studioHistory?.clearKinds?.(["spawn", "graph", "placed", "visual"]);
    }
    window.selectedStudioObjectIds = [];
    window.selectedStudioObjectId = null;
    window.placedStudioObjects = [];
  }
}

/**
 * Apply backend project identity to window globals and window.studioStore.
 *
 * options.projectSwitch — force a full UI/history reset (create/switch/delete).
 * Without it, a reset happens only when project id or generation changes.
 */
export function applyActiveProjectSnapshot(snapshot = {}, options = {}) {
  const projectId = String(
    snapshot.project_id || snapshot.active_project || "default",
  );
  let generation = null;
  if (Number.isInteger(snapshot.project_generation)) {
    generation = snapshot.project_generation;
  } else if (Number.isInteger(snapshot.generation)) {
    generation = snapshot.generation;
  }

  if (typeof window === "undefined") {
    return { projectId, generation, epoch: _switchEpoch, switched: false };
  }

  const prevId = window.activeStudioProjectId || "default";
  const prevGen = window.activeStudioProjectGeneration;
  const prevGenKnown = Number.isInteger(prevGen);
  const genChanged = prevGenKnown
    && generation !== null
    && generation !== prevGen;
  const switched = Boolean(options.projectSwitch)
    || prevId !== projectId
    || genChanged;

  if (switched) {
    _switchEpoch += 1;
    if (typeof window !== "undefined" && typeof window.dispatchEvent === "function" && typeof CustomEvent === "function") window.dispatchEvent(new CustomEvent("studio-project-switch", { detail: { projectId, generation } }));
  }
  window.activeStudioProjectId = projectId;
  if (generation !== null) {
    window.activeStudioProjectGeneration = generation;
  }

  const store = window.studioStore;
  if (store) {
    if (switched) {
      const genOpts = generation !== null ? { generation } : {};
      store.setProject(projectId, genOpts);
      _resetCrossTabUi(store);
    } else if (generation !== null && typeof store.setProjectGeneration === "function") {
      store.setProjectGeneration(generation);
    }
  }

  return { projectId, generation, epoch: _switchEpoch, switched };
}

if (typeof window !== "undefined") {
  window.applyActiveProjectSnapshot = applyActiveProjectSnapshot;
  window.getProjectSwitchEpoch = getProjectSwitchEpoch;
  window.captureProjectSwitchEpoch = captureProjectSwitchEpoch;
  window.isProjectSwitchEpochCurrent = isProjectSwitchEpochCurrent;
  window.rejectIfStaleProjectResponse = rejectIfStaleProjectResponse;
}