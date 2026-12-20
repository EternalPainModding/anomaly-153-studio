"""Single source of truth for the Anomaly Studio root directory.

Audit B23 (root-path split-brain): seven backend modules plus the CLI
each computed their own root, and several ignored
``ANOMALY_STUDIO_ROOT`` / frozen (PyInstaller-style) builds, so e.g.
the quest-item cloner wrote its index under the source tree while the
server read it under the env-configured root.  Every module now
resolves its root through :func:`get_studio_root`.

Resolution order (unchanged from the modules that already did it
right):
1. ``$ANOMALY_STUDIO_ROOT`` (tests, scripted installs),
2. the executable's directory for frozen builds,
3. the repository/install root (parent of ``backend/``).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

__all__ = ["get_studio_root"]


def get_studio_root() -> Path:
    env_root = os.environ.get("ANOMALY_STUDIO_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent
