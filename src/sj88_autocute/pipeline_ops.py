"""Shared pipeline helpers: hashing, API keys, cover lines, TTS orchestration, BGM resolve."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from pathlib import Path
from typing import Any

from .audio_dsp import concat_dialogue_wavs
from .config import ApiKeyRing
from .config_model import AutoCuteConfig
from .cover import clean_cover_lines
from .google_tts_38 import synthesize_tts_38
from .speech_delivery import prepare_speech_text
from .thai_normalizer import NormalizationResult, normalize_for_tts
from .spoken_hook import choose_spoken_hooks
from .vision_script import parse_dialogue_turns, strip_dialogue_markers
from .voice_lab import synthesize_mood_bgm


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def make_key_ring(raw: str) -> ApiKeyRing:
    if raw.strip():
        return ApiKeyRing([k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()])
    return ApiKeyRing()


def resolve_cover_lines(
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


def separate_voice_directions(script: str, tagged_text: str | None) -> tuple[str, str | None]:
    """Keep authored events out of captions, translation, compliance and alignment."""
    if "<" not in script:
        return script, tagged_text or None
    lines = []
    found = False
    for line in script.splitlines():
        if "<" in line:
            plain, _ = prepare_speech_text(line, "friendly")
            found |= plain != line.strip()
            lines.append(plain)
        else:
            lines.append(line)
    if not found:
        return script, tagged_text or None
    if tagged_text:
        raise ValueError("ใส่แท็กในบทหรือใน tts_tagged_text เพียงที่เดียว")
    return "\n".join(lines), script


def normalize_voice_script(text: str, pronunciation_file: Path | None = None) -> NormalizationResult:
    """Normalize Thai while retaining the speaker boundaries needed by Gemini."""
    turns = parse_dialogue_turns(text)
    if len(turns) < 2:
        return normalize_for_tts(text, pronunciation_file=pronunciation_file)
    parts = [normalize_for_tts(words, pronunciation_file=pronunciation_file) for _, words in turns]
    spoken = "\n".join(f"{speaker}: {part.tts_text}" for (speaker, _), part in zip(turns, parts))
    rules = list(dict.fromkeys(rule for part in parts for rule in part.rules_applied))
    return NormalizationResult(text, spoken, any(part.changed for part in parts), rules)


def synthesize_single_or_dialogue(
    tts_script: str,
    *,
    voice_a: str,
    voice_b: str,
    dialogue: bool,
    tone_profile: str,
    delivery_style: str,
    tagged_text: str | None = None,
    target_lang: str,
    key_ring: ApiKeyRing,
    raw_wav: Path,
    cache_dir: Path,
) -> dict[str, Any]:
    """Synthesize standard single-voice or 2-speaker alternating dialogue via Google TTS 3.8.

    Dialogue turns are synthesized concurrently (same pool pattern as Voice Audition Lab)
    then concatenated in script order so A/B latency drops nearly in half on multi-turn scripts.
    """
    turns = parse_dialogue_turns(tts_script) if (dialogue or voice_b) else []
    if len(turns) >= 2:
        tagged_turns = parse_dialogue_turns(tagged_text) if tagged_text else []
        per_turn_tags: list[str | None] = [None] * len(turns)
        if tagged_text:
            if [sp for sp, _ in tagged_turns] != [sp for sp, _ in turns]:
                raise ValueError("ลำดับ A/B ของบทใส่แท็กต้องตรงกับบทพากย์")
            # Validate the entire dialogue before any billable turn runs.
            for i, ((_, plain), (_, marked)) in enumerate(zip(turns, tagged_turns)):
                if plain != marked:
                    prepare_speech_text(plain, tone_profile, marked)
                    per_turn_tags[i] = marked
            if not any(per_turn_tags):
                raise ValueError("บทกำกับเสียงต้องมีแท็กอย่างน้อยหนึ่งจุด")
        vb = voice_b.strip() or ("Puck" if voice_a != "Puck" else "Zephyr")
        cache_dir.mkdir(parents=True, exist_ok=True)

        def _synth_turn(idx: int, speaker: str, line_text: str) -> tuple[int, Path, dict[str, Any]]:
            v_id = voice_a if speaker == "A" else vb
            twav = cache_dir / f"turn_{idx:02d}_{speaker}.wav"
            _, rec = synthesize_tts_38(
                line_text,
                voice=v_id,
                tone_profile=tone_profile,
                delivery_style=delivery_style,
                tagged_text=per_turn_tags[idx],
                target_lang=target_lang,
                key_ring=key_ring,
                output_wav=twav,
            )
            return idx, twav, {
                **rec,
                "speaker": speaker,
                "voice": v_id,
                "duration": rec["duration_seconds"],
                "api_key_slot": rec.get("api_key_slot"),
            }

        workers = max(1, min(4, len(turns)))
        completed: dict[int, tuple[Path, dict[str, Any]]] = {}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_synth_turn, idx, speaker, line_text)
                for idx, (speaker, line_text) in enumerate(turns)
            ]
            for fut in as_completed(futures):
                idx, twav, receipt = fut.result()
                completed[idx] = (twav, receipt)

        turn_wavs = [completed[i][0] for i in range(len(turns))]
        turn_receipts = [completed[i][1] for i in range(len(turns))]
        total_dur = concat_dialogue_wavs(turn_wavs, raw_wav, gap_sec=0.12)
        return {
            "provider": "gemini_38_dialogue",
            "model": turn_receipts[0].get("model"),
            "voice": f"{voice_a} + {vb}",
            "voice_a": voice_a,
            "voice_b": vb,
            "target_lang": target_lang,
            "dialogue_turns": turn_receipts,
            "dialogue_parallel_workers": workers,
            "duration_seconds": total_dur,
            "http": 200,
        }

    clean_spoken = strip_dialogue_markers(tts_script)
    _, receipt = synthesize_tts_38(
        clean_spoken,
        voice=voice_a,
        tagged_text=strip_dialogue_markers(tagged_text) if tagged_text else None,
        tone_profile=tone_profile,
        delivery_style=delivery_style,
        target_lang=target_lang,
        key_ring=key_ring,
        output_wav=raw_wav,
    )
    receipt["target_lang"] = target_lang
    return receipt


def resolve_bgm_path(cfg_bgm_path: Path | None, bgm_mood: str, target_dur: float, cache_dir: Path) -> Path | None:
    if cfg_bgm_path and Path(cfg_bgm_path).is_file():
        return Path(cfg_bgm_path)
    if bgm_mood and bgm_mood.strip():
        return synthesize_mood_bgm(bgm_mood.strip().lower(), target_dur + 1.5, cache_dir / f"mood_{bgm_mood.strip().lower()}.wav")
    return None
