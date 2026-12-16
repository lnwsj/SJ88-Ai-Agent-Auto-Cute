"""Local regression checks for full-length picture and speech-only production."""

from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest

from scripts.single_take_workflow import editable, inventory, lint_script
from sj88_autocute.locked_voice import CTA, provider_plan, save
from sj88_autocute.single_take_media import (
    ENGLISH_CTA,
    RATE,
    arrange_voice,
    compare_timeline,
    lock_picture,
    timeline,
)


def script_cues():
    return [
        {"th": "ลองซุปชาบูถุงนี้", "en": "Try this shabu broth."},
        {"th": "ผสมน้ำตามข้างซอง", "en": "Mix as directed on the pouch."},
        {"th": CTA, "en": ENGLISH_CTA},
    ]


def test_repeat_source_requires_distinct_files(tmp_path):
    for name in ("first.mp4", "copy.mov"):
        (tmp_path / name).write_bytes(b"same source bytes")
    with pytest.raises(ValueError, match="byte-identical"):
        inventory(tmp_path)


def test_editorial_template_and_google_speech_only(tmp_path):
    picture = tmp_path / "picture/clip_001.mp4"
    picture.parent.mkdir()
    picture.write_bytes(b"local picture fixture")
    from sj88_autocute.locked_voice import sha_file

    lock = {
        "clip": 1,
        "duration": 16,
        "picture_sha256": sha_file(picture),
        "picture_path": str(picture),
        "shots": [{"source": "input.mp4", "start": 0, "end": 16}],
    }
    s = editable(lock)
    with pytest.raises(ValueError, match="product.name"):
        lint_script(lock, s)
    s.update(
        product={
            "name": "ซุปชาบู",
            "evidence": [{"at_s": 2.5, "observed": "ซองพิมพ์ชื่อซุปชาบู"}],
        },
        title="ซุปชาบูเข้มข้น",
        direction="Pitch lifts on the product, then a clear CTA.",
        cues=script_cues(),
    )
    s["tagged_text"] = lint_script(lock, s)
    assert "<short pause>" in s["tagged_text"]
    save(tmp_path / "ledger/clip_001.json", lock)
    save(tmp_path / "scripts/clip_001.json", s)
    data = provider_plan(tmp_path, 1, "google", "TAKE_TEST-001-A")
    assert data["model"] == "gemini-3.8-flash-tts"
    assert data["body"]["response_format"]["type"] == "audio"
    assert data["body"]["store"] is False
    assert [
        item["type"] for entry in data["body"]["input"] for item in entry["content"]
    ] == ["text"]
    assert (
        "product" not in data["body"]
        and data["body"]["input"][0]["content"][0]["text"] == s["tagged_text"]
    )


def test_silence_edit_preserves_the_original_spoken_samples():
    raw = np.zeros(round(3.4 * RATE), dtype=np.float32)
    starts = [0.1, 1.22, 2.36]
    samples = np.linspace(0, 1, round(0.72 * RATE), endpoint=False)
    pulse = (0.14 * np.sin(samples * 8000)).astype(np.float32)
    for t in starts:
        a = round(t * RATE)
        raw[a : a + len(pulse)] = pulse
    arranged, cues, details = arrange_voice(
        raw, {"cues": script_cues()}, {}, 4.2, starts
    )
    assert details["tempo"] == 1
    assert len(arranged) == round(4.2 * RATE)
    for cue in cues:
        i = round(cue["start"] * RATE)
        assert np.array_equal(arranged[i : i + len(pulse)], pulse)
    assert cues[-1]["text"] == CTA and cues[-1]["secondary_text"] == ENGLISH_CTA
    with pytest.raises(ValueError, match="exceeds locked picture"):
        arrange_voice(raw, {"cues": script_cues()}, {}, 2.05, starts)
    with pytest.raises(ValueError, match="unfilled"):
        arrange_voice(raw, {"cues": script_cues()}, {}, 12.0, starts)


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg and ffprobe required",
)
def test_zoom_preserves_irregular_presentation_times(tmp_path):
    raw = tmp_path / "vfr input.mp4"
    locked = tmp_path / "locked picture.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=180x320:rate=15:duration=1.6",
            "-vf",
            "settb=1/90000,setpts='PTS+if(gte(N,6),2400,0)+if(gte(N,12),6000,0)'",
            "-fps_mode",
            "passthrough",
            "-enc_time_base",
            "1:90000",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-video_track_timescale",
            "90000",
            str(raw),
        ],
        check=True,
    )
    source = timeline(raw)
    assert len({b - a for a, b in zip(source.pts, source.pts[1:])}) > 1
    data = lock_picture(raw, locked, zoom=0.07, focus_x=0.48, focus_y=0.5)
    post = timeline(locked)
    assert post.pts == source.pts
    assert data["output_frames"] == source.frames == post.frames
    assert compare_timeline(source, post)["max_pts_error_s"] == 0
    assert post.stream["width"] == 1080 and post.stream["height"] == 1920
