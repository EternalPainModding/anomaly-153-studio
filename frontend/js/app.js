"use strict";

import { state, setStatus, finite } from "./state.js";
import { getJson, postJson } from "./api.js";
import { mountOutliner, renderOutliner } from "./outliner.js";
import { mountAssets, mountInspector, showInspector } from "./assets_inspector.js";
import { mountQuests, renderQuestList, setPickCoords } from "./quests.js";
import { exportMod } from "./export.js";
import {
  addPlaced,
  addQuestMarker,
  clearAll3DSelection,
  createViewer,
  loadLevel,
  refreshMarkers,
  removeGroup,
  setLayer,
  setTransformMode
} from "./viewer.js";

let viewer = null;

function placedRecord(obj) {
  return {
    id: obj.id,
    kind: "placed",
    name: obj.name || obj.section || obj.id,
    section: obj.section || "",
    visual: obj.mesh || "",
    mesh: obj.mesh || "",
    category: obj.category || "object",
    x: finite(obj.x, 0),
    y: finite(obj.y, 0),
    z: finite(obj.z, 0),
    rotY: finite(obj.rot_y, 0),
    scale: finite(obj.scale, 1)
  };
}

function questRecord(quest) {
  return Object.assign({ kind: "quest", name: quest.title || quest.id }, quest);
}

function syncScene() {
  state.placed = state.placed.map((obj) => obj.kind ? obj : placedRecord(obj));
  state.quests = state.quests.map(questRecord);
  refreshMarkers(viewer, "placed", state.placed);
  refreshMarkers(viewer, "quest", state.quests);
  renderOutliner();
  renderQuestList({ onFocus: focusRecord });
}

async function reloadPlaced() {
  const data = await getJson("/api/placement?level=" + encodeURIComponent(state.level));
  state.placed = ((data && data.objects) || []).map(placedRecord);
  const quests = await getJson("/api/quests");
  state.quests = ((quests && quests.quests) || []).map(questRecord);
  syncScene();
}

function showSide(name) {
  state.side = name;
  document.getElementById("paneAssets").hidden = name !== "assets";
  document.getElementById("paneInspector").hidden = name !== "inspector";
  document.querySelectorAll("[data-side]").forEach((item) => item.classList.toggle("active", item.dataset.side === name));
}

function focusRecord(record) {
  if (!record) return;
  state.selected = record;
  showSide("inspector");
  showInspector(record, inspectorHooks());
  if (record.group && viewer && viewer.transform) {
    viewer.transform.attach(record.group);
    viewer.controls.target.set(record.x || 0, record.y || 0, record.z || 0);
  }
}

function inspectorHooks() {
  return { onApply: applyInspector, onDelete: deleteSelection };
}

async function applyInspector(record) {
  if (record.kind === "quest") {
    const saved = await postJson("/api/quests", Object.assign({ level: state.level }, record, { title: record.name }));
    if (!saved.ok) return setStatus(saved.message || "Quest update failed");
    state.quests = (saved.quests || []).map(questRecord);
  } else if (record.kind === "placed" && record.id) {
    const saved = await postJson("/api/placement/action", {
      op: "move", id: record.id, level: state.level,
      x: record.x, y: record.y, z: record.z, rot_y: record.rotY,
      name: record.name, section: record.section, mesh: record.mesh
    });
    if (!saved.ok) return setStatus(saved.message || "Update failed");
    state.placed = (saved.objects || []).map(placedRecord);
  } else if (record.group) {
    record.group.position.set(record.x, record.y, record.z);
    record.group.rotation.y = (record.rotY || 0) * Math.PI / 180;
  }
  syncScene();
  setStatus("Updated " + (record.name || record.id));
}

async function deleteSelection(record) {
  if (!record) return;
  if (record.kind === "quest") {
    const saved = await postJson("/api/quests/delete", { id: record.id });
    state.quests = ((saved && saved.quests) || []).map(questRecord);
  } else if (record.kind === "placed") {
    const saved = await postJson("/api/placement/action", { op: "delete", id: record.id, level: state.level });
    state.placed = ((saved && saved.objects) || []).map(placedRecord);
  } else {
    removeGroup(viewer, record);
    state.spawns = state.spawns.filter((item) => item.id !== record.id);
  }
  clearAll3DSelection();
  syncScene();
  showInspector(null, inspectorHooks());
  setStatus("Deleted selection");
}

async function placeArmed(point) {
  const armed = state.armed;
  if (!armed || !point) return;
  const saved = await postJson("/api/placement/action", {
    op: "place",
    level: state.level,
    name: armed.name,
    section: armed.section,
    mesh: armed.mesh,
    category: armed.category,
    x: Number(point.x.toFixed(3)),
    y: Number(point.y.toFixed(3)),
    z: Number(point.z.toFixed(3))
  });
  state.armed = null;
  viewer.armed = null;
  if (!saved.ok) return setStatus(saved.message || "Place failed");
  state.placed = (saved.objects || []).map(placedRecord);
  syncScene();
  setStatus("Placed " + armed.name);
}

async function commitTransform(record) {
  if (!record || record.kind === "spawn" || record.kind === "static") {
    setStatus("Moved " + ((record && record.name) || "selection"));
    renderOutliner();
    showInspector(record, inspectorHooks());
    return;
  }
  if (record.kind === "placed") {
    await postJson("/api/placement/action", {
      op: "move", id: record.id, level: state.level,
      x: record.x, y: record.y, z: record.z, rot_y: record.rotY, scale: record.scale
    });
  }
  if (record.kind === "quest") {
    await postJson("/api/quests", Object.assign({}, record, { level: state.level, title: record.title || record.name }));
  }
  showInspector(record, inspectorHooks());
  setStatus("Transformed " + (record.name || record.id || "object"));
}

async function saveQuest(quest) {
  const saved = await postJson("/api/quests", quest);
  if (!saved.ok) return setStatus(saved.message || "Quest save failed");
  state.quests = (saved.quests || []).map(questRecord);
  syncScene();
  setStatus("Saved quest " + quest.id);
}

async function undo() {
  const result = await postJson("/api/undo", {});
  if (!result.ok) return setStatus(result.message_en || result.message || "Nothing to undo");
  await reloadPlaced();
  setStatus("Undo applied");
}

async function redo() {
  const result = await postJson("/api/redo", {});
  if (!result.ok) return setStatus(result.message_en || result.message || "Nothing to redo");
  await reloadPlaced();
  setStatus("Redo applied");
}

function bindToolbar() {
  document.getElementById("btnUndo").addEventListener("click", undo);
  document.getElementById("btnRedo").addEventListener("click", redo);
  document.getElementById("btnExport").addEventListener("click", exportMod);
  document.getElementById("btnQuests").addEventListener("click", () => {
    state.questsOpen = !state.questsOpen;
    document.getElementById("questDrawer").classList.toggle("open", state.questsOpen);
  });
  document.querySelectorAll("[data-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      state.mode = button.dataset.mode;
      setTransformMode(viewer, state.mode);
      document.querySelectorAll("[data-mode]").forEach((item) => item.classList.toggle("active", item === button));
    });
  });
  document.getElementById("levelSelect").addEventListener("change", async (event) => {
    state.level = event.target.value;
    setStatus("Loading " + state.level);
    await loadLevel(viewer, state.level);
    await reloadPlaced();
    setStatus("Loaded " + state.level);
  });
  document.querySelectorAll("[data-side]").forEach((button) => {
    button.addEventListener("click", () => showSide(button.dataset.side));
  });
}

function bindKeys() {
  window.addEventListener("keydown", (event) => {
    const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement && document.activeElement.tagName);
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
      event.preventDefault();
      if (event.shiftKey) redo();
      else undo();
      return;
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
      event.preventDefault();
      redo();
      return;
    }
    if (typing) return;
    if (event.key === "Escape") clearAll3DSelection();
    if (event.key === "Delete" || event.key === "Backspace") deleteSelection(state.selected);
    if (event.key === "1") setTransformMode(viewer, "translate");
    if (event.key === "2") setTransformMode(viewer, "rotate");
    if (event.key === "3") setTransformMode(viewer, "scale");
  });
}

async function bootLevels() {
  const data = await getJson("/api/levels");
  const select = document.getElementById("levelSelect");
  const levels = (data && data.levels) || [];
  state.levels = levels;
  const limit = Math.min(levels.length, 64);
  for (let i = 0; i < limit; i++) {
    const option = document.createElement("option");
    option.value = levels[i].level;
    option.textContent = levels[i].level;
    if (levels[i].level === "l01_escape") option.selected = true;
    select.appendChild(option);
  }
  if (select.value) state.level = select.value;
}

async function main() {
  viewer = createViewer(document.getElementById("mapCanvas"), {
    onSelect: (record) => {
      state.selected = record;
      if (record) showSide("inspector");
      showInspector(record, inspectorHooks());
    },
    onLevel: (spawns) => {
      state.spawns = spawns || [];
      renderOutliner();
    },
    onPlace: placeArmed,
    onPick: (record) => {
      setPickCoords(record.x, record.y, record.z);
      state.pickQuest = false;
      viewer.pickQuest = false;
      setStatus("Quest target set");
    },
    onTransform: commitTransform,
    onEmpty: () => {
      if (state.armed) return;
      clearAll3DSelection();
      state.selected = null;
      showInspector(null, inspectorHooks());
    }
  });
  mountOutliner({
    onSelect: focusRecord,
    onLayer: (layer, visible) => {
      state.layers[layer] = visible;
      setLayer(viewer, layer, visible);
    }
  });
  mountAssets({ onArm: (armed) => { viewer.armed = armed; state.armed = armed; setStatus("Click the viewport to place " + armed.name); } });
  mountInspector(inspectorHooks());
  mountQuests({
    onSave: saveQuest,
    onPick: () => {
      state.pickQuest = true;
      viewer.pickQuest = true;
      state.questsOpen = true;
      document.getElementById("questDrawer").classList.add("open");
      setStatus("Pick in 3D: click a point in the viewport");
    },
    onDelete: async (quest) => {
      if (!quest.id) return;
      await deleteSelection(questRecord(quest));
    },
    onFocus: (quest) => focusRecord(questRecord(quest))
  });
  bindToolbar();
  bindKeys();
  document.querySelector("[data-mode='translate']").classList.add("active");
  document.querySelector("[data-side='assets']").classList.add("active");
  await bootLevels();
  setStatus("Loading " + state.level);
  await loadLevel(viewer, state.level);
  await reloadPlaced();
  setStatus("Anomaly Studio ready");
}

main();
