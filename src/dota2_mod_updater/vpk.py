from __future__ import annotations

import binascii
import io
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Iterable


VPK_SIGNATURE = 0x55AA1234
EMBEDDED_ARCHIVE = 0x7FFF


class VPKError(ValueError):
    pass


_VPK_DATA_PART_RE = re.compile(r"^(?P<prefix>.+)_\d{3}\.vpk$", re.IGNORECASE)


def resolve_vpk_directory_path(path: str | Path) -> Path:
    """Resolve a numbered VPK data part to its matching directory archive."""
    candidate = Path(path)
    match = _VPK_DATA_PART_RE.fullmatch(candidate.name)
    if match is None:
        return candidate

    directory_archive = candidate.with_name(f"{match.group('prefix')}_dir.vpk")
    if directory_archive.is_file():
        return directory_archive
    if candidate.is_file():
        raise VPKError(
            f"{candidate.name} is a VPK data part, not an archive index. "
            f"Its matching directory archive was not found: {directory_archive.name}"
        )
    return candidate


@dataclass(frozen=True)
class VPKEntry:
    path: str
    crc32: int
    preload: bytes
    archive_index: int
    offset: int
    length: int


def normalize_member(path: str) -> str:
    value = str(PurePosixPath(path.replace("\\", "/"))).lstrip("/")
    if not value or value == "." or value.startswith("../") or "/../" in value:
        raise VPKError(f"Unsafe VPK member path: {path!r}")
    return value


def _read_cstring(stream: BinaryIO) -> str:
    value = bytearray()
    while True:
        char = stream.read(1)
        if not char:
            raise VPKError("Unexpected end of VPK directory tree")
        if char == b"\0":
            return value.decode("utf-8", errors="replace")
        value.extend(char)


class VPKArchive:
    """Read Valve VPK v1/v2 archives, including multipart archives."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.version = 0
        self.entries: dict[str, VPKEntry] = {}
        self._data_offset = 0
        self._parse()

    def _parse(self) -> None:
        with self.path.open("rb") as stream:
            raw = stream.read(12)
            if len(raw) != 12:
                raise VPKError("File is too short to be a VPK")
            signature, self.version, tree_size = struct.unpack("<III", raw)
            if signature != VPK_SIGNATURE:
                raise VPKError("Invalid VPK signature")
            if self.version == 1:
                header_size = 12
            elif self.version == 2:
                extra = stream.read(16)
                if len(extra) != 16:
                    raise VPKError("Incomplete VPK v2 header")
                header_size = 28
            else:
                raise VPKError(f"Unsupported VPK version: {self.version}")

            tree_end = header_size + tree_size
            self._data_offset = tree_end
            while stream.tell() < tree_end:
                extension = _read_cstring(stream)
                if not extension:
                    break
                while True:
                    directory = _read_cstring(stream)
                    if not directory:
                        break
                    while True:
                        stem = _read_cstring(stream)
                        if not stem:
                            break
                        metadata = stream.read(18)
                        if len(metadata) != 18:
                            raise VPKError("Incomplete VPK entry")
                        crc, preload_len, archive, offset, length, terminator = struct.unpack(
                            "<IHHIIH", metadata
                        )
                        if terminator != 0xFFFF:
                            raise VPKError("Invalid VPK entry terminator")
                        preload = stream.read(preload_len)
                        dirname = "" if directory == " " else directory
                        suffix = "" if extension == " " else f".{extension}"
                        member = normalize_member(f"{dirname}/{stem}{suffix}" if dirname else f"{stem}{suffix}")
                        self.entries[member] = VPKEntry(member, crc, preload, archive, offset, length)

            if stream.tell() > tree_end:
                raise VPKError("VPK directory tree exceeds its declared size")

    @property
    def file_list(self) -> list[str]:
        return sorted(self.entries)

    def _part_path(self, archive_index: int) -> Path:
        name = self.path.name
        if name.lower().endswith("_dir.vpk"):
            prefix = name[:-8]
        else:
            prefix = self.path.stem
        return self.path.with_name(f"{prefix}_{archive_index:03d}.vpk")

    def read(self, member: str) -> bytes:
        key = normalize_member(member)
        try:
            entry = self.entries[key]
        except KeyError as exc:
            raise KeyError(f"VPK member not found: {key}") from exc

        if entry.archive_index == EMBEDDED_ARCHIVE:
            source = self.path
            position = self._data_offset + entry.offset
        else:
            source = self._part_path(entry.archive_index)
            position = entry.offset
        with source.open("rb") as stream:
            stream.seek(position)
            payload = stream.read(entry.length)
        if len(payload) != entry.length:
            raise VPKError(f"Incomplete data for {key}")
        data = entry.preload + payload
        if binascii.crc32(data) & 0xFFFFFFFF != entry.crc32:
            raise VPKError(f"CRC mismatch for {key}")
        return data

    def extract_all(self, destination: str | Path) -> int:
        root = Path(destination)
        root.mkdir(parents=True, exist_ok=True)
        count = 0
        for member in self.file_list:
            target = root.joinpath(*PurePosixPath(member).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(self.read(member))
            count += 1
        return count


def _tree_name(path: str) -> tuple[str, str, str]:
    pure = PurePosixPath(normalize_member(path))
    directory = str(pure.parent) if str(pure.parent) != "." else " "
    extension = pure.suffix[1:] if pure.suffix else " "
    stem = pure.name[: -len(pure.suffix)] if pure.suffix else pure.name
    return extension, directory, stem


def build_vpk(files: Iterable[tuple[str, bytes]], output_path: str | Path) -> None:
    """Create a deterministic single-file VPK v1 archive with embedded data."""
    members: dict[str, bytes] = {}
    for name, data in files:
        members[normalize_member(name)] = bytes(data)

    grouped: dict[str, dict[str, list[tuple[str, str]]]] = {}
    for path in sorted(members, key=str.casefold):
        extension, directory, stem = _tree_name(path)
        grouped.setdefault(extension, {}).setdefault(directory, []).append((stem, path))

    tree = io.BytesIO()
    data_section = io.BytesIO()
    for extension in sorted(grouped, key=str.casefold):
        tree.write(extension.encode("utf-8") + b"\0")
        for directory in sorted(grouped[extension], key=str.casefold):
            tree.write(directory.encode("utf-8") + b"\0")
            for stem, path in sorted(grouped[extension][directory], key=lambda item: item[0].casefold()):
                payload = members[path]
                offset = data_section.tell()
                tree.write(stem.encode("utf-8") + b"\0")
                tree.write(
                    struct.pack(
                        "<IHHIIH",
                        binascii.crc32(payload) & 0xFFFFFFFF,
                        0,
                        EMBEDDED_ARCHIVE,
                        offset,
                        len(payload),
                        0xFFFF,
                    )
                )
                data_section.write(payload)
            tree.write(b"\0")
        tree.write(b"\0")
    tree.write(b"\0")

    tree_data = tree.getvalue()
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        with temporary.open("wb") as stream:
            stream.write(struct.pack("<III", VPK_SIGNATURE, 1, len(tree_data)))
            stream.write(tree_data)
            stream.write(data_section.getvalue())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def build_vpk_from_directory(source: str | Path, output_path: str | Path) -> int:
    root = Path(source)
    files = []
    for path in sorted(root.rglob("*")):
        if path.is_file():
            files.append((path.relative_to(root).as_posix(), path.read_bytes()))
    build_vpk(files, output_path)
    return len(files)

