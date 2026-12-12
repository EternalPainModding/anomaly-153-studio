"use strict";

import { state, finite } from "./state.js";
import { getJson } from "./api.js";

const CATEGORIES = [
  ["npc", "NPCs/Squads", "stalker_sections"],
  ["mutant", "Mutants", "mutant_sections"],
  ["prop", "Props/Objects", "quest_and_loot_items"],
  ["anomaly", "Anomalies", "anomaly"],
  ["trigger", "Quest Triggers/Waypoints", "trigger"]
];

const BUILTIN = {
  anomaly: [
    { section: "zone_mine_acidic", name: "Acid anomaly", mesh: "", category: "anomaly" },
    { section: "zone_mine_electric", name: "Electro anomaly", mesh: "", category: "anomaly" },
    { section: "zone_mine_gravitational", name: "Gravi anomaly", mesh: "", category: "anomaly" },
    { section: "zone_mine_thermal", name: "Thermal anomaly", mesh: "", category: "anomaly" }
  ],
  trigger: [
    { section: "space_restrictor", name: "Quest trigger zone", mesh: "", category: "quest_trigger" },
    { section: "waypoint", name: "Quest waypoint", mesh: "", category: "quest_waypoint" }
  ]
};

const MAX_ASSETS = 80;

function labelOf(entry) {
  return String(entry.name || entry.label_en || entry.inv_name || entry.section || "object").slice(0, 80);
}

function arm(entry, hooks) {
  state.armed = {
    section: String(entry.section || "object"),
    mesh: String(entry.visual || entry.mesh || ""),
    category: String(entry.category || "object"),
    name: labelOf(entry)
  };
  hooks.onArm(state.armed);
}

function renderAssetList(items, hooks) {
  const list = document.getElementById("assetList");
  if (!list) return;
  list.textContent = "";
  const limit = Math.min(items.length, MAX_ASSETS);
  for (let i = 0; i < limit; i++) {
    const entry = items[i];
    const button = document.createElement("button");
    button.type = "button";
    button.className = "asset-row";
    button.textContent = labelOf(entry);
    button.addEventListener("click", () => arm(entry, hooks));
    list.appendChild(button);
  }
}

async function loadCategory(category, hooks) {
  if (BUILTIN[category]) {
    renderAssetList(BUILTIN[category], hooks);
    return;
  }
  const query = (document.getElementById("assetSearch")?.value || "").slice(0, 60);
  const data = await getJson("/api/spawns/catalog?category=" + encodeURIComponent(category) + "&q=" + encodeURIComponent(query) + "&limit=80");
  renderAssetList((data && data.items) || [], hooks);
}

export function mountAssets(hooks) {
  const tabs = document.getElementById("assetCategories");
  const search = document.getElementById("assetSearch");
  let active = "npc";
  const limit = Math.min(CATEGORIES.length, 8);
  for (let i = 0; i < limit; i++) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = CATEGORIES[i][1];
    button.dataset.cat = CATEGORIES[i][2];
    button.addEventListener("click", () => {
      active = CATEGORIES[i][2];
      loadCategory(active, hooks);
    });
    tabs.appendChild(button);
  }
  if (search) search.addEventListener("input", () => loadCategory(active, hooks));
  loadCategory("stalker_sections", hooks);
}

function field(label, id, value) {
  const wrap = document.createElement("label");
  wrap.textContent = label;
  const input = document.createElement("input");
  input.id = id;
  input.value = value == null ? "" : String(value);
  wrap.appendChild(input);
  return wrap;
}

export function showInspector(record, hooks) {
  const root = document.getElementById("inspectorFields");
  if (!root) return;
  root.textContent = "";
  if (!record) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "Select an object in the viewport or outliner.";
    root.appendChild(empty);
    return;
  }
  root.appendChild(field("Name", "inspName", record.name || record.title || ""));
  root.appendChild(field("Section", "inspSection", record.section || ""));
  root.appendChild(field("Visual", "inspVisual", record.visual || record.mesh || ""));
  root.appendChild(field("Position X", "inspX", record.x));
  root.appendChild(field("Position Y", "inspY", record.y));
  root.appendChild(field("Position Z", "inspZ", record.z));
  root.appendChild(field("Rotation", "inspRot", record.rotY || 0));
  if (record.kind === "quest") {
    root.appendChild(field("Quest id", "inspQuestId", record.id || ""));
    root.appendChild(field("Objective", "inspObjective", record.objective_type || "reach"));
    root.appendChild(field("Giver", "inspGiver", record.giver || ""));
    root.appendChild(field("Reward", "inspReward", record.reward || ""));
    root.appendChild(field("Dialog", "inspDialog", record.dialog || ""));
  }
  const apply = document.createElement("button");
  apply.type = "button";
  apply.textContent = "Apply";
  apply.addEventListener("click", () => hooks.onApply(readInspector(record)));
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "danger";
  remove.textContent = "Delete";
  remove.addEventListener("click", () => hooks.onDelete(record));
  root.appendChild(apply);
  root.appendChild(remove);
}

function readInspector(record) {
  const next = Object.assign({}, record);
  next.name = document.getElementById("inspName").value.slice(0, 80);
  next.section = document.getElementById("inspSection").value.slice(0, 80);
  next.visual = document.getElementById("inspVisual").value.slice(0, 180);
  next.mesh = next.visual;
  next.x = finite(document.getElementById("inspX").value, record.x || 0);
  next.y = finite(document.getElementById("inspY").value, record.y || 0);
  next.z = finite(document.getElementById("inspZ").value, record.z || 0);
  next.rotY = finite(document.getElementById("inspRot").value, record.rotY || 0);
  if (record.kind === "quest") {
    next.objective_type = document.getElementById("inspObjective").value.slice(0, 24);
    next.giver = document.getElementById("inspGiver").value.slice(0, 80);
    next.reward = document.getElementById("inspReward").value.slice(0, 200);
    next.dialog = document.getElementById("inspDialog").value.slice(0, 2000);
    next.title = next.name;
  }
  return next;
}

export function mountInspector(hooks) {
  showInspector(null, hooks);
}
