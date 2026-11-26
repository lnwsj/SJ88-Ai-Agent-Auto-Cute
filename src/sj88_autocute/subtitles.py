"""Timed Thai subtitles ported from Voice8 `app/subtitle_routes.py` + `app/subtitle_layout.py`.

Uses `faster-whisper` as a speech-rate timing oracle (`_TimeMap`) so the exact Thai script sent
to Google TTS 3.8 is projected onto real spoken timestamps with zero ASR spelling errors.
"""
from __future__ import annotations

import bisect
import math
import os
from pathlib import Path
import re
import unicodedata
import uuid
from typing import Any

from .config import detect_thai_font, find_tool, load_env_files
from .media import has_encoder, media_duration, run_subprocess

MIN_CUE_SEC = 0.35
MAX_WORDS_WORDSUB = 3
SIDE_MARGIN = 0.06

# Ported from Voice8 EXTRA_WORDS + food/e-commerce vocabulary so Thai tokenizer never splits compounds awkwardly
EXTRA_WORDS = {
    "โซล่าเซลล์", "โซลาร์เซลล์", "โซล่า", "โซลาร์", "สปอร์ตไลท์", "สปอตไลท์", "ไฟสปอร์ตไลท์",
    "แอลอีดี", "ไอพี", "ยูเอสบี", "บลูทูธ", "ไวไฟ", "ไร้สาย", "พาวเวอร์แบงค์", "สมาร์ทโฟน",
    "แบตเตอรี่", "ทัชสกรีน", "เซ็นเซอร์", "รีโมท", "ไอโฟน", "แอนดรอยด์", "เอียร์บัด", "ไมโครโฟน",
    "ลำโพง", "หูฟัง", "กันน้ำ", "กันฝุ่น", "กันกระแทก", "ชาร์จเร็ว", "ไทป์ซี", "แอมป์", "วัตต์",
    "โวลต์", "มิลลิแอมป์", "ไฮไลท์", "โปรโมชั่น", "ออนไลน์", "ไลฟ์สด", "ช้อปปี้", "ลาซาด้า", "ติ๊กต็อก",
    "เพียวฟู้ดส์", "ซอสเคลือบไก่", "ซอสเคลือบ", "สูตรเผ็ด", "คูณสอง", "ไก่ทอด", "บะหมี่", "มาม่า", "เกาหลี", "ซอสเกาหลี",
    "เผ็ดจี๊ด", "จัดเต็ม", "กลมกล่อม", "ทำง่าย", "แค่คลุก", "ต้องลอง", "ห้ามพลาด", "สายแซ่บ",
    "เต็มรส", "จัดจ้าน", "สะใจ", "อร่อยฟิน", "หอมฉ่ำ", "ฟินสุดๆ", "น่ากิน", "เข้มข้น", "กรอบนอกนุ่มใน",
}

# Thai connectors / prepositions that must NOT be left dangling at the end of a WordSub cue
_DANGLING_TAIL_WORDS = frozenset({
    "แค่", "หรือ", "ก็", "กับ", "ของ", "ที่", "ใน", "จาก", "เพื่อ", "และ", "แต่", "ว่า",
    "เป็น", "จะ", "ต้อง", "ไม่", "ให้", "คือ", "ถ้า", "เมื่อ", "จน", "แบบ", "เอา",
    "ความ", "การ", "ผู้", "นัก",
})
# Short Thai suffixes/intensifiers that should stay glued to the preceding token rather than starting a new cue
_ATTACH_PREV_WORDS = frozenset({
    "จี๊ด", "เต็ม", "เลย", "นะ", "คะ", "ค่ะ", "ครับ", "น้า", "มาก", "สุด", "จริง", "สุดๆ",
})
# Built-in commercial power words for automatic keyword pop-highlighting
_POWER_KEYWORDS = frozenset({
    "เผ็ด", "เผ็ดจี๊ด", "จัดเต็ม", "ฉ่ำ", "หอมฉ่ำ", "อร่อย", "อร่อยฟิน", "ฟิน", "ทำง่าย", "แค่คลุก",
    "ต้องลอง", "ห้ามพลาด", "คุ้ม", "เด็ด", "แซ่บ", "สายแซ่บ", "ฟรี", "ลด", "โปร", "ใหม่", "แท้", "ดีจริง",
})

SUBTITLE_STYLES: dict[str, dict[str, Any]] = {
    "default": {"name": "ขาวขอบดำ", "text": "#FFFFFF", "outline": "#000000", "back": "#000000", "back_a": 0, "ol": 3, "sh": 1, "bold": 1},
    "yellow_pop": {"name": "เหลือง TikTok", "text": "#FFE84D", "outline": "#111111", "back": "#000000", "back_a": 0, "ol": 5, "sh": 2, "bold": 1, "size": 4},
    "box": {"name": "กล่องดำ", "text": "#FFFFFF", "outline": "#111827", "back": "#000000", "back_a": 78, "ol": 2, "sh": 0, "bold": 1, "box": 1},
    "neon": {"name": "นีออน", "text": "#7DF9FF", "outline": "#0057FF", "back": "#050B2E", "back_a": 12, "ol": 4, "sh": 3, "bold": 1},
    "orange_sale": {"name": "ส้มขายของ", "text": "#FFB703", "outline": "#7C2D12", "back": "#1F0700", "back_a": 12, "ol": 5, "sh": 2, "bold": 1, "size": 4},
    "comic_burst": {"name": "การ์ตูน", "text": "#FFFFFF", "outline": "#FF3D00", "back": "#000000", "back_a": 0, "ol": 6, "sh": 2, "bold": 1, "size": 6},
    "white_shadow": {"name": "ขาวเงา", "text": "#FFFFFF", "outline": "#1F2937", "back": "#000000", "back_a": 0, "ol": 2, "sh": 4, "bold": 1},
    "karaoke": {"name": "คาราโอเกะ", "text": "#FFE84D", "second": "#FFFFFF", "outline": "#111111", "back": "#000000", "back_a": 12, "ol": 5, "sh": 2, "bold": 1, "size": 3, "kf": 1},
}

_TOKENIZER = None
_WHISPER_CACHE: dict[tuple[str, str, str], Any] = {}


def _tokenize(text: str) -> list[str]:
    global _TOKENIZER
    try:
        if _TOKENIZER is None:
            from pythainlp.corpus.common import thai_words
            from pythainlp.tokenize import Tokenizer
            _TOKENIZER = Tokenizer(custom_dict=set(thai_words()) | EXTRA_WORDS, engine="newmm")
        return [t for t in _TOKENIZER.word_tokenize(text) if t.strip()]
    except Exception:
        return [text[i:i + 6] for i in range(0, len(text), 6)]


def _load_whisper(model_name: str, device: str) -> tuple[Any, str, str]:
    from faster_whisper import WhisperModel

    dev = device.strip().lower()
    if dev == "auto":
        try:
            import torch
            dev = "cuda" if torch.cuda.is_available() else "cpu"
        except Exception:
            dev = "cpu"
    compute_type = "float16" if dev == "cuda" else "int8"
    key = (model_name, dev, compute_type)
    if key not in _WHISPER_CACHE:
        try:
            _WHISPER_CACHE[key] = WhisperModel(model_name, device=dev, compute_type=compute_type)
        except Exception:
            if dev == "cuda":
                dev, compute_type = "cpu", "int8"
                key = (model_name, dev, compute_type)
                if key not in _WHISPER_CACHE:
                    _WHISPER_CACHE[key] = WhisperModel(model_name, device=dev, compute_type=compute_type)
            else:
                raise
    return _WHISPER_CACHE[key], dev, compute_type


def reassemble_thai_asr(anchors: list[tuple[float, float, str]], mode: str) -> str:
    """Reassemble Whisper Thai anchors without inserting spaces between Thai characters (Voice8 auto_routes._original_script)."""
    script = ""
    for _s, _e, raw in anchors:
        text = str(raw).strip()
        if not text:
            continue
        if script and (mode.endswith("segments") or (re.search(r"[A-Za-z0-9]$", script) and re.match(r"[A-Za-z0-9]", text))):
            script += " "
        script += text
    return script.strip()


def anchors_from_audio(
    wav_path: Path,
    script: str,
    *,
    whisper_model: str = "",
    whisper_device: str = "",
    language: str = "th",
) -> tuple[list[tuple[float, float, str]], str, dict[str, Any]]:
    """Run faster-whisper as a multi-language timing oracle; returns (anchors, mode, metadata including asr_text)."""
    load_env_files()
    model_name = (whisper_model or os.environ.get("AUTOCUTE_WHISPER_MODEL") or "small").strip()
    device = (whisper_device or os.environ.get("AUTOCUTE_WHISPER_DEVICE") or "auto").strip()
    lang_code = (language or "th").strip().lower() or None

    try:
        model, actual_dev, compute_type = _load_whisper(model_name, device)
        segments, _info = model.transcribe(
            str(wav_path), language=lang_code, word_timestamps=True, vad_filter=True, beam_size=1,
        )
        words: list[tuple[float, float, str]] = []
        segs: list[tuple[float, float, str]] = []
        for seg in segments:
            seg_text = re.sub(r"\s+", "", seg.text or "")
            if seg_text:
                segs.append((float(seg.start), float(seg.end), seg_text))
            for w in (seg.words or []):
                wt = re.sub(r"\s+", "", w.word or "")
                if wt and w.end > w.start:
                    words.append((float(w.start), float(w.end), wt))
        if words:
            asr_text = reassemble_thai_asr(words, "whisper_words")
            return words, "whisper_words", {
                "model": model_name, "device": actual_dev, "compute_type": compute_type, "asr_text": asr_text,
            }
        if segs:
            asr_text = reassemble_thai_asr(segs, "whisper_segments")
            return segs, "whisper_segments", {
                "model": model_name, "device": actual_dev, "compute_type": compute_type, "asr_text": asr_text,
            }
    except Exception as exc:
        fallback_reason = f"{type(exc).__name__}: {exc}"
    else:
        fallback_reason = "no_whisper_segments"

    # Proportional fallback over the actual WAV duration (still cleanly timed with PyThaiNLP)
    dur = max(1.0, media_duration(wav_path))
    clean = re.sub(r"\s+", "", script)
    return [(0.08, max(0.5, dur - 0.12), clean or " ")], "proportional_fallback", {
        "fallback_reason": fallback_reason, "asr_text": "",
    }


class _TimeMap:
    """Dual-track piecewise-monotonic mapper: display_script -> tts_script -> Whisper ASR timestamps.

    Using exact `SequenceMatcher` opcodes eliminates timing drift whenever normalized tokens
    (e.g. `500 ml` -> `ห้าร้อยมิลลิลิตร`, `X2` -> `คูณสอง`, dates, brands) have different lengths
    from on-screen display text, locking every unchanged Thai syllable onto its real spoken timestamp.
    """

    @staticmethod
    def _build_char_map(src: str, dst: str) -> list[float]:
        """Map each character boundary 0..len(src) monotonically into 0..len(dst)."""
        from difflib import SequenceMatcher

        n = len(src)
        m = len(dst)
        if n == 0:
            return [0.0]
        if m == 0:
            return [0.0] * (n + 1)
        if src == dst:
            return [float(i) for i in range(n + 1)]

        out = [0.0] * (n + 1)
        sm = SequenceMatcher(None, src.lower(), dst.lower(), autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1 + 1):
                    out[i1 + k] = float(j1 + k)
            elif i2 > i1:
                span_s = i2 - i1
                span_d = j2 - j1
                for k in range(span_s + 1):
                    out[i1 + k] = j1 + (span_d * k / span_s)
            else:
                out[i1] = float(j2)
        out[n] = float(m)
        # Guarantee strict non-decreasing monotonicity
        for idx in range(1, n + 1):
            if out[idx] < out[idx - 1]:
                out[idx] = out[idx - 1]
        return out

    def __init__(
        self,
        anchors: list[tuple[float, float, str]],
        script_chars: int,
        *,
        display_clean: str = "",
        tts_clean: str = "",
    ):
        self.anchors = anchors
        self.cum = [0]
        asr_parts: list[str] = []
        for _s, _e, t in anchors:
            self.cum.append(self.cum[-1] + len(t))
            asr_parts.append(t)
        self.total_asr = self.cum[-1] or 1
        self.scale = self.total_asr / max(1, script_chars)

        asr_clean = "".join(asr_parts)
        self._display_to_asr: list[float] | None = None
        if display_clean and asr_clean and len(asr_clean) >= 4:
            if tts_clean and tts_clean != display_clean:
                d2t = self._build_char_map(display_clean, tts_clean)
                t2a = self._build_char_map(tts_clean, asr_clean)
                composed: list[float] = []
                max_t = len(t2a) - 1
                for pos_t in d2t:
                    lo = max(0, min(max_t, int(math.floor(pos_t))))
                    hi = max(0, min(max_t, lo + 1))
                    frac = pos_t - lo
                    composed.append(t2a[lo] + frac * (t2a[hi] - t2a[lo]))
                self._display_to_asr = composed
            else:
                self._display_to_asr = self._build_char_map(display_clean, asr_clean)

    def t(self, offset: int) -> float:
        if self._display_to_asr is not None:
            idx = max(0, min(len(self._display_to_asr) - 1, int(offset)))
            a = min(float(self.total_asr), max(0.0, self._display_to_asr[idx]))
        else:
            a = min(float(self.total_asr), max(0.0, offset * self.scale))
        i = min(len(self.anchors) - 1, max(0, bisect.bisect_right(self.cum, a) - 1))
        start, end, text = self.anchors[i]
        span = max(1, len(text))
        frac = (a - self.cum[i]) / span
        return start + max(0.0, min(1.0, frac)) * (end - start)


def build_lines(script: str, max_chars: int, *, wordsub: bool = False) -> list[list[tuple[str, int, int, bool]]]:
    """Thai phrase-aware caption splitting (ported from Voice8 subtitle_routes.build_lines)."""
    max_chars = max(6, int(max_chars))
    phrases = [p for p in re.split(r"\s+|(?<=[,.!?;:…])", script) if p and p.strip()]
    lines: list[list[tuple[str, int, int, bool]]] = []
    offset = 0

    for phrase in phrases:
        toks: list[tuple[str, int, int]] = []
        for w in _tokenize(phrase):
            toks.append((w, offset, offset + len(w)))
            offset += len(w)
        if not toks:
            continue
        if wordsub:
            lines.append([(w, a, b, i == 0) for i, (w, a, b) in enumerate(toks)])
            continue
        total = sum(len(w) for w, _a, _b in toks)
        if total <= max_chars:
            lines.append([(w, a, b, i == 0) for i, (w, a, b) in enumerate(toks)])
            continue
        if len(toks) < 2:
            solo, start, _ = toks[0]
            for k in range(0, len(solo), max_chars):
                piece = solo[k:k + max_chars]
                lines.append([(piece, start + k, start + k + len(piece), k == 0)])
            continue

        parts = -(-total // max_chars)
        cum = [0]
        for w, _a, _b in toks:
            cum.append(cum[-1] + len(w))

        def cost(i: int, target: float) -> float:
            frag = len(toks[i - 1][0]) <= 2 or len(toks[i][0]) <= 2
            return abs(cum[i] - target) + (4.0 if frag else 0.0)

        cuts = [0]
        for j in range(1, parts):
            target = total * j / parts
            idx = min(range(1, len(toks)), key=lambda i: cost(i, target))
            if idx > cuts[-1]:
                cuts.append(idx)
        cuts.append(len(toks))
        for ci, (lo, hi) in enumerate(zip(cuts, cuts[1:])):
            chunk = toks[lo:hi]
            if chunk:
                lines.append([(w, a, b, ci == 0 and i == 0) for i, (w, a, b) in enumerate(chunk)])

    if wordsub:
        raw_tokens = [word for phrase in lines for word in phrase]
        # Step 1: Attach trailing punctuation / Thai repetition marks (ๆ, ฯ) to the preceding token
        merged_tokens: list[tuple[str, int, int, bool]] = []
        for w, a, b, starts_phrase in raw_tokens:
            is_attachable = (
                w in {"ๆ", "ฯ", "!", "?", ".", ",", "…", "！", "？"}
                or all(unicodedata.category(ch).startswith("P") for ch in w)
            )
            if merged_tokens and is_attachable:
                pw, pa, _pb, p_phrase = merged_tokens[-1]
                joiner = " " if (w == "ๆ" and starts_phrase) else ""
                merged_tokens[-1] = (pw + joiner + w, pa, b, p_phrase)
            else:
                merged_tokens.append((w, a, b, starts_phrase))

        # Step 2: Clause-Aware Thai WordSub Chunker (2..4 words)
        # Avoids splitting compound phrases & prevents dangling connectors (`แค่`, `หรือ`, `ก็`, `กับ`) at cue end!
        chunks: list[list[tuple[str, int, int, bool]]] = []
        cur: list[tuple[str, int, int, bool]] = []
        for tok in merged_tokens:
            w, _a, _b, starts_phrase = tok
            w_clean = re.sub(r"[!?,.;:…]+$", "", w).strip()
            cur_chars = sum(len(t[0]) for t in cur)

            if not cur:
                cur.append(tok)
                continue

            # Pull short intensifier/particle suffixes into current chunk if <= 4 tokens & fits nicely
            if w_clean in _ATTACH_PREV_WORDS and len(cur) <= MAX_WORDS_WORDSUB and cur_chars + len(w) <= max_chars + 4:
                cur.append(tok)
                continue

            # Prefer breaking on a natural phrase boundary once we already have >= 2 words
            should_break = False
            if len(cur) >= MAX_WORDS_WORDSUB:
                should_break = True
            elif starts_phrase and len(cur) >= 2 and cur_chars >= 7:
                should_break = True
            elif cur_chars + len(w) > max_chars and len(cur) >= 2:
                should_break = True

            if should_break:
                # Never leave a dangling connector (`แค่`, `หรือ`, `ก็`, `กับ`...) at the end of a cue
                last_clean = re.sub(r"[!?,.;:…]+$", "", cur[-1][0]).strip()
                if len(cur) >= 2 and last_clean in _DANGLING_TAIL_WORDS:
                    carry = cur.pop()
                    chunks.append(cur)
                    cur = [carry, tok]
                else:
                    chunks.append(cur)
                    cur = [tok]
            else:
                cur.append(tok)

        if cur:
            # Merge a tiny trailing 1-word orphan into previous cue if it fits cleanly
            if len(cur) == 1 and chunks and len(chunks[-1]) < 4 and sum(len(t[0]) for t in chunks[-1]) + len(cur[0][0]) <= max_chars + 4:
                chunks[-1].append(cur[0])
            else:
                chunks.append(cur)
        return chunks

    merged: list[list[tuple[str, int, int, bool]]] = []
    for line in lines:
        ln = sum(len(w) for w, *_r in line)
        if merged:
            prev_len = sum(len(w) for w, *_r in merged[-1])
            if ln < max_chars * 0.4 and prev_len + ln + 1 <= max_chars:
                merged[-1].extend(line)
                continue
        merged.append(line)
    return merged


def _render_line(words: list[dict[str, Any]]) -> str:
    out: list[str] = []
    for i, w in enumerate(words):
        if i and w.get("phrase"):
            out.append(" ")
        out.append(w["text"])
    return "".join(out)


def build_cues(
    script: str,
    anchors: list[tuple[float, float, str]],
    max_chars: int,
    *,
    wordsub: bool = False,
    tts_script: str = "",
) -> list[dict[str, Any]]:
    clean = re.sub(r"\s+", "", script)
    tts_clean = re.sub(r"\s+", "", tts_script) if tts_script else ""
    tmap = _TimeMap(anchors, len(clean), display_clean=clean, tts_clean=tts_clean)
    cues: list[dict[str, Any]] = []
    for line in build_lines(script, max_chars, wordsub=wordsub):
        words = [{"text": w, "start": tmap.t(a), "end": tmap.t(b), "phrase": nf} for w, a, b, nf in line]
        start, end = words[0]["start"], words[-1]["end"]
        if wordsub and end <= start:
            continue
        cues.append({
            "text": _render_line(words),
            "start": start,
            "end": end if wordsub else max(end, start + MIN_CUE_SEC),
            "words": words,
        })
    if wordsub:
        return cues

    for i, cue in enumerate(cues):
        if i:
            cue["start"] = max(cue["start"], cues[i - 1]["end"] + 0.02)
        cue["end"] = max(cue["end"], cue["start"] + MIN_CUE_SEC)
        if i + 1 < len(cues):
            cue["end"] = min(cue["end"], max(cue["start"] + MIN_CUE_SEC, cues[i + 1]["start"] - 0.02))
    return cues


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
    if low in extra_keywords or clean in _POWER_KEYWORDS:
        return True
    if re.search(r"(?:[x×]\s*\d+|\d+\s*%|\d+\s*(?:ml|g|kg|บาท)|[A-Z]{2,})", clean):
        return True
    return any(kw in low for kw in extra_keywords if len(kw) >= 3)


def write_ass(
    cues: list[dict[str, Any]],
    path: Path,
    *,
    width: int,
    height: int,
    style_id: str = "karaoke",
    position_percent: int = 82,
    font_size: int = 0,
    font_family: str = "",
    font_ttf: Path | None = None,
    platform: str = "clean",
    animate: bool = True,
    text_anim: str = "slide_alt",
    anim_speed: str = "normal",
    highlight_keywords: str | list[str] | None = "auto",
) -> dict[str, Any]:
    from .platform_safe import get_platform_profile
    from .text_anim import build_animated_dialogues, normalize_text_anim

    eff_anim = "none" if not animate else normalize_text_anim(text_anim, fallback="slide_alt")

    st = SUBTITLE_STYLES.get(style_id, SUBTITLE_STYLES["yellow_pop"])
    prof = get_platform_profile(platform)
    if font_size > 0:
        resolved_size = max(18, min(180, int(font_size)))
    else:
        base_size = int(round(min(width, height) * 0.095))
        resolved_size = max(24, min(180, base_size + int(st.get("size", 0))))

    if not font_family:
        font_family, _, detected_ttf = detect_thai_font()
        font_ttf = font_ttf or detected_ttf

    scaled_ol = max(int(st["ol"]), round(resolved_size * 0.058))
    scaled_sh = max(int(st["sh"]), round(resolved_size * 0.022)) if st["sh"] > 0 else 0

    y = int(round(height * max(5, min(95, position_percent)) / 100))
    fitter = CaptionWidthFitter(
        width, height, font_ttf, resolved_size,
        outline=scaled_ol, shadow=scaled_sh,
        left_margin_ratio=float(prof["sub_left_margin_ratio"]),
        right_margin_ratio=float(prof["sub_right_margin_ratio"]),
    )

    # Keyword pop-highlight setup (`off` disables; `auto` or list enables vibrant accent emphasis)
    hl_enabled = bool(highlight_keywords) and str(highlight_keywords).strip().lower() not in {"off", "none", "false"}
    extra_kw: set[str] = set()
    if isinstance(highlight_keywords, list):
        extra_kw = {str(k).strip().lower() for k in highlight_keywords if str(k).strip()}
    elif isinstance(highlight_keywords, str) and highlight_keywords.strip().lower() not in {"auto", "on", "true", "off", "none", "false"}:
        extra_kw = {k.strip().lower() for k in highlight_keywords.split(",") if k.strip()}
    hl_hex = "#FF4D4D" if style_id in {"karaoke", "yellow_pop", "orange_sale"} else "#FFE84D"
    hl_ass = _ass_color(hl_hex)
    base_ass = _ass_color(st["text"])

    rows = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: Default,"
        f"{font_family},{resolved_size},{_ass_color(st['text'])},{_ass_color(st.get('second', st['text']))},"
        f"{_ass_color(st['outline'])},{_ass_color(st['back'], st['back_a'])},"
        f"{st.get('bold', 1)},0,0,0,100,100,0,0,{3 if st.get('box') else 1},{scaled_ol},{scaled_sh},5,20,20,0,1",
        "",
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]

    has_bilingual = any(bool(c.get("secondary_text")) for c in cues)
    sec_size = max(24, round(resolved_size * 0.50))
    sec_fitter = CaptionWidthFitter(
        width, height, font_ttf, sec_size,
        outline=3, shadow=1,
        left_margin_ratio=float(prof["sub_left_margin_ratio"]),
        right_margin_ratio=float(prof["sub_right_margin_ratio"]),
    ) if has_bilingual else None
    primary_y = (y - round(sec_size * 0.56)) if has_bilingual else y
    highlighted_words_count = 0

    for cue_idx, cue in enumerate(cues):
        words_list = cue.get("words") or []
        static_pieces: list[str] = []
        if hl_enabled and words_list:
            for i, w in enumerate(words_list):
                if i and w.get("phrase"):
                    static_pieces.append(" ")
                esc = _ass_escape(w["text"])
                if _is_highlight_word(w["text"], extra_kw):
                    static_pieces.append(rf"{{\1c{hl_ass}}}{esc}{{\1c{base_ass}}}")
                else:
                    static_pieces.append(esc)
            exit_text = "".join(static_pieces)
        else:
            exit_text = _ass_escape(cue["text"])

        if st.get("kf") and words_list:
            pieces: list[str] = []
            for i, w in enumerate(words_list):
                cs = max(1, int(round((w["end"] - w["start"]) * 100)))
                if i and w.get("phrase"):
                    pieces.append(" ")
                esc = _ass_escape(w["text"])
                if hl_enabled and _is_highlight_word(w["text"], extra_kw):
                    highlighted_words_count += 1
                    pieces.append(rf"{{\kf{cs}\1c{hl_ass}}}{esc}{{\1c{base_ass}}}")
                else:
                    pieces.append(rf"{{\kf{cs}}}{esc}")
            enter_text = "".join(pieces)
        elif hl_enabled and words_list:
            for w in words_list:
                if _is_highlight_word(w["text"], extra_kw):
                    highlighted_words_count += 1
            enter_text = exit_text
        else:
            enter_text = exit_text

        line_x, line_y, fit_tags = fitter.fit(cue["text"], primary_y)
        rows.extend(build_animated_dialogues(
            layer=0,
            start=float(cue["start"]),
            end=float(cue["end"]),
            x=line_x,
            y=line_y,
            align=5,
            width=width,
            height=height,
            base_tags=fit_tags,
            enter_text=enter_text,
            exit_text=exit_text,
            preset=eff_anim,
            role="subtitle",
            item_index=cue_idx,
            speed=anim_speed,
            is_shape=False,
        ))
        sec_text = str(cue.get("secondary_text") or "").strip()
        if sec_text and sec_fitter is not None:
            sx, sy, s_fit = sec_fitter.fit(sec_text, line_y + round(resolved_size * 0.80))
            sec_esc = _ass_escape(sec_text)
            rows.extend(build_animated_dialogues(
                layer=0,
                start=float(cue["start"]),
                end=float(cue["end"]),
                x=sx,
                y=sy,
                align=5,
                width=width,
                height=height,
                base_tags=rf"{s_fit}\b1\bord3.2\shad1\1c&HFFFFFF&\3c&H101010&",
                enter_text=sec_esc,
                exit_text=sec_esc,
                preset=eff_anim,
                role="subtitle",
                item_index=cue_idx,
                speed=anim_speed,
                is_shape=False,
            ))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return {
        "font": font_family,
        "font_size": resolved_size,
        "style": style_id,
        "platform": platform,
        "position_percent": position_percent,
        "bilingual": has_bilingual,
        "highlighted_keywords": highlighted_words_count,
        "text_anim": eff_anim,
        "anim_speed": anim_speed,
        "cues": len(cues),
    }


def write_srt(cues: list[dict[str, Any]], path: Path) -> None:
    rows: list[str] = []
    for i, cue in enumerate(cues, 1):
        lines = [str(i), f"{_srt_time(cue['start'])} --> {_srt_time(cue['end'])}", cue["text"]]
        if cue.get("secondary_text"):
            lines.append(str(cue["secondary_text"]))
        lines.append("")
        rows.extend(lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows), encoding="utf-8")


def _filter_path(p: Path) -> str:
    return str(p.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def burn_ass_to_mp4(
    src_mp4: Path,
    ass_path: Path,
    out_mp4: Path,
    *,
    fonts_dir: Path,
) -> str:
    """Burn ASS subtitles/cover/callouts into MP4 using h264_nvenc with libx264 fallback."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_name(f".{out_mp4.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")
    vf = f"ass='{_filter_path(ass_path)}':fontsdir='{_filter_path(fonts_dir)}'"
    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    ffmpeg = find_tool("ffmpeg")
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            enc_args = (
                ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19", "-b:v", "0"]
                if enc == "h264_nvenc"
                else ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]
            )
            res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(src_mp4), "-vf", vf, *enc_args,
                "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(tmp),
            ], timeout=900)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                os.replace(tmp, out_mp4)
                return enc
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-600:]
        raise RuntimeError(f"เผาซับ/ปกลงวิดีโอไม่สำเร็จ: {last_err}")
    finally:
        tmp.unlink(missing_ok=True)
