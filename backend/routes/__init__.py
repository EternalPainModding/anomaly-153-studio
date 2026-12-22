"""Cohesive route modules extracted from ``backend/server.py`` (M2.2 strangler slice).

Each module owns a group of related HTTP handlers and exposes
``handle_get(handler, path, qs) -> bool`` / ``handle_post(handler, path, body) -> bool``
returning ``True`` when the route was handled (the response was already sent via the
handler's ``send_json``/``send_service_json`` helpers).

``server.py`` keeps its dispatch ``if path == "..."`` chains (source-stable for the
source-text audit tests) and delegates the handler bodies to these modules.  This is
the same shim-over-extracted-module precedent established in M2.1
(``v010_core_service`` keeps backward-compatible shims while the real logic lives in
the extracted modules).

Route groups:
- ``diagnostics``   — SDK manifest, undo state, QA gate, console logs, autosave (GET)
- ``vfs_level``     — VFS/level/asset/OGF/LTX read routes
- ``placement``     — placement CRUD, save_spawns, play-in-engine
- ``quest_dialog``  — quest/dialog graph, save, validate, export, clone
- ``assets``        — OGF/DDS asset write & unavailable lab panels
- ``ltx_dltx``      — LTX overrides read/save/delete/restore
- ``export_preflight`` — .db0 export, pack_db, spawn/load check
- ``settings_projects`` — settings, projects, and remaining mutating/read routes
"""
from __future__ import annotations

from . import (  # noqa: F401  (modules register themselves; imported for side effects)
    assets,
    diagnostics,
    export_preflight,
    ltx_dltx,
    placement,
    quest_dialog,
    settings_projects,
    vfs_level,
)

__all__ = [
    "assets",
    "diagnostics",
    "export_preflight",
    "ltx_dltx",
    "placement",
    "quest_dialog",
    "settings_projects",
    "vfs_level",
]
