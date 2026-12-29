/** frontend/modules/placement_group.js (M2.3 placement split, shell)
 * Thin entry point for placed-object group operations.  The implementation
 * lives in focused modules (state / ops / clipboard / list); this file only
 * wires them together and preserves the public module surface and the
 * window.* globals used by the rest of the editor.
 */
"use strict";

import {
  syncPlacedGroupState,
  placedGroupStateTarget,
  refreshPlacedGroupStateControls,
  setPlacedGroupState,
  setPlacedObjectVisibility,
} from "./placement_group_state.js";
import {
  setSelectedPlacedGroup,
  placedGroupOp,
  rotateSelectedPlacedGroup,
  moveSelectedPlacedGroup,
  alignDistributePlacedGroup,
  alignSelectedPlacedGroup,
  distributeSelectedPlacedGroup,
  duplicateSelectedPlacedGroup,
  arraySelectedPlacedGroup,
} from "./placement_group_ops.js";
import {
  copySelectedPlacedGroup,
  pastePlacedClipboard,
  selectAllPlacedObjects,
  deleteSelectedPlacedGroup,
} from "./placement_group_clipboard.js";
import { refreshPlacedGroupOptions } from "./placement_group_list.js";

export {
  syncPlacedGroupState,
  placedGroupStateTarget,
  refreshPlacedGroupStateControls,
  setPlacedGroupState,
  setPlacedObjectVisibility,
  setSelectedPlacedGroup,
  rotateSelectedPlacedGroup,
  moveSelectedPlacedGroup,
  alignDistributePlacedGroup,
  alignSelectedPlacedGroup,
  distributeSelectedPlacedGroup,
  duplicateSelectedPlacedGroup,
  arraySelectedPlacedGroup,
  copySelectedPlacedGroup,
  pastePlacedClipboard,
  selectAllPlacedObjects,
  deleteSelectedPlacedGroup,
  refreshPlacedGroupOptions,
};
