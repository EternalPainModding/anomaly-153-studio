/** frontend/modules/placement_inspector.js (M2.3 placement split)
 * Sync between the placed-object inspector fields and the in-memory object,
 * plus inspector-driven edits and the placed list/quest-binding refresh.
 */
"use strict";

function syncInspectorToStudioObject(o) {
  if (!o) return;
  const setVal = (id, v) => {
    const el = document.getElementById(id);
    if (el) el.value = v;
  };
  setVal("inspName", o.name || o.id || "");
  setVal("inspSection", o.section || "");
  setVal("inspVisual", o.mesh || "");
  setVal("inspPosX", Number((o.x || 0).toFixed(3)));
  setVal("inspPosY", Number((o.y || 0).toFixed(3)));
  setVal("inspPosZ", Number((o.z || 0).toFixed(3)));
  setVal("inspRotX", 0);
  setVal("inspRotY", Number((o.rot_y || 0).toFixed(1)));
  setVal("inspRotZ", 0);
  setVal("inspGvid", o.game_vertex_id || o.gvid || 0);
  setVal("inspLvid", o.level_vertex_id || o.lvid || 0);
  setVal("inpPlacedGroup", o.group || "");
  const presetSel = document.getElementById("selPlacePreset");
  if (presetSel && o.section) {
    for (let i = 0; i < presetSel.options.length; i++) {
      if (presetSel.options[i].value.startsWith(o.section + "|")) {
        presetSel.selectedIndex = i;
        break;
      }
    }
  }
  if (typeof window.updateUniversalPickCard === "function") {
    window.updateUniversalPickCard(
      "PLACED 3D OBJECT (SDK 0.7)",
      `${Number(o.x || 0).toFixed(2)}, ${Number(o.y || 0).toFixed(2)}, ${Number(o.z || 0).toFixed(2)}`,
      `${o.name || o.id} [${o.section || "custom"}]`,
      `3D OGF: ${o.mesh || "dynamics/equipments/quest/box_black.ogf"} · Yaw: ${o.rot_y || 0}°`,
      o
    );
  }
}

window.syncInspectorToStudioObject = syncInspectorToStudioObject;

window.updateStudioObjectFromInspector = function () {
  if (!window.guardSingleUnlockedSelection("Inspector edit")) return;
  const id = window.selectedStudioObjectId;
  if (!id) return;
  const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
  if (!obj) return;
  obj.name = document.getElementById("inspName")?.value || obj.name;
  obj.section = document.getElementById("inspSection")?.value || obj.section;
  obj.x = parseFloat(document.getElementById("inspPosX")?.value) || 0;
  obj.y = parseFloat(document.getElementById("inspPosY")?.value) || 0;
  obj.z = parseFloat(document.getElementById("inspPosZ")?.value) || 0;
  const rotYDeg = parseFloat(document.getElementById("inspRotY")?.value) || 0;
  obj.rot_y = Number(rotYDeg.toFixed(1));
  const rotYRad = (rotYDeg * Math.PI) / 180;
  if (window.studioPlacementGroup3D) {
    const g = window.studioPlacementGroup3D.children.find((c) => c.userData?.studioObjectId === id);
    if (g) {
      g.position.set(obj.x, obj.y, obj.z);
      g.rotation.y = rotYRad;
      window.commitStudioObjectGizmoTransform(g, {
        label: `Edit placed object '${obj.name || obj.id}'`,
        coalesceKey: `placed-inspector:${obj.id}`,
      });
    }
  }
};

window.refreshPlacedEntityListDropdown = function () {
  window.refreshPlacedGroupOptions();
  window.renderPlacedList?.();
  window.refreshPlacedQuestBinding?.();
};

export {
  syncInspectorToStudioObject,
};
