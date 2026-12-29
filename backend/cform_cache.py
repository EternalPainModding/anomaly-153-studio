"""Byte-budgeted LRU cache for built cform payloads.

The CFORM payload (111 MB for promzona, >1 s to build) was rebuilt on
every request.  This module caches it under a byte budget, keyed by
file identity so a changed level.cform never serves stale data; the
cache invalidator is registered with cache_registry so settings /
hot-reload invalidation clears it too.  All mutations are serialized:
request handlers and bundled geometry/atlas workers run in parallel
threads, and an OrderedDict LRU get+move_to_end or a sum() over values
while another thread inserts/evicts raises KeyError / "dictionary
changed size during iteration".
"""
from __future__ import annotations

import threading
from collections import OrderedDict

from cache_registry import register_cache_invalidator as _reg_cache

# Paket D: the CFORM payload (111 MB for promzona, >1 s to build)
# was rebuilt on every request.  Cache it LRU under a byte budget,
# keyed by file identity so a changed level.cform never serves
# stale data; settings/hot-reload invalidation clears it too.
MEM_CFORM_CACHE = OrderedDict()
MAX_CFORM_CACHE_BYTES = 384 * 1024 * 1024
# Request handlers and bundled geometry/atlas workers run in parallel
# threads; an OrderedDict LRU get+move_to_end or a sum() over values
# while another thread inserts/evicts raises KeyError / "dictionary
# changed size during iteration".  Serialize all cache mutations.
_CFORM_CACHE_LOCK = threading.RLock()


def cform_cache_get(key) -> bytes | None:
    with _CFORM_CACHE_LOCK:
        payload = MEM_CFORM_CACHE.get(key)
        if payload is not None:
            MEM_CFORM_CACHE.move_to_end(key)
        return payload


def cform_cache_put(key, payload: bytes,
                    budget: int = MAX_CFORM_CACHE_BYTES) -> bool:
    with _CFORM_CACHE_LOCK:
        if len(payload) > budget:
            MEM_CFORM_CACHE.pop(key, None)
            return False
        MEM_CFORM_CACHE[key] = payload
        MEM_CFORM_CACHE.move_to_end(key)
        total = sum(len(p) for p in MEM_CFORM_CACHE.values())
        while total > budget and len(MEM_CFORM_CACHE) > 1:
            _, evicted = MEM_CFORM_CACHE.popitem(last=False)
            total -= len(evicted)
        return True


def invalidate_cform_cache() -> None:
    with _CFORM_CACHE_LOCK:
        MEM_CFORM_CACHE.clear()


_reg_cache("cform", invalidate_cform_cache)