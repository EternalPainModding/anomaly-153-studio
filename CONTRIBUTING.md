# Contributing

Thanks for your interest in Anomaly Studio. This project is an early alpha, developed in
small, verified slices. Please read these ground rules before opening a pull request.

## Ground rules

1. **English only.** All code, comments, commit messages, logs, UI strings and docs are in
   English (EN). Game-data parsing of Cyrillic/legacy files is unaffected by this rule.
2. **Vanilla S.T.A.L.K.E.R. Anomaly 1.5.3 only.** Do not target other packs or installs.
3. **Hands off user and game data.** Never modify `projects/`, `exports/`,
   `addons_input/` or `.studio_cache/`. Game archives are read read-only.
4. **No game assets.** Do not commit game files, extracted archives or any copyrighted
   content. Everything here is MIT-licensed code and its own assets.
5. **No vendor/model names in product docs, UI or commits.** Automation tooling is described
   generically.

## Development setup

- **Python 3.10+**, standard library only for `backend/` (`dependencies = []`). Optional
  extras must degrade gracefully.
- **Frontend:** plain ES modules, HTML and CSS served directly. No npm, no bundler, no
  build step.
- Run the editor: `python3 backend/server.py` (web mode) or the provided launcher.

## Before you push

Every change must be verified — not asserted:

```bash
# Python syntax on touched files
python3 -m py_compile <touched .py files>

# JavaScript syntax
node --check frontend/*.js frontend/modules/*.js

# Full Python suite — must be 100% green
python3 -m unittest discover -s tests

# Node test files
for f in tests/*_node_test.js; do node "$f" || echo "FAIL $f"; done

# Project release check
python3 cli/release_gate_check.py
```

## Pull request requirements

- **One concern per PR.** Small, self-contained slices are reviewed and merged far faster
  than sweeping rewrites.
- **Tests come with the fix.** Bug fixes add a regression test that fails without the fix.
- **Never weaken a test to go green.** No skips, no loosened assertions, no mock success.
- **Keep files focused.** Aim for roughly 400–500 lines per hand-written module; the size
  guard rejects new files above the cap and any growth of existing files.
- **Keep behaviour stable.** Refactors must not change behaviour; the full suite must stay
  green.
- **Commit messages** should state what changed and why, in English.

## Reporting bugs

Open an issue with:

- the version/branch and commit,
- your OS and how you launched the editor,
- exact steps to reproduce,
- what you expected vs. what happened,
- relevant console or log output (redact any personal paths).

For security issues, see [SECURITY.md](SECURITY.md) instead — do not use public issues.

## License

By contributing, you agree that your contributions are licensed under the project's MIT
License (see [LICENSE](LICENSE)).
