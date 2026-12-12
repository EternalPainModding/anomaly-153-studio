#!/usr/bin/env python3
"""
Thin local router for the Anomaly Studio 3D level and quest editor.
Author / Credits: EternalPain
"""
from __future__ import annotations

import json
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import db0_vfs
import editor_quest_service
import level_stream
import mod_export_service
import placement_service
import project_service
import settings_service
import spawn_catalog_service
import viewer_payload

ROOT = level_stream.ROOT
FRONTEND_DIR = ROOT / "frontend"
MAX_BODY = 2_000_000
MAX_CATALOG = 200


def error(code: str, message: str, hint: str = "") -> dict:
    return {"ok": False, "code": code, "message": message, "hint_en": hint}


def read_json(handler) -> tuple[dict | None, dict | None]:
    raw_length = handler.headers.get("Content-Length", "0") if handler.headers else "0"
    try:
        length = int(raw_length or 0)
    except (TypeError, ValueError):
        return None, error("INVALID_BODY", "Content-Length is not an integer.")
    if length < 0 or length > MAX_BODY:
        return None, error("INVALID_BODY", "Request body is outside the allowed size.")
    raw = handler.rfile.read(length) if length else b""
    if not raw:
        return {}, None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, error("INVALID_BODY", "Request body is not JSON.")
    if not isinstance(payload, dict):
        return None, error("INVALID_BODY", "JSON body must be an object.")
    return payload, None


def catalog_payload(qs: dict) -> dict:
    category = (qs.get("category") or [""])[0]
    query = (qs.get("q") or [""])[0]
    try:
        limit = int((qs.get("limit") or ["80"])[0])
    except (TypeError, ValueError):
        limit = 80
    limit = max(1, min(limit, MAX_CATALOG))
    data = spawn_catalog_service.get_verified_spawn_catalog(category=category or None, query=query)
    items = data.get("items") if isinstance(data, dict) else []
    if not isinstance(items, list):
        items = []
    return {
        "ok": True,
        "category": category,
        "query": query,
        "total": len(items),
        "items": items[:limit],
        "counts": data.get("counts") if isinstance(data, dict) else {},
    }


def settings_payload() -> dict:
    stored = settings_service.load_settings()
    validation = settings_service.validate_paths(
        stored.get("anomaly_path", ""),
        stored.get("mo2_path", ""),
        stored.get("addons_input_path", ""),
        stored.get("mods_output_path", ""),
    )
    vfs = db0_vfs.get_global_vfs()
    return {
        "ok": True,
        "settings": stored,
        "validation": validation,
        "vfs": {"archives": vfs.total_archives, "files": len(vfs.entries), "scan_ms": vfs.scan_ms},
    }


def level_token(path: str, prefix: str) -> str:
    return unquote(path[len(prefix):]).strip()


def json_get(path: str, qs: dict):
    if path == "/api/levels":
        return 200, level_stream.list_levels()
    if path == "/api/level_spawns" or path == "/api/spawns":
        return 200, level_stream.load_level_spawns((qs.get("level") or ["l01_escape"])[0])
    if path.startswith("/api/level_spawns/"):
        return 200, level_stream.load_level_spawns(level_token(path, "/api/level_spawns/"))
    if path == "/api/spawns/catalog":
        return 200, catalog_payload(qs)
    if path == "/api/quests":
        return 200, editor_quest_service.list_quests()
    if path == "/api/projects":
        return 200, project_service.list_projects()
    if path == "/api/settings":
        return 200, settings_payload()
    if path == "/api/undo_state":
        return 200, placement_service.get_undo_history_state()
    if path == "/api/placement":
        level = (qs.get("level") or ["l01_escape"])[0]
        return 200, placement_service.handle_placement_action({"op": "list", "level": level})
    if path.startswith("/api/ogf/"):
        rel = unquote(path[len("/api/ogf/"):])
        return 200, level_stream.load_ogf_mesh(rel, level_name=(qs.get("level") or [None])[0])
    if path.startswith("/api/level_ai/"):
        level = level_token(path, "/api/level_ai/")
        try:
            max_nodes = int((qs.get("max_nodes") or ["8000"])[0])
        except (TypeError, ValueError):
            max_nodes = 8000
        return 200, level_stream.load_ai_point_cloud(level, max_nodes=max(1, min(max_nodes, 25000)))
    return None


def binary_get(path: str, qs: dict):
    if path.startswith("/api/level_geom/"):
        level = level_token(path, "/api/level_geom/")
        payload = level_stream.load_level_geom_binary_payload(level)
        if not payload:
            return 404, error("NOT_FOUND", f"level.geom not found for {level}")
        lod = viewer_payload.parse_lod((qs.get("lod") or ["1"])[0])
        if lod >= 2:
            payload = viewer_payload.decimate_geom_payload(payload, stride=lod)
        return 200, payload
    if path.startswith("/api/level_cform_bin/"):
        level = level_token(path, "/api/level_cform_bin/")
        payload = level_stream.load_cform_binary_payload(level)
        if payload is None:
            return 404, error("NOT_FOUND", f"level.cform not found for {level}")
        return 200, payload
    if path.startswith("/api/texture/"):
        tex_rel = unquote(path[len("/api/texture/"):])
        level = (qs.get("level") or [None])[0] or "l01_escape"
        if tex_rel == "terrain_splat":
            found = level_stream.build_level_terrain_splat_png(level)
        elif tex_rel == "level_geom_atlas":
            found = level_stream.build_level_geom_atlas_png(level)
        else:
            found = level_stream.load_texture_bytes(tex_rel, level)
        if not found:
            return 404, error("NOT_FOUND", f"Texture not found: {tex_rel}")
        return 200, found
    if path.startswith("/api/export_mod/"):
        raw = mod_export_service.read_export(unquote(path[len("/api/export_mod/"):]))
        if raw is None:
            return 404, error("NOT_FOUND", "Export archive not found.")
        return 200, raw
    return None


def json_post(path: str, body: dict):
    if path == "/api/placement/action":
        return 200, placement_service.handle_placement_action(body, find_nearest_ai_fn=level_stream.find_nearest_ai_node)
    if path == "/api/undo":
        return 200, placement_service.perform_undo()
    if path == "/api/redo":
        return 200, placement_service.perform_redo()
    if path == "/api/quests":
        return 200, editor_quest_service.save_quest(body)
    if path == "/api/quests/delete":
        return 200, editor_quest_service.delete_quest(body)
    if path == "/api/export_mod":
        return 200, mod_export_service.export_vanilla_mod(body)
    if path == "/api/projects/create":
        return 200, project_service.create_project(body)
    if path == "/api/projects/switch":
        return 200, project_service.switch_project(body)
    if path == "/api/projects/save":
        return 200, project_service.save_project_and_snapshot(body)
    if path == "/api/settings":
        return 200, settings_service.save_settings(body if isinstance(body, dict) else {})
    return None


class StudioRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND_DIR), **kwargs)

    def log_message(self, format, *args):
        return

    def guess_type(self, path):
        ext = Path(path).suffix.lower()
        if ext == ".js":
            return "text/javascript"
        if ext == ".css":
            return "text/css"
        return super().guess_type(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def _send_json(self, payload, status=200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, payload: bytes, content_type: str, encoded: bool = False) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        if encoded:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _accepts_gzip(self) -> bool:
        headers = getattr(self, "headers", None)
        if headers is None or not hasattr(headers, "get"):
            return False
        return viewer_payload.accepts_gzip(headers.get("Accept-Encoding"))

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        if path.startswith("/api/"):
            self._dispatch_get(path, qs)
            return
        super().do_GET()

    def _dispatch_get(self, path: str, qs: dict) -> None:
        binary = binary_get(path, qs)
        if binary is not None:
            self._finish_binary(binary)
            return
        routed = json_get(path, qs)
        if routed is None:
            self._send_json(error("UNKNOWN_ENDPOINT", f"Unknown GET endpoint: {path}"), 404)
            return
        status, payload = routed
        self._send_json(payload, status if isinstance(payload, dict) and payload.get("ok") is False else 200)

    def _finish_binary(self, result) -> None:
        status, payload = result
        if isinstance(payload, dict):
            self._send_json(payload, status)
            return
        if isinstance(payload, tuple):
            data, mime = payload
            self._send_bytes(data, mime)
            return
        if self.path.startswith("/api/export_mod/"):
            self._send_bytes(payload, "application/zip")
            return
        body, encoded = viewer_payload.maybe_gzip(payload, self._accepts_gzip())
        self._send_bytes(body, "application/octet-stream", encoded)

    def do_POST(self):
        parsed = urlparse(self.path)
        body, problem = read_json(self)
        if problem is not None:
            self._send_json(problem, 400)
            return
        routed = json_post(parsed.path, body or {})
        if routed is None:
            self._send_json(error("UNKNOWN_ENDPOINT", f"Unknown API endpoint: {parsed.path}", "Use the level, quest, placement, and export routes."), 404)
            return
        status, payload = routed
        code = status
        if isinstance(payload, dict) and payload.get("ok") is False and status == 200:
            code = 400 if payload.get("code") in ("INVALID_OP", "INVALID_QUEST", "INVALID_BODY", "OBJ_NOT_FOUND") else 200
        self._send_json(payload, code)


class _InProcessRequestAdapter(StudioRequestHandler):
    def __init__(self, method: str, raw_path: str, body_bytes: bytes = b""):
        self.command = (method or "GET").upper()
        self.path = raw_path or "/"
        self.request_version = "HTTP/1.1"
        self.client_address = ("inprocess", 0)
        self.directory = str(FRONTEND_DIR)
        self.headers = {"Content-Length": str(len(body_bytes or b""))}
        self.rfile = __import__("io").BytesIO(body_bytes or b"")
        self.wfile = __import__("io").BytesIO()
        self._status_code = 200
        self._resp_headers = {}

    def send_response(self, code, message=None):
        self._status_code = int(code)

    def send_header(self, keyword, value):
        self._resp_headers[str(keyword).lower()] = str(value)

    def end_headers(self):
        return


def _static_file(clean_path: str):
    rel = clean_path.lstrip("/") or "index.html"
    fpath = (FRONTEND_DIR / rel).resolve()
    root = FRONTEND_DIR.resolve()
    if not str(fpath).startswith(str(root)) or not fpath.is_file():
        return 404, "text/plain; charset=utf-8", b"Not Found"
    mime = {
        ".html": "text/html; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".png": "image/png",
    }
    return 200, mime.get(fpath.suffix.lower(), "application/octet-stream"), fpath.read_bytes()


def dispatch_inprocess_request(method: str, raw_path: str, body_bytes: bytes = b"") -> tuple[int, str, bytes]:
    parsed = urlparse(raw_path or "/")
    clean_path = parsed.path or "/"
    verb = (method or "GET").upper()
    if verb == "GET" and not clean_path.startswith("/api/"):
        return _static_file(clean_path)
    adapter = _InProcessRequestAdapter(verb, raw_path, body_bytes)
    if verb == "POST":
        adapter.do_POST()
    elif verb == "OPTIONS":
        adapter.do_OPTIONS()
    else:
        adapter.do_GET()
    ctype = adapter._resp_headers.get("content-type", "application/json; charset=utf-8")
    return adapter._status_code, ctype, adapter.wfile.getvalue()


def main() -> None:
    port = int(os.environ.get("ANOMALY_STUDIO_PORT", "8780"))
    for idx, arg in enumerate(sys.argv[1:], 1):
        if arg == "--port" and idx < len(sys.argv) - 1:
            port = int(sys.argv[idx + 1])
        elif arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])
    server = ThreadingHTTPServer(("127.0.0.1", port), StudioRequestHandler)
    print(f"[Anomaly 1.5.3 Studio] Listening on http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
