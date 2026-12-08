"""Voice Audition Lab, Thai-to-English Delivery Style Translator (Voice8 thai_instruct.py), and Procedural Mood BGM."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import json
import math
from pathlib import Path
import re
import time
from typing import Any
import wave

from .agent_ops import append_usage_log
from .config import ApiKeyRing

_THAI_RE = re.compile(r"[\u0E00-\u0E7F]")

# Longest-first deterministic Thai prosody translator (ported & expanded from Voice8 `engine/thai_instruct.py`)
_THAI_PROSODY_MAP: tuple[tuple[str, str], ...] = (
    # Personas / Age
    ("ผู้บรรยายหญิง", "female narrator voice"),
    ("ผู้บรรยายชาย", "male narrator voice"),
    ("เสียงผู้หญิง", "female voice"),
    ("เสียงผู้ชาย", "male voice"),
    ("ผู้สูงอายุ", "elderly warm tone"),
    ("วัยรุ่น", "youthful energetic tone"),
    ("วัยทำงาน", "confident young adult tone"),
    # Pitch / Timbre
    ("เสียงทุ้มมาก", "very deep warm low pitch"),
    ("เสียงทุ้ม", "deep warm low pitch"),
    ("เสียงแหลม", "bright high pitch"),
    ("เสียงนุ่ม", "soft smooth velvet voice"),
    ("เสียงใส", "clear bright crisp voice"),
    ("เสียงกระซิบ", "intimate soft whisper"),
    ("กระซิบ", "soft whispery delivery"),
    # Energy / Mood / Pacing
    ("ตื่นเต้นตอนท้าย", "build excitement toward an enthusiastic ending"),
    ("ตื่นเต้น", "excited lively energy with rising inflection"),
    ("เร้าใจ", "build anticipation with a quick, bright opening, a brief beat before the reveal, then a strong lift and release"),
    ("กระฉับกระเฉง", "brisk upbeat conversational rhythm"),
    ("สดใส", "bright cheerful smile in the voice"),
    ("อบอุ่น", "warm reassuring friendly tone"),
    ("เป็นกันเอง", "casual friendly one-to-one chat"),
    ("สนุกสนาน", "playful bouncy upbeat delivery"),
    ("ชวนลุ้น", "curious suspenseful hook with a playful reveal"),
    ("น่าเชื่อถือ", "assured decisive trustworthy narrator"),
    ("พรีเมียม", "polished luxury brand delivery with controlled pacing"),
    ("ช้าลงหน่อย", "slightly slower deliberate pacing with clean pauses"),
    ("พูดช้า", "measured slower pacing"),
    ("พูดเร็ว", "snappy fast TikTok pacing"),
    ("เน้นคำสุดท้าย", "land the final call-to-action with firm bright emphasis"),
    ("ขายของ", "persuasive vibrant social commerce energy"),
    ("เล่าเรื่อง", "engaging conversational storytelling cadence"),
)


def translate_thai_delivery_style(instruct: str | None) -> tuple[str, dict[str, Any]]:
    """Translate Thai voice delivery instructions into clean English prosody cues for Google TTS 3.8.

    Leaves pure-English instructions untouched so existing callers never regress.
    """
    raw = (instruct or "").strip()
    if not raw or not _THAI_RE.search(raw):
        return raw, {"applied": False, "reason": "no_thai"}

    remaining = raw
    matched: list[str] = []
    english_parts: list[str] = []
    for th, en in sorted(_THAI_PROSODY_MAP, key=lambda kv: len(kv[0]), reverse=True):
        if th in remaining:
            matched.append(th)
            english_parts.append(en)
            remaining = remaining.replace(th, " ")

    if not english_parts:
        return raw, {"applied": False, "reason": "no_known_terms"}

    translated = ", ".join(dict.fromkeys(english_parts)) + "."
    # A free-form direction can mix mapped Thai adjectives, timing notes and
    # quoted words. Preserve those instructions verbatim alongside the gloss.
    if re.search(r"[\w\u0E00-\u0E7F]", remaining):
        translated = f"{raw} ({translated})"
    return translated, {
        "applied": True,
        "source": raw,
        "matched_thai": matched,
        "result": translated,
    }


# ---------------------------------------------------------------------------
# Procedural Royalty-Free Mood BGM Generator (pure NumPy, 0 external assets)
# ---------------------------------------------------------------------------

BGM_MOODS: dict[str, dict[str, Any]] = {
    "upbeat": {
        "name": "Upbeat TikTok Pop",
        "bpm": 116,
        "chords": [(261.63, 329.63, 392.00), (196.00, 246.94, 392.00), (220.00, 261.63, 329.63), (174.61, 220.00, 349.23)],
        "pulse": True,
        "warmth": 0.22,
    },
    "lofi": {
        "name": "Warm Lo-Fi Chill",
        "bpm": 82,
        "chords": [(220.00, 261.63, 329.63, 392.00), (174.61, 220.00, 261.63, 329.63), (196.00, 246.94, 293.66, 349.23), (164.81, 196.00, 246.94, 293.66)],
        "pulse": False,
        "warmth": 0.30,
    },
    "cooking": {
        "name": "Sunny Kitchen Acoustic",
        "bpm": 104,
        "chords": [(293.66, 369.99, 440.00), (246.94, 293.66, 369.99), (196.00, 246.94, 293.66), (220.00, 277.18, 329.63)],
        "pulse": True,
        "warmth": 0.25,
    },
    "luxury": {
        "name": "Minimal Luxury Ambient",
        "bpm": 74,
        "chords": [(196.00, 246.94, 293.66, 369.99), (164.81, 196.00, 246.94, 329.63), (146.83, 185.00, 220.00, 293.66), (130.81, 164.81, 196.00, 246.94)],
        "pulse": False,
        "warmth": 0.32,
    },
}


def synthesize_mood_bgm(mood: str, duration: float, out_wav: Path, *, sample_rate: int = 48000) -> Path:
    """Generate a smooth, warm royalty-free background music WAV purely in NumPy (zero external MP3s)."""
    import numpy as np

    key = (mood or "upbeat").strip().lower()
    spec = BGM_MOODS.get(key, BGM_MOODS["upbeat"])
    dur = max(3.0, float(duration) + 1.0)
    n_samples = int(round(dur * sample_rate))
    t = np.linspace(0.0, dur, n_samples, endpoint=False, dtype=np.float32)

    beat_sec = 60.0 / float(spec["bpm"])
    bar_sec = beat_sec * 4.0
    chords = spec["chords"]

    left = np.zeros(n_samples, dtype=np.float32)
    right = np.zeros(n_samples, dtype=np.float32)

    # Render warm electric-piano pad chords across bars with smooth crossfade envelopes
    bar_idx = 0
    while bar_idx * bar_sec < dur:
        st = int(round(bar_idx * bar_sec * sample_rate))
        en = min(n_samples, int(round((bar_idx + 1) * bar_sec * sample_rate)))
        if en <= st:
            break
        seg_t = t[st:en] - (bar_idx * bar_sec)
        seg_dur = (en - st) / float(sample_rate)
        # Soft attack & release envelope per bar
        atk = np.minimum(1.0, seg_t / 0.14)
        rel = np.minimum(1.0, np.maximum(0.0, (seg_dur - seg_t) / 0.22))
        env = (atk * rel).astype(np.float32)

        chord = chords[bar_idx % len(chords)]
        pad_l = np.zeros(en - st, dtype=np.float32)
        pad_r = np.zeros(en - st, dtype=np.float32)
        for ci, freq in enumerate(chord):
            # Subtle stereo detune for rich width
            w_l = np.sin(2.0 * math.pi * freq * seg_t) + 0.22 * np.sin(4.0 * math.pi * freq * seg_t)
            w_r = np.sin(2.0 * math.pi * (freq * 1.003) * seg_t) + 0.22 * np.sin(4.0 * math.pi * (freq * 1.003) * seg_t)
            gain = 0.16 / max(1, len(chord))
            pan = 0.85 if ci % 2 == 0 else 1.15
            pad_l += (gain * pan * w_l).astype(np.float32)
            pad_r += (gain * (2.0 - pan) * w_r).astype(np.float32)

        # Warm sub-bass root note
        root = chord[0] * 0.5
        bass = (0.14 * np.sin(2.0 * math.pi * root * seg_t) * np.exp(-seg_t * 0.8)).astype(np.float32)
        left[st:en] += (pad_l + bass) * env
        right[st:en] += (pad_r + bass) * env

        # Gentle plucked arpeggio / pulse for upbeat & cooking moods
        if spec["pulse"]:
            for b in range(4):
                b_st = st + int(round(b * beat_sec * sample_rate))
                b_n = min(n_samples - b_st, int(round(0.24 * sample_rate)))
                if b_n <= 10:
                    continue
                bt = np.linspace(0.0, b_n / float(sample_rate), b_n, endpoint=False, dtype=np.float32)
                note = chord[b % len(chord)] * 2.0
                pluck = (0.09 * np.sin(2.0 * math.pi * note * bt) * np.exp(-bt * 12.0)).astype(np.float32)
                kick = (0.12 * np.sin(2.0 * math.pi * (95.0 * np.exp(-bt * 24.0) + 42.0) * bt) * np.exp(-bt * 16.0)).astype(np.float32) if b % 2 == 0 else 0.0
                left[b_st:b_st + b_n] += pluck * 0.9 + kick
                right[b_st:b_st + b_n] += pluck * 1.1 + kick
        bar_idx += 1

    stereo = np.stack([np.clip(left, -0.9, 0.9), np.clip(right, -0.9, 0.9)], axis=1)
    pcm = (stereo * 32767.0).astype("<i2")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return out_wav


# ---------------------------------------------------------------------------
# Voice Audition Lab (`audition` CLI subcommand)
# ---------------------------------------------------------------------------

def run_voice_audition(
    text: str,
    voices: list[str],
    output_dir: Path,
    *,
    tone_profile: str = "tiktok",
    delivery_style: str = "",
    tts_tagged_text: str = "",
    target_lang: str = "th",
    key_ring: ApiKeyRing | None = None,
) -> dict[str, Any]:
    """Synthesize one hook across 2-6 voices in parallel and build an interactive HTML audition player."""
    from .google_tts_38 import VIP_VOICES, synthesize_tts_38
    from .thai_normalizer import normalize_for_tts

    started = time.time()
    ring = key_ring or ApiKeyRing()
    chosen = [v.strip() for v in voices if v.strip() in VIP_VOICES][:6]
    if not chosen:
        chosen = ["Zephyr", "Laomedeia", "Puck", "Fenrir"]

    norm = normalize_for_tts(text) if target_lang == "th" else None
    spoken = norm.tts_text if norm else text.strip()
    out_dir = Path(output_dir) / "audition"
    out_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []

    def _synth_one(voice_id: str) -> dict[str, Any]:
        wav_path = out_dir / f"audition_{voice_id}.wav"
        _, rec = synthesize_tts_38(
            spoken,
            voice=voice_id,
            tone_profile=tone_profile,
            delivery_style=delivery_style,
            tagged_text=tts_tagged_text or None,
            target_lang=target_lang,
            key_ring=ring,
            output_wav=wav_path,
        )
        return {
            **rec,
            "voice": voice_id,
            "label": VIP_VOICES.get(voice_id, voice_id),
            "wav": str(wav_path),
            "filename": wav_path.name,
            "duration_seconds": rec["duration_seconds"],
            "api_key_slot": rec["api_key_slot"],
            "style": rec["style"],
        }

    with ThreadPoolExecutor(max_workers=min(4, len(chosen))) as pool:
        futs = {pool.submit(_synth_one, v): v for v in chosen}
        for fut in as_completed(futs):
            results.append(fut.result())

    # Preserve requested voice ordering
    order_map = {v: i for i, v in enumerate(chosen)}
    results.sort(key=lambda r: order_map.get(r["voice"], 99))

    # Build lightweight interactive HTML audition player
    cards = []
    for r in results:
        cmd = f'py -3.11 scripts/autocute.py --input input --output output --voice {r["voice"]} --tone-profile {tone_profile}'
        cards.append(f"""
        <div class="card">
          <div class="row"><strong>{html.escape(r['label'])}</strong><span>{r['duration_seconds']}s</span></div>
          <audio controls preload="metadata" src="{html.escape(r['filename'])}"></audio>
          <pre id="c-{r['voice']}">{html.escape(cmd)}</pre>
          <button onclick="navigator.clipboard.writeText(document.getElementById('c-{r['voice']}').innerText)">Copy Render Command</button>
        </div>""")
    html_path = out_dir / "audition.html"
    html_path.write_text(
        f"""<!DOCTYPE html><html lang="th"><head><meta charset="utf-8"/><title>SJ88 Voice Audition Lab</title>
<style>body{{margin:0;padding:24px;background:#0d1117;color:#e6edf3;font-family:"Segoe UI",Tahoma,sans-serif}}
.wrap{{max-width:860px;margin:0 auto}}.card{{background:#161b22;border:1px solid #30363d;border-radius:12px;padding:16px;margin-bottom:14px}}
.row{{display:flex;justify-content:space-between;margin-bottom:10px}}audio{{width:100%;margin-bottom:10px}}
pre{{background:#090d13;padding:8px;border-radius:6px;font-size:12px;color:#7ee787;overflow-x:auto}}
button{{background:#238636;color:#fff;border:0;border-radius:6px;padding:6px 12px;cursor:pointer}}</style></head>
<body><div class="wrap"><h1>SJ88 Voice Audition Lab (Google TTS 3.8)</h1>
<p><b>Sample Text:</b> {html.escape(text)}</p>
<p style="color:#8b949e"><b>Tone:</b> {html.escape(tone_profile)} · <b>Language:</b> {html.escape(target_lang)}</p>
{''.join(cards)}</div></body></html>""",
        encoding="utf-8",
    )

    receipt = {
        "ok": True,
        "mode": "audition",
        "text": text,
        "spoken_text": spoken,
        "tone_profile": tone_profile,
        "target_lang": target_lang,
        "voices": results,
        "html_player": str(html_path),
        "elapsed_seconds": round(time.time() - started, 2),
    }
    (out_dir / "audition.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    append_usage_log(Path(output_dir), {
        "cmd": "audition",
        "tts_chars": len(spoken) * len(results),
        "tts_calls": len(results),
        "vision_calls": 0,
        "elapsed_seconds": receipt["elapsed_seconds"],
        "voices": [r["voice"] for r in results],
    })
    return receipt
