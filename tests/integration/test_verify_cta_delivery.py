import importlib.util
import shutil
import subprocess
import json
import sys
import wave
from pathlib import Path

import numpy as np
import pytest


def test_verifier_requires_both_cta_audio_and_subtitle(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg unavailable")
    script = Path(__file__).resolve().parents[2] / "scripts" / "verify_cta_delivery.py"
    spec = importlib.util.spec_from_file_location("cta_verify_test", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wav = tmp_path / "cta.wav"
    samples = (np.sin(2 * np.pi * 317 * np.arange(12000) / 24000) * 9000).astype("<i2")
    with wave.open(str(wav), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(24000)
        out.writeframes(samples.tobytes())
    video = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=64x64:d=2:r=5",
                    "-i", str(wav), "-filter_complex", "[1:a]adelay=1000:all=1,apad=pad_dur=2[a]",
                    "-map", "0:v", "-map", "[a]", "-t", "2", "-c:v", "libx264", "-c:a", "aac", str(video)], check=True)
    srt = tmp_path / "caption.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:01,500\nกดตะกร้าได้เลย\n", encoding="utf-8")
    item = {"video": str(video), "cta_wav": str(wav), "subtitle_srt": str(srt),
            "cta_text": "กดตะกร้าได้เลย", "start_seconds": 1.0}
    assert mod.check_clip(item)["passed"] is True
    srt.write_text("1\n00:00:01,000 --> 00:00:01,250\nกดตะกร้า\nTap the basket\n\n"
                   "2\n00:00:01,250 --> 00:00:01,500\nได้เลย\nright away\n", encoding="utf-8")
    assert mod.check_clip(item)["passed"] is True
    srt.write_text("1\n00:00:00,000 --> 00:00:00,500\nกดตะกร้าได้เลย\n", encoding="utf-8")
    assert mod.check_clip(item)["checks"]["cta_subtitle_timing_matches"] is False
    srt.write_text("1\n00:00:01,000 --> 00:00:01,500\nข้อความอื่น\n", encoding="utf-8")
    assert mod.check_clip(item)["passed"] is False


def test_verifier_rejects_reused_cta_take(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[2] / "scripts" / "verify_cta_delivery.py"
    spec = importlib.util.spec_from_file_location("cta_duplicate_test", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wav = tmp_path / "same.wav"
    wav.write_bytes(b"same take")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"clips": [{"cta_wav": str(wav)}, {"cta_wav": str(wav)}]}), encoding="utf-8")
    report = tmp_path / "report.json"
    monkeypatch.setattr(mod, "check_clip", lambda item: {"passed": True})
    monkeypatch.setattr(sys, "argv", [str(script), str(manifest), "--output", str(report)])
    assert mod.main() == 1
    assert json.loads(report.read_text(encoding="utf-8"))["distinct_cta_takes"] is False
