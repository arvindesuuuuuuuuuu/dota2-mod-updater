"""Development and PyInstaller entry point for Dota 2 Mod Updater."""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap_src() -> None:
    if getattr(sys, "frozen", False):
        return
    src_dir = Path(__file__).resolve().parent / "src"
    src_str = str(src_dir)
    if src_dir.is_dir() and src_str not in sys.path:
        sys.path.insert(0, src_str)


_bootstrap_src()

from dota2_mod_updater.gui import main  # noqa: E402


if __name__ == "__main__":
    main(sys.argv[1:])
