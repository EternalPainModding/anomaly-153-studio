"""In-process request dispatch for the native desktop app.

Executes StudioRequestHandler routes without opening a TCP socket.
server.py re-exports the adapter and the dispatcher.
"""
from __future__ import annotations

import io
from urllib.parse import urlparse

from server_core import FRONTEND_DIR, _contained
from server_handler import StudioRequestHandler

class _InProcessRequestAdapter(StudioRequestHandler):
    """
    Executes any StudioRequestHandler GET or POST route 100% in-memory (zero TCP/IP sockets, zero 127.0.0.1 ports)
    for the Native Desktop Edition (anomaly://studio/ custom URI scheme & IPC bridge).
    """
    _trusted_inprocess = True

    def __init__(self, method: str, raw_path: str, body_bytes: bytes = b""):
        self.command = (method or "GET").upper()
        self.path = raw_path or "/"
        self.request_version = "HTTP/1.1"
        self.client_address = ("inprocess", 0)
        self.directory = str(FRONTEND_DIR)
        self.headers = {"Content-Length": str(len(body_bytes or b"")),
                        "Content-Type": "application/json"}
        self.rfile = io.BytesIO(body_bytes or b"")
        self.wfile = io.BytesIO()
        self._status_code = 200
        self._resp_headers = {}

    def send_response(self, code, message=None):
        self._status_code = int(code)

    def send_header(self, keyword, value):
        self._resp_headers[str(keyword).lower()] = str(value)

    def end_headers(self):
        pass


def dispatch_inprocess_request(method: str, raw_path: str, body_bytes: bytes = b"") -> tuple[int, str, bytes]:
    """
    Dispatches a request directly in-process without opening any network port.
    Returns (status_code, content_type, payload_bytes).
    """
    m = (method or "GET").upper()
    parsed = urlparse(raw_path or "/")
    clean_path = parsed.path or "/"

    # Static frontend files (when not /api/*)
    if m == "GET" and not clean_path.startswith("/api/"):
        rel = clean_path.lstrip("/") or "index.html"
        fpath = _contained(FRONTEND_DIR, rel)
        if fpath is not None and fpath.is_file():
            ext = fpath.suffix.lower()
            mime_map = {
                ".html": "text/html; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".json": "application/json; charset=utf-8",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".gif": "image/gif",
                ".svg": "image/svg+xml",
                ".ico": "image/x-icon",
            }
            return 200, mime_map.get(ext, "application/octet-stream"), fpath.read_bytes()
        return 404, "text/plain; charset=utf-8", b"Not Found"

    if m not in ("GET", "POST", "OPTIONS"):
        return 405, "application/json; charset=utf-8", b'{"ok": false, "error": "Method not allowed"}'
    adapter = _InProcessRequestAdapter(m, raw_path, body_bytes)
    if m == "POST":
        adapter.do_POST()
    elif m == "OPTIONS":
        adapter.do_OPTIONS()
    else:
        adapter.do_GET()
    ctype = adapter._resp_headers.get("content-type", "application/json; charset=utf-8")
    return adapter._status_code, ctype, adapter.wfile.getvalue()
