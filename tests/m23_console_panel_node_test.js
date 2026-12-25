/* Node logic tests for frontend/modules/console_panel.js (M2.3 slice 7).
 *
 * The console panel is a plain ES module with no framework: all browser
 * access goes through a captured `win`, so it loads headless under Node and
 * is driven here with a fake window/DOM. Run directly:
 *   `node tests/m23_console_panel_node_test.js`
 * Exits non-zero on any failed assertion. Not a source-string/regex test --
 * the real DOM wiring is verified by studio-browser-check.
 */
"use strict";
const assert = require("assert");
const { createStudioConsolePanel } = require("../frontend/modules/console_panel.js");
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

class FakeEl {
  constructor(tagName = "DIV") {
    this.tagName = tagName;
    this.id = "";
    this.style = {};
    this.dataset = {};
    this.classList = new FakeClassList();
    this.disabled = false;
    this.readOnly = false;
    this.placeholder = "";
    this.title = "";
    this.textContent = "";
    this.innerHTML = "";
    this.value = "";
    this.children = [];
    this._listeners = {};
  }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  setAttribute(k, v) { this[k] = v; }
  getAttribute(k) { return k in this ? this[k] : null; }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener() { /* no-op */ }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { height: 132, width: 100 }; }
}

class FakeDoc {
  constructor() {
    this.els = {};
    this.body = new FakeEl("BODY");
    this.body.style = {};
    this.body.classList = new FakeClassList();
  }
  createElement(tag) { return new FakeEl(tag); }
  register(el) { if (el.id) this.els[el.id] = el; }
  getElementById(id) { return this.els[id] || null; }
  querySelector() { return null; }
  addEventListener() { /* no-op */ }
  removeEventListener() { /* no-op */ }
}

function mkWindow() {
  const doc = new FakeDoc();
  const calls = [];
  const fetchJson = async (url, opts) => {
    calls.push({ url, method: (opts && opts.method) || "GET", body: opts && opts.body });
    if (url === "/api/sdk/manifest") return { ok: true, capabilities: { console_exec: true } };
    if (url.startsWith("/api/console_logs?since_id=")) return { ok: true, logs: [], latest_id: 0 };
    if (url === "/api/console_logs/append") return { ok: true };
    if (url === "/api/console_logs/clear") return { ok: true };
    if (url === "/api/sdk/hot_reload") return { ok: true };
    if (url === "/api/console_logs/exec") return { ok: true };
    return { ok: true };
  };
  fetchJson.fail = () => { throw new Error("network down"); };
  const win = {
    document: doc,
    studioFetchJson: fetchJson,
    showStudioToast: (msg, isErr) => { calls.push({ toast: msg, isErr }); },
    studioCopyText: async (text) => ({ ok: true }),
    escapeHtml: (s) => String(s),
    currentLang: "en",
    dispatchEvent: (ev) => {},
    addEventListener: () => { /* no-op */ },
    removeEventListener: () => { /* no-op */ },
    _studioBootId: null,
    location: { reload: () => { calls.push({ reload: true }); } },
    Event: class Event {},
    validateCurrentStudioGraph: async () => { calls.push({ validateGraph: true }); },
  };
  function el(id) {
    const e = new FakeEl();
    e.id = id;
    doc.register(e);
    return e;
  }
  return { win, doc, calls, fetchJson, el };
}

const RO_MSG_FRAG = "Set ANOMALY_STUDIO_QA=1 on the Studio server to enable exec";

// ---------------- module loads headless (no window) ----------------

check("loads without a window and exposes the factory API", () => {
  const p = createStudioConsolePanel({});
  assert.ok(p);
  assert.strictEqual(typeof p.inject, "function");
  assert.strictEqual(typeof p.setCollapsed, "function");
  assert.strictEqual(typeof p.isCollapsed, "function");
  assert.strictEqual(typeof p.syncConsoleExecUi, "function");
  assert.strictEqual(typeof p.refreshConsoleExecAvailability, "function");
  assert.strictEqual(typeof p.renderConsoleLogs, "function");
  assert.strictEqual(typeof p.poll, "function");
  assert.strictEqual(typeof p.appendLog, "function");
  // No window -> nothing touches the browser; inject is a safe no-op.
  assert.doesNotThrow(() => p.inject());
  assert.strictEqual(p.isCollapsed(), false);
});

check("appendLog without fetchJson returns false (not silent success)", async () => {
  const p = createStudioConsolePanel({});
  const ok = await p.appendLog("INFO", "hi", "hi", "ui");
  assert.strictEqual(ok, false);
});

// ---------------- inject / collapse / poll with a fake window ----------------

check("inject builds the panel once without throwing", () => {
  const { win, doc } = mkWindow();
  const p = createStudioConsolePanel({ window: win });
  assert.doesNotThrow(() => p.inject());
  assert.strictEqual(doc.body.style.paddingBottom, "176px");
  assert.strictEqual(p.isCollapsed(), false);
  // Second inject is idempotent (panel already present in fake terms -> no-op guard).
  assert.doesNotThrow(() => p.inject());
});

check("refreshConsoleExecAvailability enables exec when the manifest reports it", async () => {
  const { win, doc, el } = mkWindow();
  el("studioConsoleExecStatus");
  const p = createStudioConsolePanel({ window: win });
  assert.strictEqual(p.studioConsoleExecEnabled, false); // initial: read-only
  await p.refreshConsoleExecAvailability(); // /api/sdk/manifest -> console_exec: true
  assert.strictEqual(p.studioConsoleExecEnabled, true);
  assert.strictEqual(doc.getElementById("studioConsoleExecStatus").textContent.includes("enabled"), true);
});

check("setCollapsed / isCollapsed toggle panel height and body class", () => {
  const { win, doc, el } = mkWindow();
  const panel = el("studioConsolePanel");
  panel.dataset.rdExpandedH = "176";
  const btnCollapse = el("btnConsoleCollapse");
  const p = createStudioConsolePanel({ window: win });

  p.setCollapsed(true);
  assert.strictEqual(p.isCollapsed(), true);
  assert.strictEqual(panel.style.height, "34px");
  assert.strictEqual(doc.body.classList.contains("rd-console-collapsed"), true);
  assert.strictEqual(doc.body.style.paddingBottom, "34px");
  assert.strictEqual(btnCollapse.textContent, "▲");

  p.setCollapsed(false);
  assert.strictEqual(p.isCollapsed(), false);
  assert.strictEqual(panel.style.height, "176px");
  assert.strictEqual(doc.body.classList.contains("rd-console-collapsed"), false);
  assert.strictEqual(doc.body.style.paddingBottom, "176px");
  assert.strictEqual(btnCollapse.textContent, "▼");
});

check("syncConsoleExecUi disables the command input in read-only mode", () => {
  const { win, doc, el } = mkWindow();
  el("v010ConsoleCmdInput");
  el("btnConsoleCmdExec");
  el("btnConsoleHotReload");
  el("studioConsoleExecStatus");
  const p = createStudioConsolePanel({ window: win });

  p.studioConsoleExecEnabled = false;
  p.syncConsoleExecUi();
  const inp = doc.getElementById("v010ConsoleCmdInput");
  assert.strictEqual(inp.disabled, true);
  assert.strictEqual(inp.readOnly, true);
  assert.strictEqual(inp.placeholder.includes(RO_MSG_FRAG), true);
  assert.strictEqual(doc.getElementById("btnConsoleCmdExec").disabled, true);
  assert.strictEqual(doc.getElementById("studioConsoleExecStatus").textContent.includes("read-only"), true);

  p.studioConsoleExecEnabled = true;
  p.syncConsoleExecUi();
  assert.strictEqual(doc.getElementById("v010ConsoleCmdInput").disabled, false);
  assert.strictEqual(doc.getElementById("v010ConsoleCmdInput").placeholder.includes("quest.complete"), true);
  assert.strictEqual(doc.getElementById("studioConsoleExecStatus").textContent.includes("enabled"), true);
  assert.strictEqual(doc.getElementById("btnConsoleHotReload").disabled, false);
});

check("appendLog posts to /api/console_logs/append and returns true", async () => {
  const { win, doc, calls, fetchJson } = mkWindow();
  const p = createStudioConsolePanel({ window: win });
  const ok = await p.appendLog("INFO", "Spawn placed.", "Объект размещён", "ui");
  assert.strictEqual(ok, true);
  const appendCall = calls.find((c) => c.url === "/api/console_logs/append");
  assert.ok(appendCall, "expected a POST to /api/console_logs/append");
  assert.strictEqual(appendCall.method, "POST");
  const body = JSON.parse(appendCall.body);
  assert.strictEqual(body.level, "INFO");
  assert.strictEqual(body.msg_en, "Spawn placed.");
  assert.strictEqual(body.msg_ru, "Объект размещён");
  assert.strictEqual(body.category, "ui");
  // poll() also ran after append -> a console_logs fetch followed
  assert.ok(calls.some((c) => c.url.startsWith("/api/console_logs?since_id=")), "expected a console_logs poll after append");
});

check("appendLog returns false and toasts when the backend is unreachable", async () => {
  const { win, doc, calls } = mkWindow();
  win.studioFetchJson = async () => { throw new Error("network down"); };
  const p = createStudioConsolePanel({ window: win });
  const ok = await p.appendLog("INFO", "hi", "hi", "ui");
  assert.strictEqual(ok, false);
  assert.ok(calls.some((c) => c.toast && c.toast.includes("NOT recorded") && c.isErr === true), "expected a NOT-recorded toast");
});

check("poll fetches console_logs, appends fresh entries and advances lastLogId", async () => {
  const { win, doc, calls, el } = mkWindow();
  const body = el("studioConsoleBody");
  win.studioFetchJson = async (url, opts) => {
    calls.push({ url, method: (opts && opts.method) || "GET", body: opts && opts.body });
    if (url.startsWith("/api/console_logs?since_id=")) {
      return { ok: true, logs: [
        { id: 1, level: "INFO", msg_en: "level loaded", msg_ru: "уровень", ts: "12:00:00", category: "ui" },
        { id: 2, level: "WARN", msg_en: "texture missing", ts: "12:00:01", category: "ui" },
      ], latest_id: 2 };
    }
    return { ok: true };
  };
  const p = createStudioConsolePanel({ window: win });
  await p.poll();
  assert.ok(body.innerHTML.includes("level loaded"), "English log text rendered");
  assert.ok(!body.innerHTML.includes("уровень"), "game RU text must not replace EN in the panel");
  const first = calls.filter((c) => c.url.startsWith("/api/console_logs?since_id=")).length;
  await p.poll();
  const second = calls.filter((c) => c.url.startsWith("/api/console_logs?since_id=")).length;
  assert.strictEqual(second, first + 1); // exactly one more poll request
});

check("two polls with stuck latest_id do not duplicate log lines", async () => {
  const { win, doc, el } = mkWindow();
  const body = el("studioConsoleBody");
  let pollN = 0;
  win.studioFetchJson = async (url) => {
    if (url.startsWith("/api/console_logs?since_id=")) {
      pollN += 1;
      return {
        ok: true,
        logs: [{ id: 1, level: "INFO", msg_en: "once only", ts: "12:00:00", category: "ui" }],
        latest_id: pollN === 1 ? 1 : 1,
      };
    }
    return { ok: true };
  };
  const p = createStudioConsolePanel({ window: win });
  await p.poll();
  assert.ok(body.innerHTML.includes("once only"));
  const lines1 = (body.innerHTML.match(/once only/g) || []).length;
  await p.poll();
  const lines2 = (body.innerHTML.match(/once only/g) || []).length;
  assert.strictEqual(lines1, 1);
  assert.strictEqual(lines2, 1);
});

check("monotonic polls append only new log ids", async () => {
  const { win, doc, el } = mkWindow();
  const body = el("studioConsoleBody");
  let since = 0;
  win.studioFetchJson = async (url) => {
    if (url.startsWith("/api/console_logs?since_id=")) {
      const m = url.match(/since_id=(\d+)/);
      since = m ? Number(m[1]) : 0;
      if (since === 0) {
        return {
          ok: true,
          logs: [{ id: 1, level: "INFO", msg_en: "first", ts: "12:00:00", category: "ui" }],
          latest_id: 1,
        };
      }
      return {
        ok: true,
        logs: [{ id: 2, level: "WARN", msg_en: "second", ts: "12:00:01", category: "ui" }],
        latest_id: 2,
      };
    }
    return { ok: true };
  };
  const p = createStudioConsolePanel({ window: win });
  await p.poll();
  await p.poll();
  assert.ok(body.innerHTML.includes("first"));
  assert.ok(body.innerHTML.includes("second"));
  assert.strictEqual((body.innerHTML.match(/first/g) || []).length, 1);
});

check("renderConsoleLogs renders cached logs into the body", async () => {
  const { win, doc, el, fetchJson } = mkWindow();
  const body = el("studioConsoleBody");
  const badge = el("studioConsoleCountBadge");
  fetchJson.nextLogs = [{ id: 9, level: "INFO", msg_en: "level loaded", ts: "12:00:00", category: "ui" }];
  win.studioFetchJson = async (url) => {
    if (url.startsWith("/api/console_logs?since_id=")) {
      const logs = fetchJson.nextLogs || [];
      fetchJson.nextLogs = null; // one-shot
      return { ok: true, logs, latest_id: 9 };
    }
    return { ok: true };
  };
  const p = createStudioConsolePanel({ window: win });
  await p.poll();
  assert.strictEqual(badge.textContent, "1");
  assert.ok(body.innerHTML.includes("level loaded"), "expected the log message in the body");
  assert.ok(body.innerHTML.includes("[INFO]"), "expected the log level in the body");
  assert.ok(body.innerHTML.includes("[12:00:00]"), "expected the timestamp in the body");
});

finish("CONSOLE_PANEL_NODE_TESTS_PASS");
