# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Windows GUI build (onefile, windowed).
#
# A Windows .exe cannot be cross-compiled from Linux, so this spec is built
# by .github/workflows/build-windows.yml on a windows-latest runner.
#
# gui_launcher.py is the entry point (no args -> GUI; args -> the tested
# CLI). The launcher loads poe2-import-build.py dynamically, so the main
# script travels as data and the stdlib Tk widgets need explicit hidden
# imports.

a = Analysis(
    ["gui_launcher.py"],
    pathex=["."],
    binaries=[],
    datas=[("poe2-import-build.py", ".")],
    hiddenimports=[
        "tkinter",
        "tkinter.filedialog",
        "tkinter.messagebox",
        "tkinter.scrolledtext",
        "tkinter.ttk",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PoE2BuildImporter",
    debug=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
