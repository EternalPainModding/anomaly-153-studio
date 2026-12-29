"""HTTP request handlers for the Studio backend.

Contains the HTTP/1.1 request handler (static UI, token/origin/host
gate, GET/POST dispatch and the native in-process adapter).
server.py stays a thin shell that re-exports this class.
"""
from __future__ import annotations

from server_core import (
    ADDONS_DIR, FAST_CFORM_LIB, FAST_CFORM_SO, FRONTEND_DIR, INDEX_DIR,
    Image, LEVELS_BY_ADDON, LEVELS_SUMMARY, LTX_FILES, MAX_BODY_BYTES,
    MEM_AI_RAW_CACHE, MEM_LEVEL_GEOM_CACHE, MEM_LEVEL_GEOM_TEX_LIST,
    MEM_LEVEL_GEOM_TEX_STATS, MEM_TERRAIN_RGBA_CACHE, MEM_TEX_CACHE,
    OGF_FILES, Path, PathTraversalError, QA_ENABLED, ROOT, SESSION_TOKEN,
    SPAWNS_CACHE_DIR, SPAWNS_PARSED_DIR, SPAWNS_SUMMARY, STUDIO_DIR,
    SimpleHTTPRequestHandler, TEXTURE_CACHE_DIR, TOKEN_COOKIE,
    ThreadingHTTPServer, UNAVAILABLE_FEATURES, UNPACKED_DIR, _BOOT_VFS,
    _CFORM_NAME, _GAME_GRAPH_GVID_CACHE, _SPAWN_RESPONSE_CACHE,
    _SPAWN_WRITE_LOCK, _contained, _get_level_ai_raw, _legacy_spawn_claim,
    _load_spawns_summary, _particles_catalog_payload, _project_spawns_file,
    _service_status, _spawns_studio_root, atomic_write_bytes,
    atomic_write_text, build_level_geom_atlas_png,
    build_level_terrain_splat_png, config_index_service, db0_vfs,
    find_nearest_ai_node, get_addons_status, handle_play_in_engine, hmac,
    io, is_within, json, level_details_grass_service, load_ai_point_cloud,
    load_cform_binary_payload, load_level_geom_binary_payload,
    load_level_terrain_dds, load_ogf_mesh, load_texture_bytes, logging,
    lookup_exact_game_vertex_id, merged_levels_summary, open_dds_fast, os,
    parse_Vertex_buffer, parse_qs, parse_single_mesh_chunks, project_scope,
    project_service, quest_logic_service, re, resolve_dds_path,
    resolve_level_dir, routes, safe_join, sanitize_component, settings_service,
    smart_terrain_waypoint_service, spawn_catalog_service, spawn_data_service,
    story_campaign_presets_service, subprocess, sys, terrain_texture_set,
    threading, unquote, urlparse, v010_core_service,
    xray_typechecker_service,
)

class StudioRequestHandler(SimpleHTTPRequestHandler):
    # The native desktop app dispatches in-process (no socket); that path
    # is trusted by construction and skips token/host checks.
    _trusted_inprocess = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND_DIR), **kwargs)

    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                         "connect-src 'self'; frame-ancestors 'none'")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # client went away; never try a second response

    def send_json_bytes(self, body: bytes, status=200):
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_service_json(self, payload):
        """send_json with the HTTP status derived from the result dict."""
        return self.send_json(payload, _service_status(payload))

    # -- query parameter parsing (B13) ------------------------------------
    # Bad numbers in the query string are a client error (400), never a
    # 500.  Both helpers send the 400 themselves and return None; callers
    # must bail out on None.  min/max clamp instead of erroring so e.g. a
    # negative limit cannot slice "all but the last N" entries.
    def _bad_param(self, name, raw):
        self.send_json({
            "ok": False,
            "code": "BAD_PARAM",
            "error": f"Query parameter '{name}' must be a number, got {raw!r}",
        }, 400)
        return None

    def parse_int(self, qs, name, default, min_value=None, max_value=None):
        raw = qs.get(name, [None])[0]
        if raw is None or raw == "":
            value = default
        else:
            try:
                value = int(str(raw).strip(), 10)
            except (TypeError, ValueError):
                return self._bad_param(name, raw)
        if min_value is not None:
            value = max(min_value, value)
        if max_value is not None:
            value = min(max_value, value)
        return value

    def parse_float(self, qs, name, default, min_value=None, max_value=None):
        raw = qs.get(name, [None])[0]
        if raw is None or raw == "":
            value = float(default)
        else:
            try:
                value = float(str(raw).strip())
            except (TypeError, ValueError):
                return self._bad_param(name, raw)
            if value != value or value in (float("inf"), float("-inf")):
                return self._bad_param(name, raw)
        if min_value is not None:
            value = max(min_value, value)
        if max_value is not None:
            value = min(max_value, value)
        return value

    # -- request security -------------------------------------------------
    def _header(self, name):
        try:
            return self.headers.get(name) or self.headers.get(name.lower())
        except Exception:
            return None

    def _host_ok(self):
        if self._trusted_inprocess:
            return True
        host = (self._header("Host") or "").strip().lower()
        # Allow only loopback names (with optional port): blocks DNS
        # rebinding, where a public hostname resolves to 127.0.0.1.
        return bool(re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?", host))

    def _origin_ok(self):
        if self._trusted_inprocess:
            return True
        origin = self._header("Origin")
        if not origin:
            return True  # non-browser clients; token still required
        host = (self._header("Host") or "").strip().lower()
        return origin.strip().lower() in (f"http://{host}", f"https://{host}")

    def _token_ok(self):
        if self._trusted_inprocess:
            return True
        presented = self._header("X-Studio-Token")
        if not presented:
            cookie = self._header("Cookie") or ""
            for part in cookie.split(";"):
                part = part.strip()
                if part.startswith(TOKEN_COOKIE + "="):
                    presented = part[len(TOKEN_COOKIE) + 1:]
                    break
        return bool(presented) and hmac.compare_digest(
            str(presented).encode('utf-8', 'replace'),
            str(SESSION_TOKEN).encode('utf-8', 'replace'))

    def _authorize(self, need_token):
        """Return True if the request may proceed; else send 401/403."""
        if not self._host_ok():
            self.send_json({"ok": False, "code": "BAD_HOST", "error": "Host not allowed"}, 403)
            return False
        if need_token and not self._token_ok():
            self.send_json({"ok": False, "code": "UNAUTHORIZED",
                            "error": "Missing or invalid studio session token"}, 401)
            return False
        if not self._origin_ok():
            self.send_json({"ok": False, "code": "BAD_ORIGIN", "error": "Origin not allowed"}, 403)
            return False
        return True

    def _unavailable(self, feature):
        self.send_json({
            "ok": False,
            "code": "FEATURE_UNAVAILABLE",
            "error": f"Feature '{feature}' is not part of this build "
                     "(backend module not in repository).",
        }, 503)

    def _qa_gate(self):
        if QA_ENABLED:
            return True
        self.send_json({"ok": False, "code": "QA_DISABLED",
                        "error": "QA endpoints are disabled (set ANOMALY_STUDIO_QA=1 to enable)"}, 404)
        return False

    def list_directory(self, path):
        # No directory listings of the frontend tree.
        self.send_json({"ok": False, "error": "Not found"}, 404)
        return None

    def do_OPTIONS(self):
        # Same-origin UI needs no CORS.  Answer without any
        # Access-Control-Allow-Origin so cross-origin pages stay blocked.
        if not self._host_ok():
            self.send_json({"ok": False, "error": "Host not allowed"}, 403)
            return
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        if not self._authorize(need_token=False):
            return
        # Static files only; never API data via HEAD.
        if urlparse(self.path).path.startswith("/api/"):
            self.send_json({"ok": False, "error": "Not found"}, 404)
            return
        super().do_HEAD()

    def do_GET(self):
        try:
            req_path = urlparse(self.path).path
            if not self._authorize(need_token=req_path.startswith("/api/")):
                return
            if req_path in ("/", "/index.html") and not self._trusted_inprocess:
                return self._serve_index_with_cookie()
            # Strip conditional cache headers so browser reload (F5) always gets 200 OK with latest JS/HTML
            if hasattr(self, "headers") and self.headers is not None:
                for h in ("If-Modified-Since", "If-None-Match", "if-modified-since", "if-none-match"):
                    try:
                        del self.headers[h]
                    except Exception:
                        pass
            self._do_GET_inner()
        except Exception as exc:
            err = v010_core_service.make_error_response(
                "BACKEND_GET_ERROR",
                f"Failed to process GET {self.path}",
                f"Ошибка обработки GET {self.path}",
                hint_en="Check Anomaly/MO2 paths in Settings and see Console Panel for details.",
                hint_ru="Проверьте пути Anomaly/MO2 в настройках и подробности в панели консоли.",
                exc=exc,
            )
            self.send_json(err, 500)

    def _serve_index_with_cookie(self):
        """Serve the UI shell and hand it the session token as a cookie.

        HttpOnly keeps the token away from page scripts; SameSite=Strict
        keeps other sites from sending it.  fetch(), <img> texture loads
        and downloads from our own origin carry it automatically, so the
        existing frontend needs no changes.
        """
        index_file = FRONTEND_DIR / "index.html"
        if not index_file.is_file():
            self.send_json({"ok": False, "error": "index.html not found"}, 404)
            return
        body = index_file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Set-Cookie",
            f"{TOKEN_COOKIE}={SESSION_TOKEN}; HttpOnly; SameSite=Strict; Path=/",
        )
        self.end_headers()
        self.wfile.write(body)

    def _do_GET_inner(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        # --- M2.2: delegate route groups to backend/routes/* ----------------
        if routes.diagnostics.handle_get(self, path, qs):
            return
        if routes.vfs_level.handle_get(self, path, qs):
            return
        if routes.quest_dialog.handle_get(self, path, qs):
            return
        if routes.ltx_dltx.handle_get(self, path, qs):
            return
        if routes.settings_projects.handle_get(self, path, qs):
            return
        if routes.studio_catalog.handle_get(self, path, qs):
            return
        if routes.level_spawns_read.handle_get(self, path, qs):
            return

        if path.startswith("/api/"):
            self.send_json(v010_core_service.make_error_response(
                "UNKNOWN_API_GET",
                f"Unknown GET endpoint: {path}",
                f"Неизвестный GET эндпоинт: {path}",
            ), 404)
            return
        return super().do_GET()

    def do_POST(self):
        try:
            self._do_POST_inner()
        except Exception as exc:
            err = v010_core_service.make_error_response(
                "BACKEND_POST_ERROR",
                f"Failed to process POST {self.path}",
                f"Ошибка обработки POST {self.path}",
                hint_en="Verify input parameters or Anomaly/MO2 paths in Settings.",
                hint_ru="Проверьте входные параметры или пути Anomaly/MO2 в настройках.",
                exc=exc,
            )
            self.send_json(err, 500)

    def _do_POST_inner(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if not self._authorize(need_token=True):
            return
        if not self._trusted_inprocess:
            ctype = (self._header("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                # Requiring JSON kills "simple request" CSRF from other
                # origins (text/plain form posts) even before token checks.
                self.send_json({"ok": False, "code": "BAD_CONTENT_TYPE",
                                "error": "Content-Type must be application/json"}, 415)
                return
        try:
            length = int(self._header("Content-Length") or 0)
        except (TypeError, ValueError):
            self.send_json({"ok": False, "code": "BAD_REQUEST",
                            "error": "Invalid Content-Length"}, 400)
            return
        if length < 0:
            self.send_json({"ok": False, "code": "BAD_REQUEST",
                            "error": "Invalid Content-Length"}, 400)
            return
        if length > MAX_BODY_BYTES:
            self.send_json({"ok": False, "code": "PAYLOAD_TOO_LARGE",
                            "error": f"Request body exceeds {MAX_BODY_BYTES} bytes"}, 413)
            return
        raw = self.rfile.read(length) if length > 0 else b""
        if raw:
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.send_json({"ok": False, "code": "BAD_JSON",
                                "error": "Request body is not valid JSON"}, 400)
                return
            if not isinstance(body, dict):
                self.send_json({"ok": False, "code": "BAD_JSON",
                                "error": "Request body must be a JSON object"}, 400)
                return
        else:
            body = {}

        # Project-generation guard (Phase 1.6): a mutating request
        # composed before a project switch must not write into the
        # newly active project.  Payloads without project/generation
        # fields pass (backwards compatible); switch/create/settings
        # and read-only checks are exempt by design.
        _GUARDED_POST_PATHS = {
            "/api/autosave", "/api/undo", "/api/redo",
            "/api/placement/action", "/api/projects/save",
            "/api/projects/generate_lua_spawns",
            "/api/save_particle", "/api/map/generate_smart_terrain",
            "/api/ogf/import_custom", "/api/quests/clone_item",
            "/api/quests/instantiate_template", "/api/quests/save_template",
            "/api/quest_templates/save_custom", "/api/quests/save_node",
            "/api/quests/save", "/api/quests/export_mod", "/api/eden/save",
            "/api/quests/graph", "/api/quests/graph/reset",
            "/api/save_loadscreen_tip", "/api/save_ltx", "/api/save_spawns",
            "/api/ltx_overrides/delete", "/api/ltx_overrides/restore",
            "/api/pack_db",
            # Paket X: these write into / export the active project
            # too; a request composed before a switch must not
            # import into or export the newly active project.
            "/api/settings/import_mod", "/api/export_db0",
        }
        if path in _GUARDED_POST_PATHS:
            guard_error = v010_core_service.check_payload_project_guard(body)
            if guard_error is not None:
                self.send_json(guard_error, 409)
                return

        # --- M2.2: delegate POST route groups to backend/routes/* -------
        if routes.diagnostics.handle_post(self, path, body):
            return
        if routes.placement.handle_post(self, path, body):
            return
        if routes.quest_dialog.handle_post(self, path, body):
            return
        if routes.assets.handle_post(self, path, body):
            return
        if routes.ltx_dltx.handle_post(self, path, body):
            return
        if routes.export_preflight.handle_post(self, path, body):
            return
        if routes.settings_projects.handle_post(self, path, body):
            return
        if routes.studio_catalog.handle_post(self, path, body):
            return
        if routes.landscape_routes.handle_post(self, path, body):
            return

        self.send_json(v010_core_service.make_error_response("UNKNOWN_ENDPOINT", f"Unknown API endpoint: {path}", f"Неизвестный API эндпоинт: {path}", hint_en="Query GET /api/sdk/manifest for all supported SDK endpoints.", hint_ru="Запросите GET /api/sdk/manifest для списка поддерживаемых эндпоинтов SDK."), 404)
