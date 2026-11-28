"""Noise removal for a talking clip: DeepFilterNet3 when it is installed, FFmpeg's `afftdn` otherwise.

A presenter clip recorded outdoors carries wind, hum and whatever happened nearby; `afftdn` (a spectral
subtraction) only trims such noise by a few dB and a stronger setting bends the voice itself. DeepFilterNet3
(https://github.com/Rikorose/DeepFilterNet, MIT / Apache-2.0) is a small network trained exactly for speech in
noise: on the 2026-11-29 night clips it lowered the noise between phrases by 17-34 dB more than `afftdn` while the
voice spectrum moved by 1-2 dB. It runs in a short-lived helper process (`python -m sj88_autocute.audio_dsp.denoise
IN OUT`): torch never enters the render process, and a failure simply falls back to `afftdn`.

Installing it: `pip install --no-deps deepfilternet==0.5.6 deepfilterlib==0.5.6`. Without dependencies on purpose —
the package pins numpy < 2 and still imports a torchaudio module that no longer exists; both are shimmed here
(`_import_deepfilter`). The pretrained model ships with the repository in `models/DeepFilterNet3`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from ..media import find_tool, media_duration, run_subprocess
from .original_audio import DENOISE_FILTER
from .speech import vad_segments

MODEL_DIR = Path(__file__).resolve().parent / "models" / "DeepFilterNet3"
RATE = 48000
MODES = ("auto", "df", "fftdn", "off")
WARM_UP_SAMPLES = RATE * 100 // 1000
FFTDN_SHIFT_MS = 25  # FFmpeg 9's afftdn hands its output over 1200 samples late; the fallback drops that lead
TOOLS = {"auto": "auto", "df": "deepfilternet3", "deepfilternet3": "deepfilternet3", "fftdn": "afftdn", "off": "off"}


def deepfilter_available() -> bool:
    """The bundled model is there and `df`, `libdf` and `torch` are importable — checked without importing torch."""
    if not (MODEL_DIR / "config.ini").is_file() or not (MODEL_DIR / "checkpoints").is_dir():
        return False
    import importlib.util

    try:
        return all(importlib.util.find_spec(name) is not None for name in ("df", "libdf", "torch"))
    except (ImportError, ValueError):  # a broken package on sys.path
        return False


def resolve_mode(mode: str) -> str:
    """The tool a mode names: `auto` is DeepFilterNet3 when it is installed and `afftdn` otherwise."""
    if mode not in MODES:
        raise ValueError(f"unknown denoise mode {mode!r} (expected one of {', '.join(MODES)})")
    tool = TOOLS[mode]
    return ("deepfilternet3" if deepfilter_available() else "afftdn") if tool == "auto" else tool


def _run_ffmpeg(source: Path, target: Path, chain: str) -> None:
    duration = media_duration(source)
    # FFmpeg 9's afftdn hands its output over 1200 samples late: drop that lead and pad the end back to the source length
    aligned = f"atrim=start={FFTDN_SHIFT_MS / 1000:.3f},asetpts=PTS-STARTPTS,apad=whole_dur={duration:.6f}"
    res = run_subprocess([find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(source),
                          "-af", f"{chain},{aligned}", "-t", f"{duration:.6f}",
                          "-ar", str(RATE), "-ac", "2", "-c:a", "pcm_s16le", str(target)], timeout=600)
    if res.returncode != 0 or not target.is_file():
        raise RuntimeError(f"ตัดเสียงรบกวน (afftdn) ไม่สำเร็จ: {(res.stderr or b'').decode('utf-8', 'replace')[-300:]}")


def _run_deepfilter(source: Path, target: Path) -> dict[str, Any]:
    """The helper process: `python -m sj88_autocute.audio_dsp.denoise IN OUT` prints one JSON line."""
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(root), os.environ.get("PYTHONPATH", "")]))}
    res = subprocess.run([sys.executable, "-m", "sj88_autocute.audio_dsp.denoise", str(source.resolve()), str(target.resolve())],
                         capture_output=True, timeout=900, env=env, check=False, cwd=tempfile.gettempdir())
    lines = (res.stdout or b"").decode("utf-8", "replace").strip().splitlines()
    if res.returncode != 0 or not lines or not target.is_file():
        errors = (res.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(errors[-1] if errors else f"exit code {res.returncode}")
    return json.loads(lines[-1])


def denoise_wav(source: Path, out_wav: Path, mode: str = "auto") -> dict[str, Any]:
    """Remove the background noise of a 48 kHz stereo PCM WAV (`out_wav` may be `source`); returns the manifest receipt."""
    tool = resolve_mode(mode)
    receipt: dict[str, Any] = {"tool": tool}
    if tool == "off":
        if out_wav.resolve() != source.resolve():
            shutil.copyfile(source, out_wav)
        return receipt
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_wav.with_name(f".{out_wav.stem}.denoise.{uuid.uuid4().hex[:8]}.wav")
    try:
        if tool == "deepfilternet3":
            try:
                receipt.update(_run_deepfilter(source, tmp))
            except (OSError, RuntimeError, ValueError) as error:  # keep the render alive on a machine without it
                detail = str(error).strip().splitlines()[-1][-160:] if str(error).strip() else type(error).__name__
                print(f"[denoise] DeepFilterNet3 ไม่สำเร็จ ({detail}) — ใช้ afftdn แทน", file=sys.stderr, flush=True)
                receipt = {"tool": "afftdn", "fallback_from": "deepfilternet3", "error": detail}
                tool = "afftdn"
        if tool == "afftdn":
            _run_ffmpeg(source, tmp, DENOISE_FILTER)
        os.replace(tmp, out_wav)
    finally:
        tmp.unlink(missing_ok=True)
    return receipt


def _mono(path: Path, rate: int) -> np.ndarray:
    """(L + R) / 2 — FFmpeg's `-ac 1` stereo downmix is 3 dB louder than that for a mono source recorded on both channels."""
    raw = subprocess.run([find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(path), "-vn", "-af",
                          "aformat=channel_layouts=stereo,pan=mono|c0=0.5*c0+0.5*c1", "-ar", str(rate), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4")


def noise_floor(path: Path) -> float:
    """The noise a viewer hears between phrases: 10th percentile of the 50 ms frame level over the frames the voice
    activity detector marks as pause (dBFS); NaN when the track has (almost) no pause."""
    segments, detector = vad_segments(path)
    if detector != "silero":
        return float("nan")
    samples = _mono(path, 16000).astype(np.float64)
    frame = 800  # 50 ms at 16 kHz
    frames = samples[: len(samples) // frame * frame].reshape(-1, frame)
    speech = np.zeros(len(frames), dtype=bool)
    for start, end in segments:
        speech[int(start * 20):int(end * 20) + 1] = True
    pause = frames[~speech]
    if len(pause) < 4:
        return float("nan")
    level = (pause ** 2).mean(axis=1)
    return round(float(10 * np.log10(max(float(np.percentile(level, 10)), 1e-12))), 1)


def _read_pcm(path: Path) -> np.ndarray:
    raw = subprocess.run([find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "2",
                          "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2)


def _write_pcm(samples: np.ndarray, target: Path) -> None:
    subprocess.run([find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "2",
                    "-i", "-", "-c:a", "pcm_s16le", str(target)], input=np.ascontiguousarray(samples, dtype="<f4").tobytes(), check=True)


def _import_deepfilter():
    """Import `df.enhance` with what this stack lacks shimmed: torchaudio (optional) and its module
    `torchaudio.backend.common.AudioMetaData`, removed in torchaudio 2.9 but imported by `df.io` at import time."""
    import importlib
    import types

    try:
        torchaudio = importlib.import_module("torchaudio")
    except ImportError:
        torchaudio = types.ModuleType("torchaudio")
        sys.modules["torchaudio"] = torchaudio
    if not hasattr(torchaudio, "backend"):
        common = types.ModuleType("torchaudio.backend.common")
        common.AudioMetaData = type("AudioMetaData", (), {})
        backend = types.ModuleType("torchaudio.backend")
        backend.common = common
        torchaudio.backend = backend
        sys.modules["torchaudio.backend"] = backend
        sys.modules["torchaudio.backend.common"] = common
    import torch
    from df.enhance import enhance, init_df

    return torch, enhance, init_df


def deepfilter(source: Path, target: Path) -> dict[str, Any]:
    """DeepFilterNet3 over a 48 kHz stereo track; output sample-aligned with the input (`pad=True`)."""
    torch, enhance, init_df = _import_deepfilter()
    audio = _read_pcm(source)
    warm_up = np.zeros((WARM_UP_SAMPLES, 2), dtype=np.float32)   # the network's first decisions are made before it has
    padded = np.concatenate([warm_up, audio, warm_up])           # heard any context: give it silence to settle in
    model, df_state, _ = init_df(model_base_dir=str(MODEL_DIR), config_allow_defaults=True, log_file=None, log_level="ERROR")
    with torch.no_grad():
        cleaned = enhance(model, df_state, torch.from_numpy(np.ascontiguousarray(padded.T)), pad=True)
    out = np.clip(cleaned.cpu().numpy().T[WARM_UP_SAMPLES:WARM_UP_SAMPLES + len(audio)], -1.0, 1.0).astype(np.float32)
    peak = float(np.abs(out).max()) if out.size else 0.0
    gain = min(1.0, 0.999 / peak) if peak else 1.0  # the filter may overshoot full scale by a fraction of a dB
    _write_pcm(out * gain, target)
    return {"tool": "deepfilternet3", "model": "DeepFilterNet3", "seconds": round(len(out) / RATE, 3),
            "gain_db": round(float(20 * np.log10(gain)), 2), "device": str(next(model.parameters()).device)}


__all__ = ["DENOISE_FILTER", "FFTDN_SHIFT_MS", "MODES", "MODEL_DIR", "deepfilter", "deepfilter_available", "denoise_wav", "noise_floor",
           "resolve_mode"]


if __name__ == "__main__":  # helper process of `denoise_wav`: `python -m sj88_autocute.audio_dsp.denoise IN OUT`
    print(json.dumps(deepfilter(Path(sys.argv[-2]), Path(sys.argv[-1]))))
