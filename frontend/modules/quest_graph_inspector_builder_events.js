/** frontend/modules/quest_graph_inspector_builder_events.js (M3b)
 * Event wiring for the guided quest-builder inspector: smart-terrain
 * coordinate sync, template apply/save, 3D spawn/pick/export actions,
 * chain links, object binding and the LTX/XML save. All behavior is
 * imported from the focused form/helpers modules; DOM/fetch only at call
 * time so the module loads headless under Node.
 */
"use strict";

import { readRewardGoodwillField } from "./quest_graph_inspector_helpers.js";
import { applyQuestBinding } from "./quest_graph_bind.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { renderQuestSidebarList } from "./quest_graph_sidebar.js";
import { pushGraphUndoState, renameGraphNode, scheduleGraphPersistence } from "./quest_graph_persistence.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { connectBlueprintNodes, disconnectBlueprintEdge } from "./quest_graph_wire.js";
import { invalidateQuestPresets } from "./quest_graph_overview.js";
import { rebuildXrayExpressionsFromGuided, applyQuestTemplateById } from "./quest_graph_inspector_builder_form.js";

export function bindQuestBuilderInspectorEvents(n, presets, reselect) {
  const body = document.getElementById("qInspectorBody");
  if (!body) return;
  const templates = presets.templates || [];
  const locs = presets.locations || [];
  const items = presets.items || [];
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
    document.getElementById(id)?.addEventListener("input", () => rebuildXrayExpressionsFromGuided(n));
    document.getElementById(id)?.addEventListener("change", () => rebuildXrayExpressionsFromGuided(n));
  });
  document.getElementById("btnApplyQuestTpl")?.addEventListener("click", () => {
    const selId = document.getElementById("qiTemplateSelect")?.value;
    if (!selId) {
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent = "Please select a template from the dropdown first, then click Apply.";
      return;
    }
    pushGraphUndoState(`Apply Template ${selId}`);
    applyQuestTemplateById(n, templates, reselect, selId);
  });

  document.getElementById("btnSaveCustomTpl")?.addEventListener("click", async () => {
    const goodwill = readRewardGoodwillField();
    if (goodwill === null) return;
    const customName = (document.getElementById("qiCustomTplName")?.value || document.getElementById("qiTitleEn")?.value || "Custom Template").trim();
    const payload = {
      name_en: customName,
      archetype: document.getElementById("qiArchetype")?.value || "fetch_return",
      giver_id: document.getElementById("qiGiverId")?.value || "",
      target_smart: document.getElementById("qiTargetSmart")?.value || "",
      item_section: document.getElementById("qiItemSec")?.value || "",
      reward_money: document.getElementById("qiRewardMoney")?.value || "4500:6000",
      reward_faction: document.getElementById("qiRewardFaction")?.value || "stalker",
      reward_goodwill: goodwill,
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
    // Invalidate preset cache so the new template shows up.
    invalidateQuestPresets();
    await reselect(n);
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
      rebuildXrayExpressionsFromGuided(n);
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
    if (readRewardGoodwillField() === null) return;
    if (!renameGraphNode(
        n, document.getElementById("qiNodeId").value.trim())) {
      return;
    }
    n.title_en = document.getElementById("qiTitleEn").value;
    n.descr_en = document.getElementById("qiDescrEn").value;
    n.target_functor = document.getElementById("qiTarget").value;
    n.cond_0 = document.getElementById("qiCond0")?.value || "";
    n.on_complete = document.getElementById("qiOnComplete").value;

    const ltxBlock = `[${n.id}]\nicon = ${n.icon || "ui_inGame2_Put_v_pripyat"}\nstoryline = ${n.storyline ? "true" : "false"}\nprior = ${n.prior || 20}\ntitle = ${n.title_id || "st_" + n.id + "_title"}\ndescr = ${n.descr_id || "st_" + n.id + "_descr"}\ntarget = ${n.target_functor || "esc_smart_terrain_7_11"}\ncondlist_0 = ${n.cond_0 || "complete"}\non_complete = ${n.on_complete || "%=reward_random_money(4500:6000)%"}\n`;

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
