# TV Debloater

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-lightgrey)

A production-grade, GUI-based debloater for Android TV / Google TV / **TCL** televisions. Connects to your TV over adb and disables preinstalled bloatware — safely and **reversibly**.

![TV Debloater screenshot](docs/screenshot.png)

## Why this exists

Smart TVs ship with dozens of apps you never asked for: storefronts, telemetry, games, assistant integrations. They slow down the UI, phone home, and clutter the home screen. This tool gives you a curated, categorized view of every package on the TV — and lets you disable the junk with one click, with safety rails so you don't brick your TV.

## Features

- 🔒 **Safe by design** — disables via `pm disable-user` only; nothing is ever uninstalled
- 🛡️ **Protected packages** — Play Services, Settings, core TCL services and launchers are hard-blocked
- 🏷️ **Curated categories** — every known package is classified as *Recommended*, *Risky*, or *Protected* (from real TCL/Google TV debloat lists)
- ⚠️ **Risky warnings** — casting, launcher and assistant packages demand an extra confirmation
- ↩️ **Undo last action** — `Ctrl+Z` reverses the batch you just ran, package by package
- ↩️ **Restore all disabled** — every action is logged to `debloat_history.json`; one button puts the TV back exactly as you found it
- 📦 **Export / Import** — save your disabled list and re-apply it to another TV
- 📄 **CSV report export** — full package inventory (app, version, state, category, system)
- 🎮 **Play Store toggle** — disable/enable the store in one click
- 📊 **Live stats** — total / disabled / recommended / risky counts in the status bar
- ℹ️ **Package details panel** — select any app to see version, install/update dates, size, UID, system & running state (from `dumpsys package`)
- 📝 **Friendly app names + version column** for every package
- 🔀 **Sortable columns** — click any header to sort; the choice is remembered
- 🖱️ **Right-click context menu** — disable / enable / force-stop / clear data / copy package ID
- 🎚️ **Filters** — Disabled only / System only / name, **description and category** (search "telemetry" or "risky")
- ↕️ **Scrollable package list** with a themed scrollbar
- 🎨 **Refined light & dark themes**
- ⚡ **Fast** — bulk actions are batched into a handful of adb calls instead of one per app, adb runs hidden (no console flashes), details are cached and debounced
- ⏹️ **Progress bar + Cancel** — long batches report progress and can be stopped between chunks
- 🔌 **Restart adb server** — clears a wedged `device offline` connection and reconnects
- 📂 **Open / clear the log file** from the File menu
- 🪟 **Remembers your window** size, position and sort order
- ⌨️ **Shortcuts** — `Ctrl+F` filter, `F5`/`Ctrl+R` refresh, `Ctrl+D`/`Ctrl+E` disable/enable, `Ctrl+A` select all, `Ctrl+Z` undo
- 🖱️ **Double-click a row** to toggle it; right-click → refresh details
- 🛠️ **Settings** — default IP, auto-connect, confirmations, warnings, adb path
- 🔄 **Check for updates** — Help → Check for updates, or automatically on start (toggle in Settings)
- 🖼️ **App icon** — for the window and the packaged exe
- ❓ **In-app setup guide** — Help → "How to set up the TV"
- 🖥️ **Device info** — model, Android version, package counts

## Requirements

- **Python 3.10+** (standard library only — tkinter, json, subprocess, urllib)
- **adb** (Android platform-tools) — [download here](https://developer.android.com/tools/releases/platform-tools) and put `adb.exe` on PATH, in `C:\platform-tools`, or next to the script (auto-detected)
- A TCL / Google TV / Android TV with **Developer options → ADB debugging** enabled

## Getting started

1. Download `TV Debloater.pyw` (or clone this repo).
2. On the TV: **Settings → About → click the build number 7 times**, then **Developer options → ADB debugging: ON**.
3. Note the TV's IP (**Settings → Network**). The TV and PC must be on the same network.
4. Run the app (double-click, or `python "TV Debloater.pyw"`), enter the IP, press **Connect**.

![TV Debloater screenshot](docs/screenshot.png)

## Safety model

| Category | Color | Behavior |
| --- | --- | --- |
| **Recommended** | green | Safe to disable for most people |
| **Risky** | orange | Extra confirmation required — can break casting, home screen, assistant |
| **Protected** | red | Never disabled by the tool — core system packages |
| **Unknown** | default | Not in the curated list; your call |

Every operation is reversible. If something feels wrong, press **Restore all disabled** — the TV returns to its previous state.

> ⚠️ If you disable a launcher (marked Risky), install a replacement launcher like [FLauncher](https://github.com/alfrix/flauncher) *first*, or the TV will boot to a blank home screen.

## Command line

```bash
python "TV Debloater.pyw"               # launch the GUI
python "TV Debloater.pyw" --selftest    # run built-in logic checks
python "TV Debloater.pyw" --smoke       # off-screen UI smoke test (no TV needed)
```

## Files

```text
TV Debloater.pyw      launcher (double-click this)
tvdebloater/
  app.py              GUI + adb logic (DebloaterApp)
  packages.py         curated package safety data — edit to extend the list
  storage.py          settings + history persistence
  smoke.py            headless UI smoke test — fake adb, no TV required
pyproject.toml        project metadata (also drives Pyright)
docs/screenshot.png   UI screenshot for the README
```

| Runtime file | Purpose |
| --- | --- |
| `settings.json` | Your preferences + window state (created next to the launcher, git-ignored) |
| `debloat_history.json` | Disabled-package history per TV — drives Restore all (git-ignored) |
| `debloat.log` | Timestamped log of every action (git-ignored) |

Build the `.exe`:

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "TV Debloater" "TV Debloater.pyw"
```

## Extending the curated list

The `CURATED` dict at the top of `tvdebloater/packages.py` maps package names to `(category, description)`:

```python
"com.tcl.appmarket2": ("recommended", "TCL app store"),
"com.google.android.apps.tv.launcherx": ("risky", "Google TV home launcher — disables home screen!"),
```

Add your own packages there and they get classified automatically. Package names vary by model and region — packages that don't exist on your TV simply never appear.

## Contributing

PRs welcome! Things that would help:

- Package lists from other TV brands (Samsung Tizen, LG webOS, Hisense VIDAA…)
- Verified classifications from more TCL/Google TV models
- Localization
- Packaging as a standalone `.exe` (PyInstaller)

Before opening a PR, please run both built-in checks — they need no TV and leave
nothing behind:

```bash
python "TV Debloater.pyw" --selftest   # pure logic: curation, batch parsing, settings
python "TV Debloater.pyw" --smoke      # drives the real widgets against a fake TV
```

## License

[MIT](LICENSE) © 2026 lazside

*Curated package data compiled from public sources: [llaumgui/TCL-debloater](https://gist.github.com/llaumgui/e39fdbafc920edacf42fdff6d8ab3a0a), [gaesa/TCLDebloater](https://github.com/gaesa/TCLDebloater), [chrissy-dev/debloat-tlc-android-tv](https://github.com/chrissy-dev/debloat-tlc-android-tv), [0x4f53](https://gist.github.com/0x4f53/27bee9a0069f7bd6a2aa9eb60bb10d1e), and the [Universal Android Debloater](https://github.com/Universal-Debloater-Alliance/universal-android-debloater-next-generation) project.*
