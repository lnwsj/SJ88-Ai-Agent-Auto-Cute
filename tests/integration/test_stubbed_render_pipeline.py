"""End-to-end render with stubbed TTS/Whisper (real ffmpeg mux/burn on a tiny clip)."""
from __future__ import annotations

from pathlib import Path

from sj88_autocute.pipeline import AutoCuteConfig, run_autocute

from .conftest import make_color_video, make_silent_wav_bytes


def test_stubbed_render_keep_mode_writes_manifest_and_mp4(tmp_path: Path, monkeypatch, ffmpeg_bin: str):
    src = make_color_video(tmp_path / "input" / "clip.mp4", duration=2.5, size="360x640", ffmpeg=ffmpeg_bin)
    out_dir = tmp_path / "output"
    wav_bytes = make_silent_wav_bytes(1.1)

    def fake_tts(text, *, voice="Zephyr", output_wav=None, **kwargs):
        if output_wav is not None:
            Path(output_wav).parent.mkdir(parents=True, exist_ok=True)
            Path(output_wav).write_bytes(wav_bytes)
        return wav_bytes, {
            "provider": "gemini_38_mock",
            "model": "gemini-3.8-flash-tts",
            "voice": voice,
            "voice_label": voice,
            "tone_profile": kwargs.get("tone_profile", "tiktok"),
            "style": "mock",
            "api_key_slot": 1,
            "duration_seconds": 1.1,
            "bytes": len(wav_bytes),
            "http": 200,
            "tts_used": True,
        }

    def fake_anchors(wav_path, script, **kwargs):
        text = (script or "สวัสดี").replace(" ", "") or "สวัสดี"
        # One anchor spanning the full spoken window so cue builders stay happy if used.
        return [(0.0, 1.0, text)], "mock", {
            "asr_text": text,
            "elapsed_seconds": 0.01,
            "device": "cpu",
            "model": "mock",
        }

    monkeypatch.setattr("sj88_autocute.pipeline_ops.synthesize_tts_38", fake_tts)
    monkeypatch.setattr("sj88_autocute.pipeline.anchors_from_audio", fake_anchors)
    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")

    cfg = AutoCuteConfig(
        input_path=src,
        output_dir=out_dir,
        cut_mode="keep",
        script_override="สวัสดีซอสเผ็ดอร่อยมากเลยนะ",
        enable_cover=False,
        enable_callouts=False,
        enable_subtitles=False,
        run_verify=False,
        self_retry_tts=False,
        export_thumbnail=False,
        export_social=False,
        export_html=False,
        export_zip=False,
        keep_cache=True,
        fit_pace="off",
        sfx=False,
        color_grade=False,
        platform="clean",
        aspect="source",
        motion="none",
        api_keys_raw="test-key-for-ring",
    )

    manifest = run_autocute(cfg)

    assert manifest.get("ok") is True
    assert manifest.get("schema") == "sj88.autocute.manifest.v1"
    assert manifest.get("errors", []) == []
    outputs = manifest["outputs"]
    assert len(outputs) == 1
    final_mp4 = Path(outputs[0]["final_mp4"])
    assert final_mp4.is_file() and final_mp4.stat().st_size > 0
    assert (out_dir / "manifest.json").is_file()
    cache_dirs = list((out_dir / ".cache").glob("*/state.json")) if (out_dir / ".cache").is_dir() else []
    assert cache_dirs, "expected state.json for restyle/patch cache"
    assert "sj88.autocute.cache_state.v1" in cache_dirs[0].read_text(encoding="utf-8")
