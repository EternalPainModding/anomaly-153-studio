"""Lazy access to patchable export_service module names (M2.1 split)."""
from __future__ import annotations


def __getattr__(name: str):
    import export_service as svc  # noqa: PLC0415

    return getattr(svc, name)