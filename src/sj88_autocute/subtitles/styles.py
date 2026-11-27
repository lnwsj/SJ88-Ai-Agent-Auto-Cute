"""Subtitle style palette and crisp ASS vector reaction icons (flame / spark / bolt)."""
from __future__ import annotations

import re
from typing import Any

from .ass_common import _ass_color, _ass_time


SUBTITLE_STYLES: dict[str, dict[str, Any]] = {
    "default": {"name": "ขาวขอบดำ", "text": "#FFFFFF", "outline": "#000000", "back": "#000000", "back_a": 0, "ol": 3, "sh": 1, "bold": 1},
    "yellow_pop": {"name": "เหลือง TikTok", "text": "#FFE84D", "outline": "#111111", "back": "#000000", "back_a": 0, "ol": 5, "sh": 2, "bold": 1, "size": 4},
    "box": {"name": "กล่องดำ", "text": "#FFFFFF", "outline": "#111827", "back": "#000000", "back_a": 78, "ol": 2, "sh": 0, "bold": 1, "box": 1},
    "neon": {"name": "นีออน", "text": "#7DF9FF", "outline": "#0057FF", "back": "#050B2E", "back_a": 12, "ol": 4, "sh": 3, "bold": 1},
    "orange_sale": {"name": "ส้มขายของ", "text": "#FFB703", "outline": "#7C2D12", "back": "#1F0700", "back_a": 12, "ol": 5, "sh": 2, "bold": 1, "size": 4},
    "comic_burst": {"name": "การ์ตูน", "text": "#FFFFFF", "outline": "#FF3D00", "back": "#000000", "back_a": 0, "ol": 6, "sh": 2, "bold": 1, "size": 6},
    "white_shadow": {"name": "ขาวเงา", "text": "#FFFFFF", "outline": "#1F2937", "back": "#000000", "back_a": 0, "ol": 2, "sh": 4, "bold": 1},
    "karaoke": {"name": "คาราโอเกะ", "text": "#FFE84D", "second": "#FFFFFF", "outline": "#111111", "back": "#000000", "back_a": 12, "ol": 5, "sh": 2, "bold": 1, "size": 3, "kf": 1},
    "hormozi_pill": {"name": "ฮอร์โมซี · กล่องเด้งตามคำ", "text": "#FFFFFF", "second": "#FFFFFF", "outline": "#0B0B0B", "back": "#000000", "back_a": 0, "ol": 7, "sh": 4, "bold": 1, "size": 4, "active_pill": 1},
    "word_bounce": {"name": "เด้งตามคำ (CapCut Pop)", "text": "#FFFFFF", "second": "#FFFFFF", "outline": "#0B0B0B", "back": "#000000", "back_a": 0, "ol": 7, "sh": 4, "bold": 1, "size": 4, "word_bounce": 1},
}


# Crisp ASS vector icons (immune to missing emoji fonts!) triggered by Thai commercial keywords
_ICON_RULES: tuple[tuple[str, re.Pattern[str], str, str], ...] = (
    ("flame", re.compile(r"(?:เผ็ด|แซ่บ|จี๊ด|ร้อน|ซ่า)"), "#FF3B30", "#FFD60A"),
    ("spark", re.compile(r"(?:อร่อย|ฟิน|ฉ่ำ|ต้องลอง|เด็ด|คุ้ม|ห้ามพลาด)"), "#FFD60A", "#FFFFFF"),
    ("bolt", re.compile(r"(?:ทำง่าย|แค่คลุก|เร็ว|ง่าย|ทันที|จบ)"), "#FFE84D", "#FF9F0A"),
)


def _detect_cue_icon(text: str) -> tuple[str, str, str] | None:
    for kind, pat, c1, c2 in _ICON_RULES:
        if pat.search(text or ""):
            return (kind, c1, c2)
    return None


def _rounded_rect_ass_path(w: int, h: int, r: int) -> str:
    r = max(4, min(r, w // 2, h // 2))
    c = round(r * 0.55)
    return (
        f"m {r} 0 l {w - r} 0 "
        f"b {w - r + c} 0 {w} {r - c} {w} {r} "
        f"l {w} {h - r} "
        f"b {w} {h - r + c} {w - r + c} {h} {w - r} {h} "
        f"l {r} {h} "
        f"b {r - c} {h} 0 {h - r + c} 0 {h - r} "
        f"l 0 {r} "
        f"b 0 {r - c} {r - c} 0 {r} 0"
    )


def _vector_icon_rows(kind: str, c1: str, c2: str, x: int, y: int, start: float, end: float, scale: float = 1.0) -> list[str]:
    t0, t1 = _ass_time(start), _ass_time(end)
    sc = max(0.7, min(1.8, float(scale)))
    pop = r"\fscx50\fscy50\t(0,110,\fscx118\fscy118)\t(110,190,\fscx100\fscy100)\fad(50,80)"

    def scaled(pts: list[tuple[int, int]]) -> str:
        coords = [f"{round(px * sc)} {round(py * sc)}" for px, py in pts]
        return f"m {coords[0]} l {' '.join(coords[1:])}"

    if kind == "flame":
        outer = [(24, 0), (35, 14), (42, 26), (40, 40), (31, 49), (17, 49), (8, 40), (6, 26), (14, 15)]
        inner = [(24, 16), (31, 27), (30, 39), (24, 45), (18, 39), (17, 27)]
        return [
            f"Dialogue: 2,{t0},{t1},Default,,0,0,0,,{{\\an5\\pos({x},{y})\\bord3\\shad1\\1c{_ass_color(c1)}\\3c&H111111&{pop}\\p1}}{scaled(outer)}",
            f"Dialogue: 3,{t0},{t1},Default,,0,0,0,,{{\\an5\\pos({x},{y + round(6 * sc)})\\bord0\\shad0\\1c{_ass_color(c2)}{pop}\\p1}}{scaled(inner)}",
        ]
    if kind == "bolt":
        bolt = [(28, 0), (8, 28), (22, 28), (16, 52), (40, 21), (26, 21)]
        return [
            f"Dialogue: 2,{t0},{t1},Default,,0,0,0,,{{\\an5\\pos({x},{y})\\bord3\\shad1\\1c{_ass_color(c1)}\\3c&H111111&{pop}\\p1}}{scaled(bolt)}",
        ]
    # 4-point sparkle star
    star = [(24, 0), (30, 18), (48, 24), (30, 30), (24, 48), (18, 30), (0, 24), (18, 18)]
    return [
        f"Dialogue: 2,{t0},{t1},Default,,0,0,0,,{{\\an5\\pos({x},{y})\\bord3\\shad1\\1c{_ass_color(c1)}\\3c&H111111&{pop}\\p1}}{scaled(star)}",
    ]
