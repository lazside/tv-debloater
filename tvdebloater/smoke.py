"""Headless smoke test for the TV Debloater UI.

    py "TV Debloater.pyw" --smoke

Builds the real window off-screen, swaps adb for an in-process fake TV, and
drives connect -> refresh -> filter -> bulk disable -> undo -> cancel ->
details -> restart-adb. It asserts on real widget state, so it catches the
class of bug that unit tests miss (a dead queue pump, a bulk action that
never reaches the device, a double-click that toggles the wrong package).

Nothing here touches a real TV, the network, or the files next to the
launcher: settings, log and history are redirected into a temporary directory.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tkinter as tk

from . import app as appmod
from .app import DebloaterApp

SERIAL = "192.168.1.50:5555"

ENABLED = [
    "com.google.android.videos",
    "com.google.android.youtube",
    "com.tcl.gallery",
    "com.netflix.ninja",
    "com.android.settings",
]
DISABLED = ["com.tcl.dashboard"]
SYSTEM = {"com.android.settings", "com.tcl.tv", "com.android.vending"}
VERSIONS = {"com.google.android.videos": "5.3.2", "com.tcl.gallery": "1.2.3"}
CANNOT_DISABLE = {"com.android.vending"}  # pretend the TV refuses this one
PROPS = {
    "ro.product.model": "TCL Smart TV",
    "ro.build.version.release": "11",
    "ro.build.version.sdk": "30",
    "ro.sf.lcd_density": "320",
    "ro.product.manufacturer": "TCL",
}


class FakeAdb:
    """Answers like a small TCL TV — including the batched shell fast path."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.batches = 0
        self.on_batch = None  # hook, called just before a batched script runs

    def count(self, *needles: str) -> int:
        return sum(1 for c in self.calls if all(n in " ".join(c) for n in needles))

    @staticmethod
    def _pm_reply(cmd: str, pkg: str) -> str:
        if pkg in CANNOT_DISABLE:
            return "Failure [not installed for 0]"
        if "disable-user" in cmd:
            return f"Package {pkg} new state: disabled-user"
        if "enable" in cmd:
            return f"Package {pkg} new state: enabled"
        if "clear" in cmd:
            return "Success"
        return ""  # `am force-stop` is silent on success

    def __call__(self, args, timeout=30):
        self.calls.append(list(args))
        text = self._respond(list(args))
        return subprocess.CompletedProcess(
            args, 0 if text is not None else 1, text or "", ""
        )

    def _respond(self, args: list[str]) -> str | None:
        if args[:1] == ["connect"]:
            return f"connected to {args[1]}"
        if args[:1] == ["devices"]:
            return f"List of devices attached\n{SERIAL}\tdevice\n"
        if args[:1] in (["disconnect"], ["kill-server"], ["start-server"]):
            return ""
        if args[:3] != ["-s", SERIAL, "shell"]:
            return None
        rest = args[3:]
        if len(rest) == 1 and appmod.BATCH_MARKER in rest[0]:
            self.batches += 1
            if self.on_batch is not None:
                self.on_batch()
            return self._run_batch(rest[0])
        if rest[:3] == ["pm", "list", "packages"]:
            flags = rest[3:]
            if "--show-versionname" in flags:
                return "".join(
                    f"package:{p} versionName:{VERSIONS.get(p, '1.0')}\n"
                    for p in ENABLED + DISABLED
                )
            if "-e" in flags:
                return "".join(f"package:{p}\n" for p in ENABLED)
            if "-d" in flags:
                return "".join(f"package:{p}\n" for p in DISABLED)
            if "-s" in flags:
                return "".join(f"package:{p}\n" for p in sorted(SYSTEM))
            return ""
        if rest[:1] == ["getprop"]:
            return PROPS.get(rest[1], "") + "\n"
        if rest[:2] == ["dumpsys", "package"]:
            pkg = rest[2]
            return (
                f"  versionName={VERSIONS.get(pkg, '1.0')}\n"
                "  firstInstallTime=2024-05-01 10:00:00\n"
                "  lastUpdateTime=2025-01-01 00:00:00\n"
                "  userId=10042\n"
                "  codeSize=1200000\n"
                "  dataSize=371072\n"
            )
        if rest[:1] == ["pidof"]:
            return ""
        if rest[:1] == ["am"]:
            return ""
        if rest[:1] == ["pm"]:
            return self._pm_reply(" ".join(rest), rest[-1]) + "\n"
        return ""

    def _run_batch(self, script: str) -> str:
        marker = re.escape(appmod.BATCH_MARKER)
        out: list[str] = []
        for pkg, cmd in re.findall(rf"echo {marker}(.+?){marker}; (.+?) 2>&1", script):
            out.append(f"{appmod.BATCH_MARKER}{pkg}{appmod.BATCH_MARKER}")
            reply = self._pm_reply(cmd, pkg)
            if reply:
                out.append(reply)
        return "\n".join(out) + "\n"


class FakeBox:
    """Non-blocking replacement for tkinter.messagebox."""

    def __init__(self) -> None:
        self.seen: list[str] = []
        self.answer = True

    def _ask(self, title, message, **_kw):
        self.seen.append(title)
        return self.answer

    def _say(self, title, message, **_kw):
        self.seen.append(title)

    askokcancel = _ask
    askyesno = _ask
    showinfo = _say
    showwarning = _say
    showerror = _say


def pump(root: tk.Tk, until=None, timeout: float = 6.0) -> bool:
    """Run the Tk event loop (so `drain` fires) until `until()` is true."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if until is not None and until():
            return True
        time.sleep(0.02)
    return until is not None and until()


def _arrange(tmp: str, box: FakeBox) -> None:
    """Redirect every side effect away from the repo before booting the app."""
    appmod.LOG_PATH = os.path.join(tmp, "debloat.log")
    appmod.save_history = lambda history: None

    class TempSettings(appmod.Settings):
        def __init__(self, path=None):
            super().__init__(path or os.path.join(tmp, "settings.json"))

    appmod.Settings = TempSettings
    appmod.messagebox = box
    with open(os.path.join(tmp, "settings.json"), "w", encoding="utf-8") as f:
        # No update check: this test must never touch the network.
        json.dump({"ip": SERIAL, "check_updates": False, "confirm": True}, f)


def run_smoke() -> int:
    tmp = tempfile.mkdtemp(prefix="tvdb-smoke-")
    box = FakeBox()
    _arrange(tmp, box)
    fake = FakeAdb()
    DebloaterApp.run = fake  # type: ignore[method-assign]

    root = tk.Tk()
    root.withdraw()
    app = DebloaterApp(root)

    # --- connect (the app must refresh itself without a manual Refresh) ----
    app.ip_var.set(SERIAL)
    app.connect()
    assert pump(root, lambda: app.packages and not app.busy), "connect/refresh stalled"
    assert app.serial == SERIAL, app.serial
    assert app.packages.get("com.tcl.gallery") == "enabled"
    assert app.packages.get("com.tcl.dashboard") == "disabled"
    assert "com.tcl.tv" in app.system
    assert len(app._rows()) == len(ENABLED) + len(DISABLED), len(app._rows())
    assert "TCL Smart TV" in app.status_var.get(), app.status_var.get()

    # --- filtering matches descriptions and categories too ----------------
    assert app._matches("com.tcl.bi", "recommended", "telemetry")
    assert app._matches("com.netflix.ninja", "risky", "risky")
    assert not app._matches("com.netflix.ninja", "risky", "gallery")

    # --- details: cached instantly, otherwise debounced to one fetch ------
    before = fake.count("dumpsys")
    app.on_select()  # nothing selected yet
    assert app._details_job is None
    app._set_selection([app._rows()[0]])
    root.update()  # <<TreeviewSelect>> is queued, not delivered inline
    assert app._details_job is not None, "details fetch was not scheduled"
    for row in app._rows()[:4]:  # rapid navigation must coalesce
        app._set_selection([row])
        root.update()
    # Wait for the value to reach the *panel*, not just the cache: the fetch
    # runs on a worker and only the queued event updates the widgets.
    assert pump(
        root,
        lambda: app.details_cache and app.det_vars["Package"].get() in app.packages,
    ), "details never reached the panel"
    assert fake.count("dumpsys") - before <= 2, (
        f"arrowing the list fired {fake.count('dumpsys') - before} dumpsys calls"
    )
    # ...and it holds a real fetched record, not the placeholder row
    assert app.det_vars["Version"].get() not in ("", "—"), app.det_vars["Version"].get()
    assert app.det_vars["UID"].get() == "10042", app.det_vars["UID"].get()

    # --- bulk disable: one shell round-trip per chunk, progress, undo -----
    app.clear_filters()
    app._set_selection(
        [i for i in app._rows() if app.tree.set(i, "cat") == "Recommended"]
    )
    assert len(app.tree.selection()) >= 3, app.tree.selection()
    selected = len(app.tree.selection())
    batched_before = fake.batches
    app.toggle(False)
    assert pump(root, lambda: not app.busy), "bulk disable stalled"
    assert app.packages["com.tcl.gallery"] == "disabled"
    assert "com.tcl.gallery" in app.history.get(SERIAL, [])
    assert fake.batches > batched_before, "bulk action did not use the batched fast path"
    assert app.undo and app._undo_serial == SERIAL, app.undo
    # the progress bar reported the real work and is put away again afterwards
    assert float(app.progress.cget("maximum")) == selected, app.progress.cget("maximum")
    assert app.progress.winfo_manager() == "", "progress bar stayed on screen"
    assert app.btn_cancel.winfo_manager() == "", "Cancel stayed on screen"
    # protected packages are never sent to the device
    assert fake.count("disable-user", "com.android.settings") == 0

    # --- undo reverses exactly that batch --------------------------------
    app.undo_last()
    assert pump(root, lambda: not app.busy), "undo stalled"
    assert app.packages["com.tcl.gallery"] == "enabled"
    assert "com.tcl.gallery" not in app.history.get(SERIAL, [])

    # --- the UI survives a failing package -------------------------------
    app._set_selection([i for i in app._rows() if app.tree.set(i, "pkg") == "com.netflix.ninja"])
    app.packages["com.android.vending"] = "enabled"
    app.spawn(lambda: app._batch(["com.android.vending"], ["disable-user", "--user", "0"], "disable"))
    assert pump(root, lambda: not app.busy), "failing package hung the batch"
    log = app.log.get("1.0", "end")
    assert "✖ disabled com.android.vending failed" in log, log[-400:]
    assert "0 of 1 package(s)" in log, log[-200:]

    # --- Cancel stops between chunks, leaving the rest untouched ---------
    fake.cancel_after = fake.batches + 1
    fake.on_batch = lambda: (
        app.request_cancel() if fake.batches >= fake.cancel_after else None
    )
    many = [f"com.acme.app{i:02d}" for i in range(24)]
    app.packages.update({p: "enabled" for p in many})
    app.spawn(lambda: app._batch(many, ["disable-user", "--user", "0"], "disable"))
    assert pump(root, lambda: not app.busy), "cancel stalled"
    done = [p for p in many if app.packages[p] == "disabled"]
    assert 0 < len(done) < len(many), f"cancel let the whole batch through ({len(done)})"
    assert "Cancel requested" in app.log.get("1.0", "end")
    fake.on_batch = None

    # --- double-click uses the clicked row, never the selection ----------
    for p in many:  # drop the cancel-test leftovers: back to the fake TV's set
        app.packages.pop(p, None)
    app.clear_filters()
    other = app.tree.set(app._rows()[-1], "pkg")  # selected, must stay untouched
    app._set_selection([app._rows()[-1]])
    other_state = app.packages[other]
    calls = len(fake.calls)
    app.on_double_click(type("E", (), {"y": 4})())  # the heading area
    assert len(fake.calls) == calls, "double-clicking a heading fired an adb call"
    if not app.tree.winfo_ismapped():
        root.deiconify()  # hit-testing a row needs a mapped window
        root.update()
    y = next((yy for yy in range(8, 400) if app.tree.identify_row(yy)), None)
    assert y is not None, "no row is hittable"
    picked = app.tree.identify_row(y)
    pkg = app.tree.set(picked, "pkg")
    assert pkg != other, "test needs the clicked row to differ from the selection"
    app.on_double_click(type("E", (), {"y": y})())
    assert pump(root, lambda: not app.busy), "double-click toggle stalled"
    assert app.packages[pkg] == "disabled", f"clicked row {pkg} was not toggled"
    assert app.packages[other] == other_state, "the selected row was toggled instead"
    assert box.seen[-1] in ("Disable", "Enable"), box.seen[-5:]

    # --- restart adb reconnects -----------------------------------------
    app.restart_adb()
    assert pump(root, lambda: not app.busy and app.serial == SERIAL), "restart stalled"
    assert fake.count("kill-server") == 1 and fake.count("start-server") == 1

    # --- selection helpers ----------------------------------------------
    app.clear_filters()
    app.select_all()
    assert len(app.tree.selection()) == len(app._rows())
    assert app.sel_var.get() == f"{len(app._rows())} package(s) selected", app.sel_var.get()
    app.cat_var.set("Risky")
    app.select_recommended()
    assert app.cat_var.get() == "All", "select_recommended must not hide the selection"

    # --- the progress row must survive the smallest window ---------------
    # (the list used to eat it: the fixed rows below the Treeview got 0px)
    root.geometry("820x560")
    root.update_idletasks()
    app._set_busy(True)
    root.update_idletasks()
    root.update()
    assert app.progress.winfo_height() > 5, "progress bar was squeezed off-screen"
    assert app.btn_cancel.winfo_height() > 10, "Cancel was squeezed off-screen"
    app._set_busy(False)
    root.geometry("1020x720")
    root.update_idletasks()
    root.update()

    # --- log file actions ------------------------------------------------
    app.log_msg("smoke")
    pump(root, lambda: os.path.exists(appmod.LOG_PATH))
    assert os.path.exists(appmod.LOG_PATH), "nothing was written to the log file"
    app.clear_log()
    assert not os.path.exists(appmod.LOG_PATH)
    app.open_log()  # no file now: must report, not crash

    # --- theme + clean shutdown -----------------------------------------
    for dark in (True, False):
        app.settings.data["dark_theme"] = dark
        app.apply_theme()
    assert app._c == appmod.LIGHT
    app.sort_by("status")
    app.on_close()
    with open(os.path.join(tmp, "settings.json"), encoding="utf-8") as f:
        saved = json.load(f)
    assert saved.get("sort_key") == "status", saved
    assert saved.get("window", "").startswith("1020x720"), saved
    print(f"SMOKE OK — {len(fake.calls)} fake adb calls, {fake.batches} batch scripts")
    return 0


if __name__ == "__main__":
    sys.exit(run_smoke())
