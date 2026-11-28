"""Small pipeline helpers: hashing, key ring, cover lines, TTS (single / dialogue) and BGM lookup."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ..audio_dsp import concat_dialogue_wavs
from ..config import ApiKeyRing
from ..cover import clean_cover_lines
from ..google_tts_38 import synthesize_tts_38
from ..spoken_hook import choose_spoken_hooks
from ..vision_script import parse_dialogue_turns, strip_dialogue_markers
from ..voice_lab import synthesize_mood_bgm

from .settings import AutoCuteConfig


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _make_key_ring(raw: str) -> ApiKeyRing:
    if raw.strip():
        return ApiKeyRing([k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()])
    return ApiKeyRing()


def _draft_vision(draft_data: dict[str, Any]) -> dict[str, Any]:
    """What a hand-written `--from-draft` file carries (the keys a Vision analysis returns)."""
    return {
        "product_name": draft_data.get("product_name", ""),
        "script": draft_data.get("raw_script") or draft_data.get("display_script", ""),
        "cover_lines": draft_data.get("cover_lines") or [],
        "visual_callouts": draft_data.get("visual_callouts") or [],
        "product_boxes": draft_data.get("product_boxes") or [],
        "fx": draft_data.get("fx") or [],
        "censor": draft_data.get("censor") or [],
        "social_pack": draft_data.get("social_pack") or {},
    }


def stock_sfx_events(cfg: AutoCuteConfig, cover_lines: list[str], callouts: list[dict[str, Any]],
                     shot_starts: list[float], duration: float) -> list[tuple[float, str]]:
    """The stock motion-synced SFX on a known timeline: cover hit + exit whoosh, a hit on the first later shot and a
    whoosh on every other one, a pop per callout, and the riser + ding when the floating basket CTA appears."""
    from ..cover import resolve_cover_duration

    events: list[tuple[float, str]] = []
    cover_end = resolve_cover_duration(duration, cfg.cover_duration_mode, cfg.cover_duration)
    if cfg.enable_cover and cover_lines:
        events.append((0.04, "impact_sub"))
        if cfg.cover_duration_mode != "full" and cover_end >= 1.2:
            events.append((max(0.5, cover_end - 0.44), "whoosh_out"))
    for index, start in enumerate(shot_starts[1:]):
        if start >= 0.6:
            events.append((start, "impact_sub" if index == 0 else "whoosh"))
    for callout in callouts:
        if float(callout.get("start", 0)) >= 2.5:
            events.append((float(callout["start"]), "pop"))
    if cfg.basket_cta.strip() and duration >= 4.0:
        basket = max(1.6, duration - 3.2)
        events.extend([(max(0.8, basket - 0.46), "riser"), (basket, "ding_cta")])
    return events


def _resolve_cover_lines(
    cfg: AutoCuteConfig,
    display_script: str,
    vision_data: dict[str, Any],
    *,
    variant_cover: list[str] | None = None,
) -> list[str]:
    if not cfg.enable_cover:
        return []
    if cfg.cover_lines_override:
        return clean_cover_lines(cfg.cover_lines_override, 3)
    if variant_cover:
        return clean_cover_lines(variant_cover, 3)
    lines: list[str] = []
    if cfg.cover_source == "spoken_hook":
        hooks = choose_spoken_hooks(display_script, max_lines=3)
        if hooks.get("selected_hook"):
            lines = clean_cover_lines(hooks["selected_hook"]["lines"], 3)
    if not lines:
        lines = clean_cover_lines(vision_data.get("cover_lines"), 3)
    if not lines:
        hooks = choose_spoken_hooks(display_script, max_lines=3)
        if hooks.get("selected_hook"):
            lines = clean_cover_lines(hooks["selected_hook"]["lines"], 3)
    return lines


def _synthesize_single_or_dialogue(
    tts_script: str,
    *,
    voice_a: str,
    voice_b: str,
    dialogue: bool,
    tone_profile: str,
    delivery_style: str,
    target_lang: str,
    key_ring: ApiKeyRing,
    raw_wav: Path,
    cache_dir: Path,
) -> dict[str, Any]:
    """Synthesize standard single-voice or 2-speaker alternating dialogue via Google TTS 3.8."""
    turns = parse_dialogue_turns(tts_script) if (dialogue or voice_b) else []
    if len(turns) >= 2:
        vb = voice_b.strip() or ("Puck" if voice_a != "Puck" else "Zephyr")
        turn_wavs: list[Path] = []
        turn_receipts: list[dict[str, Any]] = []
        for idx, (speaker, line_text) in enumerate(turns):
            v_id = voice_a if speaker == "A" else vb
            twav = cache_dir / f"turn_{idx:02d}_{speaker}.wav"
            _, rec = synthesize_tts_38(
                line_text,
                voice=v_id,
                tone_profile=tone_profile,
                delivery_style=delivery_style,
                target_lang=target_lang,
                key_ring=key_ring,
                output_wav=twav,
            )
            turn_wavs.append(twav)
            turn_receipts.append({"speaker": speaker, "voice": v_id, "duration": rec["duration_seconds"]})
        total_dur = concat_dialogue_wavs(turn_wavs, raw_wav, gap_sec=0.12)
        return {
            "provider": "gemini_38_dialogue",
            "model": "gemini-3.8-flash-tts",
            "voice": f"{voice_a} + {vb}",
            "voice_a": voice_a,
            "voice_b": vb,
            "target_lang": target_lang,
            "dialogue_turns": turn_receipts,
            "duration_seconds": total_dur,
            "http": 200,
        }

    clean_spoken = strip_dialogue_markers(tts_script)
    _, receipt = synthesize_tts_38(
        clean_spoken,
        voice=voice_a,
        tone_profile=tone_profile,
        delivery_style=delivery_style,
        target_lang=target_lang,
        key_ring=key_ring,
        output_wav=raw_wav,
    )
    receipt["target_lang"] = target_lang
    return receipt


def _resolve_bgm_path(cfg_bgm_path: Path | None, bgm_mood: str, target_dur: float, cache_dir: Path) -> Path | None:
    if cfg_bgm_path and Path(cfg_bgm_path).is_file():
        return Path(cfg_bgm_path)
    if bgm_mood and bgm_mood.strip():
        return synthesize_mood_bgm(bgm_mood.strip().lower(), target_dur + 1.5, cache_dir / f"mood_{bgm_mood.strip().lower()}.wav")
    return None
