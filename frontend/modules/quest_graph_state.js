/** frontend/modules/quest_graph_state.js (M2.3)
 * Shared mutable state for the Quest / Dialog blueprint canvas.
 *
 * Extracted from frontend/modules/quest_graph_workspace.js so every
 * functional module reads and writes ONE canonical state object,
 * avoiding circular ES-module imports. This module is pure state:
 * no DOM, no fetch, no window at load time, so it loads headless
 * under Node. All browser access (DOM, fetch, toasts) goes through
 * window globals resolved at call time by the functional modules.
 */
"use strict";

export const state = {
  questsOverview: null,
  currentGraph: { nodes: [], edges: [], campaign: "" },
  selectedQuestNode: null,
  loadscreenTips: [],
  selectedTip: null,
  activeSubTab: "story", // "story" | "dialogs" | "tips"
  currentLayoutMode: "serpentine", // "serpentine" | "tree"
  // Paket L: whole-graph persistence identity & bookkeeping.
  _graphIdentity: { kind: "quest", graph_id: "custom" },
  _graphPersistReady: false,
  _graphPersistDisabled: false, // QA harness: never persist
  _graphPersistSignature: "",
  _graphPersistTimer: null,
  _graphPersistChain: Promise.resolve(),
  _graphPersistErrorSignature: "",
  // Paket G: live validation bookkeeping.
  lastGraphValidation: null,
  _validationTimer: null,
  _validationSignature: "",
  _validationPanelOpen: false,
  _simAssumeExternal: false,
  // Paket H: wire-drag bookkeeping.
  pendingWireFromId: null,
  wireDragState: null, // { nodeId, dir, pinType, startClientX, startClientY, curX, curY, moved, hoveredTargetId, twoClick, _onMove, _onUp }
  lastConnectedEdge: null, // { from, to, pin_type }
  activeNodeMap: {}, // id -> node, rebuilt by renderBlueprintGraph
  // Overview loading dedupe.
  _questsOverviewPromise: null,
  // Quest presets cache.
  cachedQuestPresets: null,
  _questPresetsPromise: null,
  // Sidebar list "show more" caps.
  _listNavState: { questShown: 100, dialogShown: 100, tipShown: 100 },
};
