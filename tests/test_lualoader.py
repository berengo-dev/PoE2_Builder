#!/usr/bin/env python3
"""Tests for the tree.lua loader and the RePoE passives pruning.

PoB2 stopped shipping tree.json for new tree versions (TreeData/1_0 has
only tree.lua), so poe2-import-build must parse PoB's Lua dump dialect
directly. The upstream data source for the passive id table also moved:
RePoE (repoe-fork/poe2) publishes the raw passive_skill_trees/Default.json
export, which must be pruned to the small cache format before storing.

Rules covered:
  1. Lua dialect: identifiers, ["quoted"] and [n] keys, positional lists,
     strings with escapes, ints, floats, negative numbers, booleans,
     nested tables and comments all parse.
  2. Contiguous [1..n] tables become Python lists; others stay dicts.
  3. The real 0_5 tree.lua parses and matches its real tree.json on
     every field the tool consumes (skill, stringId, ascendancyName,
     name, connections, classes, integerId, internalId).
  4. prune_passives() turns a RePoE-shaped export into the cache format
     (only id/name/is_notable/is_keystone/is_jewel_socket/ascendancy).

Usage: python3 tests/test_lualoader.py
"""

import importlib.util
import json
import os
import sys

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                      "..", "poe2-import-build.py")
POB_ROOT = os.path.expanduser("~/.local/share/RustyPathOfBuilding2")
TREE_0_5 = os.path.join(POB_ROOT, "TreeData", "0_5")

FAILURES = []


def load_module():
    spec = importlib.util.spec_from_file_location("poe2tool", SCRIPT)
    assert spec is not None and spec.loader is not None, SCRIPT
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def main():
    mod = load_module()

    # ---- 1+2: dialect coverage on a synthetic fixture
    fixture = r'''return {
	-- leading comment
	num=42,
	float=-3.14,
	sci=1e-3,
	yes=true,
	no=false,
	str="plain",
	esc="a\"b\\c\nd",
	["quoted key"]="v",
	[10]="ten",
	list={
		"one",
		"two",
		[3]="three"
	},
	nested={
		inner={
			k=1
		}
	},
	trailing=9, -- trailing comment
}'''
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as fh:
        fh.write(fixture)
        path = fh.name
    try:
        t = mod.load_lua_table(path)
    finally:
        os.unlink(path)
    check("numbers: int/float/negative/sci",
          t["num"] == 42 and t["float"] == -3.14 and t["sci"] == 0.001)
    check("booleans", t["yes"] is True and t["no"] is False)
    check("string escapes",
          t["esc"] == 'a"b\\c\nd'.replace("\\\\", "\\"),
          repr(t.get("esc")))
    check("quoted + numeric keys",
          t["quoted key"] == "v" and t[10] == "ten")
    check("positional list becomes a list",
          t["list"] == ["one", "two", "three"], repr(t.get("list")))
    check("nested tables", t["nested"]["inner"]["k"] == 1)

    # ---- 3: real 0_5 tree.lua vs tree.json (fields the tool consumes)
    if not (os.path.isfile(os.path.join(TREE_0_5, "tree.lua"))
            and os.path.isfile(os.path.join(TREE_0_5, "tree.json"))):
        print("  [skip] real 0_5 tree files not present on this machine")
    else:
        lua = mod.load_lua_table(os.path.join(TREE_0_5, "tree.lua"))
        with open(os.path.join(TREE_0_5, "tree.json")) as fh:
            js = json.load(fh)
        lc, jc = lua["classes"], js["classes"]
        check("classes are a list and match count",
              isinstance(lc, list) and len(lc) == len(jc))
        same_cls = all(
            a["name"] == b["name"] and a["integerId"] == b["integerId"]
            and [x.get("internalId") for x in a.get("ascendancies", [])]
            == [x.get("internalId") for x in b.get("ascendancies", [])]
            for a, b in zip(lc, jc))
        check("class names/ids/ascendancies identical", same_cls)
        ln, jn = lua["nodes"], js["nodes"]
        check("node id sets identical",
              {str(k) for k in ln} == set(jn), 
              f"lua={len(ln)} json={len(jn)}")
        sid_mism = conn_mism = field_mism = 0
        for k, j in jn.items():
            l = ln[int(k)]
            for f in ("skill", "stringId", "ascendancyName", "name"):
                if l.get(f) != j.get(f):
                    field_mism += 1
            la = sorted(int(c["id"]) if isinstance(c, dict) else int(c)
                        for c in l.get("connections", []))
            lb = sorted(int(c["id"]) if isinstance(c, dict) else int(c)
                        for c in j.get("connections", []))
            if la != lb:
                conn_mism += 1
        check("per-node fields identical (skill/stringId/asc/name)",
              field_mism == 0, f"{field_mism} mismatches")
        check("per-node connections identical", conn_mism == 0,
              f"{conn_mism} mismatches")

    # ---- 4: prune_passives on a RePoE-shaped fixture
    repoe = {
        "art": {"irrelevant": "stuff"},
        "groups": [],
        "passives": {
            "4": {"hash": 4, "id": "lightning14", "name": "Shock Chance",
                  "is_notable": False, "is_keystone": False,
                  "is_jewel_socket": False, "stats": {"shock_chance_+%": 15},
                  "flavour_text": "junk", "icon": "junk.dds"},
            "1226": {"hash": 1226, "id": "AscendancyShadow2Notable7",
                     "name": "Something", "is_notable": True,
                     "is_keystone": False, "is_jewel_socket": False,
                     "ascendancy": "Shadow2", "stats": {}},
        },
    }
    pruned = mod.prune_passives(repoe)
    check("prune: same keys", set(pruned) == {"4", "1226"})
    check("prune: only the 6 cache fields",
          set(pruned["4"]) == {"id", "name", "is_notable", "is_keystone",
                               "is_jewel_socket", "ascendancy"},
          repr(pruned.get("4")))
    check("prune: values preserved",
          pruned["4"]["id"] == "lightning14"
          and pruned["4"]["ascendancy"] == ""
          and pruned["1226"]["ascendancy"] == "Shadow2"
          and pruned["1226"]["is_notable"] is True)
    already = {"4": {"id": "lightning14", "name": "Shock Chance",
                     "is_notable": False, "is_keystone": False,
                     "is_jewel_socket": False, "ascendancy": ""}}
    check("prune: already-pruned cache passes through",
          mod.prune_passives(already) == already)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        sys.exit(1)
    print("OK: all checks passed")


if __name__ == "__main__":
    main()
