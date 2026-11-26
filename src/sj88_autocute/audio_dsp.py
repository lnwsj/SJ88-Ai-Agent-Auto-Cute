"""Voice DSP tuning, BGM sidechain auto-ducking, and Original-Audio silence-trim/denoise.

Ported from Voice8 `app/v4_voice_dsp.py` and `app/pf_media.py`.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any
import uuid

from .config import find_tool
from .media import has_encoder, media_duration, probe_video, run_subprocess

SILENCE_FILTER = "silencedetect=n=-40dB:d=0.65"
DENOISE_FILTER = "afftdn=nr=12:nf=-42"
EDGE_PADDING = 0.12
_SILENCE_EVENT = re.compile(r"silence_(start|end):\s*([-+\d.eE]+)")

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


def kept_sections(events: str, duration: float) -> list[tuple[float, float]]:
    """Compute non-silent sections with edge padding (ported from Voice8 pf_media.py)."""
    silent: list[tuple[float, float]] = []
    start: float | None = None
    for kind, timecode in _SILENCE_EVENT.findall(events):
        second = max(0.0, min(duration, float(timecode)))
        if kind == "start":
            start = second
        elif start is not None:
            silent.append((start, second))
            start = None
    if start is not None:
        silent.append((start, duration))

    sections: list[tuple[float, float]] = []
    cursor = 0.0
    for s, e in silent:
        cut_start = s + EDGE_PADDING if s > 0.025 else 0.0
        cut_end = e - EDGE_PADDING if e < duration - 0.025 else duration
        if cut_end - cut_start < 0.08 or cut_end <= cursor:
            continue
        if cut_start > cursor:
            sections.append((cursor, cut_start))
        cursor = cut_end
    if duration > cursor:
        sections.append((cursor, duration))
    if sum(e - s for s, e in sections) < 0.4:
        return [(0.0, duration)]
    return sections


def prepare_original_media(
    source: Path,
    out_video: Path,
    out_wav_16k: Path,
    *,
    trim_silence: bool = True,
    reduce_noise: bool = True,
) -> dict[str, Any]:
    """Prepare original-speech video (silence cut + afftdn denoise + 16kHz ASR WAV; Voice8 pf_media.py)."""
    info = probe_video(source)
    if not info.get("has_audio"):
        raise RuntimeError("คลิปต้นฉบับไม่มีแทร็กเสียง ไม่สามารถใช้โหมด --audio-mode original ได้")
    duration = float(info["duration"])
    ffmpeg = find_tool("ffmpeg")

    sections = [(0.0, duration)]
    if trim_silence:
        analysis = f"{DENOISE_FILTER},{SILENCE_FILTER}" if reduce_noise else SILENCE_FILTER
        scan = run_subprocess([
            ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "info",
            "-i", str(source), "-map", "0:a:0", "-af", analysis, "-f", "null", "-",
        ], timeout=300)
        if scan.returncode == 0:
            sections = kept_sections((scan.stderr or b"").decode("utf-8", "replace"), duration)

    cut_applied = sections != [(0.0, duration)]
    out_video.parent.mkdir(parents=True, exist_ok=True)
    out_wav_16k.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="orig_prep_") as tmpdir:
        tmp_mp4 = Path(tmpdir) / "prepared.mp4"
        args = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(source)]
        if cut_applied:
            count = len(sections)
            a_pre = f"asetpts=PTS-STARTPTS,{DENOISE_FILTER}" if reduce_noise else "asetpts=PTS-STARTPTS"
            v_labels = "".join(f"[v{i}]" for i in range(count))
            a_labels = "".join(f"[a{i}]" for i in range(count))
            graph = [
                f"[0:v:0]setpts=PTS-STARTPTS,split={count}{v_labels}",
                f"[0:a:0]{a_pre},asplit={count}{a_labels}",
            ]
            for i, (s, e) in enumerate(sections):
                graph.append(f"[v{i}]trim=start={s:.6f}:end={e:.6f},setpts=PTS-STARTPTS[vt{i}]")
                graph.append(f"[a{i}]atrim=start={s:.6f}:end={e:.6f},asetpts=PTS-STARTPTS[at{i}]")
            pairs = "".join(f"[vt{i}][at{i}]" for i in range(count))
            graph.append(f"{pairs}concat=n={count}:v=1:a=1[joined][outa]")
            graph.append("[joined]pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p[outv]")
            script_file = Path(tmpdir) / "timeline.txt"
            script_file.write_text(";\n".join(graph), encoding="ascii")
            args += ["-filter_complex_script", str(script_file), "-map", "[outv]", "-map", "[outa]"]
        else:
            args += ["-map", "0:v:0", "-map", "0:a:0", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p"]
            if reduce_noise:
                args += ["-af", f"{DENOISE_FILTER},loudnorm=I=-15:TP=-1.5:LRA=9"]

        enc = "h264_nvenc" if has_encoder("h264_nvenc") else "libx264"
        enc_args = (
            ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19", "-b:v", "0"]
            if enc == "h264_nvenc"
            else ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]
        )
        args += [*enc_args, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp_mp4)]
        res = run_subprocess(args, timeout=600)
        if res.returncode != 0 or not tmp_mp4.is_file():
            raise RuntimeError(f"เตรียมคลิปเสียงต้นฉบับไม่สำเร็จ: {(res.stderr or b'').decode('utf-8', 'replace')[-400:]}")
        shutil.copyfile(tmp_mp4, out_video)

    # Extract 16kHz mono PCM WAV for Whisper ASR
    wav_res = run_subprocess([
        ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-i", str(out_video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_wav_16k),
    ], timeout=180)
    if wav_res.returncode != 0 or not out_wav_16k.is_file():
        raise RuntimeError("แยกไฟล์เสียง 16kHz จากคลิปต้นฉบับไม่สำเร็จ")

    prepared_info = probe_video(out_video)
    return {
        "trim_silence": trim_silence,
        "reduce_noise": reduce_noise,
        "silence_cut_applied": cut_applied,
        "source_duration": duration,
        "processed_duration": prepared_info["duration"],
        "trimmed_seconds": round(max(0.0, duration - float(prepared_info["duration"])), 3) if cut_applied else 0.0,
        "kept_sections": [[round(s, 3), round(e, 3)] for s, e in sections] if cut_applied else [],
    }


SFX_KINDS = ("pop", "whoosh", "whoosh_out", "impact_sub", "riser", "ding_cta")


def _load_custom_sfx_mono(kind: str, sample_rate: int, custom_sfx_dir: Path | None = None):
    """Optionally load a user-supplied real WAV from `assets/sfx/<kind>.wav` (resampled cleanly)."""
    import wave
    import numpy as np

    candidates = []
    if custom_sfx_dir:
        candidates.append(Path(custom_sfx_dir) / f"{kind}.wav")
    candidates.append(Path(__file__).resolve().parents[2] / "assets" / "sfx" / f"{kind}.wav")
    for p in candidates:
        if p.is_file():
            try:
                with wave.open(str(p), "rb") as wf:
                    sr = wf.getframerate()
                    ch = wf.getnchannels()
                    sw = wf.getsampwidth()
                    if sw != 2:
                        continue
                    raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
                    if ch > 1:
                        raw = raw.reshape(-1, ch).mean(axis=1)
                    if sr != sample_rate and len(raw) > 2:
                        new_len = max(2, int(round(len(raw) * sample_rate / sr)))
                        raw = np.interp(np.linspace(0, len(raw) - 1, new_len), np.arange(len(raw)), raw).astype(np.float32)
                    return raw
            except Exception:
                continue
    return None


def synthesize_sfx_track(
    duration: float,
    events: list[tuple[float, str]],
    out_wav: Path,
    *,
    sample_rate: int = 48000,
    custom_sfx_dir: Path | None = None,
) -> Path:
    """Synthesize rich motion-synced commercial SFX (`pop`, `whoosh`, `whoosh_out`, `impact_sub`, `riser`, `ding_cta`)
    with automatic drop-in override from `assets/sfx/<kind>.wav` when present."""
    import wave
    import numpy as np

    total_samples = max(sample_rate, int(round(max(0.5, float(duration)) * sample_rate)))
    buf = np.zeros(total_samples, dtype=np.float32)
    rng = np.random.default_rng(88)
    cache_custom: dict[str, Any] = {}

    for ts, raw_kind in events:
        kind = str(raw_kind or "pop").strip().lower()
        idx = int(round(max(0.0, float(ts)) * sample_rate))
        if idx >= total_samples:
            continue

        if kind not in cache_custom:
            cache_custom[kind] = _load_custom_sfx_mono(kind, sample_rate, custom_sfx_dir)
        sig = cache_custom[kind]

        if sig is None:
            if kind == "pop":
                # Punchy bright bubble pop: 280Hz -> 860Hz over 65ms + harmonic click
                n = int(round(0.065 * sample_rate))
                t = np.linspace(0.0, 0.065, n, endpoint=False, dtype=np.float32)
                freq = 280.0 + (860.0 - 280.0) * (t / 0.065) ** 0.75
                phase = 2.0 * math.pi * np.cumsum(freq) / sample_rate
                env = np.sin(math.pi * (t / 0.065)) ** 1.25
                sig = (0.42 * (0.8 * np.sin(phase) + 0.25 * np.sin(2.0 * phase)) * env).astype(np.float32)
            elif kind == "impact_sub":
                # Warm cinematic sub-bass thump: 105Hz -> 42Hz over 260ms
                n = int(round(0.260 * sample_rate))
                t = np.linspace(0.0, 0.260, n, endpoint=False, dtype=np.float32)
                freq = 42.0 + 63.0 * np.exp(-t * 18.0)
                phase = 2.0 * math.pi * np.cumsum(freq) / sample_rate
                env = np.minimum(1.0, t / 0.012) * np.exp(-t * 9.5)
                sig = (0.58 * np.sin(phase) * env).astype(np.float32)
            elif kind == "ding_cta":
                # Crisp dual-harmonic sparkle bell (1175Hz + 1760Hz + 2349Hz) over 340ms
                n = int(round(0.340 * sample_rate))
                t = np.linspace(0.0, 0.340, n, endpoint=False, dtype=np.float32)
                env = np.minimum(1.0, t / 0.008) * np.exp(-t * 9.0)
                sig = (
                    0.34 * (0.55 * np.sin(2 * math.pi * 1175.0 * t)
                            + 0.30 * np.sin(2 * math.pi * 1760.0 * t)
                            + 0.15 * np.sin(2 * math.pi * 2349.0 * t)) * env
                ).astype(np.float32)
            elif kind == "riser":
                # Smooth 480ms tension pitch-sweep riser building into CTA / climax
                n = int(round(0.480 * sample_rate))
                t = np.linspace(0.0, 0.480, n, endpoint=False, dtype=np.float32)
                p = t / 0.480
                freq = 220.0 + 980.0 * (p ** 2.2)
                phase = 2.0 * math.pi * np.cumsum(freq) / sample_rate
                noise = rng.standard_normal(n).astype(np.float32)
                k = np.ones(15, dtype=np.float32) / 15.0
                air = np.convolve(noise, k, mode="same")
                air = air / (float(np.max(np.abs(air))) or 1.0)
                env = (p ** 1.9) * np.minimum(1.0, (1.0 - p) * 14.0)
                sig = (0.34 * (0.65 * np.sin(phase) + 0.35 * air) * env).astype(np.float32)
            elif kind == "whoosh_out":
                # Crisp upward whip-out air sweep over 250ms (synced to cover fly-out!)
                n = int(round(0.250 * sample_rate))
                t = np.linspace(0.0, 0.250, n, endpoint=False, dtype=np.float32)
                p = t / 0.250
                noise = rng.standard_normal(n).astype(np.float32)
                k = np.ones(9, dtype=np.float32) / 9.0
                air = np.convolve(np.convolve(noise, k, mode="same"), k, mode="same")
                air = air / (float(np.max(np.abs(air))) or 1.0)
                tonal = np.sin(2.0 * math.pi * np.cumsum(240.0 + 680.0 * p) / sample_rate)
                env = np.sin(math.pi * p) ** 1.5
                sig = (0.42 * (0.72 * air + 0.28 * tonal) * env).astype(np.float32)
            else:  # whoosh
                n = int(round(0.200 * sample_rate))
                noise = rng.standard_normal(n).astype(np.float32)
                k = np.ones(11, dtype=np.float32) / 11.0
                smooth = np.convolve(np.convolve(noise, k, mode="same"), k, mode="same")
                t = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
                env = np.sin(math.pi * t) ** 1.7
                peak = float(np.max(np.abs(smooth)) or 1.0)
                sig = (0.36 * (smooth / peak) * env).astype(np.float32)

        end = min(total_samples, idx + len(sig))
        buf[idx:end] += sig[:end - idx]

    buf = np.clip(buf, -0.95, 0.95)
    pcm = (buf * 32767.0).astype("<i2")
    stereo = np.repeat(pcm[:, None], 2, axis=1)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo.tobytes())
    return out_wav


def mix_sfx_into_wav(
    voice_wav: Path,
    events: list[tuple[float, str]],
    out_wav: Path,
    *,
    sfx_volume: float = 0.20,
) -> dict[str, Any]:
    """Overlay procedural pop/whoosh SFX cleanly below voice without affecting duration or loudness."""
    if not events:
        if voice_wav.resolve() != out_wav.resolve():
            shutil.copyfile(voice_wav, out_wav)
        return {"sfx_used": False, "event_count": 0}

    dur = max(0.5, media_duration(voice_wav))
    vol = max(0.04, min(0.50, float(sfx_volume)))
    ffmpeg = find_tool("ffmpeg")
    with tempfile.TemporaryDirectory(prefix="sfx_mix_") as tmpdir:
        sfx_wav = synthesize_sfx_track(dur, events, Path(tmpdir) / "sfx.wav")
        tmp_out = out_wav.with_name(f".{out_wav.stem}.{uuid.uuid4().hex[:8]}.sfx.wav")
        fc = (
            f"[1:a]volume={vol:.3f}[sfx];"
            f"[0:a][sfx]amix=inputs=2:duration=first:normalize=0,"
            f"alimiter=limit=0.98:level=false:latency=true[outa]"
        )
        try:
            res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(voice_wav), "-i", str(sfx_wav),
                "-filter_complex", fc, "-map", "[outa]",
                "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(tmp_out),
            ], timeout=180)
            if res.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 44:
                os.replace(tmp_out, out_wav)
                return {"sfx_used": True, "event_count": len(events), "sfx_volume": vol}
        finally:
            tmp_out.unlink(missing_ok=True)
    if voice_wav.resolve() != out_wav.resolve():
        shutil.copyfile(voice_wav, out_wav)
    return {"sfx_used": False, "event_count": 0}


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
