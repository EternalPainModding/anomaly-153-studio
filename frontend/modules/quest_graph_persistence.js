/** frontend/modules/quest_graph_persistence.js (M2.3)
 * Whole-graph persistence (Paket L), graph reset (Paket M), and the
 * single graph-undo stack. DOM/fetch only at call time; loads
 * headless under Node. Imports shared state from quest_graph_state.js
 * and delegates canvas re-render / sidebar to sibling modules.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { renderQuestSidebarList } from "./quest_graph_sidebar.js";
import { selectBlueprintNode } from "./quest_graph_bind.js";
import { loadFreshCampaignGraph, loadFreshDialogGraph } from "./quest_graph_overview.js";

function escapeHtml(value) {
  if (typeof window !== "undefined" && typeof window.escapeHtml === "function") {
    return window.escapeHtml(value);
  }
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ---- Paket L: whole-graph persistence ---------------------------
export function graphPersistPayload() {
  return {
    kind: state._graphIdentity.kind,
    graph_id: state._graphIdentity.graph_id,
    label: state.currentGraph.label || "",
    layout_mode: state.currentLayoutMode,
    selected_id: state.selectedQuestNode ? state.selectedQuestNode.id : null,
    nodes: (state.currentGraph.nodes || []).map((n) => {
      const copy = { ...n };
      delete copy.pins; // derived on load, would go stale
      return copy;
    }),
    edges: (state.currentGraph.edges || []).map((e) => ({ ...e })),
  };
}

export function graphPersistSignature() {
  return JSON.stringify(graphPersistPayload());
}

export function beginGraphLoad(kind, graphId) {
  state._graphIdentity = { kind, graph_id: graphId };
  state._graphPersistReady = false;
  clearTimeout(state._graphPersistTimer);
}

export function armGraphPersistenceBaseline() {
  // The just-loaded/restored graph is the baseline: rendering it
  // must not re-save (and never overwrite a corrupt entry or the
  // fresh config graph) until the author actually edits.
  state._graphPersistSignature = graphPersistSignature();
  state._graphPersistReady = !state._graphPersistDisabled;
}

export function scheduleGraphPersistence() {
  if (!state._graphPersistReady || state._graphPersistDisabled) return;
  if (graphPersistSignature() === state._graphPersistSignature) return;
  clearTimeout(state._graphPersistTimer);
  state._graphPersistTimer = setTimeout(() => {
    persistGraphNow().catch(() => {});
  }, 500);
}

export function persistGraphNow() {
  // Serialize saves: a slow earlier save must never land after a
  // newer one and resurrect an older graph.
  state._graphPersistChain = state._graphPersistChain.then(async () => {
    if (!state._graphPersistReady || state._graphPersistDisabled) return null;
    const payload = graphPersistPayload();
    const signature = JSON.stringify(payload);
    if (signature === state._graphPersistSignature) return null;
    // Paket AK: a network throw here used to reject the chain
    // itself, so every later autosave silently never ran again
    // (the debounce caller swallows rejections).  Catch it,
    // report once per graph state like an HTTP failure, keep
    // the signature dirty so the next edit/flush retries, and
    // resolve so the chain stays alive.
    let res;
    try {
      res = await fetch("/api/quests/graph", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } catch (e) {
      const msg = `Graph not saved (${payload.kind}:${payload.graph_id}): `
        + `${(e && e.message) || e} — autosave will retry on the next edit.`;
      console.error(msg, e);
      if (state._graphPersistErrorSignature !== signature) {
        state._graphPersistErrorSignature = signature;
        (window.showStudioToast || console.error)(msg, true);
      }
      return { ok: false, error: String((e && e.message) || e) };
    }
    const out = await res.json().catch(() => ({}));
    if (!res.ok || out.ok === false) {
      const msg = `Graph not saved (${payload.kind}:${payload.graph_id}): ` +
        (out.error || `HTTP ${res.status}`);
      console.error(msg, out);
      if (state._graphPersistErrorSignature !== signature) {
        state._graphPersistErrorSignature = signature;
        (window.showStudioToast || console.error)(msg, true);
      }
      return out;
    }
    state._graphPersistSignature = signature;
    (out.warnings || []).forEach((w) =>
      (window.showStudioToast || console.log)(w, true));
    return out;
  });
  return state._graphPersistChain;
}

// Last edit inside the debounce window still leaves on tab close.
export function installBeforeUnloadSave() {
  if (typeof window === "undefined") return;
  window.addEventListener("beforeunload", () => {
    if (!state._graphPersistReady || state._graphPersistDisabled) return;
    const payload = graphPersistPayload();
    if (JSON.stringify(payload) === state._graphPersistSignature) return;
    try {
      navigator.sendBeacon(
        "/api/quests/graph",
        new Blob([JSON.stringify(payload)],
                 { type: "application/json" }));
    } catch (e) { /* debounced save already covers the normal path */ }
  });
}

// Immediate save for project switch / QA / tests.
export async function flushQuestGraphPersistence() {
  clearTimeout(state._graphPersistTimer);
  return persistGraphNow();
}

export function getQuestGraphPersistenceState() {
  return {
    identity: { ...state._graphIdentity },
    ready: state._graphPersistReady,
    disabled: state._graphPersistDisabled,
    dirty: graphPersistSignature() !== state._graphPersistSignature,
    node_count: (state.currentGraph.nodes || []).length,
    edge_count: (state.currentGraph.edges || []).length,
  };
}

// Project switch: the canvas graph belongs to the old project.
// Callers flush first; then drop it so no edit can persist the
// old project's graph into the new one.  Next quest-tab open
// reloads overview + the new project's persisted graph.
export function resetQuestGraphForProjectSwitch() {
  clearTimeout(state._graphPersistTimer);
  state._graphPersistReady = false;
  state._graphIdentity = { kind: "quest", graph_id: "custom" };
  state._graphPersistSignature = "";
  state.currentGraph = { nodes: [], edges: [], campaign: "" };
  state.selectedQuestNode = null;
  state.questsOverview = null;
  state._questsOverviewPromise = null;
  window.studioHistory?.clearKinds(["graph"]);
  renderBlueprintGraph();
  renderQuestSidebarList();
}

export async function restorePersistedGraph(kind, graphId) {
  let out;
  try {
    const res = await fetch(
      "/api/quests/graph?kind=" + encodeURIComponent(kind) +
      "&graph_id=" + encodeURIComponent(graphId));
    out = await res.json().catch(() => ({}));
    if (!res.ok || out.ok === false) {
      // Corrupt persisted graph: say so, keep the file untouched,
      // fall back to the fresh graph (caller).  Only a real edit
      // replaces it, and the backend keeps the .bak backup.
      const msg = out.error ||
        `Persisted ${kind} graph '${graphId}' could not be loaded ` +
        `(HTTP ${res.status})`;
      console.error(msg, out);
      (window.showStudioToast || console.error)(msg, true);
      return false;
    }
  } catch (e) {
    // Paket AK: was console-only -- the author saw a fresh
    // graph with no hint that a saved one failed to load.
    console.error("Persisted graph load failed:", e);
    (window.showStudioToast || console.error)(
      `Saved ${kind} graph '${graphId}' could not be loaded `
      + `(${(e && e.message) || e}) — showing the fresh config `
      + "graph; the saved graph was not touched.", true);
    return false;
  }
  if (!out.found || !out.graph) return false;
  const entry = out.graph;
  window.studioHistory?.clearKinds(["graph"]);
  state.currentLayoutMode = entry.layout_mode || "serpentine";
  state.currentGraph = {
    nodes: entry.nodes || [],
    edges: entry.edges || [],
    label: entry.label || "",
    file: kind === "quest" ? graphId : undefined,
    campaign: kind === "quest" ? graphId : "",
    is_dialog: kind === "dialog",
    persisted_graph: true,
    persisted_updated_at: entry.updated_at || "",
  };
  (state.currentGraph.nodes || []).forEach((n) => {
    n.title_en = n.title_en || n.title_text || n.title || n.id;
    n.descr_en = n.descr_en || n.descr_text || n.subtitle || "";
    n.target_functor = n.target_functor || n.target || "";
  });
  // Positions are persisted; only nodes without one get layout.
  if ((state.currentGraph.nodes || []).some(
      (n) => typeof n.x !== "number" || typeof n.y !== "number")) {
    window.computeHierarchicalGraphLayout(
      state.currentGraph.nodes || [], state.currentGraph.edges || [],
      state.currentLayoutMode, window.snapCoordToGrid);
  }
  state.selectedQuestNode =
    (state.currentGraph.nodes || []).find((x) => x.id === entry.selected_id) ||
    (state.currentGraph.nodes && state.currentGraph.nodes[0]) || null;
  renderQuestSidebarList();
  renderBlueprintGraph();
  if (state.selectedQuestNode) await selectBlueprintNode(state.selectedQuestNode);
  armGraphPersistenceBaseline();
  const kinds = (out.summary && out.summary.node_kinds) || {};
  (window.showStudioToast || console.log)(
    `Restored saved ${kind} graph '${graphId}' from project ` +
    `'${out.project}': ${(state.currentGraph.nodes || []).length} nodes ` +
    `(${kinds.quest || 0} quest, ${kinds.condition || 0} condition, ` +
    `${kinds.action || 0} action), ` +
    `${(state.currentGraph.edges || []).length} wires` +
    (entry.updated_at ? ` (saved ${entry.updated_at})` : ""), false);
  return true;
}

// ---- Paket M: reset a persisted graph to the fresh config state --
let _graphResetPending = null; // {kind, graph_id} while modal open

export function graphResetLabel(kind, graphId) {
  if (kind === "dialog") return `dialog '${graphId}'`;
  if (graphId === "custom") return "custom graph";
  return `campaign '${graphId}'`;
}

export async function openGraphResetConfirm() {
  if (state._graphPersistDisabled) {
    (window.showStudioToast || console.error)(
      "Graph reset is disabled in QA mode (nothing is persisted).", true);
    return;
  }
  await window.flushQuestGraphPersistence?.();
  const { kind, graph_id: graphId } = state._graphIdentity;
  let statusText;
  try {
    const res = await fetch(
      "/api/quests/graph?kind=" + encodeURIComponent(kind) +
      "&graph_id=" + encodeURIComponent(graphId));
    const out = await res.json().catch(() => ({}));
    if (!res.ok || out.ok === false) {
      statusText = `The saved graph is <b>corrupt</b> and cannot be ` +
        `loaded: ${escapeHtml(out.error || `HTTP ${res.status}`)} ` +
        `Resetting removes that corrupt entry.`;
    } else if (out.found && out.summary) {
      const s = out.summary;
      statusText = `A saved graph for the ${escapeHtml(graphResetLabel(kind, graphId))} ` +
        `exists in project '${escapeHtml(out.project || "")}': ` +
        `${s.node_count} nodes, ${s.edge_count} wires` +
        (s.updated_at ? `, saved ${escapeHtml(s.updated_at)}` : "") +
        `. It currently wins over the fresh config graph on every load.`;
    } else {
      statusText = `No saved graph for the ${escapeHtml(graphResetLabel(kind, graphId))} ` +
        `exists in this project — the fresh config graph already ` +
        `loads. Resetting only reloads it.`;
    }
  } catch (e) {
    (window.showStudioToast || console.error)(
      `Graph reset check failed: ${e.message || e}`, true);
    return;
  }
  const freshText = kind === "quest" && graphId === "custom"
    ? "The canvas becomes empty (a custom graph has no config state to fall back to)."
    : "The canvas then shows the fresh graph built from the mounted configs.";
  const textEl = document.getElementById("qGraphResetText");
  if (textEl) {
    textEl.innerHTML =
      `<p style="margin:0 0 8px 0;">${statusText}</p>` +
      `<p style="margin:0 0 8px 0;">Reset removes <b>only this saved graph</b>. ` +
      `${freshText} Other graphs and individually saved quest/dialog ` +
      `edits stay untouched.</p>` +
      `<p style="margin:0;">Safety net: the previous autosave state is kept as ` +
      `<code>state_latest.json.bak</code>, and <b>Ctrl+Z</b> right after the reset ` +
      `restores this canvas (and re-saves it).</p>`;
  }
  _graphResetPending = { kind, graph_id: graphId };
  const modal = document.getElementById("qGraphResetModal");
  if (modal) modal.style.display = "flex";
}

export function closeGraphResetConfirm() {
  _graphResetPending = null;
  const modal = document.getElementById("qGraphResetModal");
  if (modal) modal.style.display = "none";
}

export async function confirmGraphReset() {
  const pending = _graphResetPending;
  closeGraphResetConfirm();
  if (!pending) return null;
  const { kind, graph_id: graphId } = pending;
  // Disarm persistence before the entry disappears: a debounced
  // save of the old canvas must never resurrect it after reset.
  clearTimeout(state._graphPersistTimer);
  state._graphPersistReady = false;
  const beforeReset = snapshotCurrentGraph();
  let out;
  try {
    const res = await fetch("/api/quests/graph/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind, graph_id: graphId, confirm: true }),
    });
    out = await res.json().catch(() => ({}));
    if (!res.ok || out.ok === false) {
      throw new Error(out.error || `HTTP ${res.status}`);
    }
  } catch (e) {
    // Nothing was removed; re-arm on the unchanged canvas.
    armGraphPersistenceBaseline();
    (window.showStudioToast || console.error)(
      `Graph reset failed, nothing changed: ${e.message || e}`, true);
    return null;
  }
  beginGraphLoad(kind, graphId);
  try {
    if (kind === "dialog") {
      await loadFreshDialogGraph(graphId);
    } else if (graphId === "custom") {
      window.studioHistory?.clearKinds(["graph"]);
      state.currentLayoutMode = "serpentine";
      state.currentGraph = { nodes: [], edges: [], campaign: "custom" };
      state.selectedQuestNode = null;
      renderQuestSidebarList();
      renderBlueprintGraph();
      armGraphPersistenceBaseline();
    } else {
      await loadFreshCampaignGraph(graphId);
    }
  } catch (e) {
    console.error("Fresh graph load after reset failed:", e);
    (window.showStudioToast || console.error)(
      `Saved graph was reset, but loading the fresh graph failed: ` +
      `${e.message || e}`, true);
    return out;
  }
  // Undoable: record the pre-reset canvas as one graph-history
  // entry (fresh load cleared older graph entries).  Undoing
  // restores it and re-persists it through the normal save path.
  window.studioHistory?.recordSnapshot({
    kind: "graph",
    label: `Reset ${graphResetLabel(kind, graphId)}`,
    before: beforeReset,
    dedupeKey: "graph-reset:" + kind + ":" + graphId + ":" +
      JSON.stringify([beforeReset.nodes, beforeReset.edges]),
    capture: snapshotCurrentGraph,
    restore: restoreGraphSnapshot,
  });
  syncGraphUndoButtons();
  (out.warnings || []).forEach((w) =>
    (window.showStudioToast || console.log)(w, true));
  (window.showStudioToast || console.log)(
    out.reset
      ? `Reset ${graphResetLabel(kind, graphId)} to the fresh config ` +
        `state (backup: state_latest.json.bak, Ctrl+Z undoes).`
      : `No saved graph to reset; fresh config graph reloaded.`,
    false);
  return out;
}

// Rename keeps wires + provenance pointing at the node (Paket L:
// a dangling wire would make the whole graph unpersistable).
// Returns false (and toasts) on a duplicate/empty id.
export function renameGraphNode(node, newId) {
  newId = String(newId || "").trim();
  if (!newId || newId === node.id) return true;
  if ((state.currentGraph.nodes || []).some(
      (x) => x !== node && x.id === newId)) {
    (window.showStudioToast || console.error)(
      `Node id '${newId}' already exists in this graph; rename refused`,
      true);
    return false;
  }
  const oldId = node.id;
  (state.currentGraph.edges || []).forEach((e) => {
    if (e.from === oldId) e.from = newId;
    if (e.to === oldId) e.to = newId;
  });
  (state.currentGraph.nodes || []).forEach((x) => {
    (x.compiled_into || []).forEach((rec) => {
      if (rec.node_id === oldId) rec.node_id = newId;
    });
  });
  node.id = newId;
  return true;
}

// ---- Graph undo -------------------------------------------------
export function snapshotCurrentGraph() {
  return {
    layoutMode: state.currentLayoutMode,
    nodes: (state.currentGraph.nodes || []).map((n) => ({ ...n })),
    edges: (state.currentGraph.edges || []).map((e) => ({ ...e })),
    selectedId: state.selectedQuestNode ? state.selectedQuestNode.id : null,
  };
}

export function restoreGraphSnapshot(snap) {
  state.currentLayoutMode = snap.layoutMode || state.currentLayoutMode;
  state.currentGraph.nodes = snap.nodes || [];
  state.currentGraph.edges = snap.edges || [];
  state.selectedQuestNode = (state.currentGraph.nodes || []).find((x) => x.id === snap.selectedId) || state.currentGraph.nodes[0] || null;
  renderBlueprintGraph();
  if (state.selectedQuestNode) selectBlueprintNode(state.selectedQuestNode);
  // Paket L: undo/redo is a graph edit like any other -- the
  // restored state is what a reload must show.
  scheduleGraphPersistence();
}

export function pushGraphUndoState(actionLabel = "Graph edit") {
  if (!window.studioHistory || !state.currentGraph) return;
  const before = snapshotCurrentGraph();
  window.studioHistory.recordSnapshot({
    kind: "graph",
    label: actionLabel,
    before,
    // Dedupe on graph content only (selection/layout churn is not an edit).
    dedupeKey: JSON.stringify([before.nodes, before.edges]),
    capture: snapshotCurrentGraph,
    restore: restoreGraphSnapshot,
  });
}

export function syncGraphUndoButtons() {
  window.syncStudioHistoryButtons?.();
}


