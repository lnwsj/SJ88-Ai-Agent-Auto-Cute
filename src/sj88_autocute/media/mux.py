"""Auto-fit pacing controller, legacy voice mastering and video + voice muxing."""
from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from ..config import find_tool

from .ffmpeg_tools import media_duration, probe_video, run_subprocess


def compute_autofit_pacing(
    source_duration: float,
    raw_voice_duration: float,
    requested_voice_speed: float = 1.0,
    *,
    enabled: bool = True,
    tail_pad_sec: float = 0.35,
) -> dict[str, Any]:
    """Compute natural voice_speed & video_tempo adjustments so audio & video end together without ugly loops."""
    req_speed = max(0.5, min(2.0, float(requested_voice_speed)))
    src_dur = max(1.0, float(source_duration))
    pad = max(0.0, float(tail_pad_sec))
    expected_voice = max(0.5, float(raw_voice_duration) / req_speed + pad)

    if not enabled:
        return {
            "enabled": False,
            "strategy": "disabled",
            "effective_voice_speed": round(req_speed, 4),
            "video_tempo": 1.0,
            "needs_script_tighten": False,
            "ratio": round(expected_voice / src_dur, 3),
        }

    ratio = expected_voice / src_dur
    # Sweet spot: already fits naturally within [0.94, 1.02] of clip length
    if 0.94 <= ratio <= 1.02:
        return {
            "enabled": True,
            "strategy": "natural_fit",
            "effective_voice_speed": round(req_speed, 4),
            "video_tempo": 1.0,
            "needs_script_tighten": False,
            "ratio": round(ratio, 3),
        }

    # Voice is longer than video: gently nudge voice_speed up (max 1.12) + slow video subtly (min 0.86)
    if ratio > 1.02:
        max_natural_voice = min(1.14, max(req_speed, 1.12))
        speed_boost = min(max_natural_voice, req_speed * min(1.10, ratio * 1.01))
        rem_voice = raw_voice_duration / speed_boost + pad + 0.12
        rem_ratio = rem_voice / src_dur
        if rem_ratio <= 1.00:
            return {
                "enabled": True,
                "strategy": "voice_speed_fit",
                "effective_voice_speed": round(speed_boost, 4),
                "video_tempo": 1.0,
                "needs_script_tighten": False,
                "ratio": round(ratio, 3),
            }
        # Also apply subtle video slow-down down to 0.86x (imperceptible on product shots)
        video_tempo = max(0.86, round(1.0 / (rem_ratio * 1.02), 4))
        still_over = (raw_voice_duration / src_dur) > 1.22 or rem_voice > (src_dur / video_tempo)
        return {
            "enabled": True,
            "strategy": "voice_plus_video_fit" if not still_over else "tighten_recommended",
            "effective_voice_speed": round(speed_boost, 4),
            "video_tempo": video_tempo,
            "needs_script_tighten": still_over,
            "ratio": round(ratio, 3),
        }

    # Voice is slightly shorter than video (0.80..0.94): gently speed up video (up to 1.12x) to preserve ending payoff
    video_tempo = min(1.12, round(1.0 / max(0.86, ratio), 4))
    return {
        "enabled": True,
        "strategy": "video_tempo_preserve_ending",
        "effective_voice_speed": round(req_speed, 4),
        "video_tempo": video_tempo,
        "needs_script_tighten": False,
        "ratio": round(ratio, 3),
    }


def master_voice_wav(raw_wav: Path, out_wav: Path, *, tail_pad_sec: float = 0.35) -> float:
    """Clean & loudness-normalize TTS WAV to broadcast-friendly -15 LUFS with gentle tail breath."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_wav.with_name(f".{out_wav.stem}.{uuid.uuid4().hex[:8]}.wav")
    ffmpeg = find_tool("ffmpeg")
    af = (
        f"highpass=f=75,"
        f"loudnorm=I=-15:TP=-1.5:LRA=9,"
        f"apad=pad_dur={max(0.0, float(tail_pad_sec)):.2f}"
    )
    try:
        res = run_subprocess([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(raw_wav),
            "-af", af,
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(tmp),
        ], timeout=180)
        if res.returncode != 0 or not tmp.is_file():
            # Fallback: copy raw WAV untouched
            shutil.copyfile(raw_wav, out_wav)
        else:
            os.replace(tmp, out_wav)
    finally:
        tmp.unlink(missing_ok=True)
    return round(media_duration(out_wav), 3)


def mux_video_and_audio(
    source_video: Path,
    voice_wav: Path,
    output_mp4: Path,
    *,
    mode: str = "replace",
    original_volume: float = 0.15,
) -> dict[str, Any]:
    """Combine video with narration WAV (Voice8 video_routes._mux_files_locked)."""
    info = probe_video(source_video)
    has_audio = bool(info.get("has_audio"))
    voice_seconds = media_duration(voice_wav)
    video_seconds = float(info.get("duration") or 0)
    if voice_seconds <= 0:
        raise RuntimeError("ไฟล์เสียงพากย์ไม่มีความยาว")

    effective_mode = "mix" if mode == "mix" and has_audio else "replace"
    loops = voice_seconds > video_seconds + 0.3
    fit = "loop" if loops else ("trim" if voice_seconds < video_seconds - 0.3 else "exact")

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_mp4.with_name(f".{output_mp4.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")

    ffmpeg = find_tool("ffmpeg")
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    if loops:
        args += ["-stream_loop", "-1"]
    args += ["-i", str(source_video), "-i", str(voice_wav)]

    if effective_mode == "mix":
        vol = max(0.0, min(1.0, float(original_volume)))
        args += [
            "-filter_complex",
            f"[0:a]volume={vol}[bg];[bg][1:a]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.98:level=false:latency=true[a]",
            "-map", "0:v:0", "-map", "[a]",
        ]
    else:
        args += ["-map", "0:v:0", "-map", "1:a:0"]

    args += [
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-t", f"{max(0.5, voice_seconds):.3f}",
        "-movflags", "+faststart", str(tmp),
    ]
    try:
        res = run_subprocess(args, timeout=600)
        if res.returncode != 0 or not tmp.is_file():
            tail = (res.stderr or b"").decode("utf-8", "replace")[-500:]
            raise RuntimeError(f"รวมเสียงกับวิดีโอไม่สำเร็จ: {tail}")
        probed = probe_video(tmp)
        os.replace(tmp, output_mp4)
    finally:
        tmp.unlink(missing_ok=True)

    return {
        "mode": effective_mode,
        "fit": fit,
        "voice_seconds": round(voice_seconds, 2),
        "source_seconds": round(video_seconds, 2),
        "duration": probed.get("duration"),
        "width": probed.get("width"),
        "height": probed.get("height"),
        "size": output_mp4.stat().st_size,
    }
