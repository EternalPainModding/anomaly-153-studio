/* Node logic tests for frontend/modules/mod_archive_panel.js (M2.3 slice 7).
 *
 * The panel is a plain ES module: all browser access goes through a
 * captured `win`, so it loads headless under Node and is driven here with
 * a fake window/DOM. Run directly:
 *   `node tests/m23_mod_archive_panel_node_test.js`
 * Exits non-zero on any failed assertion. Not a source-string/regex test
 * -- the real DOM wiring is verified by studio-browser-check.
 */
"use strict";
const assert = require("assert");
const { createStudioModArchivePanel } = require("../frontend/modules/mod_archive_panel.js");
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();

/* ---------------- minimal fake window + DOM ---------------- */

class FakeClassList {
  constructor() { this._s = new Set(); }
  add(...a) { a.forEach((x) => this._s.add(x)); }
  remove(...a) { a.forEach((x) => this._s.delete(x)); }
  toggle(x, force) {
    if (force === undefined) force = !this._s.has(x);
    force ? this._s.add(x) : this._s.delete(x);
    return force;
  }
  contains(x) { return this._s.has(x); }
}

function registerIdsFromHtml(doc, html) {
  if (!html || !doc) return;
  const re = /id="([^"]+)"/g;
  let m;
  while ((m = re.exec(html))) {
    const id = m[1];
    if (!doc.els[id]) {
      const tag = /\<input/i.test(html.slice(Math.max(0, m.index - 20), m.index + 40)) ? "INPUT" : "DIV";
      const el = new FakeEl(tag, doc);
      el._id = id;
      doc.els[id] = el;
    }
  }
}

class FakeEl {
  constructor(tagName = "DIV", doc) {
    this.tagName = tagName;
    this.doc = doc;
    this._id = "";
    this.style = {};
    this.dataset = {};
    this.classList = new FakeClassList();
    this.disabled = false;
    this.readOnly = false;
    this.placeholder = "";
    this.title = "";
    this.textContent = "";
    this.value = "";
    this._innerHTML = "";
    this.children = [];
    this._listeners = {};
    this.focused = false;
    this.selected = false;
    this.clicked = false;
    this.href = null;
    this.download = null;
  }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  setAttribute(k, v) { this[k] = v; }
  getAttribute(k) { return k in this ? this[k] : null; }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener() { /* no-op */ }
  querySelector(sel) {
    if (typeof sel === "string" && sel.startsWith("#")) return this.doc.els[sel.slice(1)] || null;
    return null;
  }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { height: 132, width: 100 }; }
  focus() { this.focused = true; }
  select() { this.selected = true; }
  click() { this.clicked = true; }
  remove() { this._removed = true; }
  get id() { return this._id; }
  set id(v) {
    this._id = v;
    if (this.doc && v) this.doc.els[v] = this;
  }
  set innerHTML(html) {
    this._innerHTML = html;
    registerIdsFromHtml(this.doc, html);
  }
  get innerHTML() { return this._innerHTML; }
}

class FakeDoc {
  constructor() {
    this.els = {};
    this.created = [];
    this.body = new FakeEl("BODY", this);
    this.body.style = {};
    this.body.classList = new FakeClassList();
  }
  createElement(tag) {
    const el = new FakeEl(tag, this);
    this.created.push(el);
    if (el.id) this.els[el.id] = el;
    return el;
  }
  register(el) { if (el.id) this.els[el.id] = el; return el; }
  getElementById(id) { return this.els[id] || null; }
  querySelector() { return null; }
  addEventListener() { /* no-op */ }
  removeEventListener() { /* no-op */ }
}

function mkWindow() {
  const doc = new FakeDoc();
  const calls = [];
  const toasts = [];
  let customFetch = null;
  const win = {
    document: doc,
    studioFetchJson: async (url, opts) => {
      calls.push({ url, method: (opts && opts.method) || "GET", body: opts && opts.body });
      if (typeof customFetch === "function") return customFetch(url, opts);
      if (url === "/api/preflight") {
        return {
          ok: true,
          json: async () => ({
            ok: true,
            summary: { checks_passed: 4, checks_run: 4, error_count: 0, warn_count: 0 },
          }),
        };
      }
      return { ok: true, json: async () => ({ ok: true, download_url: "/api/quests/download_mod/out.zip", zip_filename: "out.zip", size_bytes: 123, included_files: [], warnings: [] }) };
    },
    winFail: () => { throw new Error("network down"); },
    showStudioToast: (msg, isErr) => { toasts.push({ msg, isErr }); },
    escapeHtml: (s) => String(s),
    currentLang: "en",
    setFetch(res) { customFetch = async () => res; },
    setFetchFail() { customFetch = async () => { throw new Error("backend down"); }; },
  };
  function el(id) {
    let e = doc.els[id];
    if (!e) {
      e = new FakeEl("DIV", doc);
      e.id = id;
      doc.register(e);
    }
    return e;
  }
  return { win, doc, calls, toasts, el };
}

function mkPanelWindow() {
  const { win, doc, calls, toasts, el } = mkWindow();
  win.studioInputValidation = {
    modArchiveValidateInput: (name, version, author) => {
      const n = String(name || "").trim();
      const v = String(version || "").trim() || "1.0.0";
      if (!n) return { ok: false, error: "Mod archive name is empty -- enter one. Nothing was exported.", modName: n, version: v };
      return { ok: true, modName: n, safeName: n, version: v, author: String(author || "").trim(), zipFilename: `${n}_v${v}.zip`, sanitized: false, authorDefaulted: false };
    },
  };
  return { win, doc, calls, toasts, el };
}

// ---------------- loads headless without a window ----------------

check("loads without a window and exposes the factory API", () => {
  const p = createStudioModArchivePanel({});
  assert.ok(p);
  assert.strictEqual(typeof p.open, "function");
  assert.strictEqual(typeof p.close, "function");
  assert.strictEqual(typeof p.refreshPreview, "function");
  assert.strictEqual(typeof p.isOpen, "function");
  assert.strictEqual(p.isOpen(), false);
  assert.strictEqual(p.open(), false); // no document -> nothing to open, no throw
  assert.strictEqual(p.isOpen(), false);
});

check("validation fallback when input_validation is not ready", () => {
  const { win, doc } = mkPanelWindow();
  delete win.studioInputValidation;
  const p = createStudioModArchivePanel({ window: win });
  p.open();
  // Non-empty name validates OK with a computed (safe) zip filename.
  assert.strictEqual(doc.getElementById("lblModArchivePreview").textContent,
    "Will write exports/Anomaly_153_Custom_Quest_Mod_v1.0.0.zip");
  assert.strictEqual(doc.getElementById("inpModArchiveName").value, "Anomaly_153_Custom_Quest_Mod");
  // Empty name still surfaces the missing-module error instead of a preview.
  doc.getElementById("inpModArchiveName").value = "";
  p.refreshPreview();
  assert.strictEqual(doc.getElementById("lblModArchivePreview").textContent,
    "input_validation not loaded.");
});

// ---------------- open() with a document ----------------

check("open() builds the panel once, applies defaults and shows a preview", () => {
  const { win, doc, el } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  assert.strictEqual(p.open(), true);
  const panel = doc.getElementById("modArchivePanel");
  assert.strictEqual(panel.style.display, "flex");
  assert.strictEqual(el("inpModArchiveName").value, "Anomaly_153_Custom_Quest_Mod");
  assert.strictEqual(el("inpModArchiveVersion").value, "1.0.0");
  assert.strictEqual(el("inpModArchiveAuthor").value, "EternalPain");
  assert.strictEqual(el("lblModArchivePreview").textContent,
    "Will write exports/Anomaly_153_Custom_Quest_Mod_v1.0.0.zip");
  assert.strictEqual(el("lblModArchiveStatus").textContent, "");
  assert.strictEqual(p.isOpen(), true);
  p.close();
  assert.strictEqual(panel.style.display, "none");
  assert.strictEqual(p.isOpen(), false);
  // Reopening reuses the same panel instance (no duplicates).
  p.open();
  assert.strictEqual(panel.style.display, "flex");
  assert.strictEqual(panel, doc.getElementById("modArchivePanel"));
  assert.strictEqual(p.isOpen(), true);
});

check("open() applies title / desc / modName / version / author overrides", () => {
  const { win, doc, el } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  p.open({
    title: "Export Single Quest (.zip): my_quest",
    desc: "Single-quest description.",
    modName: "My_Custom_Mod",
    version: "2.3.4",
    author: "Tester",
  });
  assert.strictEqual(el("lblModArchiveTitle").textContent, "Export Single Quest (.zip): my_quest");
  assert.strictEqual(el("lblModArchiveDesc").textContent, "Single-quest description.");
  assert.strictEqual(el("inpModArchiveName").value, "My_Custom_Mod");
  assert.strictEqual(el("lblModArchivePreview").textContent, "Will write exports/My_Custom_Mod_v2.3.4.zip");
});

check("refreshPreview shows the validation error for invalid input", () => {
  const { win, doc, el } = mkPanelWindow();
  win.studioInputValidation = {
    modArchiveValidateInput: () => ({ ok: false, error: "Mod archive name is empty -- enter one. Nothing was exported." }),
  };
  const p = createStudioModArchivePanel({ window: win });
  p.open({ modName: "" });
  assert.strictEqual(el("lblModArchivePreview").textContent,
    "Mod archive name is empty -- enter one. Nothing was exported.");
  assert.strictEqual(el("lblModArchiveStatus").textContent, "");
});

check("invalid input disables the export button and valid input re-enables it", () => {
  const { win, doc, el } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  p.open();
  assert.strictEqual(el("btnModArchiveExport").disabled, false, "valid defaults enable export");
  el("inpModArchiveName").value = "   ";
  p.refreshPreview();
  assert.strictEqual(el("btnModArchiveExport").disabled, true,
    "whitespace-only name must disable export");
  assert.ok(el("lblModArchivePreview").textContent.length > 0, "error shown in preview");
  el("inpModArchiveName").value = "My_Mod";
  p.refreshPreview();
  assert.strictEqual(el("btnModArchiveExport").disabled, false,
    "valid name must re-enable export");
});

check("reopening the panel resets version/author to defaults (no stale values leak)", () => {
  const { win, doc, el } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  p.open({ modName: "My_Mod", version: "9.9.9", author: "Someone" });
  assert.strictEqual(el("inpModArchiveVersion").value, "9.9.9");
  assert.strictEqual(el("inpModArchiveAuthor").value, "Someone");
  p.open({ modName: "Other_Mod" });
  assert.strictEqual(el("inpModArchiveName").value, "Other_Mod");
  assert.strictEqual(el("inpModArchiveVersion").value, "1.0.0",
    "a reopened export must not reuse the previous version");
  assert.strictEqual(el("inpModArchiveAuthor").value, "EternalPain",
    "a reopened export must not reuse the previous author");
  assert.strictEqual(el("lblModArchivePreview").textContent,
    "Will write exports/Other_Mod_v1.0.0.zip");
});

check("reopening resets metadata and re-syncs the export button (invalid stays disabled)", () => {
  const { win, doc, el } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  p.open({ modName: "My_Mod", version: "9.9.9", author: "Someone" });
  assert.strictEqual(el("btnModArchiveExport").disabled, false,
    "valid overrides enable export");
  p.open({ modName: "Other_Mod" }); // reset path must refresh the button too
  assert.strictEqual(el("inpModArchiveVersion").value, "1.0.0");
  assert.strictEqual(el("inpModArchiveAuthor").value, "EternalPain");
  assert.strictEqual(el("btnModArchiveExport").disabled, false,
    "valid defaults after reopen must enable export");
  el("inpModArchiveName").value = "   ";
  p.refreshPreview();
  assert.strictEqual(el("btnModArchiveExport").disabled, true,
    "invalid input after reopen must disable export");
});

// ---------------- export flow ----------------

check("export success POSTs the default payload, downloads and notifies onExported", async () => {
  const { win, doc, el, calls } = mkPanelWindow();
  let onExportedArgs = null;
  const p = createStudioModArchivePanel({ window: win });
  p.open({
    modName: "My_Mod",
    version: "1.0.0",
    author: "Me",
    buildPayload: (v) => ({ mod_name: v.modName, version: v.version, author: v.author, include_loadscreen: true }),
    onExported: (out, warnings) => { onExportedArgs = [out, warnings]; },
  });
  const exportClick = el("btnModArchiveExport")._listeners["click"][0]();
  await exportClick;

  assert.strictEqual(calls.length, 2);
  assert.strictEqual(calls[0].url, "/api/preflight");
  assert.strictEqual(calls[1].url, "/api/quests/export_mod");
  assert.strictEqual(calls[0].method, "POST");
  const body = JSON.parse(calls[1].body);
  assert.deepStrictEqual(body, { mod_name: "My_Mod", version: "1.0.0", author: "Me", include_loadscreen: true });

  const anchor = doc.created.filter(
    (e) => String(e.tagName).toLowerCase() === "a" && e.clicked,
  ).pop();
  assert.ok(anchor, "download anchor created");
  assert.strictEqual(String(anchor.tagName).toUpperCase(), "A");
  assert.strictEqual(anchor.href, "/api/quests/download_mod/out.zip");
  assert.strictEqual(anchor.download, "out.zip");
  assert.strictEqual(anchor.clicked, true);
  assert.deepStrictEqual(onExportedArgs, [
    { ok: true, download_url: "/api/quests/download_mod/out.zip", zip_filename: "out.zip", size_bytes: 123, included_files: [], warnings: [] },
    [],
  ]);
  assert.ok(el("lblModArchiveStatus").textContent.includes("Created exports/out.zip (123 bytes"));
});

check("export uses a custom buildPayload when provided", async () => {
  const { win, doc, el, calls } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  p.open({ modName: "X", buildPayload: (v) => ({ custom: true, mod_name: v.modName }) });
  await el("btnModArchiveExport")._listeners["click"][0]();
  assert.strictEqual(calls.length, 2);
  assert.strictEqual(calls[0].url, "/api/preflight");
  assert.deepStrictEqual(JSON.parse(calls[1].body), { custom: true, mod_name: "X" });
});

check("export blocked when preflight fails posts nothing to export_mod", async () => {
  const { win, el, calls } = mkPanelWindow();
  win.studioFetchJson = async (url, opts) => {
    calls.push({ url, body: opts && opts.body });
    if (url === "/api/preflight") {
      return {
        ok: false,
        json: async () => ({
          ok: false,
          summary: { error_count: 2 },
          errors: [{ code: "SOFTLOCK_NO_ENTRY", message_en: "graph blocked" }],
        }),
      };
    }
    return { ok: true, json: async () => ({ ok: true }) };
  };
  const p = createStudioModArchivePanel({ window: win });
  p.open({ modName: "My_Mod", version: "1.0.0", author: "Me" });
  await el("btnModArchiveExport")._listeners["click"][0]();
  assert.strictEqual(calls.length, 1);
  assert.strictEqual(calls[0].url, "/api/preflight");
  assert.ok(el("lblModArchiveStatus").textContent.includes("graph blocked"));
});

check("export with invalid input posts nothing and shows the error", async () => {
  const { win, doc, el, calls } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  p.open();
  el("inpModArchiveName").value = "";
  await el("btnModArchiveExport")._listeners["click"][0]();
  assert.strictEqual(calls.length, 0, "no export request when validation fails");
  assert.strictEqual(el("lblModArchiveStatus").textContent,
    "Mod archive name is empty -- enter one. Nothing was exported.");
  assert.strictEqual(el("lblModArchiveStatus").style.color, "#d29a86");
});

check("export backend failure shows the error and toasts", async () => {
  const { win, doc, el, calls, toasts } = mkPanelWindow();
  win.setFetchFail();
  const p = createStudioModArchivePanel({ window: win });
  p.open({ modName: "My_Mod" });
  await el("btnModArchiveExport")._listeners["click"][0]();
  assert.strictEqual(calls.length, 1);
  assert.strictEqual(el("lblModArchiveStatus").textContent.includes("Mod archive export failed: backend down"), true);
  assert.strictEqual(el("lblModArchiveStatus").style.color, "#d29a86");
  assert.strictEqual(toasts.length, 1);
  assert.strictEqual(toasts[0].isErr, true);
  assert.ok(toasts[0].msg.includes("backend down"));
});

// ---------------- close mechanics ----------------

check("close button, Escape and backdrop click all close the panel", () => {
  const { win, doc, el } = mkPanelWindow();
  const p = createStudioModArchivePanel({ window: win });
  p.open();
  const panel = doc.getElementById("modArchivePanel");
  assert.strictEqual(panel.style.display, "flex");

  el("btnModArchiveClose")._listeners["click"][0]();
  assert.strictEqual(panel.style.display, "none");

  p.open();
  panel._listeners["keydown"].forEach((fn) => fn({ key: "Escape" }));
  assert.strictEqual(panel.style.display, "none");

  p.open();
  panel._listeners["click"].forEach((fn) => fn({ target: panel }));
  assert.strictEqual(panel.style.display, "none");
});

finish("MOD_ARCHIVE_PANEL_NODE_TESTS_PASS");
