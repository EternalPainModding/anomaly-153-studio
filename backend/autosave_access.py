"""Lazy access to patchable autosave_service module globals (M2.1 split).

Extracted modules must not bind CURRENT_STATE/UNDO_STACK/etc. from
autosave_state at import time — tests patch autosave_service.* names.
"""
from __future__ import annotations


def __getattr__(name: str):
    import autosave_service as svc  # noqa: PLC0415

    return getattr(svc, name)