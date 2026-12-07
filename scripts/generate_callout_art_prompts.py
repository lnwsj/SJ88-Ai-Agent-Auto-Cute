#!/usr/bin/env python3
"""Prepare one transparent Thai lettering prompt per callout and video output."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import unicodedata


STYLES = (
    "embossed gold with a dark green edge and ivory highlights",
    "warm yellow with a ruby-red edge and mint highlights",
    "icy white with a royal-blue edge and silver accents",
    "ivory and gold with a red and forest-green outline",
    "pale gold with a purple and rose-gold edge",
    "white and aqua with a deep teal outline and red-gold accents",
)


def build_manifest(callouts: list[dict], outputs: int, output_dir: Path) -> dict:
    if not callouts or outputs < 1:
        raise ValueError("ต้องระบุข้อความอย่างน้อยหนึ่งรายการและจำนวน output อย่างน้อย 1")
    items = []
    for video_index in range(1, outputs + 1):
        for callout_index, item in enumerate(callouts, 1):
            text = str(item.get("text") or "").strip()
            start, end = float(item["start"]), float(item["end"])
            if not text or not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
                raise ValueError("แต่ละข้อความต้องมีข้อความและเวลาเริ่ม/จบที่ถูกต้อง")
            style = STYLES[(video_index - 1) % len(STYLES)]
            visible_characters = sum(not unicodedata.category(char).startswith("M") for char in text)
            layout = ("Split longer text into two balanced lines at a sensible word boundary" if visible_characters > 20
                      else "Use one big horizontal line")
            prompt = (
                f"Create one new transparent PNG Thai-lettering overlay for video {video_index}, message {callout_index}. "
                f"Render exactly this text with correct Thai spelling and all vowel/tone marks: ‘{text}’. "
                f"{layout}; make the letters fill most of a wide 3:1 composition and remain readable on a phone. "
                f"Festive bold dimensional lettering: {style}. Add a contrasting rim and subtle shadow, with only a few tiny sparkles. "
                "Fully transparent outside the lettering. No rectangular background, scene, product, people, logo, numbers, "
                "watermark or extra words. If a reference image is attached, use it only for lettering style."
            )
            items.append({
                "output_index": video_index, "callout_index": callout_index, "start": start, "end": end,
                "text": text, "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "visual_style": style,
                "expected_art_path": str((output_dir / "art" / f"clip_{video_index:02d}_callout_{callout_index}.png").resolve()),
                "prompt": prompt,
            })
    return {
        "schema": "sj88.autocute.callout_art_prompts.v1", "outputs": outputs,
        "generation": "Generate each item with ChatGPT image_gen and transparent_background=true; inspect Thai text and alpha before use.",
        "items": items,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="สร้าง prompt ภาพ PNG ข้อความแยกตามวิดีโอและช่วงเวลา")
    parser.add_argument("--callouts", type=Path, required=True, help="JSON array ของ start, end และ text")
    parser.add_argument("--output", type=Path, required=True, help="โฟลเดอร์เก็บ prompt และ art")
    parser.add_argument("--outputs", type=int, default=1)
    args = parser.parse_args()
    callouts = json.loads(args.callouts.read_text(encoding="utf-8"))
    if not isinstance(callouts, list) or not all(isinstance(item, dict) for item in callouts):
        parser.error("callouts ต้องเป็น JSON array ของ object")
    output = args.output.resolve()
    (output / "art").mkdir(parents=True, exist_ok=True)
    manifest = build_manifest(callouts, args.outputs, output)
    (output / "callout_art_prompts.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# PNG callout prompts", "", manifest["generation"], ""]
    for item in manifest["items"]:
        lines.extend([f"## Output {item['output_index']:02d}, callout {item['callout_index']}", "",
                      f"- Text: {item['text']}", f"- Time: {item['start']}–{item['end']} seconds",
                      f"- Save: `{item['expected_art_path']}`", "", "```text", item["prompt"], "```", ""])
    (output / "callout_art_prompts.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"ok": True, "outputs": args.outputs, "prompt_count": len(manifest["items"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
