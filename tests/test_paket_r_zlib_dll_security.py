"""Paket R: zlib decision, DLL build preparation, security audit.

Security-audit findings fixed here (new APIs: graph persistence,
config index, groups, export):

* ``save_graph_payload`` bypassed the 512-graph cap the autosave
  payload enforces -- unbounded distinct graph_ids could grow the
  autosave state (rewritten on every save) without limit.
* Graph node/edge fields are preserved verbatim, so deeply nested
  containers blew the recursion limit in json.dumps/deepcopy
  (500 instead of a clean 400).
* Config-index ids/section names had no length cap: one crafted
  config line became a multi-MB index id.
* Export ``mod_name`` (db0 + zip paths) was unbounded and became
  a >255-byte file name (uncaught OSError, 500).

Auth/traversal/injection surface of the same APIs was audited and
found already covered (token + host allowlist + origin + JSON
content-type on every /api route, safe_join/sanitize_component on
export paths, Lua/XML/LTX escaping); those behaviours stay pinned
by test_api_security / test_export_security / test_path_security.

The zlib payload decision (measured, discarded) and the
fast_cform DLL build preparation live in the later sections of
this file.
"""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import config_index_service  # noqa: E402
import graph_persistence  # noqa: E402
import quest_logic_service  # noqa: E402
import v010_core_service as v010  # noqa: E402

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


def minimal_graph(graph_id="custom"):
    return {
        "kind": "quest", "graph_id": graph_id,
        "nodes": [{"id": "a", "x": 0, "y": 0}],
        "edges": [],
    }


class GraphCapAndDepthTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = pathlib.Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        patch_shared_autosave_globals(patch, root)

    def test_save_graph_enforces_shared_graph_cap(self):
        cap = graph_persistence.MAX_GRAPHS_PER_PROJECT
        v010.CURRENT_STATE["graphs"] = {
            f"quest:g{i}": minimal_graph(f"g{i}") for i in range(cap)}
        res = v010.save_graph_payload(minimal_graph("one_too_many"))
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "GRAPH_LIMIT")
        self.assertEqual(res["http_status"], 400)
        self.assertNotIn("quest:one_too_many",
                         v010.CURRENT_STATE["graphs"])
        # Updating an existing graph at the cap stays allowed.
        res = v010.save_graph_payload(minimal_graph("g0"))
        self.assertTrue(res["ok"], res)

    def test_deeply_nested_graph_rejected_not_recursion_error(self):
        nested = current = {}
        for _ in range(graph_persistence.MAX_GRAPH_DEPTH + 50):
            current["x"] = {}
            current = current["x"]
        entry = minimal_graph()
        entry["nodes"][0]["payload"] = nested
        problems = graph_persistence.validate_graph_entry(entry)
        self.assertTrue(any("nesting exceeds depth" in p
                            for p in problems), problems)
        # And through the API: clean 400, nothing stored.
        payload = minimal_graph()
        payload["nodes"][0]["payload"] = nested
        res = v010.save_graph_payload(payload)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_GRAPH")
        self.assertEqual(v010.CURRENT_STATE["graphs"], {})

    def test_normal_graph_still_valid(self):
        entry = minimal_graph()
        entry["nodes"][0]["compiled_into"] = [
            {"node_id": "a", "field": "cond_0", "token": "{+x}"}]
        self.assertEqual(
            graph_persistence.validate_graph_entry(entry), [])


class ConfigIndexIdCapTest(unittest.TestCase):
    def test_oversize_section_and_ids_skipped_with_reason(self):
        long_name = "a" * (config_index_service.MAX_ID_CHARS + 100)
        index = config_index_service.build_index_from_texts({
            "system.ltx": f"[{long_name}]\nkey = 1\n[ok_section]\n",
            "game.ltx": "[game]\n",
            "gameplay/dialogs.xml":
                f'<dialog id="{long_name}"></dialog>'
                '<dialog id="ok_dialog"></dialog>',
        })
        self.assertIn("ok_section", index["known_refs"]["section"])
        self.assertNotIn(long_name, index["known_refs"]["section"])
        self.assertIn("ok_dialog", index["known_refs"]["dialog"])
        self.assertNotIn(long_name, index["known_refs"]["dialog"])
        self.assertTrue(any("section name over" in r
                            for r in index["cap_reasons"]),
                        index["cap_reasons"])
        # Completeness degrades honestly, never silently complete.
        self.assertNotIn("section", index["refs_complete_kinds"])


class ExportFieldCapTest(unittest.TestCase):
    def test_db0_export_rejects_oversize_mod_name(self):
        res = v010.export_project_to_db0(
            {"mod_name": "x" * 300, "project": "default"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_MOD_NAME")
        self.assertEqual(res["http_status"], 400)

    def test_zip_export_rejects_oversize_fields(self):
        for field in ("mod_name", "author", "description"):
            res = quest_logic_service.build_moddb_addon_zip(
                {field: "x" * 5000})
            self.assertFalse(res["ok"], field)
            self.assertEqual(res["code"], "INVALID_EXPORT_FIELD")
            self.assertIn(field, res["error"])


class DllBuildPrepTest(unittest.TestCase):
    """tools/build_fast_cform.py: export list, PE/ELF verification,
    command construction.  No Windows toolchain exists on this
    machine, so the DLL itself is not rebuilt here -- the script
    must say so honestly instead of faking a build."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tools"))
        import build_fast_cform
        cls.build = build_fast_cform

    def test_expected_exports_match_c_source(self):
        import re
        source = (ROOT / "backend" / "fast_cform.c").read_text(encoding="utf-8")
        defined = set(re.findall(
            r"^uint32_t\s+(\w+)\s*\(", source, re.MULTILINE))
        self.assertEqual(set(self.build.EXPECTED_EXPORTS), defined)
        # And every export is bound by the backend via ctypes.  The ctypes
        # bindings moved to cform_native.py in the R1 facade split (the
        # cform_service path keeps the import surface), so check the
        # backend module pair rather than one file.
        backend_source = "".join(
            (ROOT / "backend" / name).read_text(encoding="utf-8")
            for name in ("cform_service.py", "cform_native.py"))
        for name in self.build.EXPECTED_EXPORTS:
            self.assertIn(name, backend_source)

    def test_checked_in_dll_fails_verify_honestly(self):
        result = self.build.verify_library(
            ROOT / "backend" / "fast_cform.dll")
        self.assertEqual(result["format"], "pe")
        self.assertEqual(result["machine"],
                         self.build.PE_MACHINE_AMD64)
        if result["ok"]:
            self.skipTest(
                "checked-in fast_cform.dll already passes export verify "
                "(rebuilt on Windows CI or committed from a fresh build)")
        self.assertFalse(result["ok"])
        self.assertEqual(
            sorted(result["missing"]),
            sorted(n for n in self.build.EXPECTED_EXPORTS
                   if n.startswith("pack_")))

    def test_checked_in_so_passes_verify(self):
        result = self.build.verify_library(
            ROOT / "backend" / "libfast_cform.so")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["missing"], [])

    def test_verify_rejects_garbage(self):
        with tempfile.TemporaryDirectory() as td:
            bad = pathlib.Path(td) / "bad.dll"
            bad.write_bytes(b"not a library at all")
            with self.assertRaises(ValueError):
                self.build.verify_library(bad)
            truncated = pathlib.Path(td) / "trunc.dll"
            truncated.write_bytes(
                (ROOT / "backend" / "fast_cform.dll")
                .read_bytes()[:512])
            with self.assertRaises(ValueError):
                self.build.verify_library(truncated)

    def test_def_file_pins_exactly_the_exports(self):
        text = self.build.def_file_text()
        for name in self.build.EXPECTED_EXPORTS:
            self.assertIn(f"    {name}\n", text)

    def test_build_commands(self):
        src = pathlib.Path("fast_cform.c")
        out = pathlib.Path("fast_cform.dll")
        deff = pathlib.Path("fast_cform.def")
        mingw = self.build.build_command(
            "x86_64-w64-mingw32-gcc", "windows", src, out, deff)
        self.assertIn("-shared", mingw)
        self.assertIn("-static-libgcc", mingw)
        self.assertIn("fast_cform.def", mingw)
        msvc = self.build.build_command("cl", "windows", src, out, deff)
        self.assertIn("/LD", msvc)
        self.assertTrue(any(a.startswith("/DEF:") for a in msvc))
        linux = self.build.build_command(
            "gcc", "linux", src, pathlib.Path("libfast_cform.so"),
            deff)
        self.assertIn("-fPIC", linux)
        self.assertIn("-shared", linux)

    def test_missing_windows_toolchain_is_honest(self):
        # Whatever this machine has: a missing compiler must exit
        # 2 and build nothing; a present one only dry-runs here.
        compiler = self.build.find_compiler(
            "windows", "definitely-not-a-compiler-xyz")
        self.assertIsNone(compiler)
        rc = self.build.main(
            ["--target", "windows",
             "--compiler", "definitely-not-a-compiler-xyz"])
        self.assertEqual(rc, 2)

    def test_release_checklist_documents_build(self):
        checklist = (ROOT / "docs" / "RELEASE_CHECKLIST.md").read_text(encoding="utf-8")
        self.assertIn("tools/build_fast_cform.py", checklist)
        self.assertIn("--verify", checklist)


class ExportHttpStatusTest(unittest.TestCase):
    def test_zip_export_failure_is_not_http_200(self):
        # Route-level pin (found in Paket R browser QA: the zip
        # export answered 200 with ok:false).
        quest_routes = (
            ROOT / "backend" / "routes" / "quest_dialog.py").read_text(
            encoding="utf-8")
        block = quest_routes.split(
            'if path == "/api/quests/export_mod":')[1][:650]
        self.assertIn("run_preflight_check", block)
        self.assertIn("http_status", block)
        self.assertIn("200 if res.get", block)
        frontend = (ROOT / "frontend" / "modules" / "mod_archive_panel.js").read_text(encoding="utf-8")
        self.assertIn("Mod archive export failed", frontend)


class ZlibDecisionTest(unittest.TestCase):
    """Paket R measured zlib payload compression and discarded it:
    Promzone GEO5+CFR4 128.8 -> 59.2 MB (zlib1), but browser
    fetch+decode on loopback got slower, not faster (identity
    219 ms vs HTTP gzip 494 ms vs manual DecompressionStream
    612 ms, median of 5, both payloads parallel; server compress
    +2.1 s cold).  The studio only serves 127.0.0.1 / zero-socket,
    so there is no network leg for compression to win back.
    No GEO6/CFR5, no async decoder -- these tests pin that
    decision so a future change has to update the AUDIT numbers
    instead of silently flipping the format."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tools"))
        import bench_payload_compression
        cls.bench = bench_payload_compression

    def test_measure_payload_roundtrip_and_ratio(self):
        data = (b"GEO5" + bytes(range(256)) * 64) * 16
        measured = self.bench.measure_payload(data, levels=(1, 6))
        self.assertEqual(measured["raw_bytes"], len(data))
        for level in (1, 6):
            row = measured["levels"][level]
            self.assertLess(row["bytes"], len(data))
            self.assertGreater(row["ratio"], 0)
            self.assertLess(row["ratio"], 1)

    def test_loopback_verdict_honest_both_ways(self):
        slower = self.bench.loopback_verdict(219, 494)
        self.assertIn("NOT faster", slower)
        faster = self.bench.loopback_verdict(494, 219)
        self.assertIn("worth building", faster)

    def test_no_zlib_payload_format_shipped(self):
        decoder = (ROOT / "frontend" / "payload_decode.js").read_text(encoding="utf-8")
        self.assertNotIn("DecompressionStream", decoder)
        server = (ROOT / "backend" / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("Content-Encoding", server)
        # Current generations stay GEO5/CFR4 (legacy GEO2/CFRM
        # fallbacks for the old DLL remain decodable).
        self.assertIn("GEO5", decoder)
        self.assertIn("CFR4", decoder)

    def test_server_is_loopback_only(self):
        # The premise of the zlib decision: no network transport.
        server = (ROOT / "backend" / "server.py").read_text(encoding="utf-8")
        self.assertIn('ThreadingHTTPServer(("127.0.0.1", port)',
                      server)


if __name__ == "__main__":
    unittest.main()
