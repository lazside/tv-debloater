#!/usr/bin/env python3
"""TV Debloater — production Android TV / TCL TV debloater (tkinter GUI over adb).

Safety model:
  * PROTECTED packages are never disabled (core TV / Play services).
  * RISKY packages warn before disable (may break casting, launcher, assistant...).
  * Every disable is `pm disable-user --user 0` — fully reversible, nothing is deleted.
  * Every disable/enable is recorded in debloat_history.json, so "Restore all"
    puts the TV back exactly as this tool found it.

Requirements: Python 3 (tkinter included) + adb (auto-detected, see README.txt).
TV: Developer options > ADB debugging ON; TV and PC on the same network.

Run:  double-click this file, or:  python "TV Debloater.pyw"   (--selftest for checks)
"""

import datetime
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")
HISTORY_PATH = os.path.join(APP_DIR, "debloat_history.json")
LOG_PATH = os.path.join(APP_DIR, "debloat.log")

APP_VERSION = "1.0.0"
APP_URL = "https://github.com/lazside/tv-debloater"

ADB_CANDIDATES = [
    os.path.join(APP_DIR, "adb.exe"),
    r"C:\platform-tools\adb.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Android\Sdk\platform-tools\adb.exe"),
    os.path.join(os.environ.get("USERPROFILE", ""), r"AppData\Local\Android\Sdk\platform-tools\adb.exe"),
]

# ---- Safety data -----------------------------------------------------------

# Hard-blocked: disabling any of these can brick the UI or break recovery.
PROTECTED = frozenset({
    "android",
    "com.android.settings",
    "com.android.systemui",
    "com.android.tv",
    "com.android.providers.tv",
    "com.android.shell",
    "com.android.packageinstaller",
    "com.android.bluetooth",
    "com.android.documentsui",
    "com.android.externalstorage",
    "com.google.android.gms",           # Play Services — everything depends on this
    "com.google.android.gsf",
    "com.google.android.packageinstaller",
    "com.google.android.backup",
    "com.tcl.tv",                       # core TV elements (HDMI/AV switching)
    "com.tcl.engineeringmode",
    "com.tcl.systemui",
})

# Curated: package -> (category, short description). Category in recommended|risky.
# Values gathered from real TCL/Google TV debloat lists (see README.txt sources).
CURATED = {
    # ---- Google / Google TV ----
    "com.google.android.videos": ("recommended", "Google TV movie & show storefront"),
    "com.android.vending": ("risky", "Play Store — disabling stops app updates & installs"),
    "com.google.android.youtube": ("recommended", "YouTube app (keep if you use it)"),
    "com.google.android.apps.youtube.kids": ("recommended", "YouTube Kids"),
    "com.google.android.apps.youtube.music": ("recommended", "YouTube Music"),
    "com.google.android.play.games": ("recommended", "Google Play Games"),
    "com.google.android.tvrecommendations": ("recommended", "Content recommendation rows on home screen"),
    "com.google.android.leanbacklauncher.recommendations": ("recommended", "Google 'Shop' row on home screen"),
    "com.google.android.feedback": ("recommended", "Feedback agent (phone home)"),
    "com.google.android.apps.tv.dreamx": ("recommended", "Ambient screensaver / photo frame"),
    "com.google.android.apps.wellbeing": ("recommended", "Digital Wellbeing dashboard"),
    "com.google.android.apps.tachyon": ("recommended", "Google Meet / Duo"),
    "com.google.android.gms.cast.receiver": ("risky", "Chromecast receiver — BREAKS screen casting"),
    "com.google.android.apps.mediashell": ("risky", "Cast media receiver — BREAKS casting"),
    "com.google.android.apps.tv.launcherx": ("risky", "Google TV home launcher — disables home screen! Install FLauncher first"),
    "com.google.android.tvlauncher": ("risky", "Legacy Android TV launcher — same caveat"),
    "com.google.android.apps.tv.home": ("risky", "TV home activity (launcher-related)"),
    "com.google.android.googlequicksearchbox": ("risky", "Google search / assistant"),
    "com.google.android.apps.googleassistant": ("risky", "Google Assistant"),
    "com.google.android.apps.setupwizard": ("risky", "Setup wizard (blocks factory-reset flow if disabled)"),
    "com.google.android.apps.tv.search": ("risky", "TV search (used by assistant)"),
    "com.google.android.tv": ("risky", "Google TV app / content feed"),
    "com.google.android.apps.mediaconnect": ("risky", "Phone-to-TV media connect"),
    "com.google.android.apps.remotecontroller": ("risky", "Phone remote control app"),
    # ---- TCL ----
    "com.tcl.gallery": ("recommended", "TCL Gallery app"),
    "com.tcl.notereminder": ("recommended", "Notes & reminders"),
    "com.tcl.partnercustomizer": ("recommended", "Partner content customizer"),
    "com.tcl.appmarket2": ("recommended", "TCL app store"),
    "com.tcl.messagebox": ("recommended", "TCL message box"),
    "com.tcl.dashboard": ("recommended", "TCL dashboard"),
    "com.tcl.exhibit": ("recommended", "TCL exhibit / display promo"),
    "com.tcl.magiconnectfree": ("recommended", "Magic Connect (phone mirroring)"),
    "com.tcl.ocean.instructions": ("recommended", "Built-in TV instruction manuals"),
    "com.tcl.tvweishi": ("recommended", "TCL video / Weishi"),
    "com.tcl.appstatecontroller": ("recommended", "App lifecycle helper"),
    "com.tcl.MultiScreenInteraction_TV": ("recommended", "Multi-screen interaction"),
    "com.tcl.ui_mediaCenter": ("recommended", "USB media browser"),
    "com.tcl.smartalexa": ("recommended", "Alexa voice integration (keep if you use Alexa)"),
    "com.tcl.livetv": ("recommended", "Live TV tuner app (keep for antenna/cable)"),
    "com.tcl.bi": ("recommended", "TCL telemetry (China builds)"),
    "com.tcl.tshop": ("recommended", "TCL shop (China builds)"),
    "android.autoinstalls.config.tcl.device": ("recommended", "OEM one-shot auto-install manifest"),
    "com.tcl.guard": ("risky", "TCL guard (function unclear — at own risk)"),
    "com.tcl.smarttv": ("risky", "TCL Smart TV extras"),
    "com.tcl.browser": ("risky", "TCL web browser"),
    "com.ktcp.video": ("risky", "VOD client — core video on some China models"),
    "com.netflix.ninja": ("risky", "Netflix (preinstalled) — keep if you use it"),
}

CATEGORY_ORDER = {"recommended": 0, "risky": 1, "unknown": 2, "protected": 3}
CATEGORY_LABEL = {"recommended": "Recommended", "risky": "Risky", "unknown": "Unknown", "protected": "Protected"}


def category_of(pkg: str) -> str:
    if pkg in PROTECTED:
        return "protected"
    if pkg in CURATED:
        return CURATED[pkg][0]
    return "unknown"


def describe(pkg: str) -> str:
    if pkg in CURATED:
        return CURATED[pkg][1]
    if pkg in PROTECTED:
        return "Protected — core system package"
    return "Unrecognized package"


# ---- Settings / history persistence ----------------------------------------

class Settings:
    DEFAULTS = {
        "ip": "192.168.1.100:5555",
        "auto_connect": False,
        "confirm": True,
        "dark_theme": False,
        "allow_risky": False,
        "adb_path": "",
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
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)


def load_history() -> dict[str, list[str]]:
    try:
        with open(HISTORY_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_history(history: dict[str, list[str]]) -> None:
    with open(HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)


def stamp() -> str:
    return datetime.datetime.now().strftime("%H:%M:%S")


# ---- App -------------------------------------------------------------------

class DebloaterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = Settings()
        self.history = load_history()
        self.adb: str | None = self.find_adb()
        self.serial: str | None = None
        self.packages: dict[str, str] = {}
        self.device_info: dict[str, str] = {}
        self.busy = False
        self.q: queue.Queue[tuple] = queue.Queue()

        root.title(f"TV Debloater v{APP_VERSION}")
        root.geometry("900x640")
        root.minsize(760, 520)

        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Export disabled list…", command=self.export_list)
        file_menu.add_command(label="Import list…", command=self.import_list)
        file_menu.add_separator()
        file_menu.add_command(label="Settings…", command=self.open_settings)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.destroy)
        menubar.add_cascade(label="File", menu=file_menu)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="About", command=self.open_about)
        menubar.add_cascade(label="Help", menu=help_menu)
        self.root.config(menu=menubar)

        self._build_ui()
        self.apply_theme()
        self._set_busy(False)

        if not self.adb:
            self._info(f"adb NOT FOUND — download platform-tools, see README.md")
            self.log_msg("⛔ adb binary not found. All actions disabled.\nGet it from https://developer.android.com/tools/releases/platform-tools\nand put adb.exe on PATH, in C:\\platform-tools, or next to this script.")
            return
        self.log_msg(f"✔ adb: {self.adb}\nEnter the TV's IP and press Connect.")
        if self.settings.data["auto_connect"] and self.settings.data["ip"].strip():
            self.root.after(800, self.connect)
        self.root.after(100, self.drain)

    # ---------- UI construction ----------
    def _build_ui(self) -> None:
        # Connection toolbar
        top = ttk.Frame(self.root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="TV IP:").pack(side="left")
        self.ip_var = tk.StringVar(value=self.settings.data["ip"])
        ttk.Entry(top, textvariable=self.ip_var, width=18).pack(side="left", padx=(6, 4))
        self.btn_connect = ttk.Button(top, text="Connect", style="Accent.TButton", command=self.connect)
        self.btn_connect.pack(side="left")
        self.btn_disconnect = ttk.Button(top, text="Disconnect", command=self.disconnect, state="disabled")
        self.btn_disconnect.pack(side="left", padx=4)
        self.btn_refresh = ttk.Button(top, text="Refresh", command=self.refresh, state="disabled")
        self.btn_refresh.pack(side="left")
        self.btn_reboot = ttk.Button(top, text="Reboot TV", command=self.reboot_tv, state="disabled")
        self.btn_reboot.pack(side="left", padx=4)
        self.btn_settings = ttk.Button(top, text="Settings", command=self.open_settings)
        self.btn_settings.pack(side="right")
        # Package toolbar
        tools = ttk.Frame(self.root, padding=(12, 2, 12, 8))
        tools.pack(fill="x")
        ttk.Label(tools, text="Filter:").pack(side="left")
        self.filter_var = tk.StringVar()
        ttk.Entry(tools, textvariable=self.filter_var, width=22).pack(side="left", padx=(6, 4))
        self.filter_var.trace_add("write", lambda *_: self.render())
        ttk.Label(tools, text="Category:").pack(side="left", padx=(12, 4))
        self.cat_var = tk.StringVar(value="All")
        self.cat_combo = ttk.Combobox(tools, textvariable=self.cat_var, state="readonly", width=12,
                                      values=["All", "Recommended", "Risky", "Unknown", "Protected"])
        self.cat_combo.pack(side="left")
        self.cat_var.trace_add("write", lambda *_: self.render())
        self.btn_rec = ttk.Button(tools, text="Select recommended", command=self.select_recommended, state="disabled")
        self.btn_rec.pack(side="right")
        self.btn_all = ttk.Button(tools, text="Select all", command=self.select_all, state="disabled")
        self.btn_all.pack(side="right", padx=4)

        # Package list card
        self._card = tk.Frame(self.root, highlightthickness=1)
        self._card.pack(fill="both", expand=True, padx=12)
        self.tree = ttk.Treeview(self._card, columns=("status", "pkg", "cat"), show="headings", selectmode="extended")
        self.tree.heading("status", text="State")
        self.tree.heading("pkg", text="Package")
        self.tree.heading("cat", text="Category")
        self.tree.column("status", width=80, anchor="center")
        self.tree.column("pkg", width=520)
        self.tree.column("cat", width=110, anchor="center")
        self.tree.pack(fill="both", expand=True, padx=1, pady=1)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        # Action toolbar
        actions = ttk.Frame(self.root, padding=(12, 10))
        actions.pack(fill="x")
        self.btn_disable = ttk.Button(actions, text="Disable selected", style="Accent.TButton",
                                      command=lambda: self.toggle(False), state="disabled")
        self.btn_disable.pack(side="left")
        self.btn_enable = ttk.Button(actions, text="Enable selected", command=lambda: self.toggle(True), state="disabled")
        self.btn_enable.pack(side="left", padx=4)
        self.btn_clear = ttk.Button(actions, text="Clear data", command=self.clear_data, state="disabled")
        self.btn_clear.pack(side="left", padx=4)
        self.btn_restore = ttk.Button(actions, text="Restore all disabled", command=self.restore_all, state="disabled")
        self.btn_restore.pack(side="left")
        self.btn_store = ttk.Button(actions, text="Toggle Play Store", command=self.toggle_store, state="disabled")
        self.btn_store.pack(side="left", padx=4)

        # Log + status
        ttk.Separator(self.root).pack(fill="x", padx=12)
        self.log = tk.Text(self.root, height=7, state="disabled", wrap="word")
        self.log.pack(fill="x", padx=12, pady=(8, 2))
        self.status_var = tk.StringVar(value="Not connected")
        ttk.Label(self.root, textvariable=self.status_var, style="Status.TLabel",
                  padding=(12, 2, 12, 8)).pack(fill="x")

    # ---------- adb helpers ----------
    def find_adb(self) -> str | None:
        if self.settings.data["adb_path"] and os.path.isfile(self.settings.data["adb_path"]):
            return self.settings.data["adb_path"]
        found = shutil.which("adb")
        if found:
            return found
        for p in ADB_CANDIDATES:
            if os.path.isfile(p):
                return p
        return None

    def run(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        assert self.adb is not None, "adb missing"
        return subprocess.run([self.adb, *args], capture_output=True, text=True, timeout=30)

    def safe_run(self, args: list[str]) -> subprocess.CompletedProcess[str] | None:
        try:
            return self.run(args)
        except (subprocess.SubprocessError, OSError) as e:
            self.log_msg(f"✖ adb error: {e}")
            return None

    def log_msg(self, msg: str) -> None:
        self.q.put(("log", msg))

    def _info(self, text: str) -> None:
        self.q.put(("info", text))

    def _hist(self, pkg: str, enabled: bool) -> None:
        self.q.put(("hist", (pkg, enabled)))

    def spawn(self, fn) -> None:
        if self.busy:
            return
        self._set_busy(True)

        def wrap() -> None:
            try:
                fn()
            finally:
                self.q.put(("done", None))

        threading.Thread(target=wrap, daemon=True).start()

    # ---------- connect / refresh ----------
    def connect(self) -> None:
        if self.busy:
            return
        target = self.ip_var.get().strip()
        if not target:
            messagebox.showwarning("TV IP", "Enter the TV's IP address first.")
            return
        if ":" not in target:
            target += ":5555"
        self.settings.data["ip"] = target
        self.settings.save()
        self.spawn(lambda: self._connect(target))

    def _connect(self, target: str) -> None:
        r = self.safe_run(["connect", target])
        self.log_msg(f"> adb connect {target}\n{r.stdout.strip() or r.stderr.strip()}" if r else "")
        r2 = self.safe_run(["devices"])
        if r2:
            for line in r2.stdout.splitlines()[1:]:
                if line.strip().endswith("device"):
                    self.serial = line.split()[0]
                    self.device_info = self._fetch_info()
                    self.q.put(("connected", self.serial))
                    return
        self.log_msg("✖ Connect failed — check IP, ADB debugging ON on the TV, same network.")

    def _fetch_info(self) -> dict[str, str]:
        props = {}
        for key, prop in (("model", "ro.product.model"), ("release", "ro.build.version.release"),
                          ("sdk", "ro.build.version.sdk"), ("density", "ro.sf.lcd_density"),
                          ("maker", "ro.product.manufacturer")):
            r = self.safe_run(["-s", self.serial, "shell", "getprop", prop])
            if r:
                props[key] = r.stdout.strip()
        return props

    def disconnect(self) -> None:
        if self.busy:
            return
        if self.serial:
            self.safe_run(["disconnect", self.serial])
        self.serial = None
        self.device_info = {}
        self.packages = {}
        self._set_connected(False)
        self.render()
        self.log_msg("Disconnected.")

    def refresh(self) -> None:
        if self.busy:
            return
        self.spawn(self._refresh)

    def _refresh(self) -> None:
        if not self.serial:
            return
        self.packages = {}
        for flag in ("-e", "-d"):
            state = "enabled" if flag == "-e" else "disabled"
            r = self.safe_run(["-s", self.serial, "shell", "pm", "list", "packages", flag])
            if not r:
                return
            for line in r.stdout.splitlines():
                pkg = line.strip().removeprefix("package:")
                if pkg:
                    self.packages[pkg] = state
        self.log_msg(f"✔ Found {len(self.packages)} packages ({sum(1 for s in self.packages.values() if s == 'disabled')} disabled).")

    # ---------- package actions ----------
    def toggle(self, enable: bool) -> None:
        if self.busy or not self.serial:
            return
        sel = [self.tree.set(i, "pkg") for i in self.tree.selection()]
        if not sel:
            return
        if enable:
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                    "Enable packages", f"Enable {len(sel)} selected package(s)?"):
                return
            self.spawn(lambda: self._batch(sel, ["enable"], "enable"))
            return
        blocked = [p for p in sel if category_of(p) == "protected"]
        risky = [p for p in sel if category_of(p) == "risky"]
        rec = [p for p in sel if category_of(p) == "recommended"]
        if self.settings.data["confirm"] and not messagebox.askokcancel(
                "Disable packages",
                f"Disable {len(sel) - len(blocked)} of {len(sel)} selected package(s)?\n\n"
                f"● Recommended: {len(rec)}\n● Risky: {len(risky)}\n"
                f"● Protected (will be SKIPPED): {len(blocked)}\n\n"
                f"Everything stays reversible via Restore all."):
            return
        if risky and not self.settings.data["allow_risky"] and not messagebox.askokcancel(
                "Risky packages",
                f"{len(risky)} risky package(s) selected — they can break casting, "
                f"the home screen, or assistant.\n\nContinue?"):
            return
        self.spawn(lambda: self._batch(sel, ["disable-user", "--user", "0"], "disable"))

    def _batch(self, pkgs: list[str], action: list[str], label: str) -> None:
        for pkg in pkgs:
            if label == "disable" and category_of(pkg) == "protected":
                self.log_msg(f"⛔ Skipped protected package: {pkg}")
                continue
            r = self.safe_run(["-s", self.serial, "shell", "pm", *action, pkg])
            if r is None or r.returncode != 0:
                self.log_msg(f"✖ {label} {pkg}: {(r.stderr or r.stdout).strip() if r else 'adb failed'}")
                continue
            self.log_msg(f"✔ {label}d {pkg} — {describe(pkg)}")
            self._hist(pkg, enabled=(label == "enable"))

    def clear_data(self) -> None:
        if self.busy or not self.serial:
            return
        sel = [self.tree.set(i, "pkg") for i in self.tree.selection()]
        if not sel:
            return
        if not messagebox.askokcancel("Clear data",
                                      f"Clear data for {len(sel)} package(s)?\n\n"
                                      f"This logs you out / resets those apps. It does NOT uninstall them."):
            return
        self.spawn(lambda: self._batch(sel, ["clear"], "clear"))

    def restore_all(self) -> None:
        if self.busy or not self.serial:
            return
        hist = self.history.get(self.serial, [])
        if hist:
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                    "Restore all", f"Re-enable the {len(hist)} package(s) this tool disabled on this TV?"):
                return
            targets = list(hist)
        else:
            targets = [p for p, s in self.packages.items() if s == "disabled"]
            if not targets:
                self.log_msg("Nothing disabled on this TV.")
                return
            if not messagebox.askokcancel("Restore all",
                                          f"No history from this tool. Re-enable ALL {len(targets)} "
                                          f"disabled packages found on the TV?"):
                return
        self.spawn(lambda: self._restore_many(targets))

    def _restore_many(self, pkgs: list[str]) -> None:
        for pkg in pkgs:
            r = self.safe_run(["-s", self.serial, "shell", "pm", "enable", pkg])
            if r is None or r.returncode != 0:
                self.log_msg(f"✖ enable {pkg} failed — removing from history: {(r.stderr or r.stdout).strip() if r else ''}")
                self._hist(pkg, enabled=True)  # drop from history either way
                continue
            self.log_msg(f"✔ enabled {pkg} — {describe(pkg)}")
            self._hist(pkg, enabled=True)

    def reboot_tv(self) -> None:
        if self.busy or not self.serial:
            return
        if not messagebox.askokcancel("Reboot", "Reboot the TV? It will disconnect."):
            return
        self.spawn(self._reboot)

    def _reboot(self) -> None:
        r = self.safe_run(["-s", self.serial, "reboot"])
        self.log_msg(f"Rebooting TV… ({r.stdout.strip() if r else 'adb failed'})")
        self.q.put(("disconnected", None))

    # ---------- selection helpers ----------
    def select_recommended(self) -> None:
        self.cat_var.set("Recommended")
        self.tree.selection_remove(*self.tree.selection())
        for i in self.tree.get_children():
            if self.tree.set(i, "cat") == "Recommended":
                self.tree.selection_add(i)

    def select_all(self) -> None:
        for i in self.tree.get_children():
            self.tree.selection_add(i)

    def on_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if sel:
            pkg = self.tree.set(sel[0], "pkg")
            self.status_var.set(f"{pkg} — {describe(pkg)}  [{CATEGORY_LABEL[category_of(pkg)]}]")
        else:
            self._update_status()

    # ---------- rendering ----------
    def drain(self) -> None:
        while not self.q.empty():
            kind, payload = self.q.get_nowait()
            if kind == "log":
                self.log.configure(state="normal")
                self.log.insert("end", f"[{stamp()}] {payload}\n")
                self.log.see("end")
                self.log.configure(state="disabled")
                try:
                    with open(LOG_PATH, "a", encoding="utf-8") as f:
                        f.write(f"[{stamp()}] {payload}\n")
                except OSError:
                    pass
            elif kind == "info":
                self._info_text = payload
                self.status_var.set(payload)
            elif kind == "pkg":
                pkg, state = payload
                self.packages[pkg] = state
            elif kind == "hist":
                pkg, enabled = payload
                self._apply_history(pkg, enabled)
            elif kind == "connected":
                self.serial = payload
                self._set_connected(True)
                self.refresh()
            elif kind == "disconnected":
                self.serial = None
                self._set_connected(False)
            elif kind == "done":
                self.render()
                self._set_busy(False)
        self.root.after(100, self.drain)

    def _apply_history(self, pkg: str, enabled: bool) -> None:
        entry = self.history.setdefault(self.serial or "", [])
        if enabled:
            if pkg in entry:
                entry.remove(pkg)
        elif pkg not in entry:
            entry.append(pkg)
        if self.serial:
            self.history[self.serial] = entry
        save_history(self.history)

    def render(self) -> None:
        self.tree.delete(*self.tree.get_children())
        f = self.filter_var.get().lower()
        cat = {"All": None, "Recommended": "recommended", "Risky": "risky",
               "Unknown": "unknown", "Protected": "protected"}[self.cat_var.get()]
        rows = []
        for pkg, state in self.packages.items():
            c = category_of(pkg)
            if cat and c != cat:
                continue
            if f not in pkg.lower():
                continue
            rows.append((CATEGORY_ORDER[c], pkg, state, c))
        for _, pkg, state, c in sorted(rows):
            self.tree.insert("", "end", values=(state, pkg, CATEGORY_LABEL[c]),
                             tags=(c,))
        self._update_status()

    def _stats_text(self) -> str:
        total = len(self.packages)
        rec = sum(1 for p in self.packages if category_of(p) == "recommended")
        ris = sum(1 for p in self.packages if category_of(p) == "risky")
        dis = sum(1 for s in self.packages.values() if s == "disabled")
        m = self.device_info.get("model", "?")
        rel = self.device_info.get("release", "?")
        return f"{self.serial} • {m} • Android {rel} • {total} apps • {dis} disabled • {rec} recommended • {ris} risky"

    def _update_status(self) -> None:
        if getattr(self, "_info_text", None):
            self.status_var.set(self._info_text)
        elif self.serial:
            self.status_var.set(self._stats_text())
        else:
            self.status_var.set("Not connected")

    # ---------- state / theme ----------
    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for b in (self.btn_connect, self.btn_disconnect, self.btn_refresh, self.btn_reboot,
                  self.btn_disable, self.btn_enable, self.btn_clear, self.btn_restore,
                  self.btn_store, self.btn_rec, self.btn_all):
            b.configure(state=state)

    def _set_connected(self, on: bool) -> None:
        if on:
            self.log_msg(f"✔ Connected: {self.serial}")
        else:
            self._info_text = None
        self._update_status()

    def apply_theme(self) -> None:
        dark = self.settings.data["dark_theme"]
        style = ttk.Style(self.root)
        style.theme_use("clam")
        font = "Segoe UI"

        if dark:
            bg, surface, border, text, muted = "#0f172a", "#1e293b", "#334155", "#e2e8f0", "#94a3b8"
            accent, accent_hover, accent_dis = "#6366f1", "#818cf8", "#3730a3"
            heading_bg, hover_bg = "#1e293b", "#263449"
        else:
            bg, surface, border, text, muted = "#f5f7fa", "#ffffff", "#e2e8f0", "#1e293b", "#64748b"
            accent, accent_hover, accent_dis = "#4f46e5", "#4338ca", "#c7d2fe"
            heading_bg, hover_bg = "#f8fafc", "#eef2f7"

        self._bg = bg
        self.root.configure(bg=bg)
        self._card.configure(bg=surface, highlightbackground=border)

        style.configure(".", font=(font, 10))
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=text)
        style.configure("Status.TLabel", background=bg, foreground=muted)
        style.configure("TCheckbutton", background=bg, foreground=text, focuscolor=bg)

        # Flat outline buttons
        style.configure("TButton", background=surface, foreground=text,
                        bordercolor=border, lightcolor=surface, darkcolor=surface,
                        borderwidth=1, padding=(14, 7))
        style.map("TButton",
                  background=[("pressed", hover_bg), ("active", hover_bg), ("disabled", bg)],
                  foreground=[("disabled", muted)])
        # Filled accent primary buttons
        style.configure("Accent.TButton", background=accent, foreground="#ffffff",
                        bordercolor=accent, lightcolor=accent, darkcolor=accent,
                        font=(font, 10, "bold"), padding=(18, 7))
        style.map("Accent.TButton",
                  background=[("pressed", accent_hover), ("active", accent_hover), ("disabled", accent_dis)],
                  foreground=[("disabled", "#ffffff")])

        # Inputs with accent focus ring
        style.configure("TEntry", fieldbackground=surface, foreground=text,
                        bordercolor=border, lightcolor=surface, darkcolor=surface,
                        borderwidth=1, padding=5)
        style.map("TEntry", bordercolor=[("focus", accent)])
        style.configure("TCombobox", fieldbackground=surface, foreground=text, arrowcolor=muted,
                        bordercolor=border, lightcolor=surface, darkcolor=surface,
                        borderwidth=1, padding=5)
        style.map("TCombobox", bordercolor=[("focus", accent)])

        # Package list
        style.configure("Treeview", background=surface, fieldbackground=surface,
                        foreground=text, rowheight=30, borderwidth=0)
        style.map("Treeview", background=[("selected", accent)], foreground=[("selected", "#ffffff")])
        style.configure("Treeview.Heading", background=heading_bg, foreground=muted,
                        font=(font, 9, "bold"), relief="flat", padding=(8, 9))
        style.map("Treeview.Heading", background=[("active", hover_bg)])
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])  # no dotted focus border

        # Log
        self.log.configure(bg=surface, fg=text, insertbackground=text,
                           highlightthickness=1, highlightbackground=border, highlightcolor=border,
                           font=("Consolas", 9), relief="flat", padx=6, pady=4)

        self.tree.tag_configure("recommended", foreground="#15803d" if not dark else "#4ade80")
        self.tree.tag_configure("risky", foreground="#c2410c" if not dark else "#fb923c")
        self.tree.tag_configure("protected", foreground="#dc2626" if not dark else "#f87171",
                                font=(font, 10, "bold"))
        self.tree.tag_configure("unknown", foreground=text)

    # ---------- settings dialog ----------
    def open_settings(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Settings")
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.geometry("420x300")
        dlg.configure(bg=self._bg)
        s = self.settings.data

        def row(label: str, widget) -> None:
            f = ttk.Frame(dlg, padding=(10, 4))
            f.pack(fill="x")
            ttk.Label(f, text=label, width=22).pack(side="left")
            widget.pack(side="left", fill="x", expand=True)

        ip_v = tk.StringVar(value=s["ip"])
        row("Default TV IP:", ttk.Entry(dlg, textvariable=ip_v, width=20))

        auto_v = tk.BooleanVar(value=s["auto_connect"])
        ttk.Checkbutton(dlg, text="Auto-connect on start", variable=auto_v).pack(anchor="w", padx=12, pady=2)
        conf_v = tk.BooleanVar(value=s["confirm"])
        ttk.Checkbutton(dlg, text="Ask before every operation", variable=conf_v).pack(anchor="w", padx=12, pady=2)
        risky_v = tk.BooleanVar(value=s["allow_risky"])
        ttk.Checkbutton(dlg, text="Allow risky packages without extra warning", variable=risky_v).pack(anchor="w", padx=12, pady=2)
        dark_v = tk.BooleanVar(value=s["dark_theme"])
        ttk.Checkbutton(dlg, text="Dark theme", variable=dark_v).pack(anchor="w", padx=12, pady=2)

        adb_f = ttk.Frame(dlg, padding=(10, 4))
        adb_f.pack(fill="x")
        ttk.Label(adb_f, text="adb path (optional):", width=22).pack(side="left")
        adb_v = tk.StringVar(value=s["adb_path"])
        ttk.Entry(adb_f, textvariable=adb_v, width=20).pack(side="left", fill="x", expand=True)

        def browse() -> None:
            p = filedialog.askopenfilename(parent=dlg, title="Locate adb.exe")
            if p:
                adb_v.set(p)

        ttk.Button(adb_f, text="Browse", command=browse).pack(side="left", padx=4)

        def save() -> None:
            s.update({"ip": ip_v.get().strip(), "auto_connect": auto_v.get(), "confirm": conf_v.get(),
                      "allow_risky": risky_v.get(), "dark_theme": dark_v.get(), "adb_path": adb_v.get().strip()})
            self.settings.save()
            self.ip_var.set(s["ip"])
            if s["adb_path"] or not self.adb:
                self.adb = self.find_adb()
            self.apply_theme()
            dlg.destroy()
            self.log_msg("Settings saved.")

        ttk.Button(dlg, text="Save", style="Accent.TButton", command=save).pack(pady=10)

    # ---------- export / import ----------
    def export_list(self) -> None:
        if not self.serial:
            messagebox.showinfo("Export", "Connect to a TV first.")
            return
        path = filedialog.asksaveasfilename(title="Export disabled list",
                                            defaultextension=".json",
                                            initialfile="tv-debloat-list.json",
                                            filetypes=[("JSON", "*.json")])
        if not path:
            return
        data = {"format": 1, "tool": "TV Debloater", "version": APP_VERSION,
                "device": self.serial,
                "disabled": sorted(p for p, s in self.packages.items() if s == "disabled")}
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError as e:
            messagebox.showerror("Export", f"Could not write file:\n{e}")
            return
        self.log_msg(f"✔ Exported {len(data['disabled'])} disabled packages to {path}")

    def import_list(self) -> None:
        if self.busy:
            return
        if not self.serial:
            messagebox.showinfo("Import", "Connect to a TV first.")
            return
        path = filedialog.askopenfilename(title="Import package list",
                                          filetypes=[("JSON", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            messagebox.showerror("Import", f"Could not read file:\n{e}")
            return
        pkgs = data.get("disabled") if isinstance(data, dict) else data
        if not isinstance(pkgs, list) or not pkgs:
            messagebox.showerror("Import", "No \"disabled\" list found in file.")
            return
        present = [p for p in pkgs if p in self.packages]
        if not present:
            self.log_msg("✖ None of the listed packages are installed on this TV.")
            return
        blocked = sum(1 for p in present if category_of(p) == "protected")
        risky = [p for p in present if category_of(p) == "risky"]
        if not messagebox.askokcancel(
                "Import & disable",
                f"Disable {len(present)} package(s) from the file?\n"
                f"(protected, will be skipped: {blocked}; risky: {len(risky)})"):
            return
        if risky and not self.settings.data["allow_risky"] and not messagebox.askokcancel(
                "Risky packages", f"{len(risky)} risky package(s) in this list. Continue?"):
            return
        self.spawn(lambda: self._batch(present, ["disable-user", "--user", "0"], "disable"))

    # ---------- store / about ----------
    def toggle_store(self) -> None:
        if self.busy or not self.serial:
            return
        pkg = "com.android.vending"
        if self.packages.get(pkg) == "disabled":
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                    "Play Store", "Enable the Play Store again?"):
                return
            self.spawn(lambda: self._batch([pkg], ["enable"], "enable"))
        else:
            if not messagebox.askokcancel(
                    "Play Store",
                    "Disable the Play Store?\n\nStops app updates & installs from the store.\n"
                    "Reversible via Enable / Restore all."):
                return
            self.spawn(lambda: self._batch([pkg], ["disable-user", "--user", "0"], "disable"))

    def open_about(self) -> None:
        dark = self.settings.data["dark_theme"]
        txt = "#e2e8f0" if dark else "#1e293b"
        muted = "#94a3b8" if dark else "#64748b"
        accent = "#818cf8" if dark else "#4f46e5"
        dlg = tk.Toplevel(self.root)
        dlg.title("About TV Debloater")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=self._bg)
        body = tk.Frame(dlg, bg=self._bg, padx=24, pady=16)
        body.pack()
        tk.Label(body, bg=self._bg, fg=txt, font=("Segoe UI", 14, "bold"),
                 text=f"TV Debloater v{APP_VERSION}").pack()
        tk.Label(body, bg=self._bg, fg=muted, font=("Segoe UI", 9),
                 text="Android TV / TCL TV debloater over adb — reversible, safe.").pack(pady=(4, 12))
        tk.Label(body, bg=self._bg, fg=txt, font=("Segoe UI", 9),
                 text="MIT License © 2026 lazside").pack()
        link = tk.Label(body, bg=self._bg, fg=accent, font=("Segoe UI", 9, "underline"),
                        cursor="hand2", text=APP_URL)
        link.pack(pady=(2, 10))
        link.bind("<Button-1>", lambda _e: webbrowser.open(APP_URL))
        ttk.Button(dlg, text="Close", style="Accent.TButton", command=dlg.destroy).pack(pady=(0, 12))


# ---- Self-test --------------------------------------------------------------

def selftest() -> int:
    assert category_of("com.tcl.tv") == "protected"
    assert category_of("com.android.settings") == "protected"
    assert category_of("com.google.android.gms") == "protected"
    assert category_of("com.google.android.videos") == "recommended"
    assert category_of("com.tcl.gallery") == "recommended"
    assert category_of("com.google.android.apps.tv.launcherx") == "risky"
    assert category_of("com.acme.random") == "unknown"
    assert category_of("com.android.vending") == "risky"
    assert APP_VERSION.count(".") == 2
    assert describe("com.tcl.gallery").startswith("TCL Gallery")
    p = os.path.join(tempfile.gettempdir(), "tvdebloat_selftest.json")
    try:
        s = Settings(path=p)
        s.data["ip"] = "10.0.0.9"
        s.data["dark_theme"] = False
        s.save()
        s2 = Settings(path=p)
        assert s2.data["ip"] == "10.0.0.9" and s2.data["dark_theme"] is False
    finally:
        if os.path.exists(p):
            os.remove(p)
    print("SELFTEST OK — categorize / protect / settings verified")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    root = tk.Tk()
    DebloaterApp(root)
    root.mainloop()
