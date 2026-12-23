"""Lazy access to patchable quest_validation_service module names (M2.1 split)."""
from __future__ import annotations


def __getattr__(name: str):
    import quest_validation_service as svc  # noqa: PLC0415

    return getattr(svc, name)