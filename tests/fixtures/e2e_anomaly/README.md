# Hermetic Playwright E2E fixture root

`tests/lib/e2e_fixture_setup.py` points `studio_settings.local.json` at this directory and **generates** synthetic `level.cform` / `.spawn` files at runtime (they are not committed; the release gate forbids bundled game assets).

Committed content: `gamedata/configs/alife.ltx` (tiny LTX sample for the Tab 4 editor workflow).