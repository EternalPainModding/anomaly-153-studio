"""Shared studio_pro_tabs sources after M2.3 slice 26 quest extraction."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"

QUEST_MODULE = "quest_graph_workspace.js"
# M2.3 slice 27 extractions owned by the pro-tabs feature.
EXTRACTED_MODULES = [
    "modules/pro_tab_templates.js",
    "modules/pro_tab_reference.js",
    "modules/eden_editor.js",
    "modules/pro_tab_nav.js",
    "modules/studio_web_qa.js",
]


def read_pro_tabs_js() -> str:
    """Classic monolith shell + quest/graph + slice-27 extracted modules."""
    parts = [(FE / "studio_pro_tabs.js").read_text(encoding="utf-8")]
    parts.extend(
        (FE / rel).read_text(encoding="utf-8") for rel in EXTRACTED_MODULES
    )
    parts.append((FE / "modules" / QUEST_MODULE).read_text(encoding="utf-8"))
    return "\n".join(parts)