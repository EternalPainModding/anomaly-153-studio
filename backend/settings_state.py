#!/usr/bin/env python3
"""Mutable runtime state shared by the settings implementation modules.

The settings facade (``settings_service.py``) owns the live configuration
roots and caps; the focused implementation modules need the settings
lock and the three parse caches without importing the facade (which would
be circular).  Keeping them here lets the facade re-export the exact same
objects and lets one invalidation clear all of them.
"""
from __future__ import annotations

import threading
from typing import Any, Dict

# Serializes settings read-modify-write cycles.
_SETTINGS_LOCK = threading.RLock()

# Performance: load_settings() is called on hot paths (every VFS
# access, project-scope check, settings GET).  Cache the parsed
# result keyed by the settings files' (mtime_ns, size); any external
# edit or save_settings() invalidates it.  Callers get a copy.
_SETTINGS_CACHE: Dict[str, Any] = {}
_AUTO_DETECT_CACHE: Dict[str, Any] = {}
_NORMALIZE_CACHE: Dict[str, Any] = {}
_CACHE_TTL_SEC = 5.0


def invalidate_all() -> None:
    """Drop every settings cache (called after a save or external edit)."""
    _SETTINGS_CACHE.clear()
    _AUTO_DETECT_CACHE.clear()
    _NORMALIZE_CACHE.clear()