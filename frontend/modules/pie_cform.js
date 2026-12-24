"use strict";

/**
 * frontend/modules/pie_cform.js (M2.3: Play-in-Editor CFORM collision)
 *
 * CFORM terrain/building collision for Play-in-Editor Mode A: O(1) spatial
 * hash grid over CFORM triangles, floor-height queries, and horizontal
 * wall push/slide. Extracted verbatim from frontend/studio_play_mode.js.
 *
 * Plain ES module: reads the live Three.js scene globals
 * (`cformMeshes`, `window.cformLayerMeshes`, `currentLevel`, `THREE`) at
 * call time, so nothing is constructed at module load that requires a
 * browser. Runs headless under Node (THREE is guarded).
 */

const _makeVec = (x, y, z) =>
  typeof THREE !== "undefined" && THREE && typeof THREE.Vector3 === "function"
    ? new THREE.Vector3(x, y, z)
    : { x, y, z };
const _makeEuler = () =>
  typeof THREE !== "undefined" && THREE && typeof THREE.Euler === "function"
    ? new THREE.Euler(0, 0, 0, "YXZ")
    : {};

// Expose cformLayerMeshes alias to match both cformMeshes and cformLayerMeshes[0]/[1]
export function syncCformLayerMeshesAlias() {
  if (typeof cformMeshes !== "undefined" && Array.isArray(cformMeshes)) {
    window.cformLayerMeshes = cformMeshes;
  } else if (!Array.isArray(window.cformLayerMeshes)) {
    window.cformLayerMeshes = [null, null, null, null, null, null];
  }
  return window.cformLayerMeshes;
}

// Raycasters reused for 0-alloc physics & interaction
export const downRaycaster = typeof THREE !== "undefined" && THREE ? new THREE.Raycaster() : null;
const wallRaycaster = typeof THREE !== "undefined" && THREE ? new THREE.Raycaster() : null;
export const centerRaycaster = typeof THREE !== "undefined" && THREE ? new THREE.Raycaster() : null;
export const DOWN_VEC = _makeVec(0, -1, 0);
export const tempOrigin = _makeVec();
export const tempDir = _makeVec();
export const forwardHoriz = _makeVec();
export const rightHoriz = _makeVec();
export const wishMove = _makeVec();
export const camEuler = _makeEuler();

export function getCollisionMeshes() {
  const layers = syncCformLayerMeshesAlias();
  const targets = [];
  // Primary collision: cformLayerMeshes[0] (Terrain) and cformLayerMeshes[1] (Buildings, Walls, Roofs & Props)
  if (layers[0]) targets.push(layers[0]);
  if (layers[1]) targets.push(layers[1]);
  return targets;
}

// O(1) 2D Spatial Hash Grid over CFORM Terrain & Building triangles (4m x 4m cells)
// Eliminates 4.5M triangle raycasts per frame in JS -> instant <0.05ms floor & wall physics!
let _spatialGrid = null;
let _spatialGridLevel = null;
let _spatialGridVertRef = null;
let _spatialGridVertRef1 = null;

export function ensureSpatialGrid() {
  const layers = syncCformLayerMeshesAlias();
  const m0 = layers[0];
  if (!m0 || !m0.geometry) return null;
  const posAttr = m0.geometry.getAttribute("position");
  if (!posAttr) return null;
  const m1 = layers[1];
  const posAttr1 = m1?.geometry?.getAttribute("position") || null;
  const lvl = typeof currentLevel !== "undefined" ? currentLevel : "l01_escape";
  if (_spatialGrid && _spatialGridLevel === lvl
  && _spatialGridVertRef === posAttr.array
  && _spatialGridVertRef1 === (posAttr1 ? posAttr1.array : null)) {
    return _spatialGrid;
  }

  const pos0 = posAttr.array;
  const pos1 = posAttr1 ? posAttr1.array : null;
  const normAttr = m0.geometry.getAttribute("normal");
  const norm = normAttr ? normAttr.array : null;
  const cellSize = 4.0;
  const buckets = new Map();

  function indexMeshTriangles(mesh, isBuilding) {
    if (!mesh || !mesh.geometry || !mesh.geometry.index) return;
    const pos = isBuilding ? pos1 : pos0;
    if (!pos) return;
    const idx = mesh.geometry.index.array;
    const nIdx = idx.length;
    for (let i = 0; i < nIdx; i += 3) {
      const a = idx[i] * 3, b = idx[i + 1] * 3, c = idx[i + 2] * 3;
      const ax = pos[a], ay = pos[a + 1], az = pos[a + 2];
      const bx = pos[b], by = pos[b + 1], bz = pos[b + 2];
      const cx = pos[c], cy = pos[c + 1], cz = pos[c + 2];
      const minX = Math.min(ax, bx, cx), maxX = Math.max(ax, bx, cx);
      const minZ = Math.min(az, bz, cz), maxZ = Math.max(az, bz, cz);
      // Skip oversized bounding triangles if any
      if (maxX - minX > 64 || maxZ - minZ > 64) continue;
      const gx0 = Math.floor(minX / cellSize), gx1 = Math.floor(maxX / cellSize);
      const gz0 = Math.floor(minZ / cellSize), gz1 = Math.floor(maxZ / cellSize);
      const triTag = isBuilding ? (i | 0x40000000) : i;
      for (let gx = gx0; gx <= gx1; gx++) {
        for (let gz = gz0; gz <= gz1; gz++) {
          const key = (gx * 73856093) ^ (gz * 19349663);
          let arr = buckets.get(key);
          if (!arr) {
            arr = [];
            buckets.set(key, arr);
          }
          arr.push(triTag);
        }
      }
    }
  }

  indexMeshTriangles(layers[0], false);
  indexMeshTriangles(layers[1], true);

  _spatialGrid = {
    cellSize,
    buckets,
    pos0,
    pos1,
    norm,
    idx0: layers[0]?.geometry?.index?.array || null,
    idx1: layers[1]?.geometry?.index?.array || null
  };
  _spatialGridLevel = lvl;
  _spatialGridVertRef = pos0;
  _spatialGridVertRef1 = pos1;
  return _spatialGrid;
}

// Query floor Y at (x, z) strictly below maxY (so indoor ceilings/roof rafters above the player's waist are ignored!)
export function queryFloorHeightAt(x, z, maxY, minY) {
  const grid = ensureSpatialGrid();
  if (!grid) return null;
  const gx = Math.floor(x / grid.cellSize);
  const gz = Math.floor(z / grid.cellSize);
  const key = (gx * 73856093) ^ (gz * 19349663);
  const cell = grid.buckets.get(key);
  if (!cell || cell.length === 0) return null;

  let bestY = -Infinity;

  for (let k = 0; k < cell.length; k++) {
    const tag = cell[k];
    const isBld = (tag & 0x40000000) !== 0;
    const i = tag & 0x3fffffff;
    const idxArr = isBld ? grid.idx1 : grid.idx0;
    const pos = isBld ? grid.pos1 : grid.pos0;
    if (!idxArr || !pos) continue;

    const a = idxArr[i] * 3, b = idxArr[i + 1] * 3, c = idxArr[i + 2] * 3;
    const ay = pos[a + 1], by = pos[b + 1], cy = pos[c + 1];
    const triMinY = Math.min(ay, by, cy);
    if (triMinY > maxY) continue;
    const triMaxY = Math.max(ay, by, cy);
    if (triMaxY < minY || triMaxY <= bestY) continue;

    const ax = pos[a], az = pos[a + 2];
    const bx = pos[b], bz = pos[b + 2];
    const cx = pos[c], cz = pos[c + 2];

    // 2D barycentric test in XZ plane
    const v0x = cx - ax, v0z = cz - az;
    const v1x = bx - ax, v1z = bz - az;
    const v2x = x - ax, v2z = z - az;

    const denom = v0x * v1z - v1x * v0z;
    if (Math.abs(denom) < 1e-6) continue;
    const invDenom = 1.0 / denom;
    const u = (v2x * v1z - v1x * v2z) * invDenom;
    if (u < -0.02 || u > 1.02) continue;
    const v = (v0x * v2z - v2x * v0z) * invDenom;
    if (v < -0.02 || u + v > 1.02) continue;

    // Check triangle normal Y (must be walkable surface, not a vertical wall)
    const e1x = bx - ax, e1y = by - ay, e1z = bz - az;
    const e2x = cx - ax, e2y = cy - ay, e2z = cz - az;
    const nx = e1y * e2z - e1z * e2y;
    const ny = e1z * e2x - e1x * e2z;
    const nz = e1x * e2y - e1y * e2x;
    const nLen = Math.hypot(nx, ny, nz);
    if (nLen < 1e-6 || Math.abs(ny / nLen) < 0.48) continue;

    const hitY = ay + u * (cy - ay) + v * (by - ay);
    if (hitY <= maxY && hitY >= minY && hitY > bestY) {
      bestY = hitY;
    }
  }

  return bestY > -Infinity ? bestY : null;
}

// Fast 2D horizontal wall push/slide against nearby building/steep triangles in the 3x3 cells around player
export function resolveHorizontalWallCollision(footX, footY, footZ, nextX, nextZ, radius) {
  const grid = ensureSpatialGrid();
  if (!grid) return { x: nextX, z: nextZ, blocked: false };
  const gxCenter = Math.floor(nextX / grid.cellSize);
  const gzCenter = Math.floor(nextZ / grid.cellSize);
  const pos = grid.pos1;
  if (!pos) return { x: nextX, z: nextZ, blocked: false };
  const minCheckY = footY + 0.55;
  const maxCheckY = footY + window.studioPlayMode.eyeHeight - 0.15;
  const rSq = radius * radius;
  let outX = nextX, outZ = nextZ, blocked = false;

  for (let dx = -1; dx <= 1; dx++) {
    for (let dz = -1; dz <= 1; dz++) {
      const key = ((gxCenter + dx) * 73856093) ^ ((gzCenter + dz) * 19349663);
      const cell = grid.buckets.get(key);
      if (!cell) continue;
      for (let k = 0; k < cell.length; k++) {
        const tag = cell[k];
        const isBld = (tag & 0x40000000) !== 0;
        if (!isBld) continue; // Only collide walls on buildings/props layer
        const i = tag & 0x3fffffff;
        const idxArr = grid.idx1;
        if (!idxArr) continue;
        const a = idxArr[i] * 3, b = idxArr[i + 1] * 3, c = idxArr[i + 2] * 3;
        const ay = pos[a + 1], by = pos[b + 1], cy = pos[c + 1];
        if (Math.max(ay, by, cy) < minCheckY || Math.min(ay, by, cy) > maxCheckY) continue;

        const ax = pos[a], az = pos[a + 2];
        const bx = pos[b], bz = pos[b + 2];
        const cx = pos[c], cz = pos[c + 2];

        // Check if steep wall triangle
        const e1x = bx - ax, e1y = by - ay, e1z = bz - az;
        const e2x = cx - ax, e2y = cy - ay, e2z = cz - az;
        const nx = e1y * e2z - e1z * e2y;
        const ny = e1z * e2x - e1x * e2z;
        const nz = e1x * e2y - e1y * e2x;
        const nLen = Math.hypot(nx, ny, nz);
        if (nLen < 1e-6 || Math.abs(ny / nLen) > 0.55) continue;

        // Closest point on 2D segment projection of triangle in XZ
        const edges = [[ax, az, bx, bz], [bx, bz, cx, cz], [cx, cz, ax, az]];
        for (let e = 0; e < 3; e++) {
          const x1 = edges[e][0], z1 = edges[e][1], x2 = edges[e][2], z2 = edges[e][3];
          const vx = x2 - x1, vz = z2 - z1;
          const lenSq = vx * vx + vz * vz;
          const tProj = lenSq > 1e-6 ? Math.max(0, Math.min(1, ((outX - x1) * vx + (outZ - z1) * vz) / lenSq)) : 0;
          const px = x1 + tProj * vx, pz = z1 + tProj * vz;
          const distX = outX - px, distZ = outZ - pz;
          const dSq = distX * distX + distZ * distZ;
          if (dSq < rSq && dSq > 1e-8) {
            const d = Math.sqrt(dSq);
            const push = radius - d;
            outX += (distX / d) * push;
            outZ += (distZ / d) * push;
            blocked = true;
          }
        }
      }
    }
  }
  return { x: outX, z: outZ, blocked };
}
