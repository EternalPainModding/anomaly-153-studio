# Installing Anomaly Studio

> This file used to be a full copy of the README and went stale (it still
> described `v0.1.0-alpha`). The canonical installation and usage guide is
> **[README.md](README.md)** — always follow that one.

## Standalone release

Download the archive for your system from
[GitHub Releases](https://github.com/EternalPainModding/anomaly-153-studio/releases)
and follow the Quick Start in the README.

## Running from source

Requirements: Python 3.10+ (the core has no mandatory third-party
dependencies; see `pyproject.toml` for optional extras such as texture
support, Lua simulation, and the native GTK window).

```bash
# Local web mode on http://127.0.0.1:8780 (Windows / Linux):
python3 backend/server.py

# Or the native desktop window (Linux GTK/WebKit2):
python3 backend/native_desktop_app.py
```

The web mode binds to `127.0.0.1` only and protects its local API with a
per-start session token (set automatically as a cookie when the UI loads).
Do not expose the port to your network.

## Running the tests

```bash
python3 -m unittest discover -s tests
```

## Safety note

Anomaly Studio is an early alpha / tech demo. Always back up your
`gamedata/` folder, savegames, and Mod Organizer 2 profiles before testing
exported mods in-game.
