"""Settings + history persistence and path resolution for TV Debloater.

When frozen with PyInstaller, all runtime files (settings, history, log)
live next to the executable instead of inside the bundle.
"""

import datetime
import json
import os
import sys


def app_dir() -> str:
    if getattr(sys, "frozen", False):  # PyInstaller bundle
        return os.path.dirname(sys.executable)
    # package dir -> repo root (settings/history/log live next to the launcher)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


APP_DIR = app_dir()
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")
HISTORY_PATH = os.path.join(APP_DIR, "debloat_history.json")
LOG_PATH = os.path.join(APP_DIR, "debloat.log")


class Settings:
    DEFAULTS = {
        "ip": "192.168.1.100:5555",
        "auto_connect": False,
        "confirm": True,
        "dark_theme": False,
        "allow_risky": False,
        "adb_path": "",
        "check_updates": True,
        # Window + view state, written on close and on every sort change.
        "window": "1020x720",
        "sort_key": "app",
        "sort_rev": False,
    }

    def __init__(self, path: str | None = None):
        self.path = path or SETTINGS_PATH
        self.data = dict(self.DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data.update(json.load(f))
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except OSError:
            pass  # best-effort persistence; never crash the app on a write failure


def load_history() -> dict[str, list[str]]:
    try:
        with open(HISTORY_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_history(history: dict[str, list[str]]) -> None:
    try:
        with open(HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except OSError:
        pass  # best-effort persistence; never crash the app on a write failure


def stamp() -> str:
    return datetime.datetime.now().strftime("%H:%M:%S")
