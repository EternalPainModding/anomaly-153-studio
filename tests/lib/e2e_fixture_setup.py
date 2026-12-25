#!/usr/bin/env python3
"""Prepare hermetic Studio settings + VFS for headless Playwright E2E (M5.1).

Writes config/studio_settings.local.json so the backend uses the
tests/fixtures/e2e_anomaly tree (synthetic level.cform + spawns generated
at setup time) without a real Anomaly installation.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from lib.e2e_game_fixture_bytes import ensure_e2e_anomaly_gamedata  # noqa: E402
FIXTURE = ROOT / "tests" / "fixtures" / "e2e_anomaly"
LOCAL = ROOT / "config" / "studio_settings.local.json"


def main() -> int:
    ensure_e2e_anomaly_gamedata(FIXTURE)
    cform = FIXTURE / "gamedata" / "levels" / "l01_escape" / "level.cform"
    if not cform.is_file():
        print(f"E2E fixture generation failed under {FIXTURE}", file=sys.stderr)
        return 1
    LOCAL.parent.mkdir(parents=True, exist_ok=True)
    base = json.loads((ROOT / "config" / "studio_settings.json").read_text(encoding="utf-8"))
    base.update({
        "anomaly_path": str(FIXTURE.resolve()),
        "mo2_path": "",
        "first_run_completed": True,
        "setup_completed": True,
        "e2e_hermetic": True,
    })
    LOCAL.write_text(json.dumps(base, indent=2) + "\n", encoding="utf-8")

    cfg_loose = FIXTURE / "gamedata" / "configs"
    cfg_loose.mkdir(parents=True, exist_ok=True)
    sample_ltx = cfg_loose / "alife.ltx"
    if not sample_ltx.is_file():
        sample_ltx.write_text("; E2E fixture\n[dog]\nname = e2e_dog\n", encoding="cp1251")

    mount_cfg = ROOT / ".studio_cache" / "vfs_mount" / "configs"
    mount_cfg.mkdir(parents=True, exist_ok=True)
    (mount_cfg / "alife.ltx").write_bytes(sample_ltx.read_bytes())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())