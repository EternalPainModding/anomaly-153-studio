/**
 * World 3D HUD stats helpers (pure functions for tests + map_viewport_level).
 */
"use strict";

/**
 * Triangle count for the Props / static level-geometry layer in the HUD.
 * When level.geom groups are present, sum their index counts (not the full
 * index buffer, which includes vegetation and can hit geometry caps).
 * Otherwise use the CFORM buildings category or mesh index span.
 *
 * @param {{ meshes?: object[], groupsMeta?: object[], catCounts?: number[] }} opts
 * @returns {number}
 */
export function computePropsTriangleCount(opts) {
  const groupsMeta = opts && opts.groupsMeta;
  const catCounts = (opts && opts.catCounts) || [];
  if (Array.isArray(groupsMeta) && groupsMeta.length > 0) {
    let indices = 0;
    for (let i = 0; i < groupsMeta.length; i++) {
      const g = groupsMeta[i];
      if (g && typeof g.count === "number" && g.count > 0) {
        indices += g.count;
      }
    }
    if (indices > 0) {
      return Math.floor(indices / 3);
    }
  }
  const meshes = opts && opts.meshes;
  const propsMesh = meshes && meshes[1];
  const geom = propsMesh && propsMesh.geometry;
  const idxAttr = geom && geom.index;
  if (idxAttr && typeof idxAttr.count === "number" && idxAttr.count > 0) {
    return Math.floor(idxAttr.count / 3);
  }
  const c1 = catCounts[1];
  return typeof c1 === "number" && c1 > 0 ? c1 : 0;
}

/** @param {number} tris */
export function formatTriangleThousands(tris) {
  const n = Number(tris);
  if (!Number.isFinite(n) || n < 0) return "0.0k";
  return `${(n / 1000).toFixed(1)}k`;
}