/* Shared headless fakes for the frontend strangler node tests.
 *
 * A tiny DOM (elements with classList/listeners/innerHTML id registration)
 * plus a THREE stub whose Raycaster returns queued hits.  Plain JS so the
 * tests/m23_*_node_test.js files can require() it directly.
 */
"use strict";

class ClassList {
  constructor() { this._set = new Set(); }
  add(...names) { names.forEach((n) => this._set.add(n)); }
  remove(...names) { names.forEach((n) => this._set.delete(n)); }
  contains(n) { return this._set.has(n); }
  toggle(name, force) {
    const on = force === undefined ? !this._set.has(name) : Boolean(force);
    if (on) this._set.add(name); else this._set.delete(name);
    return on;
  }
  get value() { return [...this._set].join(" "); }
}

function matchesCompound(el, compound) {
  compound = String(compound || "").trim();
  if (!compound) return true;
  const tokens = compound.match(/([#.][\w-]+|\[[^\]]+\]|[^\s.#[]+)/g);
  if (!tokens) return false;
  let i = 0;
  if (!/^[#.[]/.test(tokens[0])) {
    if (el.tagName.toLowerCase() !== tokens[0].toLowerCase()) return false;
    i = 1;
  }
  for (; i < tokens.length; i += 1) {
    const t = tokens[i];
    if (t.startsWith("#")) {
      if (el.id !== t.slice(1)) return false;
    } else if (t.startsWith(".")) {
      if (!el.classList.contains(t.slice(1))) return false;
    } else if (t.startsWith("[")) {
      const m = t.match(/^\[([\w-]+)(?:[=:](?:"([^"]*)"|'([^']*)'|([^\]]+)))?\]$/);
      if (!m) return false;
      const name = m[1];
      const dashed = name.startsWith("data-") ? name.slice(5) : null;
      const value = name in el.attributes
        ? el.attributes[name]
        : (dashed && el.dataset ? el.dataset[dashed] : undefined)
          ?? (el.dataset ? el.dataset[name] : undefined);
      if (value === undefined) return false;
      const wanted = m[2] !== undefined ? m[2] : (m[3] !== undefined ? m[3] : m[4]);
      if (wanted !== undefined && String(value) !== wanted) return false;
    } else {
      return false;
    }
  }
  return true;
}

function matchesSelector(el, selector) {
  const parts = String(selector || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return false;
  if (!matchesCompound(el, parts[parts.length - 1])) return false;
  let idx = parts.length - 1;
  let ancestor = el.parentElement;
  while (idx > 0 && ancestor) {
    if (matchesCompound(ancestor, parts[idx - 1])) idx -= 1;
    ancestor = ancestor.parentElement;
  }
  return idx === 0;
}

function isDescendant(el, ancestor) {
  let node = el;
  while (node) {
    if (node === ancestor) return true;
    node = node.parentElement;
  }
  return false;
}

function makeStyle() {
  const style = {};
  Object.defineProperty(style, "cssText", {
    configurable: true,
    get() {
      return Object.keys(style)
        .filter((k) => k !== "cssText")
        .map((k) => `${k}:${style[k]};`)
        .join(" ");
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

class El {
  constructor(doc, tag = "div") {
    this._doc = doc;
    this._id = "";
    this.tagName = String(tag || "div").toUpperCase();
    this.children = [];
    this.parentElement = null;
    this.style = makeStyle();
    this.dataset = {};
    this.classList = new ClassList();
    this.listeners = {};
    this.textContent = "";
    this._innerHTML = "";
    this.value = "";
    this.disabled = false;
    this.title = "";
    this.attributes = {};
  }

  get id() { return this._id; }
  set id(v) {
    this._id = String(v || "");
    if (this._id) this._doc?.register(this);
  }

  get className() { return [...this.classList._set].join(" "); }
  set className(v) {
    this.classList._set = new Set(String(v || "").split(/\s+/).filter(Boolean));
  }

  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "id") this.id = value;
  }

  getAttribute(name) { return this.attributes[name]; }

  get parentNode() { return this.parentElement; }

  appendChild(child) {
    if (!child) return child;
    if (child.parentElement) {
      child.parentElement.children = child.parentElement.children
        .filter((c) => c !== child);
    }
    child.parentElement = this;
    this.children.push(child);
    return child;
  }

  removeChild(child) {
    this.children = this.children.filter((c) => c !== child);
    if (child.parentElement === this) child.parentElement = null;
    return child;
  }

  remove() {
    if (this.parentElement) this.parentElement.removeChild(this);
  }

  insertBefore(node, ref) {
    if (!node) return node;
    if (node.parentElement) node.parentElement.removeChild(node);
    const idx = ref ? this.children.indexOf(ref) : -1;
    if (idx < 0) return this.appendChild(node);
    this.children.splice(idx, 0, node);
    node.parentElement = this;
    return node;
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
    (this.listeners[ev.type] || []).slice().forEach((fn) => fn(ev));
    return true;
  }

  click() {
    return this.dispatchEvent({ type: "click", button: 0, clientX: 0, clientY: 0 });
  }

  querySelector(sel) {
    return this._doc.querySelectorAll(sel).find((el) => isDescendant(el, this)) || null;
  }

  querySelectorAll(sel) {
    return this._doc.querySelectorAll(sel).filter((el) => isDescendant(el, this));
  }

  getBoundingClientRect() {
    return this._rect || { left: 0, top: 0, width: 800, height: 600 };
  }

  get childElementCount() { return this.children.length; }


  set innerHTML(html) {
    this._innerHTML = String(html || "");
    // A fresh fragment replaces any previously rendered ids (like a real
    // innerHTML assignment), so stale test stubs cannot shadow the new ones.
    for (const m of this._innerHTML.matchAll(/\bid="([^"]+)"/g)) {
      this._doc._registry.delete(m[1]);
    }
    // Register ids present in the markup (with their label/value) so later
    // getElementById() calls work, like a browser parsing the fragment.
    // Handles quoted attributes that contain ">" (e.g. "Waypoint -> Waypoint").
    const tagRe = /<([a-z0-9]+)((?:"[^"]*"|'[^']*'|[^>])*)>/g;
    let m;
    while ((m = tagRe.exec(this._innerHTML))) {
      const tag = m[1];
      const attrs = m[2];
      const idm = attrs.match(/\bid="([^"]+)"/);
      if (!idm) continue;
      const id = idm[1];
      if (this._doc.getElementById(id)) continue;
      const stub = this._doc.createElement(tag);
      stub.id = id;
      const vm = attrs.match(/\bvalue="([^"]*)"/);
      if (vm && (tag === "input" || tag === "textarea" || tag === "select")) {
        stub.value = vm[1];
      }
      const closeRe = new RegExp(`</${tag}>`, "i");
      const rest = this._innerHTML.slice(tagRe.lastIndex);
      const cm = closeRe.exec(rest);
      if (cm) stub.textContent = rest.slice(0, cm.index).replace(/<[^>]+>/g, "");
    }
  }

  get innerHTML() { return this._innerHTML; }

  focus() {}
  blur() {}
}

function createDocument() {
  const registry = new Map();
  const html = new El(null, "html");
  const head = new El(null, "head");
  const body = new El(null, "body");
  html.appendChild(head);
  html.appendChild(body);

  const doc = {
    readyState: "loading",
    body,
    documentElement: html,
    head,
    _registry: registry,
    register(el) {
      if (el && el.id) registry.set(el.id, el);
      return el;
    },
    getElementById(id) { return registry.get(id) || null; },
    createElement(tag) { return new El(doc, tag); },
    createTextNode(text) { return { textContent: String(text) }; },
    querySelector(sel) {
      return doc.querySelectorAll(sel)[0] || null;
    },
    querySelectorAll(sel) {
      const out = [];
      const walk = (el) => {
        for (const child of el.children) {
          if (matchesSelector(child, sel)) out.push(child);
          walk(child);
        }
      };
      walk(html);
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
      (doc._listeners?.[ev.type] || []).slice().forEach((fn) => fn(ev));
      return true;
    },
  };
  return doc;
}

class Vector3 {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
}

class Vector2 {
  constructor(x = 0, y = 0) { this.x = x; this.y = y; }
  set(x, y) { this.x = x; this.y = y; return this; }
}

class BufferAttribute {
  constructor(array, itemSize) {
    this.array = array;
    this.itemSize = itemSize;
    this.count = array.length / itemSize;
    this.needsUpdate = false;
  }
}

class GeometryBase {
  constructor() { this.attributes = {}; this.count = 0; }
  setAttribute(name, attr) { this.attributes[name] = attr; return this; }
  getAttribute(name) { return this.attributes[name]; }
  computeVertexNormals() { this.normalsComputed = true; return this; }
  rotateX() { return this; }
}

class PlaneGeometry extends GeometryBase {
  constructor(w = 1, h = 1, ws = 1, hs = 1) {
    super();
    this.parameters = { w, h, ws, hs };
    this.count = (ws + 1) * (hs + 1);
    const arr = new Float32Array(this.count * 3);
    this.attributes.position = {
      count: this.count,
      array: arr,
      setY(i, v) { arr[i * 3 + 1] = v; },
      getX(i) { return arr[i * 3]; },
      getY(i) { return arr[i * 3 + 1]; },
      getZ(i) { return arr[i * 3 + 2]; },
      needsUpdate: false,
    };
  }
}

class BufferGeometry extends GeometryBase {
  setFromPoints(points) {
    this.points = points;
    this.count = points.length;
    return this;
  }
}

class SimpleGeometry extends GeometryBase {
  constructor(...args) { super(); this.args = args; }
}

class Raycaster {
  setFromCamera() {}
  intersectObjects() {
    return (this._owner?.raycastQueue?.length)
      ? this._owner.raycastQueue.shift()
      : (this._owner?.raycastHits || []);
  }
  intersectObject() { return this.intersectObjects([]); }
}

function createThreeStub() {
  const api = {
    raycastQueue: [],
    raycastHits: [],
    Vector3,
    Vector2,
    BufferAttribute,
    Group: class Group {
      constructor() {
        this.children = [];
        this.userData = {};
        this.position = new Vector3();
        this.visible = true;
        this.name = "";
      }
      add(...objs) {
        objs.forEach((o) => { this.children.push(o); o.parent = this; });
        return this;
      }
      remove(obj) {
        this.children = this.children.filter((c) => c !== obj);
        return this;
      }
    },
    Mesh: class Mesh {
      constructor(geo, mat) {
        this.geometry = geo;
        this.material = mat;
        this.position = new Vector3();
        this.userData = {};
        this.name = "";
        this.children = [];
      }
      add(...objs) {
        objs.forEach((o) => this.children.push(o));
        return this;
      }
    },
    Line: class Line {
      constructor(geo, mat) { this.geometry = geo; this.material = mat; }
    },
    Raycaster: class RaycasterStub extends Raycaster {
      constructor() { super(); this._owner = api; }
    },
    CylinderGeometry: SimpleGeometry,
    OctahedronGeometry: SimpleGeometry,
    SphereGeometry: SimpleGeometry,
    BoxGeometry: SimpleGeometry,
    PlaneGeometry,
    BufferGeometry,
    MeshBasicMaterial: class { constructor(opts) { Object.assign(this, opts || {}); } },
    MeshLambertMaterial: class { constructor(opts) { Object.assign(this, opts || {}); } },
    LineBasicMaterial: class { constructor(opts) { Object.assign(this, opts || {}); } },
    TextureLoader: class {
      load() { return { loaded: true, url: arguments[0] }; }
    },
  };
  return api;
}

function createWindow(doc, opts = {}) {
  const listeners = {};
  const win = {
    document: doc,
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
    THREE: opts.THREE || createThreeStub(),
    Event: class Event {
      constructor(type, opts2 = {}) { Object.assign(this, opts2); this.type = type; }
    },
    MouseEvent: class MouseEvent {
      constructor(type, opts2 = {}) { Object.assign(this, opts2); this.type = type; }
    },
    setTimeout: (...args) => setTimeout(...args),
    clearTimeout,
    setInterval: (...args) => setInterval(...args),
    clearInterval,
  };
  win.window = win;
  return win;
}

function makeHarness() {
  const doc = createDocument();
  const win = createWindow(doc);
  return { doc, win };
}

module.exports = {
  El,
  createDocument,
  createWindow,
  createThreeStub,
  makeHarness,
  matchesSelector,
};