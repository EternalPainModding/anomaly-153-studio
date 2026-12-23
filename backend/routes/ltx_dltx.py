"""LTX/DLTX route group facade (M2.2).

``server.py`` imports this module's ``handle_get`` / ``handle_post``.
Live HTTP handlers delegate to ``ltx_override_routes``; section validation
and base-config scanning live in ``ltx_section_validation``.

Public symbols used by tests and other modules are re-exported here so
``from routes import ltx_dltx`` keeps working after the split.
"""
from __future__ import annotations

from . import ltx_override_routes
from . import ltx_section_validation as _ltx_val

# --- HTTP facade -----------------------------------------------------------

handle_get = ltx_override_routes.handle_get
handle_post = ltx_override_routes.handle_post

# --- Validation surface (M3.4 + tests) ---------------------------------------

parse_ltx_sections = _ltx_val.parse_ltx_sections
is_mod_dltx_patch = _ltx_val.is_mod_dltx_patch
validate_ltx_sections = _ltx_val.validate_ltx_sections
invalidate_base_section_scan_cache = _ltx_val.invalidate_base_section_scan_cache
scan_base_config_sections = _ltx_val.scan_base_config_sections
collect_base_sections = _ltx_val.collect_base_sections
validate_ltx_content = _ltx_val.validate_ltx_content
_empty_base_scan = _ltx_val._empty_base_scan
_known_stems_from_scan = _ltx_val._known_stems_from_scan
_mod_patch_paths_for_stem = _ltx_val._mod_patch_paths_for_stem
validate_full_file_ltx_sections = _ltx_val.validate_full_file_ltx_sections
validate_mod_dltx_patch_sections = _ltx_val.validate_mod_dltx_patch_sections