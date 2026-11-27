"""Command-line interface of SJ88 AutoCute; `scripts/autocute.py` is a thin launcher around `main`."""
from .config_builder import build_config
from .main import main
from .parser import COMMANDS, _build_parser, _explicit_flags, _parse_callouts, _parse_cover_custom

__all__ = [
    "main",
    "build_config",
    "COMMANDS",
    "_build_parser",
    "_explicit_flags",
    "_parse_callouts",
    "_parse_cover_custom",
]
