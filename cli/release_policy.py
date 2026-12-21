"""Shared release policy constants for builder and static gate.

Kept as the single source of truth so `build_releases.py` and
`release_gate_check.py` cannot drift (M-9).  Handles are stored hex
encoded so the gate does not flag its own policy file.
"""
from __future__ import annotations

FORBIDDEN_HANDLE_HEX = (
    "53214c454e434533393934",
    "5374696c6c654e616368743339",
    "616b61204e696c73",
    "2f686f6d652f6f656d",
    "2f6d656469612f6f656d",
    "6531643332346535",
    "45535052494d4f",
    "73696c656e636533393934",
)

FORBIDDEN_SUBSTRINGS = tuple(
    bytes.fromhex(value).decode("utf-8") for value in FORBIDDEN_HANDLE_HEX
)

GAME_ASSET_EXTS = {".db0", ".dds", ".ogf", ".cform", ".ai", ".geom",
                   ".details", ".spawn"}

# Runtime/cache directories skipped by the source-tree fallback when no
# git metadata is available.  Real git checkouts use `git ls-files`.
FALLBACK_SKIP_DIRS = {
    ".git", ".hg", ".svn", ".studio_cache", "_tex_cache", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules",
    ".venv", "venv", "exports", "addons_input", "projects", "releases",
    "tools/win_runtime",
}
FALLBACK_SKIP_FILES = {"config/studio_settings.local.json"}
FALLBACK_SKIP_PREFIXES = ("index/spawns_parsed/",)
