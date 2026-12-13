#!/usr/bin/env python3
"""Tests for the integrated NeverSink loot-filter download.

Rules covered (S2 of odd/tasks/poe2-gui-pack2.md):
  1. neversink_tier: '0'..'6' and exact tier names resolve to the
     canonical tier key (case-insensitive); anything else -> None.
  2. neversink_filename: the verified canonical filenames of the official
     repo (NeverSinkDev/NeverSink-Filter-for-PoE2, branch main).
  3. neversink_url: raw.githubusercontent URL, percent-encoded
     (space %20, apostrophe %27).
  4. prepare_neversink_filters with an injected fetch: downloads each
     tier under its canonical name; unknown tier -> (None, message)
     with nothing written; failed download -> (None, message), also
     nothing written (no partial state for later steps).
  5. gui_build_command passes a selected tier as --neversink TIER.

Usage: python3 tests/test_neversink.py
"""

import importlib.util
import os
import sys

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

    print("== neversink_tier (unit) ==")
    check("'1' -> '1'", mod.neversink_tier("1") == "1")
    check("'0' -> '0'", mod.neversink_tier("0") == "0")
    check("'1-REGULAR' -> '1'", mod.neversink_tier("1-REGULAR") == "1")
    check("case-insensitive name",
          mod.neversink_tier("regular") == "1")
    check("'6-UBER-PLUS-STRICT' -> '6'",
          mod.neversink_tier("6-UBER-PLUS-STRICT") == "6")
    check("junk -> None", mod.neversink_tier("junk") is None)
    check("'7' -> None", mod.neversink_tier("7") is None)
    check("empty -> None", mod.neversink_tier("") is None)

    print("== neversink_filename / neversink_url (unit) ==")
    fname = mod.neversink_filename("1")
    check("canonical filename",
          fname == "NeverSink's filter 2 - 1-REGULAR.filter", fname)
    check("7 tiers defined",
          sorted(mod.NEVERSINK_TIERS) == ["0", "1", "2", "3", "4", "5", "6"],
          repr(getattr(mod, "NEVERSINK_TIERS", None)))
    url = mod.neversink_url("1")
    check("pinned repo raw URL",
          url == "https://raw.githubusercontent.com/NeverSinkDev/"
                 "NeverSink-Filter-for-PoE2/main/"
                 "NeverSink%27s%20filter%202%20-%201-REGULAR.filter",
          url)

    print("== prepare_neversink_filters (unit, injected fetch) ==")
    fake = {
        mod.neversink_url("1"): b"FAKE REGULAR FILTER",
        mod.neversink_url("3"): b"FAKE STRICT FILTER",
    }
    paths, err = mod.prepare_neversink_filters(
        ["1", "3-STRICT"], fetch=lambda u: fake[u])
    check("no error", err is None, repr(err))
    check("two paths", paths is not None and len(paths) == 2, repr(paths))
    if paths:
        check("canonical basenames",
              os.path.basename(paths[0]) ==
              "NeverSink's filter 2 - 1-REGULAR.filter"
              and os.path.basename(paths[1]) ==
              "NeverSink's filter 2 - 3-STRICT.filter",
              repr([os.path.basename(p) for p in paths]))
        ok_content = (open(paths[0], "rb").read() == b"FAKE REGULAR FILTER"
                      and open(paths[1], "rb").read() == b"FAKE STRICT FILTER")
        check("downloaded content written", ok_content)

    paths, err = mod.prepare_neversink_filters(
        ["1", "junk"], fetch=lambda u: fake[u])
    check("unknown tier -> error message",
          paths is None and err and "junk" in err, repr(err))

    def boom(url):
        raise OSError("no network")

    paths, err = mod.prepare_neversink_filters(["1"], fetch=boom)
    check("download failure -> error, no paths",
          paths is None and err and "1-REGULAR" in err, repr(err))

    print("== GUI passes the tier to the CLI ==")
    argv = mod.gui_build_command(
        dict(builds=["/x/a.build"], filters=[], no_game=False, no_pob=False,
             no_filter_select=False, gamedir=None, buildplanner=None,
             pob_root=None, out_dir=None, neversink="1-REGULAR"))
    check("--neversink in argv",
          argv == ["/x/a.build", "--neversink", "1-REGULAR"], repr(argv))
    argv = mod.gui_build_command(
        dict(builds=["/x/a.build"], neversink=None))
    check("no tier -> no flag",
          argv == ["/x/a.build"], repr(argv))

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
