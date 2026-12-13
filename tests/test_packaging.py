#!/usr/bin/env python3
"""Tests for the Windows packaging layer (S5: GitHub privado + Actions).

The .exe must behave as: double-click (no args) -> GUI; any CLI args ->
exactly the tested tool. PyInstaller itself only runs on Windows (CI), so
what is verified here locally is everything decidable without building:

  1. gui_launcher.py passes CLI args straight through to the tool (--help).
  2. gui_launcher.py with a real import does NOT import tkinter (lazy GUI).
  3. gui_launcher.py with no args opens the GUI path. Tk may or may not
     be installed on the host running the tests (it is on some), so the
     check forces the no-Tk condition deterministically: a stub tkinter
     that raises ImportError shadows the real one via PYTHONPATH, and the
     launcher must then fail cleanly with a message naming Tkinter
     (proving the routing, not Tk).
  4. poe2-import-build.spec exists and bundles the main script + tkinter
     hidden imports (windowed exe named PoE2BuildImporter).
  5. .github/workflows/build-windows.yml declares windows-latest,
     installs pyinstaller and uploads the dist exe as an artifact
     (string checks: PyYAML is not stdlib, tests stay stdlib-only).

Usage: python3 tests/test_packaging.py
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.join(HERE, "..")
SCRIPT = os.path.join(ROOT, "poe2-import-build.py")
LAUNCHER = os.path.join(ROOT, "gui_launcher.py")
SPEC = os.path.join(ROOT, "poe2-import-build.spec")
WORKFLOW = os.path.join(ROOT, ".github", "workflows",
                        "build-windows.yml")

FAILURES = []


def check(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def main():
    print("== launcher CLI pass-through ==")
    r = subprocess.run([sys.executable, LAUNCHER, "--help"],
                       capture_output=True, text=True)
    check("exit 0", r.returncode == 0,
          f"rc={r.returncode} err={r.stderr.strip()[-300:]}")
    check("same help as the tool", "--no-pob" in r.stdout and
          "--gui" in r.stdout, r.stdout[-200:])

    print("== launcher routing ==")
    probe = ("import importlib.util, sys;"
             f"spec=importlib.util.spec_from_file_location('l', r'{LAUNCHER}');"
             "mod=importlib.util.module_from_spec(spec);"
             "sys.argv=['gui_launcher.py','--help'];"
             "spec.loader.exec_module(mod);"
             "print('tkinter' in sys.modules)")
    r = subprocess.run([sys.executable, "-c", probe],
                       capture_output=True, text=True)
    check("CLI route does not import tkinter",
          r.stdout.strip() == "False", r.stdout + r.stderr[-200:])

    stub = tempfile.mkdtemp(prefix="tkstub")
    with open(os.path.join(stub, "tkinter.py"), "w", encoding="utf-8") as fh:
        fh.write("raise ImportError('stub: Tkinter disabled')\n")
    env = dict(os.environ)
    env["PYTHONPATH"] = stub + os.pathsep + env.get("PYTHONPATH", "")
    r = subprocess.run([sys.executable, LAUNCHER],
                       capture_output=True, text=True, env=env)
    check("no-args routes to the GUI (clean failure when Tk is unavailable)",
          r.returncode != 0 and "Tkinter" in r.stdout + r.stderr,
          f"rc={r.returncode} out={(r.stdout + r.stderr).strip()[-200:]}")

    print("== spec file ==")
    with open(SPEC) as fh:
        spec = fh.read()
    check("entry is gui_launcher.py", "gui_launcher.py" in spec)
    check("bundles the main script",
          "poe2-import-build.py" in spec)
    check("tkinter hidden imports",
          "tkinter" in spec and "tkinter.ttk" in spec)
    check("windowed exe", "console=False" in spec)
    check("exe named PoE2BuildImporter", "PoE2BuildImporter" in spec)
    check("build_info bundled when present",
          "build_info.json" in spec, "spec lacks build_info.json")

    print("== workflow ==")
    with open(WORKFLOW) as fh:
        wf = fh.read()
    check("file present and non-empty", len(wf) > 100)
    check("runs-on windows-latest", "windows-latest" in wf)
    check("installs pyinstaller", "pyinstaller" in wf.lower())
    check("builds from the spec", "poe2-import-build.spec" in wf)
    check("uploads an artifact", "upload-artifact" in wf)
    check("artifact carries the exe",
          "PoE2BuildImporter" in wf and ".exe" in wf)
    check("writes build_info.json stamp",
          "build_info.json" in wf, "workflow lacks build_info.json")

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
