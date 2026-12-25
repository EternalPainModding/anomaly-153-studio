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
        """Execute run_native_gtk_app with mocked Gtk and assert pool shutdown."""
        import native_desktop_app as nda

        gi_mod = types.ModuleType("gi")
        gi_mod.require_version = mock.Mock()

        gtk = mock.MagicMock()
        glib = mock.MagicMock()
        webkit = mock.MagicMock()
        gdk = mock.MagicMock()

        sec = mock.Mock()
        ctx = mock.Mock(get_security_manager=mock.Mock(return_value=sec))
        webkit.WebContext.get_default.return_value = ctx
        webkit.Settings = mock.Mock()
        webkit.WebView.new_with_context.return_value = mock.Mock()

        win = mock.Mock()
        gtk.Window.return_value = win
        gtk.Settings.get_default.return_value = None

        rgba = mock.Mock()
        gdk.RGBA.return_value = rgba

        repository = types.ModuleType("gi.repository")
        repository.Gtk = gtk
        repository.GLib = glib
        repository.WebKit2 = webkit
        repository.Gdk = gdk

        pool = mock.Mock()

        injected = {
            "gi": gi_mod,
            "gi.repository": repository,
            "gi.repository.Gtk": gtk,
            "gi.repository.GLib": glib,
            "gi.repository.WebKit2": webkit,
            "gi.repository.Gdk": gdk,
        }

        with mock.patch.object(nda, "_IPC_POOL", pool), \
             mock.patch.dict(sys.modules, injected, clear=False):
            exit_code = nda.run_native_gtk_app()

        self.assertEqual(exit_code, 0)
        gtk.main.assert_called_once()
        pool.shutdown.assert_called_once_with(wait=True)


if __name__ == "__main__":
    unittest.main()