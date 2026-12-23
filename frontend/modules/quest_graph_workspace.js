/** frontend/modules/quest_graph_workspace.js (M2.3 slice 26)
 * Quest/dialog blueprint canvas, persistence, sidebar lists and tab wiring.
 */
"use strict";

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
  let questsOverview = null;
  let currentGraph = { nodes: [], edges: [], campaign: "" };
  // Paket L: whole-graph persistence.  Identity = which persisted
  // graph the canvas currently shows (quest:<campaign file|custom>
  // or dialog:<dialog id>) in the active project.  Persistence is
  // armed only after a load/restore baseline is set, so opening a
  // campaign/dialog never overwrites its saved graph with the fresh
  // one; every later edit (render, drag end, undo/redo restore)
  // re-saves debounced, signature-guarded.
  let _graphIdentity = { kind: "quest", graph_id: "custom" };
  let _graphPersistReady = false;
  let _graphPersistDisabled = false; // QA harness: never persist
  let _graphPersistSignature = "";
  let _graphPersistTimer = null;
  let _graphPersistChain = Promise.resolve();
  let _graphPersistErrorSignature = "";
  let selectedQuestNode = null;
  let loadscreenTips = [];
  let selectedTip = null;

  // =========================================================================
  // QUESTS, STORYLINES, DIALOGS & LOADSCREEN TIPS LOGIC
  // =========================================================================
  let activeSubTab = "story"; // "story" | "dialogs" | "tips"

  window.loadQuestsAndTipsOverview = loadQuestsAndTipsOverview;
  let _questsOverviewPromise = null;
  async function loadQuestsAndTipsOverview() {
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
        questsOverview = overview;
        loadscreenTips = questsOverview.loadscreen_tips || [];

        // B-03: badge shows the real counts from the backend, never
        // hardcoded numbers that contradict an empty list.
        const badge = document.getElementById("qGraphBadge");
        if (badge) {
          badge.textContent =
            `${questsOverview.total_tasks ?? 0} Quests | ` +
            `${questsOverview.total_dialogs ?? 0} Dialogs | ` +
            `${loadscreenTips.length} Tips`;
        }

        const sel = document.getElementById("qCampaignSelect");
        const campaigns = questsOverview.campaigns || [];
        if (sel) {
          // Paket M: the custom graph (quest:custom) is a real,
          // selectable entry -- with a mounted base it used to be
          // saved but unreachable, because only campaigns were
          // listed and the first one auto-loaded.
          sel.disabled = false;
          sel.innerHTML =
            `<option value="custom">Custom graph (your own nodes, no campaign)</option>` +
            campaigns
              .map((c) => `<option value="${escapeHtml(c.file)}">${escapeHtml(c.label)} (${escapeHtml(c.count)})</option>`)
              .join("") +
            (campaigns.length ? "" :
              `<option value="" disabled>No campaigns — base-game configs not mounted (set Anomaly path in Settings)</option>`);
          if (campaigns.length) {
            if (!currentGraph || !currentGraph.nodes || !currentGraph.nodes.length) {
              sel.value = campaigns[0].file;
              await loadCampaignGraph(campaigns[0].file);
            } else if (_graphIdentity.kind === "quest") {
              sel.value = _graphIdentity.graph_id;
            }
          } else {
            sel.value = "custom";
            // Paket L: no campaign to load, but a persisted custom
            // graph (built with + New Node in this mount) must come
            // back after a reload instead of an empty canvas.
            if (!currentGraph.nodes || !currentGraph.nodes.length) {
              const restored = await restorePersistedGraph(
                "quest", "custom");
              if (!restored) {
                _graphIdentity = { kind: "quest", graph_id: "custom" };
                armGraphPersistenceBaseline();
              }
            }
            renderQuestSidebarList();
          }
        }
        renderLoadscreenTipsList();
        scheduleLiveGraphValidation();
      } catch (e) {
        console.error("Failed to load quests overview:", e);
        _questsOverviewPromise = null; // allow a retry on next tab open
        const badge = document.getElementById("qGraphBadge");
        if (badge) badge.textContent = "Quest data unavailable (backend error)";
        const sel = document.getElementById("qCampaignSelect");
        if (sel) {
          sel.disabled = true;
          sel.innerHTML = `<option value="">Campaigns unavailable — backend error, reopen tab to retry</option>`;
        }
        renderQuestSidebarList();
      }
    })();
    return _questsOverviewPromise;
  }

  // Fresh config graph for a campaign, ignoring any persisted entry.
  // Callers own flush/identity: loadCampaignGraph (normal open) and
  // the Paket M reset (entry already removed, persistence disarmed
  // so the old canvas can never re-save over the reset).
  async function loadFreshCampaignGraph(fileName) {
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
    currentLayoutMode = "serpentine";
    currentGraph = graph;
    (currentGraph.nodes || []).forEach((n) => {
      n.title_en = n.title_en || n.title_text || n.title || n.id;
      n.descr_en = n.descr_en || n.descr_text || n.subtitle || "";
      n.target_functor = n.target_functor || n.target || "";
    });
    window.computeHierarchicalGraphLayout(currentGraph.nodes || [], currentGraph.edges || [], currentLayoutMode, snapCoordToGrid);
    renderQuestSidebarList();
    renderBlueprintGraph();
    if (
      currentGraph.nodes &&
      currentGraph.nodes.length &&
      (!selectedQuestNode || !currentGraph.nodes.some((n) => n.id === selectedQuestNode.id))
    ) {
      await selectBlueprintNode(currentGraph.nodes[0]);
    }
    armGraphPersistenceBaseline();
  }

  async function loadCampaignGraph(fileName) {
    await window.flushQuestGraphPersistence?.(); // save old graph first
    const prevIdentity = { ..._graphIdentity };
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
      _graphIdentity = prevIdentity;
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
  async function loadCustomGraph() {
    await window.flushQuestGraphPersistence?.(); // save old graph first
    beginGraphLoad("quest", "custom");
    const sel = document.getElementById("qCampaignSelect");
    if (sel) sel.value = "custom";
    if (await restorePersistedGraph("quest", "custom")) return;
    window.studioHistory?.clearKinds(["graph"]);
    currentLayoutMode = "serpentine";
    currentGraph = { nodes: [], edges: [], campaign: "custom" };
    selectedQuestNode = null;
    renderQuestSidebarList();
    renderBlueprintGraph();
    armGraphPersistenceBaseline();
  }
  window.loadCustomQuestGraph = loadCustomGraph;

  // Fresh dialog graph, ignoring any persisted entry (reset path).
  async function loadFreshDialogGraph(dialogId) {
    // Paket AL: same ok:false-as-empty-canvas bug as campaigns.
    const graph = await window.studioFetchJson(
      "/api/quests/dialog/" + encodeURIComponent(dialogId));
    if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) {
      throw new Error("Dialog graph response has no nodes/edges");
    }
    window.studioHistory?.clearKinds(["graph"]);
    currentLayoutMode = "serpentine";
    currentGraph = graph;
    currentGraph.is_dialog = true;
    window.computeHierarchicalGraphLayout(currentGraph.nodes || [], currentGraph.edges || [], currentLayoutMode, snapCoordToGrid);
    selectedQuestNode = (currentGraph.nodes && currentGraph.nodes[0]) || null;
    renderQuestSidebarList();
    renderBlueprintGraph();
    if (currentGraph.nodes && currentGraph.nodes[0]) selectBlueprintNode(currentGraph.nodes[0]);
    armGraphPersistenceBaseline();
  }

  // B-03: honest empty states. Without a mounted base installation
  // there are no tm_*.ltx campaigns / dialogs*.xml, so the lists are
  // legitimately empty -- say so instead of showing a blank panel.
  function questEmptyStateHtml(title, hint) {
    return `<div style="padding:14px 12px;color:#a3a49b;font-size:12px;line-height:1.55;">
      <div style="font-weight:700;color:#e9e7de;margin-bottom:4px;">${escapeHtml(title)}</div>
      <div>${escapeHtml(hint)}</div>
    </div>`;
  }
  const NO_BASE_HINT =
    "No base-game configs are mounted. Set the Anomaly installation path in Settings; " +
    "addon-only data (e.g. New Levels) contains levels, but no quest/dialog configs. " +
    "You can still create custom quest nodes with + New Node.";

  const _listNavState = { questShown: 100, dialogShown: 100, tipShown: 100 };
  function _groupHeads(items, keyFn) {
    const counts = {};
    items.forEach((it) => { const k = keyFn(it); counts[k] = (counts[k] || 0) + 1; });
    return counts;
  }
  function _headHtml(label, count) {
    return `<div class="spawn-group-head" style="cursor:default"><span class="spawn-group-caret">▾</span><span class="spawn-group-label">${escapeHtml(label)}</span><span class="spawn-group-count">${count}</span></div>`;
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
        else { _listNavState[k + "Shown"] += 100; renderQuestSidebarList(); }
      });
    });
  }

  function renderQuestSidebarList() {
    const listEl = document.getElementById("qItemList");
    const q = (document.getElementById("qSearchInput")?.value || "").toLowerCase();
    if (!listEl) return;

    if (activeSubTab === "story") {
      const nodes = (currentGraph.nodes || []).filter(
        (n) =>
          !q ||
          n.id.toLowerCase().includes(q) ||
          (n.title_en || "").toLowerCase().includes(q) ||
          (n.descr_en || "").toLowerCase().includes(q)
      );
      if (!nodes.length) {
        listEl.innerHTML = q
          ? questEmptyStateHtml("No quests match your search.", "Clear the search to see all quests of this campaign.")
          : (_graphIdentity.kind === "quest" && _graphIdentity.graph_id === "custom"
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
      listEl.innerHTML = _sortedNodes.slice(0, _listNavState.questShown)
        .map((n) => {
          const kind = _kindOf(n);
          const head = kind !== _lastKind ? _headHtml(kind, _counts[kind]) : "";
          _lastKind = kind;
          return head + `
        <div class="list-item" data-nid="${escapeHtml(n.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
          <div style="font-weight:700;font-size:12px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(n.title_en || n.id)}</div>
          <div style="font-size:11px;color:${n.node_kind === "condition" ? "#a9b287" : n.node_kind === "action" ? "#a9b287" : "#8ab8b8"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">[${escapeHtml(n.id)}] · ${escapeHtml(n.node_kind === "condition" || n.node_kind === "action" ? n.node_kind : (n.giver || "task"))}</div>
          <div style="font-size:11px;color:#a3a49b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(n.descr_en || "")}</div>
        </div>`;
        })
        .join("") + _showMoreHtml("quest", Math.min(_listNavState.questShown, _sortedNodes.length), _sortedNodes.length);
      _bindShowMore(listEl);
      listEl.querySelectorAll(".list-item").forEach((el) => {
        el.addEventListener("click", () => {
          const node = (currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
          if (node) selectBlueprintNode(node);
        });
      });
    } else if (activeSubTab === "dialogs") {
      const dlgs = (questsOverview?.dialogs || []).filter(
        (d) => !q || d.id.toLowerCase().includes(q) || (d.preview || d.sample_en || "").toLowerCase().includes(q)
      );
      if (!dlgs.length) {
        listEl.innerHTML = q
          ? questEmptyStateHtml("No dialogs match your search.", "Clear the search to see all dialogs.")
          : questEmptyStateHtml("No dialogs found.", NO_BASE_HINT);
        return;
      }
      const totalDlgs = questsOverview?.total_dialogs ?? dlgs.length;
      const _prefixOf = (d) => (d.id.split("_")[0] || "dialog") + "_…";
      const _sortedDlgs = [...dlgs].sort((a, b) =>
        _prefixOf(a).localeCompare(_prefixOf(b)) || a.id.localeCompare(b.id));
      const _dCounts = _groupHeads(_sortedDlgs, _prefixOf);
      let _lastPrefix = "";
      listEl.innerHTML = _sortedDlgs.slice(0, _listNavState.dialogShown)
        .map((d) => {
          const prefix = _prefixOf(d);
          const head = prefix !== _lastPrefix ? _headHtml(prefix, _dCounts[prefix]) : "";
          _lastPrefix = prefix;
          return head + `
        <div class="list-item" data-did="${escapeHtml(d.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
          <div style="font-weight:700;font-size:12px;color:#a9b287;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(d.id)} <span style="color:#a3a49b;font-weight:400;">(${d.phrase_count} phrases)</span></div>
          <div style="font-size:11px;color:#a3a49b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(d.preview || d.sample_en || d.file)}</div>
        </div>`;
        })
        .join("") + _showMoreHtml("dialog", Math.min(_listNavState.dialogShown, _sortedDlgs.length), _sortedDlgs.length) +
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
          const prevIdentity = { ..._graphIdentity };
          beginGraphLoad("dialog", el.dataset.did);
          try {
            if (await restorePersistedGraph("dialog", el.dataset.did)) return;
            await loadFreshDialogGraph(el.dataset.did);
          } catch (e) {
            // Paket AL: was an unhandled rejection with the old
            // graph shown under the dialog identity, disarmed.
            console.error("Failed to load dialog graph:", e);
            _graphIdentity = prevIdentity;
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
    } else if (activeSubTab === "tips") {
      const tips = loadscreenTips.filter(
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
      listEl.innerHTML = tips.slice(0, _listNavState.tipShown)
        .map(
          (t) => `
        <div class="list-item" data-tid="${escapeHtml(t.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
          <div style="font-weight:700;font-size:12px;color:#a9b287;">${escapeHtml(t.id)}</div>
          <div style="font-size:11px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(t.eng)}</div>
        </div>`
        )
        .join("");
      listEl.querySelectorAll(".list-item").forEach((el) => {
        el.addEventListener("click", () => {
          const tip = loadscreenTips.find((x) => x.id === el.dataset.tid);
          if (tip) inspectLoadscreenTip(tip);
        });
      });
    }
  }


  let currentLayoutMode = "serpentine"; // "serpentine" (screen-fit S-curve) | "tree" (full L->R tree)

  function snapCoordToGrid(val) {
    // Thin live adapter: the grid math lives once in frontend/modules/graph_layout.js
    // (window.snapWithToggle); this only reads the graph-grid checkbox per call.
    return window.snapWithToggle(
      document.getElementById("chkSnapGraphGrid")?.checked !== false, val);
  }

  // Graph edits record into the ONE studio history (kind "graph"), in
  // order with spawn/placed/visual edits. No parallel graph stacks.
  function syncGraphUndoButtons() {
    window.syncStudioHistoryButtons?.();
  }

  function snapshotCurrentGraph() {
    return {
      layoutMode: currentLayoutMode,
      nodes: (currentGraph.nodes || []).map((n) => ({ ...n })),
      edges: (currentGraph.edges || []).map((e) => ({ ...e })),
      selectedId: selectedQuestNode ? selectedQuestNode.id : null,
    };
  }

  function restoreGraphSnapshot(snap) {
    currentLayoutMode = snap.layoutMode || currentLayoutMode;
    currentGraph.nodes = snap.nodes || [];
    currentGraph.edges = snap.edges || [];
    selectedQuestNode = (currentGraph.nodes || []).find((x) => x.id === snap.selectedId) || currentGraph.nodes[0] || null;
    renderBlueprintGraph();
    if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
    // Paket L: undo/redo is a graph edit like any other -- the
    // restored state is what a reload must show.
    scheduleGraphPersistence();
  }

  function pushGraphUndoState(actionLabel = "Graph edit") {
    if (!window.studioHistory || !currentGraph) return;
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



  // ---- Paket L: whole-graph persistence ---------------------------
  function graphPersistPayload() {
    return {
      kind: _graphIdentity.kind,
      graph_id: _graphIdentity.graph_id,
      label: currentGraph.label || "",
      layout_mode: currentLayoutMode,
      selected_id: selectedQuestNode ? selectedQuestNode.id : null,
      nodes: (currentGraph.nodes || []).map((n) => {
        const copy = { ...n };
        delete copy.pins; // derived on load, would go stale
        return copy;
      }),
      edges: (currentGraph.edges || []).map((e) => ({ ...e })),
    };
  }

  function graphPersistSignature() {
    return JSON.stringify(graphPersistPayload());
  }

  function beginGraphLoad(kind, graphId) {
    _graphIdentity = { kind, graph_id: graphId };
    _graphPersistReady = false;
    clearTimeout(_graphPersistTimer);
  }

  function armGraphPersistenceBaseline() {
    // The just-loaded/restored graph is the baseline: rendering it
    // must not re-save (and never overwrite a corrupt entry or the
    // fresh config graph) until the author actually edits.
    _graphPersistSignature = graphPersistSignature();
    _graphPersistReady = !_graphPersistDisabled;
  }

  function scheduleGraphPersistence() {
    if (!_graphPersistReady || _graphPersistDisabled) return;
    if (graphPersistSignature() === _graphPersistSignature) return;
    clearTimeout(_graphPersistTimer);
    _graphPersistTimer = setTimeout(() => {
      persistGraphNow().catch(() => {});
    }, 500);
  }
  window.scheduleQuestGraphPersistence = scheduleGraphPersistence;

  function persistGraphNow() {
    // Serialize saves: a slow earlier save must never land after a
    // newer one and resurrect an older graph.
    _graphPersistChain = _graphPersistChain.then(async () => {
      if (!_graphPersistReady || _graphPersistDisabled) return null;
      const payload = graphPersistPayload();
      const signature = JSON.stringify(payload);
      if (signature === _graphPersistSignature) return null;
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
        if (_graphPersistErrorSignature !== signature) {
          _graphPersistErrorSignature = signature;
          (window.showStudioToast || console.error)(msg, true);
        }
        return { ok: false, error: String((e && e.message) || e) };
      }
      const out = await res.json().catch(() => ({}));
      if (!res.ok || out.ok === false) {
        const msg = `Graph not saved (${payload.kind}:${payload.graph_id}): ` +
          (out.error || `HTTP ${res.status}`);
        console.error(msg, out);
        if (_graphPersistErrorSignature !== signature) {
          _graphPersistErrorSignature = signature;
          (window.showStudioToast || console.error)(msg, true);
        }
        return out;
      }
      _graphPersistSignature = signature;
      (out.warnings || []).forEach((w) =>
        (window.showStudioToast || console.log)(w, true));
      return out;
    });
    return _graphPersistChain;
  }

  // Last edit inside the debounce window still leaves on tab close.
  window.addEventListener("beforeunload", () => {
    if (!_graphPersistReady || _graphPersistDisabled) return;
    const payload = graphPersistPayload();
    if (JSON.stringify(payload) === _graphPersistSignature) return;
    try {
      navigator.sendBeacon(
        "/api/quests/graph",
        new Blob([JSON.stringify(payload)],
                 { type: "application/json" }));
    } catch (e) { /* debounced save already covers the normal path */ }
  });

  // Immediate save for project switch / QA / tests.
  window.flushQuestGraphPersistence = async function () {
    clearTimeout(_graphPersistTimer);
    return persistGraphNow();
  };
  window.getQuestGraphPersistenceState = function () {
    return {
      identity: { ..._graphIdentity },
      ready: _graphPersistReady,
      disabled: _graphPersistDisabled,
      dirty: graphPersistSignature() !== _graphPersistSignature,
      node_count: (currentGraph.nodes || []).length,
      edge_count: (currentGraph.edges || []).length,
    };
  };

  // Project switch: the canvas graph belongs to the old project.
  // Callers flush first; then drop it so no edit can persist the
  // old project's graph into the new one.  Next quest-tab open
  // reloads overview + the new project's persisted graph.
  window.resetQuestGraphForProjectSwitch = function () {
    clearTimeout(_graphPersistTimer);
    _graphPersistReady = false;
    _graphIdentity = { kind: "quest", graph_id: "custom" };
    _graphPersistSignature = "";
    currentGraph = { nodes: [], edges: [], campaign: "" };
    selectedQuestNode = null;
    questsOverview = null;
    _questsOverviewPromise = null;
    window.studioHistory?.clearKinds(["graph"]);
    renderBlueprintGraph();
    renderQuestSidebarList();
  };

  async function restorePersistedGraph(kind, graphId) {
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
    currentLayoutMode = entry.layout_mode || "serpentine";
    currentGraph = {
      nodes: entry.nodes || [],
      edges: entry.edges || [],
      label: entry.label || "",
      file: kind === "quest" ? graphId : undefined,
      campaign: kind === "quest" ? graphId : "",
      is_dialog: kind === "dialog",
      persisted_graph: true,
      persisted_updated_at: entry.updated_at || "",
    };
    (currentGraph.nodes || []).forEach((n) => {
      n.title_en = n.title_en || n.title_text || n.title || n.id;
      n.descr_en = n.descr_en || n.descr_text || n.subtitle || "";
      n.target_functor = n.target_functor || n.target || "";
    });
    // Positions are persisted; only nodes without one get layout.
    if ((currentGraph.nodes || []).some(
        (n) => typeof n.x !== "number" || typeof n.y !== "number")) {
      window.computeHierarchicalGraphLayout(
        currentGraph.nodes || [], currentGraph.edges || [],
        currentLayoutMode, snapCoordToGrid);
    }
    selectedQuestNode =
      (currentGraph.nodes || []).find((x) => x.id === entry.selected_id) ||
      (currentGraph.nodes && currentGraph.nodes[0]) || null;
    renderQuestSidebarList();
    renderBlueprintGraph();
    if (selectedQuestNode) await selectBlueprintNode(selectedQuestNode);
    armGraphPersistenceBaseline();
    const kinds = (out.summary && out.summary.node_kinds) || {};
    (window.showStudioToast || console.log)(
      `Restored saved ${kind} graph '${graphId}' from project ` +
      `'${out.project}': ${(currentGraph.nodes || []).length} nodes ` +
      `(${kinds.quest || 0} quest, ${kinds.condition || 0} condition, ` +
      `${kinds.action || 0} action), ` +
      `${(currentGraph.edges || []).length} wires` +
      (entry.updated_at ? ` (saved ${entry.updated_at})` : ""), false);
    return true;
  }

  // ---- Paket M: reset a persisted graph to the fresh config state --
  // The saved graph always wins on load (Paket L), so without this
  // there was no way back to the config state short of hand-editing
  // state_latest.json.  Flow: flush pending edits (they become part
  // of what is reset, and of the backup), ask the backend what is
  // actually saved (found / corrupt / none) and show exactly that in
  // the confirmation, then remove only this identity's entry
  // (confirm:true, .bak backup + backend undo) and load fresh with
  // persistence disarmed, so the old canvas cannot re-save itself.
  // Ctrl+Z afterwards restores the pre-reset canvas and re-persists
  // it -- reset is undoable, not destructive.  Individually saved
  // quest/dialog edits (overrides store) are NOT touched and the
  // confirmation says so.
  let _graphResetPending = null; // {kind, graph_id} while modal open

  function graphResetLabel(kind, graphId) {
    if (kind === "dialog") return `dialog '${graphId}'`;
    if (graphId === "custom") return "custom graph";
    return `campaign '${graphId}'`;
  }

  async function openGraphResetConfirm() {
    if (_graphPersistDisabled) {
      (window.showStudioToast || console.error)(
        "Graph reset is disabled in QA mode (nothing is persisted).", true);
      return;
    }
    await window.flushQuestGraphPersistence?.();
    const { kind, graph_id: graphId } = _graphIdentity;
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
  window.openGraphResetConfirm = openGraphResetConfirm;

  function closeGraphResetConfirm() {
    _graphResetPending = null;
    const modal = document.getElementById("qGraphResetModal");
    if (modal) modal.style.display = "none";
  }

  async function confirmGraphReset() {
    const pending = _graphResetPending;
    closeGraphResetConfirm();
    if (!pending) return null;
    const { kind, graph_id: graphId } = pending;
    // Disarm persistence before the entry disappears: a debounced
    // save of the old canvas must never resurrect it after reset.
    clearTimeout(_graphPersistTimer);
    _graphPersistReady = false;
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
        currentLayoutMode = "serpentine";
        currentGraph = { nodes: [], edges: [], campaign: "custom" };
        selectedQuestNode = null;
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
  window.confirmGraphReset = confirmGraphReset;

  // Rename keeps wires + provenance pointing at the node (Paket L:
  // a dangling wire would make the whole graph unpersistable).
  // Returns false (and toasts) on a duplicate/empty id.
  function renameGraphNode(node, newId) {
    newId = String(newId || "").trim();
    if (!newId || newId === node.id) return true;
    if ((currentGraph.nodes || []).some(
        (x) => x !== node && x.id === newId)) {
      (window.showStudioToast || console.error)(
        `Node id '${newId}' already exists in this graph; rename refused`,
        true);
      return false;
    }
    const oldId = node.id;
    (currentGraph.edges || []).forEach((e) => {
      if (e.from === oldId) e.from = newId;
      if (e.to === oldId) e.to = newId;
    });
    (currentGraph.nodes || []).forEach((x) => {
      (x.compiled_into || []).forEach((rec) => {
        if (rec.node_id === oldId) rec.node_id = newId;
      });
    });
    node.id = newId;
    return true;
  }

  // Paket G: live validation. The backend validator used to run only
  // from the debug console/selftest, so softlocks/orphans/broken
  // condlists were invisible while wiring. Now every graph change
  // re-validates (debounced, signature-guarded against render loops),
  // issues mark their node card, and the panel lists them click-to-
  // select plus the simulation play order. Placed objects + current
  // level spawns go along as the reference registry so a quest node
  // bound to a deleted object errors immediately; functor refs to
  // base-game NPCs stay unresolved-but-not-errors (partial registry).
  let lastGraphValidation = null;
  let _validationTimer = null;
  let _validationSignature = "";
  let _validationPanelOpen = false;
  // Paket I: simulation playthrough assumption toggle. External
  // info-portions (no producer in graph) block strictly by default;
  // assuming them granted is an explicit, labelled assumption.
  let _simAssumeExternal = false;

  function graphValidationSignature() {
    const nodes = (currentGraph && currentGraph.nodes) || [];
    const edges = (currentGraph && currentGraph.edges) || [];
    return JSON.stringify([
      nodes.map((n) => [n.id, n.node_kind || "", n.condition_expr || "",
        n.action_expr || "", n.target_functor || n.target || "",
        n.cond_0 || n.cond || "", n.on_init || "", n.on_complete || "",
        n.bound_object_id || "", n.target_smart || "", n.giver_id || "",
        n.item_section || ""]),
      edges.map((e) => [e.from, e.to, e.pin_type || "", e.from_pin || "", e.to_pin || ""]),
      (window.placedStudioObjects || []).map((o) => o.id),
      _simAssumeExternal,
    ]);
  }

  function scheduleLiveGraphValidation() {
    if (!document.getElementById("qValidationBadge")) return;
    if (graphValidationSignature() === _validationSignature) return;
    clearTimeout(_validationTimer);
    _validationTimer = setTimeout(() => {
      window.validateCurrentStudioGraph().catch(() => {});
    }, 500);
  }
  window.scheduleLiveGraphValidation = scheduleLiveGraphValidation;

  function renderGraphValidation(result) {
    lastGraphValidation = result;
    const badge = document.getElementById("qValidationBadge");
    const panel = document.getElementById("qValidationPanel");
    if (!badge || !panel || !result) return;
    const errs = result.error_count || 0;
    const warns = result.warn_count || 0;
    const infos = result.info_count || 0;
    const simBlocked = ((result.simulation || {}).blocked || []).length;
    badge.textContent = (errs
      ? `Validation: ${errs} error(s), ${warns} warning(s)`
      : warns
        ? `Validation: OK, ${warns} warning(s)`
        : "Validation: OK") +
      (simBlocked ? ` · Sim: ${simBlocked} blocked` : "");
    badge.style.color = errs ? "#d29a86" : warns ? "#d6a055" : "#a9b287";
    badge.style.borderColor = errs ? "#5b332a" : warns ? "#c58a3a" : "#51583b";
    const issues = (result.issues || []).filter((i) => i.severity !== "INFO");
    const sim = result.simulation || {};
    // Paket I: step-by-step info-portion playthrough (backend
    // fixpoint). Fired nodes show what they grant; blocked nodes show
    // exactly which info-portions they wait for and who should grant
    // them; external infos (no producer in graph) are labelled as
    // such instead of silently assumed.
    const play = sim.playthrough || [];
    const simLine = play.length
      ? `<div style="margin-top:6px;border-top:1px solid #303438;padding-top:5px;">` +
        `<div style="color:#bdbcb2;font-weight:700;">Simulation playthrough (info-portions): ` +
        `${(sim.fired || []).length} fire, ${(sim.blocked || []).length} blocked` +
        `${sim.complete ? (sim.proven_complete ? " — complete (proven)" : " — complete on info-portions only") : ""}` +
        ((sim.functor_gates && Object.keys(sim.functor_gates).length)
          ? ` <span style="color:#d6a055;">functor gates not evaluated (${Object.values(sim.functor_gates).flat().length})</span>` : "") +
        ((sim.external_task_starts || []).length
          ? ` <span style="color:#a3a49b;">give_task → ${sim.external_task_starts.map((t) => escapeHtml(t.task) + (t.resolved ? "" : " (unresolved)")).join(", ")}</span>` : "") +
        `${(sim.cycle_nodes || []).length ? ` <span style="color:#d29a86;">(wire cycle: ${sim.cycle_nodes.map(escapeHtml).join(", ")})</span>` : ""}</div>` +
        `<label style="display:flex;gap:5px;align-items:center;color:#a3a49b;cursor:pointer;margin:3px 0;">` +
        `<input type="checkbox" id="qSimAssumeExternal" ${_simAssumeExternal ? "checked" : ""}> ` +
        `Assume external info-portions granted (${(sim.external_infos || []).length} without producer in graph${_simAssumeExternal ? " — assumed, not proven" : ""})</label>` +
        `<div style="max-height:180px;overflow:auto;">` +
        play.slice(0, 80).map((s) => {
          if (s.status === "fires") {
            return `<div style="padding:1px 0;color:#bdbcb2;"><span style="color:#a9b287;">▶ ${s.step}.</span> ` +
              `<span class="q-sim-node" data-nid="${escapeHtml(s.node_id)}" style="font-family:monospace;cursor:pointer;text-decoration:underline dotted;">${escapeHtml(s.node_id)}</span>` +
              `${(s.waits_for || []).length ? ` <span style="color:#a3a49b;">waits {+${s.waits_for.map(escapeHtml).join(", +")}}</span>` : ""}` +
              `${(s.produces || []).length ? ` <span style="color:#d6a055;">grants +${s.produces.map(escapeHtml).join(", +")}</span>` : ""}</div>`;
          }
          const ext = s.status === "blocked_external";
          const waitTxt = (s.waiting_for || []).map((info) => {
            const prod = (s.waiting_producers || {})[info];
            const extProd = (sim.external_infos_with_producer || []).includes(info);
            return `+${escapeHtml(info)}${prod && prod.length ? ` (from ${prod.map(escapeHtml).join("/")}, blocked)` : extProd ? " (external, granted by mounted config/dialog)" : " (external, no producer found)"}`;
          }).join(", ");
          const taskTxt = (s.waiting_task_givers || []).length
            ? ` waiting for give_task from ${s.waiting_task_givers.map(escapeHtml).join("/")}` : "";
          const nodeTxt = (s.waiting_for_nodes || []).length
            ? ` waiting for node ${s.waiting_for_nodes.map(escapeHtml).join("/")}` : "";
          const negTxt = (s.blocked_by_negative || []).length
            ? ` {-${s.blocked_by_negative.map(escapeHtml).join(", -")}} already granted` : "";
          return `<div style="padding:1px 0;color:${ext ? "#d6a055" : "#d29a86"};">${ext ? "[external]" : "[blocked]"} ` +
            `<span class="q-sim-node" data-nid="${escapeHtml(s.node_id)}" style="font-family:monospace;cursor:pointer;text-decoration:underline dotted;">${escapeHtml(s.node_id)}</span>` +
            ` blocked${waitTxt ? ` waiting for ${waitTxt}` : ""}${taskTxt}${nodeTxt}${negTxt}</div>`;
        }).join("") +
        (play.length > 80 ? `<div style="color:#a3a49b;">… +${play.length - 80} more nodes</div>` : "") +
        `</div></div>`
      : "";
    const reg = result.reference_registry;
    const cfg = reg && reg.config_index;
    const cfgLine = cfg
      ? (cfg.available
          ? ` Config index: ${cfg.files_read} files, ` +
            `${(cfg.counts || {}).npc || 0} NPC / ${(cfg.counts || {}).item || 0} item / ` +
            `${(cfg.counts || {}).squad || 0} squad / ${(cfg.counts || {}).task || 0} task / ` +
            `${(cfg.counts || {}).dialog || 0} dialog / ${(cfg.counts || {}).string || 0} string ids` +
            ((cfg.refs_complete_kinds || []).length
              ? ` (complete for ${cfg.refs_complete_kinds.join(" + ")})`
              : ` (addon/partial mount — resolves what it contains, proves nothing complete; missing vanilla refs are not errors)`) + `.`
          : ` Config index unavailable.`)
      : "";
    const regLine = reg
      ? (reg.available
          ? `<div style="margin-top:5px;color:#a3a49b;">Reference registry: all.spawn ` +
            `${reg.entity_count} entities, ${reg.level_count} levels (all levels) — ` +
            (reg.complete
              ? `complete for ${(result.refs_complete_kinds || reg.refs_complete_kinds || []).join(" + ") || "nothing"}.`
              : `incomplete: ${(reg.incomplete_reasons || []).join("; ")}`) +
            cfgLine + `</div>`
          : `<div style="margin-top:5px;color:#d6a055;">Reference registry unavailable (${escapeHtml(reg.code || "no all.spawn")}): only placed objects + current level spawns are checked.${cfgLine}</div>`)
      : "";
    const mig = result.pin_migration;
    const pinLine = mig && mig.legacy_edges_migrated
      ? `<div style="margin-top:3px;color:#a3a49b;">Typed pins schema v2: ${mig.legacy_edges_migrated} legacy wire(s) migrated (Event/Action), no data lost.</div>`
      : "";
    const nk = result.node_kinds || {};
    const kindLine = (nk.condition || nk.action)
      ? `<div style="margin-top:3px;color:#a3a49b;">Node kinds: ${nk.quest || 0} quest, <span style="color:#a9b287;">${nk.condition || 0} condition</span>, <span style="color:#a9b287;">${nk.action || 0} action</span> — kind nodes compile into quest cond_0/on_complete/on_init (${(result.kind_compiles || []).length} compiled token(s)), never into task sections.</div>`
      : "";
    panel.innerHTML =
      (issues.length
        ? issues.map((i) =>
            `<div class="q-validation-issue" data-nid="${escapeHtml(i.node_id || "")}" title="Click to select node" style="cursor:${i.node_id ? "pointer" : "default"};padding:2px 0;color:${i.severity === "ERROR" ? "#d29a86" : "#d6a055"};">` +
            `${i.severity === "ERROR" ? "[ERROR]" : "[WARN]"} [${escapeHtml(i.code)}] ${escapeHtml(i.message_en || "")}</div>`).join("")
        : `<div style="color:#a9b287;">No errors or warnings${infos ? ` (${infos} standalone/info)` : ""}. References: ${result.reference_count || 0} (${result.unresolved_reference_count || 0} not in registry — config-defined NPC/item/squad refs are fine).</div>`) +
      regLine + pinLine + kindLine + simLine;
    panel.style.display = _validationPanelOpen || errs || warns ? "block" : "none";
    panel.querySelectorAll(".q-validation-issue").forEach((el) => {
      el.addEventListener("click", () => {
        const node = (currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
        if (node) {
          selectBlueprintNode(node);
          document.querySelector(`#bpNodesContainer .bp-node[data-nid="${CSS.escape(node.id)}"]`)
            ?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
        }
      });
    });
    panel.querySelectorAll(".q-sim-node").forEach((el) => {
      el.addEventListener("click", () => {
        const node = (currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
        if (node) selectBlueprintNode(node);
      });
    });
    panel.querySelector("#qSimAssumeExternal")?.addEventListener("change", (ev) => {
      _simAssumeExternal = Boolean(ev.target.checked);
      _validationPanelOpen = true;
      window.validateCurrentStudioGraph().catch(() => {});
    });
    // Mark node cards in place (no full re-render -> no validation loop).
    const worst = {};
    (result.issues || []).forEach((i) => {
      if (!i.node_id || i.severity === "INFO") return;
      if (i.severity === "ERROR" || worst[i.node_id] !== "ERROR") {
        worst[i.node_id] = i.severity;
      }
    });
    document.querySelectorAll("#bpNodesContainer .bp-node").forEach((el) => {
      const sev = worst[el.dataset.nid];
      el.dataset.validation = sev || "";
      if (sev === "ERROR") {
        el.style.borderColor = "#b96a55";
        el.style.boxShadow = "0 0 0 2px rgba(239,68,68,0.45), 0 8px 20px rgba(0,0,0,0.6)";
      } else if (sev === "WARN" && !(selectedQuestNode && selectedQuestNode.id === el.dataset.nid)) {
        el.style.borderColor = "#c58a3a";
      }
      let mark = el.querySelector(".bp-validation-mark");
      if (sev && !mark) {
        mark = document.createElement("span");
        mark.className = "bp-validation-mark";
        mark.style.cssText = "font-size:10px;font-weight:800;padding:1px 6px;border-radius:4px;white-space:nowrap;";
        el.querySelector(".bp-node-header")?.appendChild(mark);
      }
      if (mark) {
        mark.textContent = sev === "ERROR" ? "ERROR" : sev === "WARN" ? "WARN" : "";
        mark.style.display = sev ? "" : "none";
        mark.style.background = sev === "ERROR" ? "#5b332a" : "#c58a3a";
        mark.style.color = sev === "ERROR" ? "#d29a86" : "#d6a055";
      }
    });
  }
  window.renderGraphValidation = renderGraphValidation;

  window.validateCurrentStudioGraph = async function () {
    const signature = graphValidationSignature();
    _validationSignature = signature;
    const placed = (window.placedStudioObjects || []).map((o) => ({
      id: o.id, name: o.name, section: o.section,
      story_id: o.story_id, level: o.level,
    }));
    // Paket AE: no silent slice -- validation used to see only
    // the first 2000 spawns, so a reference to spawn 2001+
    // looked unresolved.  All spawns of the level are sent
    // (name/section/story_id only, a few thousand at most).
    const spawns = (Array.isArray(window.currentSpawns)
      ? window.currentSpawns : []).map((sp) => ({
        name: sp.entity_name || sp.name, section: sp.section_name || sp.section,
        story_id: sp.story_id,
      }));
    // Paket AK: a network/JSON failure used to throw into
    // callers that swallow it, leaving the previous "Validation:
    // OK" badge standing for a graph that was never checked --
    // and the pre-set signature blocked any retry of the same
    // graph.  Now the badge/panel say unavailable, the signature
    // is cleared so the next schedule retries, and callers get
    // an honest {ok:false} instead of a stale result.
    let result;
    try {
      const res = await fetch("/api/quests/validate_graph", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: (currentGraph && (currentGraph.id || currentGraph.campaign)) || "active_graph",
          nodes: (currentGraph && currentGraph.nodes) || [],
          edges: (currentGraph && currentGraph.edges) || [],
          placed_objects: placed,
          spawn_refs: spawns,
          simulation_assume_external: _simAssumeExternal,
        }),
      });
      result = await res.json().catch(() => null);
      if (!res.ok || !result || typeof result.error_count !== "number") {
        throw new Error((result && result.error) || `HTTP ${res.status}`);
      }
    } catch (e) {
      if (_validationSignature === signature) _validationSignature = "";
      const msg = String((e && e.message) || e);
      const badge = document.getElementById("qValidationBadge");
      const panel = document.getElementById("qValidationPanel");
      if (badge) {
        badge.textContent = "Validation: unavailable";
        badge.style.color = "#d29a86";
        badge.style.borderColor = "#5b332a";
      }
      if (panel) {
        panel.textContent = `Validation could not run (${msg}). `
          + "The graph was not checked — this is not an OK result. "
          + "It retries on the next edit.";
        panel.style.display = "block";
      }
      console.error("Graph validation failed:", e);
      return { ok: false, error: msg };
    }
    renderGraphValidation(result);
    return result;
  };

  // Kept for the QA suite / older callers: undoes/redoes the unified
  // history top entry. Snapshot restores apply synchronously, so the
  // graph is already restored when this returns the promise.
  window.undoQuestOrDialogGraph = function () {
    return window.triggerStudioUndo ? window.triggerStudioUndo() : Promise.resolve({ ok: false });
  };

  window.redoQuestOrDialogGraph = function () {
    return window.triggerStudioRedo ? window.triggerStudioRedo() : Promise.resolve({ ok: false });
  };


  // Paket H: typed quest pins (mirror of backend/quest_pin_schema.py).
  // Event = info-portion signal (+id_done / {+id_done}, the legacy
  // IN/OUT wiring), Condition = condlist gate, Action = effect
  // (give_task). Only same-type pins connect; incompatible wires are
  // prevented here and rejected by the backend validator.
  const QUEST_PIN_TYPES = {
    event: { label: "Event", short: "Ev", color: "#c58a3a",
             inLabel: "Wait info", outLabel: "Done +info" },
    condition: { label: "Condition", short: "Co", color: "#a9b287",
                 inLabel: "Gate", outLabel: "Check" },
    action: { label: "Action", short: "Ac", color: "#a9b287",
              inLabel: "Started by", outLabel: "Effects" },
  };
  function pinsCompatible(fromPinType, toPinType) {
    return Boolean(QUEST_PIN_TYPES[fromPinType]) &&
      fromPinType === toPinType;
  }
  window.questPinsCompatible = pinsCompatible;
  function edgePinType(e) {
    if (e && QUEST_PIN_TYPES[e.pin_type]) return e.pin_type;
    if (e && e.label === "give_task") return "action";
    return "event";
  }
  function toastIncompatiblePins(fromType, toType) {
    const msg = `Incompatible pins: ${QUEST_PIN_TYPES[fromType]?.label || fromType} ` +
      `output cannot connect to ${QUEST_PIN_TYPES[toType]?.label || toType} input ` +
      `(only same-type pins connect: Event->Event, Condition->Condition, Action->Action)`;
    (window.showStudioToast || console.log)(msg, true);
  }

  let pendingWireFromId = null;
  let wireDragState = null; // { nodeId, dir: 'out'|'in', startClientX, startClientY, curX, curY, moved, hoveredTargetId, twoClick }
  let lastConnectedEdge = null; // { from, to }
  let activeNodeMap = {};

  function getCanvasCoordsFromClient(clientX, clientY) {
    const svg = document.getElementById("bpSvgEdges");
    const vp = document.getElementById("bpViewport");
    if (svg) {
      const r = svg.getBoundingClientRect();
      return {
        x: Math.max(0, Math.round(clientX - r.left)),
        y: Math.max(0, Math.round(clientY - r.top)),
      };
    }
    if (vp) {
      const r = vp.getBoundingClientRect();
      return {
        x: Math.max(0, Math.round(clientX - r.left + vp.scrollLeft)),
        y: Math.max(0, Math.round(clientY - r.top + vp.scrollTop)),
      };
    }
    return { x: clientX, y: clientY };
  }

  function findTargetNodeForWire(clientX, clientY, canvasX, canvasY, sourceNodeId, sourceDir) {
    // 1. Check DOM element directly under cursor first
    const elUnder = document.elementFromPoint(clientX, clientY);
    if (wireDragState) wireDragState.hoveredPin = null;
    if (elUnder) {
      const chip = elUnder.closest(".bp-pin-chip");
      if (chip && wireDragState) {
        wireDragState.hoveredPin = {
          nid: chip.dataset.nid, pinType: chip.dataset.pinType,
          dir: chip.dataset.pinDir,
        };
      }
      const pinIn = elUnder.closest(".bp-pin-hit-in");
      const pinOut = elUnder.closest(".bp-pin-hit-out");
      const nodeCard = elUnder.closest(".bp-node");
      if (pinIn && pinIn.dataset.nid && pinIn.dataset.nid !== sourceNodeId) {
        return pinIn.dataset.nid;
      }
      if (pinOut && pinOut.dataset.nid && pinOut.dataset.nid !== sourceNodeId) {
        return pinOut.dataset.nid;
      }
      if (nodeCard && nodeCard.dataset.nid && nodeCard.dataset.nid !== sourceNodeId) {
        return nodeCard.dataset.nid;
      }
    }
    // 2. Magnetic proximity check (within 32px of target pin or inside target node bounding box)
    const nodes = currentGraph.nodes || [];
    let bestId = null;
    let bestDist = 36;
    for (const n of nodes) {
      if (!n || n.id === sourceNodeId) continue;
      const nx = typeof n.x === "number" ? n.x : 48;
      const ny = typeof n.y === "number" ? n.y : 48;
      // Target pin coordinates: IN pin is at (nx + 18, ny + 84), OUT pin is at (nx + 246, ny + 84)
      const targetPinX = sourceDir === "out" ? nx + 18 : nx + 246;
      const targetPinY = ny + 84;
      const dPin = Math.hypot(canvasX - targetPinX, canvasY - targetPinY);
      if (dPin < bestDist) {
        bestDist = dPin;
        bestId = n.id;
      } else if (canvasX >= nx - 8 && canvasX <= nx + 272 && canvasY >= ny - 8 && canvasY <= ny + 114) {
        if (!bestId) bestId = n.id;
      }
    }
    return bestId;
  }

  function updateWireVisualHighlights() {
    const activeSrcId = wireDragState ? wireDragState.nodeId : null;
    const activeDir = wireDragState ? wireDragState.dir : "out";
    const hoveredId = wireDragState ? wireDragState.hoveredTargetId : null;

    document.querySelectorAll("#bpNodesContainer .bp-node").forEach((nodeEl) => {
      const nid = nodeEl.dataset.nid;
      const isSelected = selectedQuestNode && selectedQuestNode.id === nid;
      const isHoveredTarget = Boolean(activeSrcId && hoveredId === nid && nid !== activeSrcId);
      const isSource = activeSrcId === nid;

      if (isHoveredTarget) {
        nodeEl.style.borderColor = "#7d8a5f";
        nodeEl.style.boxShadow = "0 0 0 3px rgba(16,185,129,0.42), 0 8px 20px rgba(0,0,0,0.65)";
      } else if (isSource) {
        nodeEl.style.borderColor = "#8ab8b8";
        nodeEl.style.boxShadow = "0 0 0 2px rgba(138,184,184,0.45), 0 8px 20px rgba(0,0,0,0.6)";
      } else {
        nodeEl.style.borderColor = isSelected ? "#8ab8b8" : "#303438";
        nodeEl.style.boxShadow = isSelected
          ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)"
          : "0 4px 12px rgba(0,0,0,0.45)";
      }

      // Paket H: while wiring, only same-type opposite-direction
      // chips are valid targets (type color); incompatible chips dim.
      const activePinType = wireDragState ? (wireDragState.pinType || "event") : null;
      nodeEl.querySelectorAll(".bp-pin-chip").forEach((chip) => {
        const type = chip.dataset.pinType;
        const dir = chip.dataset.pinDir;
        const color = QUEST_PIN_TYPES[type]?.color || "#a3a49b";
        const isActiveChip = isSource && dir === activeDir && type === activePinType;
        const isValidTarget = Boolean(activeSrcId && nid !== activeSrcId &&
          dir !== activeDir && pinsCompatible(activePinType, type));
        const isSnap = isHoveredTarget && isValidTarget;
        chip.style.borderColor = isSnap ? "#7d8a5f" : (isActiveChip || isValidTarget) ? color : "#3b4044";
        chip.style.background = isSnap ? "rgba(16,185,129,0.35)"
          : (isActiveChip || isValidTarget) ? "rgba(255,255,255,0.10)" : "rgba(255,255,255,0.03)";
        chip.style.color = (isActiveChip || isValidTarget) ? color : "#a3a49b";
        chip.style.opacity = activeSrcId && nid !== activeSrcId && !isValidTarget ? "0.45" : "1";
      });
    });
  }

  function clearActiveWireDrag() {
    if (!wireDragState && !pendingWireFromId) return;
    if (wireDragState && wireDragState._onMove) {
      window.removeEventListener("mousemove", wireDragState._onMove);
    }
    if (wireDragState && wireDragState._onUp) {
      window.removeEventListener("mouseup", wireDragState._onUp);
    }
    wireDragState = null;
    pendingWireFromId = null;
    updateWireVisualHighlights();
    drawSvgEdges(activeNodeMap);
  }

  function startWireConnectionGesture(nodeId, dir, ev, pinType = "event") {
    ev.stopPropagation();
    ev.preventDefault();

    // If already in 2-click mode and user clicks a second node/pin:
    if (wireDragState && wireDragState.nodeId) {
      if (wireDragState.nodeId === nodeId) {
        clearActiveWireDrag();
        return;
      }
      const firstType = wireDragState.pinType || "event";
      // Second click on a pin of the wrong direction/type: prevent.
      if (dir === wireDragState.dir || !pinsCompatible(firstType, pinType)) {
        toastIncompatiblePins(
          wireDragState.dir === "out" ? firstType : pinType,
          wireDragState.dir === "out" ? pinType : firstType);
        clearActiveWireDrag();
        return;
      }
      const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : nodeId;
      const toId = wireDragState.dir === "out" ? nodeId : wireDragState.nodeId;
      clearActiveWireDrag();
      connectBlueprintNodes(fromId, toId, firstType);
      return;
    }

    const pt = getCanvasCoordsFromClient(ev.clientX, ev.clientY);
    pendingWireFromId = dir === "out" ? nodeId : null;
    wireDragState = {
      nodeId,
      dir,
      pinType,
      startClientX: ev.clientX,
      startClientY: ev.clientY,
      curX: pt.x,
      curY: pt.y,
      moved: false,
      hoveredTargetId: null,
      twoClick: false,
      _onMove: null,
      _onUp: null,
    };

    const onMove = (me) => {
      if (!wireDragState) return;
      const dist = Math.hypot(me.clientX - wireDragState.startClientX, me.clientY - wireDragState.startClientY);
      if (dist > 4) wireDragState.moved = true;
      const cur = getCanvasCoordsFromClient(me.clientX, me.clientY);
      wireDragState.curX = cur.x;
      wireDragState.curY = cur.y;
      wireDragState.hoveredTargetId = findTargetNodeForWire(
        me.clientX,
        me.clientY,
        cur.x,
        cur.y,
        wireDragState.nodeId,
        wireDragState.dir
      );
      updateWireVisualHighlights();
      drawSvgEdges(activeNodeMap);
    };

    const onUp = (ue) => {
      if (!wireDragState) return;
      const cur = getCanvasCoordsFromClient(ue.clientX, ue.clientY);
      const targetId =
        findTargetNodeForWire(ue.clientX, ue.clientY, cur.x, cur.y, wireDragState.nodeId, wireDragState.dir) ||
        wireDragState.hoveredTargetId;

      if (targetId && targetId !== wireDragState.nodeId) {
        const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : targetId;
        const toId = wireDragState.dir === "out" ? targetId : wireDragState.nodeId;
        const firstType = wireDragState.pinType || "event";
        const hovered = wireDragState.hoveredPin;
        // Dropped exactly on a pin chip: it must be the opposite
        // direction and the same type, otherwise prevent the wire.
        if (hovered && hovered.nid === targetId &&
            (hovered.dir === wireDragState.dir ||
             !pinsCompatible(firstType, hovered.pinType))) {
          toastIncompatiblePins(
            wireDragState.dir === "out" ? firstType : hovered.pinType,
            wireDragState.dir === "out" ? hovered.pinType : firstType);
          clearActiveWireDrag();
          return;
        }
        clearActiveWireDrag();
        connectBlueprintNodes(fromId, toId, firstType);
        return;
      }

      // If user clicked and released on the starting pin without dragging (>5px), enter 2-Click Mode!
      if (!wireDragState.moved && !wireDragState.twoClick) {
        wireDragState.twoClick = true;
        window.removeEventListener("mouseup", onUp);
        wireDragState._onUp = null;
        updateWireVisualHighlights();
        drawSvgEdges(activeNodeMap);
        return;
      }

      // Otherwise user dragged and dropped onto empty space -> cancel wire cleanly
      clearActiveWireDrag();
    };

    wireDragState._onMove = onMove;
    wireDragState._onUp = onUp;
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    updateWireVisualHighlights();
    drawSvgEdges(activeNodeMap);
  }

  window.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && (wireDragState || pendingWireFromId)) {
      clearActiveWireDrag();
    }
  });

  window.connectBlueprintNodes = connectBlueprintNodes;
  window.disconnectBlueprintEdge = disconnectBlueprintEdge;

  function connectBlueprintNodes(fromId, toId, pinType = "event") {
    if (!fromId || !toId || fromId === toId) return false;
    if (!QUEST_PIN_TYPES[pinType]) {
      toastIncompatiblePins(pinType, pinType);
      return false;
    }
    const nodes = currentGraph.nodes || [];
    const srcNode = nodes.find((x) => x.id === fromId);
    const dstNode = nodes.find((x) => x.id === toId);
    const isDialog = activeSubTab === "dialogs" || String(fromId).startsWith("phr_");
    // Dialog XML has no condlist/on_complete to compile Condition or
    // Action wires into; only Event (next phrase) is honest there.
    if (isDialog && pinType !== "event") {
      (window.showStudioToast || console.log)(
        `Incompatible pins: dialog phrases only carry Event pins (next phrase), not ${QUEST_PIN_TYPES[pinType].label}`, true);
      return false;
    }
    // Condition wires copy the source {...} gate into the target
    // condlist; without a source condition there is nothing honest
    // to compile, so refuse instead of drawing a fake wire. The
    // compile itself (Paket I) lives in studio_quest_wire.js and
    // records token provenance on the edge so disconnect can retract
    // exactly what this wire added -- and nothing the author typed.
    const wire = window.StudioQuestWire;
    // Paket K: pins must exist on the endpoint node kinds (a
    // Condition node has no Action pins, an Action node no
    // Condition pins, dialog phrases Event only), and a kind node
    // with an invalid expression compiles nothing -- refuse the
    // wire instead of drawing a fake one.
    const kindInvolved = Boolean(wire && ((srcNode && wire.isKindNode(srcNode)) ||
                                         (dstNode && wire.isKindNode(dstNode))));
    if (wire && srcNode && !wire.kindAllowsPin(srcNode, pinType, "out")) {
      (window.showStudioToast || console.log)(
        `Incompatible pins: ${wire.nodeKind(srcNode)} node "${fromId}" has no ${QUEST_PIN_TYPES[pinType].label} OUT pin`, true);
      return false;
    }
    if (wire && dstNode && !wire.kindAllowsPin(dstNode, pinType, "in")) {
      (window.showStudioToast || console.log)(
        `Incompatible pins: ${wire.nodeKind(dstNode)} node "${toId}" has no ${QUEST_PIN_TYPES[pinType].label} IN pin`, true);
      return false;
    }
    for (const kn of [srcNode, dstNode]) {
      if (!wire || !kn || !wire.isKindNode(kn)) continue;
      const kind = wire.nodeKind(kn);
      const check = kind === "condition"
        ? wire.normalizeConditionExpr(kn.condition_expr)
        : wire.normalizeActionExpr(kn.action_expr);
      if (!check.ok) {
        (window.showStudioToast || console.log)(
          `${kind} node "${kn.id}": ${check.error} — fix the expression in its inspector first`, true);
        return false;
      }
    }
    if (!isDialog && pinType === "condition" &&
        !(srcNode && wire && wire.nodeKind(srcNode) === "condition")) {
      const srcCond = String((srcNode && (srcNode.cond_0 || srcNode.cond)) || "");
      if (!(srcCond.match(/\{[^}]*\}/g) || []).length) {
        (window.showStudioToast || console.log)(
          `Condition pin: "${fromId}" has no {...} condition in cond_0 to gate "${toId}" with — add one first`, true);
        return false;
      }
    }
    pushGraphUndoState(`Connect ${fromId} -> ${toId} (${pinType})`);
    currentGraph.edges = currentGraph.edges || [];
    const exists = currentGraph.edges.some(
      (e) => e.from === fromId && e.to === toId && edgePinType(e) === pinType);
    let compiled = null;
    let kindSync = null;
    if (!exists) {
      currentGraph.edges.push({
        from: fromId, to: toId, pin_type: pinType,
        from_pin: `${pinType}_out`, to_pin: `${pinType}_in`,
      });
    }
    if (kindInvolved && wire) {
      // Kind wiring compiles through syncKindCompiles (provenance
      // on the kind nodes), never via +<kind>_done tokens.
      kindSync = wire.syncKindCompiles(nodes, currentGraph.edges);
    } else if (!isDialog && wire) {
      const res = wire.compileWire(nodes, fromId, toId, pinType);
      if (res.ok) compiled = res.compiled;
    }
    if (!exists && compiled) {
      const edge = currentGraph.edges[currentGraph.edges.length - 1];
      if (edge) edge.compiled = compiled;
    } else if (exists && compiled) {
      // Reconnecting an existing wire re-adds tokens the author may
      // have deleted by hand; merge that provenance into the edge so
      // a later disconnect still retracts exactly what wiring added.
      const edge = currentGraph.edges.find(
        (e) => e.from === fromId && e.to === toId &&
               edgePinType(e) === pinType);
      if (edge) {
        const prev = edge.compiled || {};
        edge.compiled = {
          ...prev, ...compiled,
          done_token_added: Boolean(prev.done_token_added ||
                                    compiled.done_token_added),
          req_token_added: Boolean(prev.req_token_added ||
                                   compiled.req_token_added),
          give_token_added: Boolean(prev.give_token_added ||
                                    compiled.give_token_added),
          condition_groups_added: Array.from(new Set([
            ...(prev.condition_groups_added || []),
            ...(compiled.condition_groups_added || []),
          ])),
          condition_groups: Array.from(new Set([
            ...(prev.condition_groups || []),
            ...(compiled.condition_groups || []),
          ])),
        };
      }
    }
    lastConnectedEdge = { from: fromId, to: toId, pin_type: pinType };
    clearActiveWireDrag();
    renderBlueprintGraph();
    if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
    const typeLabel = QUEST_PIN_TYPES[pinType].label;
    const msg = (exists
      ? `Link "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN) active`
      : `Connected "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN)`) +
      (kindSync
        ? (kindSync.added.length
            ? ` (compiled into quest fields: ${kindSync.added.join(", ")})`
            : " (no token compiled yet — the chain must reach a quest node)")
        : "");
    (window.showStudioToast || console.log)(msg, false);
    // Paket AO: route through appendStudioLog (Paket AN honesty)
    // instead of a silent raw fetch -- an unrecorded wire entry
    // must be named, not vanish.
    if (window.appendStudioLog) {
      window.appendStudioLog("INFO", msg,
        `Graph link: "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN)`,
        "graph");
    }
    return true;
  }

  // Paket I: remove edges AND retract the tokens those wires had
  // compiled (provenance on edge.compiled; legacy/hand-typed tokens
  // stay). Caller pushes the undo snapshot first, so edge + tokens
  // undo as one step. Returns retracted token strings.
  function removeBlueprintEdges(removed) {
    const removedSet = new Set(removed);
    currentGraph.edges = (currentGraph.edges || [])
      .filter((e) => !removedSet.has(e));
    let retracted = [];
    if (window.StudioQuestWire) {
      retracted = window.StudioQuestWire.retractWires(
        currentGraph.nodes || [], currentGraph.edges, removed);
      // Paket K: kind-node tokens retract through the compile sync
      // (desired set recomputed without the removed wires).
      const sync = window.StudioQuestWire.syncKindCompiles(
        currentGraph.nodes || [], currentGraph.edges);
      retracted = Array.from(new Set([...retracted, ...sync.removed]));
    }
    if (lastConnectedEdge &&
        removed.some((e) => e.from === lastConnectedEdge.from &&
                            e.to === lastConnectedEdge.to)) {
      lastConnectedEdge = null;
    }
    return retracted;
  }

  function disconnectBlueprintEdge(fromId, toId, pinType = null) {
    if (!fromId || !toId) return false;
    const matches = (e) => e.from === fromId && e.to === toId &&
      (!pinType || edgePinType(e) === pinType);
    const removed = (currentGraph.edges || []).filter(matches);
    if (!removed.length) return false;
    pushGraphUndoState(`Disconnect ${fromId} -> ${toId}${pinType ? ` (${pinType})` : ""}`);
    const retracted = removeBlueprintEdges(removed);
    renderBlueprintGraph();
    if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
    const legacy = removed.some((e) => !e.compiled &&
      !(window.StudioQuestWire &&
        [e.from, e.to].some((id) => {
          const n = (currentGraph.nodes || []).find((x) => x.id === id);
          return n && window.StudioQuestWire.isKindNode(n);
        })));
    const msg = `Disconnected "${fromId}" -> "${toId}"` +
      (retracted.length
        ? ` (retracted compiled token(s): ${retracted.join(", ")})`
        : legacy
          ? " (legacy wire: compiled tokens left untouched — no provenance recorded)"
          : "");
    (window.showStudioToast || console.log)(msg, false);
    if (window.appendStudioLog) {
      window.appendStudioLog("INFO", msg,
        `Deleted link "${fromId}" -> "${toId}"`, "graph");
    }
    scheduleLiveGraphValidation();
    return true;
  }

  // Paket I: one binding core for the quest inspector picker AND the
  // 3D inspector ("bind quest to this object"). Sets bound_object_id/
  // bound_ref and fills the guided field matching the object type
  // (smart terrain -> target_smart, item -> item_section, else
  // giver_id). Condlist regeneration stays with the quest inspector
  // (guided builder closure); binding from 3D therefore reports that
  // the quest inspector regenerates target/condlist on open/edit --
  // it must not silently claim the condlist already matches.
  function applyQuestBinding(n, kind, refId, obj) {
    if (!n) return null;
    if (!refId) {
      delete n.bound_object_id;
      delete n.bound_ref;
      return { bound: false };
    }
    n.bound_object_id = refId;
    if (kind === "placed") {
      n.bound_ref = obj
        ? { kind: "placed_object", id: obj.id, name: obj.name || obj.id,
            section: obj.section || "", level: obj.level || "" }
        : { kind: "placed_object", id: refId, name: refId };
    } else {
      n.bound_ref = { kind: "spawn", id: refId, name: refId,
        section: (obj && (obj.section_name || obj.section)) || "",
        level: window.currentLevel || "" };
    }
    const section = String(n.bound_ref.section || "");
    const category = String((obj && obj.category) || "");
    let guidedField = "giver_id";
    if (section.includes("smart_terrain")) {
      n.target_smart = n.bound_ref.name;
      guidedField = "target_smart";
    } else if (category === "item" || section.includes("quest_")) {
      n.item_section = section || n.bound_ref.name;
      guidedField = "item_section";
    } else {
      n.giver_id = (obj && obj.story_id) || n.bound_ref.name;
    }
    return { bound: true, guidedField, boundRef: n.bound_ref };
  }

  // 3D-inspector API: which quest nodes are bound to this object,
  // bind a node directly, or jump to a node in the quest tab.
  window.questNodesBoundTo = function (refIds) {
    const nodes = (currentGraph && currentGraph.nodes) || [];
    const bound = window.StudioQuestWire
      ? window.StudioQuestWire.boundQuestNodes(nodes, refIds)
      : [];
    return bound.map((n) => ({
      id: n.id,
      title: n.title_en || n.title_text || n.title || n.id,
      bound_object_id: n.bound_object_id || "",
    }));
  };
  window.questNodesForBinding = function () {
    return ((currentGraph && currentGraph.nodes) || [])
      .filter((n) => n && n.id && !String(n.id).startsWith("phr_") &&
        !(window.StudioQuestWire &&
          window.StudioQuestWire.isKindNode(n)))
      .map((n) => ({
        id: n.id,
        title: n.title_en || n.title_text || n.title || n.id,
        bound_object_id: n.bound_object_id || "",
      }));
  };
  window.bindQuestNodeToObject = function (nodeId, kind, refId, obj) {
    const n = ((currentGraph && currentGraph.nodes) || [])
      .find((x) => x.id === nodeId);
    if (!n || !refId) return { ok: false, error: "node_or_ref_missing" };
    if (window.StudioQuestWire &&
        window.StudioQuestWire.isKindNode(n)) {
      return { ok: false, error: "kind_node_not_bindable" };
    }
    pushGraphUndoState(`Bind ${nodeId} to ${refId} (from 3D inspector)`);
    const res = applyQuestBinding(n, kind, refId, obj || null);
    renderBlueprintGraph();
    scheduleLiveGraphValidation();
    return { ok: true, node_id: nodeId, ...res };
  };
  window.openQuestNodeInQuestTab = function (nodeId) {
    const n = ((currentGraph && currentGraph.nodes) || [])
      .find((x) => x.id === nodeId);
    if (!n) return false;
    if (typeof window.switchTab === "function") window.switchTab("quests");
    selectBlueprintNode(n);
    document.querySelector(
      `#bpNodesContainer .bp-node[data-nid="${CSS.escape(n.id)}"]`)
      ?.scrollIntoView({ behavior: "smooth", block: "nearest",
                         inline: "nearest" });
    return true;
  };

  function renderBlueprintGraph() {
    const container = document.getElementById("bpNodesContainer");
    const svg = document.getElementById("bpSvgEdges");
    const vp = document.getElementById("bpViewport");
    if (!container || !svg) return;

    container.style.pointerEvents = "none";
    if (vp && !vp._wireBgBound) {
      vp._wireBgBound = true;
      vp.addEventListener("mousedown", (ev) => {
        if (ev.target === vp || ev.target === svg || ev.target === container) {
          if (wireDragState || pendingWireFromId) {
            clearActiveWireDrag();
          }
        }
      });
    }

    container.innerHTML = "";
    const nodes = currentGraph.nodes || [];
    const nodeMap = {};
    activeNodeMap = nodeMap;

    nodes.forEach((n, idx) => {
      if (typeof n.x !== "number") n.x = 48 + (idx % 3) * 312;
      if (typeof n.y !== "number") n.y = 48 + Math.floor(idx / 3) * 144;
      nodeMap[n.id] = n;

      const isSelected = selectedQuestNode && selectedQuestNode.id === n.id;
      const div = document.createElement("div");
      div.className = "bp-node" + (isSelected ? " selected" : "");
      div.style.cssText = `left:${n.x}px;top:${n.y}px;width:264px;border-radius:6px;background:#202326;border:1.5px solid ${isSelected ? "#8ab8b8" : "#303438"};box-shadow:${isSelected ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)" : "0 4px 12px rgba(0,0,0,0.45)"};overflow:hidden;position:absolute;z-index:${isSelected ? 35 : 10};user-select:none;pointer-events:auto;transition:box-shadow 0.12s, border-color 0.12s;`;
      div.dataset.nid = n.id;
      const nodeKind = window.StudioQuestWire
        ? window.StudioQuestWire.nodeKind(n) : "quest";
      div.dataset.nodeKind = nodeKind;
      div.classList.add(`bp-node-kind-${nodeKind}`);

      const isDialogNode = activeSubTab === "dialogs" || String(n.id).startsWith("phr_");
      const depthCol = typeof n.depth_col === "number" ? n.depth_col : idx;
      const rawTextEn = (n.descr_text || n.descr_en || n.text_en || n.title_text || "").trim();
      const displayBody = rawTextEn;

      let hdrBg = "linear-gradient(90deg,#174b50,#202326)";
      let hdrBorder = "#174b50";
      let badgeLabel = `Task #${idx + 1}`;
      let headerTitle = (n.title_en || n.title_text || n.title) || n.id;

      if (isDialogNode) {
        const phrNum = String(n.id).replace(/^phr_/, "");
        const isEntry = phrNum === "0";
        const isActor = isEntry || depthCol % 2 === 1;
        if (isEntry) {
          hdrBg = "linear-gradient(90deg,#174b50,#202326)";
          hdrBorder = "#8ab8b8";
          badgeLabel = "Entry";
          headerTitle = `Phrase #0 (Start)`;
        } else if (isActor) {
          hdrBg = "linear-gradient(90deg,#3e4630,#202326)";
          hdrBorder = "#7d8a5f";
          badgeLabel = "Actor";
          headerTitle = `Phrase #${phrNum}`;
        } else {
          hdrBg = "linear-gradient(90deg,#8ab8b8,#202326)";
          hdrBorder = "#a9c8c4";
          badgeLabel = "NPC";
          headerTitle = `Phrase #${phrNum}`;
        }
      } else if (nodeKind === "condition") {
        hdrBg = "linear-gradient(90deg,#2e3527,#202326)";
        hdrBorder = "#a9b287";
        badgeLabel = "CONDITION";
      } else if (nodeKind === "action") {
        hdrBg = "linear-gradient(90deg,#51583b,#202326)";
        hdrBorder = "#a9b287";
        badgeLabel = "ACTION";
      } else if (n.storyline || (n.id && n.id.includes("lttz"))) {
        hdrBg = "linear-gradient(90deg,#51583b,#202326)";
        hdrBorder = "#51583b";
        badgeLabel = `Story #${idx + 1}`;
      }

      const kindExpr = nodeKind === "condition" ? (n.condition_expr || "")
        : nodeKind === "action" ? (n.action_expr || "") : "";
      const bodyTextFormatted = kindExpr
        ? `<code style="font-family:monospace;font-size:11px;color:${nodeKind === "condition" ? "#a9b287" : "#a9b287"};">${escapeHtml(kindExpr.slice(0, 135))}${kindExpr.length > 135 ? "…" : ""}</code>` +
          (displayBody ? `<div style="color:#a3a49b;font-size:10.5px;">${escapeHtml(displayBody.slice(0, 80))}</div>` : "")
        : displayBody && displayBody !== n.title_id
          ? escapeHtml(displayBody.slice(0, 135)) + (displayBody.length > 135 ? "…" : "")
          : `<span style="color:#777873;font-style:italic;">[Dialog Entry / Condition Gate]</span>`;

      // Paket H typed pin chips: Event/Condition/Action on both
      // sides (dialog phrases only Event -- dialog XML cannot carry
      // condlist/effect wires). Event chips keep the legacy
      // bp-pin-hit-in/out classes for QA/selftest compatibility.
      const pinChip = (type, dir) => {
        const spec = QUEST_PIN_TYPES[type];
        const legacyCls = type === "event" ? (dir === "in" ? " bp-pin-hit-in" : " bp-pin-hit-out") : "";
        const dot = `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${spec.color};flex:none;"></span>`;
        const label = dir === "in" ? `${dot}${spec.short}` : `${spec.short}${dot}`;
        return `<span class="bp-pin-chip${legacyCls}" data-nid="${escapeHtml(n.id)}" data-pin-type="${type}" data-pin-dir="${dir}" title="${spec.label} ${dir === "in" ? "IN" : "OUT"} (${dir === "in" ? spec.inLabel : spec.outLabel}) — drag or click to connect ${spec.label}->${spec.label} only (right-click disconnects ${spec.label} ${dir === "in" ? "incoming" : "outgoing"})" style="cursor:crosshair;font-size:9.5px;font-weight:700;color:#a3a49b;padding:3px 4px;border-radius:4px;background:rgba(255,255,255,0.03);border:1px solid #3b4044;display:inline-flex;align-items:center;gap:3px;">${label}</span>`;
      };
      // Paket K: chips follow the node kind's pins (condition:
      // Ev in/out + Co out; action: Ev + Ac in/out; dialog Ev).
      const kindPins = (window.StudioQuestWire &&
        window.StudioQuestWire.KIND_PINS[nodeKind]) ||
        ["event_in", "condition_in", "action_in",
         "event_out", "condition_out", "action_out"];
      const inChips = ["event", "condition", "action"]
        .filter((t) => kindPins.includes(`${t}_in`))
        .map((t) => pinChip(t, "in")).join("");
      const outChips = ["event", "condition", "action"]
        .filter((t) => kindPins.includes(`${t}_out`))
        .map((t) => pinChip(t, "out")).join("");

      div.innerHTML = `
        <div class="bp-node-header" style="background:${hdrBg};border-left:3px solid ${hdrBorder};padding:6px 10px;display:flex;align-items:center;justify-content:space-between;gap:6px;border-bottom:1px solid rgba(255,255,255,0.08);cursor:grab;">
          <span style="font-size:11.5px;font-weight:700;color:#f0eee6;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(headerTitle)}</span>
          <span style="font-size:10px;font-weight:600;padding:1px 6px;border-radius:4px;background:rgba(0,0,0,0.4);color:#bdbcb2;white-space:nowrap;">${badgeLabel}</span>
        </div>
        <div class="bp-node-body" style="padding:8px 10px;display:flex;flex-direction:column;gap:6px;">
          <div style="font-size:11.5px;line-height:1.38;color:#e9e7de;min-height:32px;max-height:50px;overflow:hidden;">${bodyTextFormatted}</div>
          ${n.bound_object_id ? `<div class="bp-bound-chip" title="Bound to placed object ${escapeHtml(n.bound_object_id)}" style="font-size:10.5px;font-weight:700;color:#d6a055;background:rgba(197,138,58,0.14);border:1px solid #c58a3a;padding:2px 7px;border-radius:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Bound: ${escapeHtml((n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id)}</div>` : ""}
          <div class="bp-pin-row" style="display:flex;align-items:center;justify-content:space-between;gap:4px;padding-top:4px;border-top:1px solid #303438;user-select:none;">
            <span style="display:inline-flex;gap:3px;">${inChips}</span>
            <span class="bp-node-id" style="font-size:8.5px;color:#777873;font-family:monospace;max-width:76px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(n.id)} (${n.x},${n.y})">${escapeHtml(n.id)}</span>
            <span style="display:inline-flex;gap:3px;">${outChips}</span>
          </div>
        </div>
      `;

      div.querySelectorAll(".bp-pin-chip").forEach((chip) => {
        const pinType = chip.dataset.pinType;
        const dir = chip.dataset.pinDir;
        chip.addEventListener("mousedown", (ev) => {
          if (ev.button !== 0) return;
          startWireConnectionGesture(n.id, dir, ev, pinType);
        });
        // Right-click disconnects wires of this pin type/direction.
        chip.addEventListener("contextmenu", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          const mine = (currentGraph.edges || []).filter(
            (e) => (dir === "out" ? e.from === n.id : e.to === n.id) &&
              edgePinType(e) === pinType);
          if (mine.length) {
            pushGraphUndoState(`Disconnect ${pinType} ${dir} ${n.id}`);
            const retracted = removeBlueprintEdges(mine);
            renderBlueprintGraph();
            if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
            (window.showStudioToast || console.log)(
              `Removed ${mine.length} ${QUEST_PIN_TYPES[pinType].label} ${dir === "out" ? "outgoing" : "incoming"} link(s) ${dir === "out" ? "from" : "to"} "${n.id}"` +
              (retracted.length ? ` (retracted: ${retracted.join(", ")})` : ""), false);
            scheduleLiveGraphValidation();
          }
        });
      });

      // Dropping an active wire anywhere on the node card completes
      // it with the wire's pin type (dropping on a specific chip is
      // compatibility-checked in the wire gesture itself).
      div.addEventListener("mouseup", (ev) => {
        if (wireDragState && wireDragState.nodeId && wireDragState.nodeId !== n.id &&
            !ev.target.closest(".bp-pin-chip")) {
          ev.stopPropagation();
          const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : n.id;
          const toId = wireDragState.dir === "out" ? n.id : wireDragState.nodeId;
          const pinType = wireDragState.pinType || "event";
          clearActiveWireDrag();
          connectBlueprintNodes(fromId, toId, pinType);
        }
      });

      let dragging = false, startX = 0, startY = 0, origX = 0, origY = 0;
      div.addEventListener("click", (ev) => {
        if (ev.target.closest(".bp-pin-chip")) return;
        selectBlueprintNode(n);
      });
      div.addEventListener("mousedown", (ev) => {
        if (ev.button !== 0) return;
        if (ev.target.closest(".bp-pin-chip")) return;
        ev.stopPropagation();
        // If 2-click wire mode is active, clicking anywhere on another node bubble connects it!
        if (wireDragState && wireDragState.nodeId && wireDragState.nodeId !== n.id) {
          const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : n.id;
          const toId = wireDragState.dir === "out" ? n.id : wireDragState.nodeId;
          const pinType = wireDragState.pinType || "event";
          clearActiveWireDrag();
          connectBlueprintNodes(fromId, toId, pinType);
          return;
        }
        selectBlueprintNode(n);
        dragging = true;
        let _dragUndoPushed = false;
        startX = ev.clientX;
        startY = ev.clientY;
        origX = n.x;
        origY = n.y;
        let _edgeRaf = 0;
        const onMove = (me) => {
          if (!dragging) return;
          if (!_dragUndoPushed && (Math.abs(me.clientX - startX) > 3 || Math.abs(me.clientY - startY) > 3)) {
            const savedX = n.x, savedY = n.y;
            n.x = origX;
            n.y = origY;
            pushGraphUndoState(`Move ${n.id}`);
            n.x = savedX;
            n.y = savedY;
            _dragUndoPushed = true;
          }
          n.x = snapCoordToGrid(Math.max(12, origX + (me.clientX - startX)));
          n.y = snapCoordToGrid(Math.max(12, origY + (me.clientY - startY)));
          div.style.left = n.x + "px";
          div.style.top = n.y + "px";
          const coordLabel = div.querySelector(".bp-node-id");
          if (coordLabel) coordLabel.textContent = `${n.id}`;
          if (!_edgeRaf) {
            _edgeRaf = requestAnimationFrame(() => {
              _edgeRaf = 0;
              drawSvgEdges(nodeMap);
            });
          }
        };
        const onUp = () => {
          dragging = false;
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          scheduleGraphPersistence(); // Paket L: persist position
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });

      container.appendChild(div);
    });

    updateWireVisualHighlights();
    drawSvgEdges(nodeMap);
    syncGraphUndoButtons();
    if (lastGraphValidation) renderGraphValidation(lastGraphValidation);
    scheduleLiveGraphValidation();
    if (nodes.length && !selectedQuestNode) selectBlueprintNode(nodes[0]);
    // Paket L: every graph mutation path renders; the signature
    // guard keeps pure re-renders/selection from re-saving.
    scheduleGraphPersistence();
  }

  function computeBezierPathBetweenCoords(x1, y1, x2, y2, srcNode, dstNode) {
    const NODE_W = 264;
    const NODE_H = 104;
    if (srcNode && dstNode) {
      const sameCol = Math.abs(dstNode.x - srcNode.x) < 40;
      const goingRight = dstNode.x >= srcNode.x + 40;
      if (goingRight) {
        const dx = Math.max(45, Math.abs(x2 - x1) * 0.45);
        return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
      } else if (sameCol && dstNode.y > srcNode.y) {
        const sx = srcNode.x + NODE_W * 0.5;
        const sy = srcNode.y + NODE_H;
        const tx = dstNode.x + NODE_W * 0.5;
        const ty = dstNode.y;
        const dy = Math.max(24, (ty - sy) * 0.45);
        return `M ${sx} ${sy} C ${sx} ${sy + dy}, ${tx} ${ty - dy}, ${tx} ${ty}`;
      } else if (!goingRight && Math.abs(dstNode.y - srcNode.y) < 55) {
        const sx = srcNode.x;
        const sy = srcNode.y + 84;
        const tx = dstNode.x + NODE_W;
        const ty = dstNode.y + 84;
        const dx = Math.max(45, Math.abs(sx - tx) * 0.45);
        return `M ${sx} ${sy} C ${sx - dx} ${sy}, ${tx + dx} ${ty}, ${tx} ${ty}`;
      } else {
        const midY = srcNode.y < dstNode.y ? srcNode.y + NODE_H + 28 : srcNode.y - 28;
        return `M ${x1} ${y1} C ${x1 + 36} ${y1}, ${x1 + 36} ${midY}, ${(x1 + x2) * 0.5} ${midY} S ${x2 - 36} ${y2}, ${x2} ${y2}`;
      }
    }
    const dx = Math.max(48, Math.abs(x2 - x1) * 0.45);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  }

  function drawSvgEdges(nodeMap) {
    const svg = document.getElementById("bpSvgEdges");
    if (!svg) return;
    svg.style.pointerEvents = "none";
    const edges = currentGraph.edges || [];
    const NODE_W = 264;
    const PIN_Y_OFFSET = 84;

    let html = `<defs>
      <marker id="bpArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#8ab8b8"/>
      </marker>
      <marker id="bpArrowActive" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#7d8a5f"/>
      </marker>
      <marker id="bpArrowDanger" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#d29a86"/>
      </marker>
      ${Object.entries(QUEST_PIN_TYPES).map(([t, spec]) =>
        `<marker id="bpArrow-${t}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="${spec.color}"/></marker>`).join("")}
    </defs>`;

    edges.forEach((e) => {
      const src = nodeMap[e.from];
      const dst = nodeMap[e.to];
      if (!src || !dst) return;

      // Parallel typed wires between the same nodes get a small
      // vertical offset per pin type so Event/Condition/Action
      // lines do not paint over each other.
      const pinTypeForOffset = edgePinType(e);
      const yOff = pinTypeForOffset === "event" ? -7
        : pinTypeForOffset === "action" ? 7 : 0;
      const x1 = src.x + NODE_W;
      const y1 = src.y + PIN_Y_OFFSET + yOff;
      const x2 = dst.x;
      const y2 = dst.y + PIN_Y_OFFSET + yOff;
      const path = computeBezierPathBetweenCoords(x1, y1, x2, y2, src, dst);
      const pinType = edgePinType(e);
      const isRecent = lastConnectedEdge && lastConnectedEdge.from === e.from && lastConnectedEdge.to === e.to &&
        (!lastConnectedEdge.pin_type || lastConnectedEdge.pin_type === pinType);
      // Recent wire stays in its pin-type color (thicker), so the
      // type is never hidden by the "just connected" highlight.
      const strokeColor = QUEST_PIN_TYPES[pinType].color;
      const markerUrl = `url(#bpArrow-${pinType})`;
      const strokeW = isRecent ? "3.2" : "2.2";

      html += `<g class="bp-edge-group" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}">
        <path class="bp-edge-hit" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}" d="${path}" stroke="transparent" stroke-width="14" fill="none" style="pointer-events:stroke;cursor:pointer;"><title>${QUEST_PIN_TYPES[pinType].label} wire — click to disconnect: ${escapeHtml(e.from)} -> ${escapeHtml(e.to)}</title></path>
        <path class="bp-edge-line" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}" d="${path}" stroke="${strokeColor}" stroke-width="${strokeW}" fill="none" marker-end="${markerUrl}" opacity="0.92" style="pointer-events:none;transition:stroke 0.12s, stroke-width 0.12s;"></path>
      </g>`;
    });

    // Render live rubber-band wire while dragging or in 2-click connection mode
    if (wireDragState && wireDragState.nodeId && nodeMap[wireDragState.nodeId]) {
      const srcNode = nodeMap[wireDragState.nodeId];
      const hoveredNode = wireDragState.hoveredTargetId ? nodeMap[wireDragState.hoveredTargetId] : null;
      let x1, y1, x2, y2;
      if (wireDragState.dir === "out") {
        x1 = srcNode.x + NODE_W;
        y1 = srcNode.y + PIN_Y_OFFSET;
        x2 = hoveredNode ? hoveredNode.x : wireDragState.curX;
        y2 = hoveredNode ? hoveredNode.y + PIN_Y_OFFSET : wireDragState.curY;
      } else {
        x1 = hoveredNode ? hoveredNode.x + NODE_W : wireDragState.curX;
        y1 = hoveredNode ? hoveredNode.y + PIN_Y_OFFSET : wireDragState.curY;
        x2 = srcNode.x;
        y2 = srcNode.y + PIN_Y_OFFSET;
      }
      const livePath = computeBezierPathBetweenCoords(x1, y1, x2, y2, null, null);
      const liveType = wireDragState.pinType || "event";
      const hoveredPin = wireDragState.hoveredPin;
      const liveBad = hoveredPin && hoveredPin.nid !== wireDragState.nodeId &&
        (hoveredPin.dir === wireDragState.dir || !pinsCompatible(liveType, hoveredPin.pinType));
      const liveColor = liveBad ? "#d29a86" : QUEST_PIN_TYPES[liveType].color;
      html += `<path id="bpLiveDragWire" d="${livePath}" stroke="${liveColor}" stroke-width="2.8" stroke-dasharray="6,4" fill="none" marker-end="url(#bpArrowActive)" style="pointer-events:none;opacity:0.98;"/>`;
    }

    svg.innerHTML = html;
    svg.querySelectorAll(".bp-edge-hit").forEach((hitEl) => {
      const grp = hitEl.parentElement;
      const visibleLine = grp?.querySelector(".bp-edge-line");
      hitEl.addEventListener("mouseenter", () => {
        if (visibleLine) {
          visibleLine.setAttribute("stroke", "#d29a86");
          visibleLine.setAttribute("stroke-width", "3.2");
          visibleLine.setAttribute("marker-end", "url(#bpArrowDanger)");
        }
      });
      hitEl.addEventListener("mouseleave", () => {
        if (visibleLine) {
          const isRecent =
            lastConnectedEdge &&
            lastConnectedEdge.from === hitEl.dataset.from &&
            lastConnectedEdge.to === hitEl.dataset.to;
          const pinType = hitEl.dataset.pinType || "event";
          visibleLine.setAttribute("stroke", QUEST_PIN_TYPES[pinType]?.color || "#8ab8b8");
          visibleLine.setAttribute("stroke-width", isRecent ? "3.2" : "2.2");
          visibleLine.setAttribute("marker-end", `url(#bpArrow-${pinType})`);
        }
      });
      hitEl.addEventListener("click", (ev) => {
        ev.stopPropagation();
        disconnectBlueprintEdge(hitEl.dataset.from, hitEl.dataset.to, hitEl.dataset.pinType || null);
      });
    });
  }

  const EMPTY_QUEST_PRESETS = { templates: [], npcs: [], locations: [], items: [] };
  let cachedQuestPresets = null;
  let _questPresetsPromise = null;
  async function ensureQuestPresetsLoaded() {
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

  // Paket K: Condition/Action inspector. Kind nodes compile into
  // neighbouring quest fields (syncKindCompiles provenance shown
  // below); saving persists node_kind + expression only, never a
  // task section.
  function renderKindNodeInspector(n, body) {
    const wire = window.StudioQuestWire;
    const kind = wire ? wire.nodeKind(n) : n.node_kind;
    const isCondition = kind === "condition";
    const exprField = isCondition ? "condition_expr" : "action_expr";
    const color = isCondition ? "#a9b287" : "#a9b287";
    const label = isCondition ? "Condition" : "Action";
    const outgoing = (currentGraph.edges || []).filter((e) => e.from === n.id);
    const incoming = (currentGraph.edges || []).filter((e) => e.to === n.id);
    const compiledInto = Array.isArray(n.compiled_into) ? n.compiled_into : [];
    const outPinTypes = ["event", "condition", "action"].filter(
      (t) => !wire || wire.kindAllowsPin(n, t, "out"));
    body.innerHTML = `
      <div style="font-size:11px;font-weight:700;color:${color};text-transform:uppercase;letter-spacing:0.05em;">
        ${label} Node Inspector (compiles into quest fields, not a task)
      </div>
      <label style="font-size:12px;">Node ID:
        <input type="text" id="qiNodeId" class="search-box" value="${escapeHtml(n.id || "")}" style="margin-top:3px;font-family:monospace;">
      </label>
      <label style="font-size:12px;">Title (EN):
        <input type="text" id="qiTitleEn" class="search-box" value="${escapeHtml(n.title_en || n.title || "")}" style="margin-top:3px;">
      </label>
      <label style="font-size:12px;">${isCondition
        ? "Condition expression (<code>condition_expr</code> — condlist gate, e.g. <code>{=actor_has_item(medkit)}</code>, <code>{+info}</code>, <code>{-info}</code>)"
        : "Action expression (<code>action_expr</code> — effects, e.g. <code>%=give_task(custom_quest_2)%</code>, <code>+info</code>, <code>%=reward_random_money(1000:2000)%</code>)"}:
        <textarea id="qiKindExpr" class="search-box" rows="2" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n[exprField] || "")}</textarea>
      </label>
      <div id="qiKindExprStatus" style="font-size:11px;color:#a3a49b;"></div>
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:${color};">Compiled into quest fields</div>
        <div id="qiKindCompiled" style="font-size:11px;color:#bdbcb2;font-family:monospace;">${
          compiledInto.length
            ? compiledInto.map((r) => `${escapeHtml(r.token)} → ${escapeHtml(r.node_id)}.${escapeHtml(r.field)}`).join("<br>")
            : (isCondition
                ? "Nothing yet — wire Condition OUT (or Event OUT) into a quest node."
                : "Nothing yet — wire Action OUT into a quest, quest Action OUT into this node, or Event flow through it.")}
        </div>
        <div style="font-size:10.5px;color:#a3a49b;">${isCondition
          ? "Event flow quest → Condition → quest compiles {+quest_done} + this gate into the target cond_0. Disconnecting retracts exactly these tokens."
          : "Event flow quest → Action → quest compiles these effects into the first quest on_complete and {+quest_done} into the target cond_0. Without a predecessor quest, effects go to the target on_init."}</div>
      </div>
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Wires</div>
        <div style="font-size:11px;color:#bdbcb2;">In: ${incoming.length ? incoming.map((e) => escapeHtml(e.from)).join(", ") : "None"} · Out: ${
          outgoing.length ? outgoing.map((e) => { const pt = edgePinType(e); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") : "None"}</div>
        <div style="display:flex;gap:5px;">
          <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
            <option value="">-- Connect OUT to node (IN) --</option>
            ${(currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.id)} — ${escapeHtml(x.title_en || x.title || "")}</option>`).join("")}
          </select>
          <select id="qiLinkPinType" class="search-box" title="Pin type for the new wire" style="width:104px;font-size:11px;padding:4px;">
            ${outPinTypes.map((t) => `<option value="${t}">${QUEST_PIN_TYPES[t].short} ${QUEST_PIN_TYPES[t].label}</option>`).join("")}
          </select>
          <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
        </div>
      </div>
      <button class="btn primary" id="btnSaveKindNode" style="padding:8px;font-weight:700;">Save ${label} Node (kind + expression)</button>
      <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
    `;
    const exprEl = document.getElementById("qiKindExpr");
    const statusEl = document.getElementById("qiKindExprStatus");
    const showExprStatus = () => {
      if (!wire || !statusEl) return;
      const check = isCondition
        ? wire.normalizeConditionExpr(n[exprField])
        : wire.normalizeActionExpr(n[exprField]);
      statusEl.style.color = check.ok ? "#a9b287" : "#d29a86";
      statusEl.textContent = check.ok
        ? `Valid — canonical: ${check.canonical}`
        : `Invalid: ${check.error} (compiled tokens retracted until fixed)`;
    };
    showExprStatus();
    exprEl?.addEventListener("focus", () => {
      pushGraphUndoState(`Edit ${n.id} ${exprField}`);
    });
    exprEl?.addEventListener("input", () => {
      n[exprField] = exprEl.value;
      if (wire) wire.syncKindCompiles(currentGraph.nodes || [],
                                     currentGraph.edges || []);
      showExprStatus();
      renderBlueprintGraph();
      scheduleLiveGraphValidation();
    });
    body.querySelectorAll(".bp-unlink-pill").forEach((pill) =>
      pill.addEventListener("click", () =>
        disconnectBlueprintEdge(n.id, pill.dataset.target,
                                pill.dataset.pinType)));
    document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
      const targetId = document.getElementById("qiNextQuestSelect")?.value;
      const pinType = document.getElementById("qiLinkPinType")?.value || "event";
      if (targetId) connectBlueprintNodes(n.id, targetId, pinType);
    });
    document.getElementById("btnSaveKindNode")?.addEventListener("click", async () => {
      const msgEl = document.getElementById("qiSaveMsg");
      const check = wire ? (isCondition
        ? wire.normalizeConditionExpr(exprEl?.value)
        : wire.normalizeActionExpr(exprEl?.value)) : { ok: true };
      if (!check.ok) {
        if (msgEl) {
          msgEl.style.color = "#d29a86";
          msgEl.textContent = `Not saved: ${check.error}`;
        }
        return;
      }
      pushGraphUndoState(`Save ${n.id}`);
      if (!renameGraphNode(
          n, document.getElementById("qiNodeId").value.trim() || n.id)) {
        return;
      }
      n.title_en = document.getElementById("qiTitleEn").value;
      n.title = n.title_en;
      n[exprField] = check.canonical || exprEl.value;
      if (exprEl) exprEl.value = n[exprField];
      if (wire) wire.syncKindCompiles(currentGraph.nodes || [],
                                     currentGraph.edges || []);
      renderBlueprintGraph();
      renderQuestSidebarList();
      scheduleLiveGraphValidation();
      try {
        const res = await fetch("/api/quests/save_node", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            quest_id: n.id,
            node_kind: kind,
            [exprField]: n[exprField],
            title_en: n.title_en,
            custom: true,
          }),
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.ok === false) {
          throw new Error(out.error || `HTTP ${res.status}`);
        }
        if (msgEl) {
          msgEl.style.color = "#a9b287";
          msgEl.textContent =
            `Saved ${label} node (kind + expression; no task section). ` +
            `Compiled tokens live in the wired quest fields — save those quests too.`;
        }
      } catch (err) {
        if (msgEl) {
          msgEl.style.color = "#d29a86";
          msgEl.textContent = `Save failed: ${err.message || err}`;
        }
      }
    });
  }

  async function selectBlueprintNode(n) {
    selectedQuestNode = n;
    if (typeof window.studioStore?.select === 'function') {
      window.studioStore.select([n.id], { active: n.id, mode: "translate", kind: 'quest' });
    }
    scheduleGraphPersistence(); // Paket L: selection survives reload
    document.querySelectorAll("#bpNodesContainer .bp-node").forEach((el) => {
      const isSel = el.dataset.nid === n.id;
      el.classList.toggle("selected", isSel);
      el.style.zIndex = isSel ? "35" : "10";
      el.style.borderColor = isSel ? "#8ab8b8" : "#303438";
      el.style.boxShadow = isSel
        ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)"
        : "0 4px 12px rgba(0,0,0,0.45)";
    });
    const body = document.getElementById("qInspectorBody");
    if (!body) return;

    const isDialogNode = activeSubTab === "dialogs" || String(n.id).startsWith("phr_");

    if (isDialogNode) {
      const phrNum = String(n.id).replace(/^phr_/, "");
      const outgoing = (currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => e.to);
      body.innerHTML = `
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
          Dialog Phrase Inspector (${escapeHtml(n.file || "dialogs.xml")})
        </div>
        <div style="background:#202326;border:1px solid #8ab8b8;border-radius:6px;padding:9px;display:flex;flex-direction:column;gap:7px;">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="font-size:11.5px;font-weight:700;color:#e9e7de;">Phrase ID: <code>${escapeHtml(n.id)}</code> (#${escapeHtml(phrNum)})</span>
            <span style="font-size:10.5px;padding:2px 7px;border-radius:4px;background:#174b50;color:#a9b287;border:1px solid #8ab8b8;">${phrNum === "0" ? "Entry Phrase" : "Dialog Line"}</span>
          </div>
          <div style="font-size:11px;color:#a3a49b;">String Table ID: <code>${escapeHtml(n.title_id || "(inline)")}</code></div>
        </div>

        <label style="font-size:12px;">Dialog Text (EN):
          <textarea id="qiDescrEn" class="search-box" rows="4" placeholder="Enter English dialogue line..." style="margin-top:4px;font-family:inherit;">${escapeHtml(n.descr_text || n.descr_en || n.title_text || "")}</textarea>
        </label>

        <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:9px;display:flex;flex-direction:column;gap:6px;">
          <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Next Phrase Links (OUT -> IN)</div>
          <div style="font-size:11px;color:#bdbcb2;">
            Connected Next Phrases: ${outgoing.length ? outgoing.map((t) => `<span class="bp-unlink-pill" data-target="${escapeHtml(t)}" title="Click to disconnect ${escapeHtml(n.id)} -> ${escapeHtml(t)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;">${escapeHtml(t)} <b style="color:#d29a86;">x</b></span>`).join("") : "<span style='color:#777873;'>None (End of branch)</span>"}
          </div>
          <div style="display:flex;gap:5px;">
            <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
              <option value="">-- Connect OUT to Phrase (IN) --</option>
              ${(currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.id)} — ${escapeHtml((x.descr_text || x.title || "").slice(0, 40))}</option>`).join("")}
            </select>
            <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
          </div>
        </div>

        <label style="font-size:11.5px;color:#bdbcb2;">Precondition / Info Check (<code>&lt;has_info&gt;</code> / <code>&lt;precondition&gt;</code>):
          <input type="text" id="qiCond0" class="search-box" value="${escapeHtml(n.cond || n.cond_0 || "")}" placeholder="e.g. dialogs.actor_have_medkit" style="margin-top:3px;font-family:monospace;font-size:11px;">
        </label>
        <label style="font-size:11.5px;color:#bdbcb2;">Script Action / Give Info (<code>&lt;action&gt;</code> / <code>&lt;give_info&gt;</code>):
          <textarea id="qiOnComplete" class="search-box" rows="2" placeholder="e.g. dialogs.relocate_item_section_to_actor" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n.on_complete || n.target || "")}</textarea>
        </label>

        <button class="btn primary" id="btnSaveQuestNode" style="padding:8px;font-weight:700;">Save Dialog Phrase & Strings (XML)</button>
        <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
      `;

      body.querySelectorAll(".bp-unlink-pill").forEach((pill) => pill.addEventListener("click", () => disconnectBlueprintEdge(n.id, pill.dataset.target)));
      document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
        const targetId = document.getElementById("qiNextQuestSelect")?.value;
        if (!targetId) return;
        connectBlueprintNodes(n.id, targetId);
      });

      document.getElementById("btnSaveQuestNode")?.addEventListener("click", async () => {
        pushGraphUndoState(`Edit ${n.id}`);
        n.descr_text = document.getElementById("qiDescrEn")?.value || "";
        n.descr_en = n.descr_text;
        n.title_text = n.descr_text;
        n.cond = document.getElementById("qiCond0")?.value || "";
        n.on_complete = document.getElementById("qiOnComplete")?.value || "";
        renderBlueprintGraph();
        const msgEl = document.getElementById("qiSaveMsg");
        try {
          const res = await fetch("/api/quests/save", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(n),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok || data.ok === false) {
            throw new Error(data.error || `HTTP ${res.status}`);
          }
          if (msgEl) {
            msgEl.style.color = "#a9b287";
            msgEl.textContent = "Saved dialog phrase & string table.";
          }
        } catch (err) {
          const message = `Save failed: ${err.message || err}`;
          if (msgEl) {
            msgEl.style.color = "#d29a86";
            msgEl.textContent = message;
          }
          (window.showStudioToast || console.error)(message, true);
        }
      });
      return;
    }

    // Paket K: Condition/Action nodes get their own inspector
    // (expression + compiled targets), never the quest builder --
    // the guided builder would invent target/condlist task fields.
    if (window.StudioQuestWire &&
        window.StudioQuestWire.isKindNode(n)) {
      renderKindNodeInspector(n, body);
      return;
    }

    const presets = await ensureQuestPresetsLoaded();
    const templates = presets.templates || [];
    const npcs = presets.npcs || [];
    const locs = presets.locations || [];
    const items = presets.items || [];

    const curGiver = n.giver_id || n.giver || "esc_2_12_stalker_wolf";
    const curTargetSmart = n.target_smart || "esc_smart_terrain_7_11";
    const curItem = n.item_section || "quest_case_01";
    const curArchetype = n.archetype || (String(n.target_functor || "").includes("actor_has_item") ? "fetch_return" : "fetch_return");
    const curMoney = n.reward_money || "4500:6000";
    const curFaction = n.reward_faction || "stalker";
    const curGoodwill = n.reward_goodwill ?? 50;
    const curStash = n.reward_stash !== false;
    // Paket G: bind this quest node to a placed object / level spawn.
    const boundPlaced = window.placedStudioObjects || [];
    const allBoundSpawns = Array.isArray(window.currentSpawns)
      ? window.currentSpawns : [];
    const boundSpawns = allBoundSpawns.slice(0, 400);
    // Paket AP: the 400 cap was silent -- a bound spawn past it
    // vanished from the dropdown (select showed "not bound").
    // Keep the bound spawn as an extra option and say the cap.
    const boundSpawnExtra = n.bound_object_id
      && !boundSpawns.some((sp) => (sp.entity_name || sp.name) === n.bound_object_id)
      ? allBoundSpawns.find((sp) => (sp.entity_name || sp.name) === n.bound_object_id)
      : null;
    if (boundSpawnExtra) boundSpawns.push(boundSpawnExtra);
    const boundSpawnNote = allBoundSpawns.length > 400
      ? ` Showing first 400 of ${allBoundSpawns.length} level spawns in the dropdown`
        + (boundSpawnExtra ? " (plus the currently bound spawn)." : ".")
      : "";
    const boundOptions =
      boundPlaced.map((o) =>
        `<option value="placed:${escapeHtml(o.id)}" ${n.bound_object_id === o.id ? "selected" : ""}>${escapeHtml(o.name || o.id)} [${escapeHtml(o.section || "")}${o.level ? " @ " + escapeHtml(o.level) : ""}]</option>`).join("") +
      boundSpawns.map((sp) => {
        const nm = sp.entity_name || sp.name || "";
        return nm ? `<option value="spawn:${escapeHtml(nm)}" ${n.bound_object_id === nm ? "selected" : ""}>${escapeHtml(nm)} [${escapeHtml(sp.section_name || sp.section || "")}]</option>` : "";
      }).join("");

    body.innerHTML = `
      <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
        Quest / Campaign Node Inspector
      </div>

      <div style="background:#202326;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:6px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">1. Quest Template (Select or Save Own)</div>
        <div style="display:flex;gap:5px;">
          <select id="qiTemplateSelect" class="search-box" style="flex:1;font-size:11px;padding:4px 6px;">
            <option value="">-- Choose a Quest Template --</option>
            ${templates.map((t) => `<option value="${escapeHtml(t.id)}" ${n._appliedTplId === t.id ? "selected" : ""}>${escapeHtml(t.name_en || t.label_en || t.title_en || t.id)}</option>`).join("")}
          </select>
          <button class="btn primary" id="btnApplyQuestTpl" style="padding:4px 9px;font-size:11px;white-space:nowrap;">Apply</button>
        </div>
        <div style="display:flex;gap:5px;">
          <input type="text" id="qiCustomTplName" class="search-box" placeholder="New Template Name (e.g. Wolf Carpark Box)..." style="flex:1;font-size:11px;padding:4px 6px;">
          <button class="btn" id="btnSaveCustomTpl" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Save as Template</button>
        </div>
      </div>

      <div style="background:#202326;border:1px solid #3b4044;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:6px;">
        <div style="font-size:11px;font-weight:700;color:#51583b;">2. Visual Quest Builder (Pick from List OR Type Custom ID)</div>

        <label style="font-size:11px;color:#bdbcb2;">Quest Pattern / Type:
          <select id="qiArchetype" class="search-box" style="margin-top:2px;font-size:11px;padding:4px;">
            <option value="fetch_return" ${curArchetype === "fetch_return" ? "selected" : ""}>Fetch Item at Location & Return to NPC</option>
            <option value="clear_smart" ${curArchetype === "clear_smart" ? "selected" : ""}>Eliminate Squad / Clear Smart Terrain</option>
            <option value="recon_smart" ${curArchetype === "recon_smart" ? "selected" : ""}>Recon / Reach Smart Terrain</option>
            <option value="manual" ${curArchetype === "manual" ? "selected" : ""}>Manual X-Ray Condlist Only</option>
          </select>
        </label>

        <label style="font-size:11px;color:#bdbcb2;">Quest Giver / Return NPC (Select from list or type ID):
          <input type="text" id="qiGiverId" list="dlQuestGivers" class="search-box" value="${escapeHtml(curGiver)}" placeholder="e.g. esc_2_12_stalker_wolf" style="margin-top:2px;font-size:11px;font-family:monospace;">
          <datalist id="dlQuestGivers">
            ${npcs.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)}</option>`).join("")}
          </datalist>
        </label>

        <label style="font-size:11px;color:#bdbcb2;">Target Location / Smart Terrain (Select from list or type ID):
          <input type="text" id="qiTargetSmart" list="dlSmartTerrains" class="search-box" value="${escapeHtml(curTargetSmart)}" placeholder="e.g. esc_smart_terrain_7_11 (Carpark)" style="margin-top:2px;font-size:11px;font-family:monospace;">
          <datalist id="dlSmartTerrains">
            ${locs.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)} [${(x.coords || []).join(", ")}]</option>`).join("")}
          </datalist>
        </label>

        <div id="qiItemRow" style="display:${curArchetype === "fetch_return" ? "block" : "none"};">
          <label style="font-size:11px;color:#bdbcb2;">Quest Item / Box to Recover (Select from list or type ID):
            <div style="display:flex;gap:5px;margin-top:2px;">
              <input type="text" id="qiItemSec" list="dlQuestItems" class="search-box" value="${escapeHtml(curItem)}" placeholder="e.g. quest_case_01 or esc_wolf_carpark_box" style="flex:1;font-size:11px;font-family:monospace;">
              <button class="btn" id="btnPreviewQuestItemOgf" title="Inspect this Quest Item's 3D .ogf mesh in the 3D Asset & OGF Viewer" style="padding:4px 8px;font-size:11px;white-space:nowrap;border-color:#8ab8b8;color:#8ab8b8;">3D View</button>
            </div>
            <datalist id="dlQuestItems">
              ${items.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)}</option>`).join("")}
            </datalist>
          </label>
        </div>

        <div style="background:#202326;border:1px solid #174b50;border-radius:6px;padding:7px;display:flex;flex-direction:column;gap:5px;">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="font-size:10.5px;font-weight:700;color:#d6a055;">3D World Coordinates (X, Y, Z) & Spawn Placement</span>
            <span id="qiSpawnLvGvBadge" style="font-size:10px;font-family:monospace;color:#8ab8b8;">${n.spawn_lvid !== undefined ? `LVID ${n.spawn_lvid} | GVID ${n.spawn_gvid}` : "Auto C-Ray / AI Grid"}</span>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:4px;">
            <label style="font-size:10px;color:#a3a49b;">X
              <input type="number" step="0.1" id="qiSpawnX" class="search-box" value="${escapeHtml(String(n.spawn_x ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[0])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
            </label>
            <label style="font-size:10px;color:#a3a49b;">Y (Height)
              <input type="number" step="0.1" id="qiSpawnY" class="search-box" value="${escapeHtml(String(n.spawn_y ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[1])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
            </label>
            <label style="font-size:10px;color:#a3a49b;">Z
              <input type="number" step="0.1" id="qiSpawnZ" class="search-box" value="${escapeHtml(String(n.spawn_z ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[2])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
            </label>
          </div>
          <div style="display:flex;gap:5px;margin-top:2px;">
            <button class="btn" id="btnSpawnQuestItem3D" title="Spawn this Quest Item at the exact X, Y, Z coordinates above (automatically snaps to CFORM ground & computes LVID/GVID)" style="flex:1;padding:5px 8px;font-size:11px;border-color:#c58a3a;color:#d6a055;font-weight:700;">Spawn at X,Y,Z in 3D</button>
            <button class="btn" id="btnPickQuestPos3D" title="Switch to the 3D World Editor and click anywhere on the terrain to pick X, Y, Z coordinates and spawn the object right there" style="flex:1;padding:5px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;font-weight:700;">Pick Pos in 3D Editor</button>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr 70px;gap:5px;">
          <label style="font-size:11px;color:#bdbcb2;">Reward RU (min:max)
            <input type="text" id="qiRewardMoney" class="search-box" value="${escapeHtml(curMoney)}" placeholder="4500:6000" style="margin-top:2px;font-size:11px;font-family:monospace;">
          </label>
          <label style="font-size:11px;color:#bdbcb2;">Faction
            <input type="text" id="qiRewardFaction" list="dlFactions" class="search-box" value="${escapeHtml(curFaction)}" style="margin-top:2px;font-size:11px;font-family:monospace;">
            <datalist id="dlFactions">
              <option value="stalker">Free Stalkers (Loner)</option>
              <option value="dolg">Duty (Dolg)</option>
              <option value="freedom">Freedom</option>
              <option value="ecolog">Ecologists</option>
              <option value="csky">Clear Sky</option>
              <option value="killer">Mercenaries</option>
              <option value="bandit">Bandits</option>
              <option value="army">Military</option>
            </datalist>
          </label>
          <label style="font-size:11px;color:#bdbcb2;">Goodwill
            <input type="number" id="qiRewardGoodwill" class="search-box" value="${escapeHtml(String(curGoodwill))}" style="margin-top:2px;font-size:11px;">
          </label>
        </div>
        <label style="font-size:11px;color:#bdbcb2;display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input type="checkbox" id="qiRewardStash" ${curStash ? "checked" : ""}> Grant random Stash Coordinates on completion (<code>reward_stash</code>)
        </label>
      </div>

      <label style="font-size:12px;">Section / Quest ID:
        <input type="text" id="qiNodeId" class="search-box" value="${escapeHtml(n.id || "")}" style="margin-top:3px;font-family:monospace;">
      </label>
      <label style="font-size:12px;">Title (EN <code>${escapeHtml(n.title_id || "")}</code>):
        <input type="text" id="qiTitleEn" class="search-box" value="${escapeHtml(n.title_text || n.title_en || n.text_en || n.title || "")}" style="margin-top:3px;">
      </label>
      <label style="font-size:12px;">Description / Briefing (EN):
        <textarea id="qiDescrEn" class="search-box" rows="3" style="margin-top:3px;font-family:inherit;">${escapeHtml(n.descr_text || n.descr_en || n.text_en || "")}</textarea>
      </label>
      <label style="font-size:12px;">Target Functor / Condlist (Auto-generated or Manual):
        <input type="text" id="qiTarget" class="search-box" value="${escapeHtml(n.target_functor || "")}" style="margin-top:3px;font-family:monospace;font-size:11px;">
      </label>
      <label style="font-size:12px;">Task Stage / Completion Condlist (<code>cond_0</code>):
        <input type="text" id="qiCond0" class="search-box" value="${escapeHtml(n.cond_0 || "")}" style="margin-top:3px;font-family:monospace;font-size:11px;">
      </label>
      <label style="font-size:12px;">On Complete (Reward / Info Portion — Auto-generated or Manual):
        <textarea id="qiOnComplete" class="search-box" rows="2" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n.on_complete || "")}</textarea>
      </label>
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Connect Quest Chain (typed pins)</div>
        <div style="font-size:10.5px;color:#a3a49b;">Drag pin to pin (or click, then click): <b style="color:#c58a3a;">Ev</b> Event = info-portion chain, <b style="color:#a9b287;">Co</b> Condition = condlist gate, <b style="color:#a9b287;">Ac</b> Action = give_task effect. Only same-type pins connect.</div>
        <div style="font-size:11px;color:#bdbcb2;">
          Connected: ${(currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => { const pt = e.pin_type || (e.label === "give_task" ? "action" : "event"); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") || "<span style='color:#777873;'>None</span>"}
        </div>
        <div style="display:flex;gap:5px;">
          <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
            <option value="">-- Connect OUT to Quest (IN) --</option>
            ${(currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}" ${n.next_quest_id === x.id ? "selected" : ""}>${escapeHtml(x.id)} — ${escapeHtml(x.title_en || x.title || "")}</option>`).join("")}
          </select>
          <select id="qiLinkPinType" class="search-box" title="Pin type for the new wire" style="width:104px;font-size:11px;padding:4px;">
            <option value="event">Ev Event</option>
            <option value="condition">Co Condition</option>
            <option value="action">Ac Action</option>
          </select>
          <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
        </div>
      </div>
      <div style="background:#1d2123;border:1px solid #c58a3a;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#d6a055;">Bind to Placed Object / NPC / Place (3D Editor)</div>
        <div style="font-size:10.5px;color:#a3a49b;">Binding fills giver / smart terrain / item from the object and is live-validated: deleting the object flags this node immediately.${boundPlaced.length || boundSpawns.length ? "" : " No placed objects or level spawns loaded yet — place something in the 3D tab first."}${boundSpawnNote}</div>
        <select id="qiBoundObject" class="search-box" style="font-size:11px;padding:4px;">
          <option value="">-- Not bound --</option>
          ${boundOptions}
        </select>
        <div id="qiBoundStatus" style="font-size:11px;color:#d6a055;">${n.bound_object_id ? `Bound: ${escapeHtml((n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id)}` : ""}</div>
      </div>
      <div style="display:flex;flex-direction:column;gap:6px;">
        <button class="btn primary" id="btnSaveQuestNode" style="padding:8px;font-weight:700;">Save Quest & Strings (LTX + XML)</button>
        <div style="display:flex;gap:5px;">
          <button class="btn" id="btnExportThisQuestZip" title="Export ONLY this quest (+ strings + 3D spawns + MO2 meta.ini) as a ready-to-share Mod Organizer 2 / ModDB .zip file" style="flex:1;padding:6px 8px;font-size:11px;background:#a9c8c4;border-color:#174b50;color:#174b50;font-weight:700;">Export Quest as MO2 .zip</button>
          <button class="btn" id="btnOpenInspectorQuestGuide" title="Open X-Ray & Anomaly 1.5.3 Quest Logic, Section Fields & Condlist Command Guide" style="padding:6px 9px;font-size:11px;border-color:#51583b;color:#a9b287;font-weight:700;">? Logic Guide</button>
        </div>
      </div>
      <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
    `;

    function rebuildXrayExpressionsFromGuided() {
      const arch = document.getElementById("qiArchetype")?.value || "fetch_return";
      const itemRow = document.getElementById("qiItemRow");
      if (itemRow) itemRow.style.display = arch === "fetch_return" ? "block" : "none";
      if (arch === "manual") return;

      const giver = (document.getElementById("qiGiverId")?.value || "esc_2_12_stalker_wolf").trim();
      const smart = (document.getElementById("qiTargetSmart")?.value || "esc_smart_terrain_7_11").trim();
      const item = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const money = (document.getElementById("qiRewardMoney")?.value || "4500:6000").trim();
      const fac = (document.getElementById("qiRewardFaction")?.value || "stalker").trim();
      const gw = parseInt(document.getElementById("qiRewardGoodwill")?.value || "50", 10) || 50;
      const stash = Boolean(document.getElementById("qiRewardStash")?.checked);
      const qid = (document.getElementById("qiNodeId")?.value || n.id || "custom_quest").trim();

      n.archetype = arch;
      n.giver_id = giver;
      n.target_smart = smart;
      n.item_section = item;
      n.reward_money = money;
      n.reward_faction = fac;
      n.reward_goodwill = gw;
      n.reward_stash = stash;

      let targetExpr = smart;
      let condExpr = `{=squad_exist(${smart})} nil, complete`;
      const effects = [];
      if (money) effects.push(`reward_random_money(${money})`);
      if (stash) effects.push(`reward_stash(true)`);
      if (fac && gw) effects.push(`inc_faction_goodwill_to_actor(${fac}:${gw})`);

      if (arch === "fetch_return") {
        targetExpr = `{=actor_has_item(${item})} ${giver}, ${smart}`;
        condExpr = `{=actor_has_item(${item}) =talking_to_actor(${giver})} complete`;
        if (item) effects.push(`remove_item(${item})`);
      } else if (arch === "clear_smart") {
        targetExpr = `{!squad_exist(${smart})} ${giver}, ${smart}`;
        condExpr = `{!squad_exist(${smart})} complete`;
      } else if (arch === "recon_smart") {
        targetExpr = `{=actor_on_level(l01_escape)} ${smart}, ${giver}`;
        condExpr = `{=dist_to_smart_terrain_le(${smart}:25)} complete`;
      }

      const onCompExpr = `%=${effects.join(" =")}% +${qid}_done`;
      const tEl = document.getElementById("qiTarget");
      const cEl = document.getElementById("qiCond0");
      const oEl = document.getElementById("qiOnComplete");
      if (tEl) tEl.value = targetExpr;
      if (cEl) cEl.value = condExpr;
      if (oEl) oEl.value = onCompExpr;
      n.target_functor = targetExpr;
      n.cond_0 = condExpr;
      n.on_complete = onCompExpr;
      // Paket K: the guided rebuild overwrites cond_0/on_complete;
      // re-sync so Condition/Action tokens compiled into this quest
      // survive instead of silently vanishing (stale compile).
      if (window.StudioQuestWire) {
        window.StudioQuestWire.syncKindCompiles(
          currentGraph.nodes || [], currentGraph.edges || []);
        if (cEl) cEl.value = n.cond_0;
        if (oEl) oEl.value = n.on_complete;
      }
      scheduleLiveGraphValidation();
      scheduleGraphPersistence();
    }

    if (!n.cond_0) rebuildXrayExpressionsFromGuided();

    document.getElementById("qiTargetSmart")?.addEventListener("change", (ev) => {
      const smartId = (ev.target?.value || "").trim();
      const locInfo = locs.find((l) => l.id === smartId);
      if (locInfo && Array.isArray(locInfo.coords) && locInfo.coords.length === 3) {
        const xEl = document.getElementById("qiSpawnX");
        const yEl = document.getElementById("qiSpawnY");
        const zEl = document.getElementById("qiSpawnZ");
        if (xEl) xEl.value = String(locInfo.coords[0]);
        if (yEl) yEl.value = String(locInfo.coords[1]);
        if (zEl) zEl.value = String(locInfo.coords[2]);
        n.spawn_x = locInfo.coords[0];
        n.spawn_y = locInfo.coords[1];
        n.spawn_z = locInfo.coords[2];
        n.spawn_level = locInfo.level || "l01_escape";
      }
    });
    ["qiArchetype", "qiGiverId", "qiTargetSmart", "qiItemSec", "qiRewardMoney", "qiRewardFaction", "qiRewardGoodwill", "qiRewardStash"].forEach((id) => {
      document.getElementById(id)?.addEventListener("input", rebuildXrayExpressionsFromGuided);
      document.getElementById(id)?.addEventListener("change", rebuildXrayExpressionsFromGuided);
    });

    function applyQuestTemplateById(selId) {
      if (!selId) return;
      const tpl = templates.find((t) => t.id === selId);
      if (!tpl) return;
      n._appliedTplId = tpl.id;
      n.archetype = tpl.archetype || "fetch_return";
      n.giver_id = tpl.giver_id || "esc_2_12_stalker_wolf";
      n.target_smart = tpl.target_smart || "esc_smart_terrain_7_11";
      n.item_section = tpl.item_section || "quest_case_01";
      n.item_mesh = tpl.item_mesh || n.item_mesh || "";
      n.reward_money = tpl.reward_money || "4500:6000";
      n.reward_faction = tpl.reward_faction || "stalker";
      n.reward_goodwill = tpl.reward_goodwill ?? 50;
      n.reward_stash = tpl.reward_stash !== undefined ? tpl.reward_stash : true;
      n.title_en = tpl.title_en || tpl.name_en || n.title_en;
      n.title_text = n.title_en;
      n.title = n.title_en;
      n.descr_en = tpl.descr_en || n.descr_en;
      n.descr_text = n.descr_en;
      n.cond_0 = "";
      renderBlueprintGraph();
      selectBlueprintNode(n);
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent = `Applied template: ${tpl.name_en || tpl.label_en || tpl.id}`;
    }

    document.getElementById("btnApplyQuestTpl")?.addEventListener("click", () => {
      const selId = document.getElementById("qiTemplateSelect")?.value;
      if (!selId) {
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent = "Please select a template from the dropdown first, then click Apply.";
        return;
      }
      pushGraphUndoState(`Apply Template ${selId}`);
      applyQuestTemplateById(selId);
    });

    document.getElementById("btnSaveCustomTpl")?.addEventListener("click", async () => {
      const customName = (document.getElementById("qiCustomTplName")?.value || document.getElementById("qiTitleEn")?.value || "Custom Template").trim();
      const payload = {
        name_en: customName,
        archetype: document.getElementById("qiArchetype")?.value || "fetch_return",
        giver_id: document.getElementById("qiGiverId")?.value || "",
        target_smart: document.getElementById("qiTargetSmart")?.value || "",
        item_section: document.getElementById("qiItemSec")?.value || "",
        reward_money: document.getElementById("qiRewardMoney")?.value || "4500:6000",
        reward_faction: document.getElementById("qiRewardFaction")?.value || "stalker",
        reward_goodwill: parseInt(document.getElementById("qiRewardGoodwill")?.value || "50", 10) || 50,
        reward_stash: Boolean(document.getElementById("qiRewardStash")?.checked),
        title_en: document.getElementById("qiTitleEn")?.value || "",
        descr_en: document.getElementById("qiDescrEn")?.value || "",
        target_functor: document.getElementById("qiTarget")?.value || "",
        cond: document.getElementById("qiCond0")?.value || "",
        on_complete: document.getElementById("qiOnComplete")?.value || "",
      };
      const msgEl = document.getElementById("qiSaveMsg");
      try {
        await window.studioFetchJson("/api/quests/save_template", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (e) {
        // Paket AL: was silent on ok:false and an unhandled
        // rejection on network failure.
        if (msgEl) msgEl.textContent =
          `Template NOT saved: ${(e && e.message) || e}`;
        return;
      }
      cachedQuestPresets = null;
      _questPresetsPromise = null;
      await selectBlueprintNode(n);
      const msgEl2 = document.getElementById("qiSaveMsg");
      if (msgEl2) msgEl2.textContent = `Saved reusable template: "${customName}"!`;
    });

    document.getElementById("btnPreviewQuestItemOgf")?.addEventListener("click", async () => {
      const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const itemInfo = items.find((i) => i.id === itemSec);
      const ogfPath = (itemInfo?.mesh || n.item_mesh || "dynamics/equipments/quest/box_black.ogf").replace(/\\/g, "/");
      if (typeof window.switchTab === "function") window.switchTab("ogf");
      setTimeout(() => {
        if (typeof window.loadOgfModel === "function") window.loadOgfModel(ogfPath);
      }, 120);
    });

    document.getElementById("btnSpawnQuestItem3D")?.addEventListener("click", async () => {
      const smartId = (document.getElementById("qiTargetSmart")?.value || "esc_smart_terrain_7_11").trim();
      const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const locInfo = locs.find((l) => l.id === smartId) || { level: window.currentLevel || "l01_escape", coords: [112.5, -7.2, -16.0] };
      const itemInfo = items.find((i) => i.id === itemSec) || { mesh: n.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf" };
      const sx = parseFloat(document.getElementById("qiSpawnX")?.value ?? String(locInfo.coords[0]));
      const sy = parseFloat(document.getElementById("qiSpawnY")?.value ?? String(locInfo.coords[1]));
      const sz = parseFloat(document.getElementById("qiSpawnZ")?.value ?? String(locInfo.coords[2]));
      const targetLevel = n.spawn_level || locInfo.level || window.currentLevel || "l01_escape";

      let d;
      try {
        d = await window.studioFetchJson("/api/placement/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          op: "place",
          level: targetLevel,
          section: itemSec,
          name: `${n.id || "quest"}_${itemSec}`,
          category: "item",
          x: Number.isFinite(sx) ? sx : 112.5,
          y: Number.isFinite(sy) ? sy : -7.2,
          z: Number.isFinite(sz) ? sz : -16.0,
          snap_to_ai_y: true,
          mesh: itemInfo.mesh,
        }),
        });
      } catch (e) {
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent =
          `Quest item NOT spawned: ${(e && e.message) || e}`;
        (window.showStudioToast || console.error)(
          `Quest item '${itemSec}' was not spawned: ` +
          `${(e && e.message) || e}`, true);
        return;
      }
      const msgEl = document.getElementById("qiSaveMsg");
      if (d && d.object) {
        n.spawn_x = d.object.x;
        n.spawn_y = d.object.y;
        n.spawn_z = d.object.z;
        n.spawn_lvid = d.object.lvid;
        n.spawn_gvid = d.object.gvid;
        n.spawn_level = d.object.level;
        const xEl = document.getElementById("qiSpawnX");
        const yEl = document.getElementById("qiSpawnY");
        const zEl = document.getElementById("qiSpawnZ");
        const bEl = document.getElementById("qiSpawnLvGvBadge");
        if (xEl) xEl.value = String(d.object.x);
        if (yEl) yEl.value = String(d.object.y);
        if (zEl) zEl.value = String(d.object.z);
        if (bEl) bEl.textContent = `LVID ${d.object.lvid} | GVID ${d.object.gvid}`;
        window.placedStudioObjects = d.objects || [];
        window.selectedStudioObjectId = d.object.id;
        window.recordPlacedObjectHistory?.(`Place quest item '${itemSec}'`);
        if (typeof window.renderPlaced3DObjectsOnMap === "function") window.renderPlaced3DObjectsOnMap();
        const notice = `Spawned "${itemSec}" on ${d.object.level} at (${d.object.x}, ${d.object.y}, ${d.object.z}) [LVID ${d.object.lvid}, GVID ${d.object.gvid}]!`;
        if (msgEl) msgEl.textContent = notice;
        (window.showStudioToast || console.log)(notice, false);
      } else if (msgEl) {
        msgEl.textContent =
          "Quest item NOT spawned: backend returned no object.";
      }
    });

    document.getElementById("btnPickQuestPos3D")?.addEventListener("click", () => {
      const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const itemInfo = items.find((i) => i.id === itemSec) || { mesh: n.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf" };
      window.startQuest3DPickMode?.(n, itemSec, itemInfo.mesh);
    });

    document.getElementById("btnExportThisQuestZip")?.addEventListener("click", () => {
      window.exportSingleQuestMo2Zip?.(n);
    });

    document.getElementById("btnOpenInspectorQuestGuide")?.addEventListener("click", () => {
      window.toggleQuestLogicGuideModal?.();
    });

    body.querySelectorAll(".bp-unlink-pill").forEach((pill) => pill.addEventListener("click", () => disconnectBlueprintEdge(n.id, pill.dataset.target, pill.dataset.pinType || null)));
    document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
      const targetId = document.getElementById("qiNextQuestSelect")?.value;
      const pinType = document.getElementById("qiLinkPinType")?.value || "event";
      if (targetId) connectBlueprintNodes(n.id, targetId, pinType);
    });

    document.getElementById("qiBoundObject")?.addEventListener("change", (ev) => {
      const val = ev.target.value || "";
      pushGraphUndoState(val ? `Bind ${n.id} to ${val}` : `Unbind ${n.id}`);
      if (!val) {
        applyQuestBinding(n, null, null, null);
      } else {
        const [kind, ...rest] = val.split(":");
        const refId = rest.join(":");
        const obj = kind === "placed"
          ? (window.placedStudioObjects || []).find((o) => o.id === refId) || null
          : (Array.isArray(window.currentSpawns) ? window.currentSpawns : [])
              .find((sp) => (sp.entity_name || sp.name) === refId) || null;
        // Fill the guided field that matches the object type, then
        // regenerate target/condlist from it (single source of truth).
        const res = applyQuestBinding(n, kind, refId, obj);
        const elId = { target_smart: "qiTargetSmart",
                       item_section: "qiItemSec",
                       giver_id: "qiGiverId" }[res.guidedField];
        const el = elId && document.getElementById(elId);
        if (el) el.value = n[res.guidedField];
        rebuildXrayExpressionsFromGuided();
      }
      const st = document.getElementById("qiBoundStatus");
      if (st) st.textContent = n.bound_object_id
        ? `Bound: ${(n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id}`
        : "";
      renderBlueprintGraph();
      scheduleLiveGraphValidation();
    });

    ["qiTarget", "qiCond0", "qiOnComplete"].forEach((id) => {
      document.getElementById(id)?.addEventListener("input", () => {
        n.target_functor = document.getElementById("qiTarget")?.value || "";
        n.cond_0 = document.getElementById("qiCond0")?.value || "";
        n.on_complete = document.getElementById("qiOnComplete")?.value || "";
        scheduleLiveGraphValidation();
        scheduleGraphPersistence();
      });
    });

    document.getElementById("btnSaveQuestNode")?.addEventListener("click", async () => {
      if (!renameGraphNode(
          n, document.getElementById("qiNodeId").value.trim())) {
        return;
      }
      n.title_en = document.getElementById("qiTitleEn").value;
      n.descr_en = document.getElementById("qiDescrEn").value;
      n.target_functor = document.getElementById("qiTarget").value;
      n.cond_0 = document.getElementById("qiCond0")?.value || "";
      n.on_complete = document.getElementById("qiOnComplete").value;

      const ltxBlock = `[${n.id}]\nicon = ${n.icon || "ui_inGame2_Put_v_pripyat"}\nstoryline = ${n.storyline ? "true" : "false"}\nprior = ${n.prior || 20}\ntitle = ${n.title_id || "st_" + n.id + "_title"}\ndescr = ${n.descr_id || "st_" + n.id + "_descr"}\ntarget = ${n.target_functor || "esc_smart_terrain_7_11"}\ncondlist_0 = ${n.cond_0 || "complete"}\non_complete = ${n.on_complete || "%=inc_faction_goodwill_to_actor(stalker:50)%"}\n`;

      let out;
      try {
        out = await window.studioFetchJson("/api/quests/save_node", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          quest_id: n.id,
          bound_object_id: n.bound_object_id || "",
          bound_ref: n.bound_ref || null,
          archetype: n.archetype || "",
          giver_id: n.giver_id || "",
          target_smart: n.target_smart || "",
          item_section: n.item_section || "",
          compiled_ltx: ltxBlock,
          strings_en: {
            [n.title_id || "st_" + n.id + "_title"]: n.title_en,
            [n.descr_id || "st_" + n.id + "_descr"]: n.descr_en,
          },
        }),
        });
      } catch (e) {
        // Paket AL: was a bare "Error" (no reason) on ok:false
        // and an unhandled rejection on network failure.
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent =
          `Quest node NOT saved to LTX/XML: ${(e && e.message) || e} ` +
          "(canvas edits stay; graph autosave is separate)";
        return;
      }
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent = "Saved to LTX & String-Table XML!";
      renderBlueprintGraph();
      renderQuestSidebarList();
    });
  }

  function renderLoadscreenTipsList() {
    const grid = document.getElementById("loadscreenTipsGrid");
    if (!grid) return;
    const q = (document.getElementById("qSearchInput")?.value || "").toLowerCase();
    const filtered = loadscreenTips.filter(
      (t) =>
        !q ||
        t.id.toLowerCase().includes(q) ||
        (t.eng || "").toLowerCase().includes(q) ||
        (t.rus || "").toLowerCase().includes(q)
    );
    grid.innerHTML = filtered
      .map(
        (t) => `
      <div class="tip-card" data-tid="${escapeHtml(t.id)}" style="background:#202326;border:1px solid #292d30;border-radius:6px;padding:10px 14px;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:12px;">
        <div style="flex:1;">
          <div style="font-weight:700;font-size:12px;color:#a9b287;margin-bottom:3px;">${escapeHtml(t.id)}</div>
          <div style="font-size:13px;color:#e9e7de;">${escapeHtml(t.eng)}</div>
          <div style="font-size:11px;color:#a3a49b;margin-top:2px;">RU: ${escapeHtml(t.rus)}</div>
        </div>
        <button class="btn" style="font-size:11px;padding:5px 10px;">Edit</button>
      </div>`
      )
      .join("");

    grid.querySelectorAll(".tip-card").forEach((el) => {
      el.addEventListener("click", () => {
        const tip = loadscreenTips.find((x) => x.id === el.dataset.tid);
        if (tip) inspectLoadscreenTip(tip);
      });
    });
  }

  function inspectLoadscreenTip(tip) {
    selectedTip = tip;
    const body = document.getElementById("qInspectorBody");
    if (!body) return;
    body.innerHTML = `
      <div style="font-size:11px;color:#a9b287;font-weight:700;">EDIT LOADSCREEN TIP (ui_st_loadscreen.xml)</div>
      <label style="font-size:12px;">String-ID (in <code>ui_st_loadscreen.xml</code>):
        <input type="text" id="lsTipId" class="search-box" value="${escapeHtml(tip.id)}" style="margin-top:4px;font-family:monospace;">
      </label>
      <label style="font-size:12px;">Loadscreen Text (ENG):
        <textarea id="lsTipEng" class="search-box" rows="5" style="margin-top:4px;font-family:inherit;">${escapeHtml(tip.eng)}</textarea>
      </label>
      <label style="font-size:12px;">Loadscreen Text (RUS):
        <textarea id="lsTipRus" class="search-box" rows="5" style="margin-top:4px;font-family:inherit;">${escapeHtml(tip.rus)}</textarea>
      </label>
      <button class="btn primary" id="btnSaveLsTip" style="padding:8px;font-weight:700;">Save Loadscreen Tip</button>
      <div id="lsSaveStatus" style="font-size:12px;color:#a9b287;"></div>
    `;

    document.getElementById("btnSaveLsTip")?.addEventListener("click", async () => {
      const idVal = document.getElementById("lsTipId").value.trim();
      const engVal = document.getElementById("lsTipEng").value.trim();
      const rusVal = document.getElementById("lsTipRus").value.trim();
      try {
        await window.studioFetchJson("/api/save_loadscreen_tip", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: idVal, eng: engVal, rus: rusVal }),
        });
      } catch (e) {
        // Paket AL: silent on ok:false, unhandled on network.
        const st = document.getElementById("lsSaveStatus");
        if (st) {
          st.style.color = "#d29a86";
          st.textContent =
            `Tip NOT saved: ${(e && e.message) || e}`;
        }
        return;
      }
      {
        tip.id = idVal;
        tip.eng = engVal;
        tip.rus = rusVal;
        if (!loadscreenTips.find((x) => x.id === idVal)) loadscreenTips.push(tip);
        renderLoadscreenTipsList();
        renderQuestSidebarList();
        const st = document.getElementById("lsSaveStatus");
        if (st) st.textContent = `Saved directly to ui_st_loadscreen.xml (${idVal})!`;
      }
    });
  }

  function wireQuestTabEvents() {
    const subStory = document.getElementById("qSubTabStory");
    const subDlgs = document.getElementById("qSubTabDialogs");
    const subTips = document.getElementById("qSubTabTips");
    const bpView = document.getElementById("bpViewport");
    const lsPanel = document.getElementById("loadscreenTipsPanel");
    const campBox = document.getElementById("qCampaignBox");

    function setSubMode(mode) {
      activeSubTab = mode;
      [subStory, subDlgs, subTips].forEach((b) => b?.classList.remove("primary"));
      if (mode === "story") subStory?.classList.add("primary");
      if (mode === "dialogs") subDlgs?.classList.add("primary");
      if (mode === "tips") subTips?.classList.add("primary");

      if (bpView) bpView.style.display = mode === "tips" ? "none" : "block";
      if (lsPanel) lsPanel.style.display = mode === "tips" ? "block" : "none";
      if (campBox) campBox.style.display = mode === "story" ? "block" : "none";
      renderQuestSidebarList();
      if (mode === "tips") renderLoadscreenTipsList();
      if (mode === "story") {
        if (currentGraph && currentGraph.is_dialog) {
          const cVal = document.getElementById("qCampaignSelect")?.value || "custom";
          if (cVal === "custom") loadCustomGraph();
          else loadCampaignGraph(cVal);
        } else if (selectedQuestNode) {
          selectBlueprintNode(selectedQuestNode);
        } else if (currentGraph && Array.isArray(currentGraph.nodes) && currentGraph.nodes.length) {
          selectBlueprintNode(currentGraph.nodes[0]);
        }
      }
    }

    subStory?.addEventListener("click", () => setSubMode("story"));
    subDlgs?.addEventListener("click", () => setSubMode("dialogs"));
    subTips?.addEventListener("click", () => setSubMode("tips"));

    document.getElementById("qCampaignSelect")?.addEventListener("change", (e) => {
      // Paket M: "custom" is the author's own graph, not a campaign file.
      if (e.target.value === "custom") loadCustomGraph();
      else if (e.target.value) loadCampaignGraph(e.target.value);
    });

    document.getElementById("btnResetGraph")?.addEventListener("click", () => {
      openGraphResetConfirm();
    });
    document.getElementById("btnGraphResetCancel")?.addEventListener("click", () => {
      closeGraphResetConfirm();
    });
    document.getElementById("btnGraphResetConfirm")?.addEventListener("click", () => {
      confirmGraphReset();
    });
    document.getElementById("qGraphResetModal")?.addEventListener("click", (e) => {
      if (e.target.id === "qGraphResetModal") closeGraphResetConfirm();
    });

    document.getElementById("qSearchInput")?.addEventListener("input", () => {
      renderQuestSidebarList();
      if (activeSubTab === "tips") renderLoadscreenTipsList();
    });

    document.getElementById("btnNewLoadscreenTip")?.addEventListener("click", () => {
      const nextNum = loadscreenTips.filter((t) => t.id.startsWith("ls_tip_")).length + 1;
      inspectLoadscreenTip({
        id: `ls_tip_${nextNum}`,
        eng: "New Stalker survival tip for Anomaly 1.5.3...",
      });
    });

    document.getElementById("qValidationBadge")?.addEventListener("click", () => {
      _validationPanelOpen = !_validationPanelOpen;
      const panel = document.getElementById("qValidationPanel");
      if (panel) panel.style.display = _validationPanelOpen ? "block" : "none";
      if (_validationPanelOpen) window.validateCurrentStudioGraph().catch(() => {});
    });

    // Paket K: one creation path for quest/condition/action nodes
    // (same collision-free placement, same undo snapshot).
    async function addBlueprintNode(kind = "quest") {
      if (!["quest", "condition", "action"].includes(kind)) return null;
      if (activeSubTab !== "story") {
        activeSubTab = "story";
        document.getElementById("qSubTabStory")?.click();
      }
      const kindLabel = kind === "quest" ? "Quest"
        : kind === "condition" ? "Condition" : "Action";
      pushGraphUndoState(`Add ${kindLabel} Node`);
      currentGraph.nodes = currentGraph.nodes || [];
      const idPrefix = `custom_${kind}_`;
      let suffix = currentGraph.nodes.length + 1;
      while (currentGraph.nodes.some((x) => x.id === idPrefix + suffix)) suffix++;
      const newId = idPrefix + suffix;

      // Find guaranteed collision-free (x, y) on the 24px grid near current viewport or selected node
      const vp = document.getElementById("bpViewport");
      let baseX = snapCoordToGrid((vp ? vp.scrollLeft : 0) + 48);
      let baseY = snapCoordToGrid((vp ? vp.scrollTop : 0) + 48);
      if (selectedQuestNode && typeof selectedQuestNode.x === "number" && typeof selectedQuestNode.y === "number") {
        baseX = snapCoordToGrid(selectedQuestNode.x + 312);
        baseY = snapCoordToGrid(selectedQuestNode.y);
      }
      const overlapsExisting = (tx, ty) =>
        (currentGraph.nodes || []).some(
          (existing) => Math.abs((existing.x || 0) - tx) < 276 && Math.abs((existing.y || 0) - ty) < 126
        );
      let candX = baseX;
      let candY = baseY;
      let step = 0;
      while (overlapsExisting(candX, candY) && step < 400) {
        step++;
        const col = step % 4;
        const row = Math.floor(step / 4);
        candX = snapCoordToGrid(48 + col * 312);
        candY = snapCoordToGrid(baseY + row * 144);
      }
      if (overlapsExisting(candX, candY)) {
        const maxY = Math.max(0, ...(currentGraph.nodes || []).map((n) => n.y || 0));
        candX = 48;
        candY = snapCoordToGrid(maxY + 144);
      }

      const newNode = kind === "condition" ? {
        id: newId,
        node_kind: "condition",
        condition_expr: "{=actor_has_item(medkit)}",
        title_en: "Condition (" + newId + ")",
        title: "Condition (" + newId + ")",
        descr_en: "Condlist gate — compiles into the wired quest cond_0.",
        custom: true,
        compiled_into: [],
        x: candX,
        y: candY,
      } : kind === "action" ? {
        id: newId,
        node_kind: "action",
        action_expr: "%=reward_random_money(1000:2000)%",
        title_en: "Action (" + newId + ")",
        title: "Action (" + newId + ")",
        descr_en: "Effect list — compiles into the wired quest on_complete/on_init.",
        custom: true,
        compiled_into: [],
        x: candX,
        y: candY,
      } : {
        id: newId,
        title_id: "st_" + newId + "_title",
        descr_id: "st_" + newId + "_descr",
        title_en: "New Custom Anomaly Task (" + newId + ")",
        descr_en: "Retrieve the target item or complete the objective in the Zone.",
        storyline: false,
        custom: true,
        prior: 25,
        target_functor: "general_fetch_task",
        on_complete: "%=inc_faction_goodwill_to_actor(stalker:50)%",
        x: candX,
        y: candY,
      };
      currentGraph.nodes.push(newNode);
      renderBlueprintGraph();
      renderQuestSidebarList();
      await selectBlueprintNode(newNode);
      const createdEl = document.querySelector(`#bpNodesContainer .bp-node[data-nid="${newId}"]`);
      if (createdEl && typeof createdEl.scrollIntoView === "function") {
        createdEl.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
      }
      (window.showStudioToast || console.log)(`Created new ${kindLabel} Node "${newId}" at (${candX}, ${candY})`, false);
      return newNode;
    }
    window.addBlueprintNode = addBlueprintNode;
    window.getCurrentQuestGraph = () => currentGraph;
    document.getElementById("btnAddQuestNode")?.addEventListener("click", () => addBlueprintNode("quest"));
    document.getElementById("btnAddConditionNode")?.addEventListener("click", () => addBlueprintNode("condition"));
    document.getElementById("btnAddActionNode")?.addEventListener("click", () => addBlueprintNode("action"));

    document.getElementById("btnAutoLayoutGraph")?.addEventListener("click", () => {
      const nextMode = currentLayoutMode === "serpentine" ? "tree" : "serpentine";
      pushGraphUndoState(`Auto-Layout (${currentLayoutMode === "serpentine" ? "S-Curve Flow" : "Left->Right Tree"})`);
      currentLayoutMode = nextMode;
      window.computeHierarchicalGraphLayout(currentGraph.nodes || [], currentGraph.edges || [], currentLayoutMode, snapCoordToGrid);
      renderBlueprintGraph();
      syncGraphUndoButtons();
      (window.showStudioToast || console.log)(
        currentLayoutMode === "tree"
          ? "Applied Left->Right Tree Layout (Ctrl+Z or Undo to revert)"
          : "Applied Compact S-Curve Flow Layout (Ctrl+Z or Undo to revert)"
      );
    });

    document.getElementById("btnSnapAllNodesToGrid")?.addEventListener("click", () => {
      pushGraphUndoState("Align Nodes to 24px Grid");
      (currentGraph.nodes || []).forEach((n) => {
        n.x = window.snapCoordToGrid(n.x || 48);
        n.y = window.snapCoordToGrid(n.y || 48);
      });
      renderBlueprintGraph();
      syncGraphUndoButtons();
      (window.showStudioToast || console.log)("All node bubbles aligned to 24px grid (Ctrl+Z to undo)");
    });

    document.getElementById("btnGraphUndo")?.addEventListener("click", () => {
      window.triggerStudioUndo?.();
    });
    document.getElementById("btnGraphRedo")?.addEventListener("click", () => {
      window.triggerStudioRedo?.();
    });

    window.exportSingleQuestMo2Zip = async function (questNode) {
      const qn = questNode || selectedQuestNode || (currentGraph.nodes && currentGraph.nodes[0]);
      if (!qn) {
        (window.showStudioToast || console.log)("Please select a quest node first.", true);
        return null;
      }
      if (window.StudioQuestWire &&
          window.StudioQuestWire.isKindNode(qn)) {
        (window.showStudioToast || console.log)(
          `"${qn.id}" is a ${window.StudioQuestWire.nodeKind(qn)} node — it compiles into quest fields and has no task to export. Select the wired quest instead.`, true);
        return null;
      }
      // Read live Inspector inputs if currently open for this node
      const liveId = (document.getElementById("qiNodeId")?.value || qn.id || "custom_quest").trim();
      const liveTitleEn = document.getElementById("qiTitleEn")?.value ?? (qn.title_en || qn.title_text || qn.title || liveId);
      const liveDescrEn = document.getElementById("qiDescrEn")?.value ?? (qn.descr_en || qn.descr_text || "");
      const liveTarget = document.getElementById("qiTarget")?.value ?? (qn.target_functor || "esc_smart_terrain_7_11");
      const liveCond0 = document.getElementById("qiCond0")?.value ?? (qn.cond_0 || "complete");
      const liveOnComp = document.getElementById("qiOnComplete")?.value ?? (qn.on_complete || "%=reward_random_money(4500:6000)%");

      const safeModName = `MO2_Quest_${liveId.replace(/[^A-Za-z0-9_\-]+/g, "_")}`;
      const buildPayload = (v) => ({
        mod_name: v.modName,
        version: v.version,
        author: v.author,
        description: `Standalone S.T.A.L.K.E.R. Anomaly 1.5.3 Quest Addon: ${liveTitleEn} (${liveId})`,
        single_quest_id: liveId,
        single_quest_node: {
          id: liveId,
          title: qn.title_id || `st_${liveId}_title`,
          title_text: liveTitleEn,
          descr: qn.descr_id || `st_${liveId}_descr`,
          descr_text: liveDescrEn,
          icon: qn.icon || "ui_inGame2_Put_v_pripyat",
          prior: qn.prior || 25,
          storyline: Boolean(qn.storyline),
          target_functor: liveTarget,
          status_functor: qn.status_functor || "fetch_task_Need_return",
          condlist_0: liveCond0,
          on_init: qn.on_init || "",
          on_complete: liveOnComp,
          on_fail: qn.on_fail || "",
        },
      });
      const onExported = (out, warnings) => {
        const msg = `Exported MO2/ModDB .zip: ${out.zip_filename} (${out.size_bytes} bytes, saved in exports/${out.zip_filename})`
          + (warnings.length ? ` Warnings: ${warnings.join("; ")}` : "");
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent = msg;
      };
      // Paket AJ: name/version/author editable in the shared
      // mod-archive panel (live filename preview + validation)
      // instead of hardcoded 1.0.0/EternalPain. QA automation
      // keeps the direct path with the previous defaults.
      if (!new URLSearchParams(window.location.search).get("qa_auto")
          && typeof window.openSingleQuestExportPanel === "function") {
        window.openSingleQuestExportPanel({
          questId: liveId, modName: safeModName,
          buildPayload, onExported,
        });
        return { ok: true, panel: true };
      }
      let out;
      try {
        const res = await fetch("/api/quests/export_mod", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(buildPayload({
            modName: safeModName, version: "1.0.0",
            author: "EternalPain",
          })),
        });
        out = await res.json().catch(() => ({}));
        if (!res.ok || !out.ok || !out.download_url) {
          throw new Error(out.error || `HTTP ${res.status}`);
        }
      } catch (err) {
        const msg = `Single-quest export failed: ${err.message || err}. `
          + "Nothing was downloaded.";
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent = msg;
        (window.showStudioToast || console.error)(msg, true);
        return { ok: false, error: String(err.message || err) };
      }
      const warnings = Array.isArray(out.warnings) ? out.warnings : [];
      onExported(out, warnings);
      (window.showStudioToast || console.log)(
        `Exported MO2/ModDB .zip: ${out.zip_filename}`,
        warnings.length > 0);
      return out;
    };

    window.startQuest3DPickMode = function (questNode, itemSection, itemMesh) {
      const qn = questNode || selectedQuestNode;
      if (!qn) return;
      window.quest3DPickState = {
        active: true,
        questNode: qn,
        questId: qn.id || "custom_quest",
        itemSection: itemSection || qn.item_section || "quest_case_01",
        itemMesh: itemMesh || qn.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf",
      };
      if (typeof window.switchTab === "function") window.switchTab("map");

      let banner = document.getElementById("quest3DPickBanner");
      if (!banner) {
        banner = document.createElement("div");
        banner.id = "quest3DPickBanner";
        banner.style.cssText =
          "position:fixed;top:52px;left:50%;transform:translateX(-50%);z-index:9500;background:#202326;border:2px solid #d6a055;border-radius:8px;padding:8px 16px;color:#d6a055;font-size:12px;font-weight:700;display:flex;align-items:center;gap:12px;box-shadow:0 10px 30px rgba(0,0,0,0.85);";
        document.body.appendChild(banner);
      }
      banner.style.display = "flex";
      banner.innerHTML = `
        <span>QUEST TARGET PICK MODE: Click anywhere on the 3D Terrain to spawn <code>${escapeHtml(window.quest3DPickState.itemSection)}</code> &amp; capture X, Y, Z, LVID, GVID for Quest <code>${escapeHtml(window.quest3DPickState.questId)}</code></span>
        <button class="btn" id="btnCancelQuest3DPick" style="padding:3px 9px;font-size:11px;border-color:#d29a86;color:#d29a86;">Cancel (Esc)</button>
      `;
      document.getElementById("btnCancelQuest3DPick")?.addEventListener("click", () => {
        window.quest3DPickState = null;
        banner.style.display = "none";
      });
    };

    window.completeQuest3DPickAtPoint = async function (pt) {
      const st = window.quest3DPickState;
      if (!st || !st.active || !pt) return false;
      const lvl = window.currentLevel || "l01_escape";
      let d;
      try {
        d = await window.studioFetchJson("/api/placement/action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            op: "place",
            level: lvl,
            section: st.itemSection,
            name: `${st.questId}_${st.itemSection}`,
            category: "item",
            x: Number(pt.x.toFixed(2)),
            y: Number(pt.y.toFixed(2)),
            z: Number(pt.z.toFixed(2)),
            snap_to_ai_y: true,
            mesh: st.itemMesh,
          }),
        });
      } catch (e) {
        // Paket AO: network failure was an unhandled rejection --
        // the banner kept saying "click terrain" with no error and
        // no hint the pick never happened.  Pick stays active so
        // the next terrain click retries (same as the ok:false path).
        const bannerErr = document.getElementById("quest3DPickBanner");
        if (bannerErr) {
          bannerErr.innerHTML = `
            <span style="color:#d29a86;">Pick failed: ${escapeHtml(String((e && e.message) || e))} — nothing was placed; click terrain to retry.</span>
            <button class="btn" id="btnCancelQuest3DPickErr" style="padding:3px 9px;font-size:11px;border-color:#d29a86;color:#d29a86;">Cancel (Esc)</button>
          `;
          document.getElementById("btnCancelQuest3DPickErr")?.addEventListener("click", () => {
            window.quest3DPickState = null;
            bannerErr.style.display = "none";
          });
        }
        window.showStudioToast?.(
          `Quest 3D pick failed: ${(e && e.message) || e}`
          + " -- nothing was placed.", true);
        return false;
      }
      if (!(d && d.ok && d.object)) {
        const bannerErr = document.getElementById("quest3DPickBanner");
        if (bannerErr) {
          bannerErr.innerHTML = `
            <span style="color:#d29a86;">Pick failed: ${escapeHtml(window.studioBackendError(d))} — click terrain to retry.</span>
            <button class="btn" id="btnCancelQuest3DPickErr" style="padding:3px 9px;font-size:11px;border-color:#d29a86;color:#d29a86;">Cancel (Esc)</button>
          `;
          document.getElementById("btnCancelQuest3DPickErr")?.addEventListener("click", () => {
            window.quest3DPickState = null;
            bannerErr.style.display = "none";
          });
        }
        window.showStudioToast?.(`Quest 3D pick failed: ${window.studioBackendError(d)}`, true);
        return false;
      }
      if (d && d.ok && d.object) {
        st.questNode.spawn_x = d.object.x;
        st.questNode.spawn_y = d.object.y;
        st.questNode.spawn_z = d.object.z;
        st.questNode.spawn_lvid = d.object.lvid;
        st.questNode.spawn_gvid = d.object.gvid;
        st.questNode.spawn_level = d.object.level;
        window.placedStudioObjects = d.objects || [];
        window.selectedStudioObjectId = d.object.id;
        window.selectedStudioObjectIds = [d.object.id];
        window.recordPlacedObjectHistory?.(`Place quest item '${st.itemSection}'`);
        if (st.questNode && typeof window.bindQuestNodeToObject === "function") {
          window.bindQuestNodeToObject(st.questNode.id, "placed", d.object.id, d.object);
        }
        if (typeof window.renderPlaced3DObjectsOnMap === "function") window.renderPlaced3DObjectsOnMap();
        window.renderPlacedList?.();
      }
      const banner = document.getElementById("quest3DPickBanner");
      if (banner) {
        banner.innerHTML = `
          <span style="color:#a9b287;">Picked 3D Position (${d?.object?.x ?? pt.x.toFixed(2)}, ${d?.object?.y ?? pt.y.toFixed(2)}, ${d?.object?.z ?? pt.z.toFixed(2)}) [LVID ${d?.object?.lvid ?? 0} | GVID ${d?.object?.gvid ?? 0}] for <code>${escapeHtml(st.questId)}</code>!</span>
          <button class="btn primary" id="btnReturnToQuestFrom3D" style="padding:4px 10px;font-size:11px;">Return to Quest Builder</button>
        `;
        document.getElementById("btnReturnToQuestFrom3D")?.addEventListener("click", () => {
          banner.style.display = "none";
          window.quest3DPickState = null;
          if (typeof window.switchTab === "function") window.switchTab("quests");
          if (st.questNode) selectBlueprintNode(st.questNode);
        });
      }
      if (st.questNode && selectedQuestNode && selectedQuestNode.id === st.questNode.id) {
        const xEl = document.getElementById("qiSpawnX");
        const yEl = document.getElementById("qiSpawnY");
        const zEl = document.getElementById("qiSpawnZ");
        const bEl = document.getElementById("qiSpawnLvGvBadge");
        if (xEl && d?.object) xEl.value = String(d.object.x);
        if (yEl && d?.object) yEl.value = String(d.object.y);
        if (zEl && d?.object) zEl.value = String(d.object.z);
        if (bEl && d?.object) bEl.textContent = `LVID ${d.object.lvid} | GVID ${d.object.gvid}`;
      }
      window.quest3DPickState = null;
      if (typeof window.hideStudio3DGhostPreview === 'function') window.hideStudio3DGhostPreview();
      return true;
    };

    window.toggleQuestLogicGuideModal = function () {
      let gm = document.getElementById("questLogicGuideModal");
      if (!gm) {
        gm = document.createElement("div");
        gm.id = "questLogicGuideModal";
        gm.style.cssText =
          "display:none;position:fixed;inset:0;z-index:9800;background:rgba(4,8,16,0.86);align-items:center;justify-content:center;padding:24px;";
        gm.innerHTML = `
          <div style="background:#202326;border:1.5px solid #51583b;border-radius:10px;max-width:960px;width:100%;max-height:88vh;display:flex;flex-direction:column;color:#e9e7de;box-shadow:0 24px 60px rgba(0,0,0,0.9);">
            <div style="display:flex;justify-content:space-between;align-items:center;padding:14px 20px;border-bottom:1px solid #303438;background:#1d2123;border-radius:10px 10px 0 0;">
              <div>
                <h3 style="margin:0;color:#a9b287;font-size:16px;">S.T.A.L.K.E.R. Anomaly 1.5.3 — Quest Logic, Section Fields &amp; Condlist Command Guide</h3>
                <div style="font-size:11px;color:#a3a49b;margin-top:2px;">Complete reference for Task Sections (tm_*.ltx), Condlist Syntax, Preconditions (=func), Effects (%=func%), and Console Commands</div>
              </div>
              <div style="display:flex;gap:8px;align-items:center;">
                <input type="text" id="inpQuestGuideFilter" class="search-box" placeholder="Filter commands (e.g. reward, item, squad, smart, condlist)..." style="width:260px;font-size:11.5px;padding:5px 9px;">
                <button class="btn" id="btnCloseQuestLogicGuide" style="padding:5px 12px;font-weight:700;">Close (Esc)</button>
              </div>
            </div>
            <div id="questGuideContentBody" style="padding:18px 22px;overflow-y:auto;display:flex;flex-direction:column;gap:16px;font-size:12px;line-height:1.55;">
              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#8ab8b8;font-size:13.5px;">1. Anatomy of an Anomaly 1.5.3 Task Section (<code>gamedata/configs/misc/task/tm_*.ltx</code>)</h4>
                <pre style="background:#202326;border:1px solid #303438;padding:10px;border-radius:6px;color:#a9c8c4;font-size:11px;overflow-x:auto;margin:0 0 8px 0;">[esc_wolf_carpark_box_task]
icon                  = ui_inGame2_Put_v_pripyat       ; PDA task icon from ui_ingame2_common.xml
storyline             = false                          ; true = Golden Main Storyline Quest, false = Side / Task Quest
prior                 = 25                             ; PDA sorting priority (higher priority appears first)
title                 = st_esc_wolf_carpark_box_title  ; String ID in configs/text/eng/*.xml (or functor)
descr                 = st_esc_wolf_carpark_box_descr  ; Briefing description String ID in configs/text/eng/*.xml
target                = {=actor_has_item(quest_case_01)} esc_2_12_stalker_wolf, esc_smart_terrain_7_11
condlist_0            = {=actor_has_item(quest_case_01) =talking_to_actor(esc_2_12_stalker_wolf)} complete
on_init               = %=create_squad(esc_bandit_carpark_squad:esc_smart_terrain_7_11)%
on_complete           = %=remove_item(quest_case_01) =reward_random_money(4500:6000) =reward_stash(true) =inc_faction_goodwill_to_actor(stalker:50)% +esc_wolf_carpark_box_task_done
on_fail               = %-esc_wolf_carpark_box_task_active%</pre>
                <div style="color:#bdbcb2;font-size:11.5px;">
                  <b>How <code>target</code> works:</b> Dynamic condlist evaluated every frame for the yellow PDA map marker. In the example above, while the player does <i>not</i> yet have <code>quest_case_01</code>, the PDA marker points to <code>esc_smart_terrain_7_11</code> (Carpark). As soon as the player picks up <code>quest_case_01</code>, <code>{=actor_has_item(quest_case_01)}</code> becomes true and the PDA marker automatically switches to Wolf (<code>esc_2_12_stalker_wolf</code>)!
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#c58a3a;font-size:13.5px;">2. X-Ray Condlist Syntax Rules (Conditions vs. Effects)</h4>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
                  <div style="background:#1a1e20;border:1px solid #303438;border-radius:6px;padding:9px;">
                    <div style="font-weight:700;color:#a9b287;margin-bottom:4px;">Curly Braces <code>{ ... }</code> = Preconditions (Checks)</div>
                    <div>• <code>{+info_id}</code> : True if Info Portion <code>info_id</code> is active</div>
                    <div>• <code>{-info_id}</code> : True if Info Portion <code>info_id</code> is NOT active</div>
                    <div>• <code>{=func(arg1:arg2)}</code> : True if Lua function in <code>xr_conditions.script</code> returns <code>true</code></div>
                    <div>• <code>{!func(arg1:arg2)}</code> : True if Lua function returns <code>false</code> (negated)</div>
                  </div>
                  <div style="background:#1a1e20;border:1px solid #303438;border-radius:6px;padding:9px;">
                    <div style="font-weight:700;color:#8ab8b8;margin-bottom:4px;">Percent Signs <code>% ... %</code> = Effects (Actions)</div>
                    <div>• <code>%+info_id%</code> or <code>+info_id</code> : Grants Info Portion <code>info_id</code> (unlocks next quests/dialogs)</div>
                    <div>• <code>%-info_id%</code> : Removes / disables Info Portion <code>info_id</code></div>
                    <div>• <code>%=func(arg1:arg2)%</code> : Executes Lua action in <code>xr_effects.script</code></div>
                    <div>• Outcomes in <code>condlist_0</code>: <code>complete</code>, <code>fail</code>, <code>reversed</code>, or <code>nil</code></div>
                  </div>
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#a9b287;font-size:13.5px;">3. Essential Preconditions (<code>xr_conditions.script</code> — use inside <code>{ ... }</code>) — Click any Snippet to Copy</h4>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                  <div class="qguide-cmd" data-snippet="{=actor_has_item(quest_case_01)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=actor_has_item(section)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the player carries the specified item section in their inventory.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{=talking_to_actor(esc_2_12_stalker_wolf)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=talking_to_actor(story_id)</code>
                    <div style="font-size:11px;color:#a3a49b;">True while the player is in dialogue with the NPC matching <code>story_id</code>.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{!squad_exist(esc_smart_terrain_7_11)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">!squad_exist(smart_or_squad_id)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the target squad or smart terrain population has been eliminated.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{=dist_to_smart_terrain_le(esc_smart_terrain_7_11:25)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=dist_to_smart_terrain_le(smart:meters)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the player is within <code>meters</code> of the Smart Terrain center (Recon tasks).</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{=actor_on_level(l01_escape)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=actor_on_level(level_name)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the player is currently on the specified level (e.g. <code>l01_escape</code>).</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{+my_previous_quest_done}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">+info_portion_id</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the specified Info Portion has been granted (used for OUT-&gt;IN quest chains).</div>
                  </div>
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#a9b287;font-size:13.5px;">4. Essential Effects &amp; Rewards (<code>xr_effects.script</code> — use inside <code>%= ... %</code> in <code>on_init</code> / <code>on_complete</code>)</h4>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                  <div class="qguide-cmd" data-snippet="%=reward_random_money(4500:6000)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=reward_random_money(min:max)</code>
                    <div style="font-size:11px;color:#a3a49b;">Transfers a random Ruble reward between <code>min</code> and <code>max</code> to the player with PDA notification.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=reward_item(medkit_army)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=reward_item(section)</code>
                    <div style="font-size:11px;color:#a3a49b;">Spawns the given item section directly into the player's inventory as a reward.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=remove_item(quest_case_01)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=remove_item(section)</code>
                    <div style="font-size:11px;color:#a3a49b;">Removes the quest item from the player's inventory when handing it over to the Quest Giver.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=reward_stash(true)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=reward_stash(true)</code>
                    <div style="font-size:11px;color:#a3a49b;">Reveals a random loot stash on the player's PDA map via <code>treasure_manager</code>.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=inc_faction_goodwill_to_actor(stalker:50)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=inc_faction_goodwill_to_actor(faction:delta)</code>
                    <div style="font-size:11px;color:#a3a49b;">Increases reputation with <code>stalker</code>, <code>dolg</code>, <code>freedom</code>, <code>ecolog</code>, <code>csky</code>, <code>killer</code>, <code>army</code>, or <code>bandit</code>.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=create_squad(esc_bandit_carpark_squad:esc_smart_terrain_7_11)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=create_squad(squad_sec:smart_terrain)</code>
                    <div style="font-size:11px;color:#a3a49b;">Spawns an A-Life NPC/mutant squad at the target Smart Terrain (ideal in <code>on_init</code>).</div>
                  </div>
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#8ab8b8;font-size:13.5px;">5. Studio <code>SDK&gt;</code> Bottom Console Commands &amp; Sharing as MO2 / ModDB <code>.zip</code></h4>
                <div style="font-size:11.5px;color:#bdbcb2;display:flex;flex-direction:column;gap:4px;">
                  <div>• <code>quest.validate</code> — Runs full DAG cycle &amp; softlock verification across the active campaign graph.</div>
                  <div>• <code>quest.complete &lt;quest_id&gt;</code> / <code>quest.abandon &lt;quest_id&gt;</code> / <code>quest.reset &lt;quest_id&gt;</code> — Simulates quest state transitions in the Studio runtime.</div>
                  <div>• <code>vfs.reload</code> — Hot-reloads all modified LTX/XML/OGF assets and clears the VFS cache without restarting.</div>
                  <div>• <b>Sharing a Single Quest or Campaign (Mod Organizer 2 / ModDB):</b> Click <b>Export Selected Quest (.zip)</b> in the top toolbar (or <b>Export Quest as MO2 .zip</b> at the bottom of the Quest Inspector). It packages <code>gamedata/configs/misc/task/...</code>, English &amp; Russian string tables, 3D spawns, <code>meta.ini</code>, and <code>README_ModDB.txt</code> into a ready-to-install <code>.zip</code> in <code>exports/</code> and downloads it immediately.</div>
                </div>
              </div>
            </div>
          </div>
        `;
        document.body.appendChild(gm);

        document.getElementById("btnCloseQuestLogicGuide")?.addEventListener("click", () => {
          gm.style.display = "none";
        });
        gm.addEventListener("click", (ev) => {
          if (ev.target === gm) gm.style.display = "none";
        });
        document.getElementById("inpQuestGuideFilter")?.addEventListener("input", (ev) => {
          const q = (ev.target.value || "").toLowerCase().trim();
          gm.querySelectorAll(".qguide-cmd, .qguide-sec").forEach((el) => {
            if (el.classList.contains("qguide-cmd")) {
              el.style.display = !q || el.textContent.toLowerCase().includes(q) ? "block" : "none";
            }
          });
        });
        gm.querySelectorAll(".qguide-cmd").forEach((card) => {
          card.addEventListener("click", async () => {
            const snip = card.getAttribute("data-snippet") || "";
            // Paket AK: honest copy result, no fake "Copied".
            const res = await window.studioCopyText(snip);
            (window.showStudioToast || console.log)(res.ok
              ? `Copied snippet to clipboard: ${snip}`
              : `Copy failed (${res.error}) — snippet not copied: ${snip}`,
              !res.ok);
          });
        });
      }
      gm.style.display = gm.style.display === "flex" ? "none" : "flex";
    };

    document.getElementById("btnOpenQuestLogicGuide")?.addEventListener("click", () => {
      window.toggleQuestLogicGuideModal();
    });

    document.getElementById("btnExportSingleQuestMo2Zip")?.addEventListener("click", () => {
      window.exportSingleQuestMo2Zip();
    });

    // Paket AI: shared mod-archive panel in frontend/modules/mod_archive_panel.js
    // (local disk + browser download only).
    document.getElementById("btnExportModZip")?.addEventListener("click", () => {
      if (typeof window.openModArchivePanel === "function") window.openModArchivePanel();
    });
  }

export function createStub() { return {}; }
if (typeof window !== "undefined") {
  window.wireQuestTabEvents = wireQuestTabEvents;
  window.loadQuestsAndTipsOverview = loadQuestsAndTipsOverview;
  window.loadCustomQuestGraph = loadCustomGraph;
  window.renderBlueprintGraph = renderBlueprintGraph;
  window.selectBlueprintNode = selectBlueprintNode;
  window.snapCoordToGrid = snapCoordToGrid;
  window.studioQuestGraph = {
    getOverview: () => questsOverview,
    hasOverview: () => !!questsOverview,
  };
  window.loadCampaignGraph = loadCampaignGraph;
  window.studioQuestGraphInternals = {
    get currentGraph() { return currentGraph; },
    set currentGraph(g) { currentGraph = g; },
    get selectedQuestNode() { return selectedQuestNode; },
    set selectedQuestNode(n) { selectedQuestNode = n; },
    get currentLayoutMode() { return currentLayoutMode; },
    set currentLayoutMode(m) { currentLayoutMode = m; },
    get graphIdentity() { return _graphIdentity; },
    set graphIdentity(id) { _graphIdentity = id; },
    get activeSubTab() { return activeSubTab; },
    set activeSubTab(v) { activeSubTab = v; },
    setPersistDisabled(v) { _graphPersistDisabled = v; },
    setPersistReady(v) { _graphPersistReady = v; },
  };
}
