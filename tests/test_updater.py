import tempfile
import unittest
from pathlib import Path

from dota2_mod_updater.updater import ITEMS_GAME, update_mod_vpk
from dota2_mod_updater.vpk import VPKArchive, build_vpk

from test_keyvalues import MODDED, OFFICIAL


class UpdaterTests(unittest.TestCase):
    def test_numbered_vpk_selection_updates_matching_directory_archive(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            dota = root / "dota 2 beta"
            original = dota / "game" / "dota" / "pak01_dir.vpk"
            original.parent.mkdir(parents=True)
            build_vpk([(ITEMS_GAME, OFFICIAL.encode())], original)

            data_part = root / "pak01_000.vpk"
            data_part.write_bytes(b"leave the original data segment untouched")
            directory_archive = root / "pak01_dir.vpk"
            build_vpk([(ITEMS_GAME, MODDED.encode())], directory_archive)
            original_archive = directory_archive.read_bytes()

            result = update_mod_vpk(dota, data_part)

            self.assertEqual(result.output_path, directory_archive)
            self.assertEqual(result.backup_path, root / "pak01_dir.vpk.bak")
            self.assertEqual(result.backup_path.read_bytes(), original_archive)
            self.assertEqual(data_part.read_bytes(), b"leave the original data segment untouched")
            self.assertIn(b"custom_name", VPKArchive(directory_archive).read(ITEMS_GAME))

    def test_end_to_end_update_creates_backup_and_removes_localization(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            dota = root / "dota 2 beta"
            original = dota / "game" / "dota" / "pak01_dir.vpk"
            original.parent.mkdir(parents=True)
            build_vpk([(ITEMS_GAME, OFFICIAL.encode())], original)

            mod = root / "custom.vpk"
            build_vpk(
                [
                    (ITEMS_GAME, MODDED.encode()),
                    ("resource/localization/english.txt", b"removed"),
                    ("materials/custom.vmat_c", b"preserved"),
                ],
                mod,
            )
            original_mod = mod.read_bytes()

            result = update_mod_vpk(dota, mod, install_mod=True)

            self.assertEqual(result.backup_path, mod.with_suffix(".vpk.bak"))
            self.assertEqual(result.backup_path.read_bytes(), original_mod)
            self.assertEqual(
                result.install_path,
                dota / "game" / "Dota2SkinChanger" / "pak01_dir.vpk",
            )
            self.assertEqual(result.install_path.read_bytes(), mod.read_bytes())
            updated = VPKArchive(mod)
            self.assertNotIn("resource/localization/english.txt", updated.file_list)
            self.assertEqual(updated.read("materials/custom.vmat_c"), b"preserved")
            self.assertIn(b"custom_name", updated.read(ITEMS_GAME))

    def test_update_handles_spoofed_crc_and_decoy_entries(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            dota = root / "dota 2 beta"
            original = dota / "game" / "dota" / "pak01_dir.vpk"
            original.parent.mkdir(parents=True)
            build_vpk([(ITEMS_GAME, OFFICIAL.encode())], original)

            mod = root / "obfuscated.vpk"
            build_vpk(
                [
                    ('"', b"trap"),
                    ('8213/heroes/omniknight/head.vmesh_c"', b""),
                    (ITEMS_GAME, MODDED.encode()),
                    ("materials/custom.vmat_c", b"preserved"),
                ],
                mod,
            )
            raw = bytearray(mod.read_bytes())
            # Flip a CRC byte in the custom.vmat_c entry to simulate spoofed CRCs
            idx = raw.index(b"custom\x00") + len(b"custom\x00")
            raw[idx] ^= 0xFF
            mod.write_bytes(bytes(raw))

            result = update_mod_vpk(dota, mod, create_backup=False, install_mod=False)
            self.assertEqual(result.files_written, 2)
            updated = VPKArchive(mod)
            self.assertEqual(updated.file_list, ["materials/custom.vmat_c", ITEMS_GAME])
            self.assertIn(b"custom_name", updated.read(ITEMS_GAME))


if __name__ == "__main__":
    unittest.main()
