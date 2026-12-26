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
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_INVALIDATORS: Dict[str, List[Callable[[], None]]] = {}
_GENERATION = 0
_LOCAL = threading.local()

# VFS/settings reload can fan out dozens of get_global_vfs() calls in a
# few seconds; coalesce those into one invalidation per debounce window.
_DEBOUNCE_SEC = 0.35
_DEBOUNCE_REASONS = frozenset({
    "vfs_path_change", "vfs_reload", "hot_reload", "settings",
})
_DEBOUNCE_STATE: Dict[str, object] = {
    "timer": None,
    "reason": "",
    "exclude": (),
    "pending": False,
}


def _flush_debounced() -> None:
    # Snapshot the debounce state under the lock, then run the
    # invalidators WITHOUT holding cache_registry._LOCK: invalidators
    # call db0_vfs.get_global_vfs(), which takes _GLOBAL_VFS_LOCK, and
    # holding _LOCK across them inverted the lock order and deadlocked
    # the debounce flush against VFS request threads (M5.1 E2E hang).
    with _LOCK:
        _DEBOUNCE_STATE["pending"] = False
        _DEBOUNCE_STATE["timer"] = None
        reason = str(_DEBOUNCE_STATE.get("reason") or "vfs_debounced")
        exclude = _DEBOUNCE_STATE.get("exclude") or ()
        _DEBOUNCE_STATE["reason"] = ""
        _DEBOUNCE_STATE["exclude"] = ()
    _LOCAL.immediate_vfs_invalidate = True
    try:
        _invalidate_caches_immediate(reason, exclude=exclude)
    finally:
        _LOCAL.immediate_vfs_invalidate = False


def _debounce_fire() -> None:
    with _LOCK:
        timer = _DEBOUNCE_STATE.get("timer")
        if timer is not None:
            timer.cancel()
        if not _DEBOUNCE_STATE.get("pending"):
            return

        def _on_fire() -> None:
            _flush_debounced()

        t = threading.Timer(_DEBOUNCE_SEC, _on_fire)
        t.daemon = True
        _DEBOUNCE_STATE["timer"] = t
        t.start()


def flush_pending_invalidate_caches() -> Dict[str, object]:
    """Run any debounced VFS/settings invalidation now (settings save)."""
    with _LOCK:
        timer = _DEBOUNCE_STATE.get("timer")
        if timer is not None:
            timer.cancel()
            _DEBOUNCE_STATE["timer"] = None
        if not _DEBOUNCE_STATE.get("pending"):
            return {
                "ok": True, "flushed": False,
                "generation": cache_generation(),
                "invalidated": [], "errors": {},
            }
    _flush_debounced()
    return {"ok": True, "flushed": True, "generation": cache_generation()}


def schedule_invalidate_caches(
    reason: str = "", exclude: Optional[Tuple[str, ...]] = None,
) -> Dict[str, object]:
    """Debounce invalidation for VFS/settings reasons (Wave 1).

    Immediate invalidation for other reasons.  Multiple scheduled calls
    within :data:`_DEBOUNCE_SEC` collapse into one flush.
    """
    reason = str(reason or "")
    if reason not in _DEBOUNCE_REASONS:
        return _invalidate_caches_immediate(reason, exclude=exclude)
    with _LOCK:
        _DEBOUNCE_STATE["pending"] = True
        if reason:
            _DEBOUNCE_STATE["reason"] = reason
        if exclude:
            prev = _DEBOUNCE_STATE.get("exclude") or ()
            _DEBOUNCE_STATE["exclude"] = tuple(set(prev) | set(exclude))
    _debounce_fire()
    return {
        "ok": True,
        "reason": reason,
        "generation": cache_generation(),
        "invalidated": [],
        "errors": {},
        "debounced": True,
    }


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

    VFS-related *reason* values are debounced via
    :func:`schedule_invalidate_caches` unless
    ``_LOCAL.immediate_vfs_invalidate`` is set (unit tests).
    """
    if (reason in _DEBOUNCE_REASONS
            and not getattr(_LOCAL, "running", False)
            and not getattr(_LOCAL, "immediate_vfs_invalidate", False)):
        return schedule_invalidate_caches(reason, exclude=exclude)
    return _invalidate_caches_immediate(reason, exclude=exclude)


def _invalidate_caches_immediate(reason: str = "", exclude=()) -> Dict[str, object]:
    """Run all invalidators immediately (internal; tests may call directly)."""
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
