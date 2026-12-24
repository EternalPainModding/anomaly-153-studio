"""M4.1 — Dedicated Linux Runtime & Native Desktop Launcher.

Headless regression tests for the native desktop app's IPC surface that
does not require GTK/WebKit or a real display:

* `backend/native_desktop_app.py` imports cleanly without GTK (`gi` is
  only imported lazily inside functions, so the module is usable in
  headless/CI environments).
* `_finish_error` degrades gracefully when GLib is unavailable and never
  crashes on a minimal fake `URISchemeRequest` (no hanging request).
* `run_native_gtk_app` shuts down the IPC worker pool on exit (clean
  graceful shutdown, no lingering worker threads).

No game files, no local Anomaly install, no network ports are touched.
"""
import ast
import importlib
import sys
import types
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


class NativeDesktopHeadlessTests(unittest.TestCase):
    def test_native_desktop_imports_without_gtk(self):
        # The module must be importable headless: `gi`/`WebKit2`/`Gtk` are
        # imported lazily inside functions, never at module top level.
        import native_desktop_app as nda
        self.assertIsNotNone(nda._extract_ipc_request)
        self.assertIsNotNone(nda._is_allowed_uri)
        self.assertIsNotNone(nda._finish_error)
        self.assertIsNotNone(nda._IPC_POOL)
        self.assertIsNotNone(nda.run_native_gtk_app)

    def test_finish_error_graceful_without_glib(self):
        import native_desktop_app as nda

        class FakeRequest:
            def __init__(self):
                self.finished = False
                self.errored = None

            def finish(self):
                self.finished = True

            def finish_error(self, error):
                self.errored = error

        # GLib unavailable -> glib is None -> no crash, best-effort finish.
        nda._finish_error(FakeRequest(), None, "Forbidden host")
        # With a real finish_error but no GLib error object, falls back to
        # finish() so the request is not left hanging.
        req = FakeRequest()
        nda._finish_error(req, types.SimpleNamespace(Error=None), "boom")
        self.assertTrue(req.finished)

    def test_run_native_gtk_app_shuts_down_ipc_pool(self):
        src = (ROOT / "backend" / "native_desktop_app.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        run_fn = next(
            n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "run_native_gtk_app")
        fn_src = ast.get_source_segment(src, run_fn)
        self.assertIn("_IPC_POOL.shutdown", fn_src)
        # shutdown must be in a finally block so it runs even if Gtk.main()
        # raises.
        finally_blocks = [n for n in ast.walk(run_fn)
                          if isinstance(n, ast.Try) and n.finalbody]
        self.assertTrue(any(
            "_IPC_POOL.shutdown" in ast.get_source_segment(src, b)
            for b in finally_blocks))


if __name__ == "__main__":
    unittest.main()
