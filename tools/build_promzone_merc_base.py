#!/usr/bin/env python3
"""Build the Promzone mercenary base + living ecosystem.

Collision gate: every prom_merc_* id is checked against ids found
in the New Levels loose gamedata (configs/scripts, read-only) and
the station base definition.  Game data is never copied/committed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import promzone_merc_service as merc  # noqa: E402

_ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{2,}")


def collect_external_ids(new_levels_gamedata: str) -> set:
    ids = set()
    if new_levels_gamedata:
        root = Path(new_levels_gamedata)
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in (
                    ".ltx", ".xml", ".script"):
                try:
                    text = path.read_text(encoding="cp1251",
                                          errors="replace")
                except OSError:
                    continue
                ids.update(_ID_RE.findall(text))
    import promzone_base_service as station
    ids.update(p["name"] for p in station.PLACEMENTS)
    ids.update(station.NPC_SECTIONS)
    ids.update(q["id"] for q in station.QUESTS)
    ids.update(d["id"] for ds in station.DIALOGS.values() for d in ds)
    return ids


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="/tmp/promzone-merc-export")
    parser.add_argument("--all-spawn", default="")
    parser.add_argument("--new-levels-gamedata", default="",
                        help="read-only New Levels gamedata for the "
                             "collision id scan")
    parser.add_argument("--zip", default="")
    args = parser.parse_args()

    parsed = analysis = None
    if args.all_spawn:
        import spawn_parser
        parsed = spawn_parser.parse_all_spawn(
            Path(args.all_spawn).read_bytes())
        analysis = merc.analyse_site(parsed)
    external_ids = collect_external_ids(args.new_levels_gamedata)
    collision = merc.collision_check(external_ids)
    if not collision["ok"]:
        print(json.dumps({"ok": False, "stage": "collision",
                          "collision": collision}, indent=2))
        return 1
    applied = merc.apply_to_studio_project(switch_back=True)
    if not applied.get("ok"):
        print(json.dumps({"ok": False, "stage": "apply",
                          "applied": {k: v for k, v in applied.items()
                                      if k != "lua_code"}}, indent=2))
        return 1
    exported = merc.export_base(args.output, applied["lua_code"],
                                parsed=parsed,
                                external_ids=external_ids)
    mo2_zip = None
    if args.zip and exported["ok"]:
        mo2_zip = merc.write_mo2_zip(args.output, args.zip)
    report = {"ok": exported["ok"] and (mo2_zip is None or mo2_zip["ok"]),
              "analysis": analysis, "collision": collision,
              "external_id_count": len(external_ids),
              "applied": {k: v for k, v in applied.items()
                          if k != "lua_code"},
              "export": exported, "mo2_zip": mo2_zip}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
