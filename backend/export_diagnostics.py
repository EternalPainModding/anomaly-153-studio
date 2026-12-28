"""Shared export warning/error envelopes.

Every diagnostic is a JSON-safe dict with an English and Russian copy
so CLI and HTTP callers surface the same message.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

# Historical logger name shared by the split export modules so log
# capture and callers see the same name as the monolithic module.
logger = logging.getLogger("export_bundle")


def _warn(code: str, message: str) -> Dict[str, Any]:
    return {"severity": "WARN", "code": code, "message_en": message,
            "message_ru": message}


def _error(code: str, message: str) -> Dict[str, Any]:
    return {"severity": "ERROR", "code": code, "message_en": message,
            "message_ru": message}
