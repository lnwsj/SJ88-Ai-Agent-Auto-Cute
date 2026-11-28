"""Noise removal of a talking clip: the DeepFilterNet3 helper process, the afftdn fallback, time alignment and the
noise-floor measurement (real FFmpeg + the real model; the network tests skip when it is not installed)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.audio_dsp import DENOISE_MODES, deepfilter_available, denoise_wav, noise_floor, resolve_mode  # noqa: E402
from sj88_autocute.audio_dsp import denoise as denoise_module  # noqa: E402
from sj88_autocute.config import find_tool  # noqa: E402
from sj88_autocute.pipeline.settings import AutoCuteConfig  # noqa: E402

FFMPEG = find_tool("ffmpeg")
RATE = 48000
SYLLABLE, PERIOD = 0.22, 0.4  # a syllable this long, this often


def write_wav(path: Path, mono: np.ndarray) -> Path:
    stereo = np.repeat(np.asarray(mono, dtype="<f4")[:, None], 2, axis=1)
    subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s16le", str(path)], input=np.ascontiguousarray(stereo).tobytes(), check=True)
    return path


def read_wav(path: Path) -> np.ndarray:
    raw = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(path), "-af",
                          "aformat=channel_layouts=stereo,pan=mono|c0=0.5*c0+0.5*c1", "-ar", str(RATE), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4")


def db(value: float) -> float:
    return 10 * np.log10(max(float(value), 1e-12))


def toy_voice(seconds: float = 4.0) -> np.ndarray:
    """Syllables with a pitch glide and a raised-cosine envelope. (A steady tone would not do: to the network that is
    electrical hum, and hum is exactly what it removes.)"""
    time = np.arange(int(seconds * RATE)) / RATE
    position = time % PERIOD
    envelope = np.where(position < SYLLABLE, 0.5 - 0.5 * np.cos(2 * np.pi * position / SYLLABLE), 0.0)
    pitch = 120 + 30 * np.sin((time // PERIOD) * 1.7) + 50 * (position / SYLLABLE)
    phase = 2 * np.pi * np.cumsum(pitch) / RATE
    voice = sum(1.0 / harmonic ** 0.6 * np.sin(harmonic * phase) for harmonic in range(1, 20)) * envelope
    return (voice / np.abs(voice).max() * 0.5).astype(np.float64)


def in_noise(voice: np.ndarray, noise_dbfs: float, seed: int = 2) -> np.ndarray:
    return voice + np.random.default_rng(seed).standard_normal(len(voice)) * 10 ** (noise_dbfs / 20)


def lag_ms(out: np.ndarray, reference: np.ndarray) -> float:
    """Offset of `out` from the clean `reference` in ms: the peak of their cross-correlation within +-20 ms."""
    x, y = out - out.mean(), reference - reference.mean()
    corr = np.fft.irfft(np.fft.rfft(x, 2 * len(x)) * np.conj(np.fft.rfft(y, 2 * len(y))))
    corr = np.concatenate([corr[-960:], corr[:961]])
    return (int(np.argmax(corr)) - 960) / RATE * 1000


def band_level(signal: np.ndarray, low: int, high: int) -> float:
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal)))) ** 2
    freqs = np.fft.rfftfreq(len(signal), 1 / RATE)
    return db(spectrum[(freqs >= low) & (freqs < high)].sum())


def test_modes_resolve_and_auto_follows_the_installation(monkeypatch):
    assert DENOISE_MODES == ("auto", "df", "fftdn", "off")
    assert resolve_mode("auto") == ("deepfilternet3" if deepfilter_available() else "afftdn")
    assert resolve_mode("df") == "deepfilternet3" and resolve_mode("fftdn") == "afftdn" and resolve_mode("off") == "off"
    monkeypatch.setattr(denoise_module, "deepfilter_available", lambda: False)
    assert resolve_mode("auto") == "afftdn"
    with pytest.raises(ValueError, match="unknown denoise mode"):
        resolve_mode("loud")
    assert AutoCuteConfig(Path("clip.mp4"), Path("out")).speech_denoise == "auto"


def test_off_copies_the_track(tmp_path):
    source = write_wav(tmp_path / "in.wav", in_noise(toy_voice(), -45))
    target = tmp_path / "out.wav"
    assert denoise_wav(source, target, "off") == {"tool": "off"}
    assert target.read_bytes() == source.read_bytes()
    assert denoise_wav(source, source, "off") == {"tool": "off"} and source.is_file()


def test_afftdn_fallback_lowers_quiet_noise_and_keeps_time(tmp_path):
    noisy = in_noise(toy_voice(), -45)
    source = write_wav(tmp_path / "in.wav", noisy)
    target = tmp_path / "out.wav"
    assert denoise_wav(source, target, "fftdn") == {"tool": "afftdn"}
    out = read_wav(target).astype(np.float64)
    assert len(out) == len(noisy)
    assert abs(lag_ms(out, noisy)) <= 1                          # FFmpeg's afftdn is 25 ms late by itself
    assert noise_floor(target) < noise_floor(source) - 3
    assert band_level(out, 100, 3000) == pytest.approx(band_level(noisy, 100, 3000), abs=1)   # the voice is not touched


def test_a_failed_deepfilter_run_falls_back_to_afftdn(tmp_path, monkeypatch):
    def boom(source, target):
        raise RuntimeError("no CUDA device")
    monkeypatch.setattr(denoise_module, "_run_deepfilter", boom)
    source = write_wav(tmp_path / "in.wav", in_noise(toy_voice(), -45))
    target = tmp_path / "out.wav"
    receipt = denoise_wav(source, target, "auto")
    assert receipt == {"tool": "afftdn", "fallback_from": "deepfilternet3", "error": "no CUDA device"}
    assert len(read_wav(target)) == 4 * RATE and not list(tmp_path.glob(".*.wav"))   # no temp file left behind


def test_noise_floor_is_the_level_of_the_pauses(tmp_path):
    time = np.arange(3 * RATE) / RATE
    quiet = np.random.default_rng(5).standard_normal(len(time)) * 10 ** (-60 / 20)
    loud = np.where(((time % 1.0) < 0.5), 0.3 * np.sin(2 * np.pi * 220 * time), 0.0) + quiet
    # the 10th percentile of 50 ms frames sits about 5 dB under the mean level of stationary noise
    assert noise_floor(write_wav(tmp_path / "pauses.wav", loud)) == pytest.approx(-65, abs=3)


@pytest.mark.skipif(not deepfilter_available(), reason="DeepFilterNet3 is not installed")
def test_deepfilter_removes_noise_and_keeps_the_voice(tmp_path):
    voice = toy_voice()
    noisy = in_noise(voice, -35)
    source = write_wav(tmp_path / "in.wav", noisy)
    target = tmp_path / "out.wav"
    receipt = denoise_wav(source, target, "auto")
    assert receipt["tool"] == "deepfilternet3" and receipt["model"] == "DeepFilterNet3"
    out = read_wav(target).astype(np.float64)
    assert len(out) == len(noisy)
    assert abs(lag_ms(out, voice)) <= 1                          # sample-aligned with the picture
    assert noise_floor(target) < noise_floor(source) - 12
    syllables = np.abs(voice) > 0.1 * np.abs(voice).max()
    assert abs(band_level(out[syllables], 100, 3000) - band_level(voice[syllables], 100, 3000)) < 3
