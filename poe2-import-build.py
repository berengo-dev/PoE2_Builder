#!/usr/bin/env python3
"""poe2-import-build: import GGG/MaxRoll PoE2 .build files into your local setup.

Pipeline for one or more .build files:
  1. Copy each one into the PoE2 BuildPlanner folder (Steam/Proton prefix) so
     the in-game Build Planner shows it after a client restart.
  2. Convert them into Path of Building 2 XML build(s) with:
       - one cumulative tree Spec per level stage (from level_interval),
       - auto-detected pathing bridge nodes (BFS over the PoB tree),
       - SkillSets with the guide's gems + supports,
       - a Notes cheat sheet: skills+supports per stage, allocation steps,
         the guide description and any auto-bridged nodes.
  3. Write the XML into the Rusty Path of Building 2 Builds folder.

Single file  -> one PoB build (Specs/SkillSets per level stage of the file).
Multi file   -> one MERGED PoB build: each file becomes one variant ordered
                by level (Spec titles and SkillSets carry the variant name).
                Use this for MaxRoll guides that export one .build per variant.

Usage:
  poe2-import-build <file.build> [more.build ...] [options]

Options:
  --pob-root DIR     RustyPathOfBuilding2 data root
                    (default: ~/.local/share/RustyPathOfBuilding2)
  --out-dir DIR      Where to write the PoB XML
                    (default: <pob-root>/userdata/Path of Building (PoE2)/Builds)
  --no-game          Skip copying into the game BuildPlanner folder
  --buildplanner DIR Explicit BuildPlanner folder (else auto-detected)
  --filter FILE      Item filter (.filter) to install into the game folder
                    (repeatable; each one is copied next to BuildPlanner,
                    and the LAST one is auto-selected in the game config)
  --no-filter-select  Copy filters but leave the game config ini untouched
  --gamedir DIR      Explicit game folder that owns BuildPlanner + the ini
                    (else auto-detected)
  --tree-version V   PoB tree version to use (default: newest in TreeData/)
  --refresh-data     Re-download the GGG PassiveSkills id table cache
  --dry-run          Do everything except writing files

Data cache: <script dir>/data/passives_default.json (GGG PassiveSkills id ->
skill number) is downloaded on first use from the RePoE export
(repoe-fork/poe2, data/passive_skill_trees/Default.json) and refreshed
with --refresh-data or automatically when older than 14 days.

Trees: PoB2 ships tree.json per version; newer versions (e.g. TreeData/1_0)
only carry tree.lua, which is parsed directly (a few seconds slower).
"""

import argparse
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import xml.dom.minidom as minidom
from typing import NoReturn

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
PASSIVES_URL = ("https://raw.githubusercontent.com/repoe-fork/poe2/master/"
                "data/passive_skill_trees/Default.json")
PASSIVES_FILE = os.path.join(DATA_DIR, "passives_default.json")
DATA_MAX_AGE_DAYS = 14

DESCRIPTION = ("Import GGG/MaxRoll PoE2 .build files "
               "(in-game planner + PoB2 XML; multi-file = merged by level).")


def log(msg):
    print(msg, file=sys.stderr)


def fail(msg) -> NoReturn:
    sys.exit(f"[!] {msg}")


def strip_markup(text):
    """Clean GGG build-planner inline markup (<s>{- ...}, <rgb(...)>{X}, tags)."""
    if not text:
        return ""
    t = re.sub(r"<rgb\([^)]*\)>", "", text)
    t = re.sub(r"<[a-z()0-9 ,]+>", "", t)
    t = t.replace("{", "").replace("}", "")
    t = re.sub(r"^\s*-(?!-)\s*", "  * ", t, flags=re.M)
    return t.strip()


def xml_escape(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def norm_interval(interval):
    """Normalize a .build level_interval to a [lo, hi] list."""
    if isinstance(interval, int):
        return [interval, 100]
    if len(interval) == 1:
        return [interval[0], 100]
    return list(interval)


# ---------------------------------------------------------------- Lua trees


class LuaParseError(ValueError):
    """Raised when a PoB tree.lua file deviates from the expected dialect."""


class _LuaParser:
    """Parser for PoB's machine-generated Lua table dumps (tree.lua).

    Supports the constructs PoB actually emits: 'return { ... }', keys as
    bare identifiers, ["quoted"] strings and [n] integers, and values as
    strings (with \" \\ \n \t \r escapes), integers, floats, booleans and
    nested tables. Contiguous [1..n] tables are returned as lists to match
    the shapes the equivalent tree.json would produce.
    """

    _NUM_RE = re.compile(r"-?\d+\.?\d*(?:[eE][-+]?\d+)?")
    _KEY_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=")
    _STR_CHUNK_CACHE = {}

    def __init__(self, text):
        self.s = text
        self.i = 0

    def error(self, msg) -> NoReturn:
        line = self.s.count("\n", 0, self.i) + 1
        raise LuaParseError(f"{msg} at line {line} (offset {self.i})")

    def skip_ws(self):
        s, n = self.s, len(self.s)
        i = self.i
        while i < n:
            c = s[i]
            if c in " \t\r\n":
                i += 1
            elif c == "-" and s.startswith("--", i):
                nl = s.find("\n", i)
                i = n if nl < 0 else nl + 1
            else:
                break
        self.i = i

    def parse(self):
        self.skip_ws()
        if not self.s.startswith("return", self.i):
            self.error("expected 'return'")
        self.i += len("return")
        val = self.parse_value()
        self.skip_ws()
        if self.i != len(self.s):
            self.error("trailing content")
        return val

    def parse_value(self):
        self.skip_ws()
        if self.i >= len(self.s):
            self.error("unexpected end of input")
        c = self.s[self.i]
        if c == "{":
            return self.parse_table()
        if c in ('"', "'"):
            return self.parse_string(c)
        m = re.match(r"true\b|false\b", self.s[self.i:])
        if m is not None:
            self.i += len(m.group(0))
            return m.group(0) == "true"
        m = self._NUM_RE.match(self.s, self.i)
        if m:
            tok = m.group(0)
            self.i = m.end()
            return float(tok) if ("." in tok or "e" in tok or "E" in tok) \
                else int(tok)
        self.error("unparsable value")

    def _str_chunk_re(self, q):
        rx = self._STR_CHUNK_CACHE.get(q)
        if rx is None:
            rx = re.compile("[^\\\\" + q + "]*")
            self._STR_CHUNK_CACHE[q] = rx
        return rx
    def parse_string(self, q):
        self.i += 1  # consume the opening quote
        chunk_re = self._str_chunk_re(q)
        out = []
        escapes = {"n": "\n", "t": "\t", "r": "\r", '"': '"',
                   "'": "'", "\\": "\\", "/": "/"}
        while True:
            if self.i >= len(self.s):
                self.error("unterminated string")
            m = chunk_re.match(self.s, self.i)
            if m is not None and m.end() > self.i:
                out.append(m.group(0))
                self.i = m.end()
                continue
            c = self.s[self.i]
            if c == q:
                self.i += 1
                return "".join(out)
            if c == "\\":
                if self.i + 1 >= len(self.s):
                    self.error("bad escape")
                out.append(escapes.get(self.s[self.i + 1], self.s[self.i + 1]))
                self.i += 2
            else:
                out.append(c)
                self.i += 1

    def parse_key(self):
        # assumes skip_ws done; returns the key, or None for a positional entry
        c = self.s[self.i]
        if c == "[":
            self.i += 1
            self.skip_ws()
            if self.s[self.i] in ('"', "'"):
                key = self.parse_string(self.s[self.i])
            else:
                m = self._NUM_RE.match(self.s, self.i)
                if m is None or not m.group(0).lstrip("-").isdigit():
                    self.error("bad [key]")
                key = int(m.group(0))
                self.i = m.end()
            self.skip_ws()
            if self.s[self.i] != "]":
                self.error("expected ]")
            self.i += 1
            self.skip_ws()
            if self.s[self.i] != "=":
                self.error("expected = after [key]")
            self.i += 1
            return key
        m = self._KEY_RE.match(self.s, self.i)
        if m:
            self.i = m.end()
            return m.group(1)
        return None

    def parse_table(self):
        self.i += 1  # consume {
        items = {}
        n_pos = 0
        while True:
            self.skip_ws()
            if self.i >= len(self.s):
                self.error("unterminated table")
            if self.s[self.i] == "}":
                self.i += 1
                break
            key = self.parse_key()
            val = self.parse_value()
            if key is None:
                n_pos += 1
                items[n_pos] = val
            else:
                items[key] = val
            self.skip_ws()
            if self.i < len(self.s) and self.s[self.i] in ",;":
                self.i += 1
        if items and all(isinstance(k, int) for k in items) \
                and sorted(items) == list(range(1, len(items) + 1)):
            return [items[k] for k in range(1, len(items) + 1)]
        return items


def load_lua_table(path) -> dict:
    """Parse a PoB Lua table dump (tree.lua) into Python structures."""
    try:
        with open(path) as fh:
            tree = _LuaParser(fh.read()).parse()
    except (OSError, LuaParseError) as e:
        fail(f"Cannot parse PoB tree {path}: {e}")
    if not isinstance(tree, dict):
        fail(f"PoB tree {path}: expected a table at the top level")
    return tree


def load_tree_data(pob_root, tree_version) -> tuple[dict, str]:
    """Load a PoB tree: tree.json when present, else parse tree.lua.

    PoB2 stopped shipping tree.json for new tree versions (TreeData/1_0
    only has tree.lua), so the Lua dialect is parsed directly. Returns
    (tree, source) where source names the file actually read.
    """
    tdir = os.path.join(pob_root, "TreeData", tree_version)
    json_path = os.path.join(tdir, "tree.json")
    if os.path.exists(json_path):
        try:
            with open(json_path) as fh:
                return json.load(fh), "tree.json"
        except (OSError, json.JSONDecodeError) as e:
            fail(f"Cannot read PoB tree {json_path}: {e}")
    lua_path = os.path.join(tdir, "tree.lua")
    if os.path.exists(lua_path):
        log(f"[i] tree.json missing for {tree_version}; "
            f"parsing tree.lua (takes a few seconds)...")
        return load_lua_table(lua_path), "tree.lua"
    fail(f"Cannot read PoB tree: neither tree.json nor tree.lua exists "
         f"in {tdir}")


# ---------------------------------------------------------------- data cache

# Fields kept in the pruned cache file (kept identical to the historical
# chesler410/poe2-build-forge pruned format so old caches stay loadable).
PASSIVES_FIELDS = ("id", "name", "is_notable", "is_keystone",
                   "is_jewel_socket", "ascendancy")


def prune_passives(raw):
    """Reduce a passives table to the small cache format.

    Accepts either the raw RePoE passive_skill_trees export (a dict with
    art/groups/passives/... where every passive is keyed by its hash and
    carries many more fields) or an already-pruned cache, which passes
    through unchanged.
    """
    if (isinstance(raw, dict) and "passives" in raw
            and "art" in raw and "groups" in raw):
        raw = raw["passives"]
    out = {}
    for num, entry in raw.items():
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        pruned = {f: entry.get(f, "" if f == "ascendancy" else False)
                  for f in PASSIVES_FIELDS}
        if pruned["ascendancy"] is None:
            pruned["ascendancy"] = ""
        out[str(num)] = pruned
    return out


def load_passives_data(refresh=False):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except OSError as e:
        fail(f"Cannot create data dir {DATA_DIR}: {e}")
    if not refresh and os.path.exists(PASSIVES_FILE):
        try:
            mtime = os.path.getmtime(PASSIVES_FILE)
        except OSError as e:
            fail(f"Cannot stat cached passives table ({e}): try --refresh-data")
        age_days = (datetime.datetime.now()
                    - datetime.datetime.fromtimestamp(mtime)).days
        if age_days <= DATA_MAX_AGE_DAYS:
            try:
                with open(PASSIVES_FILE) as fh:
                    return json.load(fh)
            except (OSError, json.JSONDecodeError) as e:
                fail(f"Cannot read cached passives table ({e}): "
                     f"try --refresh-data")
        else:
            log("[i] Passive id table cache is stale, refreshing...")
    log("[i] Downloading PassiveSkills id table from RePoE (repoe-fork/poe2)...")
    try:
        tmp_path = PASSIVES_FILE + ".tmp"
        urllib.request.urlretrieve(PASSIVES_URL, tmp_path)
        with open(tmp_path) as fh:
            data = prune_passives(json.load(fh))
        if not data:
            raise ValueError("empty passives table")
        with open(PASSIVES_FILE, "w") as fh:
            json.dump(data, fh, separators=(",", ":"))
            fh.write("\n")
        os.unlink(tmp_path)
        return data
    except (OSError, json.JSONDecodeError, ValueError) as e:
        fail(f"Could not download/parse passives table: {e}")


# ---------------------------------------------------------------- locations

WIN_GAME_EXES = ("pathofexilesteam.exe", "pathofexile_x64steam.exe",
                 "pathofexile.exe", "pathofexile_x64.exe")


def windows_documents_dirs(user_profile):
    """'Documents' folders a Windows profile may actually use, priority order.

    The authoritative source is the registry (Known Folders: the shell
    "Personal" value already reflects OneDrive redirection or a custom
    drive). Registry misses fall back to pattern matching under the
    profile: English and Spanish names, local and OneDrive (including
    "OneDrive - <org>" corporate accounts). Non-Windows hosts (tests, the
    user's Linux) have no winreg: only the fallbacks run.
    """
    out = _registry_documents()
    patterns = [
        "Documents", "Documentos",
        "OneDrive", "OneDriveDocumentos",
        os.path.join("OneDrive*", "Documents"),
        os.path.join("OneDrive*", "Documentos"),
    ]
    for pat in patterns:
        for d in sorted(glob.glob(os.path.join(user_profile, pat))):
            if os.path.isdir(d) and d not in out:
                out.append(d)
    return out


def _registry_documents():
    """Known-Folders 'Personal' (real Documents) from the Windows
    registry, in priority order; empty list on non-Windows hosts.

    winreg only exists on Windows, so it is imported dynamically and the
    whole function is a no-op elsewhere (the user's Linux host, the test
    suite). "User Shell Folders" stores REG_EXPAND_SZ paths (%USERPROFILE%
    style) and "Shell Folders" the already-expanded copy; both are read,
    "User Shell Folders" first as the canonical source.
    """
    try:
        import importlib
        reg = importlib.import_module("winreg")
    except ImportError:
        return []
    out = []
    for subkey in ("User Shell Folders", "Shell Folders"):
        try:
            key = reg.OpenKey(
                reg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\\"
                + subkey)
            with key:
                val, _ = reg.QueryValueEx(key, "Personal")
            path = os.path.expandvars(val)
            if path and path not in out:
                out.append(path)
        except OSError:
            pass
    return out


def windows_game_candidates(user_profile):
    """Candidate 'My Games/Path of Exile 2' folders for a Windows profile.

    The Windows client (Steam or standalone) writes BuildPlanner and the
    config ini directly into the user's Documents, but "Documents" itself
    is not fixed: Windows in Spanish names it "Documentos", OneDrive
    (personal or corporate) redirects it, and power users move it to
    another drive. Every such Documents folder is tried, in the priority
    order of windows_documents_dirs.
    """
    base = os.path.join("My Games", "Path of Exile 2")
    return [os.path.join(d, base) for d in windows_documents_dirs(user_profile)]


def linux_game_dirs(steamapps_dirs):
    """Game dirs found in Proton compatdata prefixes of the given Steam
    libraries (Linux: the game writes inside the Wine/Proton prefix)."""
    out = []
    for sdir in steamapps_dirs:
        pat = os.path.join(sdir, "compatdata", "*", "pfx", "drive_c",
                           "users", "*", "Documents", "My Games",
                           "Path of Exile 2")
        out += sorted(glob.glob(pat))
    return out


def detect_game_dir():
    """Auto-detected folder owning BuildPlanner, .filters and the ini.

    Windows: the user's Documents/OneDrive Documents. Linux: every Steam
    library from libraryfolders.vdf plus common fallbacks.
    """
    if sys.platform.startswith("win"):
        profile = os.environ.get("USERPROFILE") or os.path.expanduser("~")
        for c in windows_game_candidates(profile):
            if os.path.isdir(c):
                return c
        return None
    steamapps_dirs = []
    vdf = os.path.expanduser("~/.steam/steam/steamapps/libraryfolders.vdf")
    try:
        with open(vdf) as fh:
            libs = re.findall(r'"path"\s+"([^"]+)"', fh.read())
        steamapps_dirs += [os.path.join(lib, "steamapps") for lib in libs]
    except OSError:
        pass
    steamapps_dirs += [
        os.path.expanduser("~/.steam/steam/steamapps"),
        "/home/SteamLibrary/steamapps",
    ]
    for d in linux_game_dirs(steamapps_dirs):
        return d
    return None


def buildplanner_for(game_dir):
    """BuildPlanner folder inside a game dir (None-safe)."""
    return os.path.join(game_dir, "BuildPlanner") if game_dir else None


def find_buildplanner():
    """Auto-detected BuildPlanner folder, or None if the game is not found."""
    return buildplanner_for(detect_game_dir())


# ---------------------------------------------------------------- item filter

INI_NAME = "poe2_production_Config.ini"


def find_gamedir(buildplanner_arg):
    """Folder that owns BuildPlanner, the .filter files and the config ini."""
    if buildplanner_arg:
        return os.path.dirname(os.path.abspath(buildplanner_arg))
    return detect_game_dir()


def windows_game_running(tasklist_output):
    """Parse `tasklist /NH` output; True if a PoE2 image name is listed."""
    for line in tasklist_output.splitlines():
        img = line.strip().lower()
        if any(img.startswith(e) for e in WIN_GAME_EXES):
            return True
    return False


def game_running():
    """True if a Path of Exile 2 process looks alive.

    Linux/Proton exe names contain the compact 'PathOfExile' token on
    purpose: log watchers and file managers spell the game 'Path of Exile'
    with spaces and must not trigger a false positive that would skip the
    ini selection. Windows checks the real exe image names via tasklist.
    """
    if sys.platform.startswith("win"):
        try:
            r = subprocess.run(["tasklist", "/NH"],
                               capture_output=True, text=True)
            return windows_game_running(r.stdout or "")
        except OSError:
            return False
    try:
        r = subprocess.run(["pgrep", "-i", "-f", "PathOfExile"],
                           capture_output=True, text=True)
        return bool(r.stdout.strip())
    except OSError:
        return False


def select_filter_in_ini(gamedir, filter_name, dry_run):
    """Write item_filter=<name> into the game config ini.

    The ini is read at launch and rewritten at exit, so the edit is skipped
    when the game is running (it would be silently overwritten).
    """
    ini_path = os.path.join(gamedir, INI_NAME)
    if game_running():
        log("[!] Game: PoE2 seems to be running; ini NOT touched (the game "
            "rewrites it on exit). Select the filter once in "
            "Options -> Game -> Item Filter.")
        return
    try:
        with open(ini_path) as fh:
            lines = fh.readlines()
    except OSError as e:
        log(f"[!] Game: cannot read {ini_path} ({e}); "
            f"select '{filter_name}' in Options -> Game -> Item Filter.")
        return
    new_line = f"item_filter={filter_name}\n"
    out, seen = [], False
    for line in lines:
        if re.match(r"^item_filter=", line):
            out.append(new_line)
            seen = True
        else:
            out.append(line)
    if not seen:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(new_line)
    if dry_run:
        log(f"[=] Game: would select item_filter={filter_name} in {ini_path}")
        return
    try:
        with open(ini_path, "w") as fh:
            fh.writelines(out)
    except OSError as e:
        fail(f"Cannot write {ini_path}: {e}")
    log(f"[+] Game: item_filter={filter_name} selected in the config ini "
        f"(verify in Options -> Game -> Item Filter if it looks inactive)")


def install_filters(filters, gamedir, dry_run, select):
    """Copy .filter files into the game folder and optionally select one.

    Returns the list of installed filter names (filename stems)."""
    names = []
    for p in filters:
        if not p.endswith(".filter"):
            fail(f"Item filter must be a .filter file (the game only lists "
                f"those): {p}")
        dst = os.path.join(gamedir, os.path.basename(p))
        try:
            same = False
            if os.path.exists(dst):
                with open(dst, "rb") as a, open(p, "rb") as b:
                    same = a.read() == b.read()
            if same:
                log(f"[=] Game: filter already installed ({dst})")
            else:
                if not dry_run:
                    shutil.copy2(p, dst)
                log(f"[+] Game: filter installed at {dst}")
        except OSError as e:
            fail(f"Cannot copy filter into game folder: {e}")
        names.append(os.path.basename(p)[:-len(".filter")])
    if select and names:
        select_filter_in_ini(gamedir, names[-1], dry_run)
    return names


# ------------------------------------------------- NeverSink filter download

# Verified from the official repo contents (branch main, root files):
# https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2
NEVERSINK_TIERS = {
    "0": "0-SOFT",
    "1": "1-REGULAR",
    "2": "2-SEMI-STRICT",
    "3": "3-STRICT",
    "4": "4-VERY-STRICT",
    "5": "5-UBER-STRICT",
    "6": "6-UBER-PLUS-STRICT",
}
NEVERSINK_URL_BASE = ("https://raw.githubusercontent.com/NeverSinkDev/"
                      "NeverSink-Filter-for-PoE2/main/")


def neversink_tier(spec):
    """Resolve a user tier spec ('0'..'6' or e.g. '1-REGULAR', case
    insensitive) to the canonical tier key, or None when unknown."""
    s = str(spec).strip().upper()
    if s in NEVERSINK_TIERS:
        return s
    for key, name in NEVERSINK_TIERS.items():
        if name.upper() == s or name.upper().split("-", 1)[-1] == s:
            return key
    return None


def neversink_filename(tier):
    return f"NeverSink's filter 2 - {NEVERSINK_TIERS[tier]}.filter"


def neversink_url(tier):
    return NEVERSINK_URL_BASE + urllib.parse.quote(neversink_filename(tier))


def download_filter_bytes(url, timeout=20):
    """Bytes of a filter URL (raises URLError/OSError on failure)."""
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read()


def prepare_neversink_filters(specs, fetch=None):
    """Download the requested NeverSink tiers into a temp folder under
    their canonical filenames, ready to be installed like --filter files.

    Returns (paths, error): on any unknown tier or failed download,
    (None, message) and nothing has been written for later steps. All
    tiers are resolved BEFORE any download starts, so a bad tier never
    leaves a half-downloaded set.
    """
    fetch = fetch or download_filter_bytes
    planned = []
    for spec in specs:
        tier = neversink_tier(spec)
        if tier is None:
            return None, (f"Unknown NeverSink tier: {spec!r} "
                           "(use 0-6 or the exact name, e.g. 1-REGULAR)")
        planned.append((tier, neversink_url(tier)))
    out_dir = tempfile.mkdtemp(prefix="poe2-neversink-")
    paths = []
    for tier, url in planned:
        fname = neversink_filename(tier)
        try:
            data = fetch(url)
        except (urllib.error.URLError, OSError, ValueError) as e:
            return None, (f"Cannot download NeverSink filter "
                           f"{tier} ({fname}): {e}")
        path = os.path.join(out_dir, fname)
        try:
            with open(path, "wb") as fh:
                fh.write(data)
        except OSError as e:
            return None, f"Cannot write {fname}: {e}"
        paths.append(path)
    return paths, None


def newest_tree_version(pob_root):
    tdata = os.path.join(pob_root, "TreeData")
    try:
        versions = [d for d in os.listdir(tdata)
                    if re.match(r"^\d+_\d+$", d)
                    and os.path.isdir(os.path.join(tdata, d))]
    except OSError as e:
        fail(f"Cannot list TreeData at {tdata}: {e}")
    if not versions:
        fail(f"No tree version dirs in {tdata}")
    return sorted(versions, key=lambda v: tuple(map(int, v.split("_"))))[-1]


# ---------------------------------------------------------------- Gems.lua

def parse_gems(pob_root):
    """Parse PoB2's Data/Gems.lua -> ({key: entry}, {gameId: entry})."""
    path = os.path.join(pob_root, "Data", "Gems.lua")
    try:
        with open(path) as fh:
            src = fh.read()
    except OSError as e:
        fail(f"Cannot read {path}: {e}")
    by_key, by_gameid = {}, {}
    for m in re.finditer(r'\n\t\["([^"]+)"\] = \{\n(.*?)\n\t\},', src, re.S):
        key, body = m.group(1), m.group(2)

        def g(pat, body=body):
            r = re.search(pat, body)
            return r.group(1) if r else ""
        entry = dict(key=key, gameId=g(r'gameId = "([^"]+)"') or key,
                     name=g(r'\bname = "([^"]+)"') or key.split("/")[-1],
                     variant=g(r'variantId = "([^"]+)"'),
                     granted=g(r'grantedEffectId = "([^"]+)"'))
        by_key[key] = entry
        if entry["gameId"]:
            by_gameid[entry["gameId"]] = entry
    return by_key, by_gameid


# ---------------------------------------------------------------- variants

class Variant:
    """One .build file: its stages, skills and metadata."""

    def __init__(self, build, path):
        self.build = build
        self.path = path
        self.name = build.get("name") or os.path.basename(path).rsplit(".", 1)[0]
        # "Guide Name - Variant" -> variant label, else file base name
        if " - " in self.name:
            self.label = self.name.rsplit(" - ", 1)[1]
        else:
            self.label = os.path.basename(path).rsplit(".", 1)[0]
        self.steps = []
        self.stages = []          # [{lo, hi, nodes}]
        self.bridged = []
        self.unmapped = []
        self.skills = []          # [{lo, hi, gid, name, sups, text}]
        self.gem_intervals = []
        self.gear = []            # [{inv, x, lo, hi, unique, text}]


def build_adjacency(pnodes):
    """Undirected adjacency between tree nodes, from `connections`.

    PoB tree.json can contain dangling connections: an edge whose target id
    is not present in `nodes` (e.g. 0_5: node 44683 "SIX" -> 5162, where
    5162 does not exist). Such edges are dropped, otherwise the auto-bridge
    BFS would hit non-existent nodes and crash with KeyError.
    """
    adj = {}
    for nid, n in pnodes.items():
        for c in n.get("connections", []):
            cid = int(c) if not isinstance(c, dict) else int(c["id"])
            if cid not in pnodes:
                continue  # dangling edge: target is not a node in this tree
            adj.setdefault(nid, set()).add(cid)
            adj.setdefault(cid, set()).add(nid)
    return adj


def load_variant(path, pnodes, id2skill, skill2nodes, adj, is_asc):
    try:
        with open(path) as fh:
            build = json.load(fh)
    except (OSError, json.JSONDecodeError) as e:
        fail(f"Invalid .build file {path}: {e}")
    v = Variant(build, path)

    # passives -> ordered steps
    for idx, p in enumerate(build.get("passives", [])):
        pid = p["id"] if isinstance(p, dict) else p
        interval = norm_interval(p.get("level_interval", [1, 100])
                                 if isinstance(p, dict) else [1, 100])
        text = (p.get("additional_text", "") if isinstance(p, dict) else "")
        m = re.search(r"Allocation Step #(\d+)", text)
        skills = id2skill.get(pid, [])
        node = skill2nodes.get(skills[0], [None])[0] if skills else None
        if node is None:
            v.unmapped.append(pid)
            continue
        v.steps.append(dict(order=int(m.group(1)) if m else idx,
                            pid=pid, node=node, interval=interval,
                            name=pnodes[node].get("name", pid)))
    v.steps.sort(key=lambda s: s["order"])

    # stages: level phases from interval boundaries. A phase's node set is
    # every passive whose level_interval covers the phase, so respec steps
    # (intervals that expire) drop out of later phases instead of piling up.
    intervals = sorted({tuple(s["interval"]) for s in v.steps})
    if intervals:
        bounds = sorted({iv[0] for iv in intervals}
                        | {iv[1] + 1 for iv in intervals if iv[1] < 100})
        for i, lo in enumerate(bounds):
            hi = bounds[i + 1] - 1 if i + 1 < len(bounds) else 100
            seen_ids, nodes = set(), []
            for s in v.steps:
                if (s["interval"][0] <= lo <= s["interval"][1]
                        and s["node"] not in seen_ids):
                    seen_ids.add(s["node"])
                    nodes.append(s["node"])
            if nodes:
                v.stages.append(dict(lo=lo, hi=hi, nodes=nodes))

    # auto-bridge disconnected main-tree nodes (BFS)
    for st in v.stages:
        nodeset = set(st["nodes"])
        if not nodeset:
            continue
        seen = {next(iter(nodeset))}
        frontier = list(seen)
        while frontier:
            x = frontier.pop()
            for y in adj.get(x, ()):
                if y in nodeset and y not in seen:
                    seen.add(y)
                    frontier.append(y)
        for n in sorted(nodeset - seen):
            if is_asc(n):
                continue  # ascendancy region is naturally separate
            prev, q, visited, found = {}, [n], {n}, None
            while q and found is None:
                x = q.pop(0)
                for y in adj.get(x, ()):
                    if y in seen:
                        found = x
                        break
                    if y not in visited and not is_asc(y):
                        visited.add(y)
                        prev[y] = x
                        q.append(y)
            if found is None:
                log(f"[!] {v.label}: node {n} ({pnodes[n]['name']}) "
                    f"unreachable in tree data")
                continue
            path_b, cur = [], found
            while cur is not None and cur != n:
                path_b.append(cur)
                cur = prev.get(cur)
            for b in reversed(path_b):
                if b not in st["nodes"]:
                    st["nodes"].append(b)
                    v.bridged.append((b, pnodes[b].get("name", str(b))))
    for b, nm in v.bridged:
        log(f"[+] {v.label}: auto-bridged pathing node {b} ({nm})")

    # skills / gems
    for sk in build.get("skills", []):
        gid = sk["id"] if isinstance(sk, dict) else sk
        interval = norm_interval(sk.get("level_interval", [1, 100])
                                 if isinstance(sk, dict) else [1, 100])
        e = GEMS_LOOKUP(gid)
        v.skills.append(dict(
            lo=interval[0], hi=interval[1], gid=gid,
            name=(e or {}).get("name") or gid.split("/")[-1],
            sups=[(s["id"] if isinstance(s, dict) else s)
                  for s in (sk.get("support_skills", []) if isinstance(sk, dict)
                            else [])],
            text=strip_markup(sk.get("additional_text", ""))
            if isinstance(sk, dict) else ""))
    v.gem_intervals = sorted({(s["lo"], s["hi"]) for s in v.skills})

    # equipment hints: one entry per inventory slot (the build's gear plan)
    for slot in build.get("inventory_slots", []):
        if not isinstance(slot, dict):
            continue
        iv = norm_interval(slot.get("level_interval") or [1, 100])
        v.gear.append(dict(
            inv=str(slot.get("inventory_id") or "?"),
            x=slot.get("slot_x", 0),
            lo=iv[0], hi=iv[1],
            unique=(slot.get("unique_name") or "").strip(),
            text=strip_markup(slot.get("additional_text", ""))))
    return v


GEMS_KEY = {}
GEMS_GAMEID = {}
NO_ASC = dict(asc_internal=None, class_id=None, asc_class_id=None,
               class_name=None, asc_name=None)


def GEMS_LOOKUP(gid):
    return GEMS_KEY.get(gid) or GEMS_GAMEID.get(gid)


# ---------------------------------------------------------------- XML pieces

def gem_xml(gid, level, gem_failures):
    e = GEMS_LOOKUP(gid)
    if not e or not e["granted"]:
        gem_failures.append(gid)
        return None
    return (f'\t\t\t\t<Gem enableGlobal1="true" enabled="true" '
            f'enableGlobal2="true" corrupted="false" gemId="{e["gameId"]}" '
            f'variantId="{e["variant"]}" count="1" corruptLevel="0" '
            f'statSetIndex="nil" nameSpec="{xml_escape(e["name"])}" '
            f'statSetIndexCalcs="nil" skillId="{e["granted"]}" '
            f'quality="0" level="{level}"/>')


def variant_skillset_xml(setid, v, gem_failures):
    """One SkillSet for a whole variant (merged mode)."""
    lo = min([s["lo"] for s in v.skills], default=1)
    title = f"{v.label} · Nivel {lo}+"
    out = [f'\t\t<SkillSet id="{setid}" title="{xml_escape(title)}">']
    n = 0
    for s in v.skills:
        n += 1
        lvl = max(1, min(20, s["lo"] + 5))
        label = f"Nivel {s['lo']}-{s['hi']} |  {s['name']}"
        if s["text"]:
            label += f" - {s['text'][:70]}"
        out.append(f'\t\t\t<Skill mainActiveSkill="1" mainActiveSkillCalcs="1" '
                   f'label="{xml_escape(label)}" enabled="true" '
                   f'includeInFullDPS="false">')
        g = gem_xml(s["gid"], lvl, gem_failures)
        if g:
            out.append(g)
        for sup in s["sups"]:
            g = gem_xml(sup, lvl, gem_failures)
            if g:
                out.append(g)
        out.append("\t\t\t</Skill>")
    out.append("\t\t</SkillSet>")
    return "\n".join(out) if n else ""


def stage_skillset_xml(setid, lo, hi, v, gem_failures):
    """One SkillSet for one gem-level interval of a variant (single mode)."""
    title = f"Nivel {lo}-{hi}"
    out = [f'\t\t<SkillSet id="{setid}" title="{title}">']
    n = 0
    for s in v.skills:
        if (s["lo"], s["hi"]) != (lo, hi):
            continue
        n += 1
        lvl = max(1, min(20, s["lo"] + 5))
        label = f"{title} |  {s['name']}"
        if s["text"]:
            label += f" - {s['text'][:70]}"
        out.append(f'\t\t\t<Skill mainActiveSkill="1" mainActiveSkillCalcs="1" '
                   f'label="{xml_escape(label)}" enabled="true" '
                   f'includeInFullDPS="false">')
        g = gem_xml(s["gid"], lvl, gem_failures)
        if g:
            out.append(g)
        for sup in s["sups"]:
            g = gem_xml(sup, lvl, gem_failures)
            if g:
                out.append(g)
        out.append("\t\t\t</Skill>")
    out.append("\t\t</SkillSet>")
    return "\n".join(out) if n else ""


def spec_xml(v, st, asc, merged, tree_version):
    asc_attrs = ""
    if asc["class_id"] is not None:
        asc_attrs = (f'ascendancyInternalId="{asc["asc_internal"]}" '
                     f'secondaryAscendClassId="nil" '
                     f'classId="{asc["class_id"]}" classInternalId="{asc["class_id"]}" '
                     f'ascendClassId="{asc["asc_class_id"]}"')
    title = f"Nivel {st['lo']}-{st['hi']}"
    if merged:
        title = f"{v.label} · Nivel {st['lo']}-{st['hi']}"
    return (f'\t\t<Spec title="{xml_escape(title)}" {asc_attrs} '
            f'nodes="{",".join(str(n) for n in st["nodes"])}" '
            f'masteryEffects="" treeVersion="{tree_version}"></Spec>')


# ---------------------------------------------------------------- equipment

SLOT_LABEL = {
    "Weapon1": "Arma 1",
    "Weapon2": "Arma 2 (swap)",
    "Offhand1": "Mano secundaria 1",
    "Offhand2": "Mano secundaria 2 (swap)",
    "Helm1": "Casco",
    "BodyArmour1": "Cuerpo",
    "Gloves1": "Guantes",
    "Boots1": "Botas",
    "Amulet1": "Amuleto",
    "Ring1": "Anillo 1",
    "Ring2": "Anillo 2",
    "Belt1": "Cinturon",
    "Trinket1": "Charm",
    "Flask1": "Frasco",
}


def parse_gear_text(text):
    """Split an inventory slot's additional_text into base type + stat buckets.

    Authors write a "Stat Priority" header followed by "Required:" and
    "Optional:" lists; uniques list their own mods with no marker at all
    (bucket "plain"). Returns (base, buckets).
    """
    base = ""
    buckets = {"required": [], "optional": [], "plain": []}
    section = "plain"
    for raw in (text or "").split("\n"):
        line = raw.strip()
        if not line or not set(line) - set("- "):
            continue                      # blank line or "-----" separator
        low = line.lower()
        if low.startswith("stat priority"):
            continue
        if low.startswith("required:"):
            section, line = "required", line.split(":", 1)[1].strip()
        elif low.startswith("optional:"):
            section, line = "optional", line.split(":", 1)[1].strip()
        if not line:
            continue
        if (not base and section == "plain" and not re.match(r"^\d\.", line)
                and len(line) <= 60):
            base = line
            continue
        buckets[section].append(line)
    return base, buckets


def gear_notes(v):
    """Level-grouped equipment hints taken from the build's inventory_slots."""
    if not v.gear:
        return []
    per_slot = {}
    for g in v.gear:
        per_slot.setdefault(g["inv"], set()).add(g["x"])
    intervals = []
    for g in v.gear:
        if (g["lo"], g["hi"]) not in intervals:
            intervals.append((g["lo"], g["hi"]))
    lines = []
    for lo, hi in intervals:
        lines += ["", f"-- Equipo · {v.label}: NIVEL {lo}-{hi} --"]
        for g in v.gear:
            if (g["lo"], g["hi"]) != (lo, hi):
                continue
            label = SLOT_LABEL.get(g["inv"], "") or str(g["inv"])
            if len(per_slot[g["inv"]]) > 1:
                label += f" (x{g['x']})"      # same slot id, several positions
            base, b = parse_gear_text(g["text"])
            if g["unique"]:
                head = f"UNIQUE OBLIGATORIO: {g['unique']}"
                if base and base != g["unique"]:
                    head += f"  — {base}"
            else:
                head = f"rare: {base}" if base else "rare: base sin indicar"
            lines.append(f"  {label}: {head}")
            if b["required"]:
                lines.append(f"      Requerido: {' + '.join(b['required'])}")
            if b["optional"]:
                lines.append(f"      Opcional: {' + '.join(b['optional'])}")
            if b["plain"]:
                tag = "Stats del unique" if g["unique"] else "Stats"
                lines.append(f"      {tag}: {' + '.join(b['plain'])}")
    return lines


def unique_summary_notes(variants):
    """One line per level stage that pins specific uniques by name."""
    lines = []
    for v in variants:
        groups = []                       # [((lo, hi), [names])]
        for g in v.gear:
            if not g["unique"]:
                continue
            iv = (g["lo"], g["hi"])
            group = next((x for x in groups if x[0] == iv), None)
            if group is None:
                group = (iv, [])
                groups.append(group)
            if g["unique"] not in group[1]:
                group[1].append(g["unique"])
        for (lo, hi), names in groups:
            lines.append(f"  {v.label} [{lo}-{hi}]: " + ", ".join(names))
    return lines


# ---------------------------------------------------------------- notes

def variant_notes(v):
    lines = []
    for lo, hi in v.gem_intervals:
        lines.append("")
        lines.append(f"-- {v.label}: NIVEL {lo}-{hi} --")
        n = 0
        for s in v.skills:
            if (s["lo"], s["hi"]) != (lo, hi):
                continue
            n += 1
            line = f"  {n}. {s['name']}"
            if s["text"]:
                line += f"  ({s['text'][:70]})"
            lines.append(line)
            sup_names = []
            for sup in s["sups"]:
                e = GEMS_LOOKUP(sup)
                sup_names.append(e["name"] if e else sup.split("/")[-1])
            if sup_names:
                lines.append(f"      Supports: {' + '.join(sup_names)}")
    return lines


def variant_steps_notes(v):
    lines = [f"== ORDEN DE ASIGNACION · {v.label} =="]
    for s in v.steps:
        lines.append(f"{s['order']:>3}. {s['name']}  [{s['pid']}] node {s['node']}")
    return lines


# ---------------------------------------------------------------- main

def main():
    global GEMS_KEY, GEMS_GAMEID
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    ap.add_argument("build_files", nargs="*")
    ap.add_argument("--gui", action="store_true",
                    help="launch the simple graphical interface")
    ap.add_argument("--pob-root", default=os.path.expanduser(
        "~/.local/share/RustyPathOfBuilding2"))
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--no-game", action="store_true")
    ap.add_argument("--buildplanner", default=None)
    ap.add_argument("--filter", dest="filters", action="append", default=[],
                    metavar="FILE",
                    help="item filter .filter to install into the game folder "
                         "(repeatable; last one gets selected)")
    ap.add_argument("--neversink", dest="neversink", action="append",
                    default=[], metavar="TIER",
                    help="download a NeverSink PoE2 filter tier (0-6 or a "
                         "name like 1-REGULAR) from the official repo and "
                         "install it like --filter (repeatable; last one "
                         "gets selected)")
    ap.add_argument("--no-filter-select", action="store_true",
                    help="copy filters but do not touch the game config ini")
    ap.add_argument("--gamedir", default=None,
                    help="explicit game folder owning BuildPlanner and the ini")
    ap.add_argument("--tree-version", default=None)
    ap.add_argument("--refresh-data", action="store_true")
    ap.add_argument("--no-pob", action="store_true",
                    help="skip the Path of Building XML generation "
                         "(game-only import; auto-used when no PoB data "
                         "is found)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.gui:
        gui_main()
        return
    if not args.build_files:
        ap.error("the following arguments are required: build_files")

    paths = [os.path.abspath(os.path.expanduser(f)) for f in args.build_files]
    for p in paths:
        if not os.path.exists(p):
            fail(f"File not found: {p}")
    filters = [os.path.abspath(os.path.expanduser(f)) for f in args.filters]
    for p in filters:
        if not os.path.exists(p):
            fail(f"Filter file not found: {p}")
    if args.neversink:
        dl_paths, err = prepare_neversink_filters(args.neversink)
        if err or not dl_paths:
            fail(err or "NeverSink download failed")
        filters += dl_paths
        log("[+] NeverSink: downloaded "
            + ", ".join(os.path.basename(p) for p in dl_paths))

    # ---- 1. game BuildPlanner copies
    if not args.no_game:
        bp = args.buildplanner or find_buildplanner()
        if bp:
            try:
                os.makedirs(bp, exist_ok=True)
            except OSError as e:
                fail(f"Cannot create BuildPlanner folder: {e}")
            for p in paths:
                dst = os.path.join(bp, os.path.basename(p))
                try:
                    same = False
                    if os.path.exists(dst):
                        with open(dst, "rb") as a, open(p, "rb") as b:
                            same = a.read() == b.read()
                    if same:
                        log(f"[=] Game: already in BuildPlanner ({dst})")
                    else:
                        if not args.dry_run:
                            shutil.copy2(p, dst)
                        log(f"[+] Game: copied to {dst} (restart PoE2 to see it)")
                except OSError as e:
                    fail(f"Cannot copy into BuildPlanner folder: {e}")
        else:
            log("[!] Game: BuildPlanner folder not found; "
                "use --buildplanner or --no-game")

    # ---- 1b. game item filters (--filter, last one gets selected)
    filter_names = []
    selected_filter = None
    if filters:
        if args.no_game:
            log("[i] Game: --no-game set; skipping filter install/selection")
        else:
            gd = (args.gamedir or find_gamedir(args.buildplanner))
            if gd:
                try:
                    os.makedirs(gd, exist_ok=True)
                except OSError as e:
                    fail(f"Cannot use game folder {gd}: {e}")
                filter_names = install_filters(
                    filters, gd, args.dry_run,
                    select=not args.no_filter_select)
                if (not args.no_filter_select and filter_names
                        and not args.dry_run):
                    selected_filter = filter_names[-1]
                elif args.no_filter_select:
                    selected_filter = None
            else:
                log("[!] Game: game folder not found for filters; "
                    "use --gamedir or --no-game")

    # ---- 1c. game-only mode: no PoB data -> nothing left to do
    if args.no_pob:
        log("[i] PoB: --no-pob set; skipping PoB XML generation "
            "(.build is in the game; restart PoE2 to see it)")
        return
    if not os.path.isdir(os.path.join(args.pob_root, "TreeData")):
        log(f"[i] PoB: no PoB data found at {args.pob_root}; "
            "skipping PoB XML generation (.build is in the game; "
            "restart PoE2 to see it)")
        return

    # ---- 2. shared data (tree, passives table, gems)
    tree_version = args.tree_version or newest_tree_version(args.pob_root)
    tree_path = os.path.join(args.pob_root, "TreeData", tree_version, "tree.json")
    tree, tree_src = load_tree_data(args.pob_root, tree_version)
    pnodes = {int(k): v for k, v in tree["nodes"].items()}
    src_note = "" if tree_src == "tree.json" else f", from {tree_src}"
    log(f"[i] PoB tree: {tree_version} ({len(pnodes)} nodes{src_note})")

    passives = load_passives_data(refresh=args.refresh_data)
    id2skill = {}
    for num, entry in passives.items():
        id2skill.setdefault(entry["id"], []).append(int(num))
    skill2nodes = {}
    for nid, n in pnodes.items():
        skill2nodes.setdefault(n.get("skill"), []).append(nid)

    adj = build_adjacency(pnodes)

    def is_asc(nid):
        return bool(pnodes[nid].get("ascendancyName"))

    GEMS_KEY, GEMS_GAMEID = parse_gems(args.pob_root)

    # ---- 3. load variants
    variants = [load_variant(p, pnodes, id2skill, skill2nodes, adj, is_asc)
                for p in paths]

    # ascendancy: from the first file that declares one; warn on mismatches
    def resolve_asc(v):
        asc_internal = v.build.get("ascendancy")
        if not asc_internal:
            return None
        for c in tree["classes"]:
            for i, a in enumerate(c["ascendancies"]):
                if a.get("internalId") == asc_internal:
                    return dict(asc_internal=asc_internal, class_id=c["integerId"],
                                class_name=c["name"], asc_name=a["name"],
                                asc_class_id=i + 1)
        return "not-found"

    asc = None
    for v in variants:
        r = resolve_asc(v)
        if r == "not-found":
            fail(f"Ascendancy '{v.build.get('ascendancy')}' of {v.label} "
                 f"not found in PoB tree data")
        if r is None:
            continue
        if asc is None:
            asc = r
        elif r != asc:
            log(f"[!] Variants have different ascendancies "
                f"({r['asc_name']} vs {asc['asc_name']}); "
                f"keeping {asc['asc_name']}")

    merged = len(variants) > 1
    if merged:
        variants.sort(key=lambda v: (min([s["lo"] for s in v.stages], default=1),
                                     v.name))
        log("[i] Merge mode: variants ordered by level: "
            + " / ".join(v.label for v in variants))

    # build name for output
    if merged:
        names = [v.name for v in variants]
        bname = os.path.commonprefix(names).rstrip(" -")
        if len(bname) < 8:
            bname = names[0] + " (merged)"
    else:
        bname = variants[0].name
    log(f"== {bname}")

    for v in variants:
        if v.unmapped:
            log(f"[!] {v.label}: unmapped passive ids (skipped in PoB tree): "
                f"{v.unmapped}")

    # ---- 4. notes
    notes = [bname]
    authors = sorted({v.build.get("author") for v in variants
                      if v.build.get("author")})
    if authors:
        notes.append("Autor: " + ", ".join(authors))
    links, descs = [], []
    for v in variants:
        link = v.build.get("link")
        if link and link not in links:
            links.append(link)
        desc = strip_markup(v.build.get("description", ""))
        if desc and desc not in descs:
            descs.append(desc)
    for link in links:
        notes.append(f"Fuente: {link}")

    if len(descs) > 1:
        for i, desc in enumerate(descs, 1):
            notes += ["", f"== DESCRIPCION ({i} de {len(descs)}) ==", desc]
    else:
        for desc in descs:
            notes += ["", "== DESCRIPCION DE LA GUIA ==", desc]

    notes += ["", "== COMO USAR =="]
    if merged:
        notes.append("- Esta build FUSIONA varias variantes de la guia. "
                     "Elige la de tu nivel actual:")
        for v in variants:
            lo = min([s["lo"] for s in v.stages], default=1)
            notes.append(f"    * {v.label}: desde nivel {lo}")
    notes += ["- Pestana Tree: cambia de Spec segun tu nivel.",
              "- Pestana Skills: cambia de SKILL SET segun tu nivel "
              "(desplegable arriba a la izquierda).",
              "- Cada grupo de skills lleva su funcion en el nombre."]
    if any(v.gear for v in variants):
        notes.append("- Equipo: ver 'EQUIPO POR NIVEL' mas abajo (uniques "
                     "obligatorios y stats objetivo de los rares).")
    if filter_names:
        notes.append("- Loot: usa el filtro de objetos de la guia "
                     "(ver 'FILTRO DE OBJETOS' mas abajo).")
    for v in variants:
        if v.bridged:
            notes.append(f"- {v.label}: nodos puente anadidos automaticamente "
                         f"(no listados en la guia pero necesarios):")
            for b, nm in v.bridged:
                notes.append(f"    {nm} (node {b})")

    if any(v.gear for v in variants):
        notes += ["", "== EQUIPO POR NIVEL ==",
                  "- UNIQUE OBLIGATORIO = el autor fija ese unique por nombre; "
                  "sin el, la build no es la de la guia.",
                  "- El resto son rares: llega a los stats 'Requerido' con ese "
                  "tipo de base ('Opcional' = margen de mejora).",
                  "- Los # son valores, no tiradas: el .build no guarda afijos "
                  "ni rollos, asi que esto es un objetivo del autor.",
                  "- En el juego: Build Planner -> pasa el raton por el slot."]
        uniques = unique_summary_notes(variants)
        if uniques:
            notes += ["", "UNIQUES FIJADOS POR LA GUIA:"] + uniques + [
                "  (una variante que no aparezca aqui no exige unique)"]
        else:
            notes += ["", "Esta guia no fija ningun unique: todo son rares."]
        for v in variants:
            if merged:
                notes += ["", f"########## VARIANTE: {v.label} ##########"]
            notes += gear_notes(v)

    if filter_names:
        notes += ["", "== FILTRO DE OBJETOS ==",
                  "- Instalado(s) en el juego: " + ", ".join(filter_names),
                  "  (carpeta 'My Games/Path of Exile 2'; NO en OnlineFilters)"]
        if selected_filter:
            notes.append(f"- Seleccionado en el juego: {selected_filter} "
                         "(Options -> Game -> Item Filter).")
        else:
            notes.append("- Seleccion manual: Options -> Game -> Item Filter "
                         "-> elige uno de la lista.")

    notes += ["", "== SKILLS Y SUPPORTS POR NIVEL =="]
    for v in variants:
        if merged:
            notes.append("")
            notes.append(f"########## VARIANTE: {v.label} ##########")
        notes += variant_notes(v)

    for v in variants:
        if v.steps:
            notes.append("")
            if merged:
                notes += variant_steps_notes(v)
            else:
                notes += variant_steps_notes(v)

    notes_text = "\n".join(notes).replace("&", "&amp;").replace("<", "&lt;")

    # ---- 5. assemble XML
    gem_failures = []
    specs, sets = [], []
    if merged:
        for v in variants:
            for st in v.stages:
                specs.append(spec_xml(v, st, asc or NO_ASC, True, tree_version))
        for i, v in enumerate(variants, 1):
            x = variant_skillset_xml(i, v, gem_failures)
            if x:
                sets.append(x)
        build_level = max(min([s["lo"] for s in v.stages], default=1)
                          for v in variants)
    else:
        v = variants[0]
        for st in v.stages:
            specs.append(spec_xml(v, st, asc or NO_ASC, False, tree_version))
        for i, (lo, hi) in enumerate(v.gem_intervals, 1):
            x = stage_skillset_xml(i, lo, hi, v, gem_failures)
            if x:
                sets.append(x)
        build_level = v.stages[-1]["lo"] if v.stages else 1

    asc = asc or NO_ASC
    xml_text = f'''<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
\t<Build buildName="{xml_escape(bname)}" className="{xml_escape(asc['class_name'] or '')}" ascendClassName="{xml_escape(asc['asc_name'] or '')}" mainSocketGroup="1" viewMode="TREE" level="{build_level}" targetVersion="0_1">
\t</Build>
\t<Notes>
{notes_text}
\t</Notes>
\t<Tree activeSpec="1">
{chr(10).join(specs)}
\t</Tree>
\t<Skills showSupportGemTypes="ALL" activeSkillSet="1" showLegacyGems="false" sortGemsByDPS="false" defaultGemLevel="normalMaximum" defaultGemQuality="0">
{chr(10).join(sets)}
\t</Skills>
\t<Calcs>
\t\t<Input name="showEnemyLevel" number="20"/>
\t</Calcs>
\t<Config activeConfigSet="1">
\t\t<ConfigSet id="1" title="Default"/>
\t</Config>
\t<TreeView zoomLevel="8" zoomX="-439" zoomY="358" showStatDifferences="true" searchStr=""/>
\t<Import lastRealm="PoE2" exportParty="false" lastLeague="" importLink="" lastCharacterHash=""/>
\t<Party destination="All" append="false" ShowAdvanceTools="false"/>
</PathOfBuilding2>
'''

    try:
        minidom.parseString(xml_text)  # raises if broken
    except Exception as e:
        fail(f"Generated XML is not well-formed (bug, please report): {e}")

    out_dir = args.out_dir or os.path.join(
        args.pob_root, "userdata", "Path of Building (PoE2)", "Builds")
    safe = re.sub(r"[^\w \-().]", "_", bname).strip() or "imported-build"
    out_path = os.path.join(out_dir, f"{safe}.xml")
    if not args.dry_run:
        try:
            os.makedirs(out_dir, exist_ok=True)
            with open(out_path, "w") as fh:
                fh.write(xml_text)
        except OSError as e:
            fail(f"Cannot write {out_path}: {e}")
    log(f"[+] PoB: wrote {out_path} ({len(xml_text)} bytes)")
    if gem_failures:
        log(f"[!] Gems not found in PoB data (skipped): {sorted(set(gem_failures))}")
    specs_desc = " / ".join(
        f"lvl {st['lo']}-{st['hi']} ({len(st['nodes'])} nodos)"
        for v in variants for st in v.stages)
    log(f"[i] Specs: {specs_desc}")
    log("[i] Tip: abre la build en PoB y usa Import/Export -> Copy code "
        "para Exile Compass.")


# ---------------------------------------------------------------- gui (--gui)

POB_ROOT_DEFAULT = os.path.expanduser("~/.local/share/RustyPathOfBuilding2")

TOOL_VERSION = "1.0.0"
GUI_CONFIG_NAME = "PoE2BuildImporter.json"
GUI_LOG_NAME = "PoE2BuildImporter.log"
GUI_CONFIG_KEYS = ("gamedir", "pob_root", "out_dir",
                   "no_game", "no_pob", "no_filter_select")


def gui_state_dir(frozen, executable, script_dir):
    """Folder that owns the portable GUI config/log: the exe's own
    folder when frozen (SCRIPT_DIR is the ephemeral PyInstaller _MEIPASS
    there), the script's folder when running from the repo."""
    if frozen:
        return os.path.dirname(executable)
    return script_dir


def gui_config_path(base_dir):
    return os.path.join(base_dir, GUI_CONFIG_NAME)


def gui_log_path(base_dir):
    return os.path.join(base_dir, GUI_LOG_NAME)


def gui_load_config(path):
    """Persisted GUI settings, or {} (= all defaults) when the file is
    missing, unreadable, corrupted or not a dict of the known keys."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for key in GUI_CONFIG_KEYS:
        val = data.get(key)
        if key in ("no_game", "no_pob", "no_filter_select"):
            if isinstance(val, bool):
                out[key] = val
        elif isinstance(val, str) and val:
            out[key] = val
    return out


def gui_save_config(path, state):
    """Persist the GUI_CONFIG_KEYS of state (only set values; the builds
    and filters lists are session data and never saved). Returns False,
    never raises, when the target folder is not writable."""
    payload = {k: state[k] for k in GUI_CONFIG_KEYS if state.get(k)}
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
        return True
    except OSError:
        return False


def gui_log_header(now=None):
    """First line of the per-run log file: tool version + local time."""
    now = now or datetime.datetime.now()
    return (f"PoE2 Build Importer {TOOL_VERSION} "
            f"{now.strftime('%Y-%m-%d %H:%M:%S')}")


# ------------------------------------------------------ new-version notice

# CI (build-windows.yml) writes build_info.json with the built commit; the
# spec bundles it next to the main script. A GUI-only background check
# compares it with the branch head; no auto-update, ever.
REPO_HEAD_URL = ("https://api.github.com/repos/berengo-dev/PoE2_Builder/"
                 "commits/feature%2Fpoe2-import-gui")


def load_build_info(path):
    """Embedded build stamp {commit, date}, or None when missing,
    corrupted, not a dict, or without a commit string (dev builds)."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("commit"), str):
        return None
    return data


def version_notice(local_commit, remote_commit):
    """Notice text when the running build is older than the branch head;
    None when equal, unknown or incomplete (silent, never an error)."""
    if not local_commit or not remote_commit:
        return None
    if local_commit == remote_commit:
        return None
    return ("Version nueva disponible: tu build es anterior a la ultima "
            "version del repo; pide a Beren el PoE2BuildImporter.exe "
            "actualizado.")


def fetch_remote_commit(url, timeout=4, opener=None):
    """Head commit sha of the pinned repo branch via the GitHub API, or
    None on any network/parse error (offline stays silent)."""
    opener = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(
            url, headers={"Accept": "application/vnd.github+json",
                          "User-Agent": "PoE2BuildImporter-upcheck"})
        with opener(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError):
        return None
    sha = data.get("sha") if isinstance(data, dict) else None
    return sha if isinstance(sha, str) and sha else None


def gui_build_command(state):
    """Pure: GUI state dict -> CLI argv (program name excluded)."""
    argv = [str(p) for p in state.get("builds", [])]
    for f in state.get("filters", []):
        argv += ["--filter", str(f)]
    if state.get("neversink"):
        argv += ["--neversink", str(state["neversink"])]
    if state.get("no_game"):
        argv.append("--no-game")
    if state.get("no_pob"):
        argv.append("--no-pob")
    if state.get("no_filter_select"):
        argv.append("--no-filter-select")
    if state.get("gamedir"):
        argv += ["--gamedir", str(state["gamedir"])]
    if state.get("buildplanner"):
        argv += ["--buildplanner", str(state["buildplanner"])]
    if state.get("pob_root"):
        argv += ["--pob-root", str(state["pob_root"])]
    if state.get("out_dir"):
        argv += ["--out-dir", str(state["out_dir"])]
    return argv


def gui_validate_state(state):
    """Pure: [] when the state is ready to import, else human errors."""
    errs = []
    if not state.get("builds"):
        errs.append("elige al menos un archivo .build")
    for b in state.get("builds", []):
        if not os.path.isfile(b):
            errs.append(f"no existe: {b}")
    for f in state.get("filters", []):
        if not os.path.isfile(f):
            errs.append(f"filtro no encontrado: {f}")
    return errs


class _GuiApp:
    """Thin Tkinter wrapper: collects state, then runs the tested CLI
    as a subprocess and streams its log. No import logic lives here."""

    def __init__(self, root):
        self.root = root
        self.builds = []
        self.filters = []
        self.log_file = None
        self.state_dir = gui_state_dir(getattr(sys, "frozen", False),
                                      sys.executable, SCRIPT_DIR)
        cfg = gui_load_config(gui_config_path(self.state_dir))
        root.title(f"PoE2 Build Importer {TOOL_VERSION}")
        root.minsize(700, 520)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        top = ttk.Frame(root, padding=8)
        top.pack(fill="both", expand=True)

        bld = ttk.Labelframe(top, text="Builds (.build)", padding=6)
        bld.pack(fill="x")
        self.lb_builds = tk.Listbox(bld, height=4, selectmode="extended")
        self.lb_builds.pack(side="left", fill="x", expand=True)
        bb = ttk.Frame(bld)
        bb.pack(side="left", padx=6)
        ttk.Button(bb, text="Anadir builds...",
                   command=self.add_builds).pack(fill="x")
        ttk.Button(bb, text="Quitar",
                   command=self.rm_build).pack(fill="x", pady=4)

        flt = ttk.Labelframe(top, text="Filtro de objetos (opcional)",
                             padding=6)
        flt.pack(fill="x", pady=6)
        self.lb_filters = tk.Listbox(flt, height=3, selectmode="extended")
        self.lb_filters.pack(side="left", fill="x", expand=True)
        fb = ttk.Frame(flt)
        fb.pack(side="left", padx=6)
        ttk.Button(fb, text="Anadir filtros...",
                   command=self.add_filters).pack(fill="x")
        ttk.Button(fb, text="Quitar",
                   command=self.rm_filter).pack(fill="x", pady=4)
        self.var_noselect = tk.BooleanVar(
            value=bool(cfg.get("no_filter_select")))
        ttk.Checkbutton(
            flt, text="Copiar filtros pero no tocar el ini del juego",
            variable=self.var_noselect).pack(fill="x")
        nf = ttk.Frame(flt)
        nf.pack(fill="x", pady=(4, 0))
        ttk.Label(nf, text="Descargar NeverSink:").pack(side="left")
        self.cmb_neversink = ttk.Combobox(
            nf, state="readonly", width=22,
            values=[NEVERSINK_TIERS[k] for k in sorted(NEVERSINK_TIERS)])
        self.cmb_neversink.set("")
        self.cmb_neversink.pack(side="left", padx=6)

        dirs = ttk.Labelframe(top, text="Carpetas", padding=6)
        dirs.pack(fill="x")
        gd = cfg.get("gamedir") or detect_game_dir() or ""
        self.ent_game = self._dir_row(dirs, "Carpeta del juego:", gd)
        pob = cfg.get("pob_root") or (POB_ROOT_DEFAULT if os.path.isdir(
            os.path.join(POB_ROOT_DEFAULT, "TreeData")) else "")
        self.ent_pob = self._dir_row(dirs, "PoB (opcional):", pob)
        self.ent_out = self._dir_row(
            dirs, "XML de PoB en... (opcional):",
            cfg.get("out_dir") or "")

        opts = ttk.Frame(top)
        opts.pack(fill="x", pady=6)
        self.var_nogame = tk.BooleanVar(value=bool(cfg.get("no_game")))
        ttk.Checkbutton(opts, text="No tocar el juego",
                         variable=self.var_nogame).pack(side="left")
        self.var_nopob = tk.BooleanVar(
            value=bool(cfg.get("no_pob")) or not os.path.isdir(
                os.path.join(POB_ROOT_DEFAULT, "TreeData")))
        ttk.Checkbutton(opts, text="Sin XML de PoB",
                        variable=self.var_nopob).pack(side="left", padx=8)
        self.lbl_status = ttk.Label(opts, text="")
        self.lbl_status.pack(side="right", padx=8)
        self.btn_run = ttk.Button(opts, text="Importar",
                                  command=self.run_import)
        self.btn_run.pack(side="right")
        ttk.Button(opts, text="Copiar log",
                   command=self.copy_log).pack(side="right", padx=6)

        self.txt_log = scrolledtext.ScrolledText(top, height=12,
                                                 state="disabled")
        self.txt_log.pack(fill="both", expand=True)
        if gd:
            self.log_line(f"[gui] juego detectado: {gd}")
        else:
            self.log_line("[gui] juego no detectado; elige la carpeta "
                          "del juego con '...' si quieres copiar al juego")
        threading.Thread(target=self._check_update, daemon=True).start()

    def _dir_row(self, parent, label, value):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=label, width=26).pack(side="left")
        var = tk.StringVar(value=value)
        ttk.Entry(row, textvariable=var).pack(side="left",
                                              fill="x", expand=True)
        ttk.Button(row, text="...", width=3,
                   command=lambda: self._browse(var)).pack(side="left")
        return var

    def _browse(self, var):
        d = filedialog.askdirectory()
        if d:
            var.set(d)

    def add_builds(self):
        fs = filedialog.askopenfilenames(
            filetypes=[("Build planner (.build)", "*.build"),
                       ("Todo", "*")])
        for f in fs:
            if f not in self.builds:
                self.builds.append(f)
        self._refresh(self.lb_builds, self.builds)

    def rm_build(self):
        self._remove_selected(self.lb_builds, self.builds)

    def add_filters(self):
        fs = filedialog.askopenfilenames(
            filetypes=[("Loot filter (.filter)", "*.filter"),
                       ("Todo", "*")])
        for f in fs:
            if f not in self.filters:
                self.filters.append(f)
        self._refresh(self.lb_filters, self.filters)

    def rm_filter(self):
        self._remove_selected(self.lb_filters, self.filters)

    @staticmethod
    def _refresh(lb, items):
        lb.delete(0, "end")
        for it in items:
            lb.insert("end", it)

    @staticmethod
    def _remove_selected(lb, items):
        for i in sorted(lb.curselection(), reverse=True):
            del items[i]
        _GuiApp._refresh(lb, items)

    def state(self):
        return dict(builds=list(self.builds), filters=list(self.filters),
                    no_game=self.var_nogame.get(),
                    no_pob=self.var_nopob.get(),
                    no_filter_select=self.var_noselect.get(),
                    neversink=self.cmb_neversink.get() or None,
                    gamedir=self.ent_game.get().strip() or None,
                    buildplanner=None,
                    pob_root=self.ent_pob.get().strip() or None,
                    out_dir=self.ent_out.get().strip() or None)

    def log_line(self, line):
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", line.rstrip("\n") + "\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")
        if self.log_file:
            try:
                self.log_file.write(line.rstrip("\n") + "\n")
                self.log_file.flush()
            except OSError:
                self.log_file = None

    def copy_log(self):
        """Whole log to the clipboard, for sharing a run's output."""
        self.txt_log.configure(state="normal")
        text = self.txt_log.get("1.0", "end")
        self.txt_log.configure(state="disabled")
        self.root.clipboard_clear()
        self.root.clipboard_append(text.rstrip("\n"))
        self.lbl_status.configure(text="Log copiado")

    def _save_config(self, st):
        if not gui_save_config(gui_config_path(self.state_dir), st):
            self.log_line("[gui] aviso: no se pudo guardar la config "
                          "(carpeta de solo lectura?)")

    def _open_log_file(self):
        """Per-run log file, overwritten on each import run."""
        self._close_log_file()
        try:
            self.log_file = open(gui_log_path(self.state_dir), "w",
                                 encoding="utf-8")
            self.log_file.write(gui_log_header() + "\n")
        except OSError:
            self.log_file = None

    def _close_log_file(self):
        if self.log_file:
            try:
                self.log_file.close()
            except OSError:
                pass
            self.log_file = None

    def _on_close(self):
        self._close_log_file()
        self._save_config(self.state())
        self.root.destroy()

    def _check_update(self):
        """Background only: notice when a newer exe exists (frozen
        builds carry build_info.json; dev runs skip silently)."""
        base = getattr(sys, "_MEIPASS", None) or SCRIPT_DIR
        info = load_build_info(os.path.join(base, "build_info.json"))
        if not info:
            return
        remote = fetch_remote_commit(REPO_HEAD_URL)
        msg = version_notice(info.get("commit"), remote)
        if msg:
            self.root.after(0, lambda: self.log_line(f"[gui] {msg}"))

    def run_import(self):
        st = self.state()
        errs = gui_validate_state(st)
        if errs:
            messagebox.showerror("PoE2 Build Importer", "\n".join(errs))
            return
        self._save_config(st)
        self._open_log_file()
        argv = gui_build_command(st)
        if getattr(sys, "frozen", False):
            cmd = [sys.executable] + argv
        else:
            cmd = [sys.executable, os.path.abspath(__file__)] + argv
        self.btn_run.configure(state="disabled")
        self.lbl_status.configure(text="Importando...")
        threading.Thread(target=self._worker, args=(cmd,),
                         daemon=True).start()

    def _worker(self, cmd):
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                bufsize=1, env=env)
        for line in proc.stdout or []:
            self.root.after(0, lambda l=line: self.log_line(l))
        rc = proc.wait()
        self.root.after(0, lambda: self._done(rc))

    def _done(self, rc):
        self._close_log_file()
        self.btn_run.configure(state="normal")
        self.lbl_status.configure(text=f"Terminado (exit {rc})")


def gui_main():
    global tk, ttk, filedialog, messagebox, scrolledtext
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, scrolledtext, ttk
    except ImportError as e:
        fail("Tkinter is not available in this Python; use the command "
             f"line instead (error: {e})")
    root = tk.Tk()
    _GuiApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
