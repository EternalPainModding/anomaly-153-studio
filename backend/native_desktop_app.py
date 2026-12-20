#!/usr/bin/env python3
"""
S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — Native Desktop Application (Zero-Socket / No 127.0.0.1)
Author: EternalPain

Runs Anomaly Studio inside a native GTK3 + WebKit2 4.1 desktop window using the custom
in-process URI scheme `anomaly://studio/...` and a native threaded IPC bridge for POST/GET
requests. Zero TCP/IP sockets or localhost ports are opened.

For Dev/Debug or macOS/Browser mode, use `backend/server.py` (or `./AnomalyStudio --web`).
"""
import base64
import concurrent.futures
import logging
import os
import sys
import urllib.parse
from pathlib import Path

ROOT = (
    Path(os.environ["ANOMALY_STUDIO_ROOT"]).resolve()
    if os.environ.get("ANOMALY_STUDIO_ROOT")
    else Path(__file__).resolve().parent.parent
)
sys.path.insert(0, str(ROOT / "backend"))

import server as studio_server  # noqa: E402

_IPC_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=6, thread_name_prefix="anomaly_ipc")

logger = logging.getLogger(__name__)


def _is_allowed_uri(uri: str) -> bool:
    """Only anomaly://studio/... may be served/navigated to.

    Pure helper (no GTK) so the policy is unit-testable headless.
    """
    try:
        parsed = urllib.parse.urlparse(uri or "")
    except Exception:
        return False
    return parsed.scheme == "anomaly" and (parsed.hostname or "") == "studio"


def _finish_error(request, glib, message: str) -> None:
    """Fail a URISchemeRequest instead of leaving it hanging.

    Defensive: GTK/WebKit are not importable in every environment,
    so every step is getattr-guarded and best-effort.
    """
    try:
        error = None
        error_cls = getattr(glib, "Error", None)
        quark_fn = getattr(glib, "quark_from_string", None)
        if error_cls is not None and quark_fn is not None:
            try:
                error = error_cls.new_literal(
                    quark_fn("anomaly-studio"), message, 1
                )
            except Exception:
                error = None
        finish_error = getattr(request, "finish_error", None)
        if finish_error is not None and error is not None:
            finish_error(error)
            return
        finish = getattr(request, "finish", None)
        if finish is not None:
            finish()
    except Exception:
        logger.warning("Could not finish_error anomaly:// request", exc_info=True)


# Injected into `index.html` when running in Native `anomaly://studio/` mode so `fetch('/api/...')`
# with POST bodies and binary arrayBuffers work seamlessly over the custom scheme.
NATIVE_IPC_BRIDGE_JS = r"""
<script>
(function() {
  window.__ANOMALY_NATIVE_DESKTOP__ = true;
  const origFetch = window.fetch.bind(window);
  window.fetch = async function(input, init) {
    let url = typeof input === "string" ? input : (input && input.url ? input.url : String(input));
    const method = ((init && init.method) || (input && input.method) || "GET").toUpperCase();
    if (url.startsWith("/") && !url.startsWith("//")) {
      url = "anomaly://studio" + url;
    }
    if (method === "POST" && url.startsWith("anomaly://studio/")) {
      let rawBody = "";
      if (init && init.body != null) {
        rawBody = typeof init.body === "string" ? init.body : JSON.stringify(init.body);
      }
      const b64 = btoa(unescape(encodeURIComponent(rawBody)));
      const sep = url.includes("?") ? "&" : "?";
      const ipcUrl = url + sep + "__ipc_method=POST&__ipc_body_b64=" + encodeURIComponent(b64);
      return origFetch(ipcUrl, { method: "GET" });
    }
    return origFetch(url, init);
  };
})();
</script>
"""


def _handle_anomaly_uri_scheme(request) -> None:
    """Handles `anomaly://studio/<path>` in a worker thread via `studio_server.dispatch_inprocess_request`
    and finishes the `WebKit2.URISchemeRequest` on the GTK main loop so the UI never blocks."""
    import gi
    gi.require_version("WebKit2", "4.1")
    gi.require_version("Soup", "3.0")
    from gi.repository import Gio, GLib, Soup, WebKit2

    uri = request.get_uri() or "anomaly://studio/"
    if not _is_allowed_uri(uri):
        logger.warning("Refusing anomaly:// request for non-studio host: %r", uri)
        _finish_error(request, GLib, "Forbidden host")
        return
    parsed = urllib.parse.urlparse(uri)
    path = parsed.path or "/"
    qs_map = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)

    method = (request.get_http_method() or "GET").upper()
    body_bytes = b""

    if "__ipc_method" in qs_map:
        method = qs_map.pop("__ipc_method")[0].upper()
        b64_str = qs_map.pop("__ipc_body_b64", [""])[0]
        if b64_str:
            try:
                body_bytes = base64.b64decode(b64_str)
            except Exception:
                logger.warning(
                    "Undecodable IPC body for %s, treating as empty",
                    path, exc_info=True,
                )
                body_bytes = b""

    clean_query = urllib.parse.urlencode(qs_map, doseq=True)
    raw_path = f"{path}?{clean_query}" if clean_query else path

    def _worker():
        try:
            _worker_inner()
        except Exception:
            logger.exception("anomaly:// worker failed for %s", path)

            def _fail_on_main():
                _finish_error(request, GLib, "Internal error")
                return False

            try:
                GLib.idle_add(_fail_on_main)
            except Exception:
                logger.warning("Could not schedule finish_error", exc_info=True)

    def _worker_inner():
        status_code, content_type, payload = studio_server.dispatch_inprocess_request(method, raw_path, body_bytes)
        if path in ("/", "/index.html") and content_type.startswith("text/html"):
            html_str = payload.decode("utf-8", errors="replace")
            html_str = html_str.replace("<head>", "<head>\n" + NATIVE_IPC_BRIDGE_JS, 1)
            payload = html_str.encode("utf-8")

        def _finish_on_main():
            try:
                gbytes = GLib.Bytes.new(payload)
                stream = Gio.MemoryInputStream.new_from_bytes(gbytes)
                resp = WebKit2.URISchemeResponse.new(stream, len(payload))
                resp.set_status(status_code, "OK" if status_code < 400 else "Error")
                resp.set_content_type(content_type.split(";")[0].strip())
                hdrs = Soup.MessageHeaders.new(Soup.MessageHeadersType.RESPONSE)
                # No CORS wildcards: the anomaly:// scheme is local-only
                # and same-origin by construction.
                hdrs.append("Cache-Control", "no-store")
                resp.set_http_headers(hdrs)
                request.finish_with_response(resp)
            except Exception:
                logger.warning(
                    "Failed to finish anomaly:// request for %s",
                    path, exc_info=True,
                )
                _finish_error(request, GLib, "Internal error")
            return False

        GLib.idle_add(_finish_on_main)

    _IPC_POOL.submit(_worker)


def run_native_gtk_app(self_test_ms: int = 0) -> int:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2

    try:
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings:
            gtk_settings.set_property('gtk-application-prefer-dark-theme', True)
    except Exception:
        logger.debug("Could not enable GTK dark theme", exc_info=True)

    ctx = WebKit2.WebContext.get_default()
    sec = ctx.get_security_manager()
    sec.register_uri_scheme_as_secure("anomaly")
    # Deliberately NOT cors-enabled: a web page must never be able
    # to fetch anomaly://studio/... (the local API) cross-origin.
    sec.register_uri_scheme_as_local("anomaly")
    ctx.register_uri_scheme("anomaly", _handle_anomaly_uri_scheme)

    win = Gtk.Window(title="S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — Native Desktop Edition")
    win.set_default_size(1600, 940)
    icon_file = ROOT / "frontend" / "assets" / "studio_icon.png"
    if icon_file.is_file():
        try:
            win.set_icon_from_file(str(icon_file))
        except Exception:
            logger.debug("Could not set window icon %s", icon_file, exc_info=True)
    win.connect("destroy", Gtk.main_quit)

    settings = WebKit2.Settings()
    settings.set_enable_webgl(True)
    settings.set_enable_webaudio(True)
    settings.set_enable_developer_extras(
        os.environ.get("ANOMALY_STUDIO_DEVTOOLS", "").strip() in ("1", "true", "yes")
    )
    settings.set_enable_write_console_messages_to_stdout(False)

    webview = WebKit2.WebView.new_with_context(ctx)
    webview.set_settings(settings)

    def _decide_policy(view, decision, decision_type):
        """Block navigation/new windows away from anomaly://studio."""
        try:
            nav_types = []
            for name in ("NAVIGATION_ACTION", "NEW_WINDOW_ACTION"):
                value = getattr(getattr(WebKit2, "PolicyDecisionType", None), name, None)
                if value is not None:
                    nav_types.append(value)
            if nav_types and decision_type not in nav_types:
                return False
            action = decision.get_navigation_action() if hasattr(decision, "get_navigation_action") else None
            req = action.get_request() if action is not None and hasattr(action, "get_request") else None
            uri = req.get_uri() if req is not None and hasattr(req, "get_uri") else ""
            if _is_allowed_uri(uri or ""):
                return False  # let WebKit proceed
            logger.warning("Blocked navigation away from anomaly://studio: %r", uri)
            if hasattr(decision, "ignore"):
                decision.ignore()
            return True
        except Exception:
            logger.warning("decide-policy handler failed, blocking", exc_info=True)
            try:
                if hasattr(decision, "ignore"):
                    decision.ignore()
            except Exception:
                pass
            return True

    try:
        webview.connect("decide-policy", _decide_policy)
    except Exception:
        logger.warning("Could not install decide-policy handler", exc_info=True)
    try:
        rgba = Gdk.RGBA()
        rgba.parse('#0f1114')
        webview.set_background_color(rgba)
    except Exception:
        logger.debug("Could not set webview background color", exc_info=True)
    win.add(webview)

    webview.load_uri("anomaly://studio/index.html")
    win.show_all()

    if self_test_ms > 0:
        def _auto_close():
            Gtk.main_quit()
            return False
        GLib.timeout_add(self_test_ms, _auto_close)

    print("[Anomaly Studio v0.1.1-alpha] Running Native Desktop Window (scheme: anomaly://studio/, 0 network ports opened).", flush=True)
    Gtk.main()
    return 0


if __name__ == "__main__":
    test_ms = 0
    for arg in sys.argv[1:]:
        if arg.startswith("--self-test-ms="):
            test_ms = int(arg.split("=", 1)[1])
    sys.exit(run_native_gtk_app(self_test_ms=test_ms))
