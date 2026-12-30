from pro_tabs_sources import read_pro_tabs_js
"""Paket AK: honest failures -- autosave chain, validation,
clipboard copies, last native confirm dialogs.

Found while scanning for the largest remaining solvable items:
(1) a network throw inside persistGraphNow rejected the save
chain itself, so every later graph autosave silently never ran
again; (2) a failed live validation left the previous
"Validation: OK" badge standing and the pre-set signature
blocked retries; (3) four copy buttons toasted "Copied"
regardless of the clipboard result; (4) the last two native
confirm() dialogs (multi-delete, LTX override delete).

The logic cores are extracted from the shipped frontend and
executed for real under Node with stubbed fetch/document.
"""
import json
import pathlib
import sys
import subprocess
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def extract(text, start, end):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def run_node(code):
    proc = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


RESTORE_HARNESS = pathlib.Path(__file__).resolve().parent / "restore_failure_harness.mjs"


def run_restore_harness():
    proc = subprocess.run(
        ["node", str(RESTORE_HARNESS)], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=30, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


class TestCopyTextCore(unittest.TestCase):
    def test_copy_outcomes_are_honest(self):
        out = run_node(f"""
const u = require({json.dumps(str(FE / "studio_utils.js"))});
(async () => {{
  const written = [];
  const results = {{
    empty: await u.studioCopyText(""),
    nullText: await u.studioCopyText(null),
    noApi: await u.studioCopyText("x", null),
    denied: await u.studioCopyText("x",
      {{writeText: async () => {{ throw new Error("denied"); }}}}),
    ok: await u.studioCopyText("hello",
      {{writeText: async (v) => written.push(v)}}),
    written,
    confirmNoDom: await u.studioConfirm({{message: "delete?"}}),
  }};
  console.log(JSON.stringify(results));
}})();
""")
        r = json.loads(out.strip().splitlines()[-1])
        self.assertFalse(r["empty"]["ok"])
        self.assertFalse(r["nullText"]["ok"])
        self.assertFalse(r["noApi"]["ok"])
        self.assertIn("unavailable", r["noApi"]["error"])
        self.assertFalse(r["denied"]["ok"])
        self.assertEqual(r["denied"]["error"], "denied")
        self.assertTrue(r["ok"]["ok"])
        self.assertEqual(r["written"], ["hello"])
        # Destructive confirm never auto-confirms without a DOM.
        self.assertFalse(r["confirmNoDom"])

    def test_all_copy_sites_use_the_honest_helper(self):
        sources = {
            "studio_v010_alpha.js": read_v010_alpha_js(),
            "quest_graph_events.js": read("modules/quest_graph_events.js"),
        }
        for name, text in sources.items():
            self.assertIn("studioCopyText", text, name)
        for name, text in {
            **sources,
            "index.html": read("index.html"),
        }.items():
            self.assertNotIn("clipboard.writeText", text, name)
            self.assertNotIn("clipboard?.writeText", text, name)


class TestConfirmDialogs(unittest.TestCase):
    def test_no_native_confirm_or_alert_remains(self):
        for name in ("studio_utils.js",
                     "studio_pro_tabs.js", "studio_v010_alpha.js",
                     "studio_segment_nav.js", "index.html"):
            text = read(name)
            self.assertNotIn("window.confirm(", text, name)
            self.assertNotIn("window.alert(", text, name)

    def test_confirm_core_is_text_only_and_cancel_first(self):
        utils = read("studio_utils.js")
        core = extract(utils, "let _confirmChain",
                       "if (global) global.studioConfirm")
        self.assertIn("message.textContent", core)
        self.assertIn("title.textContent", core)
        self.assertNotIn("innerHTML", core)
        self.assertIn("cancelBtn.focus()", core)
        self.assertIn('"Escape"', core)

    def test_both_destructive_sites_ask_in_app(self):
        grp = read("modules/placement_group_clipboard.js")
        self.assertIn("await window.studioConfirm({", grp)
        self.assertIn('confirmLabel: "Delete"', grp)
        index = read_shell_js()
        self.assertIn("await window.studioConfirm({", index)
        self.assertIn("confirmLabel: 'Delete override'", index)


class TestAutosaveChainSurvivesNetworkFailure(unittest.TestCase):
    def test_failed_save_does_not_poison_later_saves(self):
        pers = (ROOT / "frontend" / "modules" / "quest_graph_persistence.js"
                ).read_text(encoding="utf-8")
        core = extract(pers, "export function persistGraphNow()",
                       "// Last edit inside the debounce window still leaves on tab close.")
        # Module export is not valid under `node -e` (CommonJS).
        core = core.replace("export function persistGraphNow()",
                            "function persistGraphNow()")
        out = run_node("""
const state = {
  _graphPersistChain: Promise.resolve(),
  _graphPersistReady: true,
  _graphPersistDisabled: false,
  _graphPersistSignature: "",
  _graphPersistErrorSignature: "",
};
global.state = state;
global.window = global;
global.showStudioToast = (msg, isErr) => toasts.push([msg, isErr]);
function graphPersistPayload() {
  return {kind: "quest", graph_id: "custom", v: payloadVersion};
}
let payloadVersion = 1;
const toasts = [];
let fetchMode = "throw";
global.fetch = async () => {
  if (fetchMode === "throw") throw new Error("Failed to fetch");
  return {ok: true, status: 200,
          json: async () => ({ok: true, warnings: []})};
};
""" + core + """
(async () => {
  const first = await persistGraphNow();
  const dirtyAfterFail =
    state._graphPersistSignature !== JSON.stringify(graphPersistPayload());
  fetchMode = "ok";
  const second = await persistGraphNow();  // same graph retries
  const cleanAfterRetry =
    state._graphPersistSignature === JSON.stringify(graphPersistPayload());
  payloadVersion = 2;
  const third = await persistGraphNow();  // later edits still save
  console.log(JSON.stringify({
    first, dirtyAfterFail, secondOk: second && second.ok,
    cleanAfterRetry, thirdOk: third && third.ok,
    errorToasts: toasts.filter((t) => t[1]).length,
    toastMentionsRetry: toasts.some(
      (t) => t[0].includes("retry on the next edit")),
  }));
})();
""")
        r = json.loads(out.strip().splitlines()[-1])
        self.assertFalse(r["first"]["ok"])
        self.assertTrue(r["dirtyAfterFail"])
        self.assertTrue(r["secondOk"])
        self.assertTrue(r["cleanAfterRetry"])
        self.assertTrue(r["thirdOk"])
        self.assertEqual(r["errorToasts"], 1)
        self.assertTrue(r["toastMentionsRetry"])


class TestValidationFailureIsHonest(unittest.TestCase):
    def test_failed_validation_clears_ok_and_allows_retry(self):
        val = (ROOT / "frontend" / "modules" / "quest_graph_validation.js"
               ).read_text(encoding="utf-8")
        core = extract(val, "export async function validateCurrentStudioGraph()",
                       "export { selectBlueprintNode } from \"./quest_graph_bind.js\";")
        # Module export is not valid under `node -e` (CommonJS): hoist it
        # onto window like the legacy monolith body did.
        core = core.replace("export async function validateCurrentStudioGraph()",
                            "async function validateCurrentStudioGraph()")
        core += "\nwindow.validateCurrentStudioGraph = validateCurrentStudioGraph;"
        out = run_node("""
const state = {
  _validationSignature: "",
  _simAssumeExternal: false,
  currentGraph: {id: "g", nodes: [], edges: []},
};
const badge = {textContent: "Validation: OK", style: {}};
const panel = {textContent: "", style: {}};
global.state = state;
global.window = global;
window.placedStudioObjects = [];
window.currentSpawns = [];
global.document = {getElementById: (id) =>
  id === "qValidationBadge" ? badge : panel};
function graphValidationSignature() { return "sig1"; }
let rendered = null;
function renderGraphValidation(result) {
  rendered = result;
  badge.textContent = "Validation: OK";
}
let fetchMode = "throw";
global.fetch = async () => {
  if (fetchMode === "throw") throw new Error("Failed to fetch");
  if (fetchMode === "http500") {
    return {ok: false, status: 500,
            json: async () => ({error: "boom"})};
  }
  return {ok: true, status: 200,
          json: async () => ({error_count: 0, warn_count: 0})};
};
""" + core + """
(async () => {
  const failed = await window.validateCurrentStudioGraph();
  const badgeAfterFail = badge.textContent;
  const panelAfterFail = panel.textContent;
  const sigAfterFail = state._validationSignature;
  fetchMode = "http500";
  const httpFailed = await window.validateCurrentStudioGraph();
  fetchMode = "ok";
  const ok = await window.validateCurrentStudioGraph();
  console.log(JSON.stringify({
    failed, badgeAfterFail, panelAfterFail, sigAfterFail,
    httpFailed, okErrorCount: ok && ok.error_count,
    badgeAfterOk: badge.textContent,
    renderedErrorCount: rendered && rendered.error_count,
  }));
})();
""")
        r = json.loads(out.strip().splitlines()[-1])
        self.assertFalse(r["failed"]["ok"])
        self.assertEqual(r["badgeAfterFail"], "Validation: unavailable")
        self.assertIn("not an OK result", r["panelAfterFail"])
        self.assertEqual(r["sigAfterFail"], "")  # retry not blocked
        self.assertFalse(r["httpFailed"]["ok"])
        self.assertEqual(r["httpFailed"]["error"], "boom")
        self.assertEqual(r["okErrorCount"], 0)
        self.assertEqual(r["badgeAfterOk"], "Validation: OK")
        self.assertEqual(r["renderedErrorCount"], 0)

    def test_restore_failure_toasts_instead_of_console_only(self):
        # Executed against the real module: a network rejection and an HTTP
        # 500 on the restore GET must each surface a user-visible toast and
        # must not touch the persisted/current graph.  A console-only
        # fallback (the old fake-green behaviour) fails here.
        r = run_restore_harness()
        for case in ("network", "http"):
            c = r[case]
            self.assertFalse(c["ok"], case)
            self.assertEqual(len(c["toasts"]), 1,
                             f"{case}: expected one toast, got {c['toasts']}")
            msg, is_error = c["toasts"][0]
            self.assertTrue(is_error, case)
            self.assertIn("could not be loaded", msg, case)
            self.assertEqual([x["method"] for x in c["calls"]], ["GET"], case)
            self.assertTrue(c["graphUntouched"], case)
        self.assertIn("the saved graph was not touched",
                      r["network"]["toasts"][0][0])
        self.assertIn("network down", r["network"]["toasts"][0][0])
        self.assertIn("HTTP 500", r["http"]["toasts"][0][0])

        # A 200 with an explicit error body must surface the backend's own
        # message (the out.error branch), keep the GET-only request and leave
        # the graph untouched.  The old source-grep test never reached this
        # branch; a fall-through that treated the body as a graph would fail.
        c = r["httpErrorBody"]
        self.assertFalse(c["ok"], "httpErrorBody")
        self.assertEqual(len(c["toasts"]), 1,
                         f"httpErrorBody: expected one toast, got {c['toasts']}")
        msg, is_error = c["toasts"][0]
        self.assertTrue(is_error, "httpErrorBody")
        self.assertIn("corrupt persisted graph", msg,
                      "httpErrorBody: backend error text missing from toast")
        self.assertEqual([x["method"] for x in c["calls"]], ["GET"],
                         "httpErrorBody")
        self.assertTrue(c["graphUntouched"], "httpErrorBody")

    def test_shortcuts_tab_only_no_handbook(self):
        # Handbook removed 2026-12-21 (shortcuts only, per Nils).
        pro = read_pro_tabs_js()
        val = (ROOT / "frontend" / "modules" / "quest_graph_validation.js"
               ).read_text(encoding="utf-8")
        self.assertIn("Validation: unavailable", val)
        self.assertIn("Keyboard & Mouse Shortcuts", pro)
        self.assertNotIn("Complete Handbook", pro)


class TestCacheRegistryKeepsEveryInvalidator(unittest.TestCase):
    def test_second_registration_does_not_steal_the_first(self):
        sys.path.insert(0, str(ROOT / "backend"))
        import cache_registry
        calls = []
        cache_registry.register_cache_invalidator(
            "paket_ak_test", lambda: calls.append("first"))
        cache_registry.register_cache_invalidator(
            "paket_ak_test", lambda: calls.append("second"))
        report = cache_registry.invalidate_caches("paket_ak_test")
        self.assertEqual(calls, ["first", "second"])
        self.assertEqual(report["invalidated"].count("paket_ak_test"), 1)
        self.assertNotIn("paket_ak_test", report["errors"])


if __name__ == "__main__":
    unittest.main()
