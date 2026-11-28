# Dota 2 Mod Updater

A Windows desktop app for updating custom Dota 2 VPK mods against the current game files. The optional **Fix Matchmaking** setting runs the local configuration repair from the same app after a successful VPK update; there is no separate fixer application.

## Features

- Updates custom VPK archives using the current `items_game.txt` from the installed Dota 2 VPK.
- Supports VPK v1/v2 directory archives, including multipart VPKs. If you select a numbered data part such as `pak01_000.vpk`, the app locates its matching `pak01_dir.vpk` index.
- Creates a `.bak` backup before rebuilding the selected archive.
- Optionally installs the updated archive under `game/Dota2SkinChanger/`.
- Optionally repairs local matchmaking configuration after the VPK update by syncing mod search paths and updating the local signature entry.

> **Important:** Close Dota 2 before running an update. The **Fix Matchmaking** option edits local game configuration and signature files; it does not guarantee online matchmaking compatibility or that modified files are permitted. Review Valve's current rules before using modified files online. The option is off by default.

## Download / Release builds

The standalone Windows app is built at:

```text
Release\Dota 2 Mod Updater.exe
```

The folder-based build, which can start faster, is at:

```text
dist\Dota 2 Mod Updater\Dota 2 Mod Updater.exe
```

Launch either executable. No separate Python installation is needed to run a packaged build.

## Run from source

Requires Windows, Python 3.11+, and Tkinter.

```powershell
py -3 run_dota2_mod_updater.py
```

To install the package in a virtual environment:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\dota2-mod-updater.exe
```

## Using the app

1. Close Dota 2.
2. Select the Dota 2 installation directory.
3. Select the custom VPK archive. For multipart archives, select the small `pak01_dir.vpk` index; selecting a numbered part automatically switches to its index.
4. Choose whether to create a `.bak` backup and auto-install the rebuilt VPK.
5. Optionally enable **Fix Matchmaking** to repair local mod search paths and signatures after the VPK update.
6. Click **UPDATE VPK** and confirm the selected actions.

The matchmaking repair uses the `Dota2SkinChanger` mod folder. It creates `.orig` baselines of the relevant configuration files before applying changes. It does not delete VPK archives.

## Building on Windows

`build.ps1` creates a virtual environment, installs PyInstaller, runs the tests, and builds both app formats:

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Outputs:

- `Release\Dota 2 Mod Updater.exe` — standalone executable.
- `dist\Dota 2 Mod Updater\` — folder-based executable and runtime files.

The first build needs an internet connection to download PyInstaller and its build dependencies.

## Tests

```powershell
$env:PYTHONPATH = "$PWD\src"
py -3 -m unittest discover -s tests -v
```

On Linux/macOS, for the format and merge tests:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Project layout

```text
dota2-mod-updater/
├── build.ps1
├── pyproject.toml
├── run_dota2_mod_updater.py
├── src/dota2_mod_updater/
│   ├── gui.py
│   ├── keyvalues.py
│   ├── matchmaking.py
│   ├── paths.py
│   ├── updater.py
│   └── vpk.py
└── tests/
    ├── test_gui_workflow.py
    ├── test_keyvalues.py
    ├── test_matchmaking.py
    ├── test_updater.py
    └── test_vpk.py
```

## Troubleshooting

- **Invalid VPK signature:** Select the matching `pak01_dir.vpk` index instead of a numbered data part. The app resolves this automatically when the matching index is present.
- **Dota 2 is running:** Close the game and retry. The integrated matchmaking repair requires the client to be closed.
- **Module import errors while running tests:** Set `PYTHONPATH` to the repository's `src` directory as shown above, or install the package with `python -m pip install -e .`.
- **Missing Release executable:** Run `powershell -ExecutionPolicy Bypass -File .\build.ps1` from the repository root.
- **Write/permission errors:** Ensure Dota 2 and Steam are closed and that your account can write to the selected Steam library and mod archive.
