# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Windows GUI build (onefile, windowed).
#
# A Windows .exe cannot be cross-compiled from Linux, so this spec is built
# by .github/workflows/build-windows.yml on a windows-latest runner.
#
# gui_launcher.py is the entry point (no args -> GUI; args -> the tested
# CLI). The launcher loads poe2-import-build.py dynamically, so the main
# script travels as data: PyInstaller never analyzes its imports. Every
# module the script imports (glob, urllib.request, xml.dom.minidom, ...)
# must therefore be declared as hiddenimports. To keep that list correct
# as the tool evolves, it is derived automatically from the script's own
# import statements (all of them, including function-local ones).

import ast
import os


def _hidden_imports(script):
    """Union of the script's own imports and the Tk widgets the windowed
    GUI needs (kept explicit because the GUI code imports Tk lazily and
    in some paths conditionally)."""
    mods = {
        "tkinter",
        "tkinter.filedialog",
        "tkinter.messagebox",
        "tkinter.scrolledtext",
        "tkinter.ttk",
    }
    with open(script, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=script)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                mods.add(node.module)
    return sorted(mods)


# The exe embeds the CI commit stamp (build_info.json, written by
# build-windows.yml) so it can notice newer builds; local builds without
# it simply skip the check.
datas = [("poe2-import-build.py", ".")]
if os.path.exists("build_info.json"):
    datas.append(("build_info.json", "."))


a = Analysis(
    ["gui_launcher.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=_hidden_imports("poe2-import-build.py"),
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
