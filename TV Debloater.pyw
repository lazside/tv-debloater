#!/usr/bin/env python3
"""TV Debloater — launcher (repo root).

Application logic lives in the `tvdebloater` package:
    app      — tkinter GUI + adb logic
    packages — curated package safety data
    storage  — settings + history persistence
    smoke    — headless UI smoke test (no TV required)

Run:  double-click this file, or:  python "TV Debloater.pyw"
      python "TV Debloater.pyw" --selftest   # logic checks
      python "TV Debloater.pyw" --smoke      # off-screen UI smoke test
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    if "--selftest" in sys.argv:
        from tvdebloater.app import selftest

        return selftest()

    if "--smoke" in sys.argv:
        from tvdebloater.smoke import run_smoke

        return run_smoke()

    import tkinter as tk

    from tvdebloater.app import DebloaterApp

    root = tk.Tk()
    DebloaterApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
