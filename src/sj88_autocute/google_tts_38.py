"""Google TTS 3.8 (gemini-3.8-flash-tts) client ported from Voice8 vip_tts.py + auto_routes.py.

Uses the Gemini Interactions API (`https://generativelanguage.googleapis.com/v1beta/interactions`)
with:
- 30 official Gemini 3.8 voices (14 female, 16 male)
- Sustained delivery profiles, clip-specific direction and inline vocal events
- Automatic multi-key failover/rotation across configured Google API keys
- Strict 24kHz 16-bit mono PCM WAV verification
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
from pathlib import Path
import time
from typing import Any
import wave

import httpx

from .config import ApiKeyRing, tts_model
from .speech_delivery import inline_events, prepare_speech_text

INTERACTIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
VIP_MODEL = "gemini-3.8-flash-tts"
VIP_MAX_TEXT = 4800

VIP_VOICES: dict[str, str] = {
    "Kore": "Kore · เสียงผู้หญิง · ชัดเจน",
    "Aoede": "Aoede · เสียงผู้หญิง · นุ่มโปร่ง",
    "Leda": "Leda · เสียงผู้หญิง · ดูวัยรุ่น",
    "Zephyr": "Zephyr · เสียงผู้หญิง · สดใส",
    "Autonoe": "Autonoe · เสียงผู้หญิง · สว่าง",
    "Laomedeia": "Laomedeia · เสียงผู้หญิง · ร่าเริง",
    "Sulafat": "Sulafat · เสียงผู้หญิง · อบอุ่น",
    "Despina": "Despina · เสียงผู้หญิง · ลื่นไหล",
    "Achernar": "Achernar · เสียงผู้หญิง · นุ่มเบา",
    "Callirrhoe": "Callirrhoe · เสียงผู้หญิง · สบาย ๆ",
    "Erinome": "Erinome · เสียงผู้หญิง · ชัดถ้อยชัดคำ",
    "Gacrux": "Gacrux · เสียงผู้หญิง · สุขุม",
    "Pulcherrima": "Pulcherrima · เสียงผู้หญิง · ตรงและชัด",
    "Vindemiatrix": "Vindemiatrix · เสียงผู้หญิง · อ่อนโยน",
    "Puck": "Puck · เสียงผู้ชาย · สดใส",
    "Charon": "Charon · เสียงผู้ชาย · อธิบายชัด",
    "Fenrir": "Fenrir · เสียงผู้ชาย · มีพลัง",
    "Achird": "Achird · เสียงผู้ชาย · เป็นกันเอง",
    "Sadachbia": "Sadachbia · เสียงผู้ชาย · มีชีวิตชีวา",
    "Orus": "Orus · เสียงผู้ชาย · หนักแน่น",
    "Iapetus": "Iapetus · เสียงผู้ชาย · ชัดถ้อยชัดคำ",
    "Algenib": "Algenib · เสียงผู้ชาย · แหบเข้ม",
    "Algieba": "Algieba · เสียงผู้ชาย · ลื่นไหล",
    "Alnilam": "Alnilam · เสียงผู้ชาย · สุขุมหนักแน่น",
    "Enceladus": "Enceladus · เสียงผู้ชาย · ลมหายใจนุ่ม",
    "Rasalgethi": "Rasalgethi · เสียงผู้ชาย · เล่าข้อมูลชัด",
    "Sadaltager": "Sadaltager · เสียงผู้ชาย · น้ำเสียงผู้รู้",
    "Schedar": "Schedar · เสียงผู้ชาย · จังหวะสม่ำเสมอ",
    "Umbriel": "Umbriel · เสียงผู้ชาย · สบาย ๆ",
    "Zubenelgenubi": "Zubenelgenubi · เสียงผู้ชาย · พูดคุยสบาย ๆ",
}

VIP_TIKTOK_STYLE = (
    "Contemporary Central Thai TikTok product creator talking to camera. "
    "Start with an immediate, bright rising hook. Speak briskly in short conversational beats, "
    "emphasize the product name and its key benefit, then land the ending with a casual smile. "
    "Use clear Thai tones and natural pitch movement."
)

# Delivery profiles adapted from the Auto/VIP voice paths.
VOICE_TONE_PROFILES: dict[str, str] = {
    "tiktok": VIP_TIKTOK_STYLE,
    "friendly": "Speak like a friendly creator chatting one-to-one. Use conversational rhythm and a soft smile.",
    "confident_review": "Sound decisive and assured. Emphasize the product benefit with firm downbeats and clean endings.",
    "high_energy": "Open bright and quick, as if discovering something worth showing a friend. Give the reveal a distinct upward lift. Leave a beat between peaks, then settle into a clear invitation.",
    "documentary": "Use a grounded documentary delivery with measured pauses, a lower contour, and restrained emphasis.",
    "warm": "Sound reassuring and gentle. Use a soft onset, relaxed pitch, and a warm ending.",
    "premium": "Speak like a premium brand narrator. Use deliberate pacing, controlled energy, and understated emphasis.",
    "playful": "Let a smile through the opening, suspend the rhythm before the surprise, then lift lightly and release into the next phrase.",
    "urgent": "Open immediately and keep consonants crisp. Build toward a single decisive action, put the strongest stress there and let the ending fall.",
    "storytelling": "Open with close conversational curiosity. Hold anticipation briefly before the reveal, let the discovery brighten the voice, then relax the rhythm.",
    "expectation_turn": "Begin with understated curiosity. Let the contrast land after one small beat, lift on the discovery, then settle back immediately.",
    "hand_demo": "Speak in crisp action beats. Land a clear stress as the hands demonstrate the result, then ease the pace for the detail that follows.",
    "explainer": "Explain step by step with clear consonants, even pacing, and small pauses between each point.",
}

_RETRYABLE_HTTP = {403, 408, 429, 500, 502, 503, 504}


def resolve_style(tone_profile: str = "tiktok", custom_style: str = "", target_lang: str = "th") -> str:
    from .translator import get_language_profile
    from .voice_lab import translate_thai_delivery_style

    lang = (target_lang or "th").strip().lower()
    preamble = get_language_profile(lang)["tts_preamble"]
    key = (tone_profile or "tiktok").strip().lower()
    profile = VOICE_TONE_PROFILES.get(key, VOICE_TONE_PROFILES["friendly"])
    if key == "tiktok" and lang != "th":
        profile = profile.replace("Contemporary Central Thai TikTok", "TikTok").replace("clear Thai tones", "clear diction")
    # Some older callers persisted the fully resolved style as their next
    # custom_style. Compose idempotently so a retry does not stack prefixes.
    custom = custom_style.strip()
    if custom.startswith(f"{preamble} {profile}"):
        return custom
    while custom.startswith(preamble):
        custom = custom[len(preamble):].strip()
    if custom.startswith(profile):
        custom = custom[len(profile):].strip()
    translated, _ = translate_thai_delivery_style(custom)
    return " ".join(part for part in (preamble, profile, translated) if part)


def _extract_verified_wav(payload: dict[str, Any]) -> tuple[bytes, float]:
    """Validate and extract 24kHz 16-bit mono WAV from Gemini Interactions response."""
    if payload.get("status") != "completed":
        raise RuntimeError(f"Google TTS 3.8 สร้างเสียงไม่สำเร็จ (status={payload.get('status')!r})")
    steps = payload.get("steps")
    if not isinstance(steps, list):
        raise RuntimeError("Google TTS 3.8 ส่งข้อมูลเสียงที่อ่านไม่ได้ (missing steps)")
    for step in reversed(steps):
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        content = step.get("content")
        if not isinstance(content, list):
            continue
        for part in reversed(content):
            if not isinstance(part, dict) or part.get("type") != "audio":
                continue
            data = part.get("data")
            if part.get("mime_type") != "audio/wav" or not isinstance(data, str) or len(data) > 32_000_000:
                raise RuntimeError("Google TTS 3.8 ส่งรูปแบบเสียงที่ใช้ไม่ได้")
            try:
                audio = base64.b64decode(data, validate=True)
                with wave.open(io.BytesIO(audio)) as stream:
                    frames = stream.getnframes()
                    rate = stream.getframerate()
                    channels = stream.getnchannels()
                    width = stream.getsampwidth()
                    if (rate, channels, width) != (24000, 1, 2):
                        raise ValueError(f"Unexpected WAV format: {rate}Hz/{channels}ch/{width}B")
                    if not frames or len(stream.readframes(frames)) != frames * 2:
                        raise ValueError("Incomplete WAV payload")
                    duration = frames / float(rate)
            except (binascii.Error, ValueError, EOFError, wave.Error) as exc:
                raise RuntimeError(f"Google TTS 3.8 ส่งไฟล์เสียงที่อ่านไม่ได้: {exc}") from None
            return audio, round(duration, 3)
    raise RuntimeError("Google TTS 3.8 ไม่ส่งไฟล์เสียงกลับมา")


def synthesize_tts_38(
    text: str,
    *,
    voice: str = "Kore",
    tone_profile: str = "tiktok",
    delivery_style: str = "",
    tagged_text: str | None = None,
    target_lang: str = "th",
    model: str | None = None,
    key_ring: ApiKeyRing | None = None,
    output_wav: Path | None = None,
    timeout: float = 90.0,
) -> tuple[bytes, dict[str, Any]]:
    """Send one styled Gemini 3.8 turn. Optional tagged_text must match the spoken script."""
    ring = key_ring if key_ring is not None else ApiKeyRing()
    if voice not in VIP_VOICES:
        raise ValueError(
            f"ไม่รองรับเสียง {voice!r} — เลือกจาก 30 เสียงที่รองรับ เช่น Kore, Zephyr, Laomedeia, Puck, Fenrir"
        )
    cleaned, submitted = prepare_speech_text(text, tone_profile, tagged_text)
    if len(submitted) > VIP_MAX_TEXT:
        raise ValueError(f"บทพากย์รวมแท็กกำกับเสียงต้องยาวไม่เกิน {VIP_MAX_TEXT:,} ตัวอักษร")

    style = resolve_style(tone_profile, delivery_style, target_lang=target_lang)
    selected_model = (model or tts_model() or VIP_MODEL).strip()
    body = {
        "model": selected_model,
        "store": False,
        "input": [{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": submitted,
                "annotations": [{"type": "speech_metadata", "style": style}],
            }],
        }],
        "response_format": {"type": "audio", "mime_type": "audio/wav", "sample_rate": 24000},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }

    attempts = ring.ordered_attempts(max_wait=5.0)
    # Up to 2 full passes across currently usable keys on transient 429/503 spikes
    schedule = [(pass_no, slot, key) for pass_no in range(2) for slot, key in attempts]
    last_error = "Google TTS 3.8 ไม่สามารถสร้างเสียงได้"
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=12.0)) as client:
        for idx, (pass_no, key_slot, api_key) in enumerate(schedule):
            if not ring.is_available(key_slot):
                continue
            try:
                response = client.post(
                    INTERACTIONS_ENDPOINT,
                    headers={"x-goog-api-key": api_key},
                    json=body,
                )
            except httpx.TimeoutException:
                last_error = f"key#{key_slot + 1} timeout"
                wait = ring.mark_unavailable(key_slot)
                if idx + 1 < len(schedule):
                    time.sleep(min(wait, 1.5 if pass_no == 0 else 3.0))
                continue
            except httpx.RequestError as exc:
                last_error = f"key#{key_slot + 1} network error: {ring.redact(exc)}"
                wait = ring.mark_unavailable(key_slot)
                if idx + 1 < len(schedule):
                    time.sleep(min(wait, 1.5))
                continue

            if response.is_success:
                try:
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise ValueError("Invalid JSON object")
                except ValueError:
                    last_error = f"key#{key_slot + 1} invalid JSON response"
                    continue
                audio, duration = _extract_verified_wav(payload)
                if output_wav is not None:
                    output_wav.parent.mkdir(parents=True, exist_ok=True)
                    output_wav.write_bytes(audio)
                ring.mark_success(key_slot)
                receipt = {
                    "provider": "gemini_38",
                    "model": selected_model,
                    "voice": voice,
                    "voice_label": VIP_VOICES[voice],
                    "tone_profile": tone_profile,
                    "style": style,
                    "api_key_slot": key_slot + 1,
                    "duration_seconds": duration,
                    "bytes": len(audio),
                    "script_sha256": hashlib.sha256(cleaned.encode("utf-8")).hexdigest(),
                    "tagged_text": submitted,
                    "tagged_text_sha256": hashlib.sha256(submitted.encode("utf-8")).hexdigest(),
                    "inline_events": inline_events(submitted),
                    "style_sha256": hashlib.sha256(style.encode("utf-8")).hexdigest(),
                    "interaction_id": payload.get("id"),
                    "audio_sha256": hashlib.sha256(audio).hexdigest(),
                    "http": response.status_code,
                }
                return audio, receipt

            try:
                msg = response.json().get("error", {}).get("message", response.text)
            except Exception:
                msg = response.text
            last_error = f"key#{key_slot + 1} HTTP {response.status_code}: {ring.redact(msg)}"
            if response.status_code in {401, 404}:
                ring.mark_invalid(key_slot)
                continue
            if response.status_code == 400:
                # Often key/model mismatch — skip this slot for the rest of the process.
                ring.mark_invalid(key_slot)
                continue
            if response.status_code == 429:
                wait = ring.mark_rate_limited(key_slot, response=response)
                if idx + 1 < len(schedule):
                    time.sleep(min(wait, 2.0 if pass_no == 0 else 3.0))
                continue
            if response.status_code in _RETRYABLE_HTTP and idx + 1 < len(schedule):
                wait = ring.mark_unavailable(key_slot)
                time.sleep(min(wait, 1.5 if pass_no == 0 else 3.0))
                continue
            if response.status_code not in _RETRYABLE_HTTP:
                break

    raise RuntimeError(f"Google TTS 3.8 ล้มเหลวทุกคีย์ ({len(attempts)} คีย์): {last_error}")
