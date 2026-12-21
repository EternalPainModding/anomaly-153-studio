#!/usr/bin/env python3
from __future__ import annotations
import time as _boot_time
SERVER_BOOT_ID = str(int(_boot_time.time() * 1000))
"""
Anomaly 1.5.3 Studio — Fast Local Backend API & Web Server
Serves:
- Static Web Editor UI (Three.js 3D Map Viewport, 3D OGF Model Viewer, AI Graph Inspector, LTX/Spawn Editor, Addon Manager, Builder)
- REST API for the S.T.A.L.K.E.R. Anomaly 1.5.3 levels found in the
  mounted installation (base + addon levels), spawns with resolved .ogf
  visuals, patrol paths, LTX configs, OGF 3D models, and real .dds textures
"""
import hmac
import logging
import io
import json
import os
import re
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from atomic_io import atomic_write_bytes, atomic_write_text  # noqa: E402
from path_security import (  # noqa: E402
    PathTraversalError,
    is_within,
    safe_join,
    sanitize_component,
)
import project_scope
import quest_logic_service
import settings_service
import db0_vfs
import v010_core_service
import project_service
import spawn_data_service
import config_index_service
try:
    import level_details_grass_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: level_details_grass_service failed to import: {_exc}', file=sys.stderr)
    level_details_grass_service = None
try:
    import smart_terrain_waypoint_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: smart_terrain_waypoint_service failed to import: {_exc}', file=sys.stderr)
    smart_terrain_waypoint_service = None

try:
    import xray_typechecker_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: xray_typechecker_service failed to import: {_exc}', file=sys.stderr)
    xray_typechecker_service = None
try:
    import quest_item_cloner_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: quest_item_cloner_service failed to import: {_exc}', file=sys.stderr)
    quest_item_cloner_service = None
try:
    import story_campaign_presets_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: story_campaign_presets_service failed to import: {_exc}', file=sys.stderr)
    story_campaign_presets_service = None
try:
    import spawn_catalog_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: spawn_catalog_service failed to import: {_exc}', file=sys.stderr)
    spawn_catalog_service = None

# --- Phase 1 backend split -------------------------------------------------
# Paths/security constants/indexes: studio_context.  DDS/terrain:
# texture_pipeline.  OGF parsing: ogf_geometry.  Native cform:
# cform_service.  Level geometry/atlas: level_geometry.  level.ai graph:
# ai_graph.  Play-in-engine: play_in_engine.  Names are re-exported here
# so ``import server`` keeps exposing the same surface as before; the
# request handler (incl. auth/host/origin/token/QA gate) stays below.
from studio_context import (  # noqa: E402,F401
    ADDONS_DIR,
    FRONTEND_DIR,
    INDEX_DIR,
    LEVELS_BY_ADDON,
    LEVELS_SUMMARY,
    LTX_FILES,
    MAX_BODY_BYTES,
    OGF_FILES,
    QA_ENABLED,
    ROOT,
    SESSION_TOKEN,
    SPAWNS_CACHE_DIR,
    SPAWNS_PARSED_DIR,
    SPAWNS_SUMMARY,
    STUDIO_DIR,
    TEXTURE_CACHE_DIR,
    TOKEN_COOKIE,
    UNAVAILABLE_FEATURES,
    UNPACKED_DIR,
    _BOOT_VFS,
    _contained,
    _load_spawns_summary,
    get_addons_status,
    merged_levels_summary,
    resolve_level_dir,
)
from texture_pipeline import (  # noqa: E402,F401
    Image,
    MEM_TERRAIN_RGBA_CACHE,
    MEM_TEX_CACHE,
    build_level_terrain_splat_png,
    load_level_terrain_dds,
    load_texture_bytes,
    open_dds_fast,
    resolve_dds_path,
    terrain_texture_set,
)
from ogf_geometry import (  # noqa: E402,F401
    load_ogf_mesh,
    parse_Vertex_buffer,
    parse_single_mesh_chunks,
)
from cform_service import (  # noqa: E402,F401
    FAST_CFORM_LIB,
    FAST_CFORM_SO,
    _CFORM_NAME,
    load_cform_binary_payload,
)
from level_geometry import (  # noqa: E402,F401
    MEM_LEVEL_GEOM_CACHE,
    MEM_LEVEL_GEOM_TEX_LIST,
    MEM_LEVEL_GEOM_TEX_STATS,
    build_level_geom_atlas_png,
    load_level_geom_binary_payload,
)
from ai_graph import (  # noqa: E402,F401
    MEM_AI_RAW_CACHE,
    _GAME_GRAPH_GVID_CACHE,
    _get_level_ai_raw,
    find_nearest_ai_node,
    load_ai_point_cloud,
    lookup_exact_game_vertex_id,
)
from play_in_engine import handle_play_in_engine  # noqa: E402,F401


_SPAWN_WRITE_LOCK = threading.RLock()
# Performance: serialized /api/level_spawns responses cached by the
# source files' (mtime_ns, size); a save_spawns changes mtime and
# therefore invalidates naturally.
_SPAWN_RESPONSE_CACHE = {}


def _spawns_studio_root() -> Path:
    """Studio root for project spawn files.

    Derived from SPAWNS_CACHE_DIR when it has been redirected (tests)
    so no test ever writes into the real projects/ tree."""
    cache = Path(SPAWNS_CACHE_DIR)
    if cache.name == "spawns_parsed" and cache.parent.name == ".studio_cache":
        return cache.parent.parent
    if cache.resolve() == (ROOT / ".studio_cache" / "spawns_parsed").resolve():
        return ROOT
    return cache.parent


def _project_spawns_file(file_key: str, project: str) -> Path:
    return safe_join(_spawns_studio_root(), "projects",
                     sanitize_component(project), "spawns",
                     f"{file_key}_spawns.json")


def _legacy_spawn_claim(file_key: str):
    """(claim, corrupt_reason) for the legacy global spawn cache.

    Paket AT: Paket AS fixed the export path, but this read path
    still counted a corrupt claim file as "unclaimed" and served
    the legacy cache to whichever project was active -- another
    project's spawns on screen, then saved under the active
    project.  Only a genuinely missing meta (or one without a
    project claim) keeps the legacy migration assumption; corrupt
    meta excludes the legacy cache and warns (owner unknown).
    """
    meta = safe_join(SPAWNS_CACHE_DIR, f"{file_key}_spawns.meta.json")
    if not meta.is_file():
        return None, None
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        logging.getLogger(__name__).warning(
            "Legacy spawn claim %s corrupt (%s); legacy cache "
            "excluded, owner unknown", meta, reason)
        return None, reason
    if not isinstance(data, dict):
        reason = "meta is not a JSON object"
        logging.getLogger(__name__).warning(
            "Legacy spawn claim %s corrupt (%s); legacy cache "
            "excluded, owner unknown", meta, reason)
        return None, reason
    claim = data.get("project")
    return (claim if isinstance(claim, str) and claim else None), None


def _service_status(payload) -> int:
    """HTTP status for a service result dict.

    Services report failures as {"ok": False, "code": ..., optionally
    "http_status": ...}.  Mapping that to a real HTTP status (instead of
    always 200) lets the frontend distinguish "empty" from "failed"
    (bug hunt B15/B16).  Success and non-dict payloads stay 200.
    """
    if not isinstance(payload, dict) or payload.get("ok") is not False:
        return 200
    explicit = payload.get("http_status")
    if isinstance(explicit, int) and 400 <= explicit <= 599:
        return explicit
    code = str(payload.get("code") or "")
    if code.endswith("_NOT_FOUND") or code == "NOT_FOUND":
        return 404
    if code.endswith(("_EXISTS", "_COLLISION", "_NOT_ACTIVE")):
        return 409
    return 400


def _particles_catalog_payload(index_dir=None):
    """Particle catalog + saved preview-preset overrides.

    Paket AP: a corrupt/non-object particles_custom.json used to be
    swallowed (except: pass) -- saved presets silently vanished and
    the catalog looked like the plain index.  The catalog still
    loads (it is a preview), but the payload now carries
    ``custom_overrides_warning`` so the UI can name it.  Saving
    already refuses to overwrite a corrupt store (POST handler).
    """
    idx = Path(index_dir) if index_dir is not None else INDEX_DIR
    p_idx = idx / "particles_index.json"
    data = (json.loads(p_idx.read_text(encoding="utf-8"))
            if p_idx.is_file()
            else {"total": 0, "categories": [], "particles": []})
    if not isinstance(data, dict) or not isinstance(
            data.get("particles"), list):
        raise ValueError("particles_index.json is not a catalog object")
    custom_p = idx / "particles_custom.json"
    if custom_p.is_file():
        try:
            ov = json.loads(custom_p.read_text(encoding="utf-8"))
            if not isinstance(ov, dict):
                raise ValueError("particles_custom.json is not an object")
            ov = project_scope.scoped_mapping(
                ov, project_scope.active_project_id())
            for particle in data["particles"]:
                if not isinstance(particle, dict):
                    continue
                name = particle.get("name")
                if name in ov and isinstance(ov[name], dict):
                    merged = {k: v for k, v in ov[name].items()
                              if k != project_scope.PROJECT_TAG}
                    particle.update(merged)
        except Exception as exc:
            data["custom_overrides_warning"] = (
                "Saved particle preview presets could not be loaded "
                f"({type(exc).__name__}: {exc}); showing the plain "
                "catalog without them. The preset file was not "
                "changed.")
    return data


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

        if path == "/api/sdk/manifest":
            self.send_json(v010_core_service.get_sdk_manifest(has_fast_cform=(FAST_CFORM_LIB is not None or FAST_CFORM_SO.is_file())))
            return

        if path == "/api/undo_state":
            self.send_json(v010_core_service.get_undo_history_state())
            return

        if path == "/api/projects":
            return self.send_json(project_service.list_projects())

        if path == "/api/settings/importable_mods":
            return self.send_json(settings_service.list_importable_mods())

        if path == "/api/settings":
            st = settings_service.load_settings()
            val = settings_service.validate_paths(
                st.get("anomaly_path", ""),
                st.get("mo2_path", ""),
                st.get("addons_input_path", ""),
                st.get("mods_output_path", ""),
            )
            vfs = db0_vfs.get_global_vfs()
            self.send_json({
                "ok": True,
                "settings": st,
                "validation": val,
                "vfs": {
                    "native_warnings": list(db0_vfs.NATIVE_WARNINGS),
                    "archives": vfs.total_archives,
                    "files": len(vfs.entries),
                    "scan_ms": vfs.scan_ms,
                },
            })
            return

        if path == "/api/qa_hold_until_done":
            if not self._qa_gate():
                return
            t0 = _boot_time.time()
            init_logs = v010_core_service.get_logs(since_id=0).get("logs", [])
            max_init_id = max((int(it.get("id", 0)) for it in init_logs), default=0)
            wait_sec = self.parse_float(qs, "wait", 35.0, min_value=0.0, max_value=60.0)
            if wait_sec is None:
                return
            only_timer = qs.get("timer_only", ["0"])[0] == "1"
            while _boot_time.time() - t0 < wait_sec:
                if not only_timer:
                    logs = v010_core_service.get_logs(since_id=max_init_id).get("logs", [])
                    if any("QA_AUTO_" in (it.get("msg_en") or "") for it in logs):
                        _boot_time.sleep(0.5)
                        break
                _boot_time.sleep(0.15)
            gif = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
            self.send_response(200)
            self.send_header("Content-Type", "image/gif")
            self.send_header("Content-Length", str(len(gif)))
            self.end_headers()
            try:
                self.wfile.write(gif)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return

        if path == "/api/console_logs":
            since_id = self.parse_int(qs, "since_id", 0, min_value=0)
            if since_id is None:
                return
            level_filter = qs.get("level", ["ALL"])[0]
            logs_payload = v010_core_service.get_logs(since_id=since_id, level_filter=level_filter)
            logs_payload['boot_id'] = SERVER_BOOT_ID
            self.send_json(logs_payload)
            return

        if path == "/api/autosave":
            proj = qs.get("project", ["default"])[0]
            st_data = v010_core_service.load_autosave_state(proj)
            self.send_json({
                "ok": True,
                "state": st_data,
                "undo_count": len(v010_core_service.UNDO_STACK),
                "redo_count": len(v010_core_service.REDO_STACK),
            })
            return

        if path == "/api/qa_hold":
            if not self._qa_gate():
                return
            import time
            time.sleep(25)
            self.send_response(204)
            self.end_headers()
            return

        if path == "/api/sdk07/overview":
            idx_p = ROOT / "index" / "sdk07_parity_index.json"
            if idx_p.is_file():
                self.send_json(json.loads(idx_p.read_text(encoding="utf-8")))
            else:
                self._unavailable("sdk07")
            return

        if path in ("/api/sdk07/inspect", "/api/sdk07/validate"):
            self._unavailable("sdk07")
            return

        if path == "/api/particles":
            # Paket AP: corrupt preset overrides surface as
            # custom_overrides_warning instead of silently
            # vanishing (see _particles_catalog_payload).
            self.send_json(_particles_catalog_payload())
            return

        if path.startswith("/api/hom_snd/"):
            self._unavailable("hom_snd_env")
            return

        if path.startswith("/api/smart_terrains/"):
            lvl = unquote(path.split("/api/smart_terrains/")[1]) or "l01_escape"
            if smart_terrain_waypoint_service:
                self.send_json(smart_terrain_waypoint_service.list_level_smart_terrains(lvl))
            else:
                self.send_json({"ok": False, "error": "smart_terrain_waypoint_service not loaded"}, 503)
            return

        if path == "/api/all_spawn/inspect":
            # Read-only all.spawn inspection (Paket B).  Compiling /
            # writing all.spawn stays unavailable (all_spawn_compiler).
            patrol_limit = self.parse_int(qs, "patrol_limit", 50,
                                          min_value=1, max_value=500)
            if patrol_limit is None:
                return
            self.send_service_json(spawn_data_service.inspect_all_spawn(
                patrol_query=qs.get("patrol_query", [""])[0],
                patrol_limit=patrol_limit))
            return

        if path == "/api/all_spawn/reference_registry":
            # Combined registry summary: all.spawn (smart/level) +
            # config index (npc/item/squad/task/dialog/string).
            self.send_service_json(
                spawn_data_service.combined_reference_registry()
                ["summary"])
            return

        if path == "/api/config_index":
            self.send_service_json(config_index_service.index_summary(
                config_index_service.config_index()))
            return

        if path.startswith("/api/level_transitions/"):
            lvl = unquote(path.split("/api/level_transitions/")[1])
            self.send_service_json(
                spawn_data_service.level_transitions(lvl))
            return

        if path.startswith("/api/parsed_spawns/"):
            lvl = unquote(path.split("/api/parsed_spawns/")[1])
            self.send_service_json(spawn_data_service.level_spawns(lvl))
            return

        if path == "/api/quests/item_templates":
            if quest_item_cloner_service:
                self.send_json(quest_item_cloner_service.get_vanilla_quest_item_templates())
            else:
                self.send_json({"ok": False, "error": "quest_item_cloner_service not loaded"}, 503)
            return

        if path == "/api/quests/custom_items":
            if quest_item_cloner_service and hasattr(quest_item_cloner_service, "list_custom_quest_items"):
                self.send_json(quest_item_cloner_service.list_custom_quest_items())
            else:
                self.send_json({"ok": False, "error": "quest_item_cloner_service not loaded"}, 503)
            return

        if path == "/api/quests/campaign_templates":
            if story_campaign_presets_service and hasattr(story_campaign_presets_service, "get_quest_campaign_templates"):
                self.send_json(story_campaign_presets_service.get_quest_campaign_templates())
            else:
                self.send_json({"ok": False, "error": "story_campaign_presets_service not loaded"}, 503)
            return

        if path == "/api/spawns/catalog":
            if spawn_catalog_service and hasattr(spawn_catalog_service, "get_verified_spawn_catalog"):
                cat = qs.get("category", [None])[0]
                q = qs.get("q", [""])[0]
                self.send_json(spawn_catalog_service.get_verified_spawn_catalog(category=cat, query=q))
            else:
                self.send_json({"ok": False, "error": "spawn_catalog_service not loaded"}, 503)
            return

        if path == "/api/quests/overview":
            t_data = quest_logic_service.parse_all_tm_tasks()
            dlgs = quest_logic_service.list_all_dialogs()
            tips = quest_logic_service.get_loadscreen_tips()
            camps = [{"file": k, "label": v["label"], "count": v["count"]} for k, v in t_data["campaigns"].items()]
            # B-03: say honestly when the base-game configs are not
            # mounted (only addon .db0 data), instead of empty lists
            # that look like a bug next to hardcoded UI counts.
            base_available = bool(camps or dlgs)
            self.send_json({
                "ok": True,
                "campaigns": camps,
                "total_tasks": len(t_data["tasks"]),
                "dialogs": dlgs[:250],
                "dialogs_returned": min(len(dlgs), 250),
                "total_dialogs": len(dlgs),
                "loadscreen_tips": tips,
                "base_data_available": base_available,
                "message_en": None if base_available else (
                    "No base-game quest/dialog configs found. "
                    "Set the Anomaly installation path in Settings "
                    "(addon-only data has no tm_*.ltx / dialogs*.xml)."
                ),
            })
            return

        if path == "/api/quests/graph":
            # Paket L: persisted whole quest/dialog graph of the
            # active project (found:false = none saved yet, corrupt
            # entries are an honest 409, never silently replaced).
            self.send_service_json(v010_core_service.load_graph_payload(
                qs.get("kind", ["quest"])[0],
                qs.get("graph_id", ["custom"])[0],
                project=qs.get("project", [None])[0]))
            return

        if path.startswith("/api/quests/campaign/"):
            fname = unquote(path.split("/api/quests/campaign/")[1])
            self.send_service_json(quest_logic_service.build_campaign_graph(fname))
            return

        if path.startswith("/api/quests/dialog/"):
            did = unquote(path.split("/api/quests/dialog/")[1])
            self.send_service_json(quest_logic_service.get_dialog_graph(did))
            return

        if path.startswith("/api/quests/download_mod/"):
            zname = sanitize_component(Path(unquote(path.split("/api/quests/download_mod/")[1])).name)
            zpath = ROOT / "exports" / zname
            if zpath.is_file():
                raw = zpath.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{zname}"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_json({"ok": False, "error": "Archive not found"}, 404)
            return

        if path.startswith("/api/eden/"):
            lvl = unquote(path.split("/api/eden/")[1])
            self.send_json(quest_logic_service.get_eden_campaign(lvl))
            return

        if path == "/api/loadscreen_tips":
            self.send_json({"tips": quest_logic_service.get_loadscreen_tips()})
            return

        if path == "/api/overview":
            gm_file = INDEX_DIR / "gamemtl_materials.json"
            gamemtl = json.loads(gm_file.read_text(encoding="utf-8")) if gm_file.is_file() else {}
            merged_levels = merged_levels_summary()
            self.send_json({
                "levels": merged_levels,
                "levels_by_addon": {"anomaly153": merged_levels},
                "spawns_summary": SPAWNS_SUMMARY,
                "ogf_count": len(OGF_FILES),
                "ltx_count": len(LTX_FILES),
                "addons": get_addons_status(),
                "materials": gamemtl,
            })
            return

        if path == "/api/addons":
            self.send_json({"addons": get_addons_status()})
            return

        if path.startswith("/api/terrain_textures/"):
            lvl = unquote(path[len("/api/terrain_textures/"):])
            tex_set = terrain_texture_set(lvl)
            if not tex_set:
                self.send_json(
                    {"error": f"No terrain base texture for {lvl}"}, 404)
                return
            self.send_json(tex_set)
            return

        if path.startswith("/api/texture/"):
            tex_rel = unquote(path[len("/api/texture/"):])
            level_name = qs.get("level", [None])[0]
            if tex_rel == "terrain_splat":
                res = build_level_terrain_splat_png(level_name or "l01_escape")
            elif tex_rel == "level_geom_atlas":
                # Paket E: multi-page atlas; ?page=N selects the
                # 256-texture slice (invalid pages 404 honestly).
                try:
                    atlas_page = int(qs.get("page", ["0"])[0])
                except (TypeError, ValueError):
                    atlas_page = -1
                res = build_level_geom_atlas_png(level_name or "l01_escape", page=atlas_page)
            else:
                res = load_texture_bytes(tex_rel, level_name)
            if not res:
                self.send_json({"error": f"Texture not found: {tex_rel}"}, 404)
                return
            data, mime = res
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            if tex_rel == "level_geom_atlas":
                # Honest missing-texture accounting for the UI:
                # checker tiles in the atlas are counted, not hidden.
                _stats = MEM_LEVEL_GEOM_TEX_STATS.get(
                    level_name or "l01_escape") or {}
                self.send_header(
                    "X-Studio-Atlas",
                    f"missing={_stats.get('atlas_missing', 0)}"
                    f";built={_stats.get('atlas_tiles_built', 0)}"
                    f";page={atlas_page}")
            self.end_headers()
            self.wfile.write(data)
            return

        if path.startswith("/api/level_geom/"):
            lvl = unquote(path[len("/api/level_geom/"):])
            payload = load_level_geom_binary_payload(lvl)
            if not payload:
                self.send_json({"error": f"level.geom not found for {lvl}"}, 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(payload)))
            # Honest atlas-cap accounting (Paket D/E): textures
            # beyond the multi-page atlas cap are dropped with
            # their geometry; the UI must be able to say so.
            tex_stats = MEM_LEVEL_GEOM_TEX_STATS.get(lvl) or {}
            if tex_stats:
                self.send_header(
                    "X-Studio-Geom-Textures",
                    f"kept={tex_stats.get('textures_kept', 0)}"
                    f";total={tex_stats.get('textures_total', 0)}"
                    f";dropped={tex_stats.get('textures_dropped', 0)}"
                    f";dropped_indices={tex_stats.get('dropped_indices', 0)}"
                    f";pages={tex_stats.get('atlas_pages', 1)}",
                )
            self.end_headers()
            self.wfile.write(payload)
            return

        if path.startswith("/api/level_spawns/"):
            lvl = unquote(path.split("/api/level_spawns/")[1])
            file_key = sanitize_component(lvl.replace(":", "_"), fallback="level")
            sp_cache = safe_join(SPAWNS_CACHE_DIR, f"{file_key}_spawns.json")
            sp_base = safe_join(SPAWNS_PARSED_DIR, f"{file_key}_spawns.json")
            # Project scope (Phase 1.6): the active project's spawn
            # file wins; the legacy global cache only counts when it
            # is unclaimed or claimed by this project.
            active_project = project_scope.active_project_id()
            sp_project = _project_spawns_file(file_key, active_project)
            legacy_claim, legacy_claim_corrupt = _legacy_spawn_claim(file_key)
            legacy_claim_warning = None
            if legacy_claim_corrupt is not None:
                legacy_claim_warning = (
                    f"Legacy spawn cache for {lvl} excluded: its "
                    f"project claim file is corrupt "
                    f"({legacy_claim_corrupt}), so its owner is "
                    "unknown; fix or remove the claim file to use it")
            spawn_candidates = [sp_project]
            if legacy_claim_corrupt is None and (
                    legacy_claim is None or legacy_claim == active_project):
                spawn_candidates.append(sp_cache)
            # Paket AT (QA find): without index/spawns_parsed,
            # SPAWNS_PARSED_DIR falls back to the cache dir, so
            # sp_base IS the legacy cache file -- appending it
            # unconditionally bypassed the claim check entirely
            # (foreign/corrupt-claim spawns served anyway).
            if os.path.abspath(sp_base) != os.path.abspath(sp_cache):
                spawn_candidates.append(sp_base)
            pt_cache = safe_join(SPAWNS_CACHE_DIR, f"{file_key}_patrols.json")
            pt_file = pt_cache if pt_cache.is_file() else safe_join(SPAWNS_PARSED_DIR, f"{file_key}_patrols.json")
            cache_key = None
            try:
                key_parts = []
                claim_meta = safe_join(
                    SPAWNS_CACHE_DIR, f"{file_key}_spawns.meta.json")
                for cand in spawn_candidates + [pt_file, claim_meta]:
                    try:
                        stat = cand.stat()
                        key_parts.append((str(cand), stat.st_mtime_ns, stat.st_size))
                    except OSError:
                        key_parts.append((str(cand), None, None))
                cache_key = (lvl, active_project, qs.get("source", [""])[0],
                             tuple(key_parts))
                cached_body = _SPAWN_RESPONSE_CACHE.get(cache_key)
                if cached_body is not None:
                    self.send_json_bytes(cached_body)
                    return
            except Exception:
                cache_key = None
            spawns = []
            with _SPAWN_WRITE_LOCK:
                for cand in spawn_candidates:
                    if cand.is_file():
                        try:
                            loaded = json.loads(cand.read_text(encoding="utf-8"))
                        except Exception:
                            if cand is not sp_base:
                                # Corrupt user cache must not silently fall
                                # back to the base file (deleted spawns
                                # would resurrect). Report honestly.
                                self.send_json({"ok": False, "code": "SPAWN_CACHE_CORRUPT",
                                                "error": f"Spawn cache for {lvl} is corrupt; "
                                                         "fix or delete it instead of silently "
                                                         "restoring base spawns"}, 500)
                                return
                            continue
                        if isinstance(loaded, list):
                            # Cache wins even when empty: [] means the user
                            # deleted all spawns for this level (B01).
                            spawns = loaded
                            break
                try:
                    patrols = json.loads(pt_file.read_text(encoding="utf-8")) if pt_file.is_file() else []
                except Exception:
                    self.send_json({"ok": False, "code": "PATROL_CACHE_CORRUPT",
                                    "error": f"Patrol data for {lvl} is corrupt"}, 500)
                    return
            if isinstance(patrols, dict):
                patrols = list(patrols.values())
            payload = {"level": lvl, "spawns": spawns, "patrols": patrols}
            if legacy_claim_warning:
                payload["legacy_spawn_claim_warning"] = legacy_claim_warning
                payload["warning"] = legacy_claim_warning
            has_cache_file = any(cand.is_file()
                                 for cand in spawn_candidates)
            if not has_cache_file or qs.get("source", [""])[0] == "parsed":
                # No user/project spawn cache: serve the real parsed
                # all.spawn/level.spawn entities (read-only, Paket B)
                # instead of an empty list.  A cache file -- including
                # an intentionally empty one (B01) -- always wins
                # unless ?source=parsed explicitly asks for the
                # parsed view.  Parse failures stay honest errors in
                # the payload warning, never a fake empty success.
                parsed = spawn_data_service.level_spawns(lvl)
                if parsed.get("ok"):
                    payload["spawns"] = parsed["spawns"]
                    if not patrols:
                        payload["patrols"] = parsed["patrols"]
                    payload["spawns_source"] = "parsed_spawn_files"
                    payload["parsed_sources"] = parsed["sources"]
                    payload["level_changers"] = parsed["level_changers"]
                    payload["section_counts"] = parsed["section_counts"]
                    payload["read_only"] = True
                    _warns = list(parsed["warnings"])
                    if legacy_claim_warning:
                        _warns.append(legacy_claim_warning)
                    if _warns:
                        payload["warning"] = "; ".join(_warns)
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_json_bytes(body)
                    return
                payload["spawns_source"] = "none"
                payload["warning"] = (
                    f"No spawn data for {lvl}: "
                    f"{parsed.get('error', 'unknown error')}"
                )
                if legacy_claim_warning:
                    payload["warning"] += f"; {legacy_claim_warning}"
                if parsed.get("level_spawn_error"):
                    payload["warning"] += (
                        f" (level.spawn: {parsed['level_spawn_error']})")
            else:
                payload["spawns_source"] = "parsed_cache"
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if cache_key is not None:
                if len(_SPAWN_RESPONSE_CACHE) >= 64:
                    _SPAWN_RESPONSE_CACHE.clear()
                _SPAWN_RESPONSE_CACHE[cache_key] = body
            self.send_json_bytes(body)
            return

        if path.startswith("/api/level_details/"):
            lvl = unquote(path.split("/api/level_details/")[1])
            max_inst = self.parse_int(qs, "max_instances", 22000, min_value=1, max_value=1000000)
            if max_inst is None:
                return
            if level_details_grass_service:
                self.send_json(level_details_grass_service.load_level_details_grass(lvl, max_instances=max_inst))
            else:
                self.send_json({"ok": False, "error": "level_details_grass_service not loaded"}, 503)
            return

        if path.startswith("/api/level_ai/"):
            lvl = unquote(path.split("/api/level_ai/")[1])
            addon_id = qs.get("addon", [None])[0]
            max_nodes = self.parse_int(qs, "max_nodes", 25000, min_value=1, max_value=1000000)
            if max_nodes is None:
                return
            ai_payload = load_ai_point_cloud(lvl, max_nodes=max_nodes, addon_id=addon_id)
            # Error body with HTTP 200 was a fake-ok; frontend already
            # treats non-ok AI responses as "no AI overlay".
            self.send_json(ai_payload, status=404 if "error" in ai_payload else 200)
            return

        if path.startswith("/api/nearest_ai_node/"):
            lvl = unquote(path.split("/api/nearest_ai_node/")[1])
            addon_id = qs.get("addon", [None])[0]
            qx = self.parse_float(qs, "x", 0.0)
            if qx is None:
                return
            qy = self.parse_float(qs, "y", 0.0)
            if qy is None:
                return
            qz = self.parse_float(qs, "z", 0.0)
            if qz is None:
                return
            res = find_nearest_ai_node(lvl, qx, qy, qz, addon_id=addon_id)
            self.send_json(res, status=404 if "error" in res else 200)
            return

        if path.startswith("/api/level_cform_bin/"):
            lvl = unquote(path.split("/api/level_cform_bin/")[1])
            payload = load_cform_binary_payload(lvl)
            if payload is None:
                self.send_json({"error": f"Failed to load binary cform for {lvl}"}, 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/ogf_list":
            q = qs.get("q", [""])[0].lower()
            limit = self.parse_int(qs, "limit", 300, max_value=50000)
            if limit is None:
                return
            if limit <= 0:
                limit = 300
            all_matches = [f for f in OGF_FILES if q in f.lower()]
            matches = all_matches[:limit]
            self.send_json({
                "total": len(all_matches),
                "matches": matches,
                "returned": len(matches),
                "limit": limit,
                "truncated": len(all_matches) > len(matches),
            })
            return

        if path.startswith("/api/ogf/"):
            rel = unquote(path[len("/api/ogf/"):])
            lvl = qs.get("level", [None])[0]
            self.send_json(load_ogf_mesh(rel, level_name=lvl))
            return

        if path == "/api/ltx_list":
            q = qs.get("q", [""])[0].lower()
            limit = self.parse_int(qs, "limit", 300, max_value=50000)
            if limit is None:
                return
            if limit <= 0:
                limit = 300
            all_matches = [f for f in LTX_FILES if q in f.lower()]
            matches = all_matches[:limit]
            self.send_json({
                "total": len(all_matches),
                "matches": matches,
                "returned": len(matches),
                "limit": limit,
                "truncated": len(all_matches) > len(matches),
            })
            return

        if path == "/api/ltx_overrides":
            # Paket U: what the LTX editor saved into the active
            # project (and what the export will ship).
            import export_bundle
            active_project = project_scope.active_project_id()
            collected = export_bundle.collect_ltx_overrides(
                ROOT, active_project)
            self.send_json({
                "ok": not collected["errors"],
                "project": active_project,
                "count": len(collected["files"]),
                "files": [{k: f[k] for k in
                           ("path", "export_path", "bytes",
                            "has_original")}
                          for f in collected["files"]],
                "errors": collected["errors"],
                # Paket W: trash/originals grow without rotation
                # by design (nothing auto-deleted); report the
                # sizes so the growth is visible, not silent.
                "storage": export_bundle.ltx_override_storage(
                    ROOT, active_project),
            })
            return

        if path == "/api/ltx_overrides/diff":
            # Paket W: unified diff of one override against its
            # pre-edit snapshot.  Legacy overrides without a
            # snapshot return diff_available=false with the reason
            # (200 -- the override exists, only the original is
            # missing); a missing override is an honest 404.
            import export_bundle
            rel = (qs.get("path", [""])[0] or "").strip()
            if not rel:
                self.send_json(
                    {"ok": False, "code": "BAD_REQUEST",
                     "error": "'path' query parameter is required"},
                    400)
                return
            active_project = project_scope.active_project_id()
            try:
                result = export_bundle.ltx_override_diff(
                    ROOT, active_project, rel)
            except export_bundle.LtxOverrideNotFound as exc:
                self.send_json(
                    {"ok": False, "code": "LTX_OVERRIDE_NOT_FOUND",
                     "error": str(exc)}, 404)
                return
            except (ValueError, PathTraversalError) as exc:
                self.send_json(
                    {"ok": False, "code": "INVALID_LTX_PATH",
                     "error": str(exc)}, 400)
                return
            result["ok"] = True
            self.send_json(result)
            return

        if path.startswith("/api/ltx/"):
            rel = unquote(path[len("/api/ltx/"):])
            try:
                ltx_path = safe_join(UNPACKED_DIR / "configs", rel)
            except PathTraversalError:
                self.send_json(
                    {"ok": False, "code": "INVALID_LTX_PATH",
                     "error": f"Invalid LTX path: {rel}"}, 400)
                return
            # Paket U: a saved project override is the user's latest
            # edit and wins over the mount cache (which a mount
            # refresh may reset); say which source served the file.
            import export_bundle
            active_project = project_scope.active_project_id()
            override = export_bundle.load_ltx_override(
                ROOT, active_project, rel)
            if override is not None:
                self.send_json({
                    "path": rel,
                    "content": override.decode("cp1251", "replace"),
                    "source": "project_override",
                    "project": active_project,
                    "export_path": f"gamedata/configs/{rel}",
                })
                return
            if not ltx_path.is_file():
                # B-02: the path is fine, the file is simply not in the
                # mounted data (e.g. base-game LTX without a base
                # installation) -- say that instead of "invalid path".
                self.send_json(
                    {"ok": False, "code": "LTX_NOT_FOUND",
                     "error": f"LTX file not found in mounted data: {rel} "
                              "(base-game file? set the Anomaly path in Settings)"},
                    404)
                return
            content = ltx_path.read_bytes().decode("cp1251", "replace")
            self.send_json({"path": rel, "content": content,
                            "source": "mounted"})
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

        if path == "/api/sdk/hot_reload":
            self.send_json(v010_core_service.perform_hot_reload())
            return

        if path == "/api/quests/graph":
            # Paket L: persist the whole authoring graph (kinds,
            # positions, typed wires, provenance) per project.
            self.send_service_json(
                v010_core_service.save_graph_payload(body))
            return

        if path == "/api/quests/graph/reset":
            # Paket M: explicitly remove one persisted graph (confirm
            # required, .bak + backend undo) so the fresh config
            # graph loads again instead of the saved author graph.
            self.send_service_json(
                v010_core_service.reset_graph_payload(body))
            return

        if path == "/api/quests/validate_graph":
            # Paket H: enrich with the cross-level all.spawn
            # reference registry unless the caller supplied its own
            # registry or opted out (use_spawn_registry: false).
            body = spawn_data_service.enrich_validation_payload(body)
            self.send_json(v010_core_service.validate_quest_or_dialog_graph(body))
            return

        if path == "/api/qa_browser_report":
            if not self._qa_gate():
                return
            Path("/tmp/studio_qa_browser_report.json").write_text(json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8")
            return self.send_json({"ok": True})
        if path == "/api/console_logs/exec":
            if not self._qa_gate():
                return
            res = v010_core_service.execute_debug_console_command(body.get("command", ""))
            self.send_json(res, 200 if res.get("ok") else 400)
            return

        if path == "/api/settings/list_dirs":
            return self.send_service_json(settings_service.list_filesystem_dirs(body.get("path", "")))

        if path == "/api/settings/browse_dir":
            return self.send_service_json(settings_service.browse_directory_dialog(body.get("title", "Select Directory"), body.get("initial_dir", "")))

        if path == "/api/settings/import_mod":
            return self.send_service_json(settings_service.import_mod_into_project(body))

        if path == "/api/settings":
            res_save = settings_service.save_settings(body)
            saved = res_save.get("settings", {})
            val = res_save.get("validation", {})
            if not res_save.get("ok", True):
                # Rejected settings (e.g. system-directory target):
                # do not reload the VFS or pretend paths changed.
                self.send_json({
                    "ok": False,
                    "code": res_save.get("code", "SETTINGS_REJECTED"),
                    "error": res_save.get("error", "Settings rejected"),
                    "settings": saved,
                }, 400)
                return
            # reload_global_vfs rebuilds the index once and then runs
            # the central cache invalidation (B17).
            vfs = db0_vfs.reload_global_vfs(
                saved.get("anomaly_path", ""), saved.get("mo2_path", ""))
            v010_core_service.append_log(
                "INFO",
                f"Updated Studio paths: anomaly={saved.get('anomaly_path')} ({vfs.total_archives} .db0 archives), mo2={saved.get('mo2_path')}",
                f"Обновлены пути Studio: anomaly={saved.get('anomaly_path')} ({vfs.total_archives} архивов .db0), mo2={saved.get('mo2_path')}",
                category="settings",
            )
            self.send_json({
                "ok": bool(res_save.get("ok", True)),
                "settings": saved,
                "validation": val,
                "warnings": res_save.get("warnings", []),
                "vfs": {
                    "archives": vfs.total_archives,
                    "files": len(vfs.entries),
                    "scan_ms": vfs.scan_ms,
                },
            })
            return

        if path == "/api/console_logs/clear":
            self.send_json(v010_core_service.clear_logs())
            return

        if path in ("/api/console_logs/append", "/api/console/log"):
            entry = v010_core_service.append_log(
                body.get("level", "INFO"),
                body.get("msg_en", ""),
                body.get("msg_ru", ""),
                category=body.get("category") or body.get("source", "ui"),
                details=body.get("details"),
            )
            self.send_json({"ok": True, "entry": entry})
            return

        if path == "/api/autosave":
            res = v010_core_service.save_autosave_payload(body)
            self.send_service_json(res)
            return

        if path == "/api/undo":
            res = v010_core_service.perform_undo()
            self.send_json(res, 200 if res.get("ok") else 400)
            return

        if path == "/api/redo":
            res = v010_core_service.perform_redo()
            self.send_json(res, 200 if res.get("ok") else 400)
            return

        if path == "/api/placement/action":
            res = v010_core_service.handle_placement_action(body, find_nearest_ai_fn=find_nearest_ai_node)
            self.send_json(res, 200 if res.get("ok") else 404 if res.get("code") == "OBJ_NOT_FOUND" else 400)
            return

        if path == "/api/spawn_load_check":
            res = v010_core_service.run_spawn_and_load_check(body, quest_logic_mod=quest_logic_service)
            self.send_service_json(res)
            return

        if path == "/api/projects/create":
            return self.send_service_json(project_service.create_project(body))

        if path == "/api/projects/switch":
            return self.send_service_json(project_service.switch_project(body))

        if path == "/api/projects/save":
            return self.send_service_json(project_service.save_project_and_snapshot(body))

        if path == "/api/projects/generate_lua_spawns":
            return self.send_service_json(project_service.generate_lua_spawn_script(body.get("project_id"), write_to_disk=True))

        if path == "/api/projects/simulate_lua_spawns":
            return self.send_service_json(project_service.simulate_lua_spawn_script(body.get("project_id")))

        if path == "/api/export_db0":
            res = v010_core_service.export_project_to_db0(body)
            self.send_json(
                res, 200 if res.get("ok")
                else int(res.get("http_status") or 400))
            return

        if path == "/api/save_particle":
            pname = body.get("name", "")
            if not isinstance(pname, str) or not pname.strip():
                self.send_json({"ok": False, "code": "BAD_REQUEST",
                                "error": "Particle 'name' is required"}, 400)
                return
            pname = pname.strip()
            custom_p = INDEX_DIR / "particles_custom.json"
            with _SPAWN_WRITE_LOCK:
                try:
                    ov = json.loads(custom_p.read_text(encoding="utf-8")) if custom_p.is_file() else {}
                except Exception:
                    self.send_json({"ok": False, "code": "PARTICLE_STORE_CORRUPT",
                                    "error": "particles_custom.json is corrupt; refusing to overwrite it"}, 500)
                    return
                if not isinstance(ov, dict):
                    self.send_json({"ok": False, "code": "PARTICLE_STORE_CORRUPT",
                                    "error": "particles_custom.json is not an object; refusing to overwrite it"}, 500)
                    return
                active_project = project_scope.active_project_id()
                if any(isinstance(v, dict)
                       and project_scope.entry_project(v) is None
                       for v in ov.values()):
                    project_scope.backup_before_migration(custom_p)
                    project_scope.migrate_legacy_entries(
                        ov.values(), active_project)
                stored_particle = dict(body)
                stored_particle[project_scope.PROJECT_TAG] = active_project
                ov[pname] = stored_particle
                custom_p.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_text(custom_p, json.dumps(ov, indent=2, ensure_ascii=False), backup=True)
            self.send_json({"ok": True, "name": pname})
            return

        if path == "/api/navmesh/edit":
            self._unavailable("xrai_navmesh")
            return

        if path == "/api/map/place_static_prop":
            self._unavailable("static_prop_placer")
            return

        if path == "/api/map/generate_smart_terrain":
            if smart_terrain_waypoint_service:
                self.send_service_json(smart_terrain_waypoint_service.generate_smart_terrain_and_waypoints(body))
            else:
                self.send_json({"ok": False, "error": "smart_terrain_waypoint_service not loaded"}, 503)
            return

        if path == "/api/map/patch_hom":
            self._unavailable("hom_snd_env")
            return

        if path == "/api/ogf/import_custom":
            import base64
            rel_name = (body.get("rel_path") or body.get("filename") or "dynamics/equipments/quest/custom_item.ogf").replace("\\", "/").strip("/")
            if not rel_name.lower().endswith(".ogf"):
                rel_name += ".ogf"
            b64_data = body.get("base64_data", "")
            try:
                raw_bytes = base64.b64decode(b64_data, validate=True) if b64_data else b""
            except Exception:
                self.send_json({"ok": False, "error": "Invalid base64 payload"}, 400)
                return
            if len(raw_bytes) < 24:
                self.send_json({"ok": False, "error": "Invalid or empty .ogf file payload"}, 400)
                return
            try:
                dst_vfs = safe_join(UNPACKED_DIR / "meshes", rel_name)
                dst_cust = safe_join(STUDIO_DIR / "exports" / "custom_meshes", rel_name)
            except PathTraversalError:
                self.send_json({"ok": False, "error": "Invalid rel_path"}, 400)
                return
            dst_vfs.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dst_vfs, raw_bytes, backup=True)
            dst_cust.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dst_cust, raw_bytes, backup=True)
            if rel_name not in OGF_FILES:
                OGF_FILES.insert(0, rel_name)
            mesh_info = load_ogf_mesh(rel_name)
            self.send_json({
                "ok": "error" not in mesh_info,
                "rel_path": rel_name,
                "size_bytes": len(raw_bytes),
                "vertex_count": mesh_info.get("vertex_count", 0),
                "face_count": mesh_info.get("face_count", 0),
                "textures": mesh_info.get("textures", []),
            })
            return

        if path == "/api/ogf/patch_binary":
            self._unavailable("ogf_actor_editor")
            return

        if path == "/api/textures/generate_thm":
            self._unavailable("dds_thm_pipeline")
            return

        if path == "/api/sdk07/compile_ppe":
            self._unavailable("xr_binary_compiler")
            return

        if path == "/api/quests/typecheck":
            if xray_typechecker_service:
                lvl = body.get("level") or body.get("level_name") or "l01_escape"
                gdir = body.get("gamedata_dir")
                if not gdir:
                    exp_root = STUDIO_DIR / "exports"
                    cand_dirs = sorted([d / "gamedata" for d in exp_root.iterdir() if d.is_dir() and (d / "gamedata").is_dir()], key=lambda p: p.stat().st_mtime, reverse=True) if exp_root.is_dir() else []
                    lvl_match = [p for p in cand_dirs if lvl in p.parent.name]
                    gdir = str(lvl_match[0] if lvl_match else (cand_dirs[0] if cand_dirs else (exp_root / "gamedata")))
                self.send_json(xray_typechecker_service.run_xray_mod_typechecker(gdir, lvl))
            else:
                self.send_json({"ok": False, "error": "xray_typechecker_service not loaded"}, 503)
            return

        if path == "/api/quests/clone_item":
            if quest_item_cloner_service:
                if "new_section" in body and "section_id" not in body:
                    body["section_id"] = body["new_section"]
                bsec = body.get("base_section") or body.get("template_id") or "device_pda_1"
                if "template_id" not in body:
                    body["template_id"] = bsec
                if "inv_name" in body and "name_en" not in body:
                    body["name_en"] = body["inv_name"]
                    body["name_de"] = body["inv_name"]
                if "description" in body and "descr_en" not in body:
                    body["descr_en"] = body["description"]
                    body["descr_de"] = body["description"]
                res = quest_item_cloner_service.clone_quest_item_to_ltx(body)
                status = (400 if isinstance(res, dict)
                          and res.get("code") == "INVALID_INPUT" else 200)
                self.send_json(res, status)
            else:
                self.send_json({"ok": False, "error": "quest_item_cloner_service not loaded"}, 503)
            return

        if path == "/api/landscape/patch_5layers":
            self._unavailable("level_5layer_patcher")
            return

        if path == "/api/lua/optimize":
            self._unavailable("alao_lua_optimizer")
            return

        if path == "/api/navmesh/verify_region":
            self._unavailable("navmesh_cform_sync")
            return

        if path == "/api/quests/instantiate_template":
            if story_campaign_presets_service and hasattr(story_campaign_presets_service, "instantiate_quest_template"):
                self.send_service_json(story_campaign_presets_service.instantiate_quest_template(body))
            else:
                self.send_json({"ok": False, "error": "story_campaign_presets_service not loaded"}, 503)
            return

        if path in ("/api/quests/save_template", "/api/quest_templates/save_custom"):
            if story_campaign_presets_service and hasattr(story_campaign_presets_service, "save_custom_template"):
                self.send_json(story_campaign_presets_service.save_custom_template(body))
            else:
                self.send_json({"ok": False, "error": "story_campaign_presets_service not loaded"}, 503)
            return

        if path == "/api/quests/save_node":
            self.send_service_json(quest_logic_service.save_quest_and_text(body))
            return

        if path == "/api/quests/save":
            # Dialog-phrase inspector (studio_pro_tabs.js) posts the whole
            # dialog node; map it onto the existing save path instead of
            # 404ing (B03).  Require an identity so an empty payload can
            # never report a fake success.
            if not any(isinstance(body.get(k), str) and body.get(k).strip()
                       for k in ("task_id", "title_id", "descr_id")):
                self.send_json({"ok": False, "code": "BAD_REQUEST",
                                "error": "Dialog/quest save needs task_id, title_id or descr_id"}, 400)
                return
            res = quest_logic_service.save_quest_and_text(body)
            if not isinstance(res, dict):
                res = {"ok": False, "error": "Save handler returned no result"}
            self.send_json(res, 200 if res.get("ok") else 400)
            return

        if path == "/api/quests/export_mod":
            # Paket R audit: failures used to return HTTP 200 with
            # ok:false; report the honest status like export_db0.
            res = quest_logic_service.build_moddb_addon_zip(body)
            self.send_json(
                res, 200 if res.get("ok")
                else int(res.get("http_status") or 400))
            return

        if path == "/api/landscape/fetch_opentopomap":
            self._unavailable("landscape")
            return

        if path == "/api/landscape/import_heightmap":
            self._unavailable("landscape")
            return

        if path == "/api/landscape/preset":
            self._unavailable("landscape")
            return

        if path == "/api/landscape/compile_cform":
            self._unavailable("landscape")
            return

        if path == "/api/eden/save":
            self.send_json(quest_logic_service.save_eden_campaign(body))
            return

        if path == "/api/save_loadscreen_tip":
            self.send_service_json(quest_logic_service.save_loadscreen_tip(body))
            return

        if path == "/api/save_ltx":
            rel = body.get("path", "")
            content = body.get("content", "")
            if not isinstance(rel, str) or not isinstance(content, str):
                self.send_json(
                    {"ok": False, "code": "BAD_REQUEST",
                     "error": "'path' and 'content' must be strings"}, 400)
                return
            if not rel.lower().endswith(".ltx"):
                self.send_json(
                    {"ok": False, "code": "INVALID_LTX_PATH",
                     "error": "Only .ltx files can be saved here"}, 400)
                return
            try:
                ltx_path = safe_join(UNPACKED_DIR / "configs", rel)
            except PathTraversalError:
                self.send_json(
                    {"ok": False, "code": "INVALID_LTX_PATH",
                     "error": "Invalid path"}, 400)
                return
            # Paket U: the durable copy is the project override
            # (projects/<id>/ltx_overrides/configs/<rel>) -- that is
            # what the .db0/MO2 export ships.  The mount-cache copy
            # stays for the editor; the config index reads the
            # override directly (Paket X) and is cleared below,
            # but a save that only reached the cache used to vanish
            # from the export silently.  Project first, honest error
            # if either write fails.
            import export_bundle
            active_project = project_scope.active_project_id()
            data = content.encode("cp1251", "replace")
            try:
                with _SPAWN_WRITE_LOCK:
                    # Paket V: on the first save for this path the
                    # mount cache still holds the pre-edit original;
                    # snapshot it so deleting the override can
                    # restore the cache exactly.  Later saves must
                    # not pass it (cache then holds the edit).
                    original = None
                    if export_bundle.load_ltx_override(
                            ROOT, active_project, rel) is None \
                            and ltx_path.is_file() \
                            and not ltx_path.is_symlink():
                        original = ltx_path.read_bytes()
                    saved = export_bundle.save_ltx_override(
                        ROOT, active_project, rel, data,
                        original=original)
            except (ValueError, PathTraversalError) as exc:
                self.send_json(
                    {"ok": False, "code": "INVALID_LTX_PATH",
                     "error": str(exc)}, 400)
                return
            except OSError as exc:
                self.send_json(
                    {"ok": False, "code": "LTX_SAVE_FAILED",
                     "error": f"LTX save failed: {exc}"}, 500)
                return
            # N-3: the durable project override is already saved.  The
            # mount cache is only the editor copy; if that second write
            # fails, report the partial state honestly instead of
            # answering 500 as if nothing had been persisted.
            cache_synced = True
            cache_error = None
            try:
                ltx_path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(ltx_path, data, backup=True)
            except OSError as exc:
                cache_synced = False
                cache_error = str(exc)
                logging.getLogger(__name__).warning(
                    "LTX override saved to project, but mount cache sync "
                    "failed for %s: %s", rel, exc)
            # Paket X: the config index now reads overrides, so a
            # save must drop the cached index (reference validation
            # would otherwise keep judging the pre-edit configs).
            config_index_service.clear_cache()
            response = {
                "ok": True, "path": rel, "bytes": saved["bytes"],
                "project": active_project,
                "export_path": saved["export_path"],
                "stored_in_project": True,
                "cache_synced": cache_synced,
            }
            if cache_error is not None:
                response["cache_error"] = cache_error
                response["warning"] = (
                    "Saved to the project override, but the mount cache "
                    f"could not be updated: {cache_error}")
            self.send_json(response)
            return

        if path in ("/api/ltx_overrides/delete",
                    "/api/ltx_overrides/restore"):
            # Paket V: override list management.  Delete is a
            # soft-delete into the project trash (Undo via token,
            # nothing unlinked); the mount cache is restored from
            # the pre-edit snapshot when one exists, and the
            # response says honestly when it does not (legacy
            # overrides from before Paket V) instead of pretending
            # the edit vanished everywhere.
            import export_bundle
            rel = body.get("path", "")
            if not isinstance(rel, str) or not rel.strip():
                self.send_json(
                    {"ok": False, "code": "BAD_REQUEST",
                     "error": "'path' is required"}, 400)
                return
            rel = rel.strip()
            try:
                ltx_path = safe_join(UNPACKED_DIR / "configs", rel)
            except PathTraversalError:
                self.send_json(
                    {"ok": False, "code": "INVALID_LTX_PATH",
                     "error": "Invalid path"}, 400)
                return
            active_project = project_scope.active_project_id()
            try:
                with _SPAWN_WRITE_LOCK:
                    if path.endswith("/delete"):
                        result = export_bundle.delete_ltx_override(
                            ROOT, active_project, rel)
                        original = export_bundle.load_ltx_original(
                            ROOT, active_project, rel)
                        if original is not None:
                            ltx_path.parent.mkdir(
                                parents=True, exist_ok=True)
                            atomic_write_bytes(
                                ltx_path, original, backup=True)
                            result["cache_restored"] = True
                            result["message"] = (
                                "Override moved to project trash; "
                                "mount cache restored to the "
                                "pre-edit original. Undo restores "
                                "the override.")
                        else:
                            result["cache_restored"] = False
                            result["message"] = (
                                "Override moved to project trash "
                                "and will no longer be exported. "
                                "No pre-edit snapshot exists for "
                                "this legacy override, so the mount "
                                "cache still shows the edit until "
                                "the next remount. Undo restores "
                                "the override.")
                    else:
                        token = body.get("trash_token", "")
                        if not isinstance(token, str):
                            self.send_json(
                                {"ok": False, "code": "BAD_REQUEST",
                                 "error": "'trash_token' must be a "
                                          "string"}, 400)
                            return
                        result = export_bundle.restore_ltx_override(
                            ROOT, active_project, rel, token)
                        content = export_bundle.load_ltx_override(
                            ROOT, active_project, rel)
                        if content is not None:
                            ltx_path.parent.mkdir(
                                parents=True, exist_ok=True)
                            atomic_write_bytes(
                                ltx_path, content, backup=True)
                        result["cache_restored"] = content is not None
                        result["message"] = (
                            "Override restored from project trash; "
                            "it will be exported again.")
            except export_bundle.LtxOverrideNotFound as exc:
                self.send_json(
                    {"ok": False, "code": "LTX_OVERRIDE_NOT_FOUND",
                     "error": str(exc)}, 404)
                return
            except export_bundle.LtxOverrideConflict as exc:
                self.send_json(
                    {"ok": False, "code": "LTX_OVERRIDE_CONFLICT",
                     "error": str(exc)}, 409)
                return
            except (ValueError, PathTraversalError) as exc:
                self.send_json(
                    {"ok": False, "code": "INVALID_LTX_PATH",
                     "error": str(exc)}, 400)
                return
            except OSError as exc:
                self.send_json(
                    {"ok": False, "code": "LTX_OVERRIDE_FAILED",
                     "error": f"LTX override operation failed: {exc}"},
                    500)
                return
            # Paket X: delete/restore changes what the config
            # index must see (override gone/back) -- drop it.
            config_index_service.clear_cache()
            result["ok"] = True
            self.send_json(result)
            return

        if path == "/api/save_spawns":
            lvl = body.get("level", "")
            if not isinstance(lvl, str) or not lvl.strip():
                self.send_json({"ok": False, "code": "BAD_REQUEST",
                                "error": "'level' is required"}, 400)
                return
            lvl = lvl.strip()
            file_key = sanitize_component(lvl.replace(":", "_"), fallback="")
            if not file_key:
                self.send_json({"ok": False, "code": "BAD_REQUEST",
                                "error": f"Invalid level name: {lvl!r}"}, 400)
                return
            if "spawns" not in body or not isinstance(body.get("spawns"), list):
                self.send_json({"ok": False, "code": "BAD_REQUEST",
                                "error": "'spawns' must be a list"}, 400)
                return
            spawns = body["spawns"]
            SPAWNS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            sp_file = safe_join(SPAWNS_CACHE_DIR, f"{file_key}_spawns.json")
            # Always write, including []: an empty list is the explicit
            # "all spawns deleted" state and must override the parsed
            # base file on the next load (B01). Atomic + locked so a
            # concurrent GET never reads a half-written file.
            active_project = project_scope.active_project_id()
            sp_project = _project_spawns_file(file_key, active_project)
            with _SPAWN_WRITE_LOCK:
                atomic_write_text(sp_file, json.dumps(spawns, indent=2, ensure_ascii=False),
                                  encoding="utf-8", backup=True)
                # Project-scoped copy (Phase 1.6) + legacy claim so
                # other projects stop inheriting these spawns.
                sp_project.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_text(sp_project, json.dumps(spawns, indent=2, ensure_ascii=False),
                                  encoding="utf-8", backup=True)
                atomic_write_text(
                    safe_join(SPAWNS_CACHE_DIR, f"{file_key}_spawns.meta.json"),
                    json.dumps({"project": active_project, "level": lvl},
                               indent=2, ensure_ascii=False),
                    encoding="utf-8")
            self.send_json({"ok": True, "level": lvl, "count": len(spawns),
                            "project": active_project})
            return

        if path in ("/api/play_in_engine", "/api/studio/play-in-engine"):
            self.send_service_json(handle_play_in_engine(body))
            return

        if path == "/api/pack_db":
            src_folder = str(body.get("source_folder", "configs"))
            out_name = sanitize_component(body.get("output_name", "zzz_anomaly_studio_patch.db0"))
            if not out_name.lower().endswith(".db0"):
                out_name += ".db0"
            src_dir = _contained(UNPACKED_DIR, src_folder) or _contained(ROOT / "projects", src_folder)
            if src_dir is None or not src_dir.is_dir():
                self.send_json({"ok": False, "error": "source_folder must be inside the studio VFS/projects tree"}, 400)
                return
            out_path = safe_join(ROOT / "mods", out_name)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                sys.executable,
                str(STUDIO_DIR / "cli" / "anomaly_db_tool.py"),
                "pack",
                str(src_dir),
                str(out_path),
            ]
            try:
                res = subprocess.run(
                    cmd, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
            except subprocess.TimeoutExpired:
                # N-2: a timeout is an explicit gateway timeout, not a
                # generic 500.  The packer writes atomically, so any
                # previous archive at out_path stays intact.
                self.send_json({
                    "ok": False,
                    "code": "PACK_TIMEOUT",
                    "error": "DB0 packing timed out after 120 seconds",
                    "output_path": str(out_path),
                }, 504)
                return
            except OSError as exc:
                self.send_json({
                    "ok": False,
                    "code": "PACK_FAILED",
                    "error": f"Could not start DB0 packer: {exc}",
                    "output_path": str(out_path),
                }, 500)
                return
            self.send_json({
                "ok": res.returncode == 0,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "output_path": str(out_path),
            })
            return

        self.send_json(v010_core_service.make_error_response("UNKNOWN_ENDPOINT", f"Unknown API endpoint: {path}", f"Неизвестный API эндпоинт: {path}", hint_en="Query GET /api/sdk/manifest for all supported SDK endpoints.", hint_ru="Запросите GET /api/sdk/manifest для списка поддерживаемых эндпоинтов SDK."), 404)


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


if __name__ == "__main__":
    # Services log through the logging module; without a handler only
    # WARNING+ would surface via lastResort.  ANOMALY_STUDIO_LOG=DEBUG
    # for verbose diagnostics.
    logging.basicConfig(
        level=os.environ.get("ANOMALY_STUDIO_LOG", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    port = int(os.environ.get("ANOMALY_STUDIO_PORT", "8780"))
    for idx, arg in enumerate(sys.argv[1:], 1):
        if arg == "--port" and idx < len(sys.argv) - 1:
            port = int(sys.argv[idx + 1])
        elif arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])
    ThreadingHTTPServer.daemon_threads = True
    StudioRequestHandler.timeout = 120
    server = ThreadingHTTPServer(("127.0.0.1", port), StudioRequestHandler)
    print(f"[Anomaly 1.5.3 Studio] Listening on http://127.0.0.1:{port}", flush=True)
    server.serve_forever()
