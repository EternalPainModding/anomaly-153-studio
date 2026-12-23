"""Shared studio_pro_tabs sources after M2.3 slice 26 quest extraction."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"

QUEST_MODULE = "quest_graph_workspace.js"


def read_pro_tabs_js() -> str:
    """Classic monolith shell + quest/graph module (former single-file body)."""
    return (
        (FE / "studio_pro_tabs.js").read_text(encoding="utf-8")
        + "\n"
        + (FE / "modules" / QUEST_MODULE).read_text(encoding="utf-8")
    )