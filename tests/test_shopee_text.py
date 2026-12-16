"""Regression coverage for Shopee text planning and file integrity."""

import shutil
import subprocess

import pytest

from scripts.shopee_text_workflow import check_destination, discover
from sj88_autocute.config import detect_thai_font
from sj88_autocute.locked_voice import sha_file
from sj88_autocute.shopee_text import (
    Geometry,
    audio_packets,
    burn,
    inspect_video,
    media_gate,
    prepare_text,
    validate_cues,
    visual_gate,
)

MEDIA = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg/ffprobe with H.264 and libass required",
)


def test_shopee_safe_crop_at_different_source_aspects():
    vertical = Geometry.from_video(1080, 1920)
    assert vertical.crop == (0, 240, 1080, 1680)
    assert vertical.safe == (100, 420, 950, 1500)
    assert not vertical.contains((100, 419, 900, 501))
    assert vertical.contains((200, 430, 880, 510))
    assert Geometry.from_video(1080, 1440).crop == (0, 0, 1080, 1440)
    assert Geometry.from_video(1920, 1080).crop == (555, 0, 1365, 1080)


def test_plan_validates_literal_text_intervals():
    first = {"start": 0, "end": 1, "lines": ["ไฟโซลาร์เซลล์", "รุ่น JD-8300L"]}
    assert validate_cues([first], 2)[0].lines == tuple(first["lines"])
    with pytest.raises(ValueError, match="overlaps"):
        validate_cues([first, {**first, "start": 0.8, "end": 1.4}], 2)
    with pytest.raises(ValueError, match="outside"):
        validate_cues([{**first, "end": 2.1}], 2)
    with pytest.raises(ValueError, match="plain text"):
        validate_cues([{**first, "lines": [r"{\pos(0,0)}สินค้า"]}], 2)


def test_destination_and_name_collisions_are_rejected(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "abc.mp4").write_bytes(b"input")
    (inputs / "abc.mov").write_bytes(b"same stem")
    with pytest.raises(ValueError, match="collide"):
        discover(inputs)
    outputs = tmp_path / "destination"
    outputs.mkdir()
    f = outputs / "001_text.mp4"
    f.write_bytes(b"other output")
    with pytest.raises(ValueError, match="different file"):
        check_destination(outputs, {f.name: "0" * 64})
    check_destination(outputs, {f.name: sha_file(f)})
    (outputs / "notes.txt").write_text("unrelated", encoding="utf8")
    with pytest.raises(ValueError, match="unrelated entry"):
        check_destination(outputs, {f.name: sha_file(f)})


@MEDIA
def test_measured_text_cannot_cross_safe_box(tmp_path):
    font, _, f = detect_thai_font()
    geometry = Geometry.from_video(360, 640)
    text = {"start": 0, "end": 1, "lines": ["Shopee Store"], "y": 0.025}
    with pytest.raises(ValueError, match="outside the 3:4 safe area"):
        prepare_text(tmp_path, geometry, [text], 2, font, f)
    good = prepare_text(tmp_path, geometry, [{**text, "y": 0.19}], 2, font, f)
    assert geometry.contains(good[0]["bbox"])


@MEDIA
def test_render_keeps_vfr_and_delayed_audio_packets(tmp_path):
    source = tmp_path / "portrait input.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=360x640:r=16:d=2.25",
            "-itsoffset",
            "0.18",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=410:sample_rate=48000:d=1.94",
            "-vf",
            "settb=1/90000,setpts='PTS+if(gte(N,10),2700,0)+if(gte(N,21),5400,0)'",
            "-fps_mode",
            "passthrough",
            "-enc_time_base:v",
            "1:90000",
            "-video_track_timescale",
            "90000",
            "-movie_timescale",
            "720000",
            "-c:v",
            "libx264",
            "-threads:v",
            "1",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
    )
    picture, geo, stream, audio = inspect_video(source)
    assert len({b - a for a, b in zip(picture.pts, picture.pts[1:])}) > 1
    font, _, location = detect_thai_font()
    assets = tmp_path / "text"
    plan = prepare_text(
        assets,
        geo,
        [{"start": 0.25, "end": 1.82, "lines": ["Shopee Store"], "y": 0.16}],
        float(picture.duration),
        font,
        location,
    )
    dst = tmp_path / "finished file.mp4"
    burn(source, picture, stream, audio, assets, dst)
    checks = media_gate(source, dst, geo, picture, stream)
    assert checks["audio_tracks"] == 1 and checks["audio_packets"] > 0
    assert audio_packets(source) == audio_packets(dst)
    assert checks["pts_error_s"] == 0 and checks["output_frames"] == picture.frames
    photo = visual_gate(source, dst, geo, picture, plan, tmp_path / "media", "trial")
    assert len(photo["previews"]) == 1 and (tmp_path / photo["poster"]).is_file()
