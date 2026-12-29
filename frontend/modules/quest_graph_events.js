/** frontend/modules/quest_graph_events.js (M2.3)
 * Quest tab wiring + node creation / export / 3D pick / logic guide.
 * wireQuestTabEvents() is called by the classic monolith (studio_pro_tabs)
 * after the DOM mounts; everything else is exposed as window globals.
 * DOM/fetch only at call time; loads headless under Node. Imports
 * shared state from quest_graph_state.js and delegates to sibling
 * modules via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { loadCustomGraph, loadCampaignGraph } from "./quest_graph_overview.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { selectBlueprintNode } from "./quest_graph_inspector_quest.js";
import {
  inspectLoadscreenTip,
  renderLoadscreenTipsList,
  resetQuestInspectorForSubTab,
} from "./quest_graph_inspector_tips.js";
import { renderQuestSidebarList } from "./quest_graph_sidebar.js";
import {
  openGraphResetConfirm,
  closeGraphResetConfirm,
  confirmGraphReset,
  pushGraphUndoState,
  syncGraphUndoButtons,
} from "./quest_graph_persistence.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { applyQuestBinding } from "./quest_graph_bind.js";

// =========================================================================
// TAB WIRING
// =========================================================================

function wireQuestTabEvents() {
  const subStory = document.getElementById("qSubTabStory");
  const subDlgs = document.getElementById("qSubTabDialogs");
  const subTips = document.getElementById("qSubTabTips");
  const bpView = document.getElementById("bpViewport");
  const lsPanel = document.getElementById("loadscreenTipsPanel");
  const campBox = document.getElementById("qCampaignBox");

  function setSubMode(mode) {
    state.activeSubTab = mode;
    [subStory, subDlgs, subTips].forEach((b) => b?.classList.remove("primary"));
    if (mode === "story") subStory?.classList.add("primary");
    if (mode === "dialogs") subDlgs?.classList.add("primary");
    if (mode === "tips") subTips?.classList.add("primary");

    if (bpView) bpView.style.display = mode === "tips" ? "none" : "block";
    if (lsPanel) lsPanel.style.display = mode === "tips" ? "block" : "none";
    if (campBox) campBox.style.display = mode === "story" ? "block" : "none";
    const qList = document.getElementById("qItemList");
    if (qList && mode === "tips") qList.innerHTML = "";
    resetQuestInspectorForSubTab(mode);
    const btnNewDialog = document.getElementById("btnNewDialog");
    const showDialogBtn = mode === "dialogs";
    if (btnNewDialog) btnNewDialog.style.display = showDialogBtn ? "inline-block" : "none";
    ["btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.style.display = mode === "story" ? "inline-block" : "none";
    });
    renderQuestSidebarList();
    if (mode === "tips") renderLoadscreenTipsList();
    if (mode === "story") {
      if (state.currentGraph && state.currentGraph.is_dialog) {
        const cVal = document.getElementById("qCampaignSelect")?.value || "custom";
        if (cVal === "custom") loadCustomGraph();
        else loadCampaignGraph(cVal);
      } else if (state.selectedQuestNode) {
        selectBlueprintNode(state.selectedQuestNode);
      } else if (state.currentGraph && Array.isArray(state.currentGraph.nodes) && state.currentGraph.nodes.length) {
        selectBlueprintNode(state.currentGraph.nodes[0]);
      }
    }
  }

  subStory?.addEventListener("click", () => setSubMode("story"));
  subDlgs?.addEventListener("click", () => setSubMode("dialogs"));
  subTips?.addEventListener("click", () => setSubMode("tips"));

  document.getElementById("qCampaignSelect")?.addEventListener("change", (e) => {
    // Paket M: "custom" is the author's own graph, not a campaign file.
    if (e.target.value === "custom") loadCustomGraph();
    else if (e.target.value) loadCampaignGraph(e.target.value); e.target.title = e.target.selectedOptions[0]?.title || e.target.selectedOptions[0]?.textContent || "";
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
    if (state.activeSubTab === "tips") renderLoadscreenTipsList();
  });

  document.getElementById("btnNewLoadscreenTip")?.addEventListener("click", () => {
    const nextNum = state.loadscreenTips.filter((t) => t.id.startsWith("ls_tip_")).length + 1;
    inspectLoadscreenTip({
      id: `ls_tip_${nextNum}`,
      eng: "New Stalker survival tip for Anomaly 1.5.3...",
    });
  });

  document.getElementById("qValidationBadge")?.addEventListener("click", () => {
    state._validationPanelOpen = !state._validationPanelOpen;
    const panel = document.getElementById("qValidationPanel");
    if (panel) panel.style.display = state._validationPanelOpen ? "block" : "none";
    if (state._validationPanelOpen) window.validateCurrentStudioGraph().catch(() => {});
  });

  // Paket K: one creation path for quest/condition/action nodes
  // (same collision-free placement, same undo snapshot).
  async function addBlueprintNode(kind = "quest") {
    if (!["quest", "condition", "action"].includes(kind)) return null;
    if (kind !== "dialog" && state.activeSubTab !== "story") {
      state.activeSubTab = "story";
      document.getElementById("qSubTabStory")?.click();
    }
    const kindLabel = kind === "quest" ? "Quest"
      : kind === "condition" ? "Condition" : "Action";
    pushGraphUndoState(`Add ${kindLabel} Node`);
    state.currentGraph.nodes = state.currentGraph.nodes || [];
    const idPrefix = `custom_${kind}_`;
    let suffix = state.currentGraph.nodes.length + 1;
    while (state.currentGraph.nodes.some((x) => x.id === idPrefix + suffix)) suffix++;
    const newId = idPrefix + suffix;

    // Find guaranteed collision-free (x, y) on the 24px grid near current viewport or selected node
    const vp = document.getElementById("bpViewport");
    let baseX = window.snapCoordToGrid((vp ? vp.scrollLeft : 0) + 48);
    let baseY = window.snapCoordToGrid((vp ? vp.scrollTop : 0) + 48);
    if (state.selectedQuestNode && typeof state.selectedQuestNode.x === "number" && typeof state.selectedQuestNode.y === "number") {
      baseX = window.snapCoordToGrid(state.selectedQuestNode.x + 312);
      baseY = window.snapCoordToGrid(state.selectedQuestNode.y);
    }
    const overlapsExisting = (tx, ty) =>
      (state.currentGraph.nodes || []).some(
        (existing) => Math.abs((existing.x || 0) - tx) < 276 && Math.abs((existing.y || 0) - ty) < 126
      );
    let candX = baseX;
    let candY = baseY;
    let step = 0;
    while (overlapsExisting(candX, candY) && step < 400) {
      step++;
      const col = step % 4;
      const row = Math.floor(step / 4);
      candX = window.snapCoordToGrid(48 + col * 312);
      candY = window.snapCoordToGrid(baseY + row * 144);
    }
    if (overlapsExisting(candX, candY)) {
      const maxY = Math.max(0, ...(state.currentGraph.nodes || []).map((n) => n.y || 0));
      candX = 48;
      candY = window.snapCoordToGrid(maxY + 144);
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
    state.currentGraph.nodes.push(newNode);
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
  async function addDialogBlueprintNode() {
    if (state.activeSubTab !== "dialogs") {
      state.activeSubTab = "dialogs";
      document.getElementById("qSubTabDialogs")?.click();
    }
    pushGraphUndoState("Add Dialog Phrase");
    state.currentGraph.nodes = state.currentGraph.nodes || [];
    state.currentGraph.is_dialog = true;
    let suffix = state.currentGraph.nodes.length + 1;
    const newId = `phr_custom_${suffix}`;
    const newNode = {
      id: newId,
      node_kind: "dialog",
      phrase_id: String(suffix),
      title_en: `Dialog line ${suffix}`,
      descr_text: `Custom dialog line ${suffix}`,
      custom: true,
      x: 48,
      y: 48 + suffix * 120,
    };
    state.currentGraph.nodes.push(newNode);
    renderBlueprintGraph();
    renderQuestSidebarList();
    await selectBlueprintNode(newNode);
    (window.showStudioToast || console.log)(`Created new dialog phrase "${newId}"`, false);
    return newNode;
  }
  window.addBlueprintNode = addBlueprintNode;
  window.addDialogBlueprintNode = addDialogBlueprintNode;
  window.getCurrentQuestGraph = () => state.currentGraph;

  document.getElementById("btnAddQuestNode")?.addEventListener("click", () => addBlueprintNode("quest"));
  document.getElementById("btnNewDialog")?.addEventListener("click", () => addDialogBlueprintNode());
  document.getElementById("btnAddConditionNode")?.addEventListener("click", () => addBlueprintNode("condition"));
  document.getElementById("btnAddActionNode")?.addEventListener("click", () => addBlueprintNode("action"));

  document.getElementById("btnAutoLayoutGraph")?.addEventListener("click", () => {
    const nextMode = state.currentLayoutMode === "serpentine" ? "tree" : "serpentine";
    pushGraphUndoState(`Auto-Layout (${state.currentLayoutMode === "serpentine" ? "S-Curve Flow" : "Left->Right Tree"})`);
    state.currentLayoutMode = nextMode;
    window.computeHierarchicalGraphLayout(state.currentGraph.nodes || [], state.currentGraph.edges || [], state.currentLayoutMode, window.snapCoordToGrid);
    renderBlueprintGraph();
    syncGraphUndoButtons();
    (window.showStudioToast || console.log)(
      state.currentLayoutMode === "tree"
        ? "Applied Left->Right Tree Layout (Ctrl+Z or Undo to revert)"
        : "Applied Compact S-Curve Flow Layout (Ctrl+Z or Undo to revert)"
    );
  });

  document.getElementById("btnSnapAllNodesToGrid")?.addEventListener("click", () => {
    pushGraphUndoState("Align Nodes to 24px Grid");
    (state.currentGraph.nodes || []).forEach((n) => {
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

  // ---------------------------------------------------------------
  // Single-quest MO2 export
  // ---------------------------------------------------------------
  window.exportSingleQuestMo2Zip = async function (questNode) {
    const qn = questNode || state.selectedQuestNode || (state.currentGraph.nodes && state.currentGraph.nodes[0]);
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

  // ---------------------------------------------------------------
  // Quest 3D target pick mode
  // ---------------------------------------------------------------
  window.startQuest3DPickMode = function (questNode, itemSection, itemMesh) {
    const qn = questNode || state.selectedQuestNode;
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
        "position:fixed;top:52px;left:50%;transform:translateX(-50%);z-index:9500;background:#202326;border:2px solid #d6a055;border-radius:2px;padding:8px 16px;color:#d6a055;font-size:12px;font-weight:700;display:flex;align-items:center;gap:12px;box-shadow:0 10px 30px rgba(0,0,0,0.85);";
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
    const pickedNode = st.questNode;
    const pickedQuestId = st.questId;
    const banner = document.getElementById("quest3DPickBanner");
    if (banner) banner.style.display = "none";
    window.quest3DPickState = null;
    if (typeof window.hideStudio3DGhostPreview === "function") {
      window.hideStudio3DGhostPreview();
    }
    if (typeof window.switchTab === "function") window.switchTab("quests");
    if (pickedNode) selectBlueprintNode(pickedNode);
    window.showStudioToast?.(
      `Quest target placed for ${pickedQuestId} (LVID ${d.object.lvid}, GVID ${d.object.gvid}) — returned to Story.`,
      false
    );
    return true;
  };

  // ---------------------------------------------------------------
  // Quest logic guide modal
  // ---------------------------------------------------------------
  window.toggleQuestLogicGuideModal = function () {
    let gm = document.getElementById("questLogicGuideModal");
    if (!gm) {
      gm = document.createElement("div");
      gm.id = "questLogicGuideModal";
      gm.style.cssText =
        "display:none;position:fixed;inset:0;z-index:9800;background:rgba(4,8,16,0.86);align-items:center;justify-content:center;padding:24px;";
      gm.innerHTML = `
        <div style="background:#202326;border:1.5px solid #51583b;border-radius:2px;max-width:960px;width:100%;max-height:88vh;display:flex;flex-direction:column;color:#e9e7de;box-shadow:0 24px 60px rgba(0,0,0,0.9);">
          <div style="display:flex;justify-content:space-between;align-items:center;padding:14px 20px;border-bottom:1px solid #303438;background:#1d2123;border-radius:2px 2px 0 0;">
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
            <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:12px 14px;">
              <h4 style="margin:0 0 8px 0;color:#8ab8b8;font-size:13.5px;">1. Anatomy of an Anomaly 1.5.3 Task Section (<code>gamedata/configs/misc/task/tm_*.ltx</code>)</h4>
              <pre style="background:#202326;border:1px solid #303438;padding:10px;border-radius:2px;color:#a9c8c4;font-size:11px;overflow-x:auto;margin:0 0 8px 0;">[esc_wolf_carpark_box_task]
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

            <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:12px 14px;">
              <h4 style="margin:0 0 8px 0;color:#c58a3a;font-size:13.5px;">2. X-Ray Condlist Syntax Rules (Conditions vs. Effects)</h4>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
                <div style="background:#1a1e20;border:1px solid #303438;border-radius:2px;padding:9px;">
                  <div style="font-weight:700;color:#a9b287;margin-bottom:4px;">Curly Braces <code>{ ... }</code> = Preconditions (Checks)</div>
                  <div>• <code>{+info_id}</code> : True if Info Portion <code>info_id</code> is active</div>
                  <div>• <code>{-info_id}</code> : True if Info Portion <code>info_id</code> is NOT active</div>
                  <div>• <code>{=func(arg1:arg2)}</code> : True if Lua function in <code>xr_conditions.script</code> returns <code>true</code></div>
                  <div>• <code>{!func(arg1:arg2)}</code> : True if Lua function returns <code>false</code> (negated)</div>
                </div>
                <div style="background:#1a1e20;border:1px solid #303438;border-radius:2px;padding:9px;">
                  <div style="font-weight:700;color:#8ab8b8;margin-bottom:4px;">Percent Signs <code>% ... %</code> = Effects (Actions)</div>
                  <div>• <code>%+info_id%</code> or <code>+info_id</code> : Grants Info Portion <code>info_id</code> (unlocks next quests/dialogs)</div>
                  <div>• <code>%-info_id%</code> : Removes / disables Info Portion <code>info_id</code></div>
                  <div>• <code>%=func(arg1:arg2)%</code> : Executes Lua action in <code>xr_effects.script</code></div>
                  <div>• Outcomes in <code>condlist_0</code>: <code>complete</code>, <code>fail</code>, <code>reversed</code>, or <code>nil</code></div>
                </div>
              </div>
            </div>

            <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:12px 14px;">
              <h4 style="margin:0 0 8px 0;color:#a9b287;font-size:13.5px;">3. Essential Preconditions (<code>xr_conditions.script</code> — use inside <code>{ ... }</code>) — Click any Snippet to Copy</h4>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div class="qguide-cmd" data-snippet="{=actor_has_item(quest_case_01)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=actor_has_item(section)</code>
                  <div style="font-size:11px;color:#a3a49b;">True when the player carries the specified item section in their inventory.</div>
                </div>
                <div class="qguide-cmd" data-snippet="{=talking_to_actor(esc_2_12_stalker_wolf)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=talking_to_actor(story_id)</code>
                  <div style="font-size:11px;color:#a3a49b;">True while the player is in dialogue with the NPC matching <code>story_id</code>.</div>
                </div>
                <div class="qguide-cmd" data-snippet="{!squad_exist(esc_smart_terrain_7_11)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">!squad_exist(smart_or_squad_id)</code>
                  <div style="font-size:11px;color:#a3a49b;">True when the target squad or smart terrain population has been eliminated.</div>
                </div>
                <div class="qguide-cmd" data-snippet="{=dist_to_smart_terrain_le(esc_smart_terrain_7_11:25)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=dist_to_smart_terrain_le(smart:meters)</code>
                  <div style="font-size:11px;color:#a3a49b;">True when the player is within <code>meters</code> of the Smart Terrain center (Recon tasks).</div>
                </div>
                <div class="qguide-cmd" data-snippet="{=actor_on_level(l01_escape)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=actor_on_level(level_name)</code>
                  <div style="font-size:11px;color:#a3a49b;">True when the player is currently on the specified level (e.g. <code>l01_escape</code>).</div>
                </div>
                <div class="qguide-cmd" data-snippet="{+my_previous_quest_done}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">+info_portion_id</code>
                  <div style="font-size:11px;color:#a3a49b;">True when the specified Info Portion has been granted (used for OUT-&gt;IN quest chains).</div>
                </div>
              </div>
            </div>

            <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:12px 14px;">
              <h4 style="margin:0 0 8px 0;color:#a9b287;font-size:13.5px;">4. Essential Effects &amp; Rewards (<code>xr_effects.script</code> — use inside <code>%= ... %</code> in <code>on_init</code> / <code>on_complete</code>)</h4>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div class="qguide-cmd" data-snippet="%=reward_random_money(4500:6000)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=reward_random_money(min:max)</code>
                  <div style="font-size:11px;color:#a3a49b;">Transfers a random Ruble reward between <code>min</code> and <code>max</code> to the player with PDA notification.</div>
                </div>
                <div class="qguide-cmd" data-snippet="%=reward_item(medkit_army)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=reward_item(section)</code>
                  <div style="font-size:11px;color:#a3a49b;">Spawns the given item section directly into the player's inventory as a reward.</div>
                </div>
                <div class class="qguide-cmd" data-snippet="%=remove_item(quest_case_01)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=remove_item(section)</code>
                  <div style="font-size:11px;color:#a3a49b;">Removes the quest item from the player's inventory when handing it over to the Quest Giver.</div>
                </div>
                <div class="qguide-cmd" data-snippet="%=reward_stash(true)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=reward_stash(true)</code>
                  <div style="font-size:11px;color:#a3a49b;">Reveals a random loot stash on the player's PDA map via <code>treasure_manager</code>.</div>
                </div>
                <div class="qguide-cmd" data-snippet="%=inc_faction_goodwill_to_actor(stalker:50)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=inc_faction_goodwill_to_actor(faction:delta)</code>
                  <div style="font-size:11px;color:#a3a49b;">Increases reputation with <code>stalker</code>, <code>dolg</code>, <code>freedom</code>, <code>ecolog</code>, <code>csky</code>, <code>killer</code>, <code>army</code>, or <code>bandit</code>.</div>
                </div>
                <div class="qguide-cmd" data-snippet="%=create_squad(esc_bandit_carpark_squad:esc_smart_terrain_7_11)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:2px;padding:7px;">
                  <code style="color:#a9b287;font-weight:700;">=create_squad(squad_sec:smart_terrain)</code>
                  <div style="font-size:11px;color:#a3a49b;">Spawns an A-Life NPC/mutant squad at the target Smart Terrain (ideal in <code>on_init</code>).</div>
                </div>
              </div>
            </div>

            <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:12px 14px;">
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

// Exported for tests / the shell to reference; wireQuestTabEvents() is
// invoked by studio_pro_tabs.js after the quest DOM mounts.
export { wireQuestTabEvents };

