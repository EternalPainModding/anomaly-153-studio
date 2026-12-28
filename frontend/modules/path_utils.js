// frontend/modules/path_utils.js
// Small, dependency-free path helpers shared by the placement/quest code.
// The .db0 VFS and the pre-flight validator use POSIX-style paths
// ("dynamics/equipments/quest/box_black.ogf"), while several legacy preset
// and data strings use Windows separators ("dynamics\\equipments\\quest\\...").
// Normalizing at the storage boundary keeps spawn/override paths resolvable.
"use strict";

export function toPosixMeshPath(p) {
  if (p === null || p === undefined) return "";
  return String(p).replace(/\\/g, "/");
}

export function toPosixSection(p) {
  if (p === null || p === undefined) return "";
  return String(p).replace(/\\/g, "/");
}

// Classic scripts (placement_bar/placement_crud) are evaluated as modules by
// placement_3d_workspace.js but have no import/export syntax, so expose the
// helper on window for them as well.
if (typeof window !== "undefined") {
  window.toPosixMeshPath = toPosixMeshPath;
  window.toPosixSection = toPosixSection;
}