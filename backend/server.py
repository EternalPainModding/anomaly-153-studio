#!/usr/bin/env python3
"""Anomaly 1.5.3 Studio — Fast Local Backend API & Web Server

Thin shell: it re-exports the shared support surface, the HTTP request
handler and the in-process dispatcher, then boots the threaded server.

Implementation lives in:
  * server_core.py    — imports, locks, caches and small helpers
  * server_handler.py — StudioRequestHandler (static UI, auth, GET/POST)
  * server_live.py    — _InProcessRequestAdapter and dispatch_inprocess_request
"""
from __future__ import annotations

import logging
import os
import sys
import time as _boot_time
from http.server import ThreadingHTTPServer

SERVER_BOOT_ID = str(int(_boot_time.time() * 1000))

from server_core import *  # noqa: F401,F403
import server_core
from server_core import (
    Path,
    ROOT,
    SPAWNS_CACHE_DIR,
    _BOOT_VFS,
    _CFORM_NAME,
    _GAME_GRAPH_GVID_CACHE,
    _SPAWN_RESPONSE_CACHE,
    _SPAWN_WRITE_LOCK,
    _contained,
    _get_level_ai_raw,
    _load_spawns_summary,
    _particles_catalog_payload,
    _service_status,
)
from server_handler import StudioRequestHandler
from server_live import _InProcessRequestAdapter, dispatch_inprocess_request


def _spawns_studio_root() -> Path:
    """Facade wrapper: reads this module's patchable SPAWNS_CACHE_DIR/ROOT
    so the route layer and tests that patch ``server.*`` keep working."""
    return server_core._spawns_studio_root(SPAWNS_CACHE_DIR, ROOT)


def _project_spawns_file(file_key: str, project: str) -> Path:
    return server_core._project_spawns_file(
        file_key, project, SPAWNS_CACHE_DIR, ROOT)


def _legacy_spawn_claim(file_key: str):
    return server_core._legacy_spawn_claim(file_key, SPAWNS_CACHE_DIR)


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