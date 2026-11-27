# poe2-import-build: GUI multiplataforma + .exe para Windows

Two/three-line header: add a simple Tkinter GUI to the deterministic PoE2
build-import tool so a Windows friend (PoE2 only, no PoB) can use it, keep the
Linux CLI exactly as-is, and package a Windows `.exe` via PyInstaller built
on GitHub Actions (private repo, artifact download).

## Specs

- S1 (original request, verbatim): "Seria muy complicado crear una UI sencilla
  y un .exe? No tengo ni idea de como se crean, nunca he trabajado con
  aplicaciones asi. Es que quiero que un amigo que tambien juega poe pueda
  usar la herramienta.."
- S2 (cross-platform requirement, verbatim): "Y cual podria ser una opcion para
  que el pueda usarlo en Windows y yo aqui en Linux? Existe alguna solucion
  para hacerlo?"
- S3 (format decision): UI gráfica + .exe (ventana con selector de archivos,
  opciones y log; empaquetada como ejecutable de Windows).
- S4 (friend's stack decision): "Solo PoE2 (sin PoB)" — el flujo del amigo debe
  funcionar sin Path of Building: copiar el `.build` al BuildPlanner del juego
  (+ filtro opcional). PoB queda como función opcional si algún día lo instala.
- S5 (distribution channel decision): "GitHub privado + Actions" — preparar
  repo + workflow; el usuario lo sube a su cuenta como repo privado y descarga
  el `.exe` como artefacto. Nada se publica sin decisión explícita del usuario.

Non-goals (not requested): no web app, no installer/NSIS, no auto-update, no
Exile Compass integration, no changes to the import logic itself.

## Tasks

- T1 -> S2: OS path layer. Windows game dir =
  `%USERPROFILE%\Documents\My Games\Path of Exile 2` (no Proton prefix, no
  Steam scan); Linux keeps current detection. Refactor game-dir resolution into
  per-OS functions. Tests: tests/test_paths.py (unit, mocked HOME/USERPROFILE).
  Commit: work-unit commit on feature branch.
- T2 -> S4: game-only mode. New `--no-pob` + auto-skip of PoB XML generation
  when no PoB root exists (Windows friend). `.build` copy + filter install
  still run. Test: e2e with fake game dir + real .build, asserting no XML and
  exit 0. Commit: work-unit.
- T3 -> S1,S3: Tkinter GUI (`--gui`). Thin wrapper: file list, folder pickers
  (auto-filled from detection), filter list, options checkboxes, Import button,
  log pane, import in background thread. Headless tests of the pure state/
  validation logic (no Tk mainloop). Commit: work-unit.
- T4 -> S5: packaging. git init (local only), PyInstaller spec (windowed),
  `.github/workflows/build.yml` (windows-latest, python 3.12, pyinstaller,
  artifact upload), `.gitignore` (data cache, __pycache__, dist), README
  section "para tu amigo" (steps to build + use). Push to GitHub = user's
  action, never ours. Commit: work-unit.
- T5 -> all: final verification on Linux (GUI smoke launch without mainloop,
  full test suites, README/docs coherent) and close. Commit: work-unit.

## Log

- L1 (user, verbatim): "Vale tengo otra pregunta sobre la herramienta. Seria
  muy complicado crear una UI sencilla y un .exe? No tengo ni idea de como se
  crean, nunca he trabajado con aplicaciones asi. Es que quiero que un amigo
  que tambien juega poe pueda usar la herramienta.."
- L2 (user, verbatim, answering scope questions): friend OS: "Y cual podria ser
  una opcion para que el pueda usarlo en Windows y yo aqui en Linux? Existe
  alguna solucion para hacerlo?"; format: "UI gráfica + .exe"; stack: "Solo PoE2
  (sin PoB)".
- L3 (user, verbatim): channel decision: "GitHub privado + Actions".
- L4 (decision by architect, explained to user): single Python codebase, OS
  abstraction for paths, Tkinter GUI shared by both OSes, PyInstaller only
  built on Windows via GitHub Actions (private repo) because cross-compiling
  .exe from Linux is impossible.
- L5 (user, verbatim): remote repo URL: "Este es el repo remoto de git:
  git@github.com:berengo-dev/PoE2_Builder.git". Origin configured locally;
  SSH verified (ls-remote OK, empty repo). Git identity (user: "La que
  tienes en engram de beren-dev"): berengo-dev
  <231420778+berengo-dev@users.noreply.github.com>, repo-local.
- T1 commit evidence: a59e93d feat(paths): per-OS game dir detection.
- T2 commit evidence: 6e8ab6d feat(game-only): --no-pob + auto-skip when
  no PoB data is present.
- T3 commit evidence: 7c5542c feat(gui): simple cross-platform Tkinter
  interface behind --gui.
- T4 commit evidence: f960c91 feat(packaging): PyInstaller spec + GitHub
  Actions build for the Windows exe; plus f5d8992 chore(tests) versioning
  the pre-existing suites.
- T5 close (verified): 6 suites run locally, 5 GREEN; test_filter's only
  failing check is the ini "last wins" with PoE2 open (the designed guard,
  environmental). CI run 46037967124 (build-windows-exe) SUCCESS on
  windows-latest; artifact PoE2BuildImporter-windows = 11 140 307 bytes,
  downloadable from the repo's Actions tab. GUI visual smoke NOT run on
  this host: Tk is missing (libtk8.6.so) and installing it needs the user's
  sudo (open decision); GUI routing is covered headless by
  tests/test_packaging.py and the Tk widgets will first render in the
  friend's Windows exe.
- T5 addendum (post-close, verified): the user installed tk 8.6.16
  (sudo pacman -S tk). GUI visual smoke PASSED on this host:
  `/usr/bin/python3 poe2-import-build.py --gui` opened the window on the
  Hyprland display, user closed it, clean exit 0, no output/errors.
  Note: the default PATH python (brew 3.14) lacks _tkinter, so the GUI on
  this host is launched with /usr/bin/python3. exe delivered to
  ~/Downloads/PoE2BuildImporter/PoE2BuildImporter.exe (11 406 808 bytes,
  md5 47ec502a1b21565a6d2d30464936194e), downloaded via gh from the CI
  artifact.
- L6 (environment note): this Linux host has no working Tkinter
  (libtk8.6.so missing; brew python lacks _tkinter, system python too).
  GUI code must import tkinter lazily (only on --gui) so the CLI, all tests
  and the tool itself stay Tk-free; local visual smoke is deferred to T5
  and may need `sudo pacman -S tk` (user decision).
