import tempfile
import unittest
from pathlib import Path

from dota2_mod_updater.vpk import (
    VPKArchive,
    VPKError,
    build_vpk,
    resolve_vpk_directory_path,
)


class VPKTests(unittest.TestCase):
    def test_vpk_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            output = Path(name) / "sample.vpk"
            expected = {
                "scripts/items/items_game.txt": b'"items_game"\n{\n}\n',
                "resource/readme.txt": b"hello",
                "root_file": bytes(range(32)),
            }
            build_vpk(expected.items(), output)

            archive = VPKArchive(output)
            self.assertEqual(archive.version, 1)
            self.assertEqual(archive.file_list, sorted(expected))
            for member, payload in expected.items():
                self.assertEqual(archive.read(member), payload)

    def test_extract_all(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            archive_path = root / "sample.vpk"
            build_vpk([("a/b.txt", b"content")], archive_path)
            destination = root / "out"

            self.assertEqual(VPKArchive(archive_path).extract_all(destination), 1)
            self.assertEqual((destination / "a" / "b.txt").read_bytes(), b"content")

    def test_numbered_vpk_data_part_resolves_to_directory_archive(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            data_part = root / "pak01_000.vpk"
            directory_archive = root / "pak01_dir.vpk"
            data_part.write_bytes(b"external archive data")
            build_vpk([("entry.txt", b"archive index")], directory_archive)

            self.assertEqual(resolve_vpk_directory_path(data_part), directory_archive)

    def test_numbered_vpk_data_part_without_directory_archive_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            data_part = Path(name) / "pak01_000.vpk"
            data_part.write_bytes(b"external archive data")

            with self.assertRaisesRegex(VPKError, "matching directory archive was not found"):
                resolve_vpk_directory_path(data_part)


if __name__ == "__main__":
    unittest.main()
