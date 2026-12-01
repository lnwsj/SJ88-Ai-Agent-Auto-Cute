"""The QR sticker must remain opaque on the first and last encoded frames."""

import subprocess

import numpy as np

from app2.auto_qr import append_censor_ass
from sj88_autocute.config import find_tool
from sj88_autocute.subtitles import write_ass


def test_qr_sticker_covers_both_boundaries(tmp_path):
    ass = tmp_path / "mask.ass"
    width, height = 160, 256
    write_ass([], ass, width=width, height=height, font_family="sans-serif")
    stationary = [{"cx": .5, "cy": .5, "w": .22, "h": .18, "t": t} for t in (0, .2, .4)]
    append_censor_ass(ass, width=width, height=height, runs=[stationary], animate_edges=False)
    raw = subprocess.check_output([
        find_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=blue:s=160x256:r=30:d=0.4",
        "-vf", "ass=mask.ass", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ], cwd=tmp_path)
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, height, width, 3)
    assert len(frames) == 12
    for frame in frames:
        region = frame[height // 2 - 8:height // 2 + 8, width // 2 - 10:width // 2 + 10]
        assert ((region[:, :, 0] > 180) & (region[:, :, 2] < 125)).mean() > .7
