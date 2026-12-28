"""Keep unit-test VFS index writes off the repository ``.studio_cache``."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import db0_vfs
import db0_vfs_core  # noqa: E402


@contextmanager
def isolated_db0_cache_dir(cache_dir: Path):
    """Route ``db0_vfs`` index files to *cache_dir* for the duration."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    with mock.patch.object(db0_vfs_core, "CACHE_DIR", cache_dir):
        yield cache_dir