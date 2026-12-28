/** frontend/modules/quest_graph_workspace.js (M2.3 thin shell)
 * Quest/dialog blueprint canvas — thin live shell that re-exports all
 * behaviour from the focused M2.3 modules and keeps every ``window.*``
 * global that the rest of the Studio (classic monoliths, 3D workspace,
 * index.html handlers) references.
 *
 * Behaviour is unchanged: every function body lives in its own module
 * (overview / sidebar / persistence / validation / wire / bind /
 * render / inspector / events) over the single shared state object in
 * quest_graph_state.js. This shell only wires ``window.*`` aliases and
 * installs the beforeunload save listener.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import {
  loadQuestsAndTipsOverview,
  loadFreshCampaignGraph,
  loadCampaignGraph,
  loadCustomGraph,
  loadFreshDialogGraph,
  questEmptyStateHtml,
  NO_BASE_HINT,
  ensureQuestPresetsLoaded,
  EMPTY_QUEST_PRESETS,
  invalidateQuestPresets,
} from "./quest_graph_overview.js";
import {
  graphPersistPayload,
  graphPersistSignature,
  beginGraphLoad,
  armGraphPersistenceBaseline,
  scheduleGraphPersistence,
  persistGraphNow,
  installBeforeUnloadSave,
  flushQuestGraphPersistence,
  getQuestGraphPersistenceState,
  resetQuestGraphForProjectSwitch,
  restorePersistedGraph,
  graphResetLabel,
  openGraphResetConfirm,
  closeGraphResetConfirm,
  confirmGraphReset,
  renameGraphNode,
  snapshotCurrentGraph,
  restoreGraphSnapshot,
  pushGraphUndoState,
  syncGraphUndoButtons,
} from "./quest_graph_persistence.js";
import {
  lastGraphValidation,
  graphValidationSignature,
  scheduleLiveGraphValidation,
  renderGraphValidation,
  validateCurrentStudioGraph,
} from "./quest_graph_validation.js";
import {
  QUEST_PIN_TYPES,
  pinsCompatible,
  edgePinType,
  toastIncompatiblePins,
  getCanvasCoordsFromClient,
  findTargetNodeForWire,
  updateWireVisualHighlights,
  clearActiveWireDrag,
  startWireConnectionGesture,
  connectBlueprintNodes,
  removeBlueprintEdges,
  disconnectBlueprintEdge,
} from "./quest_graph_wire.js";
import {
  applyQuestBinding,
  questNodesBoundTo,
  questNodesForBinding,
  bindQuestNodeToObject,
  openQuestNodeInQuestTab,
} from "./quest_graph_bind.js";
import {
  renderBlueprintGraph,
  computeBezierPathBetweenCoords,
  drawSvgEdges,
} from "./quest_graph_render.js";
import { selectBlueprintNode } from "./quest_graph_inspector_quest.js";
import { renderKindNodeInspector } from "./quest_graph_inspector_kind.js";
import { renderLoadscreenTipsList, inspectLoadscreenTip } from "./quest_graph_inspector_tips.js";
import { wireQuestTabEvents } from "./quest_graph_events.js";

// Checkbox-aware grid snap (live adapter over graph_layout's
// snapWithToggle). Overrides graph_layout's pure window.snapCoordToGrid
// because this shell loads after graph_layout.js in index.html.
function snapCoordToGrid(val) {
  return window.snapWithToggle(
    document.getElementById("chkSnapGraphGrid")?.checked !== false, val);
}

// ---- Legacy window aliases (all other Studio code references these) ----
window.loadQuestsAndTipsOverview = loadQuestsAndTipsOverview;
window.loadCampaignGraph = loadCampaignGraph;
window.loadCustomQuestGraph = loadCustomGraph;
window.renderBlueprintGraph = renderBlueprintGraph;
window.selectBlueprintNode = selectBlueprintNode;
window.snapCoordToGrid = snapCoordToGrid;
window.connectBlueprintNodes = connectBlueprintNodes;
window.disconnectBlueprintEdge = disconnectBlueprintEdge;
window.bindQuestNodeToObject = bindQuestNodeToObject;
window.wireQuestTabEvents = wireQuestTabEvents;
window.getCurrentQuestGraph = () => state.currentGraph;
window.scheduleQuestGraphPersistence = scheduleGraphPersistence;
window.getQuestGraphPersistenceState = getQuestGraphPersistenceState;
window.flushQuestGraphPersistence = flushQuestGraphPersistence;
window.resetQuestGraphForProjectSwitch = resetQuestGraphForProjectSwitch;
window.questNodesBoundTo = questNodesBoundTo;
window.questNodesForBinding = questNodesForBinding;
window.openGraphResetConfirm = openGraphResetConfirm;
window.confirmGraphReset = confirmGraphReset;
window.validateCurrentStudioGraph = validateCurrentStudioGraph;
window.renderGraphValidation = renderGraphValidation;
window.scheduleLiveGraphValidation = scheduleLiveGraphValidation;
window.questPinsCompatible = pinsCompatible;

window.undoQuestOrDialogGraph = function () {
  return window.triggerStudioUndo ? window.triggerStudioUndo() : Promise.resolve({ ok: false });
};

window.redoQuestOrDialogGraph = function () {
  return window.triggerStudioRedo ? window.triggerStudioRedo() : Promise.resolve({ ok: false });
};

window.studioQuestGraph = {
  getOverview: () => state.questsOverview,
  hasOverview: () => !!state.questsOverview,
};

window.studioQuestGraphInternals = {
  get currentGraph() { return state.currentGraph; },
  set currentGraph(g) { state.currentGraph = g; },
  get selectedQuestNode() { return state.selectedQuestNode; },
  set selectedQuestNode(n) { state.selectedQuestNode = n; },
  get currentLayoutMode() { return state.currentLayoutMode; },
  set currentLayoutMode(m) { state.currentLayoutMode = m; },
  get graphIdentity() { return state._graphIdentity; },
  set graphIdentity(id) { state._graphIdentity = id; },
  get activeSubTab() { return state.activeSubTab; },
  set activeSubTab(v) { state.activeSubTab = v; },
  setPersistDisabled(v) { state._graphPersistDisabled = v; },
  setPersistReady(v) { state._graphPersistReady = v; },
};

// Last-edit-on-tab-close save (Paket L).
installBeforeUnloadSave();

export function createStub() { return {}; }
