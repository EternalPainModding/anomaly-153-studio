/* =========================================================================
   ANOMALY STUDIO - QUEST WIRE PUBLIC SHELL (thin facade)
   -------------------------------------------------------------------------
   Build-step-free ES module.  All logic lives in the focused modules:
     frontend/modules/quest_wire_compile.js  (wire compile/retract + primitives)
     frontend/modules/quest_wire_kinds.js    (Condition/Action node kinds + sync)
     frontend/modules/quest_wire_placed.js   (placed-object search / groups)
   This shell only composes the public API, installs window.StudioQuestWire
   (read live by the quest/placement modules) and re-exports the same surface
   the old monolithic IIFE exposed.  No logic is inlined here.
   ========================================================================= */

import {
  edgePinType, collapseSpaces, removeToken, compileWire, retractWires,
} from "./modules/quest_wire_compile.js";
import {
  KIND_PINS, nodeKind, isKindNode, kindAllowsPin,
  normalizeConditionExpr, normalizeActionExpr,
  conditionGroups, actionTokens,
  desiredKindCompiles, syncKindCompiles,
} from "./modules/quest_wire_kinds.js";
import {
  placedListSelectionClick, filterPlacedObjects, placedGroups,
  boundQuestNodes, placedGroupEntry, isPlacedObjectHidden,
  isPlacedObjectLocked, placedObjectsShownIn3D,
} from "./modules/quest_wire_placed.js";

const api = {
  edgePinType,
  compileWire,
  retractWires,
  nodeKind,
  isKindNode,
  kindAllowsPin,
  KIND_PINS,
  normalizeConditionExpr,
  normalizeActionExpr,
  conditionGroups,
  actionTokens,
  desiredKindCompiles,
  syncKindCompiles,
  placedListSelectionClick,
  filterPlacedObjects,
  placedGroups,
  boundQuestNodes,
  placedGroupEntry,
  isPlacedObjectHidden,
  isPlacedObjectLocked,
  placedObjectsShownIn3D,
  removeToken,
  collapseSpaces,
};

if (typeof window !== "undefined") window.StudioQuestWire = api;

export default api;
export {
  api, api as StudioQuestWire,
  edgePinType, compileWire, retractWires,
  nodeKind, isKindNode, kindAllowsPin, KIND_PINS,
  normalizeConditionExpr, normalizeActionExpr,
  conditionGroups, actionTokens,
  desiredKindCompiles, syncKindCompiles,
  placedListSelectionClick, filterPlacedObjects, placedGroups,
  boundQuestNodes, placedGroupEntry, isPlacedObjectHidden,
  isPlacedObjectLocked, placedObjectsShownIn3D,
  removeToken, collapseSpaces,
};