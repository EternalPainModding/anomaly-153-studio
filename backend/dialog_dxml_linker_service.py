#!/usr/bin/env python3
"""
Anomaly Studio 1.5.3 — Crash-Proof Dialog-XML & String-Table Generator/Linker
=============================================================================
Module: `dialog_dxml_linker_service.py`

Thin, backward-compatible facade.  The implementation lives in cohesive
modules so no single file owns the whole generator:

  dialog_dxml_constants.py   level maps, slug/identifier regexes, limits
  dialog_dxml_parsing.py     input normalization, string-table loading,
                            CPhraseDialog graph normalization
  dialog_dxml_rendering.py   fragment/level/string-table/DXML renderers
  dialog_dxml_verify.py      strict bundle verification
  dialog_dxml_service.py     bundle assembly and gated file writes

All historical names remain importable from this facade so production
routes and existing tests keep working.  Public functions delegate to their
owning modules at call time.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dialog_dxml_service as _service  # noqa: E402
from dialog_dxml_constants import (  # noqa: E402
    _IDENTIFIER_RX,
    _LEVEL_PREFIX_RX,
    _SLUG_CLEAN_RX,
    _STRING_ID_MAX,
    LEVEL_SHORT_FALLBACKS,
    LEVEL_TO_SHORT_MAP,
)
from dialog_dxml_parsing import (  # noqa: E402
    _as_str_list,
    _load_base_string_table_lookup,
    _looks_like_string_id,
    _nonempty_text,
    _normalize_phrases,
    _valid_string_id,
    resolve_level_short,
    sanitize_mod_slug,
)
from dialog_dxml_rendering import (  # noqa: E402
    _render_dxml_npc_linker_script,
    _render_dialog_block_xml,
    _render_fragment_dialogs_xml,
    _render_string_table_xml,
    _patch_level_dialogs_xml,
    _xml_attr_escape,
    _xml_escape,
)
from dialog_dxml_service import DEFAULT_ROOT, logger  # noqa: E402,F401
from dialog_dxml_verify import verify_dialog_bundle  # noqa: E402

__all__ = [
    "LEVEL_TO_SHORT_MAP",
    "sanitize_mod_slug",
    "resolve_level_short",
    "verify_dialog_bundle",
    "build_safe_dialog_bundle",
]


def build_safe_dialog_bundle(payload: dict) -> dict:
    """Build and verify a dialog bundle; writes files only when verified.

    See :mod:`dialog_dxml_service` for the full payload contract.  The
    verifier is passed explicitly so callers/tests patching this facade's
    `verify_dialog_bundle` still control the gate.
    """
    return _service.build_safe_dialog_bundle(payload, verify_dialog_bundle)