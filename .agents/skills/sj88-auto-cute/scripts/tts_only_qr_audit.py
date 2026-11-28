"""Independent QR-coverage audit of the censor tracks — on the SOURCE, without trusting the tracker's decisions.

For every analysed frame the seed patch is looked for over the whole frame (stateless, no tracking state: half-size
search over a wide scale ladder, confirmed at full size). A detection scoring >= DETECT means "the QR is visible
there"; the tracked box (x the sticker pad) must cover it. Every uncovered detection is printed and put on a sheet
(tracked box cyan, detection red). A clip passes when nothing is printed.

usage:
  py -3.11 tts_only_qr_audit.py --content output/<batch>/content.json [--detect 0.55] [--every 1] [STEM ...]
  -> output/_frames/audit/<STEM>_qraudit.jpg for the clips with an uncovered detection (0 API, ~1 min per clip)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src"))  # the engine (same as tts_only_common)

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

DETECT_DEFAULT = 0.55   # detection score from which a frame counts as "the target is clearly visible here"
COARSE = 0.55           # half-size search score needed before the full-size confirmation is run


def detect(frame: np.ndarray, template: np.ndarray, template_small: np.ndarray, steps: tuple, detect: float, match):
    """(score, cx, cy, scale) of the best whole-frame match of `template`, or None when it is not clear."""
    small = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    score, gx, gy, scale = match(small, template_small, small.shape[1] / 2, small.shape[0] / 2, 1.0, max(small.shape[:2]), steps)
    if score < COARSE:
        return None
    score, x, y, scale = match(frame, template, gx * 2, gy * 2, scale, 40)
    return (score, x, y, scale) if score >= detect else None


def audit_clip(content: dict, stem: str, detect_at: float, every: int, out_dir: Path) -> bool:
    from sj88_autocute.config import find_tool
    from sj88_autocute.cover.censor import COVER_PAD
    from sj88_autocute.cover.tracker import ANALYSIS_FPS, WIDE_STEPS, _frames, _match, track_seeds

    seeds = sorted(content["clips"][stem]["censor"], key=lambda s: s["at"])
    source = Path(content["clips"][stem]["input"])
    if not source.is_absolute():
        source = Path.cwd() / source
    tracks = track_seeds(source, seeds)
    frames, reds, whites, width, height = _frames(find_tool("ffmpeg"), source)
    by_time: dict[float, list[dict]] = {}
    for track in tracks:
        for sample in track:
            by_time.setdefault(sample["t"], []).append(sample)
    templates = {}
    for index, seed in enumerate(seeds):
        x1, y1 = int(round(seed["box"][0] * width)), int(round(seed["box"][1] * height))
        x2, y2 = int(round(seed["box"][2] * width)), int(round(seed["box"][3] * height))
        patch = frames[int(round(seed["at"] * ANALYSIS_FPS))][y1:y2, x1:x2].copy()
        templates[index] = (patch, cv2.resize(patch, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))

    def seed_for(t: float) -> tuple[int, bool]:
        """Index of the seed responsible for source time t (since/until), and whether t lies inside its range."""
        for index, seed in enumerate(seeds):
            if seed.get("since", 0.0) <= t <= seed.get("until", 1e9):
                return index, True
        return min(range(len(seeds)), key=lambda i: abs(seeds[i]["at"] - t)), False

    seen = missed = 0
    report, tiles = [], []
    for index in range(0, frames.shape[0], every):
        t = round(index / ANALYSIS_FPS, 3)
        which, in_range = seed_for(t)
        patch, patch_small = templates[which]
        hit = detect(frames[index], patch, patch_small, WIDE_STEPS, detect_at, _match)
        if hit is None:
            continue
        seen += 1
        score, dx, dy, scale = hit
        half_w, half_h = patch.shape[1] * scale / 2, patch.shape[0] * scale / 2
        samples = by_time.get(t) or []
        if any(abs(s["cx"] * width - dx) <= 0.55 * 2 * half_w and abs(s["cy"] * height - dy) <= 0.55 * 2 * half_h for s in samples):
            continue
        missed += 1
        outside = "" if in_range else "  (outside the since/until of its seed)"
        report.append(f"   t={t:.1f}s  score {score:.2f}  at ({dx:.0f},{dy:.0f})  size {2 * half_w:.0f}x{2 * half_h:.0f}"
                     f"{outside}  tracked samples at t: {len(samples)}")
        view = cv2.cvtColor(frames[index], cv2.COLOR_GRAY2BGR)
        for s in samples:
            x1, y1 = int(s["cx"] * width - s["w"] * width * COVER_PAD / 2), int(s["cy"] * height - s["h"] * height * COVER_PAD / 2)
            cv2.rectangle(view, (x1, y1), (x1 + int(s["w"] * width * COVER_PAD), y1 + int(s["h"] * height * COVER_PAD)), (255, 255, 0), 3)
        cv2.rectangle(view, (int(dx - half_w), int(dy - half_h)), (int(dx + half_w), int(dy + half_h)), (0, 0, 255), 3)
        half = int(max(2 * half_w, 2 * half_h) * 1.6)
        x0, y0 = min(max(0, int(dx) - half), max(0, width - 2 * half)), min(max(0, int(dy) - half), max(0, height - 2 * half))
        crop = view[y0:y0 + 2 * half, x0:x0 + 2 * half]
        crop = cv2.copyMakeBorder(crop, 0, max(0, 2 * half - crop.shape[0]), 0, max(0, 2 * half - crop.shape[1]), cv2.BORDER_CONSTANT, value=(0, 0, 0))
        crop = cv2.resize(crop, (320, 320), interpolation=cv2.INTER_AREA)
        cv2.rectangle(crop, (0, 0), (320, 18), (0, 0, 0), -1)
        cv2.putText(crop, f"t={t:.1f} score={score:.2f}", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)
        tiles.append(crop)

    print(f"{stem}: tracks {[len(t) for t in tracks]}  frames with a clear detection: {seen}  UNCOVERED: {missed}")
    for line in report:
        print(line)
    if tiles:
        cols = min(6, len(tiles))
        rows = -(-len(tiles) // cols)
        sheet = np.full((rows * 324, cols * 324, 3), 255, np.uint8)
        for i, crop in enumerate(tiles):
            r, c = divmod(i, cols)
            sheet[r * 324:r * 324 + 320, c * 324:c * 324 + 320] = crop
        out = out_dir / f"{stem}_qraudit.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 86])[1].tofile(str(out))
        print(f"   sheet: {out}")
    return missed == 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent coverage audit of the censor tracks of a TTS-only batch.")
    parser.add_argument("--content", required=True)
    parser.add_argument("--detect", type=float, default=DETECT_DEFAULT)
    parser.add_argument("--every", type=int, default=1, help="analyse every Nth frame (10 fps)")
    parser.add_argument("--out", default="output/_frames/audit")
    parser.add_argument("stems", nargs="*", help="clip stems with a censor block (default: all of them)")
    args = parser.parse_args()

    import json

    content = json.loads(Path(args.content).read_text(encoding="utf-8"))
    stems = args.stems or [stem for stem, clip in content["clips"].items() if clip.get("censor")]
    ok = True
    for stem in stems:
        if not content["clips"].get(stem, {}).get("censor"):
            print(f"{stem}: no censor block — skipped")
            continue
        ok = audit_clip(content, stem, args.detect, args.every, Path(args.out)) and ok
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
