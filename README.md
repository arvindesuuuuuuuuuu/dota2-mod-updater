# Dota 2 Mod Updater

A lightweight desktop app for **Windows and Linux** that updates custom Dota 2 VPK mod archives against your current Dota 2 game files, with built-in and standalone **Fix Matchmaking** tools.

Zero third-party runtime dependencies — runs purely on Python `3.11+` and Tkinter.

## Features

- **Cross-platform Dota 2 auto-detection:** Locates Steam & `dota 2 beta` across Windows registry/library drives and Linux native (`~/.steam`, `~/.local/share/Steam`), **Snap** (`~/snap/steam`), **Flatpak**, `$XDG_DATA_HOME`, and `libraryfolders.vdf` libraries.
- **VPK v1/v2 & multipart support:** Handles directory archives (`pak01_dir.vpk`), automatically resolves numbered data parts (`pak01_000.vpk`), and includes compatibility extraction for non-standard `Dota2SkinChanger` archives (spoofed per-entry CRCs and `"`-quoted decoy entries).
- **Streaming VPK rebuild:** Streams payloads in `4 MiB` chunks when rebuilding archives so large mod packs (`~800 MB+`) rebuild cleanly without high memory spikes.
- **Safe backups & install:** Optionally creates a `.bak` backup before rebuilding and auto-installs the updated archive into `game/Dota2SkinChanger/pak01_dir.vpk`.
- **Matchmaking repair & restore:** Included inside the main window (**Fix matchmaking**) and as a dedicated standalone **Fix Matchmaking** window (`--fix-matchmaking`) to sync `gameinfo_branchspecific.gi`, clean polluted `gameinfo.gi` entries, refresh `dota.signatures`, or restore clean vanilla Valve files.

> **Important:** Close Dota 2 before updating or repairing matchmaking files. The **Fix Matchmaking** tool edits local configuration and signature files; it does not guarantee online matchmaking acceptance or that modified files are permitted under Valve's current rules.

---

## Linux / Ubuntu Quick Start

### Option 1: Install from GitHub Releases (`.deb` or `.tar.gz`)

- **Debian / Ubuntu (`.deb`):** installs `dota2-mod-updater`, `dota2-fix-matchmaking`, and app-menu shortcuts automatically:

```bash
sudo apt install ./dota2-mod-updater_1.2.0_all.deb
```

- **Portable standalone binary (`.tar.gz`, no Python install required):**

```bash
tar -xzf dota2-mod-updater-v1.2.0-linux-x86_64.tar.gz
cd dota2-mod-updater-v1.2.0-linux-x86_64
./install.sh
```

### Option 2: Run from source & install Desktop shortcuts

Install Python `3.11+` and Tkinter, clone the repo, and run the desktop shortcut installer:

```bash
sudo apt update && sudo apt install -y git python3 python3-tk
git clone https://github.com/arvindesuuuuuuuuuu/dota2-mod-updater.git
cd dota2-mod-updater
chmod +x install_linux.sh
./install_linux.sh
```

`install_linux.sh` installs SVG icons and creates trusted Desktop & Application Menu shortcuts for both:
- **Dota 2 Mod Updater** — main compact VPK updater window
- **Fix Matchmaking** — dedicated matchmaking repair & vanilla restore window (`--fix-matchmaking`)

To remove installed shortcuts and icons:

```bash
./install_linux.sh --uninstall
```

Or run directly from source without installing shortcuts:

```bash
python3 run_dota2_mod_updater.py
python3 run_dota2_mod_updater.py --fix-matchmaking
```

### Build Linux release packages

```bash
./build_linux.sh
```

Outputs `dist/dota2-mod-updater_<version>_all.deb` and `dist/dota2-mod-updater-v<version>-linux-<arch>.tar.gz`.

---

## Windows Quick Start

### Packaged builds

- Standalone executable: `Release\Dota 2 Mod Updater.exe`
- Folder-based build: `dist\Dota 2 Mod Updater\Dota 2 Mod Updater.exe`

### Run from source

Requires Windows, Python `3.11+`, and Tkinter:

```powershell
py -3 run_dota2_mod_updater.py
py -3 run_dota2_mod_updater.py --fix-matchmaking
```

Editable install in a virtual environment:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\dota2-mod-updater.exe
.\.venv\Scripts\dota2-fix-matchmaking.exe
```

### Build Windows executables

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

---

## Using the App

### Updating a Mod VPK
1. Close Dota 2.
2. Confirm the auto-detected **Dota 2 Folder** (or click **Detect** / **Browse**).
3. Click **Browse** on **Mod VPK File** and select your mod's `pak01_dir.vpk` (or a numbered part such as `pak01_000.vpk`).
4. Choose options:
   - **Backup (.bak):** save the original VPK as `.vpk.bak`
   - **Install to Dota 2:** copy the rebuilt archive to `game/Dota2SkinChanger/pak01_dir.vpk`
   - **Fix matchmaking:** repair `gameinfo_branchspecific.gi` and `dota.signatures` right after updating
5. Click **Update VPK** and confirm.

### Standalone Fix Matchmaking
Launch via the **Fix Matchmaking** shortcut or `--fix-matchmaking`:
- **Fix Matchmaking:** removes foreign edits from `gameinfo.gi`, creates `.orig` baselines, mounts `Dota2SkinChanger` in `gameinfo_branchspecific.gi`, and signs `dota.signatures` (automatically checking `linuxsteamrt64` then `win64` on Linux).
- **Restore Vanilla:** removes mod search paths and post-`DIGEST` signature overrides to return to Valve's verified baseline.

---

## Tests

Run the full unit test suite on Linux/macOS:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

On Windows PowerShell:

```powershell
$env:PYTHONPATH = "$PWD\src"
py -3 -m unittest discover -s tests -v
```

---

## Project Layout

```text
dota2-mod-updater/
├── assets/
│   ├── dota2-fix-matchmaking.svg
│   └── dota2-mod-updater.svg
├── build.ps1
├── build_linux.sh
├── install_linux.sh
├── pyproject.toml
├── README.md
├── run_dota2_mod_updater.py
├── src/dota2_mod_updater/
│   ├── __init__.py
│   ├── __main__.py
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
    ├── test_paths.py
    ├── test_updater.py
    └── test_vpk.py
```

---

## Troubleshooting

- **Dota 2 folder not detected on Linux:** Click **Detect** after checking Steam library paths, or click **Browse** and select your `dota 2 beta` folder containing `game/dota/pak01_dir.vpk`. Snap, Flatpak, `$XDG_DATA_HOME`, and standard `~/.steam` / `~/.local/share/Steam` paths are checked automatically.
- **No module named `tkinter` (Ubuntu/Debian):** Install it with `sudo apt install -y python3-tk`.
- **Obfuscated mod VPK (`CRC mismatch` / quoted decoy entries):** Supported automatically — the updater falls back to compatibility extraction (`verify_crc=False`, skipping `"` decoy entries) when encountering non-standard `Dota2SkinChanger` archives.
- **Invalid VPK signature:** Select `pak01_dir.vpk` (or a valid numbered data part beside it) instead of an unrelated file.
- **Dota 2 is running:** Close Dota 2 before running matchmaking repair or vanilla restore.
