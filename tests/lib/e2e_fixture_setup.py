#!/usr/bin/env python3
"""Prepare hermetic Studio settings + VFS for headless Playwright E2E (M5.1).

Generates synthetic ``tests/fixtures/e2e_anomaly`` gamedata (level.cform +
spawns). Writes Studio settings only when ``ANOMALY_STUDIO_E2E=1`` and/or
``ANOMALY_STUDIO_E2E_SETTINGS`` points at a config file (never the developer's
live ``config/studio_settings.local.json`` during unit tests).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from lib.e2e_game_fixture_bytes import ensure_e2e_anomaly_gamedata  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "e2e_anomaly"
DEFAULT_LOCAL = ROOT / "config" / "studio_settings.local.json"


def _e2e_settings_target() -> Path | None:
    """Return the settings path to write, or None when setup must not touch disk."""
    override = os.environ.get("ANOMALY_STUDIO_E2E_SETTINGS", "").strip()
    if override:
        return Path(override).expanduser()
    if os.environ.get("ANOMALY_STUDIO_E2E", "").strip() == "1":
        return DEFAULT_LOCAL
    return None


def write_e2e_studio_settings(local_path: Path, fixture_root: Path = FIXTURE) -> None:
    local_path.parent.mkdir(parents=True, exist_ok=True)
    base = json.loads((ROOT / "config" / "studio_settings.json").read_text(encoding="utf-8"))
    base.update({
        "anomaly_path": str(fixture_root.resolve()),
        "mo2_path": "",
        "first_run_completed": True,
        "setup_completed": True,
        "e2e_hermetic": True,
    })
    local_path.write_text(json.dumps(base, indent=2) + "\n", encoding="utf-8")

    cfg_loose = fixture_root / "gamedata" / "configs"
    cfg_loose.mkdir(parents=True, exist_ok=True)
    sample_ltx = cfg_loose / "alife.ltx"
    if not sample_ltx.is_file():
        sample_ltx.write_text("; E2E fixture\n[dog]\nname = e2e_dog\n", encoding="cp1251")

    mount_cfg = ROOT / ".studio_cache" / "vfs_mount" / "configs"
    mount_cfg.mkdir(parents=True, exist_ok=True)
    (mount_cfg / "alife.ltx").write_bytes(sample_ltx.read_bytes())


def main() -> int:
    ensure_e2e_anomaly_gamedata(FIXTURE)
    cform = FIXTURE / "gamedata" / "levels" / "l01_escape" / "level.cform"
    if not cform.is_file():
        print(f"E2E fixture generation failed under {FIXTURE}", file=sys.stderr)
        return 1

    target = _e2e_settings_target()
    if target is not None:
        write_e2e_studio_settings(target, FIXTURE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())