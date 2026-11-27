#!/usr/bin/env python3
"""Headless tests for the GUI logic of poe2-import-build.

The Tkinter GUI must be a THIN wrapper: everything decidable without a
window is pure and testable here. Tk itself is imported lazily (only when
--gui actually launches), so this suite never needs a display or Tk.

Rules covered:
  1. gui_build_command(state): minimal state -> argv with just the .build.
  2. gui_build_command(state): full state -> exact argv with repeated
     --filter pairs and every option flag.
  3. gui_validate_state: no builds -> error.
  4. gui_validate_state: missing build/filter file -> error naming the path.
  5. gui_validate_state: complete valid state -> no errors.
  6. The CLI advertises --gui and --no-pob in --help (GUI entry point).
  7. Importing the module stays Tk-free (tkinter not imported).

Usage: python3 tests/test_gui_logic.py
"""

import importlib.util
import os
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                      "..", "poe2-import-build.py")


def load_module():
    spec = importlib.util.spec_from_file_location("poe2_import_build", SCRIPT)
    assert spec and spec.loader, f"cannot load {SCRIPT} as a module"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


FAILURES = []


def main():
    tmp = tempfile.mkdtemp(prefix="poe2gui-test-")
    b1 = os.path.join(tmp, "a.build")
    b2 = os.path.join(tmp, "b.build")
    f1 = os.path.join(tmp, "lvl.filter")
    f2 = os.path.join(tmp, "end.filter")
    for p in (b1, b2, f1, f2):
        with open(p, "w") as fh:
            fh.write("x\n")

    mod = load_module()

    print("== gui_build_command (unit) ==")
    argv = mod.gui_build_command(
        dict(builds=[b1], filters=[], no_game=False, no_pob=False,
             no_filter_select=False, gamedir=None, buildplanner=None,
             pob_root=None, out_dir=None))
    check("minimal state -> just the build", argv == [b1], repr(argv))

    argv = mod.gui_build_command(
        dict(builds=[b1, b2], filters=[f1, f2], no_game=True,
             no_pob=True, no_filter_select=True, gamedir="/g",
             buildplanner="/g/BuildPlanner", pob_root="/pob",
             out_dir="/out"))
    check("full state -> exact argv",
          argv == [b1, b2,
                   "--filter", f1, "--filter", f2,
                   "--no-game", "--no-pob", "--no-filter-select",
                   "--gamedir", "/g",
                   "--buildplanner", "/g/BuildPlanner",
                   "--pob-root", "/pob",
                   "--out-dir", "/out"], repr(argv))

    print("== gui_validate_state (unit) ==")
    errs = mod.gui_validate_state(
        dict(builds=[], filters=[], gamedir=None, pob_root=None))
    check("no builds -> error", len(errs) == 1, str(errs))

    errs = mod.gui_validate_state(
        dict(builds=[os.path.join(tmp, "missing.build")], filters=[],
             gamedir=None, pob_root=None))
    check("missing build -> error naming it",
          len(errs) == 1 and "missing.build" in errs[0], str(errs))

    errs = mod.gui_validate_state(
        dict(builds=[b1], filters=[os.path.join(tmp, "nope.filter")],
             gamedir=None, pob_root=None))
    check("missing filter -> error naming it",
          len(errs) == 1 and "nope.filter" in errs[0], str(errs))

    errs = mod.gui_validate_state(
        dict(builds=[b1, b2], filters=[f1, f2], gamedir="/g",
             pob_root="/pob"))
    check("valid state -> no errors", errs == [], str(errs))

    print("== CLI surface (subprocess) ==")
    r = subprocess.run([sys.executable, SCRIPT, "--help"],
                       capture_output=True, text=True)
    check("exit 0", r.returncode == 0)
    check("--gui advertised", "--gui" in r.stdout, r.stdout[-300:])
    check("--no-pob advertised", "--no-pob" in r.stdout)

    print("== module import stays Tk-free ==")
    probe = ("import importlib.util, sys;"
             f"spec=importlib.util.spec_from_file_location('m', r'{SCRIPT}');"
             "mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod);"
             "print('tkinter' in sys.modules)")
    r = subprocess.run([sys.executable, "-c", probe],
                       capture_output=True, text=True)
    check("tkinter NOT imported on plain import",
          r.stdout.strip() == "False", r.stdout + r.stderr[-200:])

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
