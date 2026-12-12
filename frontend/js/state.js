"use strict";

export const MAX_LIST = 4000;

export const state = {
  level: "l01_escape",
  mode: "translate",
  levels: [],
  spawns: [],
  placed: [],
  quests: [],
  armed: null,
  pickQuest: false,
  layers: { spawns: true, placed: true, quests: true, terrain: true, buildings: true },
  filter: "",
  side: "assets",
  questsOpen: false,
  selected: null,
  status: "Ready"
};

export function setStatus(text) {
  state.status = String(text || "Ready").slice(0, 240);
  const line = document.getElementById("statusLine");
  if (line) line.textContent = state.status;
}

export function finite(value, fallback) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}
