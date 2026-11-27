"""faster-whisper timing oracle and the zero-drift dual-track `_TimeMap` sequence mapper."""
from __future__ import annotations

import bisect
import math
import os
import re
from pathlib import Path
from typing import Any

from ..config import load_env_files
from ..media import media_duration


_WHISPER_CACHE: dict[tuple[str, str, str], Any] = {}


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
