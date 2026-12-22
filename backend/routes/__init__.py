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
- ``vfs_level``     — VFS/level/asset/OGF/LTX read routes  (added in M2.2)
- ``placement``     — placement CRUD, save_spawns, play-in-engine
- ``quest_dialog``  — quest/dialog graph, save, validate, export, clone  (added in M2.2)
- ``assets``        — OGF/DDS asset write & unavailable lab panels
- ``ltx_dltx``      — LTX overrides read/save/delete/restore
- ``export_preflight`` — .db0 export, pack_db, spawn/load check
- ``settings_projects`` — settings, projects, and remaining mutating/read routes
"""
from __future__ import annotations

from . import assets  # noqa: F401  (modules register themselves; imported for side effects)
from . import diagnostics  # noqa: F401
from . import export_preflight  # noqa: F401
from . import ltx_dltx  # noqa: F401
from . import placement  # noqa: F401
from . import settings_projects  # noqa: F401
from . import vfs_level  # noqa: F401  (M2.2 slice 1: VFS/level/asset read routes)

# ``quest_dialog`` is a route group scheduled for M2.2; the module does not
# exist yet. Gate the import so ``import routes`` / ``import backend.routes``
# never raises ImportError while it is absent. It is picked up automatically
# once the M2.2 quest_dialog module lands.
try:  # pragma: no cover - module lands in M2.2
    from . import quest_dialog  # noqa: F401
except ImportError:
    quest_dialog = None  # type: ignore[assignment]

__all__ = [
    "assets",
    "diagnostics",
    "export_preflight",
    "ltx_dltx",
    "placement",
    "settings_projects",
    "vfs_level",
]
if quest_dialog is not None:
    __all__.append("quest_dialog")
