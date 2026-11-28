"""Extract labelled contact sheets and full-resolution label crops from a clip so the agent can read it by eye.

This REPLACES the Gemini Vision step of `draft` / `render`: no API call — the frames are reviewed with the Read tool.

usage:
  # 12 evenly spaced frames (2 contact sheets) + the 4 opening frames the pipeline uses for cover placement
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/VID_x.mp4 [--out output/_frames/VID_x]
  # whole frame (downscaled) at one timestamp
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/VID_x.mp4 --at 3.08
  # full-resolution crop of the label (crop box in full-res DISPLAY pixels, e.g. 1080x1920 for a portrait phone clip)
  py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/VID_x.mp4 --at 3.08 --crop 230 200 1040 820 --name label
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tts_only_common import use_utf8_console  # noqa: E402

from sj88_autocute.media import extract_frames, find_tool, probe_video, run_subprocess  # noqa: E402


def grab(ffmpeg: str, src: Path, ts: float, out: Path, *, width: int | None = None) -> Path:
    """One display-oriented frame at `ts` seconds (auto-rotated), JPEG; `width=None` keeps full resolution (PNG)."""
    vf = ["-vf", f"scale={width}:-2"] if width else []
    suffix = ".jpg" if width else ".png"
    target = out.with_suffix(suffix)
    target.parent.mkdir(parents=True, exist_ok=True)
    run_subprocess([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{ts:.3f}", "-i", str(src),
                    "-frames:v", "1", *(["-q:v", "2"] if width else []), *vf, str(target)], timeout=120)
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(f"แตกเฟรมไม่สำเร็จที่ t={ts:.2f}s จาก {src}")
    return target


def labelled_sheet(tiles: list[tuple[str, Path]], out: Path, *, cols: int, tile_width: int) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    images = [(label, Image.open(path).convert("RGB")) for label, path in tiles]
    for path in {path for _label, path in tiles}:
        path.unlink(missing_ok=True)
    height = round(tile_width * images[0][1].height / images[0][1].width)
    rows = -(-len(images) // cols)
    canvas = Image.new("RGB", (cols * tile_width + (cols - 1) * 6, rows * height + (rows - 1) * 6), "white")
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arialbd.ttf", max(16, tile_width // 16))
    except OSError:
        font = ImageFont.load_default()
    for index, (label, image) in enumerate(images):
        x, y = (index % cols) * (tile_width + 6), (index // cols) * (height + 6)
        canvas.paste(image.resize((tile_width, height), Image.LANCZOS), (x, y))
        draw.rectangle([x + 6, y + 6, x + 6 + max(96, len(label) * (tile_width // 9)), y + 6 + tile_width // 12], fill="black")
        draw.text((x + 12, y + 8), label, fill="yellow", font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=88)
    return out


def contact_sheets(src: Path, out_dir: Path, *, count: int, cols: int, tile_width: int) -> list[Path]:
    ffmpeg = find_tool("ffmpeg")
    duration = float(probe_video(src)["duration"])
    times = [duration * (i + 0.5) / count for i in range(count)]
    frames = [(f"t={ts:.2f}s", grab(ffmpeg, src, ts, out_dir / "frames" / f"f{i:02d}.jpg", width=max(tile_width, 540)))
              for i, ts in enumerate(times)]
    per_sheet = cols * 2
    sheets = []
    for index in range(0, len(frames), per_sheet):
        sheet = labelled_sheet(frames[index:index + per_sheet], out_dir / f"sheet_{index // per_sheet + 1}.jpg",
                               cols=cols, tile_width=tile_width)
        sheets.append(sheet)
    (out_dir / "frames").rmdir()  # only the labelled sheets are kept
    print(f"duration={duration:.3f}s  frame_times={[round(t, 2) for t in times]}")
    return sheets


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description="Extract review frames / label crops from a clip (no Gemini Vision).")
    parser.add_argument("--input", required=True, help="video file")
    parser.add_argument("--out", default="", help="output folder (default output/_frames/<stem>)")
    parser.add_argument("--count", type=int, default=12, help="evenly spaced frames for the contact sheets")
    parser.add_argument("--cols", type=int, default=3, help="tiles per sheet row")
    parser.add_argument("--tile-width", type=int, default=540, help="tile width in pixels")
    parser.add_argument("--at", type=float, default=None, help="single frame: timestamp in seconds")
    parser.add_argument("--crop", nargs=4, type=int, metavar=("X1", "Y1", "X2", "Y2"), help="crop box in full-res display pixels")
    parser.add_argument("--name", default="frame", help="file name for --at output")
    parser.add_argument("--width", type=int, default=720, help="width of the whole-frame --at output (default 720)")
    parser.add_argument("--grid", action="store_true", help="draw a labelled 0.1 grid on the --at frame (to read normalised boxes)")
    args = parser.parse_args()

    from PIL import Image

    src = Path(args.input)
    out_dir = Path(args.out) if args.out else Path("output") / "_frames" / src.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.at is None and not args.crop:
        sheets = contact_sheets(src, out_dir, count=max(2, min(24, args.count)), cols=args.cols, tile_width=args.tile_width)
        opening = extract_frames(src, out_dir / "opening", count=4, opening_seconds=3.0)  # same frames the pipeline uses
        for sheet in sheets:
            print("sheet:  ", sheet)
        print(f"opening frames (cover placement / product boxes): {[p.name for p in opening]} in {out_dir / 'opening'}")
        return 0

    ffmpeg = find_tool("ffmpeg")
    temp = Path(tempfile.gettempdir()) / f"sj88_frame_{src.stem}.png"
    full = grab(ffmpeg, src, args.at if args.at is not None else 0.5, temp)
    image = Image.open(full).convert("RGB")
    print(f"full frame px: {image.width}x{image.height}")
    if args.crop:
        x1, y1, x2, y2 = args.crop
        image = image.crop((max(0, x1), max(0, y1), min(image.width, x2), min(image.height, y2)))
        if image.width < 900:
            scale = 900 / image.width
            image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    else:
        image = image.resize((args.width, round(image.height * args.width / image.width)), Image.LANCZOS)
    full.unlink(missing_ok=True)
    if args.grid and not args.crop:
        draw_grid(image, args.at if args.at is not None else 0.5)
    out = out_dir / f"{args.name}.jpg"
    image.save(out, quality=92)
    print("saved:  ", out, f"{image.width}x{image.height}")
    return 0


def draw_grid(image, ts: float) -> None:
    """Normalised grid (line every 0.05, labelled every 0.1) so boxes can be read off the frame reliably."""
    from PIL import ImageDraw, ImageFont

    draw = ImageDraw.Draw(image)
    width, height = image.size
    try:
        font = ImageFont.truetype("arialbd.ttf", max(13, width // 48))
    except OSError:
        font = ImageFont.load_default()
    for k in range(1, 20):
        x, y = width * k / 20, height * k / 20
        major = k % 2 == 0
        colour = (255, 0, 255) if major else (0, 220, 255)
        draw.line([(x, 0), (x, height)], fill=colour, width=2 if major else 1)
        draw.line([(0, y), (width, y)], fill=colour, width=2 if major else 1)
        if major:
            draw.text((x + 3, height - height // 22), f"{k / 20:.1f}", fill=(255, 255, 0), font=font)
            draw.text((3, y + 3), f"{k / 20:.1f}", fill=(255, 255, 0), font=font)
    draw.rectangle([0, 0, width, height // 22], fill=(0, 0, 0))
    draw.text((6, 2), f"{ts:.2f}s  grid 0.1 (labels: x along the bottom, y along the left)", fill=(255, 255, 0), font=font)


if __name__ == "__main__":
    raise SystemExit(main())
