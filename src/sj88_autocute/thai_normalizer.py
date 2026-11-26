"""Dual-track Thai text normalizer for Google TTS 3.8 vs on-screen subtitles.

Ported and expanded from Voice8 `engine/thai_text_normalizer.py`:
- Keeps `display_script` concise and natural for on-screen Thai subtitles (e.g. `สูตรเผ็ด x2`, `500 ml`, `IP68`)
- Converts `tts_script` into clear spoken Thai (e.g. `สูตรเผ็ดคูณสอง`, `ห้าร้อยมิลลิลิตร`, `ไอพีหกแปด`)
  so Google TTS 3.8 pronounces numbers, dates, units, multipliers, symbols, and brands accurately.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re

MONTH_NAMES = {
    1: "มกราคม", 2: "กุมภาพันธ์", 3: "มีนาคม", 4: "เมษายน",
    5: "พฤษภาคม", 6: "มิถุนายน", 7: "กรกฎาคม", 8: "สิงหาคม",
    9: "กันยายน", 10: "ตุลาคม", 11: "พฤศจิกายน", 12: "ธันวาคม",
}

MONTH_ABBREVIATIONS = {
    "ม.ค.": "มกราคม", "ก.พ.": "กุมภาพันธ์", "มี.ค.": "มีนาคม", "เม.ย.": "เมษายน",
    "พ.ค.": "พฤษภาคม", "มิ.ย.": "มิถุนายน", "ก.ค.": "กรกฎาคม", "ส.ค.": "สิงหาคม",
    "ก.ย.": "กันยายน", "ต.ค.": "ตุลาคม", "พ.ย.": "พฤศจิกายน", "ธ.ค.": "ธันวาคม",
}

ABBREVIATIONS = {
    "พ.ศ.": "พุทธศักราช", "พศ.": "พุทธศักราช",
    "ค.ศ.": "คริสต์ศักราช", "คศ.": "คริสต์ศักราช",
    "กทม.": "กรุงเทพมหานคร", "รพ.": "โรงพยาบาล", "รร.": "โรงเรียน",
    "นพ.": "นายแพทย์", "ดร.": "ดอกเตอร์",
    "มล.": "มิลลิลิตร", "กก.": "กิโลกรัม", "ซม.": "เซนติเมตร", "มม.": "มิลลิเมตร",
    "ชม.": "ชั่วโมง", "นาที": "นาที", "วิ": "วินาที",
}

# Common product/brand terms & technical tokens spoken cleanly in Thai
DEFAULT_BRAND_GLOSSARY: dict[str, str] = {
    "PURE FOODS": "เพียวฟู้ดส์",
    "Pure Foods": "เพียวฟู้ดส์",
    "USB-C": "ยูเอสบีซี",
    "Type-C": "ไทป์ซี",
    "LED": "แอลอีดี",
    "UV": "ยูวี",
    "SPF": "เอสพีเอฟ",
    "WiFi": "ไวไฟ",
    "Wi-Fi": "ไวไฟ",
    "Bluetooth": "บลูทูธ",
    "HD": "เอชดี",
    "4K": "โฟร์เค",
    "TikTok": "ติ๊กต็อก",
    "Shopee": "ช้อปปี้",
    "Lazada": "ลาซาด้า",
}

UNIT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*mAh\b"), "มิลลิแอมป์"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*ml\b"), "มิลลิลิตร"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*kg\b"), "กิโลกรัม"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*g\b"), "กรัม"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*cm\b"), "เซนติเมตร"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*mm\b"), "มิลลิเมตร"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*W\b"), "วัตต์"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*V\b"), "โวลต์"),
    (re.compile(r"(?i)\b(\d+(?:[.,]\d+)?)\s*A\b"), "แอมป์"),
    (re.compile(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*%"), "เปอร์เซ็นต์"),
    (re.compile(r"฿\s*(\d+(?:,\d{3})*(?:\.\d+)?)"), "บาท"),
    (re.compile(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*฿"), "บาท"),
)

THAI_DIGITS_TRANSLATION = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
DATE_SLASH_RE = re.compile(r"(?<!\d)(\d{1,2})\s*([/\-.])\s*(\d{1,2})\s*\2\s*(\d{2,4})(?!\d)")
DATE_MONTH_NAME_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s*(?:เดือน)?\s*"
    r"(มกราคม|กุมภาพันธ์|มีนาคม|เมษายน|พฤษภาคม|มิถุนายน|กรกฎาคม|สิงหาคม|กันยายน|ตุลาคม|พฤศจิกายน|ธันวาคม)"
    r"\s*(\d{2,4})(?!\d)"
)
MULTIPLIER_RE = re.compile(r"(?i)(?:(?<=[\u0e00-\u0e7f])|\b)[x×]\s*(\d+(?:\.\d+)?)\b")
IP_RATING_RE = re.compile(r"(?i)\bIP\s*([0-9])([0-9])\b")
NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])([+-]?\d+(?:,\d{3})*(?:\.\d+)?)(?![A-Za-z0-9_])")
WHITESPACE_RE = re.compile(r"\s+")
PUNCT_SPACE_RE = re.compile(r"\s+([,.;:!?])")

DIGITS_TH = ["ศูนย์", "หนึ่ง", "สอง", "สาม", "สี่", "ห้า", "หก", "เจ็ด", "แปด", "เก้า"]
UNITS_TH = ["", "สิบ", "ร้อย", "พัน", "หมื่น", "แสน"]


@dataclass
class NormalizationResult:
    display_text: str
    tts_text: str
    changed: bool
    rules_applied: list[str] = field(default_factory=list)


def _int_to_thai_under_million(value: int) -> str:
    if value <= 0:
        return ""
    digits = str(value)
    length = len(digits)
    parts: list[str] = []
    for idx, digit_char in enumerate(digits):
        digit = int(digit_char)
        pos = length - idx - 1
        if digit == 0:
            continue
        if pos == 0:
            word = "เอ็ด" if (digit == 1 and length > 1) else DIGITS_TH[digit]
        elif pos == 1:
            word = "" if digit == 1 else ("ยี่" if digit == 2 else DIGITS_TH[digit])
        else:
            word = DIGITS_TH[digit]
        parts.append(word + UNITS_TH[pos])
    return "".join(parts)


def int_to_thai_text(value: int) -> str:
    if value == 0:
        return DIGITS_TH[0]
    if value < 0:
        return "ลบ" + int_to_thai_text(abs(value))
    chunks: list[int] = []
    remain = value
    while remain > 0:
        chunks.append(remain % 1_000_000)
        remain //= 1_000_000
    parts: list[str] = []
    for group_index in range(len(chunks) - 1, -1, -1):
        group_value = chunks[group_index]
        if group_value == 0:
            continue
        group_text = _int_to_thai_under_million(group_value)
        if group_text:
            parts.append(group_text)
            if group_index > 0:
                parts.append("ล้าน")
    return "".join(parts) if parts else DIGITS_TH[0]


def number_token_to_thai_text(token: str) -> str:
    raw = str(token or "").replace(",", "")
    if not raw or raw.count(".") > 1:
        return token
    sign = ""
    if raw.startswith(("+", "-")):
        sign, raw = raw[0], raw[1:]
    if not raw:
        return token
    left, right = raw.split(".", 1) if "." in raw else (raw, "")
    left = left or "0"
    if not left.isdigit() or (right and not right.isdigit()):
        return token
    left_val = int(left)
    left_text = int_to_thai_text(-left_val if sign == "-" else left_val)
    if not right:
        return left_text
    right_text = "".join(DIGITS_TH[int(ch)] for ch in right)
    return f"{left_text}จุด{right_text}"


def _year_to_buddhist_era(year: int) -> int:
    if year < 100:
        return 2500 + year
    if 1000 <= year <= 2200:
        return year + 543
    return year


def _date_to_thai_text(day: int, month: int, year: int) -> str:
    month_name = MONTH_NAMES.get(month)
    if month_name is None:
        return ""
    be_year = _year_to_buddhist_era(year)
    return f"วันที่{int_to_thai_text(day)} เดือน{month_name} ปี{int_to_thai_text(be_year)}"


def load_pronunciation_dict(path: Path | None = None) -> dict[str, str]:
    merged = dict(DEFAULT_BRAND_GLOSSARY)
    if path and path.is_file():
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(k, str) and isinstance(v, str) and k.strip():
                    merged[k.strip()] = v.strip()
    return merged


def normalize_for_tts(
    text: str,
    *,
    pronunciation_map: dict[str, str] | None = None,
    pronunciation_file: Path | None = None,
) -> NormalizationResult:
    """Produce a TTS-optimized Thai spoken script while preserving clean `display_text`."""
    display = WHITESPACE_RE.sub(" ", str(text or "")).strip()
    if not display:
        return NormalizationResult(display_text="", tts_text="", changed=False, rules_applied=[])

    working = display.translate(THAI_DIGITS_TRANSLATION)
    rules: list[str] = []
    if working != display:
        rules.append("thai_digits")

    glossary = load_pronunciation_dict(pronunciation_file)
    if pronunciation_map:
        glossary.update(pronunciation_map)

    # Apply longest glossary terms first (case-insensitive for Latin terms)
    before = working
    for src in sorted(glossary, key=len, reverse=True):
        dst = glossary[src]
        if re.search(r"[A-Za-z]", src):
            working = re.sub(rf"(?i)\b{re.escape(src)}\b", dst, working)
        else:
            working = working.replace(src, dst)
    if working != before:
        rules.append("glossary_pronunciation")

    # IP ratings like IP68 -> ไอพีหกแปด
    before = working
    working = IP_RATING_RE.sub(
        lambda m: f"ไอพี{DIGITS_TH[int(m.group(1))]}{DIGITS_TH[int(m.group(2))]}",
        working,
    )
    if working != before:
        rules.append("ip_rating")

    # Multipliers like x2, X 2, ×3 -> คูณสอง
    before = working
    working = MULTIPLIER_RE.sub(
        lambda m: f"คูณ{number_token_to_thai_text(m.group(1))}",
        working,
    )
    if working != before:
        rules.append("multipliers")

    # Units, currency, percentages
    before = working
    for pattern, unit_th in UNIT_PATTERNS:
        working = pattern.sub(lambda m, u=unit_th: f"{number_token_to_thai_text(m.group(1))} {u}", working)
    if working != before:
        rules.append("units_and_currency")

    # Thai month & general abbreviations
    before = working
    for src, dst in MONTH_ABBREVIATIONS.items():
        working = working.replace(src, dst)
    for src, dst in ABBREVIATIONS.items():
        if src == "วิ":
            working = re.sub(r"(?<=\d)\s*วิ\b", " วินาที", working)
        else:
            working = working.replace(src, dst)
    if working != before:
        rules.append("abbreviations")

    # Dates
    before = working

    def _slash_date(m: re.Match[str]) -> str:
        d, mo, y = int(m.group(1)), int(m.group(3)), int(m.group(4))
        return _date_to_thai_text(d, mo, y) if (1 <= d <= 31 and 1 <= mo <= 12) else m.group(0)

    working = DATE_SLASH_RE.sub(_slash_date, working)

    def _month_date(m: re.Match[str]) -> str:
        d, mname, y = int(m.group(1)), m.group(2), int(m.group(3))
        mo = next((k for k, v in MONTH_NAMES.items() if v == mname), 0)
        return _date_to_thai_text(d, mo, y) if (1 <= d <= 31 and mo) else m.group(0)

    working = DATE_MONTH_NAME_RE.sub(_month_date, working)
    if working != before:
        rules.append("dates")

    # Remaining standalone numbers
    before = working
    working = NUMBER_TOKEN_RE.sub(lambda m: number_token_to_thai_text(m.group(1)), working)
    if working != before:
        rules.append("numbers")

    working = WHITESPACE_RE.sub(" ", working)
    working = PUNCT_SPACE_RE.sub(r"\1", working).strip()
    return NormalizationResult(
        display_text=display,
        tts_text=working,
        changed=(working != display),
        rules_applied=rules,
    )
