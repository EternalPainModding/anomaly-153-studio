#!/usr/bin/env python3
"""Shared filesystem paths for the .db0 VFS toolchain."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio_root import get_studio_root  # noqa: E402

STUDIO_ROOT = get_studio_root()
NATIVE_DIR = STUDIO_ROOT / "backend" / "native"
CACHE_DIR = STUDIO_ROOT / ".studio_cache"
