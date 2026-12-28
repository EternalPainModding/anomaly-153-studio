#!/usr/bin/env python3
"""Hard caps for untrusted .db0 archive metadata and VFS mounts.

Kept in one place so the TOC parser, LZO decoder, VFS indexer and mount
layer all enforce the same limits.
"""
from __future__ import annotations

# Sanity caps for untrusted archive metadata (a crafted .db0 must not be
# able to force multi-GB allocations).
MAX_ENTRY_SIZE = 512 * 1024 * 1024
MAX_TOC_SIZE = 64 * 1024 * 1024
MAX_TOC_ENTRIES = 500_000
MAX_VFS_ENTRIES = 1_000_000
MAX_MOUNT_FILES = 20_000
MAX_MOUNT_TOTAL_BYTES = 4 * 1024 * 1024 * 1024
