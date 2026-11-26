"""Deterministic Thai spoken-hook selector ported from Voice8 `app/spoken_hook.py`.

Extracts crisp 1-3 line opening hooks from the spoken narration without fabricating text,
using PyThaiNLP word/syllable segmentation and Thai name protection.
"""
from __future__ import annotations

from bisect import bisect_left
from functools import lru_cache
import hashlib
from itertools import combinations
import math
import re
import unicodedata
from typing import Any

VERSION = 1
MAX_COVER_SYLLABLES = 7
_LINE_WIDTH_LIMIT = 8.0
_EMOTIONS = {
    "laughter", "sigh",
    "confirmation-en", "question-en", "question-ah", "question-oh", "question-ei", "question-yi",
    "surprise-ah", "surprise-oh", "surprise-wa", "surprise-yo", "dissatisfaction-hnn",
}
_MARKUP = re.compile(r"\[([^\]\n]{1,60})\]")
_SSML = re.compile(r"</?(?:speak|prosody|break|emphasis|voice|lang|p|s|mark)\b[^>]*>", re.I)
_LEADS = {"แต่", "เพราะ", "ถ้า", "ทำไม", "รู้ไหม", "รู้หรือไม่", "เคยไหม", "อย่า", "ระวัง", "เคล็ดลับ", "วิธี", "ปัญหา", "ไม่ต้อง"}
_NEGATION = {"ไม่", "ไม่ได้", "อย่า", "ห้าม", "ไม่ต้อง", "ไม่ควร", "ยังไม่", "ไม่ใช่", "ไม่เคย"}
_DANGLING = {"และ", "กับ", "ของ", "เพื่อ", "ให้", "ที่", "จะ", "เพราะ", "แต่", "ไม่", "อย่า", "ต้อง"}
_UNFINISHED_END = _DANGLING | {"ตั้งแต่", "ตัวนี้", "กำลัง", "รวมถึง", "สำหรับ", "เป็น", "แบบ", "ด้วยการ",
                               "ก็", "ไว้", "เอาไว้", "รอง", "ทำเป็น", "หรือ", "ข้าง", "พบ"}
_ATTACHED = {"ๆ", "ฯ"}
_COVER_PARTICLES = {"เหรอ", "หรอ", "ไหม", "มั้ย", "หรือเปล่า", "ใช่ไหม", "ครับ", "ค่ะ", "คะ", "นะ",
                    "จ้ะ", "จ้า", "จ๊ะ", "อะ", "อ่ะ", "เอ่อ", "อืม", "อ๋อ", "ฮะ", "เถอะ", "เลย"}
_COVER_LOW_CONTEXT = _COVER_PARTICLES | {"ผม", "ฉัน", "เรา", "หนู", "เขา", "คุณ", "ท่าน", "นี่", "นั่น", "นี้", "นั้น"}
_THAI = re.compile(r"[\u0e01-\u0e5b]")
_CLAUSE_LINKS = _DANGLING | {"แล้ว", "ก็", "ซึ่ง", "ส่วน", "ต่อจากนั้น", "ก่อนจะ", "เนื่องจาก"}
_WEAK_TAILS = _UNFINISHED_END | {"ตัว", "อัน", "ชิ้น", "อย่าง", "สี", "ขนาด", "ฝั่ง", "เรื่อง", "ทำให้"}
_BOUND_MODIFIERS = {"ไม่", "ไม่ได้", "อย่า", "ห้าม", "กำลัง", "เริ่ม", "ค่อย", "เพิ่ง", "ยัง", "เกือบ",
                    "ต้อง", "ควร", "จะ", "อด", "คล้าย", "เหมือน", "ด้วย"}
_PREDICATE_MARKERS = _BOUND_MODIFIERS | {"ดัน", "โดน", "ถูก", "อยาก", "เคย"}
_DEPENDENT_OPENERS = _CLAUSE_LINKS | {"ก่อน", "หลังจาก", "ขณะที่", "ระหว่างที่", "จนกระทั่ง", "ทันทีที่", "ตราบใดที่", "ตั้งแต่"}
_THAI_INTERROGATIVES = {"ใคร", "อะไร", "ไหน", "อย่างไร", "เมื่อไร", "เมื่อไหร่", "เท่าไร", "เท่าไหร่", "ทำไม", "กี่"}
_THAI_QUESTION_ENDINGS = {"นะ", "กัน", "แน่", "ไหม", "มั้ย", "หรอ", "เหรอ", "หรือเปล่า", "หรือไม่", "ครับ", "คะ"}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def spoken_text(script: str) -> str:
    def replace(match: re.Match) -> str:
        label = match.group(1).strip().lower()
        return "" if label in _EMOTIONS else match.group(0)
    clean = _MARKUP.sub(replace, _SSML.sub("", str(script)))
    return re.sub(r"[ \t\r]+", " ", clean).strip()


@lru_cache(maxsize=1)
def _tokenizer():
    from pythainlp.tokenize import word_tokenize
    return word_tokenize


def _tokens(text: str, *, engine: str = "newmm") -> list[tuple[int, int, str]]:
    result = []
    cursor = 0
    for value in _tokenizer()(text, engine=engine, keep_whitespace=True):
        start = text.find(value, cursor)
        if start < 0:
            continue
        end = start + len(value)
        if value.strip():
            result.append((start, end, value))
        cursor = end
    return result


@lru_cache(maxsize=4096)
def _syllables(token: str) -> int:
    if token in _ATTACHED:
        return 1
    if not any(ch.isalnum() for ch in token):
        return 0
    if not _THAI.search(token):
        return 1
    from pythainlp.tokenize import syllable_tokenize
    return max(1, sum(any(ch.isalnum() for ch in part) for part in syllable_tokenize(token, engine="dict")))


@lru_cache(maxsize=4096)
def estimate_syllables(text: str) -> int:
    return sum(_syllables(word) for _, _, word in _tokens(text))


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


def _can_split(before: tuple, after: tuple) -> bool:
    left, right = before[2], after[2]
    if right in _ATTACHED or not any(ch.isalnum() for ch in right):
        return False
    if before[1] == after[0] and re.search(r"[A-Za-z0-9]$", left) and re.match(r"[A-Za-z0-9]", right):
        return False
    if before[1] == after[0] and left == "มา" and right.startswith("พร้อม"):
        return False
    return True


def _word_cut_cost(left: tuple, right: tuple) -> int:
    if left[1] < right[0]:
        return 0
    if left[2] in _BOUND_MODIFIERS or left[2] in _WEAK_TAILS:
        return 5
    if right[2] in _PREDICATE_MARKERS or right[2] in _CLAUSE_LINKS:
        return -1
    return 0


def _readable_quote_lines(
    text: str,
    tokens: list[tuple[int, int, str]],
    measures: dict[str, tuple[int, float]],
    max_lines: int,
) -> tuple[list[str], list[int], int]:
    starts = [tok[0] for tok in tokens]
    ends = [tok[1] for tok in tokens]
    cuts = [
        i for i in range(1, len(tokens))
        if tokens[i - 1][2] not in _UNFINISHED_END and _can_split(tokens[i - 1], tokens[i])
    ]
    for count in range(min(max_lines, len(tokens)), 0, -1):
        best = None
        for dividers in combinations(cuts, count - 1):
            partition = (0, *dividers, len(tokens))
            lines: list[str] = []
            syllables: list[int] = []
            for a, b in zip(partition, partition[1:]):
                line = text[starts[a]:ends[b - 1]]
                amount = estimate_syllables(line)
                width = sum(measures[tok[2]][1] for tok in tokens[a:b]) + (
                    ends[b - 1] - starts[a] - sum(len(tok[2]) for tok in tokens[a:b])
                ) * 0.32
                minimum = 1 if count == 1 else 2
                if not minimum <= amount <= MAX_COVER_SYLLABLES or width > _LINE_WIDTH_LIMIT or len(line) > 44:
                    break
                lines.append(line)
                syllables.append(amount)
            if len(lines) != count:
                continue
            break_cost = sum(_word_cut_cost(tokens[i - 1], tokens[i]) for i in dividers)
            widths = [len(line) for line in lines]
            cost = (break_cost, max(syllables) - min(syllables), max(widths) - min(widths), max(widths))
            if best is None or cost < best[0]:
                best = (cost, lines, syllables)
        if best:
            return best[1], best[2], best[0][0]
    return [], [], 0


def _score(text: str, natural: bool) -> tuple[int, list[str]]:
    score = 3 if natural else 0
    reasons = ["complete_phrase"] if natural else ["spoken_word_span"]
    rules = [
        ("question", 8, r"ทำไม|รู้ไหม|รู้หรือไม่|เคยไหม|เหรอ|หรือเปล่า|ใช่ไหม|[?？]"),
        ("problem_or_warning", 5, r"ปัญหา|พลาด|ระวัง|อย่า(?!ง)|เสียเงิน|เจ็บ"),
        ("useful_payoff", 6, r"เคล็ดลับ|วิธี|ไม่ต้อง|ประหยัด|ง่าย|แค่|ทำได้|เปลี่ยน|แซ่บ|เข้ม|ฉ่ำ|กรอบ"),
        ("specific_detail", 2, r"[0-9๐-๙]|คูณสอง|x2"),
    ]
    for name, points, pattern in rules:
        if re.search(pattern, text, re.I):
            score += points
            reasons.append(name)
    if 10 <= len(text) <= 64:
        score += 2
        reasons.append("readable_length")
    if re.match(r"^(?:สวัสดี|เอ่อ|วันนี้เราจะ)", text, re.I):
        score -= 7
        reasons.append("intro_penalty")
    return score, reasons


def choose_spoken_hooks(script: str, *, max_lines: int = 3) -> dict[str, Any]:
    """Select top non-overlapping extractive cover hooks from Thai narration script."""
    text = spoken_text(script)
    tokens = _tokens(text)
    if not tokens:
        return {"selected_hook": None, "hook_candidates": []}

    measures = {word: (estimate_syllables(word), _text_width_em(word)) for _, _, word in tokens}
    budget = min(max_lines * MAX_COVER_SYLLABLES, 18)

    natural_starts = {0}
    natural_ends = {len(text)}
    for m in re.finditer(r"[.!?！？\n]+", text):
        natural_starts.add(m.end())
        natural_ends.add(m.start())
    for prev, cur in zip(tokens, tokens[1:]):
        if prev[1] < cur[0] and _can_split(prev, cur):
            natural_starts.add(cur[0])
            natural_ends.add(prev[1])

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, (start, _, _) in enumerate(tokens):
        if idx and tokens[idx - 1][2] in _NEGATION:
            continue
        if idx and not _can_split(tokens[idx - 1], tokens[idx]):
            continue
        count = 0
        for last, (_, stop, value) in enumerate(tokens[idx:idx + 35], idx):
            if stop - start > 72:
                break
            count += measures[value][0]
            if count > budget:
                break
            if value in _UNFINISHED_END:
                continue
            if last + 1 < len(tokens) and not _can_split(tokens[last], tokens[last + 1]):
                continue
            quote = text[start:stop].strip()
            if len(quote) < 6 or quote in seen or unicodedata.category(quote[0]).startswith("M"):
                continue
            line_tokens = tokens[idx:last + 1]
            lines, syls, break_cost = _readable_quote_lines(text, line_tokens, measures, max_lines)
            if not lines:
                continue
            seen.add(quote)
            complete = start in natural_starts and stop in natural_ends
            score, reasons = _score(quote, complete)
            score += 2 * (start in natural_starts) + 3 * (stop in natural_ends) - max(0, break_cost)
            words = [w for _, _, w in line_tokens if measures[w][0]]
            if words and all(w in _COVER_LOW_CONTEXT for w in words):
                score -= 24
            if words and words[0] in _DEPENDENT_OPENERS:
                score -= 5
            if words and words[-1] in _WEAK_TAILS:
                score -= 4
            candidates.append({
                "text": quote,
                "lines": lines,
                "char_start": start,
                "char_end": stop,
                "score": score,
                "reasons": reasons,
                "line_syllables_estimated": syls,
            })

    candidates.sort(key=lambda r: (-r["score"], -len(r["lines"]), abs(len(r["text"]) - 32), r["char_start"]))
    selected: list[dict[str, Any]] = []
    for cand in candidates:
        if any(
            max(0, min(cand["char_end"], old["char_end"]) - max(cand["char_start"], old["char_start"]))
            / max(1, min(len(cand["text"]), len(old["text"]))) > 0.55
            for old in selected
        ):
            continue
        selected.append(cand)
        if len(selected) == 3:
            break

    return {
        "selected_hook": selected[0] if selected else None,
        "hook_candidates": selected,
    }
