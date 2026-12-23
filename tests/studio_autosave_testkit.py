"""Shared patches for autosave_service + v010_core_service test isolation (M2.4)."""
from __future__ import annotations

import copy
from typing import Any, Callable, Dict


def patch_shared_autosave_globals(
    patch: Callable[[Any, str, Any], None],
    root,
    *,
    project: str = "default",
    extra_state: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Point PROJECTS_DIR / CURRENT_STATE / undo stacks at one shared object graph."""
    import autosave_service as autosave  # noqa: PLC0415
    import v010_core_service as v010  # noqa: PLC0415

    projects_dir = root / "projects"
    exports_dir = root / "exports"
    patch(autosave, "PROJECTS_DIR", projects_dir)
    patch(v010, "PROJECTS_DIR", projects_dir)
    patch(autosave, "EXPORTS_DIR", exports_dir)
    patch(v010, "EXPORTS_DIR", exports_dir)

    state = copy.deepcopy(autosave._default_state(project))
    if extra_state:
        state.update(extra_state)
    undo_stack: list = []
    redo_stack: list = []
    for mod in (autosave, v010):
        patch(mod, "CURRENT_STATE", state)
        patch(mod, "UNDO_STACK", undo_stack)
        patch(mod, "REDO_STACK", redo_stack)
    return state