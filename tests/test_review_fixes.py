from v010_sources import read_v010_alpha_js
"""Regression tests for the CODE_REVIEW findings (C-1/M-5..M-9).

All filesystem state lives in temporary directories; repository globals
are patched per test where needed.
"""
import base64
import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "cli"))

import parser_caps
import path_security
import project_scope
import quest_item_cloner_service as cloner  # noqa: F401  (facade re-export)
import quest_item_store as store  # noqa: E402  (owner of the patched constants)
import xray_typechecker_service as xray


class GamedataTargetAndScanTests(unittest.TestCase):
    def test_validate_gamedata_target_allows_only_project_or_export_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "studio"
            root.mkdir()
            allowed = [
                root / "gamedata",
                root / "exports" / "gamedata",
                root / "exports" / "my_mod" / "gamedata",
                root / "projects" / "alpha" / "gamedata",
            ]
            for target in allowed:
                self.assertEqual(
                    path_security.validate_gamedata_target(
                        target, root=root, project="alpha"),
                    target.resolve(), target)

    def test_validate_gamedata_target_rejects_user_tmp_and_other_shapes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "studio"
            root.mkdir()
            project = "alpha"
            bad = [
                Path("/etc/evil"),
                Path.home() / "Games" / "gamedata",
                Path(td) / "outside" / "gamedata",
                root / "tools" / "gamedata",
                root / "projects" / "alpha" / "other",
                root / "projects" / "beta" / "gamedata",
                root / "projects" / "alpha" / "gamedata" / "nested",
            ]
            for target in bad:
                with self.assertRaises(
                        path_security.WriteTargetError, msg=str(target)):
                    path_security.validate_gamedata_target(
                        target, root=root, project=project)

            # Exports/<name>/gamedata is not constrained to active project.
            self.assertEqual(
                path_security.validate_gamedata_target(
                    root / "exports" / "beta" / "gamedata",
                    root=root, project="alpha"),
                (root / "exports" / "beta" / "gamedata").resolve())

    def test_validate_write_target_strict_mode_rejects_user_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            allowed = Path(td) / "explicit"
            self.assertEqual(
                path_security.validate_write_target(
                    allowed, allowed_roots=[td], allow_user_dirs=False),
                allowed.resolve())
            for target in (Path("/tmp/outside-target"),
                           Path.home() / "outside-target"):
                with self.assertRaises(path_security.WriteTargetError,
                                       msg=str(target)):
                    path_security.validate_write_target(
                        target, allowed_roots=[td], allow_user_dirs=False)

    def test_scan_tree_capped_file_and_depth_limits(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.txt").write_text("a", encoding="utf-8")
            (root / "b.txt").write_text("b", encoding="utf-8")
            files, truncated, reason = parser_caps.scan_tree_capped(
                root, max_files=1)
            self.assertTrue(truncated)
            self.assertIn("file limit", reason)
            self.assertEqual(len(files), 1)

            deep = root / "d1" / "d2" / "d3"
            deep.mkdir(parents=True)
            (deep / "deep.txt").write_text("x", encoding="utf-8")
            files, truncated, reason = parser_caps.scan_tree_capped(
                root, max_files=100, max_depth=2)
            self.assertTrue(truncated)
            self.assertIn("depth limit", reason)

    def test_typechecker_rejects_arbitrary_dir_and_reports_scan_cap(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            gd = root / "projects" / "alpha" / "gamedata"
            gd.mkdir(parents=True)
            (gd / "configs").mkdir()
            (gd / "configs" / "x.ltx").write_text("[x]\n", encoding="utf-8")
            with mock.patch.object(xray, "ROOT_DIR", root), \
                    mock.patch.object(project_scope, "active_project_id",
                                      return_value="alpha"):
                res = xray.run_xray_mod_typechecker(Path(td) / "other")
                self.assertFalse(res["ok"])
                self.assertEqual(res["code"], "WRITE_TARGET_REJECTED")

                with mock.patch.object(
                        xray, "scan_tree_capped",
                        return_value=([gd / "configs" / "x.ltx"], True,
                                      "file limit reached")):
                    res = xray.run_xray_mod_typechecker(gd)
                self.assertFalse(res["ok"])
                self.assertEqual(res["code"], "GAMEDATA_SCAN_LIMIT_EXCEEDED")
                self.assertIn("scan limit", res["error"].lower())


class QuestItemCloneValidationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.index = self.root / "index"
        self.index.mkdir(parents=True)
        self.store = self.index / "custom_quest_items.json"
        for target, value in (
            ("CUSTOM_QUEST_ITEMS_PATH", self.store),
            ("MIRROR_QUEST_ITEMS_PATH", self.store),
            ("TOOLS_RE_INDEX_DIR", self.index),
            ("MAIN_RE_INDEX_DIR", self.index),
            ("INDEX_DIR", self.index),
        ):
            p = mock.patch.object(store, target, value)
            p.start()
            self.addCleanup(p.stop)

    def test_invalid_payload_types_return_structured_input_error(self):
        cases = [
            {"section_id": 123},
            {"section_id": "abc", "weight": "nan"},
            {"section_id": "abc", "weight": -1},
            {"section_id": "abc", "cost": -1},
            {"section_id": "abc", "inv_grid_width": 0},
            {"section_id": "abc", "quest_item": "yes"},
            {"section_id": "abc", "name_en": ["bad"]},
            {"section_id": "abc", "template_id": 7},
            {"section_id": "abc", "cost": 1.5},
            {"section_id": "abc", "inv_grid_x": True},
        ]
        for payload in cases:
            with mock.patch.object(
                    project_scope, "active_project_id", return_value="alpha"):
                res = cloner.clone_quest_item_to_ltx(payload)
            self.assertFalse(res["ok"], payload)
            self.assertEqual(res["code"], "INVALID_INPUT", payload)
            self.assertTrue(res.get("field"), payload)
            self.assertIn("error", res)
        self.assertFalse(self.store.exists())

    def test_same_section_id_is_kept_per_project(self):
        for project in ("alpha", "beta"):
            with mock.patch.object(
                    project_scope, "active_project_id",
                    return_value=project):
                res = cloner.clone_quest_item_to_ltx(
                    {"section_id": "shared_item", "template_id": "safe_container"})
            self.assertTrue(res["ok"], res)
        data = json.loads(self.store.read_text(encoding="utf-8"))
        entries = [it for it in data["items"]
                   if it.get("section_id") == "shared_item"]
        self.assertEqual(
            sorted(it[project_scope.PROJECT_TAG] for it in entries),
            ["alpha", "beta"])

    def test_pda_quest_alias_still_maps_to_safe_container(self):
        with mock.patch.object(project_scope, "active_project_id",
                               return_value="alpha"):
            res = cloner.clone_quest_item_to_ltx(
                {"section_id": "pda_item", "template_id": "pda_quest"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["template_id"], "safe_container")

    def test_bundle_filters_to_its_project_and_rejects_non_studio_targets(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "projects" / "beta" / "gamedata").mkdir(parents=True)
            items = [
                {"section_id": "item_a", project_scope.PROJECT_TAG: "alpha",
                 "ltx_block": "[item_a]:tch_quest",
                 "dltx_block": "@[item_a]:tch_quest",
                 "mesh_rel_posix": ""},
                {"section_id": "item_b", project_scope.PROJECT_TAG: "beta",
                 "ltx_block": "[item_b]:tch_quest",
                 "dltx_block": "@[item_b]:tch_quest",
                 "mesh_rel_posix": ""},
                "not-a-dict",
            ]
            with mock.patch.object(store, "ROOT", root):
                res = cloner.bundle_quest_items_into_gamedata(
                    root / "projects" / "beta" / "gamedata",
                    items=items, project_id="beta")
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["item_count"], 1)
            ltx = Path(res["ltx_path"]).read_text(encoding="cp1251")
            self.assertIn("[item_b]", ltx)
            self.assertNotIn("[item_a]", ltx)
            with mock.patch.object(store, "ROOT", root):
                bad = cloner.bundle_quest_items_into_gamedata(
                    "/etc/evil", items=[], project_id="beta")
            self.assertEqual(bad["code"], "WRITE_TARGET_REJECTED")


class NativeIpcBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = importlib.import_module("native_desktop_app")

    def test_ipc_post_decodes_utf8_body_and_keeps_query(self):
        body = json.dumps({"text": "Grüße"}, ensure_ascii=False).encode("utf-8")
        b64 = base64.b64encode(body).decode("ascii")
        uri = ("anomaly://studio/api/test?foo=1&__ipc_method=POST"
               f"&__ipc_body_b64={urllib.parse.quote(b64, safe='')}")
        method, raw_path, decoded, err = self.native._extract_ipc_request(uri)
        self.assertIsNone(err)
        self.assertEqual(method, "POST")
        self.assertEqual(raw_path, "/api/test?foo=1")
        self.assertEqual(decoded, body)

    def test_ipc_invalid_base64_and_disallowed_method_are_explicit(self):
        _, _, body, err = self.native._extract_ipc_request(
            "anomaly://studio/api/x?__ipc_method=POST&__ipc_body_b64=%%%notb64")
        self.assertEqual(body, b"")
        self.assertEqual(err[0], 400)
        payload = json.loads(err[2].decode("utf-8"))
        self.assertEqual(payload["code"], "NATIVE_IPC_BODY_INVALID")

        _, _, _, err = self.native._extract_ipc_request(
            "anomaly://studio/api/x?__ipc_method=PUT")
        self.assertEqual(err[0], 405)
        self.assertEqual(json.loads(err[2].decode("utf-8"))["code"],
                         "METHOD_NOT_ALLOWED")

    def test_ipc_oversized_body_returns_413(self):
        body = b"x" * 32
        b64 = base64.b64encode(body).decode("ascii")
        uri = ("anomaly://studio/api/x?__ipc_method=POST"
               f"&__ipc_body_b64={urllib.parse.quote(b64, safe='')}")
        with mock.patch.object(self.native, "MAX_NATIVE_IPC_BODY_BYTES", 16):
            _, _, _, err = self.native._extract_ipc_request(uri)
        self.assertEqual(err[0], 413)
        self.assertEqual(json.loads(err[2].decode("utf-8"))["code"],
                         "NATIVE_IPC_BODY_TOO_LARGE")

    def test_bridge_js_avoids_unescape_and_preserves_signal_options(self):
        js = self.native.NATIVE_IPC_BRIDGE_JS
        self.assertNotIn("unescape(", js)
        self.assertIn("TextEncoder", js)
        self.assertIn("AbortController", js)
        self.assertIn("headers", js)
        self.assertIn("MAX_NATIVE_IPC_BODY_BYTES", js)
        self.assertIn("NATIVE_IPC_BODY_TOO_LARGE", js)

    def test_bridge_js_runs_in_node_when_available(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        js = self.native.NATIVE_IPC_BRIDGE_JS
        script = js.split("<script>", 1)[1].split("</script>", 1)[0]
        harness = r"""
const calls = [];
const window = {
  fetch: async function(url, init) {
    calls.push({ url: String(url), init: init || {} });
    return new Response("{}", { status: 200 });
  },
};
globalThis.window = window;
globalThis.Response = Response;
eval(%s);
(async () => {
  await window.fetch("/api/echo?x=1", {
    method: "POST",
    body: JSON.stringify({ text: "Grüße" }),
    headers: { "X-Test": "yes" },
  });
  const url = new URL(calls[0].url);
  if (url.searchParams.get("x") !== "1") throw new Error("query lost");
  if (calls[0].init.method !== "GET") throw new Error("POST was not bridged");
  if (calls[0].init.headers["X-Test"] !== "yes") throw new Error("headers lost");
  const b64 = url.searchParams.get("__ipc_body_b64");
  const decoded = JSON.parse(Buffer.from(b64, "base64").toString("utf8"));
  if (decoded.text !== "Grüße") throw new Error("utf8 body mismatch");

  const ctrl = new AbortController();
  ctrl.abort();
  let aborted = false;
  try {
    await window.fetch("/api/echo", { method: "POST", body: "{}", signal: ctrl.signal });
  } catch (err) {
    aborted = err && err.name === "AbortError";
  }
  if (!aborted) throw new Error("AbortSignal not preserved");
})().catch((err) => { console.error(err); process.exit(1); });
""" % json.dumps(script)
        proc = subprocess.run([node, "-e", harness],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)


class LauncherAndReleaseToolingTests(unittest.TestCase):
    def test_linux_launcher_uses_eintr_only_wait_and_detached_opener(self):
        text = (ROOT / "tools" / "native_launcher_linux64.c").read_text(
            encoding="utf-8")
        self.assertIn("errno == EINTR", text)
        self.assertIn("wait_for_pid", text)
        self.assertIn("spawn_browser_opener", text)
        self.assertIn("wait_for_pid(opener", text)
        self.assertNotIn("system(", text)

    @unittest.skipUnless(sys.platform.startswith("linux"),
                         "compiles the Linux C launcher (sys/wait.h)")
    def test_linux_launcher_compiles_and_reports_missing_python(self):
        gcc = shutil.which("gcc")
        if not gcc:
            self.skipTest("gcc not installed")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "backend").mkdir()
            out_bin = root / "AnomalyStudio"
            proc = subprocess.run(
                [gcc, "-O2", "-Wall", "-Wextra", "-Werror",
                 str(ROOT / "tools" / "native_launcher_linux64.c"),
                 "-o", str(out_bin)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            env = {"PATH": "", "ANOMALY_STUDIO_PORT": "1"}
            run = subprocess.run([str(out_bin), "--web"], env=env,
                                 capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 1)
            self.assertIn("python3", run.stderr)
            self.assertIn("PATH", run.stderr)

    def test_release_policy_is_shared_and_includes_missing_handle(self):
        build_releases = importlib.import_module("build_releases")
        release_gate = importlib.import_module("release_gate_check")
        self.assertIs(build_releases.FORBIDDEN_SUBSTRINGS,
                      release_gate.FORBIDDEN_SUBSTRINGS)
        self.assertEqual(len(build_releases.FORBIDDEN_SUBSTRINGS), 8)
        missing = bytes.fromhex("73696c656e636533393934").decode("utf-8")
        self.assertIn(missing, build_releases.FORBIDDEN_SUBSTRINGS)

    def test_static_gate_works_without_git_and_fails_on_forbidden_handle(self):
        release_gate = importlib.import_module("release_gate_check")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "docs").mkdir()
            for name in ("README.md", "CHANGELOG.md", "CREDITS.md"):
                (root / name).write_text("# Test\nEternalPain\n",
                                         encoding="utf-8")
            for name in ("PLAYTEST.md", "RELEASE_CHECKLIST.md",
                         "promzone-base.md"):
                (root / "docs" / name).write_text("# Doc\n", encoding="utf-8")
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(release_gate.run_static_gate(root), 0)
            bad = bytes.fromhex("73696c656e636533393934").decode("utf-8")
            (root / "app.py").write_text(f"# {bad}\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(release_gate.run_static_gate(root), 1)

    def test_populate_common_tree_falls_back_without_git(self):
        build_releases = importlib.import_module("build_releases")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "src"
            (root / "frontend" / "modules").mkdir(parents=True)
            (root / "config").mkdir()
            (root / "index" / "spawns_parsed").mkdir(parents=True)
            (root / "frontend" / "modules" / "index_app.js").write_text("html",
                                                          encoding="utf-8")
            (root / "config" / "studio_settings.local.json").write_text(
                '{"anomaly_path": "/secret"}', encoding="utf-8")
            (root / "index" / "spawns_parsed" / "x.json").write_text(
                "[]", encoding="utf-8")
            stage = Path(td) / "stage"
            build_releases.populate_common_tree(stage, root=root)
            self.assertTrue((stage / "frontend" / "modules" / "index_app.js").is_file())
            self.assertFalse(
                (stage / "config" / "studio_settings.local.json").exists())
            self.assertFalse((stage / "index" / "spawns_parsed").exists())

    def test_release_gate_qa_has_no_asserts_or_hardcoded_environment(self):
        text = (ROOT / "cli" / "release_gate_check.py").read_text(
            encoding="utf-8")
        self.assertNotRegex(text, r"(?m)^\s*assert\s")
        self.assertIn("def _require(", text)
        self.assertIn("QAError", text)
        self.assertNotIn("/run/user/1000", text)
        self.assertNotIn("/tmp/qa_headless_verified.png", text)
        self.assertNotIn("/usr/bin/firefox", text)
        self.assertIn("shutil.which", text)
        self.assertIn("TemporaryDirectory", text)


class LowSeverityCleanupTests(unittest.TestCase):
    def _call(self, method, path, body=None):
        import server
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        status, _ctype, payload = server.dispatch_inprocess_request(
            method, path, raw)
        try:
            data = json.loads(payload.decode("utf-8"))
        except Exception:
            data = {}
        return status, data

    def test_pack_db_timeout_returns_504_instead_of_500(self):
        import export_service
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "unpacked" / "configs"
            src.mkdir(parents=True)
            with mock.patch.multiple(
                    __import__("server"), ROOT=root,
                    UNPACKED_DIR=root / "unpacked"), \
                    mock.patch.object(
                        export_service, "run_preflight_check",
                        return_value={"ok": True, "checks": [], "summary": {},
                                      "errors": [], "warnings": []}), \
                    mock.patch(
                        "routes.export_preflight.subprocess.run",
                        side_effect=subprocess.TimeoutExpired("pack", 120)):
                status, data = self._call(
                    "POST", "/api/pack_db",
                    {"source_folder": "configs", "output_name": "x.db0"})
            self.assertEqual(status, 504)
            self.assertFalse(data.get("ok"))
            self.assertEqual(data.get("code"), "PACK_TIMEOUT")

    def test_save_ltx_reports_cache_sync_failure_honestly(self):
        import export_bundle
        import server
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            unpacked = root / "unpacked"
            (unpacked / "configs").mkdir(parents=True)
            with mock.patch.multiple(
                    server, ROOT=root, UNPACKED_DIR=unpacked), \
                    mock.patch.object(
                        server.project_scope, "active_project_id",
                        return_value="alpha"), \
                    mock.patch.object(
                        server, "atomic_write_bytes",
                        side_effect=OSError("cache disk full")):
                status, data = self._call(
                    "POST", "/api/save_ltx",
                    {"path": "demo.ltx", "content": "[x]\n"})
            self.assertEqual(status, 200)
            self.assertTrue(data.get("ok"))
            self.assertTrue(data.get("stored_in_project"))
            self.assertFalse(data.get("cache_synced"))
            self.assertIn("cache disk full", data.get("cache_error", ""))
            self.assertIn("warning", data)
            saved = export_bundle.load_ltx_override(root, "alpha", "demo.ltx")
            self.assertEqual(saved, b"[x]\n")
            self.assertFalse((unpacked / "configs" / "demo.ltx").exists())

    def test_ogf_upload_has_size_guard_and_chunked_conversion(self):
        placement = (ROOT / "frontend" / "modules" / "placement_bar.js").read_text(
            encoding="utf-8")
        self.assertIn("MAX_OGF_UPLOAD_BYTES", placement)
        text = placement
        self.assertIn("f.size > MAX_OGF_UPLOAD_BYTES", text)
        self.assertIn("bytes.subarray(i, i + chunkSize)", text)
        self.assertNotIn("binary += String.fromCharCode(bytes[i])", text)

    def test_ltx_undo_button_uses_class_not_duplicate_id(self):
        text = (ROOT / "frontend" / "modules" / "ltx_editor_tab.js").read_text(
            encoding="utf-8")
        self.assertNotIn("ltxOverrideUndoBtn", text)
        self.assertIn("ltx-override-undo-btn", text)
        self.assertEqual(text.count('querySelector(\'.ltx-override-undo-btn\')'),
                         2)

    def test_texture_pipeline_uses_logger_not_print(self):
        text = (ROOT / "backend" / "texture_pipeline.py").read_text(
            encoding="utf-8")
        self.assertNotRegex(text, r"(?m)^\s*print\(")


if __name__ == "__main__":
    unittest.main()
