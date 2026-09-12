"""TV Debloater — GUI application (tkinter over adb).

Imports:  curated data from `packages`, persistence from `storage`.
Entry point is `TV Debloater.pyw` (launcher).
"""

import contextlib
import csv
import datetime
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import urllib.request
import webbrowser
from tkinter import filedialog, messagebox, ttk
from typing import Literal

from .packages import (
    CATEGORY_LABEL,
    CATEGORY_ORDER,
    category_of,
    describe,
    label_of,
)
from .storage import APP_DIR, LOG_PATH, Settings, load_history, save_history, stamp

APP_VERSION = "1.5.0"
APP_URL = "https://github.com/lazside/tv-debloater"

# ---------- theme ------------------------------------------------------------
# Every color the UI uses comes from one of these two tables, so the ttk styles
# and the hand-built tk dialogs can never drift apart again. Both tables share
# the same keys; `apply_theme()` picks one and stores it as `self._c`.
FONT = "Segoe UI"
MONO_FONT = "Consolas"

LIGHT = {
    "bg": "#f4f6fb",  # app canvas
    "surface": "#ffffff",  # cards, inputs, rows
    "surface_alt": "#eef1f8",  # toolbars / subtle fills
    "border": "#e4e7f0",
    "border_strong": "#d5dae7",
    "divider": "#e8ebf3",
    "text": "#1b2233",
    "muted": "#6b7489",
    "accent": "#4f46e5",
    "accent_hover": "#4338ca",
    "accent_press": "#3730a3",
    "accent_disabled": "#c5c9f4",
    "on_accent": "#ffffff",
    "sel_bg": "#e7e9ff",  # soft indigo tint, not a wall of color
    "sel_fg": "#312e81",
    "heading_bg": "#fafbfe",
    "heading_fg": "#7a8299",
    "hover_bg": "#eef1f8",
    "log_bg": "#fbfcfe",
    "recommended": "#0f7b52",
    "risky": "#b45309",
    "protected": "#d92d20",
    "unknown": "#1b2233",
}

DARK = {
    "bg": "#0f172a",
    "surface": "#1e293b",
    "surface_alt": "#263449",
    "border": "#334155",
    "border_strong": "#475569",
    "divider": "#334155",
    "text": "#e2e8f0",
    "muted": "#94a3b8",
    "accent": "#6366f1",
    "accent_hover": "#818cf8",
    "accent_press": "#4f46e5",
    "accent_disabled": "#3730a3",
    "on_accent": "#ffffff",
    "sel_bg": "#4338ca",
    "sel_fg": "#ffffff",
    "heading_bg": "#1e293b",
    "heading_fg": "#94a3b8",
    "hover_bg": "#263449",
    "log_bg": "#16203a",
    "recommended": "#4ade80",
    "risky": "#fb923c",
    "protected": "#f87171",
    "unknown": "#e2e8f0",
}

# Past-tense log labels per batch action.
PAST_TENSE = {
    "disable": "disabled",
    "enable": "enabled",
    "clear": "cleared",
    "force-stop": "force-stopped",
}


def human_bytes(n: str | int) -> str:
    size: float
    try:
        size = int(n)
    except (TypeError, ValueError):
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}" if size < 10 else f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def parse_version(v: str) -> tuple[int, ...]:
    out: list[int] = []
    for x in v.strip().lstrip("vV").split("."):
        try:
            out.append(int(x))
        except ValueError:
            continue
    return tuple(out)


ADB_CANDIDATES = [
    os.path.join(APP_DIR, "adb.exe"),
    r"C:\platform-tools\adb.exe",
    os.path.join(
        os.environ.get("LOCALAPPDATA", ""), r"Android\Sdk\platform-tools\adb.exe"
    ),
    os.path.join(
        os.environ.get("USERPROFILE", ""),
        r"AppData\Local\Android\Sdk\platform-tools\adb.exe",
    ),
]


class DebloaterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = Settings()
        self.history = load_history()
        self.adb: str | None = self.find_adb()
        self.serial: str | None = None
        self.packages: dict[str, str] = {}
        self.device_info: dict[str, str] = {}
        self.versions: dict[str, str] = {}
        self.system: set[str] = set()
        self.details_cache: dict[str, dict[str, str]] = {}
        self.sort_key = str(self.settings.data.get("sort_key") or "app")
        self.sort_rev = bool(self.settings.data.get("sort_rev"))
        self.busy = False
        self.cancel = threading.Event()  # Cancel button: workers stop between packages
        self.undo: list[tuple[str, str]] = []  # last batch: [(pkg, "disable"|"enable")]
        self.q: queue.Queue[tuple] = queue.Queue()
        self._info_text: str | None = None
        self._pending_refresh = False
        self._details_seq = 0  # stale-detail guard: newest selection wins
        self._log_lines = 0
        self.last_refresh = ""

        root.title(f"TV Debloater v{APP_VERSION}")
        root.geometry(str(self.settings.data.get("window") or "1020x720"))
        root.minsize(820, 560)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        icon = os.path.join(APP_DIR, "assets", "icon.ico")
        if os.path.exists(icon):
            with contextlib.suppress(tk.TclError):
                root.iconbitmap(default=icon)

        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Export disabled list…", command=self.export_list)
        file_menu.add_command(label="Export report (CSV)…", command=self.export_csv)
        file_menu.add_command(label="Import list…", command=self.import_list)
        file_menu.add_separator()
        file_menu.add_command(label="Restart adb server", command=self.restart_adb)
        file_menu.add_command(label="Open log file", command=self.open_log)
        file_menu.add_command(label="Clear log", command=self.clear_log)
        file_menu.add_separator()
        file_menu.add_command(label="Settings…", command=self.open_settings)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.on_close)
        menubar.add_cascade(label="File", menu=file_menu)
        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(
            label="Undo last action", command=self.undo_last, accelerator="Ctrl+Z"
        )
        edit_menu.add_separator()
        edit_menu.add_command(
            label="Select all", command=self.select_all, accelerator="Ctrl+A"
        )
        edit_menu.add_command(label="Select recommended", command=self.select_recommended)
        edit_menu.add_command(label="Select disabled", command=self.select_disabled)
        edit_menu.add_separator()
        edit_menu.add_command(label="Clear filters", command=self.clear_filters)
        edit_menu.add_command(
            label="Copy package ID", command=self.copy_pkg, accelerator="Ctrl+C"
        )
        menubar.add_cascade(label="Edit", menu=edit_menu)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="How to set up the TV…", command=self.open_help)
        help_menu.add_command(
            label="Check for updates…",
            command=lambda: threading.Thread(
                target=self._check_updates, args=(True,), daemon=True
            ).start(),
        )
        help_menu.add_separator()
        help_menu.add_command(label="About", command=self.open_about)
        menubar.add_cascade(label="Help", menu=help_menu)
        self.root.config(menu=menubar)

        self._build_ui()
        self._bind_shortcuts()
        self.apply_theme()
        self._set_busy(False)
        # Start the queue pump *before* any early return: otherwise a missing
        # adb.exe would leave the error message sitting in the queue forever.
        self.root.after(100, self.drain)

        if not self.adb:
            self._info("adb NOT FOUND — download platform-tools, see README.md")
            self.log_msg(
                "⛔ adb binary not found. All actions disabled.\nGet it from https://developer.android.com/tools/releases/platform-tools\nand put adb.exe on PATH, in C:\\platform-tools, or next to this script."
            )
            return
        self.log_msg(f"✔ adb: {self.adb}\nEnter the TV's IP and press Connect.")
        if self.settings.data["auto_connect"] and self.settings.data["ip"].strip():
            self.root.after(800, self.connect)
        if self.settings.data["check_updates"]:
            threading.Thread(
                target=self._check_updates, args=(False,), daemon=True
            ).start()

    # ---------- UI construction ----------
    def _build_ui(self) -> None:
        # Connection toolbar
        top = ttk.Frame(self.root, padding=(16, 14, 16, 6))
        top.pack(fill="x")
        ttk.Label(top, text="TV IP:").pack(side="left")
        self.ip_var = tk.StringVar(value=self.settings.data["ip"])
        ttk.Entry(top, textvariable=self.ip_var, width=18).pack(
            side="left", padx=(6, 8)
        )
        self.btn_connect = ttk.Button(
            top, text="Connect", style="Accent.TButton", command=self.connect
        )
        self.btn_connect.pack(side="left")
        self.btn_disconnect = ttk.Button(
            top, text="Disconnect", command=self.disconnect, state="disabled"
        )
        self.btn_disconnect.pack(side="left", padx=4)
        self.btn_refresh = ttk.Button(
            top, text="Refresh", command=self.refresh, state="disabled"
        )
        self.btn_refresh.pack(side="left")
        self.btn_reboot = ttk.Button(
            top, text="Reboot TV", command=self.reboot_tv, state="disabled"
        )
        self.btn_reboot.pack(side="left", padx=4)
        self.btn_settings = ttk.Button(top, text="Settings", command=self.open_settings)
        self.btn_settings.pack(side="right")
        # Package toolbar
        tools = ttk.Frame(self.root, padding=(16, 4, 16, 10))
        tools.pack(fill="x")
        ttk.Label(tools, text="Filter:").pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_entry = ttk.Entry(tools, textvariable=self.filter_var, width=22)
        self.filter_entry.pack(side="left", padx=(6, 8))
        self.filter_var.trace_add("write", lambda *_: self.render())
        ttk.Label(tools, text="Category:").pack(side="left", padx=(16, 6))
        self.cat_var = tk.StringVar(value="All")
        self.cat_combo = ttk.Combobox(
            tools,
            textvariable=self.cat_var,
            state="readonly",
            width=12,
            values=["All", "Disabled", "Recommended", "Risky", "Unknown", "Protected"],
        )
        self.cat_combo.pack(side="left")
        self.cat_var.trace_add("write", lambda *_: self.render())
        self.sys_only = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            tools, text="System only", variable=self.sys_only, command=self.render
        ).pack(side="left", padx=(16, 0))
        self.btn_clearf = ttk.Button(
            tools, text="Clear filters", command=self.clear_filters
        )
        self.btn_clearf.pack(side="left", padx=(10, 0))
        self.btn_rec = ttk.Button(
            tools,
            text="Select recommended",
            command=self.select_recommended,
            state="disabled",
        )
        self.btn_rec.pack(side="right")
        self.btn_all = ttk.Button(
            tools, text="Select all", command=self.select_all, state="disabled"
        )
        self.btn_all.pack(side="right", padx=6)

        # Package list card
        self._card = tk.Frame(self.root, highlightthickness=1)
        self._card.pack(fill="both", expand=True, padx=16, pady=(0, 2))
        self.tree = ttk.Treeview(
            self._card,
            columns=("app", "pkg", "version", "status", "cat"),
            show="headings",
            selectmode="extended",
        )
        columns: list[tuple[str, str, int, Literal["w", "center"]]] = [
            ("app", "App", 170, "w"),
            ("pkg", "Package", 340, "w"),
            ("version", "Version", 70, "center"),
            ("status", "State", 70, "center"),
            ("cat", "Category", 100, "center"),
        ]
        self._heading_text: dict[str, str] = {}
        for col, text, width, anchor in columns:
            self._heading_text[col] = text
            self.tree.heading(col, text=text, command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=width, anchor=anchor)
        # The list routinely holds 100+ packages — give it a real scrollbar.
        self.vsb = ttk.Scrollbar(self._card, orient="vertical", command=self.tree.yview)
        self.vsb.pack(side="right", fill="y", padx=(0, 1), pady=1)
        self.tree.configure(yscrollcommand=self.vsb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Button-3>", self.on_right_click)
        self.tree.bind("<Double-1>", self.on_double_click)
        self.ctx = tk.Menu(self.root, tearoff=0)
        self.ctx.add_command(label="Show details", command=self.show_details)
        self.ctx.add_command(label="Refresh details", command=self.refresh_details)
        self.ctx.add_separator()
        self.ctx.add_command(label="Disable", command=lambda: self.toggle(False))
        self.ctx.add_command(label="Enable", command=lambda: self.toggle(True))
        self.ctx.add_command(label="Force stop", command=self.force_stop)
        self.ctx.add_command(label="Clear data", command=self.clear_data)
        self.ctx.add_separator()
        self.ctx.add_command(label="Copy package ID", command=self.copy_pkg)

        # Action toolbar
        actions = ttk.Frame(self.root, padding=(16, 12, 16, 4))
        actions.pack(fill="x")
        self.btn_disable = ttk.Button(
            actions,
            text="Disable selected",
            style="Accent.TButton",
            command=lambda: self.toggle(False),
            state="disabled",
        )
        self.btn_disable.pack(side="left")
        self.btn_enable = ttk.Button(
            actions,
            text="Enable selected",
            command=lambda: self.toggle(True),
            state="disabled",
        )
        self.btn_enable.pack(side="left", padx=6)
        self.btn_clear = ttk.Button(
            actions, text="Clear data", command=self.clear_data, state="disabled"
        )
        self.btn_clear.pack(side="left", padx=6)
        self.btn_restore = ttk.Button(
            actions,
            text="Restore all disabled",
            command=self.restore_all,
            state="disabled",
        )
        self.btn_restore.pack(side="left")
        self.btn_store = ttk.Button(
            actions,
            text="Toggle Play Store",
            command=self.toggle_store,
            state="disabled",
        )
        self.btn_store.pack(side="left", padx=6)
        self.btn_allrec = ttk.Button(
            actions,
            text="Disable all recommended",
            command=self.disable_all_recommended,
            state="disabled",
        )
        self.btn_allrec.pack(side="right")

        # Details panel (selected package info)
        self.det = ttk.Frame(self.root, padding=(16, 4))
        self.det.pack(fill="x")
        self.det_vars: dict[str, tk.StringVar] = {}
        fields = [
            "App",
            "Version",
            "Installed",
            "Updated",
            "Size",
            "Package",
            "UID",
            "System app",
            "Running",
            "Category",
        ]
        for i, name in enumerate(fields):
            var = tk.StringVar(value="—")
            self.det_vars[name] = var
            cell = ttk.Frame(self.det)
            cell.grid(row=i // 5, column=i % 5, sticky="w", padx=(0, 22), pady=1)
            ttk.Label(cell, text=f"{name}:", style="Field.TLabel").pack(side="left")
            ttk.Label(cell, textvariable=var).pack(side="left", padx=(4, 0))

        # Log + status
        ttk.Separator(self.root).pack(fill="x", padx=16)
        ttk.Label(
            self.root, text="Activity log", style="Field.TLabel", padding=(16, 10, 16, 0)
        ).pack(fill="x")
        self.log = tk.Text(self.root, height=7, state="disabled", wrap="word")
        self.log.pack(fill="x", padx=16, pady=(4, 4))
        self.status_var = tk.StringVar(value="Not connected")
        ttk.Label(
            self.root,
            textvariable=self.status_var,
            style="Status.TLabel",
            padding=(16, 2, 16, 10),
        ).pack(fill="x")

    # ---------- adb helpers ----------
    def find_adb(self) -> str | None:
        if self.settings.data["adb_path"] and os.path.isfile(
            self.settings.data["adb_path"]
        ):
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
        # GUI apps spawn adb constantly; without CREATE_NO_WINDOW every call
        # flashes a console window on Windows and slows the UI down.
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        return subprocess.run(
            [self.adb, *args], capture_output=True, text=True, timeout=30, **kwargs
        )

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
        self.log_msg(
            f"> adb connect {target}\n{r.stdout.strip() or r.stderr.strip()}"
            if r
            else ""
        )
        r2 = self.safe_run(["devices"])
        if r2:
            for line in r2.stdout.splitlines()[1:]:
                if line.strip().endswith("device"):
                    self.serial = line.split()[0]
                    self.device_info = self._fetch_info()
                    self.q.put(("connected", self.serial))
                    return
        self.log_msg(
            "✖ Connect failed — check IP, ADB debugging ON on the TV, same network."
        )

    def _fetch_info(self) -> dict[str, str]:
        serial = self.serial
        if serial is None:
            return {}
        props = {}
        for key, prop in (
            ("model", "ro.product.model"),
            ("release", "ro.build.version.release"),
            ("sdk", "ro.build.version.sdk"),
            ("density", "ro.sf.lcd_density"),
            ("maker", "ro.product.manufacturer"),
        ):
            r = self.safe_run(["-s", serial, "shell", "getprop", prop])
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
        self.versions = {}
        self.system = set()
        self.details_cache = {}
        self._set_connected(False)
        self.render()
        self.log_msg("Disconnected.")

    def refresh(self) -> None:
        if self.busy:
            return
        self.spawn(self._refresh)

    def _refresh(self) -> None:
        serial = self.serial
        if serial is None:
            return
        self.packages = {}
        for flag in ("-e", "-d"):
            state = "enabled" if flag == "-e" else "disabled"
            r = self.safe_run(["-s", serial, "shell", "pm", "list", "packages", flag])
            if not r:
                return
            for line in r.stdout.splitlines():
                pkg = line.strip().removeprefix("package:")
                if pkg:
                    self.packages[pkg] = state
        # System apps and versions come in bulk from one call each.
        r = self.safe_run(["-s", serial, "shell", "pm", "list", "packages", "-s"])
        if r:
            self.system = {
                line.strip().removeprefix("package:")
                for line in r.stdout.splitlines()
                if line.strip()
            }
        r = self.safe_run(
            ["-s", serial, "shell", "pm", "list", "packages", "--show-versionname"]
        )
        if r:
            for line in r.stdout.splitlines():
                body = line.strip().removeprefix("package:")
                pkg, _, ver = body.partition(" versionName:")
                if pkg:
                    self.versions[pkg] = ver
        self.details_cache.clear()
        self.last_refresh = stamp()
        self.log_msg(
            f"✔ Found {len(self.packages)} packages ({sum(1 for s in self.packages.values() if s == 'disabled')} disabled, {len(self.system)} system)."
        )

    # ---------- package actions ----------
    def toggle(self, enable: bool) -> None:
        if self.busy or not self.serial:
            return
        sel = [self.tree.set(i, "pkg") for i in self.tree.selection()]
        if not sel:
            return
        if enable:
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                "Enable packages", f"Enable {len(sel)} selected package(s)?"
            ):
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
            f"Everything stays reversible via Restore all.",
        ):
            return
        if (
            risky
            and not self.settings.data["allow_risky"]
            and not messagebox.askokcancel(
                "Risky packages",
                f"{len(risky)} risky package(s) selected — they can break casting, "
                f"the home screen, or assistant.\n\nContinue?",
            )
        ):
            return
        self.spawn(lambda: self._batch(sel, ["disable-user", "--user", "0"], "disable"))

    def _batch(self, pkgs: list[str], action: list[str], label: str) -> None:
        serial = self.serial
        if serial is None:
            return
        for pkg in pkgs:
            if label == "disable" and category_of(pkg) == "protected":
                self.log_msg(f"⛔ Skipped protected package: {pkg}")
                continue
            cmd = (
                ["-s", serial, "shell", "am", "force-stop", pkg]
                if label == "force-stop"
                else ["-s", serial, "shell", "pm", *action, pkg]
            )
            r = self.safe_run(cmd)
            if r is None or r.returncode != 0:
                self.log_msg(
                    f"✖ {PAST_TENSE[label]} {pkg}: {(r.stderr or r.stdout).strip() if r else 'adb failed'}"
                )
                continue
            self.log_msg(f"✔ {PAST_TENSE[label]} {pkg} — {describe(pkg)}")
            if label in ("disable", "enable"):
                self._hist(pkg, enabled=(label == "enable"))

    def clear_data(self) -> None:
        if self.busy or not self.serial:
            return
        sel = [self.tree.set(i, "pkg") for i in self.tree.selection()]
        if not sel:
            return
        if not messagebox.askokcancel(
            "Clear data",
            f"Clear data for {len(sel)} package(s)?\n\n"
            f"This logs you out / resets those apps. It does NOT uninstall them.",
        ):
            return
        self.spawn(lambda: self._batch(sel, ["clear"], "clear"))

    def restore_all(self) -> None:
        if self.busy or not self.serial:
            return
        hist = self.history.get(self.serial, [])
        if hist:
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                "Restore all",
                f"Re-enable the {len(hist)} package(s) this tool disabled on this TV?",
            ):
                return
            targets = list(hist)
        else:
            targets = [p for p, s in self.packages.items() if s == "disabled"]
            if not targets:
                self.log_msg("Nothing disabled on this TV.")
                return
            if not messagebox.askokcancel(
                "Restore all",
                f"No history from this tool. Re-enable ALL {len(targets)} "
                f"disabled packages found on the TV?",
            ):
                return
        self.spawn(lambda: self._restore_many(targets))

    def _restore_many(self, pkgs: list[str]) -> None:
        serial = self.serial
        if serial is None:
            return
        for pkg in pkgs:
            r = self.safe_run(["-s", serial, "shell", "pm", "enable", pkg])
            if r is None or r.returncode != 0:
                self.log_msg(
                    f"✖ enable {pkg} failed — removing from history: {(r.stderr or r.stdout).strip() if r else ''}"
                )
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
        serial = self.serial
        if serial is None:
            return
        r = self.safe_run(["-s", serial, "reboot"])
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

    def on_right_click(self, event) -> None:
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.tree.selection_set(item)
        try:
            self.ctx.tk_popup(event.x_root, event.y_root)
        finally:
            self.ctx.grab_release()

    def show_details(self) -> None:
        sel = self.tree.selection()
        if sel:
            self.on_select()

    def force_stop(self) -> None:
        if self.busy or not self.serial:
            return
        sel = [self.tree.set(i, "pkg") for i in self.tree.selection()]
        if not sel:
            return
        self.spawn(lambda: self._batch(sel, ["force-stop"], "force-stop"))

    def copy_pkg(self) -> None:
        sel = [self.tree.set(i, "pkg") for i in self.tree.selection()]
        if sel:
            self.root.clipboard_clear()
            self.root.clipboard_append(sel[0])
            self.log_msg(f"📋 Copied: {sel[0]}")

    def refresh_details(self) -> None:
        sel = self.tree.selection()
        if sel:
            pkg = self.tree.set(sel[0], "pkg")
            self.details_cache.pop(pkg, None)
            self.on_select()

    def on_double_click(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel or self.busy or not self.serial:
            return
        pkg = self.tree.set(sel[0], "pkg")
        if category_of(pkg) == "protected":
            self.log_msg(f"⛔ Protected — cannot toggle: {pkg}")
            return
        if self.packages.get(pkg) == "disabled":
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                "Enable", f"Enable {label_of(pkg)}?"
            ):
                return
            self.spawn(lambda: self._batch([pkg], ["enable"], "enable"))
        else:
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                "Disable", f"Disable {label_of(pkg)}?\n\n{describe(pkg)}"
            ):
                return
            self.spawn(
                lambda: self._batch([pkg], ["disable-user", "--user", "0"], "disable")
            )

    def disable_all_recommended(self) -> None:
        if self.busy or not self.serial:
            return
        targets = [
            p
            for p, s in self.packages.items()
            if category_of(p) == "recommended" and s == "enabled"
        ]
        if not targets:
            self.log_msg("No enabled recommended packages.")
            return
        if not messagebox.askokcancel(
            "Disable all recommended",
            f"Disable all {len(targets)} recommended packages?\n\n"
            f"These are the curated safe list (storefronts, gallery, telemetry…).\n"
            f"Everything stays reversible via Restore all.",
        ):
            return
        self.spawn(
            lambda: self._batch(targets, ["disable-user", "--user", "0"], "disable")
        )

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-f>", lambda _e: self.filter_entry.focus_set())
        self.root.bind("<Control-r>", lambda _e: self.refresh())
        self.root.bind("<F5>", lambda _e: self.refresh())
        self.root.bind("<Control-d>", lambda _e: self.toggle(False))
        self.root.bind("<Control-e>", lambda _e: self.toggle(True))
        self.root.bind("<Control-a>", self._select_all_evt)

    def _select_all_evt(self, _event=None) -> str:
        self.select_all()
        return "break"

    def on_select(self, _event=None) -> None:
        sel: list[str] = list(self.tree.selection())
        if not sel:
            self._update_status()
            self._show_details(None, None)
            return
        if len(sel) > 1:
            self.status_var.set(f"{len(sel)} packages selected")
        pkg = self.tree.set(sel[0], "pkg")
        if len(sel) == 1:
            self.status_var.set(
                f"{label_of(pkg)} — {describe(pkg)}  [{CATEGORY_LABEL[category_of(pkg)]}]"
            )
        if pkg in self.details_cache:
            self._show_details(pkg, self.details_cache[pkg])
        else:
            threading.Thread(
                target=self._fetch_details, args=(pkg,), daemon=True
            ).start()

    def _fetch_details(self, pkg: str) -> None:
        serial = self.serial
        if serial is None:
            return
        info: dict[str, str] = {}
        r = self.safe_run(["-s", serial, "shell", "dumpsys", "package", pkg])
        if r:
            keys = (
                "versionName",
                "versionCode",
                "firstInstallTime",
                "lastUpdateTime",
                "installerPackageName",
                "codePath",
                "dataDir",
                "userId",
                "codeSize",
                "dataSize",
            )
            for line in r.stdout.splitlines():
                k, _, v = line.strip().partition("=")
                if k in keys and not info.get(k):
                    info[k] = v
        r2 = self.safe_run(["-s", serial, "shell", "pidof", pkg])
        info["running"] = "yes" if r2 and r2.stdout.strip() else "no"
        info["system"] = "yes" if pkg in self.system else "no"
        info.setdefault("versionName", self.versions.get(pkg, "—"))
        self.details_cache[pkg] = info
        self.q.put(("details", pkg))

    def _show_details(self, pkg: str | None, info: dict[str, str] | None) -> None:
        if pkg is None or info is None:
            for var in self.det_vars.values():
                var.set("—")
            return

        def parse_size(v: str | None) -> int:
            try:
                return int(v or 0)
            except ValueError:
                return 0

        total = parse_size(info.get("codeSize")) + parse_size(info.get("dataSize"))
        self.det_vars["App"].set(label_of(pkg))
        self.det_vars["Version"].set(info.get("versionName", "—"))
        self.det_vars["Installed"].set(info.get("firstInstallTime", "—"))
        self.det_vars["Updated"].set(info.get("lastUpdateTime", "—"))
        self.det_vars["Size"].set(human_bytes(total) if total else "—")
        self.det_vars["Package"].set(pkg)
        self.det_vars["UID"].set(info.get("userId", "—"))
        self.det_vars["System app"].set(info.get("system", "—"))
        self.det_vars["Running"].set(info.get("running", "—"))
        self.det_vars["Category"].set(CATEGORY_LABEL[category_of(pkg)])

    # ---------- rendering ----------
    def drain(self) -> None:
        # Re-arm the pump *first*: several branches below bail out early, and a
        # stray `return` used to kill the message loop for the rest of the
        # session (the log, status bar and "connected" events all go silent).
        self.root.after(100, self.drain)
        while not self.q.empty():
            kind, payload = self.q.get_nowait()
            if kind == "log":
                self.log.configure(state="normal")
                self.log.insert("end", f"[{stamp()}] {payload}\n")
                self.log.see("end")
                self.log.configure(state="disabled")
                try:
                    # Cap the log file so it never grows unbounded.
                    self._log_lines = getattr(self, "_log_lines", 0) + 1
                    if (
                        self._log_lines % 200 == 0
                        and os.path.exists(LOG_PATH)
                        and os.path.getsize(LOG_PATH) > 512 * 1024
                    ):
                        with open(LOG_PATH, encoding="utf-8", errors="ignore") as f:
                            tail = f.read()[-256 * 1024 :]
                        with open(LOG_PATH, "w", encoding="utf-8") as f:
                            f.write(tail)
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
                # refresh() no-ops while the connect op still holds the busy
                # flag, so defer it until the pending op reports "done".
                self._pending_refresh = True
            elif kind == "disconnected":
                self.serial = None
                self._set_connected(False)
            elif kind == "details":
                pkg = payload
                sel = self.tree.selection()
                if sel and self.tree.set(sel[0], "pkg") == pkg:
                    self._show_details(pkg, self.details_cache.get(pkg))
            elif kind == "updates":
                latest, notify = payload
                if latest == "error":
                    if notify:
                        messagebox.showwarning(
                            "Check for updates", "Could not reach GitHub — are you offline?"
                        )
                    continue
                newer = parse_version(latest) > parse_version(APP_VERSION)
                if newer:
                    self.log_msg(f"ℹ Version {latest} is available (you have v{APP_VERSION}).")
                    if notify and messagebox.askyesno(
                        "Update available",
                        f"TV Debloater {latest} is available (you have v{APP_VERSION}).\n\n"
                        f"Open the release page?",
                    ):
                        webbrowser.open(f"{APP_URL}/releases/tag/{latest}")
                elif notify:
                    messagebox.showinfo(
                        "Check for updates", f"You're up to date (v{APP_VERSION})."
                    )
            elif kind == "done":
                self.render()
                self._set_busy(False)
                if self._pending_refresh:
                    self._pending_refresh = False
                    self.refresh()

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

    def sort_by(self, col: str) -> None:
        if self.sort_key == col:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_key, self.sort_rev = col, False
        for c, text in self._heading_text.items():
            arrow = ""
            if c == self.sort_key:
                arrow = " ▲" if not self.sort_rev else " ▼"
            self.tree.heading(c, text=text + arrow)
        self.render()

    def clear_filters(self) -> None:
        self.filter_var.set("")
        self.cat_var.set("All")
        self.sys_only.set(False)
        self.render()

    def render(self) -> None:
        self.tree.delete(*self.tree.get_children())
        f = self.filter_var.get().lower()
        cat = {
            "All": None,
            "Disabled": "disabled",
            "Recommended": "recommended",
            "Risky": "risky",
            "Unknown": "unknown",
            "Protected": "protected",
        }[self.cat_var.get()]
        rows = []
        for pkg, state in self.packages.items():
            c = category_of(pkg)
            if cat == "disabled":
                if state != "disabled":
                    continue
            elif cat and c != cat:
                continue
            if self.sys_only.get() and pkg not in self.system:
                continue
            if f not in pkg.lower() and f not in label_of(pkg).lower():
                continue
            rows.append((pkg, state, c))
        key = {
            "app": lambda r: label_of(r[0]).lower(),
            "pkg": lambda r: r[0],
            "version": lambda r: self.versions.get(r[0], ""),
            "status": lambda r: r[1],
            "cat": lambda r: CATEGORY_ORDER[r[2]],
        }[self.sort_key]
        rows.sort(key=key, reverse=self.sort_rev)
        for pkg, state, c in rows:
            self.tree.insert(
                "",
                "end",
                values=(
                    label_of(pkg),
                    pkg,
                    self.versions.get(pkg, "—"),
                    state,
                    CATEGORY_LABEL[c],
                ),
                tags=(c,),
            )
        self._update_status()

    def _stats_text(self) -> str:
        total = len(self.packages)
        rec = sum(1 for p in self.packages if category_of(p) == "recommended")
        ris = sum(1 for p in self.packages if category_of(p) == "risky")
        dis = sum(1 for s in self.packages.values() if s == "disabled")
        m = self.device_info.get("model", "?")
        rel = self.device_info.get("release", "?")
        base = f"{self.serial} • {m} • Android {rel} • {total} apps • {dis} disabled • {rec} recommended • {ris} risky"
        if self.last_refresh:
            base += f" • updated {self.last_refresh}"
        if (
            self.filter_var.get().strip()
            or self.cat_var.get() != "All"
            or self.sys_only.get()
        ):
            shown = len(self.tree.get_children())
            base += f" • showing {shown} of {total}"
        return base

    def _update_status(self) -> None:
        if self._info_text is not None:
            self.status_var.set(self._info_text)
        elif self.serial:
            self.status_var.set(self._stats_text())
        else:
            self.status_var.set("Not connected")

    # ---------- state / theme ----------
    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for b in (
            self.btn_connect,
            self.btn_disconnect,
            self.btn_refresh,
            self.btn_reboot,
            self.btn_disable,
            self.btn_enable,
            self.btn_clear,
            self.btn_restore,
            self.btn_store,
            self.btn_allrec,
            self.btn_rec,
            self.btn_all,
            self.btn_clearf,
        ):
            b.configure(state=state)

    def _set_connected(self, on: bool) -> None:
        if on:
            self.log_msg(f"✔ Connected: {self.serial}")
        else:
            self._info_text = None
        self._update_status()

    def apply_theme(self) -> None:
        """(Re)apply the light/dark palette to the whole window.

        Every color comes from the LIGHT / DARK tables at the top of this
        module, so re-theming can never leave a widget on a stale color.
        """
        c = self._c = dict(DARK if self.settings.data["dark_theme"] else LIGHT)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        font = FONT
        bg, surface, border, text, muted = (
            c["bg"],
            c["surface"],
            c["border"],
            c["text"],
            c["muted"],
        )
        accent, accent_hover, accent_dis = (
            c["accent"],
            c["accent_hover"],
            c["accent_disabled"],
        )
        heading_bg, hover_bg = c["heading_bg"], c["hover_bg"]

        self.root.configure(bg=bg)
        self._card.configure(
            bg=surface,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=border,
        )

        # ----- type & structure -----
        style.configure(".", font=(font, 10))
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=text)
        style.configure("Muted.TLabel", background=bg, foreground=muted)
        style.configure("Field.TLabel", background=bg, foreground=muted, font=(font, 9))
        style.configure("Status.TLabel", background=bg, foreground=muted)
        style.configure("TCheckbutton", background=bg, foreground=text, focuscolor=bg)
        style.map(
            "TCheckbutton",
            background=[("active", bg)],
            indicatorcolor=[("selected", accent), ("!selected", surface)],
        )
        style.configure("TSeparator", background=c["divider"])

        # ----- buttons: quiet outline by default, filled indigo for the primary -----
        style.configure(
            "TButton",
            background=surface,
            foreground=text,
            bordercolor=c["border_strong"],
            lightcolor=surface,
            darkcolor=surface,
            focuscolor=bg,
            borderwidth=1,
            relief="flat",
            padding=(14, 7),
        )
        style.map(
            "TButton",
            background=[("pressed", hover_bg), ("active", hover_bg), ("disabled", bg)],
            foreground=[("disabled", muted)],
            bordercolor=[("disabled", border)],
        )
        style.configure(
            "Accent.TButton",
            background=accent,
            foreground=c["on_accent"],
            bordercolor=accent,
            lightcolor=accent,
            darkcolor=accent,
            focuscolor=accent,
            font=(font, 10, "bold"),
            padding=(18, 7),
        )
        style.map(
            "Accent.TButton",
            background=[
                ("pressed", c["accent_press"]),
                ("active", accent_hover),
                ("disabled", accent_dis),
            ],
            bordercolor=[("disabled", accent_dis)],
            foreground=[("disabled", c["on_accent"])],
        )

        # ----- inputs with an accent focus ring -----
        style.configure(
            "TEntry",
            fieldbackground=surface,
            foreground=text,
            insertcolor=text,
            selectbackground=c["sel_bg"],
            selectforeground=c["sel_fg"],
            bordercolor=border,
            lightcolor=surface,
            darkcolor=surface,
            borderwidth=1,
            padding=5,
        )
        style.map("TEntry", bordercolor=[("focus", accent)])
        style.configure(
            "TCombobox",
            fieldbackground=surface,
            foreground=text,
            arrowcolor=muted,
            selectbackground=c["sel_bg"],
            selectforeground=c["sel_fg"],
            bordercolor=border,
            lightcolor=surface,
            darkcolor=surface,
            borderwidth=1,
            padding=5,
        )
        style.map("TCombobox", bordercolor=[("focus", accent)])

        # ----- package list: a soft tinted selection beats a wall of color -----
        style.configure(
            "Treeview",
            background=surface,
            fieldbackground=surface,
            foreground=text,
            rowheight=32,
            borderwidth=0,
        )
        style.map(
            "Treeview",
            background=[("selected", c["sel_bg"])],
            foreground=[("selected", c["sel_fg"])],
        )
        style.configure(
            "Treeview.Heading",
            background=heading_bg,
            foreground=c["heading_fg"],
            font=(font, 9, "bold"),
            relief="flat",
            padding=(10, 10),
        )
        style.map("Treeview.Heading", background=[("active", hover_bg)])
        style.layout(
            "Treeview", [("Treeview.treearea", {"sticky": "nswe"})]
        )  # no dotted focus border

        # Slim themed scrollbar so the list doesn't look half-finished.
        style.configure(
            "Vertical.TScrollbar",
            background=c["surface_alt"],
            troughcolor=surface,
            bordercolor=surface,
            arrowcolor=muted,
            lightcolor=c["surface_alt"],
            darkcolor=c["surface_alt"],
            relief="flat",
            borderwidth=0,
            arrowsize=12,
        )
        style.map(
            "Vertical.TScrollbar",
            background=[("pressed", c["border_strong"]), ("active", c["border_strong"])],
        )

        # ----- log -----
        self.log.configure(
            bg=c["log_bg"],
            fg=text,
            insertbackground=text,
            selectbackground=c["sel_bg"],
            selectforeground=c["sel_fg"],
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=c["border_strong"],
            font=(MONO_FONT, 9),
            relief="flat",
            padx=8,
            pady=6,
        )

        # ----- category colors -----
        self.tree.tag_configure("recommended", foreground=c["recommended"])
        self.tree.tag_configure("risky", foreground=c["risky"])
        self.tree.tag_configure(
            "protected", foreground=c["protected"], font=(font, 10, "bold")
        )
        self.tree.tag_configure("unknown", foreground=c["unknown"])

        # The combobox popdown is a plain tk listbox — it needs theming as well.
        self.root.option_add("*TCombobox*Listbox.background", surface)
        self.root.option_add("*TCombobox*Listbox.foreground", text)
        self.root.option_add("*TCombobox*Listbox.selectBackground", accent)
        self.root.option_add("*TCombobox*Listbox.selectForeground", c["on_accent"])

    # ---------- updates / help ----------
    def _check_updates(self, notify: bool) -> None:
        try:
            req = urllib.request.Request(
                "https://api.github.com/repos/lazside/tv-debloater/releases/latest",
                headers={"User-Agent": "TV-Debloater"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.load(resp)
            latest = data.get("tag_name", "")
        except (OSError, ValueError):
            self.q.put(("updates", ("error", notify)))
            return
        if latest:
            self.q.put(("updates", (latest, notify)))

    # ---------- dialogs ----------
    def _center_dialog(self, dlg: tk.Toplevel) -> None:
        """Center a dialog over the main window, letting Tk size it to content."""
        dlg.update_idletasks()
        w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h) // 3)
        dlg.geometry(f"+{x}+{y}")

    def open_help(self) -> None:
        c = self._c
        dlg = tk.Toplevel(self.root)
        dlg.title("How to set up the TV")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=c["bg"])
        body = tk.Frame(dlg, bg=c["bg"], padx=26, pady=20)
        body.pack()
        tk.Label(
            body, bg=c["bg"], fg=c["text"], font=(FONT, 13, "bold"),
            text="Connect your TV",
        ).pack(anchor="w")
        steps = [
            "1. On the TV: Settings → About → click the build number 7 times",
            "   (Developer options are now enabled).",
            "2. Developer options → set ADB debugging to ON.",
            "   (Android 12+ TVs may need 'Wireless debugging' on too.)",
            "3. Note the TV's IP: Settings → Network → connection details.",
            "4. Make sure the PC and TV are on the same Wi-Fi network.",
            "5. Enter the TV's IP above and press Connect.",
        ]
        for s in steps:
            tk.Label(body, bg=c["bg"], fg=c["text"], font=(FONT, 10), text=s).pack(
                anchor="w", pady=1
            )
        tk.Label(
            body, bg=c["bg"], fg=c["muted"], font=(FONT, 9),
            text="Everything is reversible — Restore all puts the TV back.",
        ).pack(anchor="w", pady=(10, 0))
        ttk.Button(dlg, text="Close", style="Accent.TButton", command=dlg.destroy).pack(
            pady=(0, 14)
        )
        self._center_dialog(dlg)

    # ---------- settings dialog ----------
    def open_settings(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Settings")
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.configure(bg=self._c["bg"])
        s = self.settings.data

        def row(label: str, widget) -> None:
            f = ttk.Frame(dlg, padding=(16, 6))
            f.pack(fill="x")
            ttk.Label(f, text=label, width=24).pack(side="left")
            widget.pack(side="left", fill="x", expand=True)

        ip_v = tk.StringVar(value=s["ip"])
        row("Default TV IP:", ttk.Entry(dlg, textvariable=ip_v, width=20))

        auto_v = tk.BooleanVar(value=s["auto_connect"])
        ttk.Checkbutton(dlg, text="Auto-connect on start", variable=auto_v).pack(
            anchor="w", padx=16, pady=3
        )
        conf_v = tk.BooleanVar(value=s["confirm"])
        ttk.Checkbutton(dlg, text="Ask before every operation", variable=conf_v).pack(
            anchor="w", padx=16, pady=3
        )
        risky_v = tk.BooleanVar(value=s["allow_risky"])
        ttk.Checkbutton(
            dlg, text="Allow risky packages without extra warning", variable=risky_v
        ).pack(anchor="w", padx=16, pady=3)
        dark_v = tk.BooleanVar(value=s["dark_theme"])
        ttk.Checkbutton(dlg, text="Dark theme", variable=dark_v).pack(
            anchor="w", padx=16, pady=3
        )
        check_v = tk.BooleanVar(value=s["check_updates"])
        ttk.Checkbutton(dlg, text="Check for updates on start", variable=check_v).pack(
            anchor="w", padx=16, pady=3
        )

        adb_f = ttk.Frame(dlg, padding=(16, 8, 16, 4))
        adb_f.pack(fill="x")
        ttk.Label(adb_f, text="adb path (optional):", width=24).pack(side="left")
        adb_v = tk.StringVar(value=s["adb_path"])
        ttk.Entry(adb_f, textvariable=adb_v, width=20).pack(
            side="left", fill="x", expand=True
        )

        def browse() -> None:
            p = filedialog.askopenfilename(parent=dlg, title="Locate adb.exe")
            if p:
                adb_v.set(p)

        ttk.Button(adb_f, text="Browse", command=browse).pack(side="left", padx=6)

        def save() -> None:
            s.update(
                {
                    "ip": ip_v.get().strip(),
                    "auto_connect": auto_v.get(),
                    "confirm": conf_v.get(),
                    "allow_risky": risky_v.get(),
                    "dark_theme": dark_v.get(),
                    "adb_path": adb_v.get().strip(),
                    "check_updates": check_v.get(),
                }
            )
            self.settings.save()
            self.ip_var.set(s["ip"])
            if s["adb_path"] or not self.adb:
                self.adb = self.find_adb()
            self.apply_theme()
            dlg.destroy()
            self.log_msg("Settings saved.")

        ttk.Button(dlg, text="Save", style="Accent.TButton", command=save).pack(
            pady=(6, 14)
        )
        self._center_dialog(dlg)

    # ---------- export / import ----------
    def export_list(self) -> None:
        if not self.serial:
            messagebox.showinfo("Export", "Connect to a TV first.")
            return
        path = filedialog.asksaveasfilename(
            title="Export disabled list",
            defaultextension=".json",
            initialfile="tv-debloat-list.json",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        data = {
            "format": 1,
            "tool": "TV Debloater",
            "version": APP_VERSION,
            "device": self.serial,
            "disabled": sorted(p for p, s in self.packages.items() if s == "disabled"),
        }
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError as e:
            messagebox.showerror("Export", f"Could not write file:\n{e}")
            return
        self.log_msg(f"✔ Exported {len(data['disabled'])} disabled packages to {path}")

    def export_csv(self) -> None:
        if not self.packages:
            messagebox.showinfo("Export", "Connect and refresh first.")
            return
        path = filedialog.asksaveasfilename(
            title="Export report",
            defaultextension=".csv",
            initialfile=f"tv-debloat-report-{datetime.date.today().isoformat()}.csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(
                    ["App", "Package", "Version", "State", "Category", "System app"]
                )
                for pkg in sorted(self.packages):
                    w.writerow(
                        [
                            label_of(pkg),
                            pkg,
                            self.versions.get(pkg, ""),
                            self.packages[pkg],
                            CATEGORY_LABEL[category_of(pkg)],
                            "yes" if pkg in self.system else "no",
                        ]
                    )
        except OSError as e:
            messagebox.showerror("Export", f"Could not write file:\n{e}")
            return
        self.log_msg(f"✔ Exported {len(self.packages)} rows to {path}")

    def import_list(self) -> None:
        if self.busy:
            return
        if not self.serial:
            messagebox.showinfo("Import", "Connect to a TV first.")
            return
        path = filedialog.askopenfilename(
            title="Import package list",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
        )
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
            messagebox.showerror("Import", 'No "disabled" list found in file.')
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
            f"(protected, will be skipped: {blocked}; risky: {len(risky)})",
        ):
            return
        if (
            risky
            and not self.settings.data["allow_risky"]
            and not messagebox.askokcancel(
                "Risky packages",
                f"{len(risky)} risky package(s) in this list. Continue?",
            )
        ):
            return
        self.spawn(
            lambda: self._batch(present, ["disable-user", "--user", "0"], "disable")
        )

    # ---------- store / about ----------
    def toggle_store(self) -> None:
        if self.busy or not self.serial:
            return
        pkg = "com.android.vending"
        if self.packages.get(pkg) == "disabled":
            if self.settings.data["confirm"] and not messagebox.askokcancel(
                "Play Store", "Enable the Play Store again?"
            ):
                return
            self.spawn(lambda: self._batch([pkg], ["enable"], "enable"))
        else:
            if not messagebox.askokcancel(
                "Play Store",
                "Disable the Play Store?\n\nStops app updates & installs from the store.\n"
                "Reversible via Enable / Restore all.",
            ):
                return
            self.spawn(
                lambda: self._batch([pkg], ["disable-user", "--user", "0"], "disable")
            )

    def open_about(self) -> None:
        c = self._c
        dlg = tk.Toplevel(self.root)
        dlg.title("About TV Debloater")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=c["bg"])
        body = tk.Frame(dlg, bg=c["bg"], padx=30, pady=22)
        body.pack()
        tk.Label(
            body,
            bg=c["bg"],
            fg=c["text"],
            font=(FONT, 14, "bold"),
            text=f"TV Debloater v{APP_VERSION}",
        ).pack()
        tk.Label(
            body,
            bg=c["bg"],
            fg=c["muted"],
            font=(FONT, 9),
            text="Android TV / TCL TV debloater over adb — reversible, safe.",
        ).pack(pady=(4, 12))
        tk.Label(
            body,
            bg=c["bg"],
            fg=c["text"],
            font=(FONT, 9),
            text="MIT License © 2026 lazside",
        ).pack()
        link = tk.Label(
            body,
            bg=c["bg"],
            fg=c["accent"],
            font=(FONT, 9, "underline"),
            cursor="hand2",
            text=APP_URL,
        )
        link.pack(pady=(2, 10))
        link.bind("<Button-1>", lambda _e: webbrowser.open(APP_URL))
        ttk.Button(dlg, text="Close", style="Accent.TButton", command=dlg.destroy).pack(
            pady=(0, 14)
        )
        self._center_dialog(dlg)


# ---- Self-test --------------------------------------------------------------


def _out(msg: str) -> None:
    if sys.stdout:  # windowed PyInstaller exes have no console
        print(msg)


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
    assert label_of("com.google.android.youtube") == "YouTube"
    assert label_of("com.acme.random") == "random"
    assert human_bytes("1536") == "1.5 KB"
    assert PAST_TENSE["clear"] == "cleared"
    expected = (1, 5, 0)
    assert parse_version("v1.5.0") == expected
    assert parse_version("2.10.3") > parse_version("2.9.9")
    p = os.path.join(tempfile.gettempdir(), "tvdebloat_selftest.json")
    try:
        s = Settings(path=p)
        s.data["ip"] = "10.0.0.9"
        s.data["dark_theme"] = False
        s.save()
        s2 = Settings(path=p)
        assert s2.data["ip"] == "10.0.0.9" and not s2.data["dark_theme"]
    finally:
        if os.path.exists(p):
            os.remove(p)
    _out("SELFTEST OK — categorize / protect / settings verified")
    return 0
