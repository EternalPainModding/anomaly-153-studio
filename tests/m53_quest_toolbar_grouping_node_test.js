/* Executed behavior for the quest-toolbar grouping in
 * frontend/studio_redesign.js.  The legacy script is an IIFE with no exports,
 * so this harness boots the real file in a vm sandbox with a small DOM and
 * drives the real grouping / overflow / console-toggle code paths.
 *
 * Run: node tests/m53_quest_toolbar_grouping_node_test.js [path/to/studio_redesign.js]
 * Exits non-zero on the first failed assertion. */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const DEFAULT_SOURCE = path.join(__dirname, "..", "frontend", "studio_redesign.js");
const SOURCE = process.argv[2] || DEFAULT_SOURCE;

/* ------------------------------------------------------------------ */
/* Minimal DOM: enough for studio_redesign.js (bubbling, closest,       */
/* :scope-free selectors used on the executed paths).                    */
/* ------------------------------------------------------------------ */
class ClassList {
  constructor() { this._set = new Set(); }
  add(...names) { names.forEach((n) => this._set.add(n)); }
  remove(...names) { names.forEach((n) => this._set.delete(n)); }
  contains(name) { return this._set.has(name); }
  toggle(name, force) {
    const on = force === undefined ? !this._set.has(name) : Boolean(force);
    if (on) this._set.add(name); else this._set.delete(name);
    return on;
  }
  get value() { return [...this._set].join(" "); }
}

function compoundMatches(el, compound) {
  compound = String(compound || "").trim();
  if (!compound || compound === ":scope") return true;
  const re = /([#.])([\w-]+)|\[([^\]]+)\]|([a-zA-Z][\w-]*)/g;
  let m;
  while ((m = re.exec(compound))) {
    if (m[1] === "#") {
      if (el.id !== m[2]) return false;
    } else if (m[1] === ".") {
      if (!el.classList.contains(m[2])) return false;
    } else if (m[3]) {
      const am = m[3].match(/^([\w-]+)(?:[~^$*]?=)?(?:"([^"]*)"|'([^']*)'|([^\]]+))?$/);
      if (!am) return false;
      const name = am[1];
      const wanted = am[2] !== undefined ? am[2] : (am[3] !== undefined ? am[3] : am[4]);
      const actual = name in el.attributes
        ? el.attributes[name]
        : (el.dataset && name in el.dataset ? el.dataset[name] : undefined);
      if (wanted === undefined) { if (actual === undefined) return false; }
      else if (String(actual) !== wanted) return false;
    } else if (el.tagName.toLowerCase() !== m[4].toLowerCase()) {
      return false;
    }
  }
  return true;
}

function matches(el, selector) {
  const parts = String(selector || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return true;
  let nodes = [el];
  for (let i = parts.length - 1; i >= 0; i -= 1) {
    const matched = nodes.filter((n) => compoundMatches(n, parts[i]));
    if (!matched.length) return false;
    if (i === 0) return true;
    const up = [];
    for (const n of matched) {
      let p = n.parentElement;
      while (p) { up.push(p); p = p.parentElement; }
    }
    nodes = up;
  }
  return false;
}

function makeStyle() {
  const style = {};
  Object.defineProperty(style, "cssText", {
    configurable: true,
    get() {
      return Object.keys(style).filter((k) => k !== "cssText")
        .map((k) => `${k}:${style[k]};`).join(" ");
    },
    set(value) {
      for (const key of Object.keys(style)) if (key !== "cssText") delete style[key];
      for (const part of String(value || "").split(";")) {
        const idx = part.indexOf(":");
        if (idx < 0) continue;
        const key = part.slice(0, idx).trim();
        const val = part.slice(idx + 1).trim();
        if (key) style[key] = val;
      }
    },
  });
  return style;
}

function makeDataset(el) {
  const target = {};
  return new Proxy(target, {
    set(obj, prop, value) {
      obj[prop] = value;
      const attr = "data-" + String(prop).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
      el.attributes[attr] = String(value);
      return true;
    },
    get(obj, prop) { return obj[prop]; },
    has(obj, prop) { return prop in obj; },
  });
}

class El {
  constructor(doc, tag) {
    this._doc = doc;
    this.tagName = String(tag || "div").toUpperCase();
    this.children = [];
    this.parentElement = null;
    this.attributes = {};
    this.dataset = makeDataset(this);
    this.classList = new ClassList();
    this.style = makeStyle();
    this.listeners = {};
    this._text = "";
    this._id = "";
    this.title = "";
    this.open = false;
    this.value = "";
  }
  get id() { return this._id; }
  set id(v) {
    this._id = String(v || "");
    if (this._id) this._doc.register(this);
  }
  get className() { return this.classList.value; }
  set className(v) {
    this.classList._set = new Set(String(v || "").split(/\s+/).filter(Boolean));
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "id") this.id = value;
    if (name.startsWith("data-")) {
      this.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(value);
    }
  }
  getAttribute(name) { return this.attributes[name]; }
  appendChild(child) {
    if (!child) return child;
    if (child.parentElement) child.parentElement.removeChild(child);
    child.parentElement = this;
    this.children.push(child);
    if (child.id && this._doc._registry) this._doc._registry.set(child.id, child);
    return child;
  }
  insertBefore(node, ref) {
    if (!node) return node;
    if (node.parentElement) node.parentElement.removeChild(node);
    const idx = ref ? this.children.indexOf(ref) : -1;
    if (idx < 0) return this.appendChild(node);
    this.children.splice(idx, 0, node);
    node.parentElement = this;
    if (node.id && this._doc._registry) this._doc._registry.set(node.id, node);
    return node;
  }
  removeChild(child) {
    this.children = this.children.filter((c) => c !== child);
    if (child.parentElement === this) child.parentElement = null;
    if (child.id && this._doc._registry) this._doc._registry.delete(child.id);
    return child;
  }
  remove() { if (this.parentElement) this.parentElement.removeChild(this); }
  contains(node) {
    let n = node;
    while (n) { if (n === this) return true; n = n.parentElement; }
    return false;
  }
  closest(selector) {
    let n = this;
    while (n) { if (matches(n, selector)) return n; n = n.parentElement; }
    return null;
  }
  addEventListener(type, fn) {
    (this.listeners[type] = this.listeners[type] || []).push(fn);
  }
  removeEventListener(type, fn) {
    this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn);
  }
    dispatchEvent(ev) {
      ev.target = ev.target || this;
      ev.currentTarget = this;
      const chain = [];
      let n = ev.target;
      while (n) { chain.push(n); n = n.parentElement; }
      chain.forEach((node) => {
        (node.listeners[ev.type] || []).slice().forEach((fn) => fn(ev));
      });
      // Events bubble from <html> out to the document object (real DOM).
      const top = chain[chain.length - 1];
      if (top && top.tagName === "HTML" && this._doc._listeners && this._doc._listeners[ev.type]) {
        this._doc._listeners[ev.type].slice().forEach((fn) => fn(ev));
      }
      return true;
    }
  click() {
    // A real <summary> toggles its parent <details> as a default action.
    if (this.tagName === "SUMMARY") {
      const parent = this.parentElement;
      if (parent && parent.tagName === "DETAILS") parent.open = !parent.open;
    }
    return this.dispatchEvent({ type: "click", button: 0 });
  }
  focus() {}
  get textContent() {
    return this._text + this.children.map((c) => c.textContent).join("");
  }
  set textContent(value) {
    this._text = String(value);
    this.children.forEach((c) => { c.parentElement = null; });
    this.children = [];
  }
  getBoundingClientRect() {
    return this._rect || { left: 0, top: 0, width: 800, height: 600 };
  }
  querySelector(sel) {
    return this._doc.querySelectorAll(sel).find((e) => this.contains(e)) || null;
  }
  querySelectorAll(sel) {
    return this._doc.querySelectorAll(sel).filter((e) => this.contains(e));
  }
}

function createDocument() {
  const registry = new Map();
  const doc = {
    body: null,
    documentElement: null,
    head: null,
    readyState: "complete",
    _registry: registry,
    register(el) { if (el && el.id) registry.set(el.id, el); return el; },
    getElementById(id) { return registry.get(id) || null; },
    createElement(tag) { return new El(doc, tag); },
    createTextNode(text) { return { textContent: String(text) }; },
    querySelector(sel) { return doc.querySelectorAll(sel)[0] || null; },
    querySelectorAll(sel) {
      const out = [];
      const walk = (el) => {
        for (const child of el.children) {
          if (matches(child, sel)) out.push(child);
          walk(child);
        }
      };
      walk(doc.documentElement);
      return out;
    },
    addEventListener(type, fn) {
      (doc._listeners = doc._listeners || {})[type] =
        (doc._listeners[type] || []).concat(fn);
    },
    removeEventListener(type, fn) {
      doc._listeners[type] = (doc._listeners[type] || []).filter((f) => f !== fn);
    },
    dispatchEvent(ev) {
      ev.target = ev.target || doc;
      ev.currentTarget = doc;
      (doc._listeners?.[ev.type] || []).slice().forEach((fn) => fn(ev));
      return true;
    },
  };
  const html = new El(doc, "html");
  const head = new El(doc, "head");
  const body = new El(doc, "body");
  doc.documentElement = html;
  doc.head = head;
  doc.body = body;
  html.appendChild(head);
  html.appendChild(body);
  return doc;
}

function createWindow(doc) {
  const listeners = {};
  const win = {
    document: doc,
    innerWidth: 1280,
    addEventListener(type, fn) {
      (listeners[type] = listeners[type] || []).push(fn);
    },
    removeEventListener(type, fn) {
      listeners[type] = (listeners[type] || []).filter((f) => f !== fn);
    },
    dispatchEvent(ev) {
      ev.target = ev.target || win;
      (listeners[ev.type] || []).slice().forEach((fn) => fn(ev));
      return true;
    },
    Event: class Event {
      constructor(type, opts = {}) { Object.assign(this, opts); this.type = type; }
    },
    setTimeout: (fn) => fn(),
    clearTimeout: () => {},
    setInterval: () => 0,
    clearInterval: () => {},
  };
  win.window = win;
  return win;
}

/* ------------------------------------------------------------------ */
/* Fixture: the real quest-toolbar control set from pro_tab_templates.js */
/* ------------------------------------------------------------------ */
function buildFixture(sourcePath = SOURCE) {
  const doc = createDocument();
  const win = createWindow(doc);

  const tabMap = doc.createElement("div");
  tabMap.id = "tab-map";
  const mapToolbar = doc.createElement("div");
  mapToolbar.className = "viewport-toolbar";
  // index.html already ships semantic tgroups, so groupToolbar() must early-return.
  const tgroup = doc.createElement("div");
  tgroup.className = "tgroup";
  tgroup.setAttribute("data-group", "view");
  mapToolbar.appendChild(tgroup);
  tabMap.appendChild(mapToolbar);
  doc.body.appendChild(tabMap);

  const tabQuests = doc.createElement("div");
  tabQuests.id = "tab-quests";
  const bar = doc.createElement("div");
  bar.className = "toolbar";
  const left = doc.createElement("div");
  left.id = "qToolbarLeftCluster";
  const right = doc.createElement("div");
  right.id = "qToolbarRightCluster";

  const badge = doc.createElement("span");
  badge.id = "qGraphBadge";
  badge.textContent = "Quests / Dialogs: loading…";
  const addQuest = doc.createElement("button");
  addQuest.id = "btnAddQuestNode"; addQuest.textContent = "+ New Node";
  const addCond = doc.createElement("button");
  addCond.id = "btnAddConditionNode"; addCond.textContent = "+ Condition";
  const addAction = doc.createElement("button");
  addAction.id = "btnAddActionNode"; addAction.textContent = "+ Action";
  const validation = doc.createElement("button");
  validation.id = "qValidationBadge"; validation.textContent = "Validation: …";
  const runXray = doc.createElement("button");
  runXray.id = "btnRunXrayTypecheck"; runXray.textContent = "Pre-Flight";
  const autoLayout = doc.createElement("button");
  autoLayout.id = "btnAutoLayoutGraph";
  autoLayout.textContent = "Auto-Layout (Tree / Flow)";
  const snapLabel = doc.createElement("label");
  const snap = doc.createElement("input");
  snap.id = "chkSnapGraphGrid"; snap.type = "checkbox";
  const snapText = doc.createElement("span");
  snapText.textContent = "Grid Snap (24px)";
  snapLabel.appendChild(snap);
  snapLabel.appendChild(snapText);
  const alignGrid = doc.createElement("button");
  alignGrid.id = "btnSnapAllNodesToGrid"; alignGrid.textContent = "Align to Grid";
  const undo = doc.createElement("button");
  undo.id = "btnGraphUndo"; undo.textContent = "Undo Graph / Layout Change";
  const redo = doc.createElement("button");
  redo.id = "btnGraphRedo"; redo.textContent = "Redo Graph / Layout Change";
  const reset = doc.createElement("button");
  reset.id = "btnResetGraph"; reset.textContent = "Reset Graph…";

  const guide = doc.createElement("button");
  guide.id = "btnOpenQuestLogicGuide"; guide.textContent = "? Quest Logic & Command Guide";
  const exportQuest = doc.createElement("button");
  exportQuest.id = "btnExportSingleQuestMo2Zip";
  exportQuest.textContent = "Export Selected Quest (.zip)";
  const exportAll = doc.createElement("button");
  exportAll.id = "btnExportModZip"; exportAll.textContent = "Export All Custom (.zip)";
  const cloner = doc.createElement("button");
  cloner.id = "btnOpenItemCloner"; cloner.textContent = "Open Item Cloner";
  const autoStartLabel = doc.createElement("label");
  const autoStart = doc.createElement("input");
  autoStart.id = "chkQuestAutoStart"; autoStart.type = "checkbox";
  const autoStartText = doc.createElement("span");
  autoStartText.textContent = "Auto-Start";
  autoStartLabel.appendChild(autoStart);
  autoStartLabel.appendChild(autoStartText);

  left.appendChild(badge);
  left.appendChild(addQuest);
  left.appendChild(addCond);
  left.appendChild(addAction);
  left.appendChild(validation);
  left.appendChild(runXray);
  left.appendChild(autoLayout);
  left.appendChild(snapLabel);
  left.appendChild(alignGrid);
  left.appendChild(undo);
  left.appendChild(redo);
  left.appendChild(reset);
  right.appendChild(guide);
  right.appendChild(exportQuest);
  right.appendChild(exportAll);
  right.appendChild(cloner);
  right.appendChild(autoStartLabel);
  bar.appendChild(left);
  bar.appendChild(right);
  tabQuests.appendChild(bar);
  doc.body.appendChild(tabQuests);

  const dragBar = doc.createElement("div");
  dragBar.id = "studioConsoleDragBar";
  doc.body.appendChild(dragBar);

  const calls = { collapse: [] };
  const storage = new Map();
  win.setStudioConsoleCollapsed = (collapsed) => { calls.collapse.push(collapsed); };
  win.studioStorageGet = (key, fallback) => (storage.has(key) ? storage.get(key) : fallback);
  win.studioStorageSet = (key, value) => { storage.set(key, String(value)); };
  win.studioSegmentNav = { syncCanonicalTabStrip: () => {} };

  const sandbox = {
    window: win,
    document: doc,
    Event: win.Event,
    setTimeout: win.setTimeout,
    clearTimeout: win.clearTimeout,
    setInterval: win.setInterval,
    clearInterval: win.clearInterval,
    console,
    MutationObserver: undefined,
  };
  sandbox.global = sandbox;
  const src = fs.readFileSync(sourcePath, "utf8");
  vm.runInNewContext(src, sandbox, { filename: path.basename(sourcePath) });

  const group = (key) => bar.querySelector(`[data-rd-qgroup="${key}"]`);
  return {
    doc, win, bar, calls, sandbox, mapToolbar,
    group,
    groups: ["nodes", "check", "layout", "history", "export"],
    overflow: () => bar.querySelector(".rd-overflow"),
    menu: () => bar.querySelector(".rd-overflow-menu"),
    toggle: () => dragBar.querySelector(".rd-console-toggle"),
    ids: () => new Set(doc.querySelectorAll("[id]").map((el) => el.id)),
  };
}

/* ------------------------------------------------------------------ */
/* Sequential runner with a success-only marker (the shared harness also   */
/* prints its marker on failure, which is misleading for a green gate).    */
/* ------------------------------------------------------------------ */
let passed = 0;
let failed = 0;
let chain = Promise.resolve();

function check(name, fn) {
  chain = chain.then(async () => {
    try {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}:`, err && err.stack ? err.stack : String(err));
    }
  });
}

function finish(marker) {
  return chain.then(() => {
    console.log(`\n${passed} passed, ${failed} failed`);
    if (failed === 0) console.log(marker);
    process.exit(failed === 0 ? 0 : 1);
  });
}

const boot = buildFixture;

check("quest toolbar groups the real controls into five live groups",
  () => {
    const h = boot();
    assert.ok(h.bar.classList.contains("rd-quest-toolbar"));
    assert.strictEqual(h.bar.getAttribute("role"), "toolbar");
    assert.strictEqual(h.bar.getAttribute("aria-label"), "Quest graph tools");
    h.groups.forEach((key) => assert.ok(h.group(key), `missing group ${key}`));
    assert.deepStrictEqual(
      h.doc.querySelectorAll(".rd-qgroup").map((g) => g.dataset.rdQgroup),
      h.groups,
    );
    // Membership, exactly once, no clones.
    const expected = {
      nodes: ["btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode"],
      check: ["qValidationBadge", "btnRunXrayTypecheck"],
      layout: ["btnAutoLayoutGraph"],
      history: ["btnGraphUndo", "btnGraphRedo"],
      export: ["btnExportSingleQuestMo2Zip"],
    };
    for (const [key, ids] of Object.entries(expected)) {
      const g = h.group(key);
      ids.forEach((id) => {
        assert.ok(g.querySelector(`#${id}`), `${key} missing #${id}`);
        assert.strictEqual(h.doc.querySelectorAll(`#${id}`).length, 1,
          `#${id} must be moved, not cloned`);
      });
    }
    assert.ok(h.group("export").classList.contains("rd-qgroup-export"));
    // qGraphBadge is the toolbar-level status badge; the Validation button
    // (qValidationBadge) is what lives in the Check group.
    assert.ok(h.group("check").querySelector("#qValidationBadge"),
      "validation button belongs in Check");
    assert.strictEqual(h.bar.querySelector("#qGraphBadge").parentElement, h.bar,
      "status badge must be a direct toolbar child");
    assert.ok(h.bar.querySelector("#qGraphBadge").classList.contains("rd-q-status"));
  });

check("late controls and empty clusters are handled: overflow menu + cleanup",
  () => {
    const h = boot();
    const menu = h.menu();
    assert.ok(menu, "overflow menu must exist");
    assert.strictEqual(h.overflow().open, false);
    assert.ok(h.overflow().querySelector("summary").getAttribute("aria-haspopup") === "menu");
    assert.strictEqual(h.overflow().querySelector("summary").textContent, "More");
    for (const id of ["chkSnapGraphGrid", "btnSnapAllNodesToGrid", "btnExportModZip",
      "btnOpenQuestLogicGuide", "btnOpenItemCloner", "chkQuestAutoStart", "btnResetGraph"]) {
      assert.ok(menu.querySelector(`#${id}`), `overflow must contain control ${id}`);
    }
    // The grid-snap checkbox lives inside a moved <label>, not as a bare input.
    assert.ok(menu.querySelector("#chkSnapGraphGrid").closest("label"),
      "checkbox label must be moved, not the bare input");
    // Clusters are empty and dropped once every known control exists.
    assert.strictEqual(h.doc.getElementById("qToolbarLeftCluster"), null);
    assert.strictEqual(h.doc.getElementById("qToolbarRightCluster"), null);
    assert.strictEqual(h.bar.dataset.rdQuestGrouped, "1");
    // Old cluster ids must not be duplicated.
    assert.strictEqual(h.doc.querySelectorAll("#qToolbarLeftCluster").length, 0);
  });

check("short labels keep the original text in the tooltip",
  () => {
    const h = boot();
    assert.strictEqual(h.doc.getElementById("btnAutoLayoutGraph").textContent, "Auto-Layout");
    assert.strictEqual(h.doc.getElementById("btnGraphUndo").textContent, "↶");
    assert.strictEqual(h.doc.getElementById("btnGraphRedo").textContent, "↷");
    assert.strictEqual(
      h.doc.getElementById("btnExportSingleQuestMo2Zip").textContent,
      "Export Quest (.zip)",
    );
    assert.strictEqual(h.doc.getElementById("btnRunXrayTypecheck").textContent, "Pre-Flight");
    const layout = h.doc.getElementById("btnAutoLayoutGraph");
    assert.ok(layout.title.includes("Auto-Layout (Tree / Flow)"),
      "original text must remain available as a tooltip");
    assert.ok(h.doc.getElementById("btnGraphUndo").title.includes("Undo Graph / Layout Change"));
  });

check("overflow menu opens, closes on choice/Escape/outside click",
  () => {
    const h = boot();
    const more = h.overflow();
    const menu = h.menu();
    const summary = more.querySelector("summary");
    summary.click();
    assert.strictEqual(more.open, true, "clicking More must open");
    // Choosing a menu item closes it (event bubbles to the menu handler).
    h.doc.getElementById("btnResetGraph").click();
    assert.strictEqual(more.open, false, "choosing a menu item must close");
    // Re-open, then Escape on the document closes and refocuses the summary.
    summary.click();
    assert.strictEqual(more.open, true);
    h.doc.dispatchEvent({ type: "keydown", key: "Escape", target: h.doc });
    assert.strictEqual(more.open, false, "Escape must close");
    // Re-open, then a click outside closes.
    summary.click();
    assert.strictEqual(more.open, true);
    h.doc.body.click();
    assert.strictEqual(more.open, false, "outside click must close");
    assert.ok(menu, "menu still exists after closes");
  });

check("console toggle appends a real button and delegates to the collapse API",
  () => {
    const h = boot();
    const btn = h.toggle();
    assert.ok(btn, "console toggle button must be appended");
    assert.strictEqual(btn.textContent, "▸");
    assert.strictEqual(btn.getAttribute("aria-label"), "Collapse or expand console");
    assert.strictEqual(h.calls.collapse.length, 0,
      "apply() must not collapse when no panel exists");
    btn.click();
    assert.deepStrictEqual(h.calls.collapse, [true],
      "clicking the toggle must request expansion (not collapsed)");
  });

check("experimental labs flag drives the body class and storage",
  () => {
    const h = boot();
    assert.ok(!h.doc.body.classList.contains("rd-show-experimental-labs"));
    h.win.setShowExperimentalLabs(true);
    assert.strictEqual(h.doc.body.classList.contains("rd-show-experimental-labs"), true);
    h.win.setShowExperimentalLabs(false);
    assert.strictEqual(h.doc.body.classList.contains("rd-show-experimental-labs"), false);
  });

check("semantic map toolbar is not regrouped (early return)",
  () => {
    const h = boot();
    assert.strictEqual(h.doc.querySelectorAll("#tab-map .rd-tool-group").length, 0,
      "semantic tgroups must not be duplicated");
    assert.strictEqual(h.mapToolbar.dataset.rdGrouped, "1");
  });

check("re-applying the IIFE is idempotent (no duplicate groups/menu)",
  () => {
    const h = boot();
    const src = fs.readFileSync(SOURCE, "utf8");
    const sandbox = h.sandbox;
    vm.runInNewContext(src, sandbox, { filename: path.basename(SOURCE) });
    assert.strictEqual(h.doc.querySelectorAll(".rd-qgroup").length, 5);
    assert.strictEqual(h.doc.querySelectorAll(".rd-overflow").length, 1);
    assert.strictEqual(h.doc.querySelectorAll("#btnAddQuestNode").length, 1);
  });

finish("QUEST_TOOLBAR_GROUPING_NODE_TESTS_PASS");
