/** frontend/modules/placement_3d_workspace.js (M2.3 placement split — thin shell)
 * 3D object placement bar, transforms, groups and map rendering.
 *
 * All behaviour now lives in focused plain ES modules under
 * `frontend/modules/` (placement_state, placement_bar, placement_ghost,
 * placement_crud, placement_group, placement_render, placement_gizmo,
 * placement_inspector, placement_quest, placement_level). Each module
 * self-assigns its `window.*` API on import, so this shell only needs to
 * import them for side effects and initialise the base `window.*` state.
 * Every consumer (map_viewport, quest_graph, studio_pro_tabs, v010 alpha, ...)
 * keeps working unchanged. No dead inline copy remains.
 */
"use strict";

// --- shared placement state (single source of truth, lives on window) ---
window.placedStudioObjects = [];
window.selectedStudioObjectId = null;
window.selectedStudioObjectIds = [];
window.placedGroupState = {};
window.studioPlacementGroup3D = null;
window.studioGhostGroup3D = null;
window.studioGhostRotY = 0;
window._currentGhostMeshPath = "";
window._ghostLoadingPath = "";

// --- import every focused module (side effects; each self-assigns window.*) ---
import "./path_utils.js";
import "./placement_state.js";
import "./placement_bar.js";
import "./placement_ghost.js";
import "./placement_crud.js";
import "./placement_group.js";
import "./placement_render.js";
import "./placement_gizmo.js";
import "./placement_inspector.js";
import "./placement_quest.js";
import "./placement_level.js";

// --- re-expose the historic window.* API (live delegation, no copies) ---
// Each focused module already assigned these on window during import above,
// so they are live references — no inline copies remain.
window.getActivePlacementSpec = window.getActivePlacementSpec;
window.MAX_OGF_UPLOAD_BYTES = window.MAX_OGF_UPLOAD_BYTES;
window.inject3DPlacementBar = window.inject3DPlacementBar;

window.postPlacementAction = window.postPlacementAction;
window.placeStudio3DObject = window.placeStudio3DObject;
window.moveSelectedStudio3DObject = window.moveSelectedStudio3DObject;
window.rotateSelectedStudio3DObject = window.rotateSelectedStudio3DObject;
window.deleteSelectedStudio3DObject = window.deleteSelectedStudio3DObject;
window.syncPlacedObjectUI = window.syncPlacedObjectUI;

window.syncPlacedGroupState = window.syncPlacedGroupState;
window.placedGroupStateTarget = window.placedGroupStateTarget;
window.refreshPlacedGroupStateControls = window.refreshPlacedGroupStateControls;
window.setPlacedGroupState = window.setPlacedGroupState;
window.setPlacedObjectVisibility = window.setPlacedObjectVisibility;
window.setSelectedPlacedGroup = window.setSelectedPlacedGroup;
window.moveSelectedPlacedGroup = window.moveSelectedPlacedGroup;
window.rotateSelectedPlacedGroup = window.rotateSelectedPlacedGroup;
window.alignSelectedPlacedGroup = window.alignSelectedPlacedGroup;
window.distributeSelectedPlacedGroup = window.distributeSelectedPlacedGroup;
window.duplicateSelectedPlacedGroup = window.duplicateSelectedPlacedGroup;
window.arraySelectedPlacedGroup = window.arraySelectedPlacedGroup;
window.copySelectedPlacedGroup = window.copySelectedPlacedGroup;
window.pastePlacedClipboard = window.pastePlacedClipboard;
window.selectAllPlacedObjects = window.selectAllPlacedObjects;
window.deleteSelectedPlacedGroup = window.deleteSelectedPlacedGroup;
window.refreshPlacedGroupOptions = window.refreshPlacedGroupOptions;

window.placedSharedAssets = window.placedSharedAssets;
window.placedRoleLabel = window.placedRoleLabel;
window.placedLabelSprite = window.placedLabelSprite;
window.buildPlacedPlaceholder = window.buildPlacedPlaceholder;
window.renderPlaced3DObjectsOnMap = window.renderPlaced3DObjectsOnMap;
window.framePlacedSelection = window.framePlacedSelection;

window.findPlacedThreeGroup = window.findPlacedThreeGroup;
window.applyStudioObjectDataToGroup = window.applyStudioObjectDataToGroup;
window.readStudioObjectTransformFromGroup = window.readStudioObjectTransformFromGroup;
window.refreshPlacedObjectUiAfterTransform = window.refreshPlacedObjectUiAfterTransform;
window.attachTransformControlToPlacedObject = window.attachTransformControlToPlacedObject;
window.selectStudioPlaced3DObject = window.selectStudioPlaced3DObject;
window.beginStudioObjectGizmoDrag = window.beginStudioObjectGizmoDrag;
window.syncStudioObjectGizmoLive = window.syncStudioObjectGizmoLive;
window.commitStudioObjectGizmoTransform = window.commitStudioObjectGizmoTransform;

window.syncInspectorToStudioObject = window.syncInspectorToStudioObject;
window.updateStudioObjectFromInspector = window.updateStudioObjectFromInspector;
window.refreshPlacedEntityListDropdown = window.refreshPlacedEntityListDropdown;

window.currentBindingTarget = window.currentBindingTarget;
window.refreshPlacedQuestBinding = window.refreshPlacedQuestBinding;
window.bindSelectedObjectToQuest = window.bindSelectedObjectToQuest;

window.refreshPlacedObjectsForLevel = window.refreshPlacedObjectsForLevel;

export function createStub() { return {}; }
