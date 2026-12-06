"""NVENC → libx264 fallback path inside render_cut."""
from __future__ import annotations

import subprocess
from pathlib import Path

import sj88_autocute.media as media
from sj88_autocute.media import render_cut

from .conftest import make_color_video


def test_render_cut_falls_back_from_nvenc_to_libx264(tmp_path: Path, monkeypatch, ffmpeg_bin: str):
    src = make_color_video(tmp_path / "src.mp4", duration=2.0, size="320x560", ffmpeg=ffmpeg_bin)
    out = tmp_path / "cut.mp4"
    plan = {
        "seconds": 1.6,
        "segments": [{"src": 0, "start": 0.1, "len": 1.6, "shot": "wide", "cx": 0.5, "cy": 0.5}],
    }

    media._ENC_CACHE.clear()
    monkeypatch.setattr(media, "has_encoder", lambda name: name == "h264_nvenc")

    real_run = media.run_subprocess
    attempts: list[str] = []

    def run_with_nvenc_fail(args, *, timeout: int = 600):
        joined = " ".join(str(a) for a in args)
        if "-encoders" in args:
            return subprocess.CompletedProcess(args, 0, b"h264_nvenc\nlibx264\n", b"")
        if "h264_nvenc" in args:
            attempts.append("h264_nvenc")
            return subprocess.CompletedProcess(args, 1, b"", b"NVENC not available in CI")
        if "libx264" in args:
            attempts.append("libx264")
            return real_run(args, timeout=timeout)
        return real_run(args, timeout=timeout)

    monkeypatch.setattr(media, "run_subprocess", run_with_nvenc_fail)

    enc = render_cut(
        {0: src},
        plan,
        out,
        width=320,
        height=560,
        fps=24,
        color_grade=False,
        look="standard",
        fit_mode="center",
        motion="none",
        transition="cut",
    )

    assert enc == "libx264"
    assert attempts == ["h264_nvenc", "libx264"]
    assert out.is_file() and out.stat().st_size > 0
