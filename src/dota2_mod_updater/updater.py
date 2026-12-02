from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .keyvalues import MergeStats, merge_items_game
from .paths import ORIGINAL_VPK_REL, is_dota_directory
from .vpk import VPKArchive, VPKError, build_vpk_from_directory, resolve_vpk_directory_path


ITEMS_GAME = "scripts/items/items_game.txt"
LOCALIZATION_DIR = Path("resource") / "localization"
MOD_INSTALL_REL = Path("game") / "Dota2SkinChanger" / "pak01_dir.vpk"
Log = Callable[[str], None]


@dataclass(frozen=True)
class UpdateResult:
    output_path: Path
    backup_path: Path | None
    install_path: Path | None
    files_written: int
    merge: MergeStats


def _log(callback: Log | None, message: str) -> None:
    if callback:
        callback(message)


def update_mod_vpk(
    dota_directory: str | Path,
    mod_vpk: str | Path,
    *,
    create_backup: bool = True,
    install_mod: bool = False,
    log: Log | None = None,
) -> UpdateResult:
    """Update a mod VPK and optionally install it into the Dota 2 game folder."""
    dota_directory = Path(dota_directory)
    selected_vpk = Path(mod_vpk)
    mod_vpk = resolve_vpk_directory_path(selected_vpk)
    original_vpk = dota_directory / ORIGINAL_VPK_REL

    if not is_dota_directory(dota_directory):
        raise FileNotFoundError(f"Original VPK not found: {original_vpk}")
    if not mod_vpk.is_file():
        raise FileNotFoundError(f"Modded VPK not found: {mod_vpk}")
    if selected_vpk != mod_vpk:
        _log(log, f"Selected a numbered VPK data part; using its archive index: {mod_vpk}")
    if original_vpk.resolve() == mod_vpk.resolve():
        raise ValueError("Select a modded VPK, not Dota 2's original pak01_dir.vpk")

    with tempfile.TemporaryDirectory(prefix="dota2_mod_updater_") as temp_name:
        temp = Path(temp_name)
        extracted = temp / "mod"

        _log(log, "[1/5] Extracting modded VPK...")
        mod_archive = VPKArchive(mod_vpk)
        has_decoys = any('"' in member for member in mod_archive.entries)
        try:
            count = mod_archive.extract_all(extracted, skip_decoy_entries=has_decoys)
        except VPKError as exc:
            if "CRC mismatch" not in str(exc) and '"' not in str(exc):
                raise
            shutil.rmtree(extracted, ignore_errors=True)
            _log(log, "  Obfuscated VPK checksums/decoy entries detected; retrying compatibility extraction...")
            count = mod_archive.extract_all(
                extracted,
                verify_crc=False,
                skip_decoy_entries=True,
            )
        _log(log, f"  Extracted {count} files")
        mod_items_path = extracted.joinpath(*ITEMS_GAME.split("/"))
        if not mod_items_path.is_file():
            raise FileNotFoundError(f"{ITEMS_GAME} was not found in the modded VPK")

        _log(log, "[2/5] Reading modded items_game.txt...")
        mod_text = mod_items_path.read_text(encoding="utf-8", errors="replace")

        _log(log, "[3/5] Extracting original items_game.txt from Dota 2...")
        official_archive = VPKArchive(original_vpk)
        official_text = official_archive.read(ITEMS_GAME).decode("utf-8", errors="replace")

        _log(log, "[4/5] Merging item customizations...")
        merged_text, stats = merge_items_game(official_text, mod_text)
        _log(
            log,
            f"  Common: {stats.common} | Patched: {stats.patched} | "
            f"Unchanged: {stats.unchanged} | Added: {stats.added}",
        )
        mod_items_path.write_text(merged_text, encoding="utf-8", newline="")

        localization = extracted / LOCALIZATION_DIR
        if localization.is_dir():
            shutil.rmtree(localization)
            _log(log, "  Removed resource/localization")

        backup_path: Path | None = None
        if create_backup:
            backup_path = mod_vpk.with_suffix(mod_vpk.suffix + ".bak")
            shutil.copy2(mod_vpk, backup_path)
            _log(log, f"  Backup: {backup_path.name}")

        _log(log, "[5/5] Rebuilding VPK in place...")
        files_written = build_vpk_from_directory(extracted, mod_vpk)
        _log(log, f"  Wrote {files_written} files")

    install_path: Path | None = None
    if install_mod:
        install_path = dota_directory / MOD_INSTALL_REL
        install_path.parent.mkdir(parents=True, exist_ok=True)
        if install_path.resolve() != mod_vpk.resolve():
            shutil.copy2(mod_vpk, install_path)
        _log(log, f"  Installed mod: {install_path}")

    _log(log, "DONE! VPK updated and installed." if install_path else "DONE! VPK updated in place.")
    return UpdateResult(mod_vpk, backup_path, install_path, files_written, stats)
