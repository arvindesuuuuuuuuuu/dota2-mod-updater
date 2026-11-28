import queue
import unittest
from pathlib import Path
from unittest.mock import patch

from dota2_mod_updater.gui import App
from dota2_mod_updater.matchmaking import DEFAULT_MOD_FOLDER


class GuiWorkflowTests(unittest.TestCase):
    def test_optional_matchmaking_repair_runs_after_vpk_update(self) -> None:
        app = App.__new__(App)
        app.events = queue.Queue()
        completed_update = object()
        calls: list[str] = []

        def update(*args, **kwargs):
            calls.append("update")
            return completed_update

        def repair(*args, **kwargs):
            calls.append("repair")

        with (
            patch("dota2_mod_updater.gui.update_mod_vpk", side_effect=update),
            patch("dota2_mod_updater.gui.fix_matchmaking", side_effect=repair) as fix,
        ):
            app._worker(Path("dota"), Path("mod.vpk"), True, True, True)

        self.assertEqual(calls, ["update", "repair"])
        fix.assert_called_once()
        self.assertEqual(fix.call_args.args, (Path("dota"),))
        self.assertEqual(fix.call_args.kwargs["mod_folder"], DEFAULT_MOD_FOLDER)
        event, payload = app.events.get_nowait()
        self.assertEqual(event, "done")
        self.assertEqual(payload, (completed_update, True))

    def test_matchmaking_repair_is_skipped_when_option_is_off(self) -> None:
        app = App.__new__(App)
        app.events = queue.Queue()
        completed_update = object()

        with (
            patch("dota2_mod_updater.gui.update_mod_vpk", return_value=completed_update),
            patch("dota2_mod_updater.gui.fix_matchmaking") as fix,
        ):
            app._worker(Path("dota"), Path("mod.vpk"), True, True, False)

        fix.assert_not_called()
        event, payload = app.events.get_nowait()
        self.assertEqual(event, "done")
        self.assertEqual(payload, (completed_update, False))


if __name__ == "__main__":
    unittest.main()
