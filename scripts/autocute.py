"""SJ88 AI Agent Auto Cute v5 — CLI for render, draft, restyle, patch, audition, translate, clip-highlights, compliance, batch, watch, doctor, verify.

Quick examples:
    py -3.11 scripts/autocute.py doctor
    py -3.11 scripts/autocute.py --input input --output output --preset presets/spicy_review.json
    py -3.11 scripts/autocute.py audition --text "ซอสเคลือบไก่เผ็ด x2 อร่อยฉ่ำ!" --voices Zephyr,Laomedeia,Puck
    py -3.11 scripts/autocute.py patch --cache output/.cache/VID_... --voice Puck --bilingual-sub en
    py -3.11 scripts/autocute.py translate --input foreign.mp4 --target-lang th --bilingual-sub en
    py -3.11 scripts/autocute.py watch --inbox inbox --output outbox --once
"""
from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sj88_autocute.cli.config_builder import build_config  # noqa: E402
from sj88_autocute.cli.main import main  # noqa: E402
from sj88_autocute.cli.parser import (  # noqa: E402
    COMMANDS,
    _build_parser,
    _explicit_flags,
    _parse_callouts,
    _parse_cover_custom,
)

__all__ = [
    "main",
    "build_config",
    "COMMANDS",
    "REPO_ROOT",
    "SRC_DIR",
    "_build_parser",
    "_explicit_flags",
    "_parse_callouts",
    "_parse_cover_custom",
]

if __name__ == "__main__":
    raise SystemExit(main())
