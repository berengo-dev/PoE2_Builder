#!/usr/bin/env python3
"""PyInstaller entry point for the Windows build.

Double-click (no args) -> the GUI. Any CLI args -> exactly the tested tool
(poe2-import-build.py) via pass-through: same parsing, same output, same
exit codes. The import logic never lives here.
"""

import importlib.util
import os
import sys

MAIN = "poe2-import-build.py"


def _main_path():
    if getattr(sys, "frozen", False):
        # PyInstaller onefile unpacks the bundle into sys._MEIPASS
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        return os.path.join(base, MAIN)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), MAIN)


def _load_main():
    path = _main_path()
    spec = importlib.util.spec_from_file_location("poe2_import_build", path)
    assert spec and spec.loader, f"cannot load {path}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    if len(sys.argv) > 1:
        mod = _load_main()
        sys.argv[0] = MAIN
        mod.main()
        return
    _load_main().gui_main()


if __name__ == "__main__":
    main()
