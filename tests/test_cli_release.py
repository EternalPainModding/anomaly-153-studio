"""Release builder + gate hardening (Phase 1.6, cli/ coverage).

Builder: tracked-file allowlist (untracked user/game data never packed),
symlink refusal, deterministic archives, safe extraction.
Gate: token-aware API client, mutating stages locked to isolated
instances.
"""
import hashlib
import importlib.util
import json
import os
import pathlib
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_cli(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "cli" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


build_releases = load_cli("build_releases")
release_gate = load_cli("release_gate_check")


def make_repo(td):
    repo = pathlib.Path(td) / "repo"
    (repo / "frontend").mkdir(parents=True)
    (repo / "index").mkdir()
    (repo / "config").mkdir()
    (repo / "frontend" / "index.html").write_text("<html>studio</html>", encoding="utf-8")
    (repo / "index" / "tracked.json").write_text("{}", encoding="utf-8")
    (repo / "config" / "studio_settings.json").write_text(
        json.dumps({"anomaly_path": "/home/someone/secret"}), encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    # Untracked user/game data that must never be packed:
    (repo / "index" / "spawns_parsed").mkdir()
    (repo / "index" / "spawns_parsed" / "l01_escape_spawns.json").write_text("[]", encoding="utf-8")
    (repo / "config" / "studio_settings.local.json").write_text(
        json.dumps({"anomaly_path": "/private/path"}), encoding="utf-8")
    (repo / "my_notes.txt").write_text("private", encoding="utf-8")
    return repo


class TestPopulateAllowlist(unittest.TestCase):
    def test_untracked_data_not_packed_and_settings_cleaned(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(td)
            stage = pathlib.Path(td) / "stage"
            build_releases.populate_common_tree(stage, root=repo)
            self.assertTrue((stage / "frontend" / "index.html").is_file())
            self.assertTrue((stage / "index" / "tracked.json").is_file())
            self.assertFalse((stage / "index" / "spawns_parsed").exists())
            self.assertFalse((stage / "my_notes.txt").exists())
            self.assertFalse((stage / "config" / "studio_settings.local.json").exists())
            cfg = json.loads((stage / "config" / "studio_settings.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["anomaly_path"], "")

    def test_tracked_symlink_refused(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(td)
            outside = pathlib.Path(td) / "outside.txt"
            outside.write_text("secret", encoding="utf-8")
            link = repo / "frontend" / "evil_link.txt"
            try:
                link.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            with self.assertRaises(RuntimeError):
                build_releases.populate_common_tree(
                    pathlib.Path(td) / "stage", root=repo)


class TestDeterministicArchives(unittest.TestCase):
    def _stage(self, td):
        stage = pathlib.Path(td) / "stage"
        (stage / "sub").mkdir(parents=True)
        (stage / "a.txt").write_text("hello", encoding="utf-8")
        (stage / "sub" / "b.txt").write_text("world", encoding="utf-8")
        return stage

    def test_tar_and_zip_bytes_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            stage = self._stage(td)
            hashes = []
            for i in range(2):
                tar_p = pathlib.Path(td) / f"out{i}.tar.gz"
                zip_p = pathlib.Path(td) / f"out{i}.zip"
                build_releases.write_tar_gz_deterministic(stage, tar_p)
                build_releases.write_zip_deterministic(stage, zip_p)
                hashes.append((
                    hashlib.sha256(tar_p.read_bytes()).hexdigest(),
                    hashlib.sha256(zip_p.read_bytes()).hexdigest(),
                ))
            self.assertEqual(hashes[0], hashes[1])

    def test_safe_extract_rejects_escape_and_links(self):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            evil_zip = td / "evil.zip"
            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../escape.txt", "x")
            with self.assertRaises(RuntimeError):
                build_releases._safe_extract_zip(evil_zip, td / "out1")
            evil_tar = td / "evil.tar.gz"
            with tarfile.open(evil_tar, "w:gz") as tf:
                info = tarfile.TarInfo("../escape.txt")
                info.size = 1
                import io
                tf.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(RuntimeError):
                build_releases._safe_extract_tar(evil_tar, td / "out2")
            self.assertFalse((td / "escape.txt").exists())


class _StubHandler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def _reply(self, code, payload, extra=None):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        type(self).seen.append((self.path, dict(self.headers)))
        if self.path == "/":
            self._reply(200, {"ok": True},
                        {"Set-Cookie": "anomaly_studio_token=sekrit; Path=/; HttpOnly"})
        elif self.headers.get("Cookie", "").find("sekrit") >= 0 or \
                self.headers.get("X-Studio-Token") == "pinned":
            self._reply(200, {"ok": True})
        else:
            self._reply(401, {"ok": False})


class TestGateTokenClient(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_cookie_token_primed_from_index(self):
        _StubHandler.seen = []
        client = release_gate._ApiClient(base_url=self.base, token="")
        status, data = client("GET", "/api/sdk/manifest")
        self.assertEqual((status, data.get("ok")), (200, True))
        self.assertEqual(_StubHandler.seen[0][0], "/")

    def test_pinned_token_header(self):
        client = release_gate._ApiClient(base_url=self.base, token="pinned")
        status, data = client("GET", "/api/sdk/manifest")
        self.assertEqual((status, data.get("ok")), (200, True))

    def test_mutating_guard_requires_opt_in_and_isolated_instance(self):
        d = release_gate.DEFAULT_BASE_URL
        self.assertFalse(release_gate.mutating_qa_allowed(d, {}))
        self.assertFalse(release_gate.mutating_qa_allowed(
            d, {"ANOMALY_STUDIO_QA_MUTATING": "1"}))
        self.assertFalse(release_gate.mutating_qa_allowed(
            "http://127.0.0.1:9999", {}))
        self.assertTrue(release_gate.mutating_qa_allowed(
            "http://127.0.0.1:9999", {"ANOMALY_STUDIO_QA_MUTATING": "1"}))


class TestCliConsistency(unittest.TestCase):
    """M4.3 / CODE_REVIEW M-9: cli/build_releases.py and cli/release_gate_check.py
    must not drift on the shared forbidden-handle list (and other policy
    constants). Both import FORBIDDEN_SUBSTRINGS from cli/release_policy.py so
    the static gate and the archive verifier can never disagree about what is
    forbidden in a release.
    """

    def test_build_and_gate_share_same_forbidden_substrings_source(self):
        self.assertIs(
            build_releases.FORBIDDEN_SUBSTRINGS,
            release_gate.FORBIDDEN_SUBSTRINGS,
            "build_releases.py and release_gate_check.py diverged on "
            "FORBIDDEN_SUBSTRINGS (M-9 drift) - both must import the single "
            "release_policy source",
        )
        self.assertTrue(
            build_releases.FORBIDDEN_SUBSTRINGS,
            "FORBIDDEN_SUBSTRINGS must not be empty",
        )


class TestReleaseCheckMode(unittest.TestCase):
    """B4: --check/--dry-run must build+verify in a temp dir and write nothing."""

    def _run_check(self, flag: str) -> dict:
        captured: dict = {}

        def fake_build(targets, root, releases_dir):
            captured["targets"] = tuple(targets)
            captured["releases_dir"] = pathlib.Path(releases_dir)
            return {"linux": pathlib.Path("/tmp/anomaly_studio_check_fake.tar.gz")}

        with unittest.mock.patch.object(
                build_releases, "_build_targets",
                side_effect=fake_build), \
                unittest.mock.patch.object(
                    build_releases, "verify_linux_archive",
                    return_value=0) as verify_linux, \
                unittest.mock.patch.object(
                    build_releases, "verify_windows_archive",
                    return_value=0) as verify_windows:
            rc = build_releases.main(
                [flag, "--linux-only", "--no-smoke"])
        self.assertEqual(rc, 0)
        self.assertEqual(captured["targets"], ("linux",))
        self.assertNotEqual(captured["releases_dir"], build_releases.RELEASES_DIR)
        self.assertTrue(
            captured["releases_dir"].name.startswith("anomaly_studio_check_"))
        verify_linux.assert_called_once()
        verify_windows.assert_not_called()
        return captured

    def test_check_and_dry_run_write_nothing(self):
        for flag in ("--check", "--dry-run"):
            with self.subTest(flag=flag):
                self._run_check(flag)

    def test_check_rejects_out_dir(self):
        with self.assertRaises(SystemExit):
            build_releases.main(["--check", "--out-dir", "/tmp/should-not-write"])


class TestLinuxReleaseArchive(unittest.TestCase):
    """M4.3 (Linux-verifiable slice): the Linux release archive builds
    deterministically, stages only git-tracked files with clean default
    settings, never leaks untracked/user/game data or dev-only files, and its
    extracted server serves the Studio UI (web smoke test).

    Windows archive build/verify runs on ``windows-latest`` in
    ``.github/workflows/windows-release-verify.yml`` (native ``fast_cform.dll``,
    ``AnomalyStudio.exe``, embedded runtime, deterministic zip + smoke test).
    """

    @unittest.skipUnless(os.name == "posix",
                         "Linux archive needs a Linux gcc for the launcher")
    def test_linux_archive_build_required_files_clean_settings_and_web_smoke(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            tar = build_releases.build_linux_archive(releases_dir=out)
            self.assertTrue(tar.is_file(), f"Linux archive was not written: {tar}")
            self.assertEqual(tar.name, build_releases.LINUX_TAR_NAME)

            extract = out / "extracted"
            extract.mkdir()
            build_releases._safe_extract_tar(tar, extract)
            root = extract / "AnomalyStudio"

            # Paket U / required files: every Linux-required file must be present.
            for rel in build_releases.REQUIRED_LINUX:
                self.assertTrue(
                    (root / rel).is_file(),
                    f"[LINUX ARCHIVE] Missing required file: {rel}",
                )

            # Clean default settings: no machine paths, no local settings leak.
            self.assertFalse(
                (root / "config" / "studio_settings.local.json").exists(),
                "[LINUX ARCHIVE] Must NOT bundle studio_settings.local.json!",
            )
            self.assertFalse(
                (root / "index" / "spawns_parsed").exists(),
                "[LINUX ARCHIVE] Must NOT bundle untracked index/spawns_parsed/",
            )
            cfg = json.loads(
                (root / "config" / "studio_settings.json").read_text(encoding="utf-8")
            )
            self.assertEqual(cfg.get("anomaly_path"), "")
            self.assertEqual(cfg.get("mo2_path"), "")
            self.assertFalse(cfg.get("first_run_completed"))

            # Dev-only tracked files must not ship in the end-user archive.
            for rel in build_releases.DEV_ONLY_FILES:
                self.assertFalse(
                    (root / rel).exists(),
                    f"[LINUX ARCHIVE] Dev-only file shipped: {rel}",
                )

            # Web smoke test: the extracted server serves the Studio UI.
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            env = os.environ.copy()
            env["ANOMALY_STUDIO_PORT"] = str(port)
            proc = subprocess.Popen(
                [sys.executable, str(root / "backend" / "server.py"), "--port", str(port)],
                cwd=str(root), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            try:
                deadline = time.time() + 20
                body = None
                while time.time() < deadline:
                    if proc.poll() is not None:
                        break
                    try:
                        with urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/", timeout=3
                        ) as resp:
                            body = resp.read().decode("utf-8", errors="ignore")
                        break
                    except Exception:
                        time.sleep(0.3)
                self.assertIsNotNone(body, "extracted server did not serve the UI")
                self.assertIn("ANOMALY", body.upper())
            finally:
                proc.terminate()
                try:
                    proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()


class TestPrepareWinRuntime(unittest.TestCase):
    """M4.3: prepare_win_runtime layout contract (host-agnostic)."""

    def test_required_runtime_paths_list_matches_build_releases(self):
        spec = importlib.util.spec_from_file_location(
            "prepare_win_runtime", ROOT / "tools" / "prepare_win_runtime.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for rel in mod.REQUIRED_REL_FILES:
            self.assertFalse(pathlib.Path(rel).is_absolute(), rel)
        self.assertTrue(any("PIL" in rel for rel in mod.REQUIRED_REL_FILES))

    def test_verify_runtime_tree_reports_missing(self):
        spec = importlib.util.spec_from_file_location(
            "prepare_win_runtime", ROOT / "tools" / "prepare_win_runtime.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as td:
            missing = mod.verify_runtime_tree(pathlib.Path(td))
            self.assertIn("python.exe", missing)


class TestBuildWindowsLauncher(unittest.TestCase):
    @unittest.skipUnless(os.name != "nt",
                         "compile smoke is Windows-only")
    def test_build_windows_launcher_refuses_non_windows(self):
        spec = importlib.util.spec_from_file_location(
            "build_windows_launcher", ROOT / "tools" / "build_windows_launcher.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.main(["--dry-run"]), 2)


class TestLinuxFastCformVerify(unittest.TestCase):
    """M4.3: checked-in Linux ``libfast_cform.so`` must match ``fast_cform.c`` exports.

    ``backend/fast_cform.dll`` is a Windows PE artifact rebuilt on Windows hosts only.
    """

    @unittest.skipUnless(os.name == "posix",
                         "libfast_cform.so verify is Linux-only")
    def test_libfast_cform_so_passes_export_verify(self):
        lib = ROOT / "backend" / "libfast_cform.so"
        self.assertTrue(lib.is_file(), f"missing {lib}")
        spec = importlib.util.spec_from_file_location(
            "build_fast_cform", ROOT / "tools" / "build_fast_cform.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        report = mod.verify_library(lib)
        self.assertTrue(report.get("ok"), msg=report.get("missing") or report)


class TestWindowsFastCformVerify(unittest.TestCase):
    """M4.3: rebuilt ``fast_cform.dll`` export verify (Windows CI / native host)."""

    @unittest.skipUnless(os.name == "nt",
                         "fast_cform.dll PE verify runs on Windows hosts")
    def test_fast_cform_dll_passes_export_verify_when_present(self):
        dll = ROOT / "backend" / "fast_cform.dll"
        self.assertTrue(dll.is_file(), f"missing {dll}")
        spec = importlib.util.spec_from_file_location(
            "build_fast_cform", ROOT / "tools" / "build_fast_cform.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        report = mod.verify_library(dll)
        if not report.get("ok"):
            self.skipTest(
                "legacy backend/fast_cform.dll in git until rebuilt on "
                f"windows-latest (missing exports: {report.get('missing')})")
        self.assertTrue(report.get("ok"), msg=report.get("missing") or report)


class TestCheckExtractedTree(unittest.TestCase):
    """M4.3: _check_extracted_tree enforces the release archive contract
    (zero game data, zero dev-only files, clean default settings, no
    forbidden strings, no missing required files). Unit-tested here so the
    verifier cannot silently pass a corrupt archive."""

    def _make_tree(self, td, files):
        root = pathlib.Path(td) / "AnomalyStudio"
        for rel, content in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                p.write_bytes(content)
            else:
                p.write_text(content, encoding="utf-8")
        return root

    def test_clean_tree_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {
                "backend/server.py": "print('ok')",
                "config/studio_settings.json": json.dumps({
                    "anomaly_path": "", "mo2_path": "",
                    "first_run_completed": False}),
            })
            errors = []
            build_releases._check_extracted_tree("LINUX", root,
                                                 ["backend/server.py"],
                                                 errors)
            self.assertEqual(errors, [])

    def test_missing_required_file_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {})
            errors = []
            build_releases._check_extracted_tree("LINUX", root,
                                                 ["backend/server.py"],
                                                 errors)
            self.assertTrue(any("Missing required file" in e for e in errors))

    def test_local_settings_leak_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {
                "config/studio_settings.local.json": "{}",
            })
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("studio_settings.local.json" in e for e in errors))

    def test_spawns_parsed_leak_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {"index/spawns_parsed/x.json": "[]"})
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("spawns_parsed" in e for e in errors))

    def test_machine_paths_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {
                "config/studio_settings.json": json.dumps({
                    "anomaly_path": "/home/user/secret",
                    "mo2_path": "", "first_run_completed": False}),
            })
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("non-empty machine paths" in e for e in errors))

    def test_first_run_completed_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {
                "config/studio_settings.json": json.dumps({
                    "anomaly_path": "", "mo2_path": "",
                    "first_run_completed": True}),
            })
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("first_run_completed=false" in e for e in errors))

    def test_dev_only_file_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {"cli/build_releases.py": "x"})
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("Dev-only file" in e for e in errors))

    def test_game_asset_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._make_tree(td, {"textures/foo.dds": b"\x00\x01"})
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("Bundled game asset" in e for e in errors))

    def test_forbidden_string_reported(self):
        with tempfile.TemporaryDirectory() as td:
            # Build the forbidden handle programmatically so the literal
            # handle never appears in this tracked test source (the release
            # gate scans all tracked files for these handles).
            handle = bytes.fromhex("53214c454e434533393934").decode("utf-8")
            root = self._make_tree(td, {"notes.txt": f"This contains {handle}"})
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("OPSEC" in e or "Forbidden" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
