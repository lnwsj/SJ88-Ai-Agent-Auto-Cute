"""ASS primitives: width fitter (Pillow), colours, timestamps and keyword detection."""
from __future__ import annotations

import math
import re
import unicodedata
from pathlib import Path
from typing import Any

from .lexicon import _POWER_KEYWORDS


SIDE_MARGIN = 0.06


class CaptionWidthFitter:
    """Measure rendered glyph widths with Pillow respecting platform UI side margins."""

    def __init__(self, width: int, height: int, font_ttf: Path | None, base_size: int,
                 *, outline: float, shadow: float, left_margin_ratio: float = SIDE_MARGIN,
                 right_margin_ratio: float = SIDE_MARGIN):
        self.width, self.height = width, height
        self.base_size = base_size
        self.left_margin = max(2, math.ceil(width * left_margin_ratio))
        self.right_margin = max(2, math.ceil(width * right_margin_ratio))
        self.edge = math.ceil(outline + shadow) + 3
        self.usable = max(1, width - (self.left_margin + self.right_margin + 2 * self.edge) - math.ceil(width * 0.025))
        self.center_x = self.left_margin + (width - self.left_margin - self.right_margin) // 2
        self.font_ttf = font_ttf
        self.fonts: dict[int, Any] = {}

    def _measure(self, text: str, size: int) -> float:
        if self.font_ttf and self.font_ttf.is_file():
            from PIL import ImageFont
            if size not in self.fonts:
                self.fonts[size] = ImageFont.truetype(str(self.font_ttf), size)
            font = self.fonts[size]
            left, _, right, _ = font.getbbox(text)
            return max(1.0, float(right - left), float(font.getlength(text)))
        vis = sum(0 if unicodedata.category(ch).startswith("M") else (0.35 if ch == " " else 0.56) for ch in text)
        return max(1.0, vis * size)

    def fit(self, text: str, y: int) -> tuple[int, int, str]:
        size = min(self.base_size, max(18, int((self.height - 2 * self.edge) / 1.4)))
        measured = self._measure(text, size)
        if measured > self.usable:
            size = max(18, int(size * self.usable / measured))
            measured = self._measure(text, size)
            while measured > self.usable and size > 18:
                size -= 1
                measured = self._measure(text, size)
        scale = min(100.0, 100.0 * self.usable / measured)
        vertical_pad = min(self.height // 2, math.ceil(size * 0.7) + self.edge)
        y = max(vertical_pad, min(self.height - vertical_pad, y))
        return self.center_x, y, rf"\q2\fs{size}\fscx{scale:.2f}\clip({self.left_margin},0,{self.width - self.right_margin},{self.height})"


def _ass_color(hex_value: str, alpha_percent: int = 0) -> str:
    raw = hex_value.lstrip("#")
    if len(raw) != 6:
        raw = "FFFFFF"
    aa = int(round(max(0, min(100, alpha_percent)) * 255 / 100))
    return f"&H{aa:02X}{raw[4:6]}{raw[2:4]}{raw[0:2]}&"


def _ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, c = divmod(rem, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{c:02d}"


def _srt_time(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, x = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{x:03d}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def _is_highlight_word(word: str, extra_keywords: set[str]) -> bool:
    clean = re.sub(r"[!?,.;:…\"'()]+", "", word or "").strip()
    if not clean or len(clean) < 2:
        return False
    low = clean.lower()
    if low in extra_keywords or clean in _POWER_KEYWORDS or any(kw in clean for kw in _POWER_KEYWORDS if len(kw) >= 3):
        return True
    if re.search(r"(?:[x×]\s*\d+|\d+\s*%|\d+\s*(?:ml|g|kg|บาท)|[A-Z]{2,})", clean):
        return True
    return any(kw in low for kw in extra_keywords if len(kw) >= 3)
