"""Capture original ffprobe metadata, SHA-256 and visual orientation for a fresh batch."""

import argparse
import hashlib
import io
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

from fresh_picture_pool import probe, video_files
from PIL import Image, ImageDraw


def inspect(path):
    streams = probe(path)
    v = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if v is None:
        return {
            "name": path.name,
            "path": str(path),
            "reason": "no moving video stream",
        }, None
    fps = next(
        (
            Fraction(s)
            for s in (v.get("avg_frame_rate"), v.get("r_frame_rate"))
            if s and s not in ("0/0", "0/1")
        ),
        None,
    )
    if not fps:
        raise ValueError(f"Missing frame rate on selected video stream in {path}")
    frames = v.get("nb_frames")
    if frames in (None, "N/A"):
        frames = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                str(v["index"]),
                "-count_frames",
                "-show_entries",
                "stream=nb_read_frames",
                "-of",
                "csv=p=0",
                str(path),
            ],
            text=True,
        ).strip()
    frames = int(frames)
    duration = (
        float(v["duration"])
        if v.get("duration") not in (None, "N/A")
        else float(frames / fps)
    )
    audio = [
        {k: s.get(k) for k in ("codec_name", "sample_rate", "channels", "duration")}
        for s in streams
        if s["codec_type"] == "audio"
    ]
    with path.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    t = duration / 2
    jpeg = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-threads",
            "1",
            "-ss",
            str(t),
            "-i",
            str(path),
            "-map",
            f"0:{v['index']}",
            "-an",
            "-frames:v",
            "1",
            "-vf",
            "scale=112:128:force_original_aspect_ratio=decrease",
            "-threads",
            "1",
            "-c:v",
            "mjpeg",
            "-f",
            "image2pipe",
            "pipe:1",
        ]
    )
    return {
        "name": path.name,
        "path": str(path),
        "sha256": sha,
        "bytes": path.stat().st_size,
        "width": v["width"],
        "height": v["height"],
        "codec": v["codec_name"],
        "stream_duration_s": duration,
        "native_frames": frames,
        "fps": str(fps),
        "audio": audio,
        "thumbnail_time_s": round(t, 3),
    }, Image.open(io.BytesIO(jpeg)).convert("RGB")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    source = args.input.resolve()
    report = args.report.resolve()
    inputs = video_files(source)
    with ThreadPoolExecutor(max_workers=2) as ex:
        inspected = list(ex.map(inspect, inputs))
    skipped = [row for row, image in inspected if image is None]
    rows = [(row, image) for row, image in inspected if image is not None]
    if not rows:
        raise ValueError(f"No original videos in {source}")
    (report / "media").mkdir(parents=True, exist_ok=True)
    (report / "evidence").mkdir(parents=True, exist_ok=True)
    evidence = [r for r, _ in rows]
    unique = len({r["sha256"] for r in evidence})
    # Match legacy duration expectations using the native frame rates; output edit durations come from the new ledger.
    native_seconds = sum(
        Fraction(r["native_frames"]) / Fraction(r["fps"]) for r in evidence
    )
    n = len(rows)
    canvas = Image.new("RGB", (5 * 170, ((n + 4) // 5) * 175), (247, 247, 247))
    draw = ImageDraw.Draw(canvas)
    for i, (r, pic) in enumerate(rows):
        x = (i % 5) * 170
        y = (i // 5) * 175
        canvas.paste(pic, (x + (170 - pic.width) // 2, y + 4))
        draw.text((x + 5, y + 133), r["name"], fill=(20, 30, 38))
        draw.text(
            (x + 5, y + 151),
            f"{r['native_frames']} frames at {r['fps']}",
            fill=(43, 62, 81),
        )
    media = report / "media/source_contact_sheet.jpg"
    canvas.save(media, quality=87)
    out = {
        "utc": datetime.now(UTC).isoformat(),
        "scope": "Original media ffprobe, SHA-256 and a midpoint thumbnail for source orientation; not an export gate or frame-duplicate comparison",
        "source": str(source),
        "count": n,
        "unique_hashes": unique,
        "total_bytes": sum(r["bytes"] for r in evidence),
        "available_native_seconds": round(float(native_seconds), 6),
        "total_native_frames": sum(r["native_frames"] for r in evidence),
        "ffprobe_version": subprocess.check_output(
            ["ffprobe", "-version"], text=True
        ).splitlines()[0],
        "source_contact_sheet": str(media.relative_to(report)),
        "files": evidence,
        "skipped_without_video": skipped,
    }
    (report / "evidence/original_inputs.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(
        json.dumps(
            {
                k: out[k]
                for k in (
                    "count",
                    "unique_hashes",
                    "total_bytes",
                    "available_native_seconds",
                    "total_native_frames",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
