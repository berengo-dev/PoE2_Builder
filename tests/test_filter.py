#!/usr/bin/env python3
"""Tests for the --filter (item filter) feature of poe2-import-build.

Runs the real CLI against an isolated fake game dir, a real .build file and
a real PoB root, and asserts the filter rules:

  1. --filter copies each .filter file into the game dir root.
  2. The ini's item_filter is auto-selected (last --filter wins).
  3. --no-filter-select leaves the ini untouched.
  4. --no-game skips all game-side writes (build, filters, ini).
  5. The PoB XML Notes get a FILTRO DE OBJETOS section listing the filters.
  6. Without --filter, nothing filter-related happens (prior behavior).

Usage: python3 tests/test_filter.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                      "..", "poe2-import-build.py")
BUILDPLANNER = ("/home/SteamLibrary/steamapps/compatdata/2694490/pfx/"
                "drive_c/users/steamuser/Documents/My Games/"
                "Path of Exile 2/BuildPlanner")
POB_ROOT = os.path.expanduser("~/.local/share/RustyPathOfBuilding2")

INI = "poe2_production_Config.ini"
INI_CONTENT = """[General]
language=spanish
texture_filtering=8
item_filter=None
item_filter_loaded_successfully=None
hide_all_filtered_ground_items=true
"""


def find_build():
    for f in sorted(os.listdir(BUILDPLANNER)):
        if f.endswith(".build"):
            return os.path.join(BUILDPLANNER, f)
    raise SystemExit("no .build file found for the test")


def run(build, game_dir, out_dir, *extra):
    cmd = [sys.executable, SCRIPT, build,
           "--buildplanner", os.path.join(game_dir, "BuildPlanner"),
           "--gamedir", game_dir, "--out-dir", out_dir, *extra]
    return subprocess.run(cmd, capture_output=True, text=True)


def check(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


FAILURES = []


def main():
    tmp = tempfile.mkdtemp(prefix="poe2filt-test-")
    game = os.path.join(tmp, "game")
    out = os.path.join(tmp, "out")
    os.makedirs(os.path.join(game, "BuildPlanner"))
    with open(os.path.join(game, INI), "w") as fh:
        fh.write(INI_CONTENT)
    build = find_build()

    # two filters: a real .filter body and a second one to prove last-wins
    f1 = os.path.join(tmp, "leveling.filter")
    f2 = os.path.join(tmp, "endgame.filter")
    with open(f1, "w") as fh:
        fh.write("Show\n    BaseType \"Rawhide Belt\"\n")
    with open(f2, "w") as fh:
        fh.write("Hide\n    Rarity Normal\n")

    try:
        # ---- rule 1+2+5: install both, auto-select the last one
        r = run(build, game, out, "--filter", f1, "--filter", f2)
        check("exit 0", r.returncode == 0, r.stderr[-300:])
        check("filter 1 copied", os.path.exists(os.path.join(game, "leveling.filter")))
        check("filter 2 copied", os.path.exists(os.path.join(game, "endgame.filter")))
        ini = open(os.path.join(game, INI)).read()
        m = re.search(r"^item_filter=(.*)$", ini, re.M)
        check("ini item_filter=endgame (last wins)", m and m.group(1) == "endgame",
              ini)
        check("ini other lines preserved", "texture_filtering=8" in ini
              and "language=spanish" in ini)
        check("build also copied to game",
              any(f.endswith(".build") for f in os.listdir(os.path.join(game, "BuildPlanner"))))
        xmls = os.listdir(out)
        check("one PoB xml written", len(xmls) == 1)
        notes = open(os.path.join(out, xmls[0])).read()
        check("Notes have FILTRO DE OBJETOS section",
              "== FILTRO DE OBJETOS ==" in notes)
        check("Notes list both filters",
              "leveling" in notes and "endgame" in notes)
        check("Notes say which one is selected",
              "Seleccionado en el juego: endgame" in notes)

        # ---- rule 3: --no-filter-select leaves the ini untouched
        with open(os.path.join(game, INI), "w") as fh:
            fh.write(INI_CONTENT)
        os.remove(os.path.join(game, "endgame.filter"))
        r = run(build, game, out, "--filter", f1, "--no-filter-select")
        check("no-select exit 0", r.returncode == 0, r.stderr[-300:])
        ini = open(os.path.join(game, INI)).read()
        check("ini untouched with --no-filter-select",
              re.search(r"^item_filter=None$", ini, re.M))
        check("filter still copied with --no-filter-select",
              os.path.exists(os.path.join(game, "leveling.filter")))

        # ---- rule 4: --no-game skips filters and ini entirely
        with open(os.path.join(game, INI), "w") as fh:
            fh.write(INI_CONTENT)
        for f in ("leveling.filter", "endgame.filter"):
            p = os.path.join(game, f)
            if os.path.exists(p):
                os.remove(p)
        r = run(build, game, out, "--filter", f1, "--filter", f2, "--no-game")
        check("no-game exit 0", r.returncode == 0, r.stderr[-300:])
        check("no-game: no filter copied",
              not os.path.exists(os.path.join(game, "leveling.filter")))
        check("no-game: ini untouched",
              re.search(r"^item_filter=None$", open(os.path.join(game, INI)).read(), re.M))

        # ---- rule 5b: without --filter, nothing filter-related happens
        with open(os.path.join(game, INI), "w") as fh:
            fh.write(INI_CONTENT)
        r = run(build, game, out)
        check("plain run exit 0", r.returncode == 0, r.stderr[-300:])
        check("plain run: ini untouched",
              re.search(r"^item_filter=None$", open(os.path.join(game, INI)).read(), re.M))
        xml = open(os.path.join(out, os.listdir(out)[0])).read()
        check("plain run: no FILTRO DE OBJETOS section",
              "FILTRO DE OBJETOS" not in xml)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if FAILURES:
        print(f"\nFAILED: {len(FAILURES)}")
        for n in FAILURES:
            print(f"  - {n}")
    else:
        print("\nAll checks passed.")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
