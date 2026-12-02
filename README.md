# Dota 2 Mod Updater

A fast, lightweight **100% native Rust** desktop app for **Linux and Windows** (`eframe`/`egui`) that updates custom Dota 2 VPK mod archives against your current Dota 2 game files, with built-in and standalone **Fix Matchmaking** tools.

Zero Python or Tkinter runtime dependencies in the Linux binary — compiles to a single native executable.

## Screenshots

| Dota 2 Mod Updater | Fix Matchmaking |
| :---: | :---: |
| ![Dota 2 Mod Updater](assets/screenshots/updater-preview.png) | ![Fix Matchmaking](assets/screenshots/matchmaking-preview.png) |

## Features

- **Cross-platform Dota 2 auto-detection:** Locates Steam & `dota 2 beta` across Linux native (`~/.steam`, `~/.local/share/Steam`), **Snap** (`~/snap/steam`), **Flatpak**, `$XDG_DATA_HOME`, `libraryfolders.vdf` libraries, and Windows registry/drives.
- **VPK v1/v2 & multipart support:** Handles directory archives (`pak01_dir.vpk`), automatically resolves numbered data parts (`pak01_000.vpk`), and includes compatibility extraction for non-standard `Dota2SkinChanger` archives (spoofed per-entry CRCs and `"`-quoted decoy entries).
- **Native speed & streaming rebuild:** Zero-copy KeyValues item merging and `4 MiB` chunked SIMD CRC32 (`crc32fast`) VPK rebuilding so large mod packs (`~800 MB+`) process cleanly with minimal memory.
- **Safe backups & install:** Optionally creates a `.bak` backup before rebuilding and auto-installs the updated archive into `game/Dota2SkinChanger/pak01_dir.vpk`.
- **Matchmaking repair & restore:** Built into the main window (**Fix matchmaking**) and available as a dedicated compact **Fix Matchmaking** window (`--fix-matchmaking`) to sync `gameinfo_branchspecific.gi`, clean polluted `gameinfo.gi` entries, refresh `dota.signatures`, or restore clean vanilla Valve files.

> **Important:** Close Dota 2 before updating or repairing matchmaking files. The **Fix Matchmaking** tool edits local configuration and signature files; it does not guarantee online matchmaking acceptance or that modified files are permitted under Valve's current rules.

---

## Linux / Ubuntu Quick Start

### Option 1: Install from GitHub Releases (`.deb` or `.tar.gz`)

- **Debian / Ubuntu (`.deb`):** installs `dota2-mod-updater`, `dota2-fix-matchmaking`, icons, and app-menu shortcuts:

```bash
sudo apt install ./dota2-mod-updater_1.2.0_amd64.deb
```

- **Portable standalone binary (`.tar.gz`):**

```bash
tar -xzf dota2-mod-updater-v1.2.0-linux-x86_64.tar.gz
cd dota2-mod-updater-v1.2.0-linux-x86_64
./install.sh
```

### Option 2: Build from source & install Desktop shortcuts (Rust)

Requires `cargo` / `rustc` and GTK3 development headers (`libgtk-3-dev` on Ubuntu/Debian):

```bash
git clone https://github.com/arvindesuuuuuuuuuu/dota2-mod-updater.git
cd dota2-mod-updater
chmod +x install_linux.sh
./install_linux.sh
```

`install_linux.sh` builds the native Rust release binary (`target/release/dota2-mod-updater`), installs it to `~/.local/bin/dota2-mod-updater`, installs SVG icons, and creates trusted Desktop & Application Menu shortcuts for both:
- **Dota 2 Mod Updater** — portrait VPK updater (`380x610`)
- **Fix Matchmaking** — portrait matchmaking repair & vanilla restore (`360x435`, `--fix-matchmaking`)

To remove the installed binary, shortcuts, and icons:

```bash
./install_linux.sh --uninstall
```

### Build Linux release packages (`.deb` & `.tar.gz`)

```bash
./build_linux.sh
```

Runs `cargo test`, compiles `target/release/dota2-mod-updater`, and outputs `dist/dota2-mod-updater_<version>_<arch>.deb` and `dist/dota2-mod-updater-v<version>-linux-<arch>.tar.gz`.

---

## Windows Quick Start

### Packaged builds & Installer

- Windows installer: `Release\Dota 2 Mod Updater Setup.exe` (installs under `D:\Dota 2 Startup\Dota 2 Mod Updater` and creates Desktop & Start Menu shortcuts for both **Dota 2 Mod Updater** and **Fix Matchmaking**)
- Standalone Windows executable: `Release\Dota 2 Mod Updater.exe`
- Folder-based build: `dist\Dota 2 Mod Updater\Dota 2 Mod Updater.exe`

### Build native Rust binary & installer on Windows

Requires Rust (`cargo`/`rustc`). To also build the installer, install Inno Setup 6.

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
powershell -ExecutionPolicy Bypass -File .\build_installer.ps1
```

Or run directly with Cargo:

```powershell
cargo build --release
.\target\release\dota2-mod-updater.exe
.\target\release\dota2-mod-updater.exe --fix-matchmaking
```

---

## Using the App

### Updating a Mod VPK
1. Close Dota 2.
2. Confirm the auto-detected **Dota 2 Folder** (or click **Auto** / **Browse**).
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

Run the Rust unit test suite:

```bash
cargo test
```

Run the legacy Python test suite:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## Project Layout

```text
dota2-mod-updater/
├── Cargo.toml
├── Cargo.lock
├── assets/
│   ├── dota2-fix-matchmaking.ico
│   ├── dota2-fix-matchmaking.svg
│   ├── dota2-mod-updater.ico
│   ├── dota2-mod-updater.svg
│   └── screenshots/
│       ├── matchmaking-preview.png
│       └── updater-preview.png
├── build.ps1
├── build.rs
├── build_installer.ps1
├── build_linux.sh
├── install_linux.sh
├── installer.iss
├── pyproject.toml
├── run_dota2_mod_updater.py
├── rust/
│   ├── app.rc
│   └── src/
│   ├── keyvalues.rs
│   ├── main.rs
│   ├── matchmaking.rs
│   ├── paths.rs
│   ├── ui.rs
│   ├── updater.rs
│   └── vpk.rs
├── src/dota2_mod_updater/        # Legacy Python implementation
└── tests/                        # Python tests
```

---

## Troubleshooting

- **Dota 2 folder not detected on Linux:** Click **Auto** or **Browse** and select your `dota 2 beta` folder containing `game/dota/pak01_dir.vpk`. Snap, Flatpak, `$XDG_DATA_HOME`, and standard `~/.steam` / `~/.local/share/Steam` paths are checked automatically.
- **Obfuscated mod VPK (`CRC mismatch` / quoted decoy entries):** Supported automatically — the updater falls back to compatibility extraction (`verify_crc=False`, skipping `"` decoy entries) when encountering non-standard `Dota2SkinChanger` archives.
- **Invalid VPK signature:** Select `pak01_dir.vpk` (or a valid numbered data part beside it) instead of an unrelated file.
- **Dota 2 is running:** Close Dota 2 before running matchmaking repair or vanilla restore.
