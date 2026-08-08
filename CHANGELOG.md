# Changelog

## [1.1.0] — 2026-08-08

### Added

- Modular code structure (`tvdebloater/` package): `app.py` (GUI + adb logic), `packages.py` (curated safety data), `storage.py` (persistence)
- `pyproject.toml` project metadata (MIT, Python 3.10+)
- PyInstaller packaging — build a standalone `TV Debloater.exe` (no Python needed)

## [1.0.0] — 2026-08-08

Initial open-source release.

### Added

- Modern GUI (light & dark themes) over adb — connect by TV IP, browse all packages
- Curated Recommended / Risky / Protected classification (TCL + Google TV lists)
- Hard-blocked protected packages; risky packages require extra confirmation
- Disable / Enable / Clear data per package; bulk "Select recommended"
- Restore all disabled — history-backed, fully reversible (`pm disable-user`)
- Play Store toggle button
- Export / Import disabled-package list (re-apply on another TV)
- Filter by name and category; live stats in the status bar
- Settings: default IP, auto-connect, confirmations, warnings, adb path
- Reboot TV, device info (model, Android version), timestamped log
- `--selftest` command-line check
