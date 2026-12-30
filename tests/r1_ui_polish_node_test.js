/* R1 endless-v02-069: executed coverage for tests/test_ui_polish.py.
 * Loads the real frontend/studio_redesign.js (auto-applying IIFE) under a
 * tiny DOM and drives it: group membership, move-not-clone, overflow menu
 * open/close/position, short labels, idempotent re-apply, late controls.
 * A broken grouping/overflow guard fails here, not only in a grep.
 */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const SOURCE = path.join(ROOT, "frontend", "studio_redesign.js");
let passed = 0, failed = 0;
function ok(cond, name, extra) {
  if (cond) passed++;
  else { failed++; console.error("FAIL:", name, extra || ""); }
}
function eq(actual, expected, name) {
  const a = JSON.stringify(actual), e = JSON.stringify(expected);
  ok(a === e, name, `\n  got: ${a}\n  exp: ${e}`);
}

/* ---- minimal DOM (groups, overflow, closest/contains, :scope child) ---- */
class ClassList {
  constructor() { this._s = new Set(); }
  add(...n) { n.forEach((x) => this._s.add(x)); }
  remove(...n) { n.forEach((x) => this._s.delete(x)); }
  contains(n) { return this._s.has(n); }
  toggle(n, f) { const on = f === undefined ? !this._s.has(n) : !!f; on ? this._s.add(n) : this._s.delete(n); return on; }
  get value() { return [...this._s].join(" "); }
}
const camel = (n) => n.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
function parseCompound(comp) {
  const r = { tag: null, id: null, classes: [], attrs: [] };
  const re = /([#.])([\w-]+)|\[([^\]]+)\]|([a-zA-Z][\w-]*)/g;
  let m;
  while ((m = re.exec(comp))) {
    if (m[1] === "#") r.id = m[2];
    else if (m[1] === ".") r.classes.push(m[2]);
    else if (m[3] !== undefined) {
      const am = m[3].match(/^([^\s~^$*]+)\s*(?:[~^$*]?=)\s*(?:"([^"]*)"|'([^']*)'|([^\s]+))?$/);
      r.attrs.push(am ? { name: am[1], value: am[2] !== undefined ? am[2] : am[3] !== undefined ? am[3] : am[4] }
        : { name: m[3], value: undefined });
    } else r.tag = m[4].toLowerCase();
  }
  return r;
}
function matchesCompound(el, comp) {
  const c = parseCompound(comp);
  if (c.tag && el.tagName.toLowerCase() !== c.tag) return false;
  if (c.id !== null && el.id !== c.id) return false;
  if (c.classes.some((x) => !el.classList.contains(x))) return false;
  return c.attrs.every((a) => {
    const v = Object.prototype.hasOwnProperty.call(el.attributes, a.name)
      ? el.attributes[a.name] : el.dataset[camel(a.name)];
    return a.value === undefined ? (v !== undefined && v !== null) : String(v) === a.value;
  });
}
function parseSelector(sel) {
  const parts = []; let comb = " ";
  for (const tok of String(sel).trim().match(/[^\s>]+|>/g) || []) {
    if (tok === ">") { comb = ">"; continue; }
    parts.push({ comb, comp: tok }); comb = " ";
  }
  return parts;
}
function matchesFrom(el, parts, i, root) {
  if (i < 0) return true;
  const p = parts[i];
  if (p.comp === ":scope") return el === root && matchesFrom(el, parts, i - 1, root);
  if (!matchesCompound(el, p.comp)) return false;
  if (i === 0) return true;
  if (p.comb === ">") { const par = el.parentElement; return par ? matchesFrom(par, parts, i - 1, root) : false; }
  let n = el.parentElement;
  while (n) { if (matchesFrom(n, parts, i - 1, root)) return true; n = n.parentElement; }
  return false;
}
class El {
  constructor(doc, tag) {
    this._doc = doc; this.tagName = String(tag).toUpperCase();
    this.children = []; this.parentElement = null; this.attributes = {};
    this.dataset = {}; this.classList = new ClassList(); this.style = {};
    this.listeners = {}; this.textContent = ""; this.value = ""; this.open = false;
    this.title = ""; this.focused = false; this._id = ""; this._rect = { left: 0, top: 0, bottom: 20, width: 100, height: 20 };
  }
  get id() { return this._id; }
  set id(v) { this._id = String(v || ""); if (this._id) this._doc.register(this); }
  setAttribute(n, v) { this.attributes[n] = String(v); if (n === "id") this.id = v; }
  getAttribute(n) { return Object.prototype.hasOwnProperty.call(this.attributes, n) ? this.attributes[n] : null; }
  appendChild(c) { if (!c) return c; if (c.parentElement) c.parentElement.removeChild(c); c.parentElement = this; this.children.push(c); return c; }
  insertBefore(n, ref) {
    if (!n) return n; if (n.parentElement) n.parentElement.removeChild(n);
    const i = ref ? this.children.indexOf(ref) : -1;
    if (i < 0) return this.appendChild(n);
    this.children.splice(i, 0, n); n.parentElement = this; return n;
  }
  removeChild(c) { this.children = this.children.filter((x) => x !== c); if (c.parentElement === this) c.parentElement = null; return c; }
  remove() { if (this.parentElement) this.parentElement.removeChild(this); }
  contains(n) { let x = n; while (x) { if (x === this) return true; x = x.parentElement; } return false; }
  closest(sel) { let x = this; while (x) { if (matchesCompound(x, sel)) return x; x = x.parentElement; } return null; }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  removeEventListener(t, fn) { this.listeners[t] = (this.listeners[t] || []).filter((f) => f !== fn); }
  dispatchEvent(ev) {
    ev.target = ev.target || this;
    const chain = []; let n = this;
    while (n) { chain.push(n); n = n.parentElement; }
    for (const node of chain) { ev.currentTarget = node; (node.listeners[ev.type] || []).slice().forEach((f) => f(ev)); }
    ev.currentTarget = this._doc; (this._doc._listeners[ev.type] || []).slice().forEach((f) => f(ev));
    return true;
  }
  click() { return this.dispatchEvent({ type: "click", button: 0, clientX: 0, clientY: 0 }); }
  focus() { this.focused = true; }
  blur() { this.focused = false; }
  getBoundingClientRect() { return this._rect; }
  get childElementCount() { return this.children.length; }
  get className() { return [...this.classList._s].join(" "); }
  set className(v) { this.classList._s = new Set(String(v || "").split(/\s+/).filter(Boolean)); }
  querySelector(sel) { return this._doc.getAll(sel, this).find((e) => this.contains(e)) || null; }
  querySelectorAll(sel) { return this._doc.getAll(sel, this).filter((e) => this.contains(e)); }
}
function createDocument() {
  const registry = new Map(), docListeners = {};
  const html = new El(null, "html"), head = new El(null, "head"), body = new El(null, "body");
  html.appendChild(head); html.appendChild(body);
  const doc = {
    body, documentElement: html, head, _listeners: docListeners,
    register(el) { if (el && el.id) registry.set(el.id, el); return el; },
    getElementById(id) { return registry.get(id) || null; },
    createElement(tag) { return new El(doc, tag); },
    addEventListener(t, fn) { (docListeners[t] = docListeners[t] || []).push(fn); },
    removeEventListener(t, fn) { docListeners[t] = (docListeners[t] || []).filter((f) => f !== fn); },
    dispatchEvent(ev) { ev.target = ev.target || doc; ev.currentTarget = doc; (docListeners[ev.type] || []).slice().forEach((f) => f(ev)); return true; },
    _all() { const out = []; const w = (e) => { for (const c of e.children) { out.push(c); w(c); } }; w(html); return out; },
    getAll(sel, root) { const p = parseSelector(sel); return this._all().filter((e) => matchesFrom(e, p, p.length - 1, root)); },
    querySelector(sel) { return this.getAll(sel, null)[0] || null; },
    querySelectorAll(sel) { return this.getAll(sel, null); },
  };
  html._doc = doc; head._doc = doc; body._doc = doc;
  return doc;
}

function loadScript(doc, win, timers) {
  const sandbox = {
    document: doc, window: win, console,
    setTimeout: (fn) => { timers.timeouts.push(fn); return 1; },
    setInterval: (fn) => { timers.intervals.push(fn); return 2; },
    clearInterval: () => {}, clearTimeout: () => {},
    MutationObserver: class { constructor(cb) { this.cb = cb; } observe() {} takeRecords() { return []; } },
    Event: class Event { constructor(type) { this.type = type; } },
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(fs.readFileSync(SOURCE, "utf8"), sandbox, { filename: SOURCE });
}
const makeTimers = () => ({ timeouts: [], intervals: [], setTimeout(fn) { this.timeouts.push(fn); } });
const flush = (t) => t.timeouts.splice(0).forEach((fn) => fn());

/* ---- fixture mirrors the real #tab-quests .toolbar markup ---- */
function buildQuestToolbar() {
  const doc = createDocument(), root = doc.createElement("div");
  root.id = "tab-quests"; doc.body.appendChild(root);
  const bar = doc.createElement("div"); bar.className = "toolbar"; root.appendChild(bar);
  const left = doc.createElement("div"); left.id = "qToolbarLeftCluster"; bar.appendChild(left);
  const badge = doc.createElement("span"); badge.className = "badge"; badge.id = "qGraphBadge";
  badge.textContent = "Quests / Dialogs: loading…"; left.appendChild(badge);
  const mk = (id, text, title) => { const b = doc.createElement("button"); b.className = "btn"; b.id = id; b.textContent = text; if (title) b.title = title; left.appendChild(b); return b; };
  mk("btnAddQuestNode", "+ New Node");
  mk("btnAddConditionNode", "+ Condition");
  mk("btnAddActionNode", "+ Action");
  mk("qValidationBadge", "Validation: …");
  mk("btnAutoLayoutGraph", "Auto-Layout (Tree / Flow)", "Toggle between Compact S-Curve Flow and Left-to-Right Tree Layout");
  mk("btnSnapAllNodesToGrid", "Align to Grid");
  mk("btnGraphUndo", "Undo (0)", "Undo Graph / Layout Change (Ctrl+Z)");
  mk("btnGraphRedo", "Redo (0)", "Redo Graph / Layout Change (Ctrl+Y)");
  mk("btnResetGraph", "Reset Graph…", "Reset the saved graph");
  const snapLabel = doc.createElement("label"), snapInput = doc.createElement("input");
  snapInput.type = "checkbox"; snapInput.id = "chkSnapGraphGrid"; snapInput.checked = true;
  snapLabel.appendChild(snapInput);
  const snapText = doc.createElement("span"); snapText.textContent = "Grid Snap (24px)";
  snapLabel.appendChild(snapText); left.appendChild(snapLabel);
  const right = doc.createElement("div"); right.id = "qToolbarRightCluster"; bar.appendChild(right);
  mk("btnOpenQuestLogicGuide", "? Quest Logic & Command Guide");
  mk("btnExportSingleQuestMo2Zip", "Export Selected Quest (.zip)", "Package ONLY the selected quest into a MO2 .zip");
  mk("btnExportModZip", "Export All Custom (.zip)");
  return { doc, root, bar, left, right, snapLabel, snapInput };
}
const idsIn = (el) => { const o = []; const w = (e) => { if (e.id) o.push(e.id); e.children.forEach(w); }; w(el); return o; };
const idsOnce = (el) => { const a = idsIn(el); return new Set(a).size === a.length; };
const groupByName = (bar, key) => bar.querySelector(`[data-rd-qgroup="${key}"]`);
const menuOf = (bar) => bar.querySelector(".rd-overflow");
const menuItems = (bar) => { const m = menuOf(bar); return m ? m.querySelector(".rd-overflow-menu") : null; };

const SHORT = { btnAutoLayoutGraph: "Auto-Layout", btnGraphUndo: "\u21b6", btnGraphRedo: "\u21b7", btnExportSingleQuestMo2Zip: "Export Quest (.zip)" };
const ORIGINAL = { btnAutoLayoutGraph: "Auto-Layout (Tree / Flow)", btnGraphUndo: "Undo (0)", btnGraphRedo: "Redo (0)", btnExportSingleQuestMo2Zip: "Export Selected Quest (.zip)" };

function testQuestGrouping() {
  const { doc, bar } = buildQuestToolbar();
  loadScript(doc, { innerWidth: 1280, studioStorageGet: () => "0", studioStorageSet: () => {}, dispatchEvent() { return true; } }, makeTimers());
  const expected = {
    nodes: ["btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode"],
    check: ["qValidationBadge"], layout: ["btnAutoLayoutGraph"],
    history: ["btnGraphUndo", "btnGraphRedo"], export: ["btnExportSingleQuestMo2Zip"],
  };
  for (const [key, ids] of Object.entries(expected)) {
    const g = groupByName(bar, key);
    ok(g !== null, `group "${key}" exists`);
    if (!g) continue;
    ok(g.classList.contains("rd-tool-group"), `group "${key}" has rd-tool-group`);
    ok(g.getAttribute("role") === "group", `group "${key}" has role=group`);
    ok(g.getAttribute("aria-label") === key[0].toUpperCase() + key.slice(1), `group "${key}" aria-label`);
    eq(idsIn(g).filter((id) => id !== "qGraphBadge"), ids, `group "${key}" members`);
  }
  ok(groupByName(bar, "export").classList.contains("rd-qgroup-export"), "export carries rd-qgroup-export");
}

function testMovesOnlyNoClones() {
  const { doc, bar, left, right } = buildQuestToolbar();
  loadScript(doc, { innerWidth: 1280, studioStorageGet: () => "0", studioStorageSet: () => {}, dispatchEvent() { return true; } }, makeTimers());
  ok(idsOnce(bar), "no duplicate ids after grouping");
  for (const id of ["btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode", "qValidationBadge",
    "btnAutoLayoutGraph", "btnSnapAllNodesToGrid", "btnGraphUndo", "btnGraphRedo", "btnResetGraph",
    "btnOpenQuestLogicGuide", "btnExportSingleQuestMo2Zip", "btnExportModZip"]) {
    eq(idsIn(bar).filter((x) => x === id).length, 1, `${id} moved not cloned`);
  }
  ok(menuItems(bar).contains(doc.getElementById("chkSnapGraphGrid").closest("label")), "checkbox label moved to overflow");
  eq(left.children.length, 0, "left cluster emptied, not deleted");
  eq(right.children.length, 0, "right cluster emptied, not deleted");
  ok(bar.dataset.rdQuestGrouped !== "1", "clusters retained while late controls missing");
}

function testOverflowMenuBehavior() {
  const { doc, bar } = buildQuestToolbar();
  const timers = makeTimers();
  loadScript(doc, { innerWidth: 1280, studioStorageGet: () => "0", studioStorageSet: () => {}, dispatchEvent() { return true; } }, timers);
  const more = menuOf(bar);
  ok(more !== null, "overflow <details> exists");
  if (!more) return;
  ok(more.tagName === "DETAILS", "overflow is <details>");
  ok(more.classList.contains("rd-overflow"), "overflow has rd-overflow");
  const summary = more.querySelector("summary");
  ok(summary !== null, "summary exists");
  ok(summary.getAttribute("aria-haspopup") === "menu", "summary aria-haspopup=menu");
  eq(summary.textContent, "More", "summary label More");
  const menu = menuItems(bar);
  ok(menu !== null && menu.getAttribute("role") === "menu", "menu role=menu");
  eq(idsIn(menu).filter((id) => id !== "chkSnapGraphGrid"),
    ["btnSnapAllNodesToGrid", "btnExportModZip", "btnOpenQuestLogicGuide", "btnResetGraph"],
    "overflow contains exactly its members");
  more.open = true; doc.getElementById("btnExportModZip").click();
  eq(more.open, false, "menu button click closes overflow");
  more.open = true; doc.dispatchEvent({ type: "keydown", key: "Escape" });
  eq(more.open, false, "Escape closes overflow");
  ok(summary.focused, "Escape focuses summary");
  more.open = true; doc.body.dispatchEvent({ type: "click" });
  eq(more.open, false, "outside click closes overflow");
  summary._rect = { left: 100, top: 200, bottom: 220, width: 800, height: 20 };
  more.open = true; summary.click(); flush(timers);
  eq(menu.style.top, "226px", "menu top = summary bottom + 6");
  eq(menu.style.left, "100px", "menu left not clamped near left edge");
  summary._rect = { left: 2000, top: 0, bottom: 20, width: 800, height: 20 };
  more.open = true; summary.click(); flush(timers);
  eq(menu.style.left, "1032px", "menu left clamped to innerWidth - 248");
}

function testShortLabelsPreserveOriginal() {
  const { doc } = buildQuestToolbar();
  loadScript(doc, { innerWidth: 1280, studioStorageGet: () => "0", studioStorageSet: () => {}, dispatchEvent() { return true; } }, makeTimers());
  for (const [id, short] of Object.entries(SHORT)) {
    const b = doc.getElementById(id);
    ok(b !== null, `short target ${id} exists`);
    if (!b) continue;
    eq(b.textContent, short, `${id} shortened`);
    ok(b.title.includes(ORIGINAL[id]), `${id} title preserves original`);
    ok(b.dataset.rdShort === "1", `${id} marked rd-short`);
  }
  eq(doc.getElementById("btnResetGraph").textContent, "Reset Graph…", "unmapped control untouched");
}

function testIdempotentReapply() {
  const { doc, bar } = buildQuestToolbar();
  const timers = makeTimers();
  loadScript(doc, { innerWidth: 1280, studioStorageGet: () => "0", studioStorageSet: () => {}, dispatchEvent() { return true; } }, timers);
  const keys = ["nodes", "check", "layout", "history", "export"];
  const beforeGroups = keys.map((k) => groupByName(bar, k));
  ok(beforeGroups.every(Boolean), "all groups before re-apply");
  const beforeIds = idsIn(bar).slice().sort();
  timers.intervals.forEach((fn) => fn()); flush(timers);
  const afterGroups = keys.map((k) => groupByName(bar, k));
  ok(afterGroups.every(Boolean), "all groups after re-apply");
  eq(idsIn(bar).slice().sort(), beforeIds, "re-apply does not duplicate nodes");
  eq(beforeGroups.map((g) => g.children.length), afterGroups.map((g) => g.children.length), "re-apply no reshuffle");
}

function testLateInjectedControls() {
  const { doc, bar, left, right } = buildQuestToolbar();
  const timers = makeTimers();
  loadScript(doc, { innerWidth: 1280, studioStorageGet: () => "0", studioStorageSet: () => {}, dispatchEvent() { return true; } }, timers);
  const tc = doc.createElement("button"); tc.id = "btnRunXrayTypecheck"; tc.textContent = "Pre-Flight"; left.appendChild(tc);
  const cloner = doc.createElement("button"); cloner.id = "btnOpenItemCloner"; cloner.textContent = "Item Cloner"; right.appendChild(cloner);
  const al = doc.createElement("label"), ai = doc.createElement("input"); ai.type = "checkbox"; ai.id = "chkQuestAutoStart";
  al.appendChild(ai); al.appendChild(doc.createElement("span")); right.appendChild(al);
  timers.intervals.forEach((fn) => fn()); flush(timers);
  ok(groupByName(bar, "check").contains(tc), "late typecheck moved to Check");
  ok(menuItems(bar).contains(cloner), "late cloner moved to overflow");
  ok(menuItems(bar).contains(al), "late auto-start label moved to overflow");
  eq(left.children.length, 0, "left cluster emptied after late controls");
  eq(right.children.length, 0, "right cluster emptied after late controls");
  eq(bar.dataset.rdQuestGrouped, "1", "clusters cleaned once all known controls exist");
  eq(idsIn(bar).filter((id) => id === "btnRunXrayTypecheck").length, 1, "late control not duplicated");
}

for (const [name, fn] of [
  ["quest grouping: five groups + exact members", testQuestGrouping],
  ["moves only, no clones; clusters retained until late controls", testMovesOnlyNoClones],
  ["overflow menu structure and honest behavior", testOverflowMenuBehavior],
  ["short labels keep original text in title", testShortLabelsPreserveOriginal],
  ["re-apply is idempotent", testIdempotentReapply],
  ["late-injected controls move and clusters clean up", testLateInjectedControls],
]) {
  try { fn(); } catch (e) { failed++; console.error("FAIL (threw):", name, e && e.stack || e); }
}
console.log(`${passed} passed, ${failed} failed`);
if (failed === 0) console.log("R1_UI_POLISH_EXECUTED_PASS");
process.exit(failed === 0 ? 0 : 1);