import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dota2_mod_updater.matchmaking import (
    DEFAULT_MOD_FOLDER,
    MatchmakingError,
    compute_file_hashes,
    fix_matchmaking,
    format_signature_line,
    inspect_matchmaking_state,
    restore_vanilla_matchmaking,
    validate_mod_folder,
)
from dota2_mod_updater.matchmaking_gui import cli_main
from dota2_mod_updater.vpk import build_vpk


VANILLA_GAMEINFO_V1 = (
    '"GameInfo"\r\n'
    "{\r\n"
    "\tFileSystem\r\n"
    "\t{\r\n"
    "\t\tSearchPaths\r\n"
    "\t\t{\r\n"
    "\t\t\tGame_Language\t\tdota_*LANGUAGE*\r\n"
    "\t\t\tGame_LowViolence\tdota_lv\r\n"
    "\t\t\tGame\t\t\t\tdota\r\n"
    "\t\t\tGame\t\t\t\tcore\r\n"
    "\t\t\tMod\t\t\t\t\tdota\r\n"
    "\t\t\tWrite\t\t\t\tdota\r\n"
    "\t\t\tAddonRoot\t\t\tdota_addons\r\n"
    "\t\t\tPublicContent\t\tdota_core\r\n"
    "\t\t\tPublicContent\t\tcore\r\n"
    "\t\t}\r\n"
    "\t}\r\n"
    "}\r\n"
)

VANILLA_GAMEINFO_V2 = VANILLA_GAMEINFO_V1.replace("Game_Language", "Game_AudioLanguage")

VANILLA_BRANCH = (
    '"GameInfo"\r\n'
    "{\r\n"
    "\t// Branch-varying info is in gameinfo_branchspecific.gi.\r\n"
    '\tgame \t\t"Dota 2"\r\n'
    '\ttitle \t\t"Dota 2"\r\n'
    "\r\n"
    "\tFileSystem\r\n"
    "\t{\r\n"
    "\t\tSteamAppId\t\t\t\t570\r\n"
    "\t\tBreakpadAppId\t\t\t373300\r\n"
    "\t\tBreakpadAppId_Tools\t\t375360\r\n"
    "\t}\r\n"
    "}\r\n"
)


def _make_signatures(branch_bytes: bytes, exe_sha1: str = "A" * 40) -> str:
    branch_line = format_signature_line(branch_bytes)
    return (
        f"...\\dota2.exe~SHA1:{exe_sha1};CRC:11223344\r\n"
        f"{branch_line}\r\n"
        "DIGEST:DEADBEEF0123456789ABCDEF\r\n"
    )


def _create_mock_dota(root: Path, *, gameinfo: str = VANILLA_GAMEINFO_V1) -> Path:
    dota = root / "dota 2 beta"
    original_vpk = dota / "game" / "dota" / "pak01_dir.vpk"
    original_vpk.parent.mkdir(parents=True, exist_ok=True)
    build_vpk([("scripts/items/items_game.txt", b'"items_game"\n{\n}\n')], original_vpk)

    (dota / "game" / "dota" / "gameinfo.gi").write_bytes(gameinfo.encode("latin-1"))
    branch_bytes = VANILLA_BRANCH.encode("latin-1")
    (dota / "game" / "dota" / "gameinfo_branchspecific.gi").write_bytes(branch_bytes)

    sig_path = dota / "game" / "bin" / "win64" / "dota.signatures"
    sig_path.parent.mkdir(parents=True, exist_ok=True)
    sig_path.write_bytes(_make_signatures(branch_bytes).encode("latin-1"))
    return dota


@patch("dota2_mod_updater.matchmaking.is_dota_running", return_value=False)
class MatchmakingTests(unittest.TestCase):
    def test_little_endian_crc_and_sha1_format(self, _mock_running) -> None:
        # Standard check vector b"123456789": CRC-32 = 0xCBF43926 -> little-endian 2639F4CB
        hashes = compute_file_hashes(b"123456789")
        self.assertEqual(hashes.crc32, "2639F4CB")
        self.assertEqual(hashes.sha1, "F7C3BC1D808E04732ADF679965CCC34CA7AE3441")

    def test_fix_and_restore_roundtrip_matches_valve_vanilla_bytes(self, _mock_running) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dota = _create_mock_dota(Path(tmp))
            mod_vpk = dota / "game" / DEFAULT_MOD_FOLDER / "pak01_dir.vpk"
            mod_vpk.parent.mkdir(parents=True, exist_ok=True)
            mod_vpk.write_bytes(b"mod")

            initial = inspect_matchmaking_state(dota)
            self.assertEqual(initial.state_code, "ready_vanilla")
            self.assertTrue(initial.healthy_for_matchmaking)

            fix_result = fix_matchmaking(dota)
            self.assertEqual(fix_result.status.state_code, "ready_modded")
            self.assertTrue(fix_result.status.healthy_for_matchmaking)
            self.assertTrue(fix_result.status.signatures_valid)
            self.assertTrue(fix_result.status.search_paths_current)

            branch_after_fix = (dota / "game" / "dota" / "gameinfo_branchspecific.gi").read_bytes()
            sig_after_fix = (dota / "game" / "bin" / "win64" / "dota.signatures").read_text("latin-1")
            self.assertIn(DEFAULT_MOD_FOLDER, branch_after_fix.decode("latin-1"))
            self.assertTrue(sig_after_fix.splitlines()[-1].endswith(f"CRC:{fix_result.branch_hashes.crc32}"))

            restore_result = restore_vanilla_matchmaking(dota)
            self.assertEqual(restore_result.status.state_code, "ready_vanilla")
            self.assertTrue(restore_result.status.healthy_for_matchmaking)
            self.assertTrue(restore_result.status.vanilla_verified)

            restored_branch = (dota / "game" / "dota" / "gameinfo_branchspecific.gi").read_bytes()
            self.assertEqual(restored_branch, VANILLA_BRANCH.encode("latin-1"))

            restored_sig = (dota / "game" / "bin" / "win64" / "dota.signatures").read_text("latin-1")
            self.assertTrue(restored_sig.strip().endswith("DIGEST:DEADBEEF0123456789ABCDEF"))

    def test_post_patch_update_preserves_new_build_signatures_and_rejects_stale_backups(
        self, _mock_running
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dota = _create_mock_dota(Path(tmp), gameinfo=VANILLA_GAMEINFO_V1)
            fix_matchmaking(dota)

            # Plant a dangerous legacy .signatures_backup from an old build
            sig_path = dota / "game" / "bin" / "win64" / "dota.signatures"
            stale_backup = sig_path.with_suffix(".signatures_backup")
            stale_backup.write_bytes(
                _make_signatures(VANILLA_BRANCH.encode("latin-1"), exe_sha1="0" * 40).encode("latin-1")
            )

            # Simulate Valve pushing Build B: new dota2.exe SHA1 and updated gameinfo.gi
            new_exe_sha1 = "B" * 40
            sig_path.write_bytes(
                _make_signatures(VANILLA_BRANCH.encode("latin-1"), exe_sha1=new_exe_sha1).encode("latin-1")
            )
            (dota / "game" / "dota" / "gameinfo.gi").write_bytes(VANILLA_GAMEINFO_V2.encode("latin-1"))

            # Right after Valve's update, branchspecific is still patched from Build A while signatures were reset
            broken = inspect_matchmaking_state(dota)
            self.assertFalse(broken.healthy_for_matchmaking)
            self.assertEqual(broken.state_code, "broken_unsigned")

            repaired = fix_matchmaking(dota)
            self.assertTrue(repaired.status.healthy_for_matchmaking)
            self.assertEqual(repaired.status.state_code, "ready_modded")
            self.assertFalse(stale_backup.exists())

            updated_sig = sig_path.read_text("latin-1")
            self.assertIn(new_exe_sha1, updated_sig)
            self.assertNotIn("0" * 40, updated_sig)

            updated_branch = (dota / "game" / "dota" / "gameinfo_branchspecific.gi").read_text("latin-1")
            self.assertIn("Game_AudioLanguage", updated_branch)

    def test_polluted_gameinfo_gi_is_cleaned_automatically(self, _mock_running) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            polluted_gi = VANILLA_GAMEINFO_V2.replace(
                "\t\t\tGame\t\t\t\tdota\r\n",
                "\t\t\tGame\t\t\t\tDotaModdingCommunityMods\r\n\t\t\tGame\t\t\t\tdota\r\n",
            )
            dota = _create_mock_dota(Path(tmp), gameinfo=polluted_gi)

            state = inspect_matchmaking_state(dota)
            self.assertFalse(state.healthy_for_matchmaking)
            self.assertEqual(state.state_code, "broken_gameinfo_polluted")

            repaired = fix_matchmaking(dota)
            self.assertTrue(repaired.status.healthy_for_matchmaking)
            cleaned_gi = (dota / "game" / "dota" / "gameinfo.gi").read_text("latin-1")
            self.assertNotIn("DotaModdingCommunityMods", cleaned_gi)

    def test_refuses_when_dota_is_running_unless_force_close_succeeds(self, mock_running) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dota = _create_mock_dota(Path(tmp))
            mock_running.return_value = True
            with self.assertRaises(MatchmakingError):
                fix_matchmaking(dota)

    def test_cli_workflow_status_fix_restore(self, _mock_running) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dota = _create_mock_dota(Path(tmp))
            self.assertEqual(cli_main(["--status", "--dota-dir", str(dota)]), 0)
            self.assertEqual(
                cli_main(["--fix", "--dota-dir", str(dota), "--mod-folder", "Dota2SkinChanger"]),
                0,
            )
            self.assertEqual(cli_main(["--status", "--dota-dir", str(dota)]), 0)
            self.assertEqual(cli_main(["--restore", "--dota-dir", str(dota)]), 0)

    def test_invalid_mod_folder_rejected(self, _mock_running) -> None:
        for invalid in ("", "../escape", "dota", "core", "a/b", r"a\b"):
            with self.assertRaises(ValueError):
                validate_mod_folder(invalid)


if __name__ == "__main__":
    unittest.main()
