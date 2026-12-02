from __future__ import annotations

import binascii
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .paths import (
    BRANCH_GAMEINFO_REL,
    GAMEINFO_REL,
    find_signatures_path,
    is_dota_directory,
)


DEFAULT_MOD_FOLDER = "Dota2SkinChanger"
KNOWN_MOD_FOLDERS = (
    "Dota2SkinChanger",
    "DotaModdingCommunityMods",
    "dota_mods",
    "dota_tempcontent",
)
OFFICIAL_SEARCH_TARGETS = frozenset(
    {
        "dota",
        "core",
        "dota_lv",
        "dota_addons",
        "dota_core",
        "dota_*LANGUAGE*",
        "dota_*LANGUAGE*_addons",
    }
)
RESERVED_MOD_NAMES = frozenset(
    {item.lower() for item in OFFICIAL_SEARCH_TARGETS} | {"bin", "platform"}
)
VALID_FOLDER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,63}$")

PATCH_MARKER = "Patched by Dota 2 Mod Updater"
FOREIGN_MARKERS = (
    PATCH_MARKER,
    "Patched by DotaModdingCommunity Patcher",
    "Dota 2 Mod Manager",
)
SIGNATURE_ENTRY_PREFIX = r"...\..\..\dota\gameinfo_branchspecific.gi"
BRANCH_SIG_RE = re.compile(
    r"gameinfo_branchspecific\.gi~SHA1:([0-9A-Fa-f]{40});CRC:([0-9A-Fa-f]{8})\s*$"
)
SEARCH_ENTRY_RE = re.compile(r"^(\s*)(Game|Mod)(\s+)([^\s/]+)(.*)$")

Log = Callable[[str], None]


class MatchmakingError(RuntimeError):
    """Raised when matchmaking files cannot be safely repaired or restored."""


@dataclass(frozen=True)
class FileHashes:
    sha1: str
    crc32: str


@dataclass(frozen=True)
class MatchmakingStatus:
    dota_directory: Path
    mod_folder: str
    mod_vpk_path: Path
    mod_vpk_exists: bool
    dota_running: bool
    branch_exists: bool
    gameinfo_exists: bool
    signatures_exists: bool
    branch_patched: bool
    active_mod_folders: tuple[str, ...]
    gameinfo_polluted: bool
    signatures_valid: bool
    search_paths_current: bool
    vanilla_verified: bool
    healthy_for_matchmaking: bool
    state_code: str
    summary: str


@dataclass(frozen=True)
class MatchmakingResult:
    action: str
    dota_directory: Path
    mod_folder: str
    branch_path: Path
    gameinfo_path: Path
    signatures_path: Path | None
    mod_directory: Path | None
    backups_updated: tuple[Path, ...]
    branch_hashes: FileHashes
    status: MatchmakingStatus


def _log(callback: Log | None, message: str) -> None:
    if callback:
        callback(message)


def validate_mod_folder(mod_folder: str) -> str:
    cleaned = mod_folder.strip()
    if not cleaned or not VALID_FOLDER_RE.match(cleaned) or ".." in cleaned:
        raise ValueError(
            f"Invalid mod folder name: {mod_folder!r}. Use letters, numbers, spaces, hyphens, or underscores."
        )
    if cleaned.lower() in RESERVED_MOD_NAMES:
        raise ValueError(f"Mod folder cannot overwrite official Dota 2 directory {cleaned!r}.")
    return cleaned


def compute_file_hashes(data: bytes) -> FileHashes:
    """Compute uppercase SHA-1 and little-endian CRC-32 hex matching dota.signatures."""
    sha1_hex = hashlib.sha1(data).hexdigest().upper()
    crc_int = binascii.crc32(data) & 0xFFFFFFFF
    crc_le_hex = struct.pack("<I", crc_int).hex().upper()
    return FileHashes(sha1=sha1_hex, crc32=crc_le_hex)


def format_signature_line(data: bytes) -> str:
    hashes = compute_file_hashes(data)
    return f"{SIGNATURE_ENTRY_PREFIX}~SHA1:{hashes.sha1};CRC:{hashes.crc32}"


def _read_latin1(path: Path) -> str:
    return path.read_bytes().decode("latin-1")


def _to_latin1(text: str) -> bytes:
    return text.encode("latin-1")


def _write_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_bytes(payload)
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            path.write_bytes(payload)
    finally:
        temporary.unlink(missing_ok=True)


def is_dota_running() -> bool:
    """Return True if a running Dota 2 client process is detected."""
    try:
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq dota2.exe", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=flags,
            )
            return "dota2.exe" in proc.stdout.lower()

        for name in ("dota2", "dota2.exe"):
            proc = subprocess.run(
                ["pgrep", "-x", name],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0 and bool(proc.stdout.strip()):
                return True
        return False
    except (OSError, subprocess.SubprocessError):
        return False


def close_dota_processes() -> bool:
    """Attempt to terminate running Dota 2 processes. Returns True if none remain."""
    try:
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                ["taskkill", "/F", "/T", "/IM", "dota2.exe"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                creationflags=flags,
            )
        else:
            for name in ("dota2", "dota2.exe"):
                subprocess.run(
                    ["pkill", "-x", name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=8,
                )
    except (OSError, subprocess.SubprocessError):
        pass
    return not is_dota_running()


def _strip_line_comment(line: str) -> str:
    in_quotes = False
    index = 0
    while index < len(line):
        ch = line[index]
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes and line[index : index + 2] == "//":
            return line[:index]
        index += 1
    return line


def _find_block(text: str, keyword: str, start_at: int = 0) -> tuple[int, int, int] | None:
    """Locate `keyword { ... }` outside comments, returning (kw_idx, open_brace, close_brace)."""
    pattern = re.compile(rf"(?<![A-Za-z0-9_])\"?{re.escape(keyword)}\"?(?![A-Za-z0-9_])")
    pos = start_at
    while pos < len(text):
        match = pattern.search(text, pos)
        if not match:
            return None
        kw_idx = match.start()
        line_start = text.rfind("\n", 0, kw_idx) + 1
        before_kw = text[line_start:kw_idx]
        if len(_strip_line_comment(before_kw)) < len(before_kw):
            pos = text.find("\n", kw_idx)
            if pos < 0:
                return None
            pos += 1
            continue

        # Scan forward to opening '{' while skipping comments
        scan = match.end()
        open_idx = -1
        while scan < len(text):
            if text[scan : scan + 2] == "//":
                nl = text.find("\n", scan)
                if nl < 0:
                    return None
                scan = nl + 1
                continue
            if text[scan] == "{":
                open_idx = scan
                break
            if not text[scan].isspace():
                break
            scan += 1

        if open_idx < 0:
            pos = match.end()
            continue

        depth = 0
        cursor = open_idx
        in_quotes = False
        while cursor < len(text):
            ch = text[cursor]
            if ch == '"':
                in_quotes = not in_quotes
            elif not in_quotes:
                if text[cursor : cursor + 2] == "//":
                    nl = text.find("\n", cursor)
                    if nl < 0:
                        break
                    cursor = nl + 1
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return kw_idx, open_idx, cursor
            cursor += 1
        return None
    return None


def extract_search_paths_block(text: str) -> str | None:
    fs_block = _find_block(text, "FileSystem")
    if not fs_block:
        return None
    _, fs_open, fs_close = fs_block
    sp_block = _find_block(text, "SearchPaths", fs_open + 1)
    if not sp_block or sp_block[2] > fs_close:
        return None
    return text[sp_block[0] : sp_block[2] + 1]


def list_custom_mod_folders(search_paths_block: str) -> tuple[str, ...]:
    folders: list[str] = []
    for raw_line in search_paths_block.splitlines():
        uncommented = _strip_line_comment(raw_line).rstrip()
        match = SEARCH_ENTRY_RE.match(uncommented)
        if not match:
            continue
        target = match.group(4).strip('"')
        if target not in OFFICIAL_SEARCH_TARGETS and target not in folders:
            folders.append(target)
    return tuple(folders)


def detect_mod_folder(dota_directory: str | Path) -> str:
    """Detect the active or installed mod folder name, defaulting to Dota2SkinChanger."""
    root = Path(dota_directory)
    branch_path = root / BRANCH_GAMEINFO_REL
    if branch_path.is_file():
        try:
            sp = extract_search_paths_block(_read_latin1(branch_path))
            if sp:
                custom = list_custom_mod_folders(sp)
                if custom:
                    return custom[0]
        except OSError:
            pass

    for candidate in KNOWN_MOD_FOLDERS:
        if (root / "game" / candidate / "pak01_dir.vpk").is_file():
            return candidate
    for candidate in KNOWN_MOD_FOLDERS:
        if (root / "game" / candidate).is_dir():
            return candidate
    return DEFAULT_MOD_FOLDER


def clean_gameinfo_gi(gameinfo_text: str) -> tuple[str, bool]:
    """Strip any foreign mod SearchPaths entries mistakenly written into gameinfo.gi."""
    fs_block = _find_block(gameinfo_text, "FileSystem")
    if not fs_block:
        raise MatchmakingError("gameinfo.gi does not contain a valid FileSystem block.")
    _, fs_open, fs_close = fs_block
    sp_block = _find_block(gameinfo_text, "SearchPaths", fs_open + 1)
    if not sp_block or sp_block[2] > fs_close:
        raise MatchmakingError("gameinfo.gi does not contain a valid SearchPaths block.")

    sp_start, _, sp_end = sp_block
    sp_slice = gameinfo_text[sp_start : sp_end + 1]
    kept_lines: list[str] = []
    changed = False

    for line in sp_slice.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
        body = line[: len(line) - len(ending)]
        uncommented = _strip_line_comment(body).rstrip()
        match = SEARCH_ENTRY_RE.match(uncommented)
        if match:
            target = match.group(4).strip('"')
            if target not in OFFICIAL_SEARCH_TARGETS:
                changed = True
                continue
        if any(marker in body for marker in FOREIGN_MARKERS) and "SearchPaths" in body:
            body = re.sub(r"\s*//.*$", "", body)
            changed = True
        kept_lines.append(body + ending)

    if not changed:
        return gameinfo_text, False

    rebuilt = gameinfo_text[:sp_start] + "".join(kept_lines) + gameinfo_text[sp_end + 1 :]
    return rebuilt, True


def vanilla_branch_hashes(signatures_text: str) -> FileHashes | None:
    """Return Valve's official SHA-1 and CRC-32 for gameinfo_branchspecific.gi before DIGEST."""
    lines = signatures_text.splitlines()
    digest_idx = next((i for i, line in enumerate(lines) if line.startswith("DIGEST:")), len(lines))
    for line in lines[:digest_idx]:
        match = BRANCH_SIG_RE.search(line)
        if match:
            return FileHashes(sha1=match.group(1).upper(), crc32=match.group(2).upper())
    return None


def strip_signature_overrides(signatures_text: str) -> str:
    """Return the current build's official dota.signatures content without post-DIGEST overrides."""
    eol = "\r\n" if "\r\n" in signatures_text else "\n"
    trailing_newline = signatures_text.endswith(("\r\n", "\n"))
    lines = signatures_text.splitlines()
    digest_idx = next((i for i, line in enumerate(lines) if line.startswith("DIGEST:")), None)

    if digest_idx is not None:
        kept = lines[: digest_idx + 1]
    else:
        # Fallback if DIGEST line is absent: retain first official branch entry, strip later duplicates
        seen_branch = False
        kept = []
        for line in lines:
            if line.startswith(f"{SIGNATURE_ENTRY_PREFIX}~"):
                if seen_branch:
                    continue
                seen_branch = True
            kept.append(line)
        while kept and not kept[-1].strip():
            kept.pop()

    result = eol.join(kept)
    if trailing_newline or digest_idx is not None:
        result += eol
    return result


def has_signature_override(signatures_text: str, expected_line: str | None = None) -> bool:
    lines = signatures_text.splitlines()
    digest_idx = next((i for i, line in enumerate(lines) if line.startswith("DIGEST:")), None)
    tail = lines[digest_idx + 1 :] if digest_idx is not None else lines[1:]
    for line in tail:
        stripped = line.strip()
        if not stripped.startswith(f"{SIGNATURE_ENTRY_PREFIX}~"):
            continue
        if expected_line is None or stripped == expected_line:
            return True
    return False


def strip_branch_search_paths(
    branch_text: str,
    target_hashes: FileHashes | None = None,
) -> tuple[str, bool]:
    """Remove all SearchPaths blocks from gameinfo_branchspecific.gi and verify vanilla hash if known."""
    if target_hashes is not None and compute_file_hashes(_to_latin1(branch_text)) == target_hashes:
        return branch_text, True

    eol = "\r\n" if "\r\n" in branch_text else "\n"
    working = branch_text

    for _ in range(8):
        fs_block = _find_block(working, "FileSystem")
        if not fs_block:
            raise MatchmakingError("gameinfo_branchspecific.gi does not contain a FileSystem block.")
        _, fs_open, fs_close = fs_block
        sp_block = _find_block(working, "SearchPaths", fs_open + 1)
        if not sp_block or sp_block[2] > fs_close:
            break

        sp_start, _, sp_end = sp_block
        trim_left = sp_start
        while trim_left > fs_open + 1 and working[trim_left - 1] in " \t\r\n":
            trim_left -= 1

        trim_right = sp_end + 1
        # Consume optional inline comment after closing brace on same line
        while trim_right < fs_close and working[trim_right] in " \t":
            trim_right += 1
        if working[trim_right : trim_right + 2] == "//":
            nl = working.find("\n", trim_right)
            trim_right = nl + 1 if nl >= 0 else fs_close
        while trim_right < fs_close and working[trim_right] in " \t\r\n":
            trim_right += 1

        joiner = f"{eol}\t" if working[trim_right:].startswith("}") else f"{eol}\t\t"
        working = working[:trim_left] + joiner + working[trim_right:]

    if target_hashes is None:
        return working, False

    if compute_file_hashes(_to_latin1(working)) == target_hashes:
        return working, True

    # Try exact whitespace/newline permutations around FileSystem's closing brace to match Valve's hash
    fs_block = _find_block(working, "FileSystem")
    if fs_block:
        _, _, fs_close = fs_block
        line_start = working.rfind("\n", 0, fs_close)
        if line_start >= 0:
            head = working[:line_start].rstrip("\r")
            tail = working[fs_close:]
            for candidate_eol in ("\r\n", "\n"):
                for indent in ("\t", "", "\t\t", "    "):
                    rebuilt = head + candidate_eol + indent + tail
                    for variant in (
                        rebuilt,
                        rebuilt.replace("\r\n", "\n").replace("\n", candidate_eol),
                    ):
                        for trailing in ("", candidate_eol):
                            attempt = variant.rstrip("\r\n") + trailing
                            if compute_file_hashes(_to_latin1(attempt)) == target_hashes:
                                return attempt, True

    return working, compute_file_hashes(_to_latin1(working)) == target_hashes


def _normalize_search_path_entries(search_paths_block: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for raw_line in search_paths_block.splitlines():
        clean = _strip_line_comment(raw_line).strip()
        if not clean or clean in ("SearchPaths", "{", "}"):
            continue
        parts = clean.split(None, 1)
        if len(parts) == 2:
            entries.append((parts[0], parts[1].strip()))
    return entries


def inject_mod_into_search_paths(search_paths_block: str, mod_folder: str) -> str:
    """Insert Game and Mod entries for mod_folder ahead of official dota entries."""
    mod_folder = validate_mod_folder(mod_folder)
    eol = "\r\n" if "\r\n" in search_paths_block else "\n"
    out_lines: list[str] = []
    added_game = False
    added_mod = False

    for raw_line in search_paths_block.splitlines():
        stripped = raw_line.strip()
        uncommented = _strip_line_comment(raw_line).rstrip()

        if stripped.startswith("SearchPaths"):
            out_lines.append(f"SearchPaths // {PATCH_MARKER}")
            continue

        match = SEARCH_ENTRY_RE.match(uncommented)
        if match:
            indent, key, spacing, target, _ = match.groups()
            target_clean = target.strip('"')
            if target_clean not in OFFICIAL_SEARCH_TARGETS:
                continue
            if key == "Game" and target_clean == "dota" and not added_game:
                out_lines.append(f"{indent}Game{spacing}{mod_folder}")
                added_game = True
            elif key == "Mod" and target_clean == "dota" and not added_mod:
                out_lines.append(f"{indent}Mod{spacing}{mod_folder}")
                added_mod = True

        out_lines.append(raw_line)

    if not added_game or not added_mod:
        raise MatchmakingError("Could not locate 'Game dota' and 'Mod dota' entries in gameinfo.gi.")
    return eol.join(out_lines)


def build_patched_branch(clean_branch_text: str, clean_gameinfo_text: str, mod_folder: str) -> str:
    """Splice an up-to-date SearchPaths block for mod_folder into gameinfo_branchspecific.gi."""
    mod_folder = validate_mod_folder(mod_folder)
    base_sp = extract_search_paths_block(clean_gameinfo_text)
    if not base_sp:
        raise MatchmakingError("SearchPaths block missing from gameinfo.gi.")
    patched_sp = inject_mod_into_search_paths(base_sp, mod_folder)

    fs_block = _find_block(clean_branch_text, "FileSystem")
    if not fs_block:
        raise MatchmakingError("FileSystem block missing from gameinfo_branchspecific.gi.")
    _, _, fs_close = fs_block

    eol = "\r\n" if "\r\n" in clean_branch_text else "\n"
    head = clean_branch_text[:fs_close].rstrip(" \t\r\n")
    indented_lines: list[str] = []
    for line in patched_sp.splitlines():
        stripped = line.strip()
        if not stripped:
            indented_lines.append("")
        elif stripped.startswith(("SearchPaths", "{", "}")):
            indented_lines.append(f"\t\t{stripped}")
        else:
            indented_lines.append(f"\t\t\t{stripped}")

    spliced = eol.join(indented_lines)
    return f"{head}{eol}{eol}{spliced}{eol}\t{clean_branch_text[fs_close:]}"


def _resolve_clean_branch(
    branch_path: Path,
    current_branch_text: str,
    want_hashes: FileHashes | None,
) -> tuple[str, bool]:
    """Recover clean vanilla gameinfo_branchspecific.gi, ignoring stale backups from older Dota builds."""
    candidate_backups = (
        branch_path.with_name(branch_path.name + ".orig"),
        branch_path.with_suffix(".gi_backup"),
        branch_path.with_name(branch_path.name + ".bak"),
    )
    for backup in candidate_backups:
        if not backup.is_file():
            continue
        try:
            backup_text = _read_latin1(backup)
        except OSError:
            continue
        cleaned_backup, verified = strip_branch_search_paths(backup_text, want_hashes)
        if want_hashes is not None and verified:
            return cleaned_backup, True
        if want_hashes is None and extract_search_paths_block(cleaned_backup) is None:
            return cleaned_backup, False

    return strip_branch_search_paths(current_branch_text, want_hashes)


def inspect_matchmaking_state(
    dota_directory: str | Path,
    mod_folder: str | None = None,
) -> MatchmakingStatus:
    """Inspect Dota 2 configuration and signature files to diagnose matchmaking readiness."""
    root = Path(dota_directory)
    resolved_folder = validate_mod_folder(mod_folder) if mod_folder else detect_mod_folder(root)
    mod_vpk_path = root / "game" / resolved_folder / "pak01_dir.vpk"
    running = is_dota_running()

    branch_path = root / BRANCH_GAMEINFO_REL
    gameinfo_path = root / GAMEINFO_REL
    sig_path = find_signatures_path(root)

    branch_exists = branch_path.is_file()
    gameinfo_exists = gameinfo_path.is_file()
    signatures_exists = sig_path.is_file()

    if not is_dota_directory(root) or not branch_exists or not gameinfo_exists:
        return MatchmakingStatus(
            dota_directory=root,
            mod_folder=resolved_folder,
            mod_vpk_path=mod_vpk_path,
            mod_vpk_exists=mod_vpk_path.is_file(),
            dota_running=running,
            branch_exists=branch_exists,
            gameinfo_exists=gameinfo_exists,
            signatures_exists=signatures_exists,
            branch_patched=False,
            active_mod_folders=(),
            gameinfo_polluted=False,
            signatures_valid=False,
            search_paths_current=False,
            vanilla_verified=False,
            healthy_for_matchmaking=False,
            state_code="missing_files",
            summary="Select a valid Dota 2 directory containing gameinfo.gi and gameinfo_branchspecific.gi.",
        )

    branch_bytes = branch_path.read_bytes()
    branch_text = branch_bytes.decode("latin-1")
    gameinfo_text = _read_latin1(gameinfo_path)
    clean_gi, gi_polluted = clean_gameinfo_gi(gameinfo_text)

    sig_text = _read_latin1(sig_path) if signatures_exists else ""
    want_vanilla = vanilla_branch_hashes(sig_text) if signatures_exists else None

    branch_sp = extract_search_paths_block(branch_text)
    branch_patched = branch_sp is not None
    active_folders = list_custom_mod_folders(branch_sp) if branch_sp else ()

    search_paths_current = False
    if branch_sp:
        try:
            gi_sp = extract_search_paths_block(clean_gi)
            if gi_sp:
                expected_sp = inject_mod_into_search_paths(gi_sp, resolved_folder)
                search_paths_current = (
                    _normalize_search_path_entries(branch_sp)
                    == _normalize_search_path_entries(expected_sp)
                )
        except Exception:
            search_paths_current = False

    if signatures_exists:
        if branch_patched:
            expected_sig = format_signature_line(branch_bytes)
            signatures_valid = has_signature_override(sig_text, expected_sig)
            _, vanilla_verified = _resolve_clean_branch(branch_path, branch_text, want_vanilla)
        else:
            has_stale_override = has_signature_override(sig_text)
            vanilla_verified = (
                want_vanilla is None or compute_file_hashes(branch_bytes) == want_vanilla
            )
            signatures_valid = vanilla_verified and not has_stale_override
    else:
        signatures_valid = True
        vanilla_verified = True

    if gi_polluted:
        healthy = False
        code = "broken_gameinfo_polluted"
        summary = "gameinfo.gi contains direct mod edits that block matchmaking. Run Fix Matchmaking to repair."
    elif branch_patched:
        if not signatures_valid:
            healthy = False
            code = "broken_unsigned"
            summary = "Mod SearchPaths are active, but dota.signatures does not match this Dota 2 patch."
        elif not search_paths_current:
            healthy = False
            code = "broken_stale_paths"
            summary = f"Mounted SearchPaths ({', '.join(active_folders) or 'none'}) are out of sync with gameinfo.gi."
        else:
            healthy = True
            code = "ready_modded"
            folder_note = f"Mod mounted: {resolved_folder}"
            vpk_note = "pak01_dir.vpk ready" if mod_vpk_path.is_file() else "awaiting pak01_dir.vpk"
            summary = f"Matchmaking ready · {folder_note} ({vpk_note})."
    else:
        if not signatures_valid or not vanilla_verified:
            healthy = False
            code = "broken_corrupt_branch"
            summary = "Configuration hash mismatch detected after update. Run Fix Matchmaking or Restore Vanilla."
        else:
            healthy = True
            code = "ready_vanilla"
            summary = "Vanilla configuration active (unmodded). Run Fix Matchmaking to mount custom skins safely."

    return MatchmakingStatus(
        dota_directory=root,
        mod_folder=resolved_folder,
        mod_vpk_path=mod_vpk_path,
        mod_vpk_exists=mod_vpk_path.is_file(),
        dota_running=running,
        branch_exists=branch_exists,
        gameinfo_exists=gameinfo_exists,
        signatures_exists=signatures_exists,
        branch_patched=branch_patched,
        active_mod_folders=active_folders,
        gameinfo_polluted=gi_polluted,
        signatures_valid=signatures_valid,
        search_paths_current=search_paths_current,
        vanilla_verified=vanilla_verified,
        healthy_for_matchmaking=healthy,
        state_code=code,
        summary=summary,
    )


def fix_matchmaking(
    dota_directory: str | Path,
    *,
    mod_folder: str = DEFAULT_MOD_FOLDER,
    create_backup: bool = True,
    force_close_dota: bool = False,
    log: Log | None = None,
) -> MatchmakingResult:
    """Repair SearchPaths and re-sign dota.signatures against the installed Dota 2 build."""
    root = Path(dota_directory)
    mod_folder = validate_mod_folder(mod_folder)

    if not is_dota_directory(root):
        raise FileNotFoundError(f"Valid Dota 2 installation not found at: {root}")

    branch_path = root / BRANCH_GAMEINFO_REL
    gameinfo_path = root / GAMEINFO_REL
    sig_path = find_signatures_path(root)

    if not gameinfo_path.is_file():
        raise FileNotFoundError(f"Missing required file: {gameinfo_path}")
    if not branch_path.is_file():
        raise FileNotFoundError(f"Missing required file: {branch_path}")

    _log(log, "[1/4] Checking Dota 2 process and installation state...")
    if is_dota_running():
        if force_close_dota:
            _log(log, "  Closing running Dota 2 client...")
            if not close_dota_processes():
                raise MatchmakingError("Could not close dota2.exe. Close Dota 2 manually and retry.")
        else:
            raise MatchmakingError("Dota 2 is currently running. Close Dota 2 before repairing matchmaking.")

    _log(log, "[2/4] Cleaning configuration templates and refreshing build-verified backups...")
    raw_gameinfo = _read_latin1(gameinfo_path)
    clean_gi, gi_was_polluted = clean_gameinfo_gi(raw_gameinfo)
    if gi_was_polluted:
        _write_atomic(gameinfo_path, _to_latin1(clean_gi))
        _log(log, "  Cleaned direct mod entries from game/dota/gameinfo.gi")

    signatures_present = sig_path.is_file()
    clean_sig_text = ""
    want_vanilla: FileHashes | None = None
    if signatures_present:
        raw_sig = _read_latin1(sig_path)
        clean_sig_text = strip_signature_overrides(raw_sig)
        want_vanilla = vanilla_branch_hashes(clean_sig_text)

    raw_branch = _read_latin1(branch_path)
    clean_branch, verified_vanilla = _resolve_clean_branch(branch_path, raw_branch, want_vanilla)
    if want_vanilla is not None and verified_vanilla:
        _log(log, f"  Verified vanilla branch baseline (SHA1: {want_vanilla.sha1[:12]}...)")
    else:
        _log(log, "  Reconstructed clean gameinfo_branchspecific.gi baseline")

    backups_updated: list[Path] = []
    if create_backup:
        branch_orig = branch_path.with_name(branch_path.name + ".orig")
        _write_atomic(branch_orig, _to_latin1(clean_branch))
        backups_updated.append(branch_orig)

        if signatures_present:
            sig_orig = sig_path.with_name(sig_path.name + ".orig")
            _write_atomic(sig_orig, _to_latin1(clean_sig_text))
            backups_updated.append(sig_orig)

        _log(log, f"  Saved current-build backups ({len(backups_updated)} files)")

    # Remove stale legacy backup files created by older tools that break future restores
    for stale_legacy in (
        branch_path.with_suffix(".gi_backup"),
        sig_path.with_suffix(".signatures_backup") if signatures_present else None,
    ):
        if stale_legacy and stale_legacy.is_file():
            stale_legacy.unlink(missing_ok=True)
            _log(log, f"  Removed legacy stale backup: {stale_legacy.name}")

    _log(log, f"[3/4] Mounting '{mod_folder}' SearchPaths in gameinfo_branchspecific.gi...")
    patched_branch_text = build_patched_branch(clean_branch, clean_gi, mod_folder)
    patched_branch_bytes = _to_latin1(patched_branch_text)
    _write_atomic(branch_path, patched_branch_bytes)

    mod_dir = root / "game" / mod_folder
    mod_dir.mkdir(parents=True, exist_ok=True)
    _log(log, f"  Ensured mod directory: {mod_dir}")

    branch_hashes = compute_file_hashes(patched_branch_bytes)
    _log(log, "[4/4] Updating dota.signatures integrity digest...")
    if signatures_present:
        sig_eol = "\r\n" if "\r\n" in clean_sig_text else "\n"
        sig_line = format_signature_line(patched_branch_bytes)
        signed_text = clean_sig_text.rstrip("\r\n") + sig_eol + sig_line + sig_eol
        _write_atomic(sig_path, _to_latin1(signed_text))
        _log(log, f"  Signed SHA1:{branch_hashes.sha1} | CRC:{branch_hashes.crc32}")
    else:
        _log(log, "  No dota.signatures required on this platform build")

    status = inspect_matchmaking_state(root, mod_folder)
    _log(log, "DONE! Matchmaking repaired and mod search paths signed.")
    return MatchmakingResult(
        action="fix",
        dota_directory=root,
        mod_folder=mod_folder,
        branch_path=branch_path,
        gameinfo_path=gameinfo_path,
        signatures_path=sig_path if signatures_present else None,
        mod_directory=mod_dir,
        backups_updated=tuple(backups_updated),
        branch_hashes=branch_hashes,
        status=status,
    )


def restore_vanilla_matchmaking(
    dota_directory: str | Path,
    *,
    mod_folder: str | None = None,
    force_close_dota: bool = False,
    log: Log | None = None,
) -> MatchmakingResult:
    """Strip mod SearchPaths and signature overrides, restoring clean Valve matchmaking files."""
    root = Path(dota_directory)
    resolved_folder = validate_mod_folder(mod_folder) if mod_folder else detect_mod_folder(root)

    if not is_dota_directory(root):
        raise FileNotFoundError(f"Valid Dota 2 installation not found at: {root}")

    branch_path = root / BRANCH_GAMEINFO_REL
    gameinfo_path = root / GAMEINFO_REL
    sig_path = find_signatures_path(root)

    if not gameinfo_path.is_file():
        raise FileNotFoundError(f"Missing required file: {gameinfo_path}")
    if not branch_path.is_file():
        raise FileNotFoundError(f"Missing required file: {branch_path}")

    _log(log, "[1/3] Checking Dota 2 process state...")
    if is_dota_running():
        if force_close_dota:
            _log(log, "  Closing running Dota 2 client...")
            if not close_dota_processes():
                raise MatchmakingError("Could not close dota2.exe. Close Dota 2 manually and retry.")
        else:
            raise MatchmakingError("Dota 2 is currently running. Close Dota 2 before restoring vanilla files.")

    _log(log, "[2/3] Restoring official dota.signatures list...")
    signatures_present = sig_path.is_file()
    want_vanilla: FileHashes | None = None
    if signatures_present:
        clean_sig = strip_signature_overrides(_read_latin1(sig_path))
        want_vanilla = vanilla_branch_hashes(clean_sig)
        _write_atomic(sig_path, _to_latin1(clean_sig))
        _log(log, "  Removed custom post-DIGEST signature entries")
    else:
        _log(log, "  No dota.signatures file present on this platform")

    _log(log, "[3/3] Restoring vanilla gameinfo_branchspecific.gi and gameinfo.gi...")
    clean_gi, gi_was_polluted = clean_gameinfo_gi(_read_latin1(gameinfo_path))
    if gi_was_polluted:
        _write_atomic(gameinfo_path, _to_latin1(clean_gi))
        _log(log, "  Removed foreign mod lines from gameinfo.gi")

    raw_branch = _read_latin1(branch_path)
    clean_branch, verified = _resolve_clean_branch(branch_path, raw_branch, want_vanilla)
    clean_branch_bytes = _to_latin1(clean_branch)
    _write_atomic(branch_path, clean_branch_bytes)

    branch_hashes = compute_file_hashes(clean_branch_bytes)
    if want_vanilla is not None and verified:
        _log(log, f"  Verified exact Valve SHA1:{branch_hashes.sha1} | CRC:{branch_hashes.crc32}")
    else:
        _log(log, f"  Restored unpatched gameinfo_branchspecific.gi (SHA1:{branch_hashes.sha1[:12]}...)")

    for stale_legacy in (
        branch_path.with_suffix(".gi_backup"),
        sig_path.with_suffix(".signatures_backup") if signatures_present else None,
    ):
        if stale_legacy and stale_legacy.is_file():
            stale_legacy.unlink(missing_ok=True)

    status = inspect_matchmaking_state(root, resolved_folder)
    _log(log, "DONE! Vanilla matchmaking configuration restored.")
    return MatchmakingResult(
        action="restore",
        dota_directory=root,
        mod_folder=resolved_folder,
        branch_path=branch_path,
        gameinfo_path=gameinfo_path,
        signatures_path=sig_path if signatures_present else None,
        mod_directory=None,
        backups_updated=(),
        branch_hashes=branch_hashes,
        status=status,
    )
