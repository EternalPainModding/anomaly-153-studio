/** frontend/modules/quest_graph_bind.js (M2.3)
 * Quest-node ↔ placed-object/spawn binding (Paket I): applyQuestBinding,
 * questNodesBoundTo / questNodesForBinding (3D inspector API), and
 * bindQuestNodeToObject / openQuestNodeInQuestTab. DOM only at call
 * time; loads headless under Node. Imports shared state from
 * quest_graph_state.js and delegates undo/render/validation/selection
 * to sibling modules via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { pushGraphUndoState } from "./quest_graph_persistence.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { selectBlueprintNode } from "./quest_graph_inspector_quest.js";

// 3D-inspector API: one binding core for the quest inspector picker AND
// the 3D inspector ("bind quest to this object"). Sets bound_object_id /
// bound_ref and fills the guided field matching the object type
// (smart terrain -> target_smart, item -> item_section, else
// giver_id). Condlist regeneration stays with the quest inspector
// (guided builder closure); binding from 3D therefore reports that
// the quest inspector regenerates target/condlist on open/edit --
// it must not silently claim the condlist already matches.
export function applyQuestBinding(n, kind, refId, obj) {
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
export function questNodesBoundTo(refIds) {
  const nodes = (state.currentGraph && state.currentGraph.nodes) || [];
  const bound = window.StudioQuestWire
    ? window.StudioQuestWire.boundQuestNodes(nodes, refIds)
    : [];
  return bound.map((n) => ({
    id: n.id,
    title: n.title_en || n.title_text || n.title || n.id,
    bound_object_id: n.bound_object_id || "",
  }));
}

export function questNodesForBinding() {
  return ((state.currentGraph && state.currentGraph.nodes) || [])
    .filter((n) => n && n.id && !String(n.id).startsWith("phr_") &&
      !(window.StudioQuestWire &&
        window.StudioQuestWire.isKindNode(n)))
    .map((n) => ({
      id: n.id,
      title: n.title_en || n.title_text || n.title || n.id,
      bound_object_id: n.bound_object_id || "",
    }));
}

export function bindQuestNodeToObject(nodeId, kind, refId, obj) {
  const n = ((state.currentGraph && state.currentGraph.nodes) || [])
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
}

export function openQuestNodeInQuestTab(nodeId) {
  const n = ((state.currentGraph && state.currentGraph.nodes) || [])
    .find((x) => x.id === nodeId);
  if (!n) return false;
  if (typeof window.switchTab === "function") window.switchTab("quests");
  selectBlueprintNode(n);
  document.querySelector(
    `#bpNodesContainer .bp-node[data-nid="${CSS.escape(n.id)}"]`)
    ?.scrollIntoView({ behavior: "smooth", block: "nearest",
                       inline: "nearest" });
  return true;
}

// Re-export so modules that import selectBlueprintNode from this shell
// module (overview / persistence / sidebar / validation / wire) resolve it.
export { selectBlueprintNode };
