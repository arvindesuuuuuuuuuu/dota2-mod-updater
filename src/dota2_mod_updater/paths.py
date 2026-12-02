from __future__ import annotations

import os
import re
import sys
from pathlib import Path


ORIGINAL_VPK_REL = Path("game") / "dota" / "pak01_dir.vpk"
GAMEINFO_REL = Path("game") / "dota" / "gameinfo.gi"
BRANCH_GAMEINFO_REL = Path("game") / "dota" / "gameinfo_branchspecific.gi"
WIN64_SIGNATURES_REL = Path("game") / "bin" / "win64" / "dota.signatures"
LINUX_SIGNATURES_REL = Path("game") / "bin" / "linuxsteamrt64" / "dota.signatures"


def _registry_steam_roots() -> list[Path]:
    if sys.platform != "win32":
        return []
    roots: list[Path] = []
    try:
        import winreg  # type: ignore[import-not-found]

        queries = (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        )
        for hive, subkey, value_name in queries:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    raw_path, _ = winreg.QueryValueEx(key, value_name)
                    if isinstance(raw_path, str) and raw_path.strip():
                        roots.append(Path(raw_path.strip()))
            except OSError:
                continue
    except Exception:
        pass
    return roots


def _steam_roots() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
        roots.extend(_registry_steam_roots())
        roots.extend(
            [
                Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Steam",
                Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Steam",
            ]
        )
        roots.extend(Path(f"{drive}:/{name}") for drive in "CDEFGH" for name in ("Steam", "SteamLibrary"))
        roots.extend(Path(f"{drive}:/Games/{name}") for drive in "CDEFGH" for name in ("Steam", "SteamLibrary"))
        return roots

    home = Path.home()
    xdg_data_home = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg_data_home:
        roots.append(Path(xdg_data_home) / "Steam")

    roots.extend(
        [
            home / ".steam" / "steam",
            home / ".steam" / "debian-installation",
            home / ".steam" / "root",
            home / ".local" / "share" / "Steam",
            home / "snap" / "steam" / "common" / ".local" / "share" / "Steam",
            home / "snap" / "steam" / "common" / ".steam" / "steam",
            home / "snap" / "steam" / "common" / ".steam" / "debian-installation",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".steam" / "steam",
        ]
    )
    return roots


def _library_folders(steam_root: Path) -> list[Path]:
    """Return Steam library roots declared in libraryfolders.vdf."""
    result = [steam_root]
    configs = (
        steam_root / "steamapps" / "libraryfolders.vdf",
        steam_root / "config" / "libraryfolders.vdf",
    )
    for config in configs:
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        for value in re.findall(r'"path"\s+"([^"]+)"', text):
            candidate = Path(value.replace(r"\\", "\\"))
            if candidate not in result:
                result.append(candidate)
    return result


def is_dota_directory(path: str | Path) -> bool:
    if not path or not str(path).strip():
        return False
    return (Path(path) / ORIGINAL_VPK_REL).is_file()


def find_signatures_path(dota_directory: str | Path) -> Path:
    """Return the platform-appropriate dota.signatures path for a Dota 2 install."""
    root = Path(dota_directory)
    win64 = root / WIN64_SIGNATURES_REL
    linux64 = root / LINUX_SIGNATURES_REL
    if sys.platform.startswith("linux"):
        if linux64.is_file():
            return linux64
        if win64.is_file():
            return win64
        if (root / "game" / "bin" / "linuxsteamrt64").is_dir():
            return linux64
        return win64

    if win64.is_file():
        return win64
    if linux64.is_file():
        return linux64
    return win64


def find_dota2_dir() -> Path | None:
    """Locate the Dota 2 beta directory in common and configured Steam libraries."""
    seen: set[Path] = set()
    for steam_root in _steam_roots():
        for library in _library_folders(steam_root):
            candidate = library / "steamapps" / "common" / "dota 2 beta"
            normalized = Path(os.path.normcase(os.path.realpath(candidate)))
            if normalized in seen:
                continue
            seen.add(normalized)
            if is_dota_directory(candidate):
                return candidate
    return None
