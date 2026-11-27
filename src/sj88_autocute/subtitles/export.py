"""SRT writer and the NVENC / x264 ASS burn-in step."""
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

from ..config import find_tool
from ..media import has_encoder, run_subprocess

from .ass_common import _srt_time


def write_srt(cues: list[dict[str, Any]], path: Path) -> None:
    rows: list[str] = []
    for i, cue in enumerate(cues, 1):
        lines = [str(i), f"{_srt_time(cue['start'])} --> {_srt_time(cue['end'])}", cue["text"]]
        if cue.get("secondary_text"):
            lines.append(str(cue["secondary_text"]))
        lines.append("")
        rows.extend(lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows), encoding="utf-8")


def _filter_path(p: Path) -> str:
    return str(p.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def burn_ass_to_mp4(
    src_mp4: Path,
    ass_path: Path,
    out_mp4: Path,
    *,
    fonts_dir: Path,
) -> str:
    """Burn ASS subtitles/cover/callouts into MP4 using h264_nvenc with libx264 fallback."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_name(f".{out_mp4.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")
    vf = f"ass='{_filter_path(ass_path)}':fontsdir='{_filter_path(fonts_dir)}'"
    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    ffmpeg = find_tool("ffmpeg")
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            enc_args = (
                ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19", "-b:v", "0"]
                if enc == "h264_nvenc"
                else ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]
            )
            res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(src_mp4), "-vf", vf, *enc_args,
                "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(tmp),
            ], timeout=900)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                os.replace(tmp, out_mp4)
                return enc
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-600:]
        raise RuntimeError(f"เผาซับ/ปกลงวิดีโอไม่สำเร็จ: {last_err}")
    finally:
        tmp.unlink(missing_ok=True)
