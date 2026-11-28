"""FFmpeg / FFprobe helpers: subprocess runner, encoder detection, probing and frame extraction."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

from ..config import VIDEO_SUFFIXES, find_tool


_ENC_CACHE: dict[str, bool] = {}


def run_subprocess(args: list[str], *, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, check=False)


def filter_complex_args(graph: str, tmpdir: Path | None = None) -> list[str]:
    """`-filter_complex GRAPH`, or the graph read from a file when it is too long for a command line.

    FFmpeg 9 removed `-filter_complex_script`; a graph file is handed over as `-/filter_complex FILE` there
    (FFmpeg 7+), so only graphs above 8000 characters (some 60 cuts) take that road.
    """
    if len(graph) <= 8000:
        return ["-filter_complex", graph]
    path = Path(tmpdir or tempfile.gettempdir()) / f"sj88_graph_{uuid.uuid4().hex[:8]}.txt"
    path.write_text(graph, encoding="utf-8")
    return ["-/filter_complex", str(path)]


def has_encoder(name: str) -> bool:
    if name not in _ENC_CACHE:
        res = run_subprocess([find_tool("ffmpeg"), "-hide_banner", "-encoders"], timeout=30)
        _ENC_CACHE[name] = name in (res.stdout or b"").decode("utf-8", "replace")
    return _ENC_CACHE[name]


def discover_input_videos(input_path: Path) -> list[Path]:
    """Collect one video file or all sorted video files inside a directory."""
    p = Path(input_path)
    if p.is_file():
        if p.suffix.lower() not in VIDEO_SUFFIXES:
            raise ValueError(f"ไม่รองรับไฟล์ {p.name} — รองรับเฉพาะ {sorted(VIDEO_SUFFIXES)}")
        return [p]
    if p.is_dir():
        videos = sorted(
            child for child in p.iterdir()
            if child.is_file() and child.suffix.lower() in VIDEO_SUFFIXES
        )
        if not videos:
            raise FileNotFoundError(f"ไม่พบไฟล์วิดีโอในโฟลเดอร์ {p}")
        return videos
    raise FileNotFoundError(f"ไม่พบไฟล์หรือโฟลเดอร์อินพุต: {p}")


def media_duration(path: Path) -> float:
    res = run_subprocess([
        find_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ], timeout=60)
    try:
        return float((res.stdout or b"").decode().strip())
    except (ValueError, AttributeError):
        return 0.0


def probe_video(path: Path) -> dict[str, Any]:
    """Rotation-aware ffprobe (exact port of Voice8 video_routes._probe)."""
    res = run_subprocess([
        find_tool("ffprobe"), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ], timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"อ่านไฟล์วิดีโอไม่ได้: {path}")

    data = json.loads(res.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise RuntimeError(f"ไฟล์ไม่มีภาพวิดีโอ: {path}")

    def parse_fps(value: str) -> float:
        try:
            num, _, den = str(value).partition("/")
            return round(float(num) / float(den or 1), 2)
        except Exception:
            return 0.0

    rotation = 0
    for sd in video.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rotation = int(round(float(sd["rotation"])))
            except (TypeError, ValueError):
                pass
    if not rotation:
        try:
            rotation = int(float((video.get("tags") or {}).get("rotate") or 0))
        except (TypeError, ValueError):
            rotation = 0

    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width

    return {
        "duration": round(float(data.get("format", {}).get("duration") or 0), 2),
        "size": int(data.get("format", {}).get("size") or 0),
        "width": width,
        "height": height,
        "rotation": rotation,
        "codec": video.get("codec_name"),
        "fps": parse_fps(video.get("r_frame_rate") or "0/1"),
        "has_audio": bool(audio),
        "audio_codec": audio.get("codec_name") if audio else None,
        "portrait": height > width,
    }


def extract_frames(
    source: Path,
    out_dir: Path,
    *,
    count: int = 8,
    opening_seconds: float = 0.0,
    scale_width: int = 768,
) -> list[Path]:
    """Extract evenly-spaced display-oriented JPEG frames (ported from Voice8 video_routes)."""
    info = probe_video(source)
    duration = float(info.get("duration") or 0)
    if opening_seconds > 0:
        duration = min(duration, opening_seconds)
    count = max(2, min(16, int(count)))

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_tool("ffmpeg")
    paths: list[Path] = []
    for i in range(count):
        ts = duration * (i + 0.5) / count if duration > 0 else 0.0
        out = out_dir / f"f{i:02d}.jpg"
        res = run_subprocess([
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
            "-ss", f"{ts:.3f}", "-i", str(source),
            "-frames:v", "1", "-q:v", "3", "-vf", f"scale={scale_width}:-2", str(out),
        ], timeout=120)
        if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
            paths.append(out)
    if not paths:
        raise RuntimeError(f"แตกเฟรมไม่สำเร็จจาก {source}")
    return paths
