"""Procedural motion-synced SFX synthesis and mixing (with `assets/sfx/<kind>.wav` overrides)."""
from __future__ import annotations

import math
import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from ..config import find_tool
from ..media import media_duration, run_subprocess


SFX_KINDS = ("pop", "whoosh", "whoosh_out", "impact_sub", "riser", "ding_cta", "swish", "boing", "zip", "boom", "ding")


def _load_custom_sfx_mono(kind: str, sample_rate: int, custom_sfx_dir: Path | None = None):
    """Optionally load a user-supplied real WAV from `assets/sfx/<kind>.wav` (resampled cleanly)."""
    import wave
    import numpy as np

    candidates = []
    if custom_sfx_dir:
        candidates.append(Path(custom_sfx_dir) / f"{kind}.wav")
    candidates.append(Path(__file__).resolve().parents[3] / "assets" / "sfx" / f"{kind}.wav")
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
    """Synthesize rich motion-synced commercial SFX (`pop`, `whoosh`, `whoosh_out`, `impact_sub`, `riser`, `ding_cta`,
    `swish`, `boing`, `zip`, `boom`, `ding`)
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
            elif kind == "swish":
                # Bright airy swish over 140ms (focus-pull / flip text)
                n = int(round(0.140 * sample_rate))
                p = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
                noise = rng.standard_normal(n).astype(np.float32)
                k = np.ones(5, dtype=np.float32) / 5.0
                air = np.convolve(noise, k, mode="same")
                air = air - np.concatenate((np.zeros(1, dtype=np.float32), air[:-1]))  # first difference = high-pass
                air = air / (float(np.max(np.abs(air))) or 1.0)
                tone = np.sin(2.0 * math.pi * np.cumsum(900.0 + 1700.0 * p) / sample_rate)
                env = np.sin(math.pi * p) ** 1.2
                sig = (0.34 * (0.75 * air + 0.25 * tone) * env).astype(np.float32)
            elif kind == "boing":
                # Cartoon spring "boing" over 380ms: pitch drops with a decaying wobble
                n = int(round(0.380 * sample_rate))
                t = np.linspace(0.0, 0.380, n, endpoint=False, dtype=np.float32)
                wobble = 1.0 + 0.22 * np.sin(2.0 * math.pi * 13.0 * t) * np.exp(-t * 7.0)
                freq = (165.0 + 330.0 * np.exp(-t * 9.0)) * wobble
                phase = 2.0 * math.pi * np.cumsum(freq) / sample_rate
                env = np.minimum(1.0, t / 0.006) * np.exp(-t * 6.5)
                sig = (0.46 * (np.sin(phase) + 0.3 * np.sin(2.0 * phase)) * env).astype(np.float32)
            elif kind == "zip":
                # Quick upward "zip" over 130ms (3D flip text)
                n = int(round(0.130 * sample_rate))
                t = np.linspace(0.0, 0.130, n, endpoint=False, dtype=np.float32)
                freq = 320.0 * (2600.0 / 320.0) ** (t / 0.130)
                phase = 2.0 * math.pi * np.cumsum(freq) / sample_rate
                env = np.minimum(1.0, t / 0.004) * np.exp(-t * 22.0)
                sig = (0.38 * np.sin(phase) * env).astype(np.float32)
            elif kind == "boom":
                # Deep cinematic boom over 420ms: sub drop + short crack
                n = int(round(0.420 * sample_rate))
                t = np.linspace(0.0, 0.420, n, endpoint=False, dtype=np.float32)
                freq = 34.0 + 30.0 * np.exp(-t * 11.0)
                phase = 2.0 * math.pi * np.cumsum(freq) / sample_rate
                env = np.minimum(1.0, t / 0.010) * np.exp(-t * 5.2)
                crack = rng.standard_normal(n).astype(np.float32)
                kk = np.ones(25, dtype=np.float32) / 25.0
                crack = np.convolve(crack, kk, mode="same")
                crack = crack / (float(np.max(np.abs(crack))) or 1.0)
                sig = (0.62 * np.sin(phase) * env + 0.16 * crack * np.exp(-t * 60.0)).astype(np.float32)
            elif kind == "ding":
                # Bright single bell over 650ms (word hit)
                n = int(round(0.650 * sample_rate))
                t = np.linspace(0.0, 0.650, n, endpoint=False, dtype=np.float32)
                env = np.minimum(1.0, t / 0.005) * np.exp(-t * 6.0)
                sig = (
                    0.30 * (0.62 * np.sin(2 * math.pi * 2093.0 * t)
                            + 0.28 * np.sin(2 * math.pi * 3136.0 * t)
                            + 0.10 * np.sin(2 * math.pi * 4186.0 * t)) * env
                ).astype(np.float32)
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
