"""Cross-language video dubbing (`translate`) and Bilingual Dual-Line Subtitles (`--bilingual-sub`)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import ApiKeyRing, vision_model
from .vision_script import CHARS_PER_SEC, _call_gemini_generate, _parse_json

LANGUAGE_PROFILES: dict[str, dict[str, str]] = {
    "th": {
        "name": "Thai",
        "thai_label": "ภาษาไทย",
        "tts_preamble": "Natural contemporary Central Thai speech with clear Thai tones.",
        "whisper_code": "th",
    },
    "en": {
        "name": "English",
        "thai_label": "ภาษาอังกฤษ",
        "tts_preamble": "Natural contemporary American English short-form creator voice.",
        "whisper_code": "en",
    },
    "zh": {
        "name": "Mandarin Chinese",
        "thai_label": "ภาษาจีนกลาง",
        "tts_preamble": "Natural contemporary Mandarin Chinese short-form creator voice.",
        "whisper_code": "zh",
    },
    "ja": {
        "name": "Japanese",
        "thai_label": "ภาษาญี่ปุ่น",
        "tts_preamble": "Natural lively Tokyo Japanese short-form creator voice.",
        "whisper_code": "ja",
    },
    "ko": {
        "name": "Korean",
        "thai_label": "ภาษาเกาหลี",
        "tts_preamble": "Natural bright Seoul Korean short-form creator voice.",
        "whisper_code": "ko",
    },
    "vi": {
        "name": "Vietnamese",
        "thai_label": "ภาษาเวียดนาม",
        "tts_preamble": "Natural contemporary Vietnamese short-form creator voice.",
        "whisper_code": "vi",
    },
    "id": {
        "name": "Indonesian",
        "thai_label": "ภาษาอินโดนีเซีย",
        "tts_preamble": "Natural upbeat Indonesian short-form creator voice.",
        "whisper_code": "id",
    },
}


def get_language_profile(code: str | None) -> dict[str, str]:
    key = (code or "th").strip().lower()
    return LANGUAGE_PROFILES.get(key, LANGUAGE_PROFILES["th"])


def transcribe_source_speech(
    media_path: Path,
    *,
    source_lang: str = "",
    whisper_model: str = "",
    whisper_device: str = "",
) -> dict[str, Any]:
    """Transcribe source audio in any language (or auto-detect) using local faster-whisper."""
    import os
    from .config import load_env_files
    from .subtitles import _load_whisper

    load_env_files()
    model_name = (whisper_model or os.environ.get("AUTOCUTE_WHISPER_MODEL") or "small").strip()
    device = (whisper_device or os.environ.get("AUTOCUTE_WHISPER_DEVICE") or "auto").strip()
    model, dev, ctype = _load_whisper(model_name, device)
    lang_arg = source_lang.strip().lower() or None
    segments, info = model.transcribe(str(media_path), language=lang_arg, vad_filter=True, beam_size=2)
    texts = [s.text.strip() for s in segments if (s.text or "").strip()]
    return {
        "text": " ".join(texts).strip(),
        "detected_language": getattr(info, "language", lang_arg or "unknown"),
        "language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 3),
        "model": model_name,
        "device": dev,
        "compute_type": ctype,
    }


def translate_and_adapt_script(
    source_text: str,
    *,
    target_lang: str = "th",
    duration: float = 15.0,
    tone: str = "รีวิวสินค้าสดใส เป็นกันเอง น่าลอง",
    note: str = "",
    key_ring: ApiKeyRing | None = None,
) -> dict[str, Any]:
    """Translate & localize a foreign transcript into natural short-form review copy + cover lines + social pack."""
    ring = key_ring or ApiKeyRing()
    prof = get_language_profile(target_lang)
    max_chars = max(65, int(max(4.0, float(duration)) * (CHARS_PER_SEC if target_lang == "th" else 13.5) * 0.90))
    extra = f"\nAdditional verified product note: {note.strip()}" if note.strip() else ""
    prompt = f"""Translate and naturally localize this short-form product/review transcript into {prof['name']} ({target_lang}) for a {round(duration, 1)}-second TikTok/Reels voiceover.

Original transcript:
\"\"\"{source_text.strip()}\"\"\"

Rules:
- Tone: {tone}
- Keep spoken length <= {max_chars} characters so it fits cleanly inside {round(duration, 1)}s.
- Sound like a native creator talking directly to viewers (NOT robotic literal translation).
- Never invent prices, discounts, or unverified claims.{extra}

Return strict JSON only:
{{
  "product_name": "Product name in {prof['name']}",
  "script": "Localized voiceover script in {prof['name']}",
  "cover_lines": ["Short hook line 1", "Key benefit line 2", "Punchy line 3"],
  "social_pack": {{
    "tiktok_caption": "Short ready-to-post caption",
    "reels_caption": "Engaging Reels caption",
    "youtube_title": "Punchy Shorts title",
    "hashtags": ["#review", "#viral", "#fyp"],
    "pinned_comment_cta": "Friendly comment question"
  }}
}}"""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.6,
            "maxOutputTokens": 1536,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    raw_text, key_slot, actual_model = _call_gemini_generate(vision_model(), payload, key_ring=ring)
    data = _parse_json(raw_text)
    script = str(data.get("script") or "").strip()
    if not script:
        raise RuntimeError("แปลและปรับบทพากย์ไม่สำเร็จ")
    return {
        "product_name": str(data.get("product_name") or "").strip(),
        "script": script,
        "cover_lines": [str(x).strip() for x in (data.get("cover_lines") or []) if str(x).strip()][:3],
        "social_pack": data.get("social_pack") or {},
        "target_lang": target_lang,
        "model": actual_model,
        "api_key_slot": key_slot,
    }


def translate_cues_bilingual(
    cues: list[dict[str, Any]],
    target_lang: str = "en",
    *,
    key_ring: ApiKeyRing | None = None,
) -> list[dict[str, Any]]:
    """Attach concise `secondary_text` translation lines to each subtitle cue in 1 fast Gemini JSON call."""
    if not cues or not target_lang.strip():
        return cues
    ring = key_ring if key_ring is not None else ApiKeyRing()
    prof = get_language_profile(target_lang)
    numbered = [{"i": idx, "t": c["text"]} for idx, c in enumerate(cues)]
    prompt = (
        f"Translate each short subtitle cue below into concise, natural {prof['name']} ({target_lang}) "
        f"for a secondary bilingual subtitle line on a vertical 9:16 video. "
        f"Keep each translation very short (2-6 words max) and return strict JSON "
        f'{{"translations": [{{"i": 0, "t": "..."}}, ...]}} with exact matching indices:\n'
        + json.dumps(numbered, ensure_ascii=False)
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.25,
            "maxOutputTokens": 2048,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    try:
        raw_text, _, _ = _call_gemini_generate(vision_model(), payload, key_ring=ring, timeout=22.0)
        data = _parse_json(raw_text)
        tmap = {int(item["i"]): str(item.get("t") or "").strip() for item in (data.get("translations") or []) if isinstance(item, dict) and "i" in item}
        missing = [idx for idx in range(len(cues)) if not tmap.get(idx)]
        if missing:
            raise ValueError(f"translation missing for subtitle indices {missing}")
        out = []
        for idx, cue in enumerate(cues):
            copy = dict(cue)
            if tmap.get(idx):
                copy["secondary_text"] = tmap[idx]
            out.append(copy)
        return out
    except Exception as exc:
        raise RuntimeError(f"ไม่สามารถสร้างซับภาษา {target_lang} ได้ครบ: {ring.redact(exc)}") from None
