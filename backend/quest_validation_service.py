#!/usr/bin/env python3
"""
backend/quest_validation_service.py — Facade over quest_validation_refs and
quest_validation_graph (M2.1 quest validation split).

Existing imports (including v010 re-exports of `_known_by_kind`,
`_ref_resolved`, `_known_reference_ids`) keep working.
"""
from __future__ import annotations

from console_log import append_log  # noqa: F401 — patchable via this facade

from quest_validation_refs import (
    _CONDLIST_FIELDS,
    _FUNCTOR_CALL,
    _KIND_SOURCES,
    _REF_FUNCTORS,
    _REF_TOKEN,
    _TARGET_FUNCTOR_NAMES,
    _known_by_kind,
    _known_reference_ids,
    _ref_resolved,
    extract_quest_references,
)

from quest_validation_graph import validate_quest_or_dialog_graph
