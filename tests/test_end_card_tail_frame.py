"""CTA End-Card must still grab the tail frame when the audio track outlasts the video stream (bug hit on 2026-11-27)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sj88_autocute.config import detect_thai_font, find_tool  # noqa: E402
from sj88_autocute.media import probe_video  # noqa: E402
from sj88_autocute.photo_reel import _video_stream_duration, append_cta_end_card  # noqa: E402


@pytest.fixture(scope="module")
def clip_with_long_audio(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """1 s colour video + 2 s silent audio: the container (audio) is a full second longer than the picture."""
    path = tmp_path_factory.mktemp("end_card") / "long_audio.mp4"
    subprocess.run([
        find_tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-f", "lavfi", "-i", "color=c=red:s=216x384:r=30:d=1.0",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=2.0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
    ], check=True)
    return path


def test_video_stream_duration_ignores_the_longer_audio_track(clip_with_long_audio: Path):
    assert probe_video(clip_with_long_audio)["duration"] == pytest.approx(2.0, abs=0.15)
    assert _video_stream_duration(clip_with_long_audio) == pytest.approx(1.0, abs=0.05)
    assert _video_stream_duration(clip_with_long_audio.with_name("missing.mp4")) == 0.0


def test_end_card_grabs_the_last_picture_frame_when_audio_outlasts_video(clip_with_long_audio: Path, tmp_path: Path):
    family, fonts_dir, _ttf = detect_thai_font()
    out = tmp_path / "with_card.mp4"
    meta = append_cta_end_card(clip_with_long_audio, out, cta_text="กดตะกร้าเลย!", sub_text="ทดสอบ", duration_sec=1.0,
                               font_family=family, fonts_dir=fonts_dir, platform="clean")
    assert meta["applied"] is True and out.is_file()
    assert _video_stream_duration(out) >= 2.5  # picture continues through the 1 s end-card
