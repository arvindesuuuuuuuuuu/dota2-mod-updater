# D2Thoughts Mod Updater

This repository is a maintainable reimplementation of the compiled updater that
was originally supplied in this folder. The original executable and `_internal`
runtime remain untouched as a local reference, but Git ignores them.

The updater reads the current `scripts/items/items_game.txt` from Dota 2's
`game/dota/pak01_dir.vpk`, applies item customizations found in a selected modded
VPK, and rebuilds that mod in place. It does not download updates from the
internet. A `.bak` copy is created by default before the mod is replaced.

## Project layout

- `src/d2thoughts_updater/paths.py` — Steam/Dota installation detection
- `src/d2thoughts_updater/keyvalues.py` — Valve KeyValues item merging
- `src/d2thoughts_updater/vpk.py` — dependency-free Valve VPK reader/writer
- `src/d2thoughts_updater/updater.py` — end-to-end update workflow
- `src/d2thoughts_updater/gui.py` — Tkinter desktop interface
- `tests/` — archive, merge, and end-to-end tests

## Run from source

Python 3.11 or newer with Tk support is required.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m d2thoughts_updater
```

If the `py` launcher is unavailable, use `python -m venv .venv` for the first
command.

Run the tests with:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Build the Windows application

The build script creates an isolated environment, runs the tests, and produces a
PyInstaller one-directory application under `dist`:

```powershell
.\build.ps1
```

## Merge policy

For item IDs shared by the official file and the mod, the updater applies changed
top-level scalar values and replaces the `visuals` and `portraits` blocks with the
mod's versions. Items found only in the mod are appended. Items found only in the
current official file are retained. The known promotional `item_description`
value from the old build is deliberately ignored.

The VPK writer creates a version-1, single-file archive. Reading supports both
version-1 and version-2 directory VPKs, including multipart archive data.

## Safety

Keep backups of important mods. The GUI enables backup creation by default, and
the update workflow rejects attempts to overwrite Dota 2's original VPK.
