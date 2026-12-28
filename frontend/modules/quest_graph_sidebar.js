/** frontend/modules/quest_graph_sidebar.js (M2.3)
 * Quest / dialog / tips sidebar list rendering + "show more" caps.
 * DOM only at call time; loads headless under Node. Imports shared
 * state from quest_graph_state.js and delegates node selection /
 * tip inspection / graph load to sibling modules via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { selectBlueprintNode } from "./quest_graph_bind.js";
import { inspectLoadscreenTip } from "./quest_graph_inspector_tips.js";
import {
  beginGraphLoad,
  restorePersistedGraph,
  armGraphPersistenceBaseline,
} from "./quest_graph_persistence.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import {
  questEmptyStateHtml,
  NO_BASE_HINT, renderQuestsOverviewError,
  loadFreshDialogGraph,
} from "./quest_graph_overview.js";

function _groupHeads(items, keyFn) {
  const counts = {};
  items.forEach((it) => { const k = keyFn(it); counts[k] = (counts[k] || 0) + 1; });
  return counts;
}

function _headHtml(label, count) {
  return `<div class="spawn-group-head" style="cursor:default"><span class="spawn-group-caret">▾</span><span class="spawn-group-label">${_escapeHtml(label)}</span><span class="spawn-group-count">${count}</span></div>`;
}

function _showMoreHtml(kind, shown, total) {
  return total > shown
    ? `<button type="button" class="spawn-show-more" data-show-more="${kind}">Show more (${shown} of ${total})</button>` : "";
}

function _bindShowMore(listEl) {
  listEl.querySelectorAll("[data-show-more]").forEach((b) => {
    b.addEventListener("click", () => {
      const k = b.dataset.showMore;
      if (k === "particle") { window.studioParticlesPanel?.showMore(); }
      else { state._listNavState[k + "Shown"] += 100; renderQuestSidebarList(); }
    });
  });
}

function _escapeHtml(value) {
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

export function renderQuestSidebarList() {
  const listEl = document.getElementById("qItemList");
  const q = (document.getElementById("qSearchInput")?.value || "").toLowerCase();
  if (!listEl) return;
  if (state.questsOverviewError) return renderQuestsOverviewError(listEl);
  if (state.activeSubTab === "story") {
    const nodes = (state.currentGraph.nodes || []).filter(
      (n) =>
        !q ||
        n.id.toLowerCase().includes(q) ||
        (n.title_en || "").toLowerCase().includes(q) ||
        (n.descr_en || "").toLowerCase().includes(q)
    );
    if (!nodes.length) {
      listEl.innerHTML = q
        ? questEmptyStateHtml("No quests match your search.", "Clear the search to see all quests of this campaign.")
        : (state._graphIdentity.kind === "quest" && state._graphIdentity.graph_id === "custom"
          ? questEmptyStateHtml("Custom graph is empty.",
            "Build your own quest graph with + New Node / + Condition / + Action. " +
            "It is saved per project and selectable above as 'Custom graph', " +
            "with or without a mounted base installation.")
          : questEmptyStateHtml("No campaign loaded.", NO_BASE_HINT));
      return;
    }
    const _kindOf = (n) => n.node_kind === "condition" ? "Conditions"
      : n.node_kind === "action" ? "Actions" : "Tasks";
    const _sortedNodes = [...nodes].sort((a, b) =>
      _kindOf(a).localeCompare(_kindOf(b)) || (a.title_en || a.id).localeCompare(b.title_en || b.id));
    const _counts = _groupHeads(_sortedNodes, _kindOf);
    let _lastKind = "";
    listEl.innerHTML = _sortedNodes.slice(0, state._listNavState.questShown)
      .map((n) => {
        const kind = _kindOf(n);
        const head = kind !== _lastKind ? _headHtml(kind, _counts[kind]) : "";
        _lastKind = kind;
        return head + `
      <div class="list-item" data-nid="${_escapeHtml(n.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
        <div style="font-weight:700;font-size:12px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_escapeHtml(n.title_en || n.id)}</div>
        <div style="font-size:11px;color:${n.node_kind === "condition" ? "#a9b287" : n.node_kind === "action" ? "#a9b287" : "#8ab8b8"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">[${_escapeHtml(n.id)}] · ${_escapeHtml(n.node_kind === "condition" || n.node_kind === "action" ? n.node_kind : (n.giver || "task"))}</div>
        <div style="font-size:11px;color:#a3a49b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_escapeHtml(n.descr_en || "")}</div>
      </div>`;
      })
      .join("") + _showMoreHtml("quest", Math.min(state._listNavState.questShown, _sortedNodes.length), _sortedNodes.length);
    _bindShowMore(listEl);
    listEl.querySelectorAll(".list-item").forEach((el) => {
      el.addEventListener("click", () => {
        const node = (state.currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
        if (node) selectBlueprintNode(node);
      });
    });
  } else if (state.activeSubTab === "dialogs") {
    const dlgs = (state.questsOverview?.dialogs || []).filter(
      (d) => !q || d.id.toLowerCase().includes(q) || (d.preview || d.sample_en || "").toLowerCase().includes(q)
    );
    if (!dlgs.length) {
      listEl.innerHTML = q
        ? questEmptyStateHtml("No dialogs match your search.", "Clear the search to see all dialogs.")
        : questEmptyStateHtml("No dialogs found.", NO_BASE_HINT);
      return;
    }
    const totalDlgs = state.questsOverview?.total_dialogs ?? dlgs.length;
    const _prefixOf = (d) => (d.id.split("_")[0] || "dialog") + "_…";
    const _sortedDlgs = [...dlgs].sort((a, b) =>
      _prefixOf(a).localeCompare(_prefixOf(b)) || a.id.localeCompare(b.id));
    const _dCounts = _groupHeads(_sortedDlgs, _prefixOf);
    let _lastPrefix = "";
    listEl.innerHTML = _sortedDlgs.slice(0, state._listNavState.dialogShown)
      .map((d) => {
        const prefix = _prefixOf(d);
        const head = prefix !== _lastPrefix ? _headHtml(prefix, _dCounts[prefix]) : "";
        _lastPrefix = prefix;
        return head + `
      <div class="list-item" data-did="${_escapeHtml(d.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
        <div style="font-weight:700;font-size:12px;color:#a9b287;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_escapeHtml(d.id)} <span style="color:#a3a49b;font-weight:400;">(${d.phrase_count} phrases)</span></div>
        <div style="font-size:11px;color:#a3a49b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_escapeHtml(d.preview || d.sample_en || d.file)}</div>
      </div>`;
      })
      .join("") + _showMoreHtml("dialog", Math.min(state._listNavState.dialogShown, _sortedDlgs.length), _sortedDlgs.length) +
      (!q && totalDlgs > dlgs.length
        ? questEmptyStateHtml(
            `Showing first ${dlgs.length} of ${totalDlgs} dialogs.`,
            "Use the search above to find a specific dialog ID."
          )
        : "");
    _bindShowMore(listEl);
    listEl.querySelectorAll(".list-item").forEach((el) => {
      el.addEventListener("click", async () => {
        await window.flushQuestGraphPersistence?.();
        const prevIdentity = { ...state._graphIdentity };
        beginGraphLoad("dialog", el.dataset.did);
        try {
          if (await restorePersistedGraph("dialog", el.dataset.did)) return;
          await loadFreshDialogGraph(el.dataset.did);
        } catch (e) {
          console.error("Failed to load dialog graph:", e);
          state._graphIdentity = prevIdentity;
          armGraphPersistenceBaseline();
          renderQuestSidebarList();
          renderBlueprintGraph();
          (window.showStudioToast || console.error)(
            `Dialog '${el.dataset.did}' could not be loaded ` +
            `(${(e && e.message) || e}) -- previous graph kept, ` +
            "nothing was overwritten.", true);
        }
      });
    });
  } else if (state.activeSubTab === "tips") {
    const tips = state.loadscreenTips.filter(
      (t) =>
        !q ||
        t.id.toLowerCase().includes(q) ||
        (t.eng || "").toLowerCase().includes(q) ||
        (t.rus || "").toLowerCase().includes(q)
    );
    if (!tips.length) {
      listEl.innerHTML = q
        ? questEmptyStateHtml("No tips match your search.", "Clear the search to see all loadscreen tips.")
        : questEmptyStateHtml("No loadscreen tips found.", NO_BASE_HINT);
      return;
    }
    listEl.innerHTML = tips.slice(0, state._listNavState.tipShown)
      .map(
        (t) => `
      <div class="list-item" data-tid="${_escapeHtml(t.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
        <div style="font-weight:700;font-size:12px;color:#a9b287;">${_escapeHtml(t.id)}</div>
        <div style="font-size:11px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_escapeHtml(t.eng)}</div>
      </div>`
      )
      .join("");
    listEl.querySelectorAll(".list-item").forEach((el) => {
      el.addEventListener("click", () => {
        const tip = state.loadscreenTips.find((x) => x.id === el.dataset.tid);
        if (tip) inspectLoadscreenTip(tip);
      });
    });
  }
}
