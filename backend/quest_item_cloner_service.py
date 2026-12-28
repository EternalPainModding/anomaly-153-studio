"""Custom Quest-Item Cloner & Gamedata Mesh/LTX/DLTX Bundler Service.

Thin re-export shell: the implementation lives in focused modules
(``quest_item_store``, ``quest_item_templates``, ``quest_item_validation``,
``quest_item_ltx`` and ``quest_item_bundle``).  Every historical name
(including private helpers and imported constants) is re-exported so
existing callers, routes and tests keep working unchanged; the shell
defines no logic.

Provides:
- Curated 100% Base-Anomaly-compatible quest item templates (:tch_quest) with verified .ogf meshes
- One-click cloning of quest items into LTX ([<section_id>]:tch_quest), DLTX (@[<section_id>]:tch_quest),
  and string-table XML snippets (st_<section_id>_name / st_<section_id>_descr)
- Persistent index storage in index/custom_quest_items.json
- Automatic gamedata bundling (<gamedata_dir>/configs/items/items/items_studio_custom.ltx,
  <gamedata_dir>/configs/mod_system_studio_quest_items.ltx, and physical .ogf copy into <gamedata_dir>/meshes/...)
  so Base-Anomaly players without unpacked db archives never hit a ModelPool crash.
"""
from __future__ import annotations

import json
import logging
import math
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Focused implementation modules (each owns one cohesive group).
import quest_item_store as _store  # noqa: E402
import quest_item_templates as _templates  # noqa: E402
import quest_item_validation as _validation  # noqa: E402
import quest_item_ltx as _ltx  # noqa: E402
import quest_item_bundle as _bundle  # noqa: E402

# Re-export the complete historical namespace: paths/constants, the
# read-modify-write lock, storage helpers, coercion helpers, template
# lookup, renderers, clone/bundle entry points and the list/delete
# service functions.
from quest_item_store import (  # noqa: E402
    ROOT,
    UNPACKED_DIR,
    UNPACKED_MESHES_DIR,
    INDEX_DIR,
    TOOLS_RE_INDEX_DIR,
    MAIN_RE_INDEX_DIR,
    CUSTOM_QUEST_ITEMS_PATH,
    MIRROR_QUEST_ITEMS_PATH,
    _ITEMS_LOCK,
    _load_stored_items_status,
    _load_stored_items,
    _save_stored_items,
    list_custom_quest_items,
    delete_custom_quest_item,
)
from quest_item_templates import (  # noqa: E402
    VANILLA_QUEST_ITEM_TEMPLATES,
    get_vanilla_quest_item_templates,
)
from quest_item_validation import (  # noqa: E402
    _PayloadError,
    _sanitize_section_id,
    _pick_field,
    _coerce_text,
    _coerce_bool,
    _coerce_float,
    _coerce_int,
)
from quest_item_ltx import (  # noqa: E402
    _render_item_ltx_block,
    _render_item_dltx_block,
    _render_item_string_xml,
    clone_quest_item_to_ltx,
)
from quest_item_bundle import bundle_quest_items_into_gamedata  # noqa: E402

# The monolith also exposed these imports as attributes; keep the
# historical namespace intact for any caller that reaches for them.
from studio_root import get_studio_root  # noqa: E402
from atomic_io import (  # noqa: E402
    atomic_copy_file,
    atomic_write_bytes,
    atomic_write_text,
)
from path_security import (  # noqa: E402
    PathTraversalError,
    WriteTargetError,
    safe_join,
    sanitize_ltx_value,
    validate_gamedata_target,
)
import project_scope  # noqa: E402

logger = _store.logger

__all__ = [
    "ROOT",
    "UNPACKED_DIR",
    "UNPACKED_MESHES_DIR",
    "INDEX_DIR",
    "TOOLS_RE_INDEX_DIR",
    "MAIN_RE_INDEX_DIR",
    "CUSTOM_QUEST_ITEMS_PATH",
    "MIRROR_QUEST_ITEMS_PATH",
    "_ITEMS_LOCK",
    "_load_stored_items_status",
    "_load_stored_items",
    "_save_stored_items",
    "list_custom_quest_items",
    "delete_custom_quest_item",
    "VANILLA_QUEST_ITEM_TEMPLATES",
    "get_vanilla_quest_item_templates",
    "_PayloadError",
    "_sanitize_section_id",
    "_pick_field",
    "_coerce_text",
    "_coerce_bool",
    "_coerce_float",
    "_coerce_int",
    "_render_item_ltx_block",
    "_render_item_dltx_block",
    "_render_item_string_xml",
    "clone_quest_item_to_ltx",
    "bundle_quest_items_into_gamedata",
    "json",
    "logging",
    "math",
    "re",
    "sys",
    "threading",
    "datetime",
    "timezone",
    "Path",
    "xml_escape",
    "get_studio_root",
    "atomic_copy_file",
    "atomic_write_bytes",
    "atomic_write_text",
    "PathTraversalError",
    "WriteTargetError",
    "safe_join",
    "sanitize_ltx_value",
    "validate_gamedata_target",
    "project_scope",
    "logger",
]