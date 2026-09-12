# Changelog

## [Unreleased]

### Changed

- 🎨 **Light theme rebuilt.** Every color now lives in one `LIGHT` / `DARK`
  table (`app.py`) instead of being re-declared in each style and dialog:
  cooler canvas, softer indigo row selection instead of a solid color block,
  deeper "Recommended" green and calmer "Risky" amber, taller rows, roomier
  toolbars, an "Activity log" label, and a themed scrollbar
- 🪟 Help / About / Settings dialogs pull their colors from the same palette and
  size themselves to their content, centered over the window
- 🧹 Removed the now-unused `self._bg` attribute
- 📸 `docs/screenshot.png` re-shot for the new light theme

### Added

- Vertical scrollbar for the package list

### Fixed

- **The UI could go permanently silent.** `drain()` used `return` on the
  "update check failed (offline)" branch, which exited the message pump for the
  rest of the session — log lines, the status bar and "connected" events all
  froze. The pump now re-arms itself at the top of `drain()`
- **"adb not found" was invisible.** The queue pump was started *after* the
  early return for a missing `adb.exe`, so the error never reached the log or
  the status bar
- Settings dialog no longer clips its Save button (`420x300` fixed geometry
  removed; the window now fits its content)
- 📄 README claimed Python 3.8+; the code needs 3.10+ (`X | Y` annotations)
- 📄 README's code blocks were closed with a *```text* fence, which is not a
  valid closing fence — three blocks rendered wrong on GitHub
- 🔢 `pyproject.toml` version (1.1.0) had drifted from `APP_VERSION` (1.5.0)

## [1.5.0] — 2026-08-08

### Added

- 🖼️ **App icon** — window + exe (indigo checkmark)
- ❓ **How to set up the TV** help dialog (Help menu)
- 🔄 **Check for updates** — Help menu or silently on start (settings toggle),
  compares against GitHub releases, opens the release page when newer
- 📦 **GitHub Actions release workflow** — building and attaching the exe is
  now automatic on every `v*` tag push
- 📝 Log file capped at 512 KB (keeps the last 256 KB)

## [1.4.0] — 2026-08-08

### Fixed

- **Apps now load automatically after connecting** — a race made `refresh()`
  silently no-op while the connect operation was still busy, so the list stayed
  empty until you pressed Refresh manually

### Added

- **Disabled only** filter in the Category dropdown — shows just disabled apps
- **Clear filters** button (resets text, category, system-only)
- **Sort arrows** (▲/▼) on column headers
- **Multi-select count** — status bar shows "N packages selected"
- Last-refresh timestamp in the status bar

## [1.3.0] — 2026-08-08

### Performance

- **No more flashing cmd windows** — every adb call now runs with
  `CREATE_NO_WINDOW`, so the UI no longer flashes consoles on Windows and
  package selection / refresh feel instant

### Added

- Double-click a package to disable/enable it instantly
- **Disable all recommended** bulk button (curated safe list, one confirm)
- **System only** checkbox — filter to system apps
- Filter/status shows "showing X of Y" when filters are active
- Keyboard shortcuts: `Ctrl+F` focus filter, `Ctrl+R` / `F5` refresh,
  `Ctrl+D` disable, `Ctrl+E` enable, `Ctrl+A` select all
- Right-click → **Refresh details** (re-fetch package info)

## [1.2.0] — 2026-08-08

### Added

- Package details panel — select any app to see version, install/update dates,
  size, UID, system-app and running state (from `dumpsys package`)
- Friendly app names (curated `LABELS` + derived labels) shown in the list
- Version column for every package (`pm list packages --show-versionname`)
- Sortable columns — click any header to sort, click again to reverse
- Right-click context menu — disable / enable / force-stop / clear data / copy ID
- Force-stop action (`am force-stop`)
- CSV report export — full package inventory (app, package, version, state, category, system)
- Filter now matches friendly names too
- System-app detection shown in list stats and details

### Fixed

- Clear data no longer records packages as "disabled" in history
- "Cleared" log wording (was "cleard")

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
