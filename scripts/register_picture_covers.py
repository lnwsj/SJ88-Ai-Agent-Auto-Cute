"""Import generated, transparent title art for picture-first runs and bind it to the locked clip."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def register(work, artwork, briefs, clip_ids):
    work = work.resolve(strict=True)
    rows = json.loads(briefs.read_text(encoding="utf-8-sig"))
    plans = {int(row["number"]): row for row in rows}
    if len(plans) != len(rows):
        raise ValueError("Duplicate clip number in cover briefs")
    covers = work / "covers"
    covers.mkdir(exist_ok=True)
    receipts = {}
    for previous in covers.glob("clip_*.json"):
        record = json.loads(previous.read_text(encoding="utf-8"))
        receipts[record["art_sha256"]] = record["clip"]
    for clip in clip_ids or sorted(plans):
        name = f"clip_{clip:03d}"
        lock = json.loads(
            (work / "ledger" / f"{name}.json").read_text(encoding="utf-8-sig")
        )
        if file_hash(Path(lock["picture_path"])) != lock["picture_sha256"]:
            raise ValueError(f"Picture lock mismatch for {name}")
        source = artwork / f"{name}.png"
        source_hash = file_hash(source)
        if receipts.get(source_hash, clip) != clip:
            raise ValueError(
                f"Cover art is already assigned to clip {receipts[source_hash]}"
            )
        prompt = plans[clip]["prompt"]
        with Image.open(source) as image:
            if image.format != "PNG" or "A" not in image.getbands():
                raise ValueError(f"Transparent PNG required for {name}")
            alpha = image.getchannel("A")
            bounds = alpha.point(lambda a: 255 if a >= 24 else 0).getbbox()
            if not bounds or alpha.getextrema()[0] > 32:
                raise ValueError(
                    f"No transparent margin or visible illustration on {name}"
                )
            # Keep final title small at the top. Transparent padding is retained
            # by the compositor, so its existing 82%-wide overlay does not grow the art.
            trimmed = image.convert("RGBA").crop(bounds)
            size = (1120, 460)
            trimmed.thumbnail((905, 370), Image.Resampling.LANCZOS)
            layer = Image.new("RGBA", size)
            layer.alpha_composite(trimmed, ((size[0] - trimmed.width) // 2, 4))
            target = covers / f"{name}.png"
            stage = target.with_suffix(".tmp.png")
            layer.save(stage, optimize=True)
            stage.replace(target)
        receipts[source_hash] = clip
        evidence = {
            "clip": clip,
            "picture_sha256": lock["picture_sha256"],
            "title": plans[clip]["lines"],
            "prompt": prompt,
            "art_sha256": source_hash,
            "cover_sha256": file_hash(target),
            "asset_source": str(source.resolve()),
            "expected_source": "fresh generated PNG for this clip",
            "art_bounds": bounds,
            "overlay_canvas": size,
            "visible_art_size": trimmed.size,
        }
        dest = covers / f"{name}.json"
        stage = dest.with_suffix(".tmp.json")
        stage.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        stage.replace(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument(
        "--artwork",
        type=Path,
        help="Defaults to WORK/generated_art with per-clip PNGs.",
    )
    parser.add_argument(
        "--briefs", type=Path, help="Defaults to WORK/cover_requests/badge_briefs.json."
    )
    parser.add_argument(
        "--clips", nargs="+", type=int, help="Defaults to all entries in the brief."
    )
    args = parser.parse_args()
    register(
        args.work,
        args.artwork or args.work / "generated_art",
        args.briefs or args.work / "cover_requests" / "badge_briefs.json",
        args.clips,
    )


if __name__ == "__main__":
    main()
