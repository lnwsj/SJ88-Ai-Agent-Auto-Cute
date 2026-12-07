"""Exercise varied source selection and the original-audio render path."""
from __future__ import annotations

import json
import importlib.util
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from sj88_autocute.media import plan_varied_autocute_outputs, probe_video, render_cut
from sj88_autocute.pipeline import AutoCuteConfig, run_autocute


@pytest.fixture
def mcp_mod(monkeypatch):
    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")
    script = Path(__file__).resolve().parents[2] / "scripts" / "mcp_server.py"
    spec = importlib.util.spec_from_file_location("mcp_varied_test", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_varied_plans_use_all_sources_without_overlap_within_each_output():
    durations = [12.52, 15.23, 13.67, 12.84, 16.63, 16.97]
    sources = [{"index": i, "seconds": duration} for i, duration in enumerate(durations)]
    plans, stats = plan_varied_autocute_outputs(sources, 6, 12.0, 1.2, 1.8, 42)
    assert stats["requested_shots_per_output"] == 10
    assert stats["reuse_between_outputs_allowed"] is True
    for plan in plans:
        shots = plan["segments"]
        assert len(shots) == 10
        assert {shot["src"] for shot in shots} == set(range(6))
        assert all(a["src"] != b["src"] for a, b in zip(shots, shots[1:]))
        assert plan["seconds"] == pytest.approx(12.0, abs=0.01)
        for source in range(6):
            windows = sorted((s["start"], s["start"] + s["len"]) for s in shots if s["src"] == source)
            assert all(0 <= start < end <= durations[source] + 0.002 for start, end in windows)
            assert all(a[1] <= b[0] + 0.002 for a, b in zip(windows, windows[1:]))
    assert len({json.dumps(p["segments"], sort_keys=True) for p in plans}) == 6
    assert plan_varied_autocute_outputs(sources, 6, 12.0, 1.2, 1.8, 42)[0] == plans


def test_varied_planner_reports_insufficient_footage():
    plans, _ = plan_varied_autocute_outputs([{"index": 0, "seconds": 2.0}], 1, 12.0, 1.2, 1.8)
    assert plans[0]["short"] is True
    with pytest.raises(ValueError):
        plan_varied_autocute_outputs([{"index": 0, "seconds": 2.0}], 1, 3.0, 0.3, 1.8)


def _source(path: Path, color: str, frequency: int, ffmpeg: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=160x284:r=30:d=2.4",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=48000:duration=2.4",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(path),
    ]
    subprocess.run(command, check=True, capture_output=True)
    return path


@pytest.mark.parametrize("transition", ["cut", "fade"])
def test_render_cut_preserves_the_matching_audio_for_each_source(tmp_path: Path, ffmpeg_bin: str, transition: str):
    red = _source(tmp_path / "red.mp4", "red", 440, ffmpeg_bin)
    blue = _source(tmp_path / "blue.mp4", "blue", 880, ffmpeg_bin)
    output = tmp_path / "cut.mp4"
    plan = {"segments": [{"src": 0, "start": 0, "len": 1}, {"src": 1, "start": 0, "len": 1}]}
    render_cut({0: red, 1: blue}, plan, output, 160, 284, color_grade=False, include_original_audio=True, transition=transition)
    info = probe_video(output)
    assert info["has_audio"]
    assert info["duration"] == pytest.approx(2.0, abs=0.08)
    pcm = subprocess.run(
        [ffmpeg_bin, "-v", "error", "-i", str(output), "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
        capture_output=True, check=True,
    ).stdout
    samples = np.frombuffer(pcm, dtype="<f4")
    for start, expected in [(0.25, 440), (1.25, 880)]:
        window = samples[int(start * 48000):int((start + 0.5) * 48000)]
        freqs = np.fft.rfftfreq(len(window), 1 / 48000)
        peak = freqs[np.argmax(np.abs(np.fft.rfft(window)))]
        assert peak == pytest.approx(expected, abs=8)


def test_render_cut_fills_silence_for_a_source_without_audio(tmp_path: Path, ffmpeg_bin: str):
    with_audio = _source(tmp_path / "with.mp4", "red", 440, ffmpeg_bin)
    without_audio = tmp_path / "without.mp4"
    subprocess.run([
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
        "-i", "color=c=blue:s=160x284:r=30:d=1.5", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-an", str(without_audio),
    ], check=True, capture_output=True)
    output = tmp_path / "cut_mixed.mp4"
    plan = {"segments": [{"src": 0, "start": 0, "len": 1}, {"src": 1, "start": 0, "len": 1}]}
    render_cut({0: with_audio, 1: without_audio}, plan, output, 160, 284, color_grade=False, include_original_audio=True)
    pcm = subprocess.run(
        [ffmpeg_bin, "-v", "error", "-i", str(output), "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
        capture_output=True, check=True,
    ).stdout
    samples = np.frombuffer(pcm, dtype="<f4")
    assert np.max(np.abs(samples[12000:36000])) > 0.01
    assert np.max(np.abs(samples[60000:84000])) < 0.001


def test_mcp_original_audio_render_uses_varied_plan(tmp_path: Path, ffmpeg_bin: str, mcp_mod):
    source_dir = tmp_path / "input"
    for index, (color, frequency) in enumerate([("red", 440), ("green", 660), ("blue", 880)]):
        _source(source_dir / f"source_{index}.mp4", color, frequency, ffmpeg_bin)
    cover = tmp_path / "badge.png"
    Image.new("RGBA", (30, 10), (255, 255, 255, 128)).save(cover)
    response = mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0", "id": 72, "method": "tools/call",
        "params": {"name": "autocute_render", "arguments": {
            "input_path": str(source_dir), "output_dir": str(tmp_path / "output"),
            "audio_mode": "original", "cut_mode": "autocute", "target_sec": 3.0,
            "seg_min": 0.5, "seg_max": 0.5, "enable_subtitles": False,
            "trim_silence": False, "reduce_noise": False,
            "cover_art_path": str(cover),
        }},
    })
    assert response["id"] == 72
    assert response["result"]["isError"] is False
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["ok"] is True
    out = payload["outputs"][0]
    assert len(out["cut_segments"]) == 6
    assert len({segment["src"] for segment in out["cut_segments"]}) == 3
    assert out["mux"]["mode"] == "original_per_segment"
    assert probe_video(Path(out["final_mp4"]))["has_audio"]


def test_voice_file_mode_still_uses_multiple_sources(tmp_path: Path, ffmpeg_bin: str, monkeypatch):
    source_dir = tmp_path / "input"
    for index, (color, frequency) in enumerate([("red", 440), ("green", 660), ("blue", 880)]):
        _source(source_dir / f"source_{index}.mp4", color, frequency, ffmpeg_bin)
    voice = tmp_path / "voice.wav"
    subprocess.run([
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
        "-i", "sine=frequency=330:sample_rate=48000:duration=3", str(voice),
    ], check=True, capture_output=True)
    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")
    monkeypatch.setattr("sj88_autocute.pipeline.anchors_from_audio", lambda *args, **kwargs: ([], "mock", {"asr_text": "ทดสอบ"}))
    cfg = AutoCuteConfig(
        input_path=source_dir, output_dir=tmp_path / "output_voice", voice_file=voice,
        cut_mode="autocute", target_sec=3.0, seg_min=0.5, seg_max=0.5,
        script_override="ทดสอบ", enable_subtitles=False, enable_cover=False,
        enable_callouts=False, color_grade=False, run_verify=False, export_html=False,
        export_thumbnail=False, export_social=False,
    )
    result = run_autocute(cfg)
    output = result["outputs"][0]
    assert len(output["cut_segments"]) >= 6
    assert len({segment["src"] for segment in output["cut_segments"]}) == 3
    assert probe_video(Path(output["final_mp4"]))["has_audio"]
