"""Dota 2 custom mod VPK updater."""

from .matchmaking import fix_matchmaking
from .updater import UpdateResult, update_mod_vpk

__version__ = "1.1.0"

__all__ = [
    "UpdateResult",
    "__version__",
    "fix_matchmaking",
    "update_mod_vpk",
]
