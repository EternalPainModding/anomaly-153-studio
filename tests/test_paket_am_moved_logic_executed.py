"""Paket AM: execute the moved Spawn/Lua ok:false honesty guards.

The old test for this behaviour (TestWiringPins.test_spawn_check_and_lua_sim_no_fake_pass
in test_paket_am_honest_loads_actions.py) only grepped the moved modules for
tokens.  A grep stays green when the guard is removed: deleting
``res.ok === false`` from the Spawn guard leaves every grepped token intact,
but an HTTP 200 body with ``ok:false`` and valid counts then prints
"complete: 5 PASS" and toasts success.

These tests import the real modules and feed them exactly that body, with only
I/O injected (fetch, toast, pack log, badge, console poll).  All guard,
message, badge and return-value logic under test is the real code.
"""
import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def run_mjs(template):
    """Run an ESM snippet (top-level await allowed) and parse its JSON stdout."""
    with tempfile.TemporaryDirectory() as td:
        script = pathlib.Path(td) / "check.mjs"
        script.write_text(template, encoding="utf-8")
        proc = subprocess.run(
            ["node", str(script)], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30, cwd=str(ROOT))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return json.loads(proc.stdout.strip().splitlines()[-1])


class TestMovedSpawnLuaHonesty(unittest.TestCase):
    def _spawn_result(self, body):
        template = """
import { createStudioSpawnLoadCheck } from __SPAWN_URI__;
const body = __BODY__;
const logs = [];
const toasts = [];
const api = createStudioSpawnLoadCheck({
  fetchJson: async () => ({ ok: true, status: 200, json: async () => body }),
  showToast: (msg, isErr) => toasts.push([msg, !!isErr]),
  setPackLog: (text) => logs.push(text),
  pollConsoleLogs: async () => {},
  setConsoleExpanded: () => {},
  getLevel: () => "l01_escape",
  getCampaign: () => "tm_escape.ltx",
  getDialog: () => "inf_trader_buy_transitions",
  studioBackendError: (d, status) => `HTTP ${status}`,
});
await api.run();
console.log(JSON.stringify({ logs, toasts }));
"""
        uri = (FE / "modules/spawn_load_check.js").as_uri()
        return run_mjs(template.replace("__SPAWN_URI__", json.dumps(uri))
                        .replace("__BODY__", json.dumps(body)))

    def test_spawn_ok_false_with_valid_counts_does_not_show_pass(self):
        out = self._spawn_result({
            "ok": False, "pass_count": 5, "warn_count": 0, "fail_count": 0,
            "checks": [],
        })
        joined = "\n".join(out["logs"])
        self.assertIn("failed", joined.lower(),
                      f"ok:false body must take the failure path, log was: {joined!r}")
        self.assertNotRegex(joined, r"complete:\s*5\s+PASS",
                            f"ok:false body must not print a PASS summary: {joined!r}")
        self.assertTrue(any(is_err for _, is_err in out["toasts"]),
                        f"ok:false body must toast an error, got {out['toasts']!r}")

    def _lua_result(self, body):
        template = """
import { createStudioProjectActions } from __LUA_URI__;
const body = __BODY__;
const badge = { style: {}, textContent: "" };
const toasts = [];
const api = createStudioProjectActions({
  fetch: async () => ({ ok: true, status: 200, json: async () => body }),
  pollConsoleLogs: async () => {},
  showToast: (msg, isErr) => toasts.push([msg, !!isErr]),
  getActiveProjectId: () => "default",
  getStatusBadgeEl: () => badge,
  backendError: (d, status) => `HTTP ${status}`,
});
const res = await api.runLuaPlacerSimulation("default");
console.log(JSON.stringify({ badge: badge.textContent, toasts, resOk: res && res.ok }));
"""
        uri = (FE / "modules/project_actions.js").as_uri()
        return run_mjs(template.replace("__LUA_URI__", json.dumps(uri))
                       .replace("__BODY__", json.dumps(body)))

    def test_lua_ok_false_does_not_show_pass_badge(self):
        out = self._lua_result({
            "ok": False, "spawned_first_update": 5, "expected_count": 5,
            "script_rel": "x.lua", "warnings": [],
        })
        self.assertNotIn("PASS:", out["badge"],
                         f"ok:false body must not write a PASS badge: {out['badge']!r}")
        self.assertIn("failed", out["badge"].lower(),
                      f"ok:false body must write a failure badge: {out['badge']!r}")
        self.assertTrue(any(is_err for _, is_err in out["toasts"]),
                        f"ok:false body must toast an error, got {out['toasts']!r}")
        self.assertFalse(out["resOk"], "ok:false body must not report success")

    def test_spawn_ok_true_with_valid_counts_shows_pass(self):
        # Positive control: the executed guard must not over-refuse a valid
        # ok:true body.  Regression for a guard that only checked ok:false.
        out = self._spawn_result({
            "ok": True, "pass_count": 5, "warn_count": 0, "fail_count": 0,
            "checks": [],
        })
        joined = "\n".join(out["logs"])
        self.assertIn("complete: 5 PASS", joined,
                      f"valid ok:true body must show the PASS summary: {joined!r}")
        self.assertFalse(any(is_err for _, is_err in out["toasts"]),
                         f"valid ok:true body must not toast an error: {out['toasts']!r}")

    def test_lua_ok_true_shows_pass_badge(self):
        # Positive control for the Lua guard: a valid ok:true body must
        # still write the PASS badge and success toast.
        out = self._lua_result({
            "ok": True, "spawned_first_update": 5, "expected_count": 5,
            "script_rel": "x.lua", "warnings": [],
        })
        self.assertIn("PASS: 5/5", out["badge"],
                      f"valid ok:true body must write the PASS badge: {out['badge']!r}")
        self.assertFalse(any(is_err for _, is_err in out["toasts"]),
                         f"valid ok:true body must not toast an error: {out['toasts']!r}")
        self.assertTrue(out["resOk"], "valid ok:true body must report success")


if __name__ == "__main__":
    unittest.main()