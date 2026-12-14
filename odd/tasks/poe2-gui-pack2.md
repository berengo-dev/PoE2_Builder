# poe2-gui-pack2: friend-pack (GUI memory + NeverSink download + update notice)

Header: three GUI/CLI improvements selected by the user to make the
friend's Windows exe self-sufficient. All three preserve the tool's
deterministic philosophy: the user (or friend) chooses; the tool only
places, downloads-on-demand from pinned URLs, and reports. No auto-update,
no web UI, no new external dependencies.

## Specs

- S1 (user selection "A) Memoria GUI + Copiar log", from request
  "Podemos mejorar o agregar algo mas que sea util a la herramienta?"):
  the GUI remembers the friend's folders and options between runs, and
  any run's log can be shared with the user for remote debugging.
  - Portable JSON config written next to the launcher: when frozen, the
    exe's own folder (os.path.dirname(sys.executable)); when running
    from the repo, the script's folder. Name: PoE2BuildImporter.json.
  - Persisted keys: gamedir, pob_root, out_dir, no_game, no_pob,
    no_filter_select. The builds/filters lists are NOT persisted
    (session-specific).
  - Missing or corrupted config file -> GUI opens with the same defaults
    as today (detection unchanged), never crashes.
  - New "Copiar log" button: full log text to the clipboard.
  - Each import run also writes PoE2BuildImporter.log next to the config
    (overwrite per run) with a first line: "PoE2 Build Importer <VERSION>
    <fecha/hora local>". Missing VERSION before T1: introduce the
    TOOL_VERSION constant ("1.0.0") and show it in the window title:
    "PoE2 Build Importer 1.0.0".
- S2 (user selection "B) Descarga filtro NeverSink"):
  downloading the loot filter no longer requires hunting the repo by hand.
  - CLI: new repeatable-friendly option --neversink TIER (accepts both
    number 0-6 and exact tier name, e.g. "1", "1-REGULAR"). Downloads
    "NeverSink's filter 2 - <TIER>.filter" from the pinned official repo
    (NeverSinkDev/NeverSink-Filter-for-PoE2, branch main, root files;
    verify the exact 7 filenames from the GitHub contents API before
    encoding the map) into the game dir and selects it in the ini exactly
    like --filter (last-wins; composes with --no-filter-select,
    --gamedir, --dry-run, game-running guard).
  - GUI: a combobox "Descargar filtro NeverSink" with the 7 tiers; the
    chosen tier is passed to the CLI as --neversink at import time and
    shown in the filters listbox.
  - Bad tier -> clean error message, exit != 0, nothing written. Offline/
    download failure -> clean error, no partial .filter or ini changes.
- S3 (user selection "D) Aviso de nueva versión"):
  the exe tells the friend when a newer build exists. No auto-update.
  - CI (build-windows.yml) writes build_info.json ({"commit": <sha>,
    "date": <commit date iso>}) after checkout; the spec bundles it as
    data when present (local/dev builds without it simply skip the
    check; the spec must not fail when the file is absent).
  - GUI-only: at startup, a background thread GETs the latest commit of
    the repo branch via api.github.com (no auth, 4s timeout). If the
    embedded commit differs from the branch head -> log line + status
    label: "Version nueva disponible: pide a Beren el exe actualizado".
    On network error/timeout/no build_info -> stay silent, GUI works
    normally. The check never blocks the GUI.
- S4 (delivery): after S1-S3: README updated (all three features + new
  flags), full suite green, version 1.0.0, work-unit commits, push
  (user-approved), CI exe regenerated and downloaded to
  ~/Downloads/PoE2BuildImporter/PoE2BuildImporter.exe.

## Tasks

- T1, S1: GUI memory + Copiar log + TOOL_VERSION/title/log-file. Route:
  gentle-ai-worker (sequential; same-file units). Commit: 99fd65a
  (implemented inline: worker delegation was refused by the admission
  gate; test-first kept).
- T2, S2: --neversink TIER + GUI combobox, verified tier map. Route:
  gentle-ai-worker. Commit: fe11c92 (inline; worker gate refused
  delegation). Deviation logged in L4: the tier shows in the combobox
  itself rather than the filters listbox (listbox entries are validated
  as existing files).
- T3, S3: build_info.json CI injection + startup update notice (GUI).
  Route: gentle-ai-worker. Commit: 4591157 (inline; same gate).
- T4, S4: verify all three on Linux (suite 7/7+, GUI smoke), README
  final pass, commit evidence in this doc, push + rebuild + download exe
  (user approves push). Route: inline (parent). Commit: 99fd65a, fe11c92,
  4591157, 1cc2357; exe from CI run 49135329119 (SUCCESS, 1cc2357) at
  ~/Downloads/PoE2BuildImporter/PoE2BuildImporter.exe
  (12 179 518 bytes, md5 2be493b8a5838f41fc321fe1cb8ab7c0).

## Log

- L1: user request, verbatim: "Podemos mejorar o agregar algo mas que sea
  util a la herramienta?"
- L2: user selections in the structured question (verbatim labels):
  "A) Memoria GUI + Copiar log", "B) Descarga filtro NeverSink",
  "D) Aviso de nueva versión". Explicitly NOT selected: "C) Drag & drop
  al exe" (leave the current arg-routing behavior untouched this pack).
- L3: implementation routing — the worker admission gate refused
  delegation for T1/T2 (units judged small for a writer's cost), so both
  landed inline with test-first kept; commit evidence in each task line.
- L4: S2 display deviation — the chosen tier is shown by the readonly
  combobox itself instead of adding a pseudo-entry to the filters
  listbox (listbox entries are file paths validated with os.path.isfile
  in gui_validate_state; a pseudo-entry would fail validation).
- L5: user decision on the private-repo constraint of S3 (the unauthed
  GitHub API 404s private repos, so the notice could never fire):
  selection "Hacer el repo público". Executed via
  `gh api -X PATCH repos/berengo-dev/PoE2_Builder -f private=false`
  (private=false confirmed) and verified: the pinned URL
  https://api.github.com/repos/berengo-dev/PoE2_Builder/commits/
  feature%2Fpoe2-import-gui now answers unauthenticated with the branch
  head sha. The S3 notice is therefore live for the friend.
