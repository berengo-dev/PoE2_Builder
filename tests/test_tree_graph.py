#!/usr/bin/env python3
"""Tests for tree adjacency construction of poe2-import-build.

Regression for the poe.ninja crash: PoB tree.json can contain dangling
connections (an edge pointing to a node id that is NOT in tree["nodes"];
e.g. node 44683 "SIX" -> 5162 in TreeData/0_5). The auto-bridge BFS used
to explode with KeyError: 5162 when it walked such an edge.

Rules covered:
  1. build_adjacency() drops connections to ids missing from pnodes.
  2. Valid edges stay, in both directions.
  3. Dict-form connections ({"id": "101"}) are still supported.
  4. Every key/neighbor in adj exists in pnodes (no dangling ids anywhere).
  5. End-to-end: the real poe.ninja .build imports without crashing.

Usage: python3 tests/test_tree_graph.py
"""

import importlib.util
import os
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                      "..", "poe2-import-build.py")
POE_NINJA_BUILD = os.path.expanduser(
    "~/Downloads/Acolyte of Chayula - Level 100 - nato_best - poe.ninja.build")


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
    # synthetic tree: 100 (start) <-> 101 <-> 102, plus a dangling edge
    # 100 -> 5162 where 5162 is NOT a node (the real-world defect shape)
    pnodes = {
        100: {"name": "MonkStart", "connections": [101, 5162]},
        101: {"name": "ES small", "connections": [{"id": "100"},
                                                  {"id": "102"}]},
        102: {"name": "Jewel", "connections": [101]},
    }

    print("== build_adjacency (unit) ==")
    mod = load_module()
    adj = mod.build_adjacency(pnodes)
    check("no dangling neighbor ids in adj", 5162 not in adj)
    check("no dangling ids inside neighbor sets",
          all(all(n in pnodes for n in ns) for ns in adj.values()))
    check("valid edge kept both ways",
          101 in adj[100] and 100 in adj[101])
    check("dict-form connections supported",
          100 in adj[101] and 102 in adj[101])
    check("adj covers every node", set(adj) == set(pnodes))

    print("== poe.ninja .build end-to-end (regression) ==")
    if os.path.exists(POE_NINJA_BUILD):
        out = tempfile.mkdtemp(prefix="poe2tree-test-")
        cmd = [sys.executable, SCRIPT, POE_NINJA_BUILD,
               "--no-game", "--out-dir", out]
        r = subprocess.run(cmd, capture_output=True, text=True)
        check("exit code 0", r.returncode == 0,
              f"rc={r.returncode} stderr={r.stderr.strip()[-300:]}")
        check("no KeyError traceback",
              "KeyError" not in r.stderr, r.stderr.strip()[-300:])
        xmls = [f for f in os.listdir(out) if f.endswith(".xml")]
        check("PoB XML generated", bool(xmls), str(os.listdir(out)))
    else:
        print("  [skip] poe.ninja .build not present; unit tests only")

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
