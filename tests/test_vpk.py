import tempfile
import unittest
from pathlib import Path

from d2thoughts_updater.vpk import VPKArchive, build_vpk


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


if __name__ == "__main__":
    unittest.main()
