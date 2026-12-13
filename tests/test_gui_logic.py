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
  8. gui_state_dir(frozen, executable, script_dir): the exe's own folder
     when frozen (SCRIPT_DIR/_MEIPASS is ephemeral there), the script's
     folder otherwise.
  9. gui_load_config/gui_save_config: portable JSON roundtrip of the six
     persisted keys; missing, corrupted or non-dict file -> all-defaults;
     builds/filters never persisted; unwritable target -> False, no raise.
 10. gui_log_header(): first log line naming TOOL_VERSION + local time.
 11. TOOL_VERSION is defined and shown (title uses it).

Usage: python3 tests/test_gui_logic.py
"""

import datetime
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

    print("== gui portable config + log (unit) ==")
    check("TOOL_VERSION defined", mod.TOOL_VERSION == "1.0.0",
          repr(getattr(mod, "TOOL_VERSION", None)))
    appdir = os.path.join(tmp, "appdir")
    os.makedirs(appdir)
    exe = os.path.join(appdir, "PoE2BuildImporter.exe")
    check("state dir frozen -> exe folder",
          mod.gui_state_dir(True, exe, "/repo") == appdir,
          "gui_state_dir missing or wrong")
    check("state dir dev -> script folder",
          mod.gui_state_dir(False, exe, "/repo") == "/repo")
    cfg_path = mod.gui_config_path(appdir)
    check("config file name",
          os.path.basename(cfg_path) == "PoE2BuildImporter.json", cfg_path)
    st = dict(builds=[b1], filters=[f1], gamedir="/g", pob_root="/pob",
              out_dir="", no_game=False, no_pob=True,
              no_filter_select=False)
    check("save returns True", mod.gui_save_config(cfg_path, st) is True)
    loaded = mod.gui_load_config(cfg_path)
    check("roundtrip keeps only set config keys",
          loaded == dict(gamedir="/g", pob_root="/pob", no_pob=True),
          repr(loaded))
    check("load missing file -> defaults",
          mod.gui_load_config(os.path.join(appdir, "none.json")) == {})
    with open(cfg_path, "w", encoding="utf-8") as fh:
        fh.write("{corrupted json")
    check("load corrupted -> defaults", mod.gui_load_config(cfg_path) == {})
    with open(cfg_path, "w", encoding="utf-8") as fh:
        fh.write('["a list"]')
    check("load non-dict -> defaults", mod.gui_load_config(cfg_path) == {})
    ro = os.path.join(tmp, "missingdir", "cfg.json")
    check("save to unwritable dir -> False (no raise)",
          mod.gui_save_config(ro, st) is False)
    hdr = mod.gui_log_header(now=datetime.datetime(2026, 12, 13, 16, 0, 0))
    check("log header names version + local time",
          hdr == f"PoE2 Build Importer {mod.TOOL_VERSION} 2026-12-13 16:00:00",
          hdr)
    check("log file name",
          os.path.basename(mod.gui_log_path(appdir))
          == "PoE2BuildImporter.log")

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
