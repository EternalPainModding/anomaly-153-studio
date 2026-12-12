"use strict";

import { finite } from "./state.js";
import { getBuffer, getJson } from "./api.js";
import {
  bindSelection,
  clearAll3DSelection,
  meshTokenCurrent,
  moveInPlace,
  nextMeshToken,
  proxyForGeomHit,
  selectRecord
} from "./selection.js";

const MAX_SPAWNS = 4000;
const MAX_VERTS = 5_000_000;
const GEOM_TILE = 0x324F4547;
const GEOM_PLAIN = 0x4D4F4547;

function registry() {
  return globalThis.StudioAssetRegistry;
}

function disposeMaterial(material) {
  if (!material || material.userData?.shared) return;
  if (typeof material.dispose === "function") material.dispose();
}

export function disposeObject3D(root) {
  if (!root || typeof root.traverse !== "function") return;
  let seen = 0;
  root.traverse((obj) => {
    if (seen++ > 200000) return;
    if (obj.geometry && !obj.geometry.userData?.shared && obj.geometry.dispose) obj.geometry.dispose();
    const mats = Array.isArray(obj.material) ? obj.material : (obj.material ? [obj.material] : []);
    const limit = Math.min(mats.length, 64);
    for (let i = 0; i < limit; i++) disposeMaterial(mats[i]);
  });
}

function showWebglNotice(text) {
  const note = document.getElementById("webglContextNotice");
  if (!note) return;
  note.hidden = !text;
  note.textContent = text || "";
}

function beginLevelLoad(ctx, levelName) {
  const api = registry();
  if (!ctx.loadState && api) ctx.loadState = api.createLoadState();
  if (ctx.loadState && api) {
    ctx.generation = api.nextGeneration(ctx.loadState);
    return ctx.generation;
  }
  if (ctx.abort) ctx.abort.abort();
  ctx.abort = new AbortController();
  ctx.generation = (ctx.generation || 0) + 1;
  return ctx.generation;
}

function loadIsCurrent(ctx, generation) {
  const api = registry();
  if (ctx.loadState && api) return api.isCurrentGeneration(ctx.loadState, generation);
  return generation === ctx.generation;
}

function signalOf(ctx) {
  if (ctx.loadState && ctx.loadState.abort) return ctx.loadState.abort.signal;
  return ctx.abort ? ctx.abort.signal : undefined;
}

function clearRoot(ctx, key) {
  const root = ctx[key];
  if (!root) return;
  let guard = 0;
  while (root.children.length && guard < MAX_SPAWNS) {
    const child = root.children[0];
    root.remove(child);
    disposeObject3D(child);
    guard += 1;
  }
}

function parseGeom(buffer) {
  if (!buffer || buffer.byteLength < 16) return null;
  const view = new DataView(buffer);
  const magic = view.getUint32(0, true);
  const verts = view.getUint32(4, true);
  const inds = view.getUint32(8, true);
  const jsonLen = view.getUint32(12, true);
  if ((magic !== GEOM_TILE && magic !== GEOM_PLAIN) || verts <= 0 || verts > MAX_VERTS || inds <= 0) return null;
  const hasTile = magic === GEOM_TILE;
  const idxOff = 16 + jsonLen + verts * (hasTile ? 40 : 32);
  if (idxOff + inds * 4 > buffer.byteLength) return null;
  let groups = [];
  try {
    const raw = new TextDecoder("utf-8").decode(new Uint8Array(buffer, 16, jsonLen)).trim();
    groups = JSON.parse(raw);
  } catch (err) {
    groups = [];
  }
  return { verts, inds, groups: Array.isArray(groups) ? groups : [], hasTile, jsonLen, idxOff };
}

function addGeomMesh(ctx, buffer) {
  const parsed = parseGeom(buffer);
  if (!parsed) return;
  const posOff = 16 + parsed.jsonLen;
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(buffer, posOff, parsed.verts * 3), 3));
  geom.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(buffer, posOff + parsed.verts * 12, parsed.verts * 3), 3));
  geom.setAttribute("uv", new THREE.BufferAttribute(new Float32Array(buffer, posOff + parsed.verts * 24, parsed.verts * 2), 2));
  geom.setIndex(new THREE.BufferAttribute(new Uint32Array(buffer, parsed.idxOff, parsed.inds), 1));
  const limit = Math.min(parsed.groups.length, 512);
  for (let i = 0; i < limit; i++) geom.addGroup(parsed.groups[i].start || 0, parsed.groups[i].count || 0, 0);
  const mesh = new THREE.Mesh(geom, new THREE.MeshLambertMaterial({ color: 0x9a9a9a, side: THREE.DoubleSide }));
  mesh.name = "LevelGeom";
  mesh.userData = { kind: "geom", layer: "buildings", groupsMeta: parsed.groups };
  mesh.visible = ctx.layers.buildings !== false;
  ctx.geomRoot.add(mesh);
}

function addCformMesh(ctx, buffer) {
  if (!buffer || buffer.byteLength < 60) return;
  const view = new DataView(buffer);
  const verts = view.getUint32(4, true);
  const tris = view.getUint32(8, true);
  if (verts <= 0 || verts > MAX_VERTS || tris <= 0) return;
  const minX = view.getFloat32(12, true);
  const minY = view.getFloat32(16, true);
  const minZ = view.getFloat32(20, true);
  const maxX = view.getFloat32(24, true);
  const maxY = view.getFloat32(28, true);
  const maxZ = view.getFloat32(32, true);
  const terrain = view.getUint32(36, true);
  ctx.bounds = { minX, minY, minZ, maxX, maxY, maxZ };
  if (terrain <= 0) return;
  const indexOff = 60 + verts * 24;
  if (indexOff + Math.min(terrain, tris) * 12 > buffer.byteLength) return;
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(buffer, 60, verts * 3), 3));
  geom.setAttribute("color", new THREE.BufferAttribute(new Float32Array(buffer, 60 + verts * 12, verts * 3), 3));
  geom.setIndex(new THREE.BufferAttribute(new Uint32Array(buffer, indexOff, Math.min(terrain, tris) * 3), 1));
  geom.computeVertexNormals();
  const mesh = new THREE.Mesh(geom, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
  mesh.name = "LevelTerrain";
  mesh.userData = { kind: "terrain", layer: "terrain" };
  mesh.visible = ctx.layers.terrain !== false;
  ctx.terrainRoot.add(mesh);
}

function normalizeSpawn(sp, index) {
  const pos = Array.isArray(sp.position) ? sp.position : [sp.x, sp.y, sp.z];
  return {
    id: "spawn:" + index,
    kind: "spawn",
    index,
    name: String(sp.entity_name || sp.name || ("spawn_" + index)).slice(0, 80),
    section: String(sp.section_name || sp.section || "").slice(0, 80),
    visual: String(sp.visual || "").slice(0, 180),
    x: finite(pos && pos[0], 0),
    y: finite(pos && pos[1], 0),
    z: finite(pos && pos[2], 0),
    rotY: finite(sp.rotation && sp.rotation[1], 0)
  };
}

function markerMesh(color) {
  const geom = new THREE.OctahedronGeometry(0.55, 0);
  geom.userData = { shared: false };
  return new THREE.Mesh(geom, new THREE.MeshStandardMaterial({ color, roughness: 0.35, metalness: 0.05 }));
}

function addMarkerGroup(parent, record, color) {
  const group = new THREE.Group();
  group.name = record.id;
  group.position.set(record.x || 0, record.y || 0, record.z || 0);
  group.rotation.y = (record.rotY || 0) * Math.PI / 180;
  const marker = markerMesh(color);
  marker.name = "marker";
  marker.position.y = 1.1;
  group.add(marker);
  const cage = new THREE.BoxHelper(marker, 0xf5c400);
  cage.visible = false;
  group.add(cage);
  group.userData = {
    isSpawnEntity: record.kind === "spawn",
    isCanonicalAsset: true,
    kind: record.kind,
    record,
    cage,
    logicId: record.id
  };
  record.group = group;
  record.cage = cage;
  parent.add(group);
  return group;
}

function remember(ctx, record) {
  const api = registry();
  if (!api) return;
  if (!ctx.assetReg) ctx.assetReg = api.createRegistry();
  if (!api.countById(ctx.assetReg, record.id)) {
    api.upsertAsset(ctx.assetReg, record.id, {
      pose: { x: record.x, y: record.y, z: record.z, rotY: record.rotY || 0, scale: record.scale || 1 },
      kind: record.kind,
      mesh: record.visual || record.mesh || ""
    });
  }
}

function addSpawns(ctx, spawns) {
  const limit = Math.min(spawns.length, MAX_SPAWNS);
  ctx.spawnRecords = [];
  for (let i = 0; i < limit; i++) {
    const record = normalizeSpawn(spawns[i] || {}, i);
    addMarkerGroup(ctx.spawnRoot, record, 0xd0d0d0);
    if (!record.group.userData.isSpawnEntity) throw new Error("spawn group must be one entity");
    remember(ctx, record);
    ctx.spawnRecords.push(record);
  }
  ctx.spawnRoot.visible = ctx.layers.spawns !== false;
}

export async function attachMesh(group, meshPath, levelName) {
  if (!group || !meshPath) return;
  const meshToken = nextMeshToken(group);
  const data = await getJson("/api/ogf/" + encodeURIComponent(meshPath) + "?level=" + encodeURIComponent(levelName || ""));
  if (!meshTokenCurrent(group, meshToken) || !group.parent) return;
  if (!data || data.error || !data.positions) return;
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(data.positions, 3));
  if (data.normals && data.normals.length === data.positions.length) {
    geom.setAttribute("normal", new THREE.Float32BufferAttribute(data.normals, 3));
  } else {
    geom.computeVertexNormals();
  }
  if (data.indices) geom.setIndex(data.indices);
  const mesh = new THREE.Mesh(geom, new THREE.MeshStandardMaterial({ color: 0xf5c400, roughness: 0.55, side: THREE.DoubleSide }));
  mesh.name = "ogf";
  group.add(mesh);
  const marker = group.getObjectByName("marker");
  if (marker) marker.visible = false;
}

function frameBounds(ctx) {
  const box = ctx.bounds || { minX: -20, minY: 0, minZ: -20, maxX: 20, maxY: 8, maxZ: 20 };
  const cx = (box.minX + box.maxX) * 0.5;
  const cy = (box.minY + box.maxY) * 0.5;
  const cz = (box.minZ + box.maxZ) * 0.5;
  ctx.controls.target.set(cx, cy, cz);
  ctx.camera.position.set(cx + 24, cy + 28, cz + 36);
  ctx.controls.update();
}

export async function loadLevel(ctx, levelName) {
  const generation = beginLevelLoad(ctx, levelName);
  ctx.levelName = levelName;
  clearAll3DSelection();
  clearRoot(ctx, "terrainRoot");
  clearRoot(ctx, "geomRoot");
  clearRoot(ctx, "staticRoot");
  clearRoot(ctx, "spawnRoot");
  if (ctx.assetReg && registry()) registry().syncToIds(ctx.assetReg, []);
  const enc = encodeURIComponent(levelName);
  let cformBuf = null;
  let geomBuf = null;
  let spawns = { spawns: [] };
  try {
    const signal = signalOf(ctx);
    cformBuf = await getBuffer("/api/level_cform_bin/" + enc, signal);
    if (!loadIsCurrent(ctx, generation)) return;
    geomBuf = await getBuffer("/api/level_geom/" + enc, signal);
    if (!loadIsCurrent(ctx, generation)) return;
    spawns = await getJson("/api/level_spawns/" + enc);
  } catch (err) {
    if (!loadIsCurrent(ctx, generation) || (err && err.name === "AbortError")) return;
  }
  if (!loadIsCurrent(ctx, generation)) return;
  addCformMesh(ctx, cformBuf);
  addGeomMesh(ctx, geomBuf);
  addSpawns(ctx, (spawns && spawns.spawns) || []);
  frameBounds(ctx);
  if (ctx.onLevel) ctx.onLevel(ctx.spawnRecords || []);
}

function raycast(ctx, event) {
  const rect = ctx.renderer.domElement.getBoundingClientRect();
  const x = ((event.clientX - rect.left) / Math.max(rect.width, 1)) * 2 - 1;
  const y = -((event.clientY - rect.top) / Math.max(rect.height, 1)) * 2 + 1;
  ctx.pointer.set(x, y);
  ctx.raycaster.setFromCamera(ctx.pointer, ctx.camera);
  const roots = [ctx.spawnRoot, ctx.placedRoot, ctx.questRoot, ctx.staticRoot, ctx.geomRoot, ctx.terrainRoot];
  return ctx.raycaster.intersectObjects(roots, true);
}

function hitRecord(hit) {
  let node = hit && hit.object;
  let guard = 0;
  while (node && guard < 16) {
    if (node.userData && node.userData.record) return { record: node.userData.record, object: node.userData.record.group || node };
    if (node.userData && node.userData.kind === "geom") return { geom: node, face: hit.faceIndex };
    node = node.parent;
    guard += 1;
  }
  return null;
}

function pointerPoint(ctx, event) {
  const hits = raycast(ctx, event);
  if (hits.length && hits[0].point) return { hits, point: hits[0].point };
  const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  const point = new THREE.Vector3();
  if (ctx.raycaster.ray.intersectPlane(plane, point)) return { hits, point };
  return { hits, point: null };
}

function onPointerUp(ctx, event) {
  if (ctx.dragging) {
    ctx.dragging = false;
    return;
  }
  const picked = pointerPoint(ctx, event);
  if (ctx.pickQuest && ctx.onPick && picked.point) {
    ctx.onPick({ x: picked.point.x, y: picked.point.y, z: picked.point.z });
    return;
  }
  if (ctx.armed && picked.point && ctx.onPlace) {
    ctx.onPlace(picked.point);
    return;
  }
  if (!picked.hits.length) {
    if (ctx.onEmpty) ctx.onEmpty();
    else clearAll3DSelection();
    return;
  }
  const found = hitRecord(picked.hits[0]);
  if (found && found.geom) {
    const record = proxyForGeomHit(found.geom, found.face || 0);
    if (record) selectRecord(record, record.proxyGroup);
    return;
  }
  if (found && found.record) selectRecord(found.record, found.object);
}

function commitObject(ctx) {
  const obj = ctx.transform && ctx.transform.object;
  const record = obj && obj.userData && obj.userData.record;
  if (!record) return;
  record.x = Number(obj.position.x.toFixed(3));
  record.y = Number(obj.position.y.toFixed(3));
  record.z = Number(obj.position.z.toFixed(3));
  record.rotY = Number((obj.rotation.y * 180 / Math.PI).toFixed(3));
  record.scale = Number((obj.scale.x || 1).toFixed(3));
  if (ctx.assetReg) moveInPlace(ctx.assetReg, record.id, record, obj);
  if (ctx.onTransform) ctx.onTransform(record);
}

function onWebglContextLost(ctx, event) {
  if (event) event.preventDefault();
  ctx.webglLost = true;
  showWebglNotice("WebGL context lost. The 3D view will reload when the browser restores the graphics context.");
}

function onWebglContextRestored(ctx) {
  ctx.webglLost = false;
  showWebglNotice("");
  loadLevel(ctx, ctx.levelName || "l01_escape");
}

function animate(ctx) {
  requestAnimationFrame(() => animate(ctx));
  if (ctx.webglLost) return;
  if (ctx.controls) ctx.controls.update();
  ctx.renderer.render(ctx.scene, ctx.camera);
}

function makeContext(scene, camera, renderer, controls, transform, hooks) {
  return {
    scene, camera, renderer, controls, transform,
    terrainRoot: new THREE.Group(),
    geomRoot: new THREE.Group(),
    staticRoot: new THREE.Group(),
    spawnRoot: new THREE.Group(),
    placedRoot: new THREE.Group(),
    questRoot: new THREE.Group(),
    raycaster: new THREE.Raycaster(),
    pointer: new THREE.Vector2(),
    layers: { spawns: true, placed: true, quests: true, terrain: true, buildings: true },
    mode: "translate",
    dragging: false,
    onLevel: hooks.onLevel,
    onPlace: hooks.onPlace,
    onPick: hooks.onPick,
    onTransform: hooks.onTransform,
    onEmpty: hooks.onEmpty,
    armed: null,
    pickQuest: false
  };
}

function addSceneLights(scene) {
  scene.add(new THREE.HemisphereLight(0xfff4d0, 0x1a1a1a, 0.95));
  const sun = new THREE.DirectionalLight(0xfff1c2, 0.7);
  sun.position.set(80, 140, 40);
  scene.add(sun);
  const grid = new THREE.GridHelper(80, 40, 0xf5c400, 0x2a2a2a);
  scene.add(grid);
}

function bindViewerInput(ctx, canvas) {
  const dom = ctx.renderer.domElement;
  dom.addEventListener("webglcontextlost", (event) => onWebglContextLost(ctx, event), false);
  dom.addEventListener("webglcontextrestored", () => onWebglContextRestored(ctx), false);
  ctx.transform.addEventListener("dragging-changed", (event) => {
    ctx.dragging = Boolean(event.value);
    ctx.controls.enabled = !event.value;
    if (!event.value) commitObject(ctx);
  });
  dom.addEventListener("pointerup", (event) => onPointerUp(ctx, event));
  const resize = () => {
    const width = Math.max(canvas.clientWidth, 1);
    const height = Math.max(canvas.clientHeight, 1);
    ctx.camera.aspect = width / height;
    ctx.camera.updateProjectionMatrix();
    ctx.renderer.setSize(width, height, false);
  };
  resize();
  window.addEventListener("resize", resize);
}

export function createViewer(canvas, hooks) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x070707);
  scene.fog = new THREE.FogExp2(0x070707, 0.0012);
  const camera = new THREE.PerspectiveCamera(60, 1, 0.1, 8000);
  camera.position.set(18, 16, 28);
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  canvas.appendChild(renderer.domElement);
  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  const transform = new THREE.TransformControls(camera, renderer.domElement);
  transform.setSize(0.85);
  scene.add(transform);
  addSceneLights(scene);
  const ctx = makeContext(scene, camera, renderer, controls, transform, hooks);
  ctx.staticRoot.name = "StaticVisualCanonicalRoot";
  scene.add(ctx.terrainRoot, ctx.geomRoot, ctx.staticRoot, ctx.spawnRoot, ctx.placedRoot, ctx.questRoot);
  const ringGeom = new THREE.RingGeometry(1.2, 1.55, 28);
  ringGeom.rotateX(-Math.PI / 2);
  ctx.ring = new THREE.Mesh(ringGeom, new THREE.MeshBasicMaterial({ color: 0xf5c400, side: THREE.DoubleSide, transparent: true, opacity: 0.85, depthTest: false }));
  ctx.ring.visible = false;
  scene.add(ctx.ring);
  bindSelection(ctx, hooks.onSelect);
  bindViewerInput(ctx, canvas);
  animate(ctx);
  return ctx;
}

export function setTransformMode(ctx, mode) {
  const allowed = mode === "rotate" || mode === "scale" ? mode : "translate";
  ctx.mode = allowed;
  if (ctx.transform) ctx.transform.setMode(allowed);
}

export function setLayer(ctx, layer, visible) {
  ctx.layers[layer] = Boolean(visible);
  if (layer === "spawns") ctx.spawnRoot.visible = Boolean(visible);
  if (layer === "placed") ctx.placedRoot.visible = Boolean(visible);
  if (layer === "quests") ctx.questRoot.visible = Boolean(visible);
  if (layer === "terrain") ctx.terrainRoot.visible = Boolean(visible);
  if (layer === "buildings") ctx.geomRoot.visible = Boolean(visible);
}

export function addPlaced(ctx, record) {
  const group = addMarkerGroup(ctx.placedRoot, record, 0xf5c400);
  remember(ctx, record);
  if (record.mesh) attachMesh(group, record.mesh, ctx.levelName);
  return group;
}

export function addQuestMarker(ctx, record) {
  const group = addMarkerGroup(ctx.questRoot, record, 0xffdf6b);
  group.userData.isSpawnEntity = false;
  remember(ctx, record);
  return group;
}

export function removeGroup(ctx, record) {
  if (!record || !record.group) return;
  const parent = record.group.parent;
  if (parent) parent.remove(record.group);
  disposeObject3D(record.group);
  record.group = null;
}

export function refreshMarkers(ctx, kind, records) {
  const rootName = kind === "quest" ? "questRoot" : "placedRoot";
  clearRoot(ctx, rootName);
  const limit = Math.min(records.length, MAX_SPAWNS);
  for (let i = 0; i < limit; i++) {
    const source = records[i];
    const record = Object.assign({ kind }, source, { id: source.id || (kind + ":" + i) });
    if (kind === "quest") addQuestMarker(ctx, record);
    else addPlaced(ctx, record);
    records[i] = record;
  }
}

export function groundPoint(ctx, event) {
  const hits = raycast(ctx, event);
  if (hits.length && hits[0].point) return hits[0].point;
  return null;
}

export { clearAll3DSelection };
