"use strict";
const assert = require("assert");
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();

class FakeRect {
  constructor(left, top, width, height) {
    this.left = left;
    this.top = top;
    this.width = width;
    this.height = height;
    this.right = left + width;
    this.bottom = top + height;
  }
}

class FakeEl {
  constructor(tag = "DIV") {
    this.tagName = tag;
    this.id = "";
    this.className = "";
    this.style = {};
    this.children = [];
    this.parentElement = null;
    this.nextSibling = null;
    this._display = "none";
    this.offsetWidth = 320;
    this.offsetHeight = 200;
    this._attrs = {};
  }
  setAttribute(k, v) {
    this._attrs[k] = v;
  }
  getAttribute(k) {
    return this._attrs[k];
  }
  get classList() {
    const self = this;
    return {
      _s: new Set(String(self.className || "").split(/\s+/).filter(Boolean)),
      add(...xs) {
        xs.forEach((x) => this._s.add(x));
        self.className = [...this._s].join(" ");
      },
      remove(...xs) {
        xs.forEach((x) => this._s.delete(x));
        self.className = [...this._s].join(" ");
      },
      contains(x) {
        return this._s.has(x);
      },
    };
  }
  appendChild(c) {
    c.parentElement = this;
    this.children.push(c);
    return c;
  }
  insertBefore(c, ref) {
    c.parentElement = this;
    const i = this.children.indexOf(ref);
    if (i < 0) this.children.push(c);
    else this.children.splice(i, 0, c);
    return c;
  }
  querySelector(sel) {
    const attrMatch = sel && sel.match(/\[onclick\*="([^"]+)"\]/);
    if (attrMatch) {
      const needle = attrMatch[1];
      return this._walk().find((n) =>
        String(n.getAttribute?.("onclick") || "").includes(needle)) || null;
    }
    return null;
  }
  querySelectorAll(sel) {
    if (sel === ".studio-popover.studio-popover--open") {
      return this._walk().filter((n) => n.classList.contains("studio-popover--open"));
    }
    if (sel === ".studio-popover:not(.studio-popover--open)") {
      return this._walk().filter((n) =>
        n.className.includes("studio-popover") && !n.classList.contains("studio-popover--open"));
    }
    if (sel === ".studio-popover") {
      return this._walk().filter((n) => n.className.includes("studio-popover"));
    }
    return [];
  }
  getElementById(id) {
    return this._walk().find((n) => n.id === id) || null;
  }
  _walk() {
    const out = [];
    const go = (n) => {
      out.push(n);
      n.children.forEach(go);
    };
    go(this);
    return out;
  }
  getBoundingClientRect() {
    return new FakeRect(40, 50, 120, 28);
  }
}

const { toggleStudioPopoverById, closeAllStudioPopovers } = require("../frontend/modules/studio_popover.js");

function makeDoc(w, h) {
  const doc = new FakeEl("HTML");
  doc.documentElement = { clientWidth: w || 1920, clientHeight: h || 1080 };
  doc.body = new FakeEl("BODY");
  doc.appendChild(doc.body);
  doc.createElement = (tag) => new FakeEl(tag);
  return doc;
}

check("toggle portals popover to host with fixed open class", () => {
  const doc = makeDoc();
  const tgroup = new FakeEl("DIV");
  const btn = new FakeEl("BUTTON");
  btn.setAttribute("onclick", "toggleStudioMenu('layerDropdownMenu')");
  const menu = new FakeEl("DIV");
  menu.id = "layerDropdownMenu";
  menu.className = "studio-popover";
  tgroup.appendChild(btn);
  tgroup.appendChild(menu);
  doc.body.appendChild(tgroup);

  toggleStudioPopoverById("layerDropdownMenu", doc);
  assert.ok(menu.classList.contains("studio-popover--open"));
  assert.strictEqual(menu.style.position, "fixed");
  const host = doc.getElementById("studioPopoverHost");
  assert.ok(host, "portal host created");
  assert.strictEqual(menu.parentElement, host);
});

check("closeAll restores popover into original tgroup", () => {
  const doc = makeDoc(1366, 768);
  const tgroup = new FakeEl("DIV");
  const btn = new FakeEl("BUTTON");
  btn.setAttribute("onclick", "toggleStudioMenu('snapDropdownMenu')");
  const menu = new FakeEl("DIV");
  menu.id = "snapDropdownMenu";
  menu.className = "studio-popover";
  tgroup.appendChild(btn);
  tgroup.appendChild(menu);
  doc.body.appendChild(tgroup);

  toggleStudioPopoverById("snapDropdownMenu", doc);
  closeAllStudioPopovers(doc);
  assert.ok(!menu.classList.contains("studio-popover--open"));
  assert.strictEqual(menu.parentElement, tgroup);
});

finish("WAVE4_STUDIO_POPOVER_NODE_TESTS_PASS");