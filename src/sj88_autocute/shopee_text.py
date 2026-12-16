"""Burn text within a centered Shopee 3:4 preview while preserving source timing."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from fractions import Fraction
import json
import math
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .locked_voice import sha_file
from .single_take_media import ffmpeg, timeline


PLAN_SCHEMA = "sj88.autocute.shopee_text.v1"
CRF = 16
QA_SIZE = (120, 160)


@dataclass(frozen=True)
class Geometry:
    width: int
    height: int
    crop: tuple[int, int, int, int]
    safe: tuple[int, int, int, int]

    @classmethod
    def from_video(cls, width: int, height: int) -> Geometry:
        """Coordinates are left, top, right, bottom in displayed source pixels."""
        units = min(width // 3, height // 4)
        cw, ch = units * 3, units * 4
        left, top = (width - cw) // 2, (height - ch) // 2
        crop = (left, top, left + cw, top + ch)
        safe = (
            left + math.ceil(Fraction(5, 54) * cw),
            top + math.ceil(Fraction(ch, 8)),
            left + cw - math.ceil(Fraction(13, 108) * cw),
            top + ch - math.ceil(Fraction(ch, 8)),
        )
        return cls(width, height, crop, safe)

    def contains(self, box) -> bool:
        l, t, r, b = self.safe
        x1, y1, x2, y2 = box
        return l <= x1 < x2 <= r and t <= y1 < y2 <= b

    def crop_filter(self) -> str:
        l, t, r, b = self.crop
        return f"crop={r-l}:{b-t}:{l}:{t}:exact=1"


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    lines: tuple[str, ...]
    x: float = 0.485
    y: float = 0.135
    size: int = 84
    detail_size: int = 54
    style: str = "gold"


def _number(value, name):
    if (
        isinstance(value, bool)
        or not isinstance(value, (float, int))
        or not math.isfinite(value)
    ):
        raise ValueError(f"{name} must be a finite number")
    return value


def validate_cues(raw, duration: float) -> list[Cue]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("Provide at least one text interval per source")
    result = []
    fields = set(Cue.__dataclass_fields__)
    for i, row in enumerate(raw, 1):
        if (
            not isinstance(row, dict)
            or not {"start", "end", "lines"} <= row.keys()
            or row.keys() - fields
        ):
            raise ValueError(
                f"Cue {i}: expected start, end and lines; see the plan schema"
            )
        start = round(_number(row["start"], "start"), 2)
        end = round(_number(row["end"], "end"), 2)
        if (
            row["start"] < 0
            or row["end"] > duration
            or not 0 <= start < end <= duration + 0.005
        ):
            raise ValueError(f"Cue {i}: time falls outside {duration:.3f} s")
        if end - start < 0.19:
            raise ValueError(f"Cue {i}: allow at least 0.2 s for visible text")
        lines = row["lines"]
        if (
            not isinstance(lines, list)
            or not 1 <= len(lines) <= 2
            or any(
                not isinstance(s, str)
                or not s.strip()
                or any(ch in s for ch in "{}\\\n\r")
                or any(ord(ch) < 32 for ch in s)
                for s in lines
            )
        ):
            raise ValueError(f"Cue {i}: use one or two lines of plain text")
        cue = Cue(
            **{
                **row,
                "start": start,
                "end": end,
                "lines": tuple(s.strip() for s in lines),
            }
        )
        if any(
            not 0 <= _number(n, axis) <= 1 for axis, n in (("x", cue.x), ("y", cue.y))
        ):
            raise ValueError(
                f"Cue {i}: x and y must be relative to the 3:4 crop (0..1)"
            )
        for size in (cue.size, cue.detail_size):
            if (
                not isinstance(size, int)
                or isinstance(size, bool)
                or not 24 <= size <= 160
            ):
                raise ValueError(
                    f"Cue {i}: font size must be an integer between 24 and 160"
                )
        if cue.style not in ("gold", "white"):
            raise ValueError(f"Cue {i}: use gold or white text")
        if result and cue.start < result[-1].end:
            raise ValueError(f"Cue {i}: list intervals in order without overlaps")
        result.append(cue)
    return result


def probe(path: Path) -> dict:
    return json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)]
        )
    )


def inspect_video(path: Path):
    streams = probe(path)["streams"]
    videos = [s for s in streams if s["codec_type"] == "video"]
    if len(videos) != 1 or videos[0].get("disposition", {}).get("attached_pic"):
        raise ValueError(f"{path.name}: expected one timed video track")
    video = videos[0]
    rotation = next(
        (
            int(side["rotation"])
            for side in video.get("side_data_list", [])
            if "rotation" in side
        ),
        0,
    )
    width, height = video["width"], video["height"]
    if rotation % 90:
        raise ValueError(f"{path.name}: unsupported display rotation {rotation}")
    if rotation % 180:
        width, height = height, width
    if min(width, height) < 64 or width % 2 or height % 2:
        raise ValueError(
            f"{path.name}: H.264 delivery needs even display dimensions of at least 64 pixels"
        )
    if video.get("sample_aspect_ratio") not in (None, "N/A", "1:1", "0:1"):
        raise ValueError(
            f"{path.name}: expected square display pixels for 3:4 calculations"
        )
    if video.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        raise ValueError(f"{path.name}: HDR needs a separate color-managed workflow")
    return (
        timeline(path),
        Geometry.from_video(width, height),
        video,
        [s for s in streams if s["codec_type"] == "audio"],
    )


def ass_clock(seconds):
    cs = round(seconds * 100)
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"


def ass_text(geometry: Geometry, cues: list[Cue], font: str, *, solid=False) -> str:
    l, t, r, b = geometry.crop
    scale = (r - l) / 1080
    header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: {geometry.width}
PlayResY: {geometry.height}

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Main,{font},80,&H004FE9FF,&H00FFFFFF,&H00291105,&H90000000&,1,0,0,0,100,100,0,0,1,6,2,8,0,0,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    events = []
    for cue in cues:
        start, end = (0, 1) if solid else (cue.start, cue.end)
        dt = end - start
        fade = (
            "" if solid else rf"\fad({min(160,round(dt*200))},{min(200,round(dt*200))})"
        )
        x, y = round(l + cue.x * (r - l)), round(t + cue.y * (b - t))
        for i, line in enumerate(cue.lines):
            fs = max(8, round((cue.detail_size if i else cue.size) * scale))
            gap = round((cue.size + 9) * scale) if i else 0
            outline = max(1, (4.5 if i else 6.2) * scale)
            color = "&HFFFFFF&" if i or cue.style == "white" else "&H4FE9FF&"
            tags = rf"{{\an8\pos({x},{y+gap})\fs{fs}\bord{outline:.3f}\shad{2*scale:.3f}\1c{color}{fade}}}"
            events.append(
                f"Dialogue: {i},{ass_clock(start)},{ass_clock(end)},Main,,0,0,0,,{tags}{line}"
            )
    return header + "\n".join(events) + "\n"


def _ass_filter(file):
    return f"ass=filename={file}:shaping=complex:fontsdir=fonts"


def prepare_text(directory, geometry, raw, duration, font, font_file):
    """Measure actual libass alpha, including stroke and shadow, before render."""
    cues = validate_cues(raw, duration)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "fonts").mkdir(exist_ok=True)
    if font_file and font_file.is_file():
        copy = directory / "fonts" / font_file.name
        if not copy.exists() or sha_file(copy) != sha_file(font_file):
            shutil.copyfile(font_file, copy)
    info = []
    with TemporaryDirectory(dir=directory) as scratch:
        tmp = Path(scratch)
        for i, cue in enumerate(cues, 1):
            (directory / "measure.ass").write_text(
                ass_text(geometry, [cue], font, solid=True), encoding="utf8"
            )
            png = tmp / "mask.png"
            ffmpeg(
                [
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c=black@0.0:s={geometry.width}x{geometry.height}:r=1,format=rgba",
                    "-vf",
                    _ass_filter("measure.ass") + ":alpha=1",
                    "-frames:v",
                    "1",
                    "-threads:v",
                    "1",
                    str(png),
                ],
                cwd=directory,
            )
            with Image.open(png) as image:
                bounds = image.getchannel("A").getbbox()
            if not bounds or not geometry.contains(bounds):
                raise ValueError(
                    f"Cue {i} text outside the 3:4 safe area: {bounds}; safe box {geometry.safe}. Move or reduce the text."
                )
            info.append({**asdict(cue), "bbox": list(bounds)})
    (directory / "captions.ass").write_text(
        ass_text(geometry, cues, font), encoding="utf8"
    )
    return info


def audio_packets(file: Path):
    """Compare exact compressed bytes and audio timing, including independent tracks."""
    audio = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a",
                "-show_streams",
                "-show_packets",
                "-show_data_hash",
                "sha256",
                "-show_entries",
                "packet=stream_index,pts,dts,duration,data_hash:"
                "stream=index,codec_name,sample_rate,channels,channel_layout,time_base,extradata_hash",
                "-of",
                "json",
                str(file),
            ]
        )
    )
    streams = audio.get("streams", [])
    indexes = {s["index"]: (i, Fraction(s["time_base"])) for i, s in enumerate(streams)}
    attrs = [
        tuple(
            s.get(k)
            for k in (
                "codec_name",
                "sample_rate",
                "channels",
                "channel_layout",
                "extradata_hash",
            )
        )
        for s in streams
    ]
    packets = []
    for p in audio.get("packets", []):
        track, time_base = indexes[p["stream_index"]]
        timings = tuple(
            int(p[k]) * time_base if k in p else None
            for k in ("pts", "dts", "duration")
        )
        packets.append((track, *timings, p["data_hash"]))
    # Muxer interleaving may differ when the file has multiple audio tracks.
    return [
        (attrs[i], [p[1:] for p in packets if p[0] == i]) for i in range(len(streams))
    ]


def color_options(stream):
    names = {
        "color_range": "color_range",
        "color_space": "colorspace",
        "color_transfer": "color_trc",
        "color_primaries": "color_primaries",
    }
    return [
        value
        for k, flag in names.items()
        if stream.get(k) not in (None, "unknown", "unspecified")
        for value in (f"-{flag}", stream[k])
    ]


def burn(input_video, picture, stream, audio, assets, output):
    track = picture.time_base.denominator
    bases = [track]
    for a in audio:
        bases.extend((Fraction(a["time_base"]).denominator, int(a["sample_rate"])))
    movie_scale = math.lcm(*bases)
    if movie_scale > 2**31 - 1:
        raise ValueError("Cannot express all input timestamp bases exactly in one MP4")
    filters = _ass_filter("captions.ass")
    if picture.origin:
        # Apply the plan relative to the first image, then restore the original PTS.
        offset = int(picture.origin / picture.time_base)
        filters = f"setpts=PTS-STARTPTS,{filters},setpts=PTS+({offset})"
    ffmpeg(
        [
            "-y",
            "-copyts",
            "-filter_threads",
            "3",
            "-threads",
            "3",
            "-i",
            str(input_video),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-vf",
            filters,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            str(CRF),
            "-threads:v",
            "5",
            "-pix_fmt",
            "yuv420p",
            "-fps_mode:v",
            "passthrough",
            "-enc_time_base:v",
            "demux",
            "-video_track_timescale",
            str(track),
            "-movie_timescale",
            str(movie_scale),
            "-avoid_negative_ts",
            "disabled",
            *color_options(stream),
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(output),
        ],
        cwd=assets,
    )


def media_gate(
    source: Path, output: Path, geometry: Geometry, original, stream
) -> dict:
    new = timeline(output)
    if original.pts != new.pts or original.origin != new.origin:
        raise ValueError("Rendered picture did not retain the exact source frame times")
    if abs(original.duration - new.duration) > Fraction(1, 1000):
        raise ValueError(
            "Rendered video duration differs beyond 1 ms at the last frame"
        )
    if (new.stream["width"], new.stream["height"]) != (geometry.width, geometry.height):
        raise ValueError(
            "Rendered frame dimensions differ from the source display dimensions"
        )
    video = next(s for s in probe(output)["streams"] if s["codec_type"] == "video")
    for key in ("color_range", "color_space", "color_transfer", "color_primaries"):
        if stream.get(key) not in (None, "unknown", "unspecified") and stream[
            key
        ] != video.get(key):
            raise ValueError(f"Output changed {key} metadata")
    old_audio, new_audio = audio_packets(source), audio_packets(output)
    if old_audio != new_audio:
        raise ValueError(
            "MP4 cannot preserve the original audio stream bytes or timestamps"
        )
    return {
        "source_frames": original.frames,
        "output_frames": new.frames,
        "pts_error_s": 0.0,
        "duration_s": float(new.duration),
        "tail_delta_s": float(abs(original.duration - new.duration)),
        "frame_origin_s": float(new.origin),
        "audio_tracks": len(new_audio),
        "audio_packets": sum(len(p) for _, p in new_audio),
        "audio_stream_copy_verified": True,
        "color_metadata_verified": True,
    }


def extract_frame(path, timestamp, target, geometry, *, cropped=False):
    prefix = geometry.crop_filter() + "," if cropped else ""
    scale = "scale=420:560" if cropped else "scale=420:-2"
    ffmpeg(
        [
            "-y",
            "-threads",
            "2",
            "-ss",
            f"{timestamp:.8f}",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-vf",
            prefix + scale + ":flags=lanczos",
            "-q:v",
            "2",
            str(target),
        ]
    )
    if not target.is_file():
        raise ValueError(f"No frame at {timestamp:.3f} s in {path.name}")


def visual_gate(source, output, geometry, picture, cues, media_dir, key):
    """Verify rendered text and non-text pixels and save the actual crop previews."""
    width, height = QA_SIZE

    def frames(p):
        raw = ffmpeg(
            [
                "-threads",
                "2",
                "-i",
                str(p),
                "-an",
                "-vf",
                f"scale={width}:{height}:flags=area,format=gray",
                "-threads:v",
                "1",
                "-fps_mode:v",
                "passthrough",
                "-enc_time_base:v",
                str(picture.time_base),
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        )
        return np.frombuffer(raw, np.uint8).reshape((-1, height, width))

    a, b = frames(source), frames(output)
    if a.shape != b.shape or len(a) != picture.frames:
        raise ValueError("Decoded output frame count differs from source")
    # Compare all frames outside every possible text box, including letter shadows.
    background = np.ones((height, width), dtype=bool)
    boxes = []
    for cue in cues:
        x1, y1, x2, y2 = cue["bbox"]
        x1, x2 = round(x1 * width / geometry.width), math.ceil(
            x2 * width / geometry.width
        )
        y1, y2 = round(y1 * height / geometry.height), math.ceil(
            y2 * height / geometry.height
        )
        boxes.append((x1, y1, x2, y2))
        background[max(0, y1 - 2) : y2 + 2, max(0, x1 - 2) : x2 + 2] = False
    timestamps = np.array([float(t) for t in picture.pts])
    max_mean = max(
        float(
            np.abs(
                a[n : n + 64, background].astype(np.int16) - b[n : n + 64, background]
            )
            .mean(axis=1)
            .max()
        )
        for n in range(0, len(a), 64)
    )
    if max_mean > 5:
        raise ValueError(
            f"Image outside the text regions changed (max mean delta {max_mean:.2f})"
        )
    media_dir.mkdir(parents=True, exist_ok=True)
    previews = []
    for i, (cue, box) in enumerate(zip(cues, boxes), 1):
        t = (cue["start"] + cue["end"]) / 2
        n = int(np.argmin(np.abs(timestamps - t)))
        t = float(timestamps[n])
        if not cue["start"] < t < cue["end"]:
            raise ValueError(f"No presentation frame with visible text for cue {i}")
        x1, y1, x2, y2 = box
        difference = float(
            np.abs(a[n, y1:y2, x1:x2].astype(np.int16) - b[n, y1:y2, x1:x2]).mean()
        )
        if not difference > 3:
            raise ValueError(f"Cue {i} did not show clearly in the rendered frame")
        crop = media_dir / f"{key}_cue_{i:02}_3x4.jpg"
        extract_frame(output, t, crop, geometry, cropped=True)
        previews.append(
            {
                "cue": i,
                "at_s": t,
                "delta": round(difference, 3),
                "crop": f"media/{crop.name}",
            }
        )
    poster = media_dir / f"{key}_opening.jpg"
    extract_frame(output, previews[0]["at_s"], poster, geometry)
    return {
        "background_max_mean_pixel_delta": round(max_mean, 4),
        "previews": previews,
        "poster": f"media/{poster.name}",
    }
