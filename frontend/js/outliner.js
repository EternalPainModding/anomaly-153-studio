"use strict";

import { state, MAX_LIST } from "./state.js";

const LAYERS = [
  ["spawns", "Spawns"],
  ["placed", "Placed Objects"],
  ["quests", "Quest Markers"],
  ["terrain", "Terrain"],
  ["buildings", "Buildings"]
];

function match(record) {
  const query = state.filter.trim().toLowerCase();
  if (!query) return true;
  const hay = [record.name, record.section, record.title, record.id, record.visual].join(" ").toLowerCase();
  return hay.indexOf(query) >= 0;
}

function addRow(list, record, hooks) {
  const row = document.createElement("button");
  row.type = "button";
  row.className = "outliner-row";
  row.textContent = record.name || record.title || record.section || record.id || "object";
  row.addEventListener("click", () => hooks.onSelect(record));
  list.appendChild(row);
}

function fillGroup(list, title, records, hooks) {
  const head = document.createElement("h3");
  head.textContent = title;
  list.appendChild(head);
  const limit = Math.min(records.length, MAX_LIST);
  let shown = 0;
  for (let i = 0; i < limit; i++) {
    if (!match(records[i])) continue;
    addRow(list, records[i], hooks);
    shown += 1;
    if (shown >= 250) break;
  }
  if (!shown) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "None";
    list.appendChild(empty);
  }
}

export function renderOutliner() {
  const list = document.getElementById("outlinerList");
  const hooks = renderOutliner.hooks;
  if (!list || !hooks) return;
  list.textContent = "";
  fillGroup(list, "Spawns", state.spawns, hooks);
  fillGroup(list, "Placed Objects", state.placed, hooks);
  fillGroup(list, "Quest Markers", state.quests, hooks);
}

function layerToggle(id, label, hooks) {
  const wrap = document.createElement("label");
  wrap.className = "check";
  const input = document.createElement("input");
  input.type = "checkbox";
  input.checked = state.layers[id] !== false;
  input.addEventListener("change", () => hooks.onLayer(id, input.checked));
  wrap.appendChild(input);
  wrap.appendChild(document.createTextNode(" " + label));
  return wrap;
}

export function mountOutliner(hooks) {
  renderOutliner.hooks = hooks;
  const layers = document.getElementById("layerToggles");
  const search = document.getElementById("outlinerSearch");
  if (layers) {
    const limit = Math.min(LAYERS.length, 8);
    for (let i = 0; i < limit; i++) layers.appendChild(layerToggle(LAYERS[i][0], LAYERS[i][1], hooks));
  }
  if (search) {
    search.addEventListener("input", () => {
      state.filter = search.value.slice(0, 80);
      renderOutliner();
    });
  }
  renderOutliner();
}
