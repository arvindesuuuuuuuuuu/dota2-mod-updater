import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dota2_mod_updater.paths import (
    LINUX_SIGNATURES_REL,
    ORIGINAL_VPK_REL,
    WIN64_SIGNATURES_REL,
    find_dota2_dir,
    find_signatures_path,
)


def _create_fake_dota_dir(root: Path) -> Path:
    vpk = root / ORIGINAL_VPK_REL
    vpk.parent.mkdir(parents=True, exist_ok=True)
    vpk.write_bytes(b"vpk")
    return root


class PathsTests(unittest.TestCase):
    def test_find_dota2_dir_detects_snap_steam(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            snap_steam = home / "snap" / "steam" / "common" / ".local" / "share" / "Steam"
            expected = _create_fake_dota_dir(snap_steam / "steamapps" / "common" / "dota 2 beta")

            with (
                patch("dota2_mod_updater.paths.sys.platform", "linux"),
                patch("dota2_mod_updater.paths.Path.home", return_value=home),
                patch.dict("dota2_mod_updater.paths.os.environ", {}, clear=True),
            ):
                found = find_dota2_dir()

            self.assertEqual(found, expected)

    def test_find_dota2_dir_reads_config_libraryfolders_vdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            steam_root = home / ".local" / "share" / "Steam"
            (steam_root / "config").mkdir(parents=True, exist_ok=True)
            external_lib = base / "mnt" / "games" / "SteamLibrary"
            expected = _create_fake_dota_dir(external_lib / "steamapps" / "common" / "dota 2 beta")
            (steam_root / "config" / "libraryfolders.vdf").write_text(
                f'"libraryfolders"\n{{\n\t"1"\n\t{{\n\t\t"path"\t\t"{external_lib}"\n\t}}\n}}\n',
                encoding="utf-8",
            )

            with (
                patch("dota2_mod_updater.paths.sys.platform", "linux"),
                patch("dota2_mod_updater.paths.Path.home", return_value=home),
                patch.dict("dota2_mod_updater.paths.os.environ", {}, clear=True),
            ):
                found = find_dota2_dir()

            self.assertEqual(found, expected)

    def test_find_dota2_dir_uses_xdg_data_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            xdg_data = base / "xdg_data"
            expected = _create_fake_dota_dir(xdg_data / "Steam" / "steamapps" / "common" / "dota 2 beta")

            with (
                patch("dota2_mod_updater.paths.sys.platform", "linux"),
                patch("dota2_mod_updater.paths.Path.home", return_value=home),
                patch.dict("dota2_mod_updater.paths.os.environ", {"XDG_DATA_HOME": str(xdg_data)}, clear=True),
            ):
                found = find_dota2_dir()

            self.assertEqual(found, expected)

    def test_find_signatures_path_prefers_linux_on_linux(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dota_dir = Path(tmp) / "dota 2 beta"
            win_sig = dota_dir / WIN64_SIGNATURES_REL
            linux_sig = dota_dir / LINUX_SIGNATURES_REL
            win_sig.parent.mkdir(parents=True, exist_ok=True)
            linux_sig.parent.mkdir(parents=True, exist_ok=True)
            win_sig.write_text("win", encoding="utf-8")
            linux_sig.write_text("linux", encoding="utf-8")

            with patch("dota2_mod_updater.paths.sys.platform", "linux"):
                self.assertEqual(find_signatures_path(dota_dir), linux_sig)

    def test_find_signatures_path_falls_back_to_win64_when_linux_sig_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dota_dir = Path(tmp) / "dota 2 beta"
            (dota_dir / "game" / "bin" / "linuxsteamrt64").mkdir(parents=True, exist_ok=True)
            win_sig = dota_dir / WIN64_SIGNATURES_REL
            win_sig.parent.mkdir(parents=True, exist_ok=True)
            win_sig.write_text("win", encoding="utf-8")

            with patch("dota2_mod_updater.paths.sys.platform", "linux"):
                self.assertEqual(find_signatures_path(dota_dir), win_sig)
