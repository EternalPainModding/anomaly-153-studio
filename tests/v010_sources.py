"""Shared v0.10-alpha script sources after M2.3 slice 27 placement extraction."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"

PLACEMENT_MODULE = "placement_3d_workspace.js"


def read_v010_alpha_js() -> str:
    """Classic monolith shell + placement module (former single-file body)."""
    return (
        (FE / "studio_v010_alpha.js").read_text(encoding="utf-8")
        + "\n"
        + (FE / "modules" / PLACEMENT_MODULE).read_text(encoding="utf-8")
    )