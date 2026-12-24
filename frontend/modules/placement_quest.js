/** frontend/modules/placement_quest.js (M2.3 placement split)
 * Quest binding for the selected placed object / spawn in the World tab.
 */
"use strict";

// Selected placed object wins; otherwise the selected level spawn.
function currentBindingTarget() {
  const obj = (window.placedStudioObjects || [])
    .find((o) => o.id === window.selectedStudioObjectId);
  if (obj) {
    return { kind: "placed", refId: obj.id, obj,
             label: `${obj.name || obj.id} [${obj.section || ""}]`,
             refIds: [obj.id, obj.name, obj.story_id] };
  }
  const spawns = Array.isArray(window.currentSpawns) ? window.currentSpawns : [];
  const idx = Number.isInteger(window.selectedSpawnIndex)
    ? window.selectedSpawnIndex : -1;
  const sp = idx >= 0 ? spawns[idx] : null;
  if (sp) {
    const nm = sp.entity_name || sp.name || "";
    if (nm) {
      return { kind: "spawn", refId: nm, obj: sp,
               label: `${nm} [${sp.section_name || sp.section || ""}]`,
               refIds: [nm, sp.story_id] };
    }
  }
  return null;
}

window.refreshPlacedQuestBinding = function () {
  const status = document.getElementById("placedQuestBindStatus");
  const sel = document.getElementById("selBindQuestNode");
  if (!status || !sel) return;
  const target = currentBindingTarget();
  const nodes = window.questNodesForBinding
    ? window.questNodesForBinding() : [];
  const curSel = sel.value;
  sel.innerHTML = `<option value="">-- Bind quest node to selection --</option>` +
    nodes.map((n) =>
      `<option value="${window.escapeHtml(n.id)}">${window.escapeHtml(n.id)} — ${window.escapeHtml(n.title)}${n.bound_object_id ? ` (bound: ${window.escapeHtml(n.bound_object_id)})` : ""}</option>`
    ).join("");
  if ([...sel.options].some((o) => o.value === curSel)) sel.value = curSel;
  if (!target) {
    status.textContent = nodes.length
      ? "Select a placed object or spawn to see bound quests."
      : "No quest graph loaded yet — open the Quests tab first, then bind from here.";
    return;
  }
  const bound = window.questNodesBoundTo
    ? window.questNodesBoundTo(target.refIds) : [];
  status.innerHTML = bound.length
    ? `<b>${window.escapeHtml(target.label)}</b> bound to: ` +
      bound.map((n) =>
        `<a href="#" class="placed-bound-quest" data-nid="${window.escapeHtml(n.id)}" style="color:#d6a055;" title="Open in Quests tab">${window.escapeHtml(n.id)}</a>`
      ).join(", ")
    : `<b>${window.escapeHtml(target.label)}</b> — no quest bound yet.`;
  status.querySelectorAll(".placed-bound-quest").forEach((a) => {
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      window.openQuestNodeInQuestTab?.(a.dataset.nid);
    });
  });
};

window.bindSelectedObjectToQuest = function () {
  const target = currentBindingTarget();
  const nodeId = document.getElementById("selBindQuestNode")?.value || "";
  if (!target) {
    window.showStudioToast?.("Bind: select a placed object or spawn first.", true);
    return { ok: false };
  }
  if (!nodeId) {
    window.showStudioToast?.("Bind: choose a quest node first (load a graph in the Quests tab if the list is empty).", true);
    return { ok: false };
  }
  const res = window.bindQuestNodeToObject
    ? window.bindQuestNodeToObject(nodeId, target.kind, target.refId, target.obj)
    : { ok: false };
  if (res && res.ok) {
    window.showStudioToast?.(
      `Bound quest "${nodeId}" to ${target.label} (${res.guidedField} filled; open the quest inspector to regenerate target/condlist, then Save).`, false);
    window.refreshPlacedQuestBinding();
  } else {
    window.showStudioToast?.(`Bind failed: quest node "${nodeId}" not found in the loaded graph.`, true);
  }
  return res;
};

export {
  currentBindingTarget,
};
