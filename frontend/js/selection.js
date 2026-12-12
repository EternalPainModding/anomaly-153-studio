"use strict";

const MAX_FACES = 6000;
const MAX_GROUPS = 4000;

let activeCtx = null;
let onChange = null;

function registry() {
  return globalThis.StudioAssetRegistry || null;
}

export function bindSelection(ctx, listener) {
  activeCtx = ctx;
  onChange = listener || null;
}

export function hideSourceTriangles(geometry, faceIndices) {
  const indexAttr = geometry && geometry.index;
  if (!indexAttr || !indexAttr.array || !faceIndices) return 0;
  const arr = indexAttr.array;
  let hidden = 0;
  const limit = Math.min(faceIndices.length, MAX_FACES);
  for (let i = 0; i < limit; i++) {
    const base = faceIndices[i] * 3;
    if (base < 0 || base + 2 >= arr.length) continue;
    const anchor = arr[base];
    arr[base + 1] = anchor;
    arr[base + 2] = anchor;
    hidden += 1;
  }
  indexAttr.needsUpdate = true;
  return hidden;
}

function wireId(group, index) {
  const stored = group && group.userData && group.userData.logicId;
  return stored || ("static:" + index);
}

export function syncStaticVisualWireframes(activeRecord) {
  const ctx = activeCtx;
  const root = ctx && ctx.staticRoot;
  if (!root) return;
  const limit = Math.min(root.children.length, MAX_GROUPS);
  const ids = [];
  for (let i = 0; i < limit; i++) {
    const group = root.children[i];
    const id = wireId(group, i);
    group.userData.logicId = id;
    ids.push(id);
  }
  const activeGroup = activeRecord && activeRecord.proxyGroup;
  const activeId = activeGroup && activeGroup.userData ? wireId(activeGroup, -1) : "";
  const api = registry();
  const flags = api ? api.wireVisibilityFor(ids, activeId || null) : null;
  for (let i = 0; i < limit; i++) {
    const wire = root.children[i].userData && root.children[i].userData.selectionWire;
    if (!wire) continue;
    wire.visible = flags ? Boolean(flags[ids[i]]) : root.children[i] === activeGroup;
  }
}

function hideCages(ctx) {
  const root = ctx && ctx.placedRoot;
  if (!root) return;
  const limit = Math.min(root.children.length, MAX_GROUPS);
  for (let i = 0; i < limit; i++) {
    const cage = root.children[i].userData && root.children[i].userData.cage;
    const selected = false;
    if (cage) cage.visible = Boolean(selected);
  }
}

export function clearAll3DSelection() {
  const ctx = activeCtx;
  if (!ctx) return;
  ctx.selected = null;
  syncStaticVisualWireframes(null);
  hideCages(ctx);
  if (ctx.ring) ctx.ring.visible = false;
  if (ctx.transform) ctx.transform.detach();
  if (onChange) onChange(null);
}

export function applyCageVisibility(cage, selected) {
  if (!cage) return;
  cage.visible = Boolean(selected);
}

export function nextMeshToken(group) {
  if (!group.userData) group.userData = {};
  group.userData.meshToken = (group.userData.meshToken || 0) + 1;
  return group.userData.meshToken;
}

export function meshTokenCurrent(group, meshToken) {
  return Boolean(group && group.userData && group.userData.meshToken === meshToken);
}

export function moveInPlace(reg, id, pose, group) {
  const api = registry();
  if (!api || !reg) return { ok: false, copies: 0 };
  const moved = api.moveInPlace(reg, id, pose);
  if (!moved.ok || !group) return moved;
  if (moved.copies !== 1) throw new Error("canonical asset copy invariant broken");
  group.position.set(moved.asset.pose.x, moved.asset.pose.y, moved.asset.pose.z);
  group.rotation.y = (moved.asset.pose.rotY || 0) * Math.PI / 180;
  const scale = moved.asset.pose.scale || 1;
  group.scale.set(scale, scale, scale);
  return moved;
}

function faceList(groupMeta) {
  const start = Math.max(0, groupMeta.start || 0);
  const count = Math.max(0, groupMeta.count || 0);
  const faces = Math.floor(count / 3);
  const list = [];
  const limit = Math.min(faces, MAX_FACES);
  for (let i = 0; i < limit; i++) list.push(Math.floor(start / 3) + i);
  return list;
}

export function proxyForGeomHit(mesh, faceIndex) {
  const ctx = activeCtx;
  const groups = (mesh && mesh.userData && mesh.userData.groupsMeta) || [];
  const offset = faceIndex * 3;
  let chosen = null;
  let chosenIndex = 0;
  const limit = Math.min(groups.length, MAX_GROUPS);
  for (let i = 0; i < limit; i++) {
    const group = groups[i];
    const start = group.start || 0;
    const count = group.count || 0;
    if (offset >= start && offset < start + count) {
      chosen = group;
      chosenIndex = i;
      break;
    }
  }
  if (!chosen || !ctx) return null;
  const logicId = "static:" + chosenIndex + ":" + (chosen.tex || chosenIndex);
  const existing = ctx.staticRoot.getObjectByName(logicId);
  if (existing) return existing.userData.record;
  return buildProxy(mesh, chosen, logicId);
}

function buildProxy(mesh, groupMeta, logicId) {
  const ctx = activeCtx;
  const geometry = mesh.geometry;
  const pos = geometry.getAttribute("position");
  const index = geometry.index && geometry.index.array;
  const faces = faceList(groupMeta);
  if (!pos || !index || !faces.length) return null;
  hideSourceTriangles(geometry, faces);
  const positions = new Float32Array(faces.length * 9);
  const copyLimit = Math.min(faces.length, MAX_FACES);
  for (let i = 0; i < copyLimit; i++) {
    const base = faces[i] * 3;
    for (let v = 0; v < 3; v++) {
      const vi = index[base + v];
      positions[i * 9 + v * 3] = pos.getX(vi);
      positions[i * 9 + v * 3 + 1] = pos.getY(vi);
      positions[i * 9 + v * 3 + 2] = pos.getZ(vi);
    }
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geom.computeVertexNormals();
  const body = new THREE.Mesh(geom, new THREE.MeshLambertMaterial({ color: 0xf5c400, side: THREE.DoubleSide }));
  const group = new THREE.Group();
  group.name = logicId;
  group.add(body);
  const boxWire = new THREE.BoxHelper(body, 0xf5c400);
  const record = { id: logicId, kind: "static", proxyGroup: group, name: groupMeta.tex || "Static visual" };
  record.boxWire = boxWire;
  group.userData.selectionWire = boxWire;
  group.userData.record = record;
  group.userData.logicId = logicId;
  group.userData.kind = "static";
  group.add(boxWire);
  ctx.staticRoot.add(group);
  return record;
}

export function selectRecord(record, object3d) {
  const ctx = activeCtx;
  if (!ctx || !record) return;
  clearAll3DSelection();
  ctx.selected = record;
  if (record.kind === "static") syncStaticVisualWireframes(record);
  if (record.cage) applyCageVisibility(record.cage, true);
  if (ctx.ring && object3d) {
    ctx.ring.position.copy(object3d.position);
    ctx.ring.visible = true;
  }
  if (ctx.transform && object3d && ctx.mode !== "place") {
    ctx.transform.attach(object3d);
    ctx.transform.setMode(ctx.mode || "translate");
  }
  if (onChange) onChange(record);
}

export function selectedRecord() {
  return activeCtx ? activeCtx.selected : null;
}
