"""Cover ASS primitives: text width estimate, colour / time formatting and static top offset."""
from __future__ import annotations

import unicodedata


def _text_width_em(line: str) -> float:
    width = 0.0
    for char in line:
        if unicodedata.category(char).startswith("M"):
            continue
        if char == " ":
            width += 0.32
        elif char in "MW@%" or unicodedata.east_asian_width(char) in ("F", "W"):
            width += 1.05
        elif "\u0e01" <= char <= "\u0e5b":
            width += 0.62 if char in "ฌญณฒฬำ" else 0.46
        else:
            width += 0.60
    return max(1.0, width)


def _ass_color(hex_color: str, alpha_percent: int = 0) -> str:
    raw = hex_color.lstrip("#")
    if len(raw) != 6:
        raw = "FFFFFF"
    if alpha_percent > 0:
        aa = round(max(0, min(100, alpha_percent)) * 255 / 100)
        return f"&H{aa:02X}{raw[4:6]}{raw[2:4]}{raw[0:2]}&"
    return f"&H{raw[4:6]}{raw[2:4]}{raw[0:2]}&"


def _ass_time(seconds: float) -> str:
    ticks = max(0, round(float(seconds) * 100))
    hours, rem = divmod(ticks, 360_000)
    minutes, rem = divmod(rem, 6_000)
    secs, centiseconds = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"


def _selected_cover_top(position: str | None, height: int, block: float) -> float | None:
    if position == "top":
        return height * 0.055
    if position == "center":
        return (height - block) / 2
    if position == "bottom":
        return height * 0.92 - block
    return None
