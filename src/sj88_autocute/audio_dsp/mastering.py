"""Voice mastering presets, DSP chain, BGM ducking and dialogue turn concatenation."""
from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from ..config import find_tool
from ..media import media_duration, run_subprocess


# Commercial vocal mastering EQ/dynamics presets (all hit consistent mobile-friendly LUFS)
AUDIO_MASTER_PRESETS: dict[str, dict[str, Any]] = {
    "tiktok_punch": {
        "name": "TikTok Punch (ชัดพุ่งบนลำโพงมือถือ)",
        "eq": "highpass=f=80,equalizer=f=220:t=q:w=1.0:g=1.2,equalizer=f=3200:t=q:w=1.2:g=2.5,acompressor=threshold=-20dB:ratio=3:attack=10:release=110:makeup=2",
        "target_lufs": -14.5,
    },
    "broadcast": {
        "name": "Broadcast Clean (สมดุลมาตรฐาน)",
        "eq": "highpass=f=75,acompressor=threshold=-18dB:ratio=2.5:attack=12:release=120",
        "target_lufs": -15.0,
    },
    "podcast_warm": {
        "name": "Podcast Warm (นุ่มอุ่นฟังสบาย)",
        "eq": "highpass=f=65,equalizer=f=180:t=q:w=1.0:g=2.2,equalizer=f=6500:t=q:w=1.5:g=-1.5,acompressor=threshold=-20dB:ratio=2.4:attack=14:release=140",
        "target_lufs": -15.0,
    },
    "asmr_soft": {
        "name": "ASMR Soft (เบาละมุนคมใส)",
        "eq": "highpass=f=60,equalizer=f=5000:t=q:w=1.4:g=1.8",
        "target_lufs": -16.5,
    },
}


def build_voice_dsp_filter(
    sample_rate: int,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    gain_db: float = 0.0,
    normalize_lufs: bool = True,
    tail_pad_sec: float = 0.35,
    master_preset: str = "tiktok_punch",
) -> str:
    """Build FFmpeg audio filter chain with vocal mastering EQ + independent pitch/speed (Voice8 v4_voice_dsp.py)."""
    speed = max(0.5, min(2.0, float(speed)))
    pitch = max(-6.0, min(6.0, float(pitch)))
    gain_db = max(-12.0, min(12.0, float(gain_db)))
    preset = AUDIO_MASTER_PRESETS.get((master_preset or "tiktok_punch").strip().lower(), AUDIO_MASTER_PRESETS["tiktok_punch"])
    chain: list[str] = [preset["eq"]]

    if abs(pitch) > 1e-4:
        ratio = 2 ** (pitch / 12.0)
        chain.extend([
            f"asetrate={sample_rate}*{ratio:.12f}",
            f"aresample={sample_rate}",
            f"atempo={1.0 / ratio:.12f}",
        ])
    if abs(speed - 1.0) > 1e-4:
        chain.append(f"atempo={speed:.12f}")
    if normalize_lufs:
        chain.append(f"loudnorm=I={preset['target_lufs']}:TP=-1.5:LRA=8")
    if abs(gain_db) > 1e-4:
        chain.append(f"volume={gain_db:.4f}dB")
    chain.append("alimiter=limit=0.98:level=false:latency=true")
    if tail_pad_sec > 0:
        chain.append(f"apad=pad_dur={tail_pad_sec:.2f}")
    return ",".join(chain)


def process_voice_audio(
    raw_wav: Path,
    out_wav: Path,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    gain_db: float = 0.0,
    tail_pad_sec: float = 0.35,
    bgm_path: Path | None = None,
    bgm_volume: float = 0.16,
    bgm_ducking: bool = True,
    master_preset: str = "tiktok_punch",
) -> dict[str, Any]:
    """Master TTS WAV with vocal EQ preset + DSP + optional auto-ducked BGM without -6 dB amix drop."""
    ffmpeg = find_tool("ffmpeg")
    ffprobe = find_tool("ffprobe")
    probe = run_subprocess([
        ffprobe, "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate", "-of", "default=noprint_wrappers=1:nokey=1",
        str(raw_wav),
    ], timeout=30)
    try:
        sample_rate = int((probe.stdout or b"").decode().strip() or "24000")
    except ValueError:
        sample_rate = 24000

    preset_key = (master_preset or "tiktok_punch").strip().lower()
    if preset_key not in AUDIO_MASTER_PRESETS:
        preset_key = "tiktok_punch"
    target_lufs = AUDIO_MASTER_PRESETS[preset_key]["target_lufs"]

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tuned = out_wav.with_name(f".{out_wav.stem}.{uuid.uuid4().hex[:8]}.tuned.wav")
    final_tmp = out_wav.with_name(f".{out_wav.stem}.{uuid.uuid4().hex[:8]}.final.wav")

    dsp_filter = build_voice_dsp_filter(
        sample_rate, speed=speed, pitch=pitch, gain_db=gain_db, tail_pad_sec=tail_pad_sec, master_preset=preset_key,
    )
    try:
        res = run_subprocess([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(raw_wav), "-af", dsp_filter,
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(tuned),
        ], timeout=180)
        if res.returncode != 0 or not tuned.is_file():
            shutil.copyfile(raw_wav, tuned)

        voice_dur = media_duration(tuned)
        bgm_used = False
        if bgm_path and Path(bgm_path).is_file():
            bgm_vol = max(0.02, min(0.8, float(bgm_volume)))
            fade_start = max(0.0, voice_dur - 1.2)
            # CRITICAL: `normalize=0` prevents FFmpeg amix from halving vocal loudness by -6 dB!
            if bgm_ducking:
                fc = (
                    f"[0:a]asplit=2[v_main][v_sc];"
                    f"[1:a]aloop=loop=-1:size=2e+09,atrim=0:{voice_dur:.3f},asetpts=PTS-STARTPTS,"
                    f"volume={bgm_vol:.3f},afade=t=in:st=0:d=0.4,afade=t=out:st={fade_start:.3f}:d=1.2[bgm_raw];"
                    f"[bgm_raw][v_sc]sidechaincompress=threshold=0.02:ratio=6:attack=35:release=260[bgm_duck];"
                    f"[v_main][bgm_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                    f"loudnorm=I={target_lufs}:TP=-1.5:LRA=8,"
                    f"alimiter=limit=0.98:level=false:latency=true[outa]"
                )
            else:
                fc = (
                    f"[1:a]aloop=loop=-1:size=2e+09,atrim=0:{voice_dur:.3f},asetpts=PTS-STARTPTS,"
                    f"volume={bgm_vol:.3f},afade=t=in:st=0:d=0.4,afade=t=out:st={fade_start:.3f}:d=1.2[bgm_raw];"
                    f"[0:a][bgm_raw]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                    f"loudnorm=I={target_lufs}:TP=-1.5:LRA=8,"
                    f"alimiter=limit=0.98:level=false:latency=true[outa]"
                )
            mix_res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(tuned), "-i", str(bgm_path),
                "-filter_complex", fc, "-map", "[outa]",
                "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(final_tmp),
            ], timeout=240)
            if mix_res.returncode == 0 and final_tmp.is_file() and final_tmp.stat().st_size > 44:
                os.replace(final_tmp, out_wav)
                bgm_used = True
            else:
                os.replace(tuned, out_wav)
        else:
            os.replace(tuned, out_wav)
    finally:
        tuned.unlink(missing_ok=True)
        final_tmp.unlink(missing_ok=True)

    return {
        "duration_seconds": round(media_duration(out_wav), 3),
        "speed": speed,
        "pitch": pitch,
        "gain_db": gain_db,
        "master_preset": preset_key,
        "target_lufs": target_lufs,
        "bgm_used": bgm_used,
        "bgm_path": str(bgm_path) if bgm_used else None,
        "bgm_ducking": bgm_ducking if bgm_used else False,
    }


def concat_dialogue_wavs(turn_wavs: list[Path], out_wav: Path, *, gap_sec: float = 0.12) -> float:
    """Concatenate 2-speaker TTS turn WAVs cleanly with natural short conversational pauses."""
    if not turn_wavs:
        raise ValueError("ไม่มีไฟล์เสียงบทสนทนาให้รวม")
    if len(turn_wavs) == 1:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(turn_wavs[0], out_wav)
        return round(media_duration(out_wav), 3)

    ffmpeg = find_tool("ffmpeg")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_wav.with_name(f".{out_wav.stem}.{uuid.uuid4().hex[:8]}.dlg.wav")
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    for p in turn_wavs:
        args += ["-i", str(p)]
    parts: list[str] = []
    gap = max(0.0, min(0.5, float(gap_sec)))
    for i in range(len(turn_wavs)):
        pad = f",apad=pad_dur={gap:.3f}" if (gap > 0 and i + 1 < len(turn_wavs)) else ""
        parts.append(f"[{i}:a]aresample=24000,aformat=sample_fmts=s16:channel_layouts=mono{pad}[a{i}]")
    fc = ";".join(parts) + ";" + "".join(f"[a{i}]" for i in range(len(turn_wavs))) + f"concat=n={len(turn_wavs)}:v=0:a=1[outa]"
    try:
        res = run_subprocess([
            *args, "-filter_complex", fc, "-map", "[outa]",
            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(tmp),
        ], timeout=180)
        if res.returncode != 0 or not tmp.is_file():
            raise RuntimeError(f"รวมเสียงบทสนทนาไม่สำเร็จ: {(res.stderr or b'').decode('utf-8', 'replace')[-400:]}")
        os.replace(tmp, out_wav)
    finally:
        tmp.unlink(missing_ok=True)
    return round(media_duration(out_wav), 3)
