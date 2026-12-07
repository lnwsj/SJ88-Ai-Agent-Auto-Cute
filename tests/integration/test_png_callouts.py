"""Real FFmpeg and MCP checks for timed, transparent PNG lettering."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from sj88_autocute.contracts import dump_cache_state
from sj88_autocute.pipeline import AutoCuteConfig, run_autocute
from .conftest import make_color_video


@pytest.fixture
def mcp_mod(monkeypatch):
    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")
    script = Path(__file__).resolve().parents[2] / "scripts" / "mcp_server.py"
    spec = importlib.util.spec_from_file_location("mcp_png_callout_test", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _frame(path: Path, seconds: float) -> np.ndarray:
    capture = cv2.VideoCapture(str(path))
    try:
        assert capture.isOpened()
        capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        ok, frame = capture.read()
        assert ok
        return frame
    finally:
        capture.release()


def _cache(tmp_path: Path, ffmpeg_bin: str) -> Path:
    source = make_color_video(tmp_path / "source.mp4", duration=5.0, size="320x560", ffmpeg=ffmpeg_bin)
    cache = tmp_path / "cache"
    dump_cache_state({"stem": "fixture", "width": 320, "height": 560, "final_duration": 5.0,
                      "muxed_mp4": str(source), "cut_base_mp4": str(source),
                      "display_script": "test", "tts_script": "test", "cover_lines": [],
                      "visual_callouts": [], "opening_frames": [], "anchors": [],
                      "platform": "clean"}, cache / "state.json")
    return cache


def _call(mcp_mod, cache: Path, out: Path, art: Path, *, start: float = 3.2, end: float = 4.5) -> dict:
    return mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0", "id": 808, "method": "tools/call",
        "params": {"name": "autocute_patch", "arguments": {
            "cache_dir": str(cache), "output_dir": str(out), "enable_subtitles": False,
            "callouts": [{"start": start, "end": end, "text": "ข้อความ", "art_path": str(art)}],
        }},
    })


def test_png_callout_appears_only_in_requested_window(tmp_path: Path, ffmpeg_bin: str, mcp_mod):
    cache = _cache(tmp_path, ffmpeg_bin)
    art = tmp_path / "art.png"
    image = Image.new("RGBA", (450, 120), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((20, 10, 430, 110), fill=(20, 240, 30, 255))
    image.save(art)
    response = _call(mcp_mod, cache, tmp_path / "out", art)
    assert response["id"] == 808 and response["result"]["isError"] is False
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["visual_callouts"][0]["mode"] == "png_image_art"
    assert payload["visual_callouts"][0]["art_path"] == str(art.resolve())
    output = Path(payload["final_mp4"])
    for t, visible in [(3.0, False), (3.8, True), (4.8, False)]:
        img = _frame(output, t)
        # Fixture is orange; the green rectangle is present only during the PNG interval.
        region = img[:180]
        green = (region[:, :, 1] > 150) & (region[:, :, 2] < 120)
        assert bool(green.mean() > 0.02) == visible
    ass = (tmp_path / "out" / "fixture_patched.ass").read_text(encoding="utf-8")
    assert "ข้อความ" not in ass  # The requested text comes from the PNG, not ASS fallback.


def test_missing_png_is_an_error_and_does_not_fallback(tmp_path: Path, ffmpeg_bin: str, mcp_mod):
    cache = _cache(tmp_path, ffmpeg_bin)
    response = _call(mcp_mod, cache, tmp_path / "out", tmp_path / "missing.png")
    assert response["result"]["isError"] is True
    assert not list((tmp_path / "out").glob("*.mp4"))


def test_opaque_png_is_rejected(tmp_path: Path, ffmpeg_bin: str, mcp_mod):
    cache = _cache(tmp_path, ffmpeg_bin)
    art = tmp_path / "opaque.png"
    Image.new("RGB", (300, 80), "white").save(art)
    response = _call(mcp_mod, cache, tmp_path / "out", art)
    assert response["result"]["isError"] is True
    assert not list((tmp_path / "out").glob("*.mp4"))


def test_png_callout_with_too_short_window_is_rejected(tmp_path: Path, ffmpeg_bin: str, mcp_mod):
    cache = _cache(tmp_path, ffmpeg_bin)
    art = tmp_path / "transparent.png"
    Image.new("RGBA", (100, 40), (255, 255, 255, 0)).save(art)
    response = _call(mcp_mod, cache, tmp_path / "out", art, start=4.1, end=4.5)
    assert response["result"]["isError"] is True


def test_overlapping_png_callouts_are_rejected(tmp_path: Path, ffmpeg_bin: str, mcp_mod):
    cache = _cache(tmp_path, ffmpeg_bin)
    art = tmp_path / "art.png"
    image = Image.new("RGBA", (100, 40), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((5, 5, 95, 35), fill=(0, 255, 0, 255))
    image.save(art)
    response = mcp_mod.handle_rpc_request({"jsonrpc": "2.0", "id": 809, "method": "tools/call", "params": {
        "name": "autocute_patch", "arguments": {"cache_dir": str(cache), "output_dir": str(tmp_path / "out"),
        "enable_subtitles": False, "callouts": [
            {"start": 3.2, "end": 4.5, "text": "one", "art_path": str(art)},
            {"start": 3.4, "end": 4.6, "text": "two", "art_path": str(art)},
        ]}}})
    assert response["result"]["isError"] is True


def test_prompt_generator_keeps_exact_text_and_varies_per_output(tmp_path: Path):
    path = Path(__file__).resolve().parents[2] / "scripts/generate_callout_art_prompts.py"
    spec = importlib.util.spec_from_file_location("callout_prompt_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    text = "ข้อความยาวสำหรับตกแต่งต้นคริสต์มาสในช่วงเทศกาลปีใหม่"
    manifest = module.build_manifest([{"start": 3.2, "end": 5.5, "text": text}], 3, tmp_path)
    assert len(manifest["items"]) == 3
    assert len({item["expected_art_path"] for item in manifest["items"]}) == 3
    assert all(text in item["prompt"] and "two balanced lines" in item["prompt"] for item in manifest["items"])


def test_rewriting_png_text_requires_a_new_image(monkeypatch):
    from sj88_autocute import compliance
    monkeypatch.setattr(compliance, "_call_gemini_generate", lambda *args, **kwargs: (
        json.dumps({"script": "ดูแล", "callout_texts": ["ช่วยดูแล"]}, ensure_ascii=False), {}, {}))
    with pytest.raises(ValueError, match="PNG"):
        compliance.auto_rewrite_compliant(
            script="ดูแล", cover_lines=[],
            callouts=[{"start": 3.2, "end": 5.0, "text": "หายขาด", "art_path": "art.png"}],
            profile="fda_th",
        )


def test_batch_uses_the_png_assigned_to_each_output(tmp_path: Path, ffmpeg_bin: str, monkeypatch):
    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")
    input_dir = tmp_path / "input"
    for index in range(2):
        make_color_video(input_dir / f"source_{index}.mp4", duration=5.0, size="160x284", ffmpeg=ffmpeg_bin)
    art_paths = []
    for index, color in enumerate([(20, 240, 30, 255), (30, 20, 240, 255)]):
        art = tmp_path / f"art_{index}.png"
        image = Image.new("RGBA", (450, 120), (0, 0, 0, 0))
        ImageDraw.Draw(image).rectangle((20, 10, 430, 110), fill=color)
        image.save(art)
        art_paths.append(art)
    cfg = AutoCuteConfig(
        input_path=input_dir, output_dir=tmp_path / "batch", outputs=2, cut_mode="autocute",
        target_sec=5, seg_min=1, seg_max=1, audio_mode="original", trim_silence=False,
        reduce_noise=False, enable_cover=False, enable_subtitles=False, color_grade=False,
        run_verify=False, export_html=False, export_social=False, export_thumbnail=False,
        callouts_by_output=[
            [{"start": 3.2, "end": 4.6, "text": "one", "art_path": str(art_paths[0])}],
            [{"start": 3.2, "end": 4.6, "text": "two", "art_path": str(art_paths[1])}],
        ],
    )
    result = run_autocute(cfg)
    assert len(result["outputs"]) == 2
    for output, expected_path in zip(result["outputs"], art_paths):
        assert output["visual_callouts"][0]["art_path"] == str(expected_path.resolve())
        assert output["visual_callouts"][0]["mode"] == "png_image_art"
    first, second = (_frame(Path(item["final_mp4"]), 3.8)[:90] for item in result["outputs"])
    assert ((first[:, :, 1] > 150) & (first[:, :, 2] < 120)).mean() > 0.02
    assert ((second[:, :, 0] > 150) & (second[:, :, 2] < 120)).mean() > 0.02
