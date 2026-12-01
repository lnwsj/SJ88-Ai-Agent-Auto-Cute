"""Render the Reels montage on the narration timeline, with a record of each edit."""

from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path

from sj88_autocute.config import find_tool
from sj88_autocute.media import has_encoder
from sj88_autocute.media.exposure import auto_exposure_filter
from sj88_autocute.media.ken_burns import ken_burns, ken_burns_expr, zoom_at
from sj88_autocute.media.render import COLOR_LOOK_PRESETS, _video_encoder_args

from .settings import HEIGHT, VIDEO_THREADS, WIDTH

FPS = 30
ZOOM_LIMIT = 1.9
ACCENT_FRAMES = 6


def _run(command: list[str], *, cwd: Path | None = None) -> None:
    result = subprocess.run(command, cwd=cwd, capture_output=True, timeout=150, check=False)
    if result.returncode:
        detail = result.stderr.decode("utf-8", "replace")[-1200:]
        raise RuntimeError(f"Creative render failed ({result.returncode}): {detail}")


def _montage(source_seconds: float, target_seconds: float) -> list[tuple[int, int]]:
    if not all(math.isfinite(value) and value > 0 for value in (source_seconds, target_seconds)):
        raise ValueError("Invalid montage duration")
    source_frames = math.floor(source_seconds * FPS) - 1
    if source_frames < 3 * FPS:
        raise ValueError("The montage needs at least three seconds of source video")
    frames = min(source_frames, round(target_seconds * FPS))
    if frames < 3 * FPS:
        raise ValueError("The montage needs at least three seconds of narration")
    count = min(12, max(3, round(frames / (FPS * 2))))
    weights = (1.12, .91, 1.04, .93)
    total = sum(weights[i % len(weights)] for i in range(count))
    edges = [0]
    progress = 0.0
    for index in range(count):
        progress += weights[index % len(weights)]
        edges.append(round(frames * progress / total))
    # Spread the kept shots across the original timeline. The source order stays
    # intact, so a cooking step that occurs later can never appear before it.
    spare = source_frames - frames
    return [(edges[i] + round(i * spare / (count - 1)), edges[i + 1] - edges[i])
            for i in range(count)]


def _accent(side: str) -> tuple[list[str], list[float]]:
    """An amber sweep expands for six frames at one outer edge of the shot."""
    y = round(HEIGHT * .155)
    edge = round(WIDTH * .095)
    length = round(WIDTH * .16)
    thick = max(5, round(HEIGHT * .008))
    color = "0xFFE2A4@0.95"
    bands = []
    for step, width in enumerate((length // 3, length * 2 // 3, length)):
        x = edge if side == "left" else WIDTH - edge - width
        first, last = 2 * step, 2 * step + 1
        bands.append(f"drawbox=x={x}:y={y}:w={width}:h={thick}:color={color}:t=fill:"
                     f"enable='between(n,{first},{last})'")
    left = edge if side == "left" else WIDTH - edge - length
    roi = [round(left / WIDTH, 4), round(y / HEIGHT, 4),
           round((left + length) / WIDTH, 4), round((y + thick) / HEIGHT, 4)]
    return bands, roi


def render_creative(source: Path, video: Path, *, source_seconds: float,
                    target_seconds: float) -> tuple[str, dict]:
    """Render a silent montage and return the encoder and JSON-ready timeline."""
    from .media import inspect_video

    planned = _montage(source_seconds, target_seconds)
    info = inspect_video(source)
    work = max(1.0, min(ZOOM_LIMIT, min(info["width"] / WIDTH, info["height"] / HEIGHT)))
    work_width = round(WIDTH * work / 2) * 2
    work_height = round(HEIGHT * work / 2) * 2
    ffmpeg = find_tool("ffmpeg")
    look = COLOR_LOOK_PRESETS["standard"]["filters"]
    exposure_filter = auto_exposure_filter(ffmpeg, source, look)
    grade = [exposure_filter, *look] if exposure_filter else look
    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    base = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]

    output_frame = 0
    effects = []
    shots = []
    filters = []
    for index, (source_frame, frames) in enumerate(planned):
        close = bool(index % 2)
        zoom = ken_burns(index, 1.10 if close else 1.0, zoom_max=ZOOM_LIMIT, fps=FPS, n_frames=frames)
        start_z = zoom_at(zoom, 0, frames)
        end_z = zoom_at(zoom, frames, frames)
        shot_filters = [
            f"scale={work_width}:{work_height}:force_original_aspect_ratio=increase",
            f"crop={work_width}:{work_height}", f"fps={FPS}",
            f"zoompan=z='{ken_burns_expr(zoom, frames)}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2'"
            f":d=1:s={WIDTH}x{HEIGHT}:fps={FPS}", *grade,
        ]
        if index % 2 == 1:
            side = "left" if index % 4 == 1 else "right"
            overlay, roi = _accent(side)
            shot_filters.extend(overlay)
            effects.append({"type": "amber_sweep", "at": round(output_frame / FPS, 4),
                            "end": round((output_frame + ACCENT_FRAMES) / FPS, 4),
                            "side": side, "region": roi})
        shot_filters.extend(("setsar=1", "format=yuv420p", "tpad=stop_mode=clone:stop_duration=0.12"))
        filters.append(",".join(shot_filters))
        shots.append({"index": index, "source_start": round(source_frame / FPS, 4),
                      "source_end": round((source_frame + frames) / FPS, 4),
                      "output_start": round(output_frame / FPS, 4),
                      "output_end": round((output_frame + frames) / FPS, 4),
                      "framing": "close" if close else "wide",
                      "zoom_start": round(start_z, 3), "zoom_end": round(end_z, 3),
                      "zoom_min": round(min(start_z, end_z), 3), "zoom_max": round(max(start_z, end_z), 3)})
        output_frame += frames

    video.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="montage-", dir=video.parent) as temporary:
        folder = Path(temporary).resolve()
        parts = [folder / f"shot-{index:02d}.mp4" for index in range(len(planned))]
        listing = folder / "concat.txt"
        listing.write_text("".join(f"file '{part.name}'\n" for part in parts), encoding="ascii")
        for encoder in encoders:
            try:
                for (source_frame, frames), transform, part in zip(planned, filters, parts):
                    _run([*base, "-filter_threads", str(VIDEO_THREADS), "-ss", f"{source_frame / FPS:.6f}",
                          "-threads", str(VIDEO_THREADS), "-i", str(source.resolve()),
                          "-an", "-map", "0:v:0", "-vf", transform, "-frames:v", str(frames),
                          "-threads", str(VIDEO_THREADS), *_video_encoder_args(encoder), str(part)])
                staged = folder / "montage.mp4"
                _run([*base, "-f", "concat", "-safe", "1", "-i", str(listing), "-c", "copy",
                      "-movflags", "+faststart", str(staged)], cwd=folder)
                staged.replace(video)
                break
            except RuntimeError:
                if encoder == encoders[-1]:
                    raise

    receipt = {"duration": round(output_frame / FPS, 4), "shots": shots,
               "cut_count": len(shots) - 1, "cut_times": [shot["output_start"] for shot in shots[1:]],
               "source_jump_count": sum(right[0] > left[0] + left[1] for left, right in zip(planned, planned[1:])),
               "zoom_range": [min(shot["zoom_min"] for shot in shots), max(shot["zoom_max"] for shot in shots)],
               "effects": effects, "color_look": "standard", "exposure": "auto"}
    return encoder, receipt
