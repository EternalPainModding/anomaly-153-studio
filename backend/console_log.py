#!/usr/bin/env python3
"""
backend/console_log.py — Console / Log Ring Buffer + Structured Error Handler.

Extracted from backend/v010_core_service.py (de-monolith slice 2 / M2.1).
Provides:
1. Console / Log Ring Buffer (`INFO`, `WARN`, `ERROR`, `SPAWN_CHECK`)
   with EN + RU messages.
2. Structured Error Handler (`make_error_response`).

Backward compatibility: v010_core_service re-exports all names from this
module, so existing importers and tests keep working through the `v010`
namespace (module-level names patchable via `mock.patch.object(v010, "NAME")`.
"""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Locking model note (HTTP server and native IPC pool call these services
# from several threads):
# - _LOG_LOCK guards CONSOLE_LOGS/_LOG_SEQ.
# ---------------------------------------------------------------------------
_LOG_LOCK = threading.RLock()

# ---------------------------------------------------------------------------
# 1. CONSOLE / LOG PANEL RING BUFFER (EN + RU)
# ---------------------------------------------------------------------------
CONSOLE_LOGS: List[Dict[str, Any]] = []
_LOG_SEQ = 0


def append_log(
    level: str,
    msg_en: str,
    msg_ru: Optional[str] = None,
    category: str = "system",
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Append an entry to the console log ring buffer (max 500 entries)."""
    global _LOG_SEQ
    with _LOG_LOCK:
        _LOG_SEQ += 1
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        entry = {
            "id": _LOG_SEQ,
            "ts": ts,
            "level": level.upper(),  # INFO, WARN, ERROR, SPAWN_CHECK
            "category": category,
            "msg_en": msg_en,
            "msg_ru": msg_ru or msg_en,
            "details": details or {},
        }
        CONSOLE_LOGS.append(entry)
        if len(CONSOLE_LOGS) > 500:
            del CONSOLE_LOGS[: len(CONSOLE_LOGS) - 500]
        return entry


def get_logs(since_id: int = 0, level_filter: str = "ALL") -> Dict[str, Any]:
    """Return log entries with id > since_id, optionally filtered by level."""
    lvl = (level_filter or "ALL").upper()
    with _LOG_LOCK:
        items = [
            e
            for e in CONSOLE_LOGS
            if e["id"] > since_id
            and (
                lvl == "ALL"
                or e["level"] == lvl
                or (lvl == "SPAWN_CHECK" and e["category"] == "spawn_check")
            )
        ]
        latest_id = _LOG_SEQ
        if CONSOLE_LOGS:
            latest_id = max(latest_id, max(e["id"] for e in CONSOLE_LOGS))
        return {
            "ok": True,
            "logs": items,
            "latest_id": latest_id,
            "total_buffered": len(CONSOLE_LOGS),
        }


def clear_logs() -> Dict[str, Any]:
    """Clear the console log ring buffer and record an INFO entry."""
    with _LOG_LOCK:
        CONSOLE_LOGS.clear()
        append_log("INFO", "Console log cleared.", "Журнал консоли очищен.", category="system")
        return {"ok": True, "logs": list(CONSOLE_LOGS), "latest_id": _LOG_SEQ}


def make_error_response(
    code: str,
    msg_en: str,
    msg_ru: str = "",
    hint_en: str = "",
    hint_ru: str = "",
    exc: Optional[Exception] = None,
) -> Dict[str, Any]:
    """Build a structured error dict and append an ERROR entry to the log."""
    detail = f" ({type(exc).__name__}: {exc})" if exc else ""
    append_log("ERROR", f"[{code}] {msg_en}{detail}", f"[{code}] {msg_ru}{detail}", category="error")
    return {
        "ok": False,
        "code": code,
        "error": f"{msg_en}{detail}",
        "message_en": f"{msg_en}{detail}",
        "message_ru": f"{msg_ru}{detail}",
        "hint_en": hint_en,
        "hint_ru": hint_ru or hint_en,
    }
