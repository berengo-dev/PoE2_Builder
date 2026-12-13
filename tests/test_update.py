#!/usr/bin/env python3
"""Tests for the new-version notice (S3 of odd/tasks/poe2-gui-pack2.md).

Rules covered:
  1. load_build_info(path): {commit, date} dict for a valid file; None
     for missing, corrupted, non-dict or commit-less files (dev builds
     simply have no build_info.json -> check skipped).
  2. version_notice(local_commit, remote_commit): message only when both
     exist and differ; None when equal or either is missing.
  3. fetch_remote_commit(url, opener): the head sha from the GitHub
     API payload; None on network error, bad JSON, or payload without a
     sha (silent offline behavior, never an exception).
  4. REPO_HEAD_URL points at the pinned repo and branch.

Usage: python3 tests/test_update.py
"""

import importlib.util
import json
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


class _FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def main():
    mod = load_module()
    tmp = tempfile.mkdtemp(prefix="poe2update-test-")

    print("== load_build_info (unit) ==")
    good = os.path.join(tmp, "build_info.json")
    with open(good, "w", encoding="utf-8") as fh:
        json.dump({"commit": "a" * 40, "date": "2026-12-13T16:00:00+00:00"},
                  fh)
    info = mod.load_build_info(good)
    check("valid file -> dict",
          info == {"commit": "a" * 40,
                   "date": "2026-12-13T16:00:00+00:00"}, repr(info))
    check("missing file -> None",
          mod.load_build_info(os.path.join(tmp, "nope.json")) is None)
    with open(good, "w", encoding="utf-8") as fh:
        fh.write("{corrupted")
    check("corrupted -> None", mod.load_build_info(good) is None)
    with open(good, "w", encoding="utf-8") as fh:
        json.dump(["not", "a", "dict"], fh)
    check("non-dict -> None", mod.load_build_info(good) is None)
    with open(good, "w", encoding="utf-8") as fh:
        json.dump({"date": "2026-12-13"}, fh)
    check("dict without commit -> None", mod.load_build_info(good) is None)

    print("== version_notice (unit) ==")
    msg = mod.version_notice("b" * 40, "c" * 40)
    check("different commits -> notice",
          isinstance(msg, str) and len(msg) > 0, repr(msg))
    check("same commits -> no notice",
          mod.version_notice("b" * 40, "b" * 40) is None)
    check("no local commit -> no notice",
          mod.version_notice(None, "c" * 40) is None)
    check("no remote commit -> no notice",
          mod.version_notice("b" * 40, None) is None)

    print("== fetch_remote_commit (unit, fake opener) ==")
    url = "https://api.example/commits/x"
    check("payload sha returned",
          mod.fetch_remote_commit(
              url, opener=lambda u, timeout=0: _FakeResp({"sha": "d" * 40}))
          == "d" * 40)
    check("payload without sha -> None",
          mod.fetch_remote_commit(
              url, opener=lambda u, timeout=0: _FakeResp({"html_url": "x"}))
          is None)

    def net_err(u, timeout=0):
        raise OSError("no network")

    check("network error -> None (no raise)",
          mod.fetch_remote_commit(url, opener=net_err) is None)

    def bad_json(u, timeout=0):
        return _FakeResp(None)

    check("bad json payload -> None",
          mod.fetch_remote_commit(url, opener=bad_json) is None)

    print("== pinned repo/branch URL ==")
    check("REPO_HEAD_URL pins repo + branch",
          mod.REPO_HEAD_URL ==
          "https://api.github.com/repos/berengo-dev/PoE2_Builder/"
          "commits/feature%2Fpoe2-import-gui",
          repr(getattr(mod, "REPO_HEAD_URL", None)))

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
