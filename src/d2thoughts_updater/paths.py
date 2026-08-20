from __future__ import annotations

import os
import re
from pathlib import Path


ORIGINAL_VPK_REL = Path("game") / "dota" / "pak01_dir.vpk"


def _steam_roots() -> list[Path]:
    roots = [
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Steam",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Steam",
    ]
    roots.extend(Path(f"{drive}:/{name}") for drive in "CDEFGH" for name in ("Steam", "SteamLibrary"))
    roots.extend(Path(f"{drive}:/Games/{name}") for drive in "CDEFGH" for name in ("Steam", "SteamLibrary"))
    return roots


def _library_folders(steam_root: Path) -> list[Path]:
    """Return Steam library roots declared in libraryfolders.vdf."""
    result = [steam_root]
    config = steam_root / "steamapps" / "libraryfolders.vdf"
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result

    for value in re.findall(r'"path"\s+"([^"]+)"', text):
        candidate = Path(value.replace(r"\\", "\\"))
        if candidate not in result:
            result.append(candidate)
    return result


def is_dota_directory(path: str | Path) -> bool:
    return (Path(path) / ORIGINAL_VPK_REL).is_file()


def find_dota2_dir() -> Path | None:
    """Locate the Dota 2 beta directory in common and configured Steam libraries."""
    seen: set[Path] = set()
    for steam_root in _steam_roots():
        for library in _library_folders(steam_root):
            candidate = library / "steamapps" / "common" / "dota 2 beta"
            normalized = Path(os.path.normcase(os.path.abspath(candidate)))
            if normalized in seen:
                continue
            seen.add(normalized)
            if is_dota_directory(candidate):
                return candidate
    return None

