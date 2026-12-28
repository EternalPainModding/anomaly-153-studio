"""Export completeness: spawn overrides, quest items, LTX overrides.

Audit P0: the .db0/MO2 export contained quests and placed objects
but neither the level spawn overrides (``*_spawns.json`` cache) nor
cloned quest items (LTX/DLTX/strings/mesh), so an exported quest
could reference a section that does not exist in the archive.

Data-format assumptions (from the existing code, no new formats):
- A spawn override file is the *complete* spawn list for a level
  (``save_spawns`` writes the frontend's ``currentSpawns``; the
  parsed base file in ``index/spawns_parsed/`` is what it replaced).
  There is no all.spawn compiler in this repo, so the exportable
  delta (added/changed spawns vs. the base file) is emitted as a Lua
  ``alife_create`` script using the same pattern as the placed-object
  script.  Deletions of vanilla spawns cannot be expressed that way;
  they are reported as explicit warnings, never silently dropped or
  faked.  Without a base file every override spawn is treated as
  added (with a warning), which can duplicate vanilla spawns.
- Cloned quest items already carry rendered ``ltx_block`` /
  ``dltx_block`` / string XML in ``index/custom_quest_items.json``;
  the bundle re-renders from the stored fields when blocks are
  missing and copies the mesh from the VFS mount when present.  A
  missing mesh copy is a warning: ``visual`` points at a vanilla
  mesh the game archives provide.
- LTX-editor saves (Paket U) are project overrides under
  ``projects/<id>/ltx_overrides/configs/<rel>.ltx`` and ship as
  ``gamedata/configs/<rel>.ltx``.  Before Paket U they were written
  only into the VFS mount cache, so an export silently shipped
  without the edit (and a mount refresh moved it to a backup dir).

This module is a thin re-export shell: the implementation lives in
``spawn_overrides``, ``ltx_overrides``, ``quest_items``,
``export_bundle_builder`` and ``reference_validation``.  Every
historical name (including private helpers) is re-exported so existing
callers and tests keep working unchanged; the shell defines no logic.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# The monolith also exposed these imports as attributes; keep the
# historical namespace intact for any caller that reaches for them.
import difflib  # noqa: F401
import json  # noqa: F401
import logging  # noqa: F401
import math  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import uuid  # noqa: F401
from datetime import datetime  # noqa: F401
from typing import Any, Dict, List, Optional, Tuple  # noqa: F401

import project_scope  # noqa: E402
from export_bundle_builder import bundle_into_gamedata  # noqa: E402

# Compatibility re-exports: the monolith historically exposed these
# imports as attributes and a couple of callers/tests rely on them.
# They are intentionally not re-exported through __all__; explicit
# attribute access keeps working unchanged.
from atomic_io import (  # noqa: E402
    atomic_copy_file,
    atomic_write_bytes,
    backup_path_for,
)
from export_db0 import (  # noqa: E402
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
)
from parser_caps import scan_tree_capped  # noqa: E402
from path_security import (  # noqa: E402
    PathTraversalError,
    escape_lua_string,
    safe_join,
    sanitize_component,
)
from export_diagnostics import _error, _warn, logger  # noqa: E402
from ltx_overrides import (  # noqa: E402
    LTX_DIFF_MAX_INPUT_LINES,
    LTX_DIFF_MAX_LINES,
    LTX_OVERRIDE_MAX_FILE_BYTES,
    LTX_OVERRIDE_MAX_FILES,
    LTX_OVERRIDE_MAX_TOTAL_BYTES,
    _LTX_TRASH_TOKEN_RE,
    LtxOverrideConflict,
    LtxOverrideNotFound,
    _ltx_file_path,
    _ltx_project_dir,
    _ltx_tree_stats,
    _validate_ltx_rel,
    collect_ltx_overrides,
    delete_ltx_override,
    ltx_original_dir,
    ltx_override_diff,
    ltx_override_dir,
    ltx_override_storage,
    ltx_trash_dir,
    load_ltx_original,
    load_ltx_override,
    restore_ltx_override,
    save_ltx_override,
)
from quest_items import collect_quest_items  # noqa: E402
from reference_validation import (  # noqa: E402
    _BLOCKING_TYPECHECKS,
    reference_validation,
)
from spawn_overrides import (  # noqa: E402
    _level_from_file_key,
    _spawn_identity,
    _spawn_signature,
    collect_spawn_overrides,
    render_spawn_override_lua,
)

__all__ = [
    "_BLOCKING_TYPECHECKS",
    "_LTX_TRASH_TOKEN_RE",
    "_error",
    "_level_from_file_key",
    "_ltx_file_path",
    "_ltx_project_dir",
    "_ltx_tree_stats",
    "_spawn_identity",
    "_spawn_signature",
    "_validate_ltx_rel",
    "_warn",
    "LtxOverrideConflict",
    "LtxOverrideNotFound",
    "LTX_DIFF_MAX_INPUT_LINES",
    "LTX_DIFF_MAX_LINES",
    "LTX_OVERRIDE_MAX_FILE_BYTES",
    "LTX_OVERRIDE_MAX_FILES",
    "LTX_OVERRIDE_MAX_TOTAL_BYTES",
    "bundle_into_gamedata",
    "collect_ltx_overrides",
    "collect_quest_items",
    "collect_spawn_overrides",
    "delete_ltx_override",
    "ltx_override_diff",
    "ltx_override_dir",
    "ltx_override_storage",
    "ltx_trash_dir",
    "load_ltx_original",
    "load_ltx_override",
    "project_scope",
    "reference_validation",
    "render_spawn_override_lua",
    "restore_ltx_override",
    "save_ltx_override",
]
