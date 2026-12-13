#!/usr/bin/env python3
"""Tests for the per-OS game path detection of poe2-import-build.

Rules covered (S2: same codebase works for the user on Linux and the friend
on Windows):

  1. windows_game_candidates(profile) -> game-dir candidates for
     "My Games/Path of Exile 2" under every Documents folder the profile
     may use: English and Spanish names ("Documents"/"Documentos"), local
     and OneDrive (including "OneDrive - <org>" corporate), in priority
     order. On Windows the real Documents location (registry User Shell
     Folders) is consulted first; on this Linux host the registry is
     absent and the filesystem fallbacks are what is tested.
  2. linux_game_dirs(steamapps_dirs) -> every compatdata Proton prefix game
     dir found under the given Steam libraries (fake tree in tmpdir).
  3. buildplanner_for(game_dir) -> "<game_dir>/BuildPlanner" (or None).
  4. windows_game_running(tasklist_output) -> True only when a line starts
     with a PoE2 exe image name (case-insensitive), False for noise.
  5. detect_game_dir() returns a str or None on this host without crashing.
  6. game_running() returns a bool on this host (pgrep on Linux,
     tasklist on Windows).

Usage: python3 tests/test_paths.py
"""

import importlib.util
import os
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
    mod = load_module()

    print("== windows_game_candidates (unit, fake Windows profile) ==")
    tmpw = tempfile.mkdtemp(prefix="poe2paths-win-")

    def norm(p):
        return p.replace("\\", "/")

    def mk_game(*parts):
        p = os.path.join(tmpw, *parts, "My Games", "Path of Exile 2")
        os.makedirs(p)
        return p

    docs = mk_game("Documents")
    docs_es = mk_game("Documentos")
    od_corp = mk_game("OneDrive - ACME", "Documentos")

    cands = mod.windows_game_candidates(tmpw)
    check("english local Documents found", docs in cands, str(cands))
    check("spanish Documentos found", docs_es in cands, str(cands))
    check("corporate OneDrive found", od_corp in cands, str(cands))
    check("Documents ranks first", cands and cands[0] == docs, str(cands))
    check("all end in My Games/Path of Exile 2",
          all(norm(c).endswith("My Games/Path of Exile 2") for c in cands),
          str(cands))
    check("empty profile yields no candidates",
          mod.windows_game_candidates(os.path.join(tmpw, "nada")) == [])

    print("== linux_game_dirs (unit, fake compatdata tree) ==")
    tmp = tempfile.mkdtemp(prefix="poe2paths-test-")
    game = os.path.join(tmp, "SteamLibrary", "steamapps", "compatdata",
                        "2694490", "pfx", "drive_c", "users", "steamuser",
                        "Documents", "My Games", "Path of Exile 2")
    os.makedirs(game)
    fake_lib = os.path.join(tmp, "SteamLibrary", "steamapps")
    found = mod.linux_game_dirs([fake_lib])
    check("fake Proton prefix found", found == [game],
          f"found={found!r} want={game!r}")
    check("nonexistent library yields nothing",
          mod.linux_game_dirs([os.path.join(tmp, "nope")]) == [])

    print("== buildplanner_for (unit) ==")
    check("join", mod.buildplanner_for("/g/Path of Exile 2")
          == os.path.join("/g/Path of Exile 2", "BuildPlanner"))
    check("None passthrough", mod.buildplanner_for(None) is None)

    print("== windows_game_running (unit) ==")
    running = ("PathOfExileSteam.exe                  7584 Console"
               "  1    123 K")
    idle = ("firefox.exe                          999 Console  1  5 K\n"
            "steam.exe                            1000 Console  1  9 K")
    check("running exe detected", mod.windows_game_running(running) is True)
    check("case-insensitive match",
          mod.windows_game_running("pathofexilesteam.exe 1 Console 1 K")
          is True)
    check("x64 exe detected",
          mod.windows_game_running("PathOfExile_x64Steam.exe  1 Cons 1 K")
          is True)
    check("unrelated processes -> False",
          mod.windows_game_running(idle) is False)
    check("empty output -> False", mod.windows_game_running("") is False)

    print("== detect_game_dir / game_running (host sanity) ==")
    gd = mod.detect_game_dir()
    check("detect_game_dir returns str or None",
          gd is None or (isinstance(gd, str) and os.path.isabs(gd)),
          repr(gd))
    check("game_running returns bool",
          isinstance(mod.game_running(), bool))

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
