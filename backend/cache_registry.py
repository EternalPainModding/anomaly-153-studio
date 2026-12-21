"""Central cache invalidation (audit B17).

Before Phase 1.6 every module kept its own in-memory cache (OGF/LTX
file lists, spawn summaries, quest string/task tables, textures,
level geometry, AI graph, GVID tables, spawn catalog, ...) and
nothing invalidated them when the Anomaly/MO2 path, the VFS mount,
the active project or the active level changed -- stale data from the
old installation/project was served until restart.

Modules register a small invalidator callback here at import time;
:func:`invalidate_caches` runs them all and bumps a monotonic
generation counter so callers/tests can observe that invalidation
happened.  A failing invalidator is logged and reported, never
allowed to break the settings-save / project-switch that triggered
it, and re-entrant calls (an invalidator that itself triggers a VFS
reload) collapse into the outer call.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable, Dict, List

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_INVALIDATORS: Dict[str, List[Callable[[], None]]] = {}
_GENERATION = 0
_LOCAL = threading.local()


def register_cache_invalidator(name: str, fn: Callable[[], None]) -> None:
    """Register an invalidator for cache *name*.

    Paket AK: registering used to replace the previous callback.
    When the same module is loaded twice under two names (e.g.
    ``quest_logic_service`` and ``backend.quest_logic_service`` in
    tests), the second instance silently stole the registration
    and the first instance's cache was never invalidated again --
    stale data until restart, and a full-suite failure that
    passed in isolation.  Keep every distinct callback; clearing
    a cache twice is harmless, missing one is not.
    """
    with _LOCK:
        callbacks = _INVALIDATORS.setdefault(str(name), [])
        if fn not in callbacks:
            callbacks.append(fn)


def registered_caches() -> List[str]:
    with _LOCK:
        return sorted(_INVALIDATORS)


def cache_generation() -> int:
    with _LOCK:
        return _GENERATION


def invalidate_caches(reason: str = "", exclude=()) -> Dict[str, object]:
    """Drop every registered cache; returns a small report dict.

    *exclude* names caches that must survive this reason (Paket D:
    a level switch must not drop the VFS mount memo -- materialized
    level files are installation-scoped and keyed by mount version,
    so clearing it only forced a ~0.57 s archive rescan per switch).
    """
    global _GENERATION
    if getattr(_LOCAL, "running", False):
        return {"ok": True, "reason": reason, "generation": cache_generation(),
                "invalidated": [], "errors": {}, "reentrant": True}
    with _LOCK:
        _GENERATION += 1
        generation = _GENERATION
        excluded = {str(name) for name in (exclude or ())}
        callbacks = [(name, fn)
                     for name, fns in _INVALIDATORS.items()
                     if name not in excluded
                     for fn in fns]
    invalidated: List[str] = []
    errors: Dict[str, str] = {}
    _LOCAL.running = True
    try:
        for name, fn in callbacks:
            try:
                fn()
                if name not in invalidated:
                    invalidated.append(name)
            except Exception as exc:  # one bad cache must not block the rest
                logger.warning(
                    "Cache invalidator %s failed (reason=%s)",
                    name, reason, exc_info=True)
                errors[name] = f"{type(exc).__name__}: {exc}"
    finally:
        _LOCAL.running = False
    logger.info(
        "Caches invalidated (reason=%s, generation=%d, caches=%s)",
        reason or "-", generation, ",".join(invalidated) or "-")
    return {"ok": not errors, "reason": reason, "generation": generation,
            "invalidated": invalidated, "errors": errors}
