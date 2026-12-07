#!/usr/bin/env python3
"""Build per-video ChatGPT prompts for small transparent Thai title overlays."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TITLE_LINES = ("ไฟประดับ", "ตกแต่ง", "คริสต์มาสปีใหม่")
DEFAULT_STYLE_FILES = (
    "ChatGPT Image Dec 6, 2026, 08_13_18 PM-2.png",
    "ChatGPT Image Dec 6, 2026, 08_13_19 PM-3.png",
    "ChatGPT Image Dec 6, 2026, 08_13_21 PM-6.png",
)
VISUAL_STYLES = (
    "premium metallic gold, evergreen and champagne accents, ornate holiday ribbons",
    "cute glossy pastel 3D, soft rounded ornaments, cheerful red, cream and mint",
    "icy blue and silver winter glow, crystalline snowflakes and a deep navy accent",
    "rich red and forest green with polished gold trim and festive garland",
    "warm ivory and champagne gold with delicate light trails and sparkling bokeh",
    "bright teal, snow white and ruby accents with playful dimensional ornaments",
)


def _tool_path(value: str | None, name: str) -> str:
    if value:
        candidate = Path(value).expanduser()
        if candidate.is_file():
            return str(candidate.resolve())
        raise FileNotFoundError(f"ไม่พบ {name}: {candidate}")
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"ไม่พบ {name} ใน PATH; ระบุ --{name} ด้วยพาธเต็ม")


def _probe(ffprobe: str, video: Path) -> tuple[float, int, int, str]:
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-select_streams", "v:0", "-show_streams", "-of", "json", str(video)],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    if not streams:
        raise ValueError(f"ไม่พบ video stream: {video}")
    stream = streams[0]
    width, height = int(stream["width"]), int(stream["height"])
    rotation = int(round(float(stream.get("tags", {}).get("rotate", 0) or 0)))
    for item in stream.get("side_data_list", []):
        if "rotation" in item:
            rotation = int(round(float(item["rotation"])))
            break
    if abs(rotation) % 180 == 90:
        width, height = height, width
    orientation = "portrait" if height > width else "landscape" if width > height else "square"
    return float(data.get("format", {}).get("duration") or 0), width, height, orientation


def _prompt(title_lines: tuple[str, ...], style: str, has_style_reference: bool) -> str:
    text_lines = "\n".join(f'  Line {i}: "{line}"' for i, line in enumerate(title_lines, start=1))
    reference = (
        "The attached example is only a style and lettering reference. Use its festive decorative language, but do not copy its full-frame scene, product, or unrelated text.\n"
        if has_style_reference else "No style image is attached; use the visual direction below.\n"
    )
    return (
        "Create one compact, horizontal holiday title badge as a transparent PNG overlay for the top of a vertical short video. It must be a small graphic, not a full-frame cover. Target a wide 3:1 composition.\n"
        f"{reference}"
        f"Visual style: {style}.\n"
        "Make a tidy ornamental plaque or layered ribbon with a fully transparent background outside its silhouette. The badge itself should be compact, with no product, product photo, people, hands, remote, room, landscape, or full-scene background.\n"
        "Render exactly these three Thai title lines inside the badge, verbatim, with correct spelling and all Thai marks intact:\n"
        f"{text_lines}\n"
        "Layout: first line the largest headline; second line on a distinct small banner; third line as a clear supporting title. Keep the complete lettering centered with generous safe margins so a small overlay remains readable. Use bold high-contrast decorative Thai lettering.\n"
        "No other words, captions, numbers, logos, watermarks, product claims, or elements that resemble text.\n"
        "Output: a finished transparent PNG containing only the decorative title badge and these three Thai text lines."
    )


def build_manifest(
    input_dir: Path,
    output_dir: Path,
    *,
    ffprobe: str,
    title_lines: tuple[str, ...],
    style_references: list[Path],
) -> dict[str, object]:
    videos = sorted(
        (p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}),
        key=lambda p: p.name.casefold(),
    )
    if not videos:
        raise FileNotFoundError(f"ไม่พบไฟล์วิดีโอใน {input_dir}")
    text_hash = hashlib.sha256("\n".join(title_lines).encode("utf-8")).hexdigest()
    cover_dir = output_dir / "covers"
    cover_dir.mkdir(parents=True, exist_ok=True)
    clips: list[dict[str, object]] = []
    for index, video in enumerate(videos):
        duration, width, height, orientation = _probe(ffprobe, video)
        style_ref = style_references[index % len(style_references)] if style_references else None
        style = VISUAL_STYLES[index % len(VISUAL_STYLES)]
        clips.append({
            "clip_id": f"clip_{index + 1:02d}",
            "source_video": str(video.resolve()),
            "source_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
            "source_duration_seconds": duration,
            "display_width": width,
            "display_height": height,
            "orientation": orientation,
            "style_reference_path": str(style_ref.resolve()) if style_ref else "",
            "style_id": f"style_{index % len(VISUAL_STYLES) + 1:02d}",
            "visual_style": style,
            "title_lines": list(title_lines),
            "cover_text_hash": text_hash,
            "expected_cover_path": str((cover_dir / f"{video.stem}_cover.png").resolve()),
            "overlay_layout": {"max_width_percent": 82, "max_height_percent": 22, "top_margin_percent": 3.5, "duration_seconds": 3.0},
            "prompt": _prompt(title_lines, style, bool(style_ref)),
        })
    return {
        "schema": "sj88.autocute.cover_art_prompt_manifest.v1",
        "source_directory": str(input_dir.resolve()),
        "output_directory": str(output_dir.resolve()),
        "image_generation": "Use ChatGPT built-in image_gen in chat with transparent_background=true and the style reference only; this script does not make an image API call.",
        "title_lines": list(title_lines),
        "cover_text_hash": text_hash,
        "clips": clips,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="สร้าง prompt เจนป้ายภาพโปร่งใสพร้อมข้อความไทยสำหรับวางด้านบนวิดีโอ")
    parser.add_argument("--input", required=True, type=Path, help="โฟลเดอร์วิดีโอต้นฉบับ")
    parser.add_argument("--output", required=True, type=Path, help="โฟลเดอร์เก็บ prompt manifest และภาพปก")
    parser.add_argument("--ffprobe", default="", help="พาธ ffprobe.exe หากไม่ได้อยู่ใน PATH")
    parser.add_argument("--style-ref", action="append", type=Path, help="รูปตัวอย่างสไตล์; ระบุซ้ำได้ และจะหมุนใช้ทีละคลิป")
    parser.add_argument("--title-line", action="append", help="ข้อความหนึ่งบรรทัดบนป้าย; ถ้าไม่ระบุใช้ข้อความตัวอย่างสามบรรทัด")
    args = parser.parse_args(argv)

    input_dir = args.input.expanduser().resolve()
    if not input_dir.is_dir():
        parser.error(f"ไม่พบโฟลเดอร์ input: {input_dir}")
    output_dir = args.output.expanduser().resolve()
    ffprobe = _tool_path(args.ffprobe or None, "ffprobe")
    if args.style_ref is None:
        style_references = [p.resolve() for p in (REPO_ROOT / "input" / name for name in DEFAULT_STYLE_FILES) if p.is_file()]
    else:
        style_references = [p.expanduser().resolve() for p in args.style_ref]
        missing = [p for p in style_references if not p.is_file()]
        if missing:
            parser.error("ไม่พบ style reference: " + ", ".join(map(str, missing)))
    title_lines = tuple(args.title_line) if args.title_line else DEFAULT_TITLE_LINES
    manifest = build_manifest(input_dir, output_dir, ffprobe=ffprobe, title_lines=title_lines, style_references=style_references)
    json_path = output_dir / "cover_art_prompts.json"
    md_path = output_dir / "cover_art_prompts.md"
    json_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_lines = [
        "# Prompts for Thai title overlays", "", f"Input: `{manifest['source_directory']}`",
        f"Videos: {len(manifest['clips'])}", "",
        "Use each prompt in ChatGPT image_gen with transparent_background=true and its style reference only. Do not attach a product image or source-video still.", "",
    ]
    for clip in manifest["clips"]:
        md_lines.extend([
            f"## {clip['clip_id']}: {Path(str(clip['source_video'])).name}", "",
            f"- Source SHA256: `{clip['source_sha256']}`",
            f"- Style reference: `{clip['style_reference_path'] or '(none)'}`",
            f"- Source display orientation: `{clip['orientation']}` ({clip['display_width']}×{clip['display_height']})",
            f"- Overlay layout: max {clip['overlay_layout']['max_width_percent']}% width × {clip['overlay_layout']['max_height_percent']}% height, top margin {clip['overlay_layout']['top_margin_percent']}%",
            f"- Save generated image as: `{clip['expected_cover_path']}`", "", "```text", str(clip["prompt"]), "```", "",
        ])
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(json.dumps({"ok": True, "video_count": len(manifest["clips"]), "json": str(json_path), "markdown": str(md_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
