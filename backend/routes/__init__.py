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
- ``vfs_level``     — VFS/level/asset/OGF/LTX read routes  (M2.2 slice 1)
- ``placement``     — placement CRUD, save_spawns, play-in-engine
- ``quest_dialog``  — quest/dialog graph, save, validate, export, clone  (M2.2 slice 2)
- ``assets``        — OGF/DDS asset write & unavailable lab panels
- ``ltx_dltx``      — LTX overrides read/save/delete/restore
- ``export_preflight`` — .db0 export, pack_db, spawn/load check
- ``settings_projects`` — settings, projects, and remaining mutating/read routes
- ``studio_catalog``   — overview, addons, smart terrain listing (GET)
- ``level_spawns_read`` — cached /api/level_spawns/<level> reads
- ``landscape_routes`` — unavailable landscape lab POST endpoints
"""
from __future__ import annotations

from . import assets  # noqa: F401  (modules register themselves; imported for side effects)
from . import diagnostics  # noqa: F401
from . import export_preflight  # noqa: F401
from . import landscape_routes  # noqa: F401
from . import level_spawns_read  # noqa: F401
from . import ltx_dltx  # noqa: F401
from . import placement  # noqa: F401
from . import quest_dialog  # noqa: F401  (M2.2 slice 2: quest/dialog route group)
from . import settings_projects  # noqa: F401
from . import studio_catalog  # noqa: F401
from . import vfs_level  # noqa: F401  (M2.2 slice 1: VFS/level/asset read routes)

__all__ = [
    "assets",
    "diagnostics",
    "export_preflight",
    "landscape_routes",
    "level_spawns_read",
    "ltx_dltx",
    "placement",
    "quest_dialog",
    "settings_projects",
    "studio_catalog",
    "vfs_level",
]
