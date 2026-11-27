"""`translate` command: transcribe foreign speech, localize the script and dub."""
from __future__ import annotations

import sys
from copy import deepcopy
from typing import Any

from ..media import discover_input_videos, extract_frames, probe_video
from ..translator import transcribe_source_speech, translate_and_adapt_script
from ..vision_script import analyze_frames_and_write_script

from .helpers import _make_key_ring
from .render import run_autocute
from .settings import AutoCuteConfig


# ---------------------------------------------------------------------------
# Stage 5 Command: `translate` (Cross-Language Video Auto-Dubbing)
# ---------------------------------------------------------------------------

def run_translate(cfg: AutoCuteConfig, *, source_lang: str = "") -> dict[str, Any]:
    """Transcribe source video speech (any language), localize into `--target-lang`, and dub with Google TTS 3.8."""
    videos = discover_input_videos(cfg.input_path)
    primary = videos[0]
    info = probe_video(primary)
    key_ring = _make_key_ring(cfg.api_keys_raw)

    print(f"[translate] Transcribing source speech from {primary.name} (source_lang={source_lang or 'auto'})...", file=sys.stderr, flush=True)
    asr = transcribe_source_speech(primary, source_lang=source_lang, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device)
    src_text = asr.get("text", "").strip()
    if not src_text:
        # Fallback to visual description when the foreign video has only music/no spoken dialogue
        print("[translate] No speech detected; using Gemini Vision OCR instead...", file=sys.stderr, flush=True)
        frames = extract_frames(primary, cfg.output_dir / ".cache" / primary.stem / "tr_frames", count=6)
        vis = analyze_frames_and_write_script(frames, info["duration"], tone=cfg.tone, note=cfg.note, key_ring=key_ring)
        src_text = vis["script"]

    print(f"[translate] Localizing ({asr.get('detected_language')} -> {cfg.target_lang})...", file=sys.stderr, flush=True)
    loc = translate_and_adapt_script(
        src_text, target_lang=cfg.target_lang, duration=info["duration"],
        tone=cfg.tone, note=cfg.note, key_ring=key_ring,
    )
    run_cfg = deepcopy(cfg)
    run_cfg.script_override = loc["script"]
    if loc.get("cover_lines") and not run_cfg.cover_lines_override:
        run_cfg.cover_lines_override = loc["cover_lines"]
    manifest = run_autocute(run_cfg)
    manifest["translation"] = {
        "source_language": asr.get("detected_language"),
        "target_language": cfg.target_lang,
        "source_transcript": src_text,
        "localized_script": loc["script"],
    }
    return manifest
