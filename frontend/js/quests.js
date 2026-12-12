"use strict";

import { state, finite } from "./state.js";

const OBJECTIVES = ["reach", "fetch", "eliminate", "talk", "defend"];
const MAX_QUESTS = 200;

function valueOf(id) {
  const node = document.getElementById(id);
  return node ? node.value : "";
}

export function readQuestForm() {
  const objective = valueOf("questObjective");
  return {
    id: valueOf("questId").trim().slice(0, 64),
    title: valueOf("questTitle").trim().slice(0, 120),
    description: valueOf("questDescription").trim().slice(0, 2000),
    giver: valueOf("questGiver").trim().slice(0, 80),
    objective_type: OBJECTIVES.indexOf(objective) >= 0 ? objective : "reach",
    level: state.level,
    x: finite(valueOf("questX"), 0),
    y: finite(valueOf("questY"), 0),
    z: finite(valueOf("questZ"), 0),
    reward: valueOf("questReward").trim().slice(0, 200),
    dialog: valueOf("questDialog").trim().slice(0, 2000)
  };
}

export function fillQuestForm(quest) {
  const map = {
    questId: quest.id || "",
    questTitle: quest.title || "",
    questDescription: quest.description || "",
    questGiver: quest.giver || "",
    questObjective: quest.objective_type || "reach",
    questX: quest.x || 0,
    questY: quest.y || 0,
    questZ: quest.z || 0,
    questReward: quest.reward || "",
    questDialog: quest.dialog || ""
  };
  const keys = Object.keys(map);
  const limit = Math.min(keys.length, 16);
  for (let i = 0; i < limit; i++) {
    const node = document.getElementById(keys[i]);
    if (node) node.value = map[keys[i]];
  }
}

export function setPickCoords(x, y, z) {
  const qx = document.getElementById("questX");
  const qy = document.getElementById("questY");
  const qz = document.getElementById("questZ");
  if (qx) qx.value = String(finite(x, 0));
  if (qy) qy.value = String(finite(y, 0));
  if (qz) qz.value = String(finite(z, 0));
}

function addQuestRow(list, quest, hooks) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "outliner-row";
  button.textContent = (quest.id || "quest") + " - " + (quest.title || "");
  button.addEventListener("click", () => {
    fillQuestForm(quest);
    hooks.onFocus(quest);
  });
  list.appendChild(button);
}

export function renderQuestList(hooks) {
  const list = document.getElementById("questList");
  if (!list) return;
  list.textContent = "";
  const limit = Math.min(state.quests.length, MAX_QUESTS);
  for (let i = 0; i < limit; i++) addQuestRow(list, state.quests[i], hooks);
}

export function mountQuests(hooks) {
  const save = document.getElementById("questSave");
  const pick = document.getElementById("questPick");
  const remove = document.getElementById("questDelete");
  if (save) save.addEventListener("click", () => hooks.onSave(readQuestForm()));
  if (pick) pick.addEventListener("click", () => hooks.onPick());
  if (remove) remove.addEventListener("click", () => hooks.onDelete(readQuestForm()));
  renderQuestList(hooks);
}
