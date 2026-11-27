#!/usr/bin/env python3
"""Tests for the game-only mode (--no-pob / auto-skip) of poe2-import-build.

The Windows friend has PoE2 but no Path of Building (S4). His flow must be:
.build copied into the game BuildPlanner (+ optional filters), exit 0, and NO
PoB XML generated (no tree/gems/passives data needed at all).

Rules covered:
  1. --no-pob: .build copied to the game, no .xml written, exit 0, and the
     log says PoB generation was skipped.
  2. Auto-skip: a --pob-root without TreeData (friend's machine) behaves the
     same as --no-pob, exit 0.
  3. Regression: with a real PoB root and no --no-pob, the XML is still
     generated (Linux user flow unchanged).

Usage: python3 tests/test_game_only.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                      "..", "poe2-import-build.py")
POB_ROOT = os.path.expanduser("~/.local/share/RustyPathOfBuilding2")
BUILD = os.path.expanduser(
    "~/Downloads/Acolyte of Chayula - Level 100 - nato_best - poe.ninja.build")

FAILURES = []


def check(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def run(build, extra, tmp):
    """Run the real CLI against a fake game dir under tmp."""
    game = os.path.join(tmp, "game")
    os.makedirs(os.path.join(game, "BuildPlanner"), exist_ok=True)
    out = os.path.join(tmp, "out")
    os.makedirs(out, exist_ok=True)
    cmd = [sys.executable, SCRIPT, build,
           "--buildplanner", os.path.join(game, "BuildPlanner"),
           "--gamedir", game, "--out-dir", out] + extra
    r = subprocess.run(cmd, capture_output=True, text=True)
    full = r.stdout + r.stderr
    xmls = [f for f in os.listdir(out) if f.endswith(".xml")]
    copied = os.path.exists(
        os.path.join(game, "BuildPlanner", os.path.basename(build)))
    return r, full, xmls, copied


def main():
    if not os.path.exists(BUILD):
        raise SystemExit(f"no .build at {BUILD}; run with an existing file")

    print("== --no-pob (game only) ==")
    tmp1 = tempfile.mkdtemp(prefix="poe2nopob-test-")
    r, full, xmls, copied = run(BUILD, ["--no-pob"], tmp1)
    check("exit 0", r.returncode == 0,
          f"rc={r.returncode} out={full.strip()[-300:]}")
    check(".build copied to game", copied)
    check("no PoB XML written", xmls == [], str(xmls))
    check("log says PoB skipped", "skipping PoB" in full, full.strip()[-300:])

    print("== auto-skip (pob root without TreeData) ==")
    tmp2 = tempfile.mkdtemp(prefix="poe2autoskip-test-")
    fake_root = os.path.join(tmp2, "no-pob-here")
    os.makedirs(fake_root)
    r, full, xmls, copied = run(BUILD, ["--pob-root", fake_root], tmp2)
    check("exit 0", r.returncode == 0,
          f"rc={r.returncode} out={full.strip()[-300:]}")
    check(".build copied to game", copied)
    check("no PoB XML written", xmls == [], str(xmls))
    check("log says PoB skipped", "skipping PoB" in full, full.strip()[-300:])

    print("== regression: real pob root still generates the XML ==")
    tmp3 = tempfile.mkdtemp(prefix="poe2reg-test-")
    r, full, xmls, copied = run(BUILD, [], tmp3)
    check("exit 0", r.returncode == 0,
          f"rc={r.returncode} out={full.strip()[-300:]}")
    check("PoB XML written", len(xmls) == 1, str(xmls))
    check("nothing about skipping", "skipping PoB" not in full)

    for t in (tmp1, tmp2, tmp3):
        shutil.rmtree(t, ignore_errors=True)
    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
