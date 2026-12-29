/** frontend/modules/quest_graph_overview.js (M2.3)
 * Quest / dialog / tips overview loading: campaign, custom and dialog
 * graphs, plus quest presets caching. DOM/fetch only at call time;
 * loads headless under Node. Imports shared mutable state from
 * quest_graph_state.js and delegates to sibling modules via live
 * ES-module bindings (all calls happen at runtime, so circular
 * imports between overview/render/wire/bind resolve fine).
 */
"use strict";

import { state } from "./quest_graph_state.js";
import {
  restorePersistedGraph,
  beginGraphLoad,
  armGraphPersistenceBaseline,
} from "./quest_graph_persistence.js";
import { renderQuestSidebarList } from "./quest_graph_sidebar.js";
import { renderLoadscreenTipsList } from "./quest_graph_inspector_tips.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { applyQuestsOverviewError, QUESTS_ERROR_FULL_MESSAGE } from "./quest_graph_error_state.js";
export { renderQuestsOverviewError } from "./quest_graph_error_state.js";
import { selectBlueprintNode } from "./quest_graph_bind.js";

export const EMPTY_QUEST_PRESETS = { templates: [], npcs: [], locations: [], items: [] };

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

// =========================================================================
// QUESTS, STORYLINES, DIALOGS & LOADSCREEN TIPS LOGIC
// =========================================================================

let _questsOverviewPromise = null;
export async function loadQuestsAndTipsOverview() {
  if (_questsOverviewPromise) return _questsOverviewPromise;
  _questsOverviewPromise = (async () => {
    try {
      const res = await fetch("/api/quests/overview");
      const overview = await res.json().catch(() => null);
      // Paket AM: an ok:false body used to render as
      // "0 Quests | 0 Dialogs | 0 Tips" with no campaigns --
      // indistinguishable from an unmounted base game.
      if (!res.ok || !overview || overview.ok === false) {
        throw new Error(window.studioBackendError(overview, res.status));
      }
      state.questsOverview = overview;
      state.questsOverviewError = false;
      state.loadscreenTips = overview.loadscreen_tips || [];

      // B-03: badge shows the real counts from the backend, never
      // hardcoded numbers that contradict an empty list.
      const badge = document.getElementById("qGraphBadge");
      if (badge) {
        badge.textContent =
          `${overview.total_tasks ?? 0} Quests | ` +
          `${overview.total_dialogs ?? 0} Dialogs | ` +
          `${state.loadscreenTips.length} Tips`;
      }

      const sel = document.getElementById("qCampaignSelect");
      const campaigns = overview.campaigns || [];
      if (sel) {
        // Paket M: the custom graph (quest:custom) is a real,
        // selectable entry -- with a mounted base it used to be
        // saved but unreachable, because only campaigns were
        // listed and the first one auto-loaded.
        sel.disabled = false;
        sel.innerHTML =
          `<option value="custom" title="Custom graph (your own nodes, no campaign)">Custom graph (no campaign)</option>` +
          campaigns
            .map((c) => `<option value="${escapeHtml(c.file)}">${escapeHtml(c.label)} (${escapeHtml(c.count)})</option>`)
            .join("") +
          (campaigns.length ? "" :
            `<option value="" disabled>No campaigns — base-game configs not mounted (set Anomaly path in Settings)</option>`);
        if (campaigns.length) {
          if (!state.currentGraph || !state.currentGraph.nodes || !state.currentGraph.nodes.length) {
            sel.value = campaigns[0].file;
            await loadCampaignGraph(campaigns[0].file);
          } else if (state._graphIdentity.kind === "quest") {
            sel.value = state._graphIdentity.graph_id;
          }
        } else {
          sel.value = "custom"; sel.title = "Custom graph (your own nodes, no campaign)";
          // Paket L: no campaign to load, but a persisted custom
          // graph (built with + New Node in this mount) must come
          // back after a reload instead of an empty canvas.
          if (!state.currentGraph.nodes || !state.currentGraph.nodes.length) {
            const restored = await restorePersistedGraph(
              "quest", "custom");
            if (!restored) {
              state._graphIdentity = { kind: "quest", graph_id: "custom" };
              armGraphPersistenceBaseline();
            }
          }
          renderQuestSidebarList();
        }
      }
      renderQuestSidebarList();
      renderLoadscreenTipsList();
      scheduleLiveGraphValidation();
    } catch (e) {
      console.error("Failed to load quests overview:", e);
      _questsOverviewPromise = null; // allow a retry on next tab open
      applyQuestsOverviewError();
      const sel = document.getElementById("qCampaignSelect");
      if (sel) { sel.disabled = true; sel.title = QUESTS_ERROR_FULL_MESSAGE; sel.innerHTML = '<option value="">Campaigns unavailable — retry to reload</option>'; sel.options[0]?.setAttribute("aria-label", QUESTS_ERROR_FULL_MESSAGE); }
      renderQuestSidebarList();
    }
  })();
  return _questsOverviewPromise;
}

// Fresh config graph for a campaign, ignoring any persisted entry.
// Callers own flush/identity: loadCampaignGraph (normal open) and
// the Paket M reset (entry already removed, persistence disarmed
// so the old canvas can never re-save over the reset).
export async function loadFreshCampaignGraph(fileName) {
  // Paket AL: ok:false (campaign not found) used to become an
  // empty canvas that was then armed as the persistence
  // baseline -- a reset claimed success and the next edit
  // saved the empty graph over the real one.  Throw before
  // touching history/canvas; callers keep the previous graph.
  const graph = await window.studioFetchJson(
    "/api/quests/campaign/" + encodeURIComponent(fileName));
  if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) {
    throw new Error("Campaign graph response has no nodes/edges");
  }
  window.studioHistory?.clearKinds(["graph"]);
  state.currentLayoutMode = "serpentine";
  state.currentGraph = graph;
  (state.currentGraph.nodes || []).forEach((n) => {
    n.title_en = n.title_en || n.title_text || n.title || n.id;
    n.descr_en = n.descr_en || n.descr_text || n.subtitle || "";
    n.target_functor = n.target_functor || n.target || "";
  });
  window.computeHierarchicalGraphLayout(state.currentGraph.nodes || [], state.currentGraph.edges || [], state.currentLayoutMode, window.snapCoordToGrid);
  renderQuestSidebarList();
  renderBlueprintGraph();
  if (
    state.currentGraph.nodes &&
    state.currentGraph.nodes.length &&
    (!state.selectedQuestNode || !state.currentGraph.nodes.some((n) => n.id === state.selectedQuestNode.id))
  ) {
    await selectBlueprintNode(state.currentGraph.nodes[0]);
  }
  armGraphPersistenceBaseline();
}

export async function loadCampaignGraph(fileName) {
  await window.flushQuestGraphPersistence?.(); // save old graph first
  const prevIdentity = { ...state._graphIdentity };
  beginGraphLoad("quest", fileName);
  const sel = document.getElementById("qCampaignSelect");
  if (sel && [...sel.options].some((o) => o.value === fileName)) {
    sel.value = fileName;
  }
  try {
    // Paket L: a persisted author graph for this campaign in the
    // active project wins over the fresh config graph (kinds,
    // positions, wires, provenance exactly as left).  Corrupt
    // persisted data is reported and left untouched; the fresh
    // graph below only replaces it after a real edit.
    if (await restorePersistedGraph("quest", fileName)) return;
    await loadFreshCampaignGraph(fileName);
  } catch (e) {
    // Paket AL: was console-only -- the old graph stayed on
    // screen under the new campaign's name with persistence
    // disarmed, so edits silently never saved.  Restore the
    // previous identity/baseline and say so.
    console.error("Failed to load campaign graph:", e);
    state._graphIdentity = prevIdentity;
    armGraphPersistenceBaseline();
    if (sel && [...sel.options].some(
        (o) => o.value === prevIdentity.graph_id)) {
      sel.value = prevIdentity.graph_id;
    }
    renderQuestSidebarList();
    renderBlueprintGraph();
    (window.showStudioToast || console.error)(
      `Campaign '${fileName}' could not be loaded ` +
      `(${(e && e.message) || e}) -- previous graph kept, ` +
      "nothing was overwritten.", true);
  }
}

// Paket M: the custom graph as a first-class selection.  Restores
// the persisted quest:custom entry when there is one, otherwise an
// empty canvas the author builds on with + New Node.
export async function loadCustomGraph() {
  await window.flushQuestGraphPersistence?.(); // save old graph first
  beginGraphLoad("quest", "custom");
  const sel = document.getElementById("qCampaignSelect");
  if (sel) sel.value = "custom";
  if (await restorePersistedGraph("quest", "custom")) return;
  window.studioHistory?.clearKinds(["graph"]);
  state.currentLayoutMode = "serpentine";
  state.currentGraph = { nodes: [], edges: [], campaign: "custom" };
  state.selectedQuestNode = null;
  renderQuestSidebarList();
  renderBlueprintGraph();
  armGraphPersistenceBaseline();
}

// Fresh dialog graph, ignoring any persisted entry (reset path).
export async function loadFreshDialogGraph(dialogId) {
  // Paket AL: same ok:false-as-empty-canvas bug as campaigns.
  const graph = await window.studioFetchJson(
    "/api/quests/dialog/" + encodeURIComponent(dialogId));
  if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) {
    throw new Error("Dialog graph response has no nodes/edges");
  }
  window.studioHistory?.clearKinds(["graph"]);
  state.currentLayoutMode = "serpentine";
  state.currentGraph = graph;
  state.currentGraph.is_dialog = true;
  window.computeHierarchicalGraphLayout(state.currentGraph.nodes || [], state.currentGraph.edges || [], state.currentLayoutMode, window.snapCoordToGrid);
  state.selectedQuestNode = (state.currentGraph.nodes && state.currentGraph.nodes[0]) || null;
  renderQuestSidebarList();
  renderBlueprintGraph();
  if (state.currentGraph.nodes && state.currentGraph.nodes[0]) selectBlueprintNode(state.currentGraph.nodes[0]);
  armGraphPersistenceBaseline();
}

function questEmptyStateHtml(title, hint) {
  return `<div style="padding:14px 12px;color:#a3a49b;font-size:12px;line-height:1.55;">
    <div style="font-weight:700;color:#e9e7de;margin-bottom:4px;">${escapeHtml(title)}</div>
    <div>${escapeHtml(hint)}</div>
  </div>`;
}

export { questEmptyStateHtml };

export const NO_BASE_HINT =
  "No base-game configs are mounted. Set the Anomaly installation path in Settings; " +
  "addon-only data (e.g. New Levels) contains levels, but no quest/dialog configs. " +
  "You can still create custom quest nodes with + New Node.";

// ---- Quest presets (Paket M / inspector templates) ----------------------
let cachedQuestPresets = null;
let _questPresetsPromise = null;
export function invalidateQuestPresets() {
  cachedQuestPresets = null;
  _questPresetsPromise = null;
}

export async function ensureQuestPresetsLoaded() {
  if (cachedQuestPresets) return cachedQuestPresets;
  if (!_questPresetsPromise) {
    _questPresetsPromise = fetch("/api/quests/campaign_templates")
      .then(async (r) => {
        const d = await r.json().catch(() => null);
        if (!r.ok || !d || d.ok === false) {
          throw new Error(window.studioBackendError(d, r.status));
        }
        if (d.custom_templates_warning) {
          (window.showStudioToast || console.error)(
            String(d.custom_templates_warning), true);
        }
        cachedQuestPresets = {
          templates: Array.isArray(d.templates) ? d.templates : [],
          npcs: Array.isArray(d.npcs) ? d.npcs : [],
          locations: Array.isArray(d.locations) ? d.locations : [],
          items: Array.isArray(d.items) ? d.items : [],
        };
        return cachedQuestPresets;
      })
      .catch((err) => {
        // Fehler nicht cachen: naechster Aufruf darf es erneut versuchen.
        // Paket AM: was silent -- the inspector showed empty
        // template/NPC/item dropdowns as if none existed.
        _questPresetsPromise = null;
        (window.showStudioToast || console.error)(
          "Quest presets could not be loaded (" +
          String((err && err.message) || err) +
          ") -- template/NPC/location/item lists are empty for now; reopen the node to retry.",
          true);
        return EMPTY_QUEST_PRESETS;
      });
  }
  return _questPresetsPromise;
}
