#!/usr/bin/env python3
"""
Guardrail: no orphaned duplicate modules (review fix P1).

(a) Every .py module under backend/ (excluding CLI/entrypoints such as
    server.py, __init__.py, build_*.py and the native desktop launcher
    native_desktop_app.py) must be imported by at least one non-test .py
    file under backend/.  This prevents extracted modules from becoming
    dead sidecar copies while v010_core_service.py retains inline
    backward-compatible copies (same state objects, single source of truth).
(b) Every .js file under frontend/modules/ must be referenced by
    frontend/index.html or by another frontend module that is itself
    loaded (transitively reachable from index.html).
"""
from __future__ import annotations

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
INDEX_HTML = FRONTEND / "index.html"

# CLI / entrypoint modules that are intentionally not imported by other
# backend modules and therefore are not required to be imported themselves.
ENTRYPOINTS = {"server", "__init__", "native_desktop_app"}
BUILD_PREFIX = "build_"

# promzone_merc_service.py is a pre-existing orphan (no backend module
# imports it) that is out of scope for this review fix, which targets
# placement_actions.py, debug_console_service.py and frontend/modules/store.js.
# It is tracked separately and excluded here so the guardrail stays green
# while still preventing NEW orphans from being introduced.
KNOWN_ORPHANS = {"promzone_merc_service"}


def _backend_module_stems():
    stems = []
    # Recursive: route/ and other backend subpackages are live modules
    # too, and a module imported only by backend/routes/x.py must not
    # be reported as an orphan.
    for p in BACKEND.rglob("*.py"):
        stem = p.stem
        if stem == "__init__":
            continue
        if stem in ENTRYPOINTS or stem in KNOWN_ORPHANS:
            continue
        if stem.startswith(BUILD_PREFIX):
            continue
        stems.append(stem)
    return stems


def _import_pattern(stem: str) -> re.Pattern:
    # Match absolute and relative imports, including "from . import x"
    # and "from .x import y" used by backend/routes/__init__.py.
    return re.compile(
        r"(?m)^\s*(?:import\s+" + re.escape(stem) + r"\b"
        r"|from\s+(?:[.\w]*\.)?" + re.escape(stem) + r"\s+import\b"
        r"|from\s+\.\s+import\s+" + re.escape(stem) + r"\b)"
    )


def _imported_by_any_backend(stem: str) -> bool:
    """True if some *other* backend .py module (recursively) imports ``stem``."""
    pat = _import_pattern(stem)
    for p in BACKEND.rglob("*.py"):
        if p.stem == stem:
            continue  # ignore self-reference
        if pat.search(p.read_text(errors="ignore")):
            return True
    return False


class TestNoOrphanBackendModules(unittest.TestCase):
    def test_every_backend_module_is_imported_by_live_backend_code(self):
        missing = [
            stem for stem in _backend_module_stems()
            if not _imported_by_any_backend(stem)
        ]
        self.assertEqual(
            missing,
            [],
            "Orphaned backend modules (not imported by any live backend .py): "
            + ", ".join(sorted(missing))
            + "\nWire them into server.py / backend/routes/* / v010_core_service.py, "
            "or move them to KNOWN_ORPHANS with a justification.",
        )


def _html_module_refs(text: str) -> set:
    """Basenames of /modules/X.js referenced by <script src> tags in HTML."""
    refs = set()
    for m in re.finditer(
        r'src=["\'][^"\']*?modules/([^/"]+\.js)', text
    ):
        refs.add(m.group(1))
    return refs


def _references_module(text: str, basename: str) -> bool:
    """True if JS text references a module in an import/from/src context."""
    esc = re.escape(basename)
    patterns = [
        r'(?:^|[\s("])' r'\.\/' + esc + r'(?:["\')]|$)',            # ./x.js
        r'["\']/modules/' + esc + r'["\']',                           # "/modules/x.js"
        r'(?:["\'])?\.?/modules/' + esc + r'["\']',                   # "./modules/x.js"
        r'from\s+["\'](?:\.\/)+' + esc + r'["\']',                    # from "./x.js"
        r'src\s*=\s*["\'][^"\']*/' + esc + r'["\']',                  # src=".../x.js"
    ]
    return any(re.search(p, text) for p in patterns)


def _root_entry_paths(html: str) -> list:
    """Root-level frontend JS entrypoints referenced by index.html.

    The quest wire shell lives outside frontend/modules/ (frontend/
    studio_quest_wire.js) and is loaded by index.html, so it must seed the
    reachability scan too -- otherwise the modules it imports would be
    reported as orphans even though they are live.
    """
    paths = []
    for m in re.finditer(r'src=["\']([^"\']+\.js)', html):
        rel = m.group(1).lstrip("/")
        p = (FRONTEND / rel)
        if p.is_file() and p.parent == FRONTEND and p.suffix == ".js":
            paths.append(p)
    return paths


def _loaded_frontend_modules() -> set:
    html = INDEX_HTML.read_text(encoding="utf-8")
    loaded = set(_html_module_refs(html))
    module_dir = FRONTEND / "modules"
    module_files = {p.name: p for p in module_dir.glob("*.js")}
    # Seed every frontend JS entrypoint index.html loads (root-level and
    # /modules/) and transitively pull in the modules they import.
    seeds = _root_entry_paths(html)
    seeds += [module_files[n] for n in loaded if n in module_files]
    changed = True
    while changed:
        changed = False
        for p in list(seeds):
            text = p.read_text(encoding="utf-8")
            for cand in module_files:
                if cand in loaded:
                    continue
                if _references_module(text, cand):
                    loaded.add(cand)
                    seeds.append(module_files[cand])
                    changed = True
    return loaded


class TestNoOrphanFrontendModules(unittest.TestCase):
    def test_every_frontend_module_is_referenced_from_index_html(self):
        module_dir = FRONTEND / "modules"
        all_modules = {p.name for p in module_dir.glob("*.js")}
        loaded = _loaded_frontend_modules()
        missing = sorted(all_modules - loaded)
        self.assertEqual(
            missing,
            [],
            "Orphaned frontend modules (not referenced from index.html or a "
            "loaded module): " + ", ".join(missing)
            + "\nAdd a <script type=\"module\" src=\"/modules/X.js\"> tag to "
            "frontend/index.html.",
        )


if __name__ == "__main__":
    unittest.main()
