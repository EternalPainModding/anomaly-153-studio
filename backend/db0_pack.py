#!/usr/bin/env python3
"""Packing a gamedata tree into a compatible S.T.A.L.K.E.R. Anomaly .db0.

Thin facade: the strict packer (cp1251 names/header, fail-closed on an
unrepresentable name) lives in :mod:`db0_pack_writer`.
"""
from __future__ import annotations

from db0_pack_writer import (  # noqa: E402
    Db0NameEncodingError,
    pack_directory_to_db0,
)

__all__ = ["Db0NameEncodingError", "pack_directory_to_db0"]
