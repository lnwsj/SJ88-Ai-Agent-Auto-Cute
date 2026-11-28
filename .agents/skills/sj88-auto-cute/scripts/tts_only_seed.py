"""Draw a candidate box on a zoomed source frame, to CHECK a seed (censor) or an FX box before it is used.

Reading coordinates off a thumbnail is off by 0.05-0.08 of the frame easily; the box is only trusted once it is drawn
on a zoomed frame and sits on the thing it is meant for. The frame carries a fine labelled grid (0.02) and every
candidate box: green = the box, cyan = the censor sticker footprint around it (box x COVER_PAD).

usage:
  py -3.11 tts_only_seed.py --input input/<STEM>.mp4 --at 9.5 --box 0.783 0.461 0.895 0.535 --out output/_frames/seed/qr.jpg
  py -3.11 tts_only_seed.py --input input/<STEM>.mp4 --at 9.5 --out output/_frames/seed/grid.jpg          # grid only (centre 0.5,0.5)
options: --centre CX CY (crop centre, default = the first box centre or 0.5 0.5) · --half H (crop half-size as a
         fraction of the frame WIDTH, default: the box size + 50 %) · --grid 0.02 (labelled lines, minor lines /5)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src"))  # the engine (same as tts_only_common)

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="Zoom on a source frame with a fine grid and candidate boxes drawn.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--at", type=float, required=True, help="source seconds")
    parser.add_argument("--box", type=float, nargs=4, action="append", default=[], help="x1 y1 x2 y2 (0..1), repeatable")
    parser.add_argument("--centre", type=float, nargs=2, default=None)
    parser.add_argument("--half", type=float, default=None)
    parser.add_argument("--grid", type=float, default=0.02)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    from sj88_autocute.cover.censor import COVER_PAD
    from sj88_autocute.config import find_tool
    from sj88_autocute.media.ffmpeg_tools import probe_video

    source, out = Path(args.input), Path(args.out)
    ffmpeg = find_tool("ffmpeg")
    probe = probe_video(source)
    width, height = int(probe["width"]), int(probe["height"])
    temp = Path(tempfile.gettempdir()) / "sj88_seed_frame.png"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-nostdin", "-ss", f"{args.at:.3f}", "-i", str(source), "-frames:v", "1",
                    "-update", "1", str(temp)], check=True)
    with Image.open(temp) as handle:
        frame = handle.convert("RGB")
    temp.unlink(missing_ok=True)

    if args.centre:
        cx, cy = args.centre[0] * width, args.centre[1] * height
    elif args.box:
        first = args.box[0]
        cx, cy = (first[0] + first[2]) / 2 * width, (first[1] + first[3]) / 2 * height
    else:
        cx, cy = width / 2, height / 2
    if args.half is not None:
        half = args.half * width
    elif args.box:
        first = args.box[0]
        half = max(first[2] - first[0], (first[3] - first[1]) * height / width) * width * 0.75
    else:
        half = width * 0.25
    left, top = int(round(cx - half)), int(round(cy - half))
    side = int(round(2 * half))
    crop = frame.crop((left, top, left + side, top + side))
    scale = min(1.0, 1100 / side)
    crop = crop.resize((round(side * scale), round(side * scale)), Image.LANCZOS)
    draw = ImageDraw.Draw(crop)
    try:
        font = ImageFont.truetype("arial.ttf", max(13, round(crop.width / 70)))
    except OSError:
        font = ImageFont.load_default()

    def to_crop(x: float, y: float) -> tuple[float, float]:
        return (x * width - left) * scale, (y * height - top) * scale

    step = args.grid
    first = int(-(-min(left / width, 0.0) // step))
    last_x, last_y = (left + side) / width, (top + side) / height
    for k in range(first, int(last_x / step) + 2):
        value = round(k * step, 4)
        px = to_crop(value, 0)[0]
        major = abs(value / (step * 2) - round(value / (step * 2))) < 1e-6
        draw.line([(px, 0), (px, crop.height)], fill=(0, 255, 255) if major else (255, 255, 255), width=2 if major else 1)
        if major:
            draw.text((px + 2, 2 + (crop.height // 60 if k % 2 else 0)), f"{value:.2f}", fill=(255, 255, 0), font=font)
            draw.text((px + 2, crop.height - crop.height // 30 - (crop.height // 60 if k % 2 else 0)), f"{value:.2f}", fill=(255, 255, 0), font=font)
    for k in range(int(-(-min(top / height, 0.0) // step)), int(last_y / step) + 2):
        value = round(k * step, 4)
        py = to_crop(0, value)[1]
        major = abs(value / (step * 2) - round(value / (step * 2))) < 1e-6
        draw.line([(0, py), (crop.width, py)], fill=(0, 255, 255) if major else (255, 255, 255), width=2 if major else 1)
        if major:
            draw.text((2, py + 2), f"{value:.2f}", fill=(255, 255, 0), font=font)
            draw.text((crop.width - crop.width // 9, py + 2), f"{value:.2f}", fill=(255, 255, 0), font=font)
    for x1, y1, x2, y2 in args.box:
        w, h = x2 - x1, y2 - y1
        draw.rectangle([to_crop(x1 - w * (COVER_PAD - 1) / 2, y1 - h * (COVER_PAD - 1) / 2),
                        to_crop(x2 + w * (COVER_PAD - 1) / 2, y2 + h * (COVER_PAD - 1) / 2)], outline=(0, 255, 255), width=3)
        draw.rectangle([to_crop(x1, y1), to_crop(x2, y2)], outline=(0, 255, 0), width=4)
        draw.line([to_crop((x1 + x2) / 2 - 0.01, (y1 + y2) / 2), to_crop((x1 + x2) / 2 + 0.01, (y1 + y2) / 2)], fill=(255, 0, 0), width=3)
        draw.line([to_crop((x1 + x2) / 2, (y1 + y2) / 2 - 0.01 * width / height),
                   to_crop((x1 + x2) / 2, (y1 + y2) / 2 + 0.01 * width / height)], fill=(255, 0, 0), width=3)
    out.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out, quality=92)
    print(f"{out}  frame {width}x{height} at {args.at:.2f}s  crop x {max(0, left / width):.3f}..{(left + side) / width:.3f} "
          f"y {max(0, top / height):.3f}..{(top + side) / height:.3f}  boxes {len(args.box)}")
    print("green = box, cyan = sticker footprint, red = centre — the box must sit on what has to be hidden, whole")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
