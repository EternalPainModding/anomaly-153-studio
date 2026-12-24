"""Shared frontend shell paths after M2.3 slice 23 (index.html + index_app.js)."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read_index_html() -> str:
    return (FE / "index.html").read_text(encoding="utf-8")


SHELL_MODULE_PARTS = (
    "studio_bootstrap.js",
    "ogf_viewer_tab.js",
    "map_viewport_spawn_categories.js",
    "map_viewport.js",
    "map_viewport_init.js",
    "map_viewport_bootstrap.js",
    "ltx_editor_tab.js",
    "db0_packer_tab.js",
)


def read_shell_js() -> str:
    """Legacy inline <script> body split across the index shell modules."""
    return "\n".join(
        (FE / "modules" / name).read_text(encoding="utf-8")
        for name in SHELL_MODULE_PARTS
    )


def read_index_app_js() -> str:
    return read_shell_js()