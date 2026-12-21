#!/usr/bin/env python3
"""Build the Promzone Yuzhniy station base (Paket C showcase).

Applies the placements to the prom_station_base studio project via
the placement API, generates the spawn Lua via the project service,
validates quests/dialogs/smart-terrain design, and writes the
gated export tree outside the repo.

Usage:
    python3 tools/build_promzone_base.py \
        [--output /tmp/promzone-base-export] \
        [--all-spawn /path/to/gamedata/spawns/all.spawn]

--all-spawn is optional and read-only: when given, the definition is
also validated against the parsed promzona entities/graph (GVID
range, hazard distances, existing patrols) and the station analysis
is included in the report.  Game data is never copied or committed.
Exit code is non-zero when any gate blocks the export.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import promzone_base_service as base  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="/tmp/promzone-base-export",
                        help="export directory (outside the repo)")
    parser.add_argument("--all-spawn", default="",
                        help="optional read-only all.spawn for "
                             "site validation")
    parser.add_argument("--zip", default="",
                        help="also package the gated export tree as "
                             "an MO2-installable zip at this path "
                             "(outside the repo)")
    args = parser.parse_args()

    parsed = None
    analysis = None
    if args.all_spawn:
        import spawn_parser
        data = Path(args.all_spawn).read_bytes()
        parsed = spawn_parser.parse_all_spawn(data)
        analysis = base.analyse_station(parsed)

    applied = base.apply_to_studio_project(switch_back=True)
    if not applied.get("ok"):
        print(json.dumps({"ok": False, "stage": "apply",
                          "applied": {k: v for k, v in applied.items()
                                      if k != "lua_code"}},
                         indent=2, ensure_ascii=False))
        return 1
    exported = base.export_base(args.output, applied["lua_code"],
                                parsed=parsed)
    mo2_zip = None
    if args.zip and exported["ok"]:
        # Only a gate-passed tree is packaged; a blocked export
        # never becomes an installable archive.
        mo2_zip = base.write_mo2_zip(args.output, args.zip)
    report = {
        "ok": exported["ok"] and (mo2_zip is None or mo2_zip["ok"]),
        "analysis": analysis,
        "applied": {k: v for k, v in applied.items() if k != "lua_code"},
        "export": exported,
        "mo2_zip": mo2_zip,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
