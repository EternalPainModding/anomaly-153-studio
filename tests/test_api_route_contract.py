#!/usr/bin/env python3
"""Frontend ↔ backend API route contract (Wave 1).

Scans ``frontend/`` for ``/api/...`` paths and asserts each maps to a
registered route in ``backend/server.py`` and ``backend/routes/*``.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
BACKEND = ROOT / "backend"

# Literal paths registered on the server (from routes + server.py).
_ROUTE_LITERAL_RE = re.compile(
    r'(?:path\s*==\s*|startswith\(|^\s*)["\'](/api/[^"\']+)["\']')
_ROUTE_IN_TUPLE_RE = re.compile(r'["\'](/api/[^"\']+)["\']')
# Frontend fetch strings (ignore template fragments).
_FE_API_RE = re.compile(r"""["'](/api/[a-zA-Z0-9_./${}-]+)["']""")


def _collect_backend_routes() -> set[str]:
    paths: set[str] = set()
    for py in [BACKEND / "server.py", *sorted((BACKEND / "routes").glob("*.py"))]:
        text = py.read_text(encoding="utf-8")
        for m in _ROUTE_LITERAL_RE.finditer(text):
            paths.add(m.group(1))
        if py.name == "landscape_routes.py":
            for m in _ROUTE_IN_TUPLE_RE.finditer(text):
                if m.group(1).startswith("/api/landscape/"):
                    paths.add(m.group(1))
        if py.name == "diagnostics.py":
            for m in _ROUTE_IN_TUPLE_RE.finditer(text):
                if m.group(1).startswith("/api/sdk07/"):
                    paths.add(m.group(1))
        if py.name == "quest_dialog.py":
            for m in re.finditer(
                    r'path in \(([^)]+)\)', text):
                for mm in _ROUTE_IN_TUPLE_RE.finditer(m.group(1)):
                    paths.add(mm.group(1))
    # Dynamic prefixes handled explicitly below.
    paths.update({
        "/api/smart_terrains/",
        "/api/ltx/",
        "/api/texture/",
        "/api/level_geom/",
        "/api/quests/campaign/",
        "/api/quests/dialog/",
        "/api/quests/download_mod/",
        "/api/eden/",
        "/api/level_spawns/",
    })
    return paths


def _collect_frontend_api_paths() -> set[str]:
    found: set[str] = set()
    for path in FE.rglob("*"):
        if path.suffix not in (".js", ".mjs", ".html", ".ts", ".tsx"):
            continue
        if "vendor" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for m in _FE_API_RE.finditer(text):
            raw = m.group(1)
            if "${" in raw or "`" in raw:
                continue
            # Normalise dynamic segments to prefix routes the server owns.
            norm = re.sub(r"/\$\{[^}]+\}", "/", raw)
            norm = re.sub(r"/:[a-zA-Z_]+", "/", norm)
            norm = re.sub(r"/\{[^}]+\}", "/", norm)
            found.add(norm.rstrip("/") or norm)
    return found


def _route_matches(api_path: str, registered: set[str]) -> bool:
    if api_path in registered:
        return True
    for prefix in registered:
        if prefix.endswith("/") and api_path.startswith(prefix):
            return True
        if api_path.startswith(prefix + "/"):
            return True
    # Common dynamic suffix patterns.
    dynamic_prefixes = [
        "/api/smart_terrains/",
        "/api/ltx/",
        "/api/texture/",
        "/api/level_geom/",
        "/api/quests/campaign/",
        "/api/quests/dialog/",
        "/api/quests/download_mod/",
        "/api/eden/",
        "/api/level_spawns/",
    ]
    for pfx in dynamic_prefixes:
        if api_path.startswith(pfx.rstrip("/")):
            return True
    return False


class TestApiRouteContract(unittest.TestCase):
    def test_frontend_api_paths_are_registered(self):
        registered = _collect_backend_routes()
        frontend_paths = _collect_frontend_api_paths()
        missing = sorted(
            p for p in frontend_paths
            if p.startswith("/api/") and not _route_matches(p, registered))
        self.assertEqual(
            missing, [],
            "Frontend references API paths with no backend route:\n  "
            + "\n  ".join(missing),
        )

    def test_settings_browse_dir_is_registered(self):
        registered = _collect_backend_routes()
        self.assertIn("/api/settings/browse_dir", registered)


if __name__ == "__main__":
    unittest.main()