"""Extract source and exported frames at matched montage positions for human QR inspection."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

import cv2
import numpy as np


WIDTH = 1080
HEIGHT = 1920
FPS = 30
REPORT = Path(__file__).resolve().parents[1]
ROOT = REPORT.parents[2]
KNOWN = ROOT / "output/batch_20261201_nntv_nga_mala/content.json"
REVIEWED = REPORT / "logs/reviewed_qr_regions.json"
STEM = "VID_20261129_140916"
EXTRA_SOURCE_TIMES = (0.56, 6.9, 9.51, 10.63, 17.3, 17.8, 18.9, 19.59, 26.7)


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def frame(path: Path, second: float) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{second:.6f}", "-i", str(path),
         "-map", "0:v:0", "-vf", f"scale={WIDTH}:{HEIGHT}", "-frames:v", "1",
         "-pix_fmt", "bgr24", "-f", "rawvideo", "pipe:1"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(HEIGHT, WIDTH, 3)


def source_projection(image: np.ndarray, zoom: float) -> np.ndarray:
    matrix = np.float32([[zoom, 0, WIDTH * (1 - zoom) / 2], [0, zoom, HEIGHT * (1 - zoom) / 2]])
    return cv2.warpAffine(image, matrix, (WIDTH, HEIGHT), flags=cv2.INTER_LINEAR)


def choose_frames(shots: list[dict], seeds: list[dict]) -> list[dict]:
    selected: dict[int, dict] = {}
    for shot in shots:
        start = round(shot["output_start"] * FPS)
        end = round(shot["output_end"] * FPS)
        for index, reason in ((start, "shot beginning"), ((start + end) // 2, "shot middle"),
                              (end - 1, "shot ending")):
            selected[index] = {"shot": shot, "reason": reason}
    for reference in (*EXTRA_SOURCE_TIMES, *(seed["at"] for seed in seeds)):
        for shot in shots:
            local = round((reference - shot["source_start"]) * FPS)
            frames = round((shot["output_end"] - shot["output_start"]) * FPS)
            if 0 <= local < frames:
                index = round(shot["output_start"] * FPS) + local
                selected[index] = {"shot": shot, "reason": f"source reference {reference:.2f}s"}
                break
    tail = shots[-1]
    selected[round(tail["output_end"] * FPS) - 3] = {"shot": tail, "reason": "tail opacity control"}
    return [{"frame": index, **details} for index, details in sorted(selected.items())]


def panel(image: np.ndarray, label: str, height: int = 384) -> np.ndarray:
    width = 216
    factor = min(width / image.shape[1], height / image.shape[0])
    view = cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    tile = np.full((height, width, 3), (30, 44, 37), dtype=np.uint8)
    y, x = (height - view.shape[0]) // 2, (width - view.shape[1]) // 2
    tile[y:y + view.shape[0], x:x + view.shape[1]] = view
    band = np.full((33, width, 3), (30, 44, 37), dtype=np.uint8)
    cv2.putText(band, label, (7, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.49, (255, 255, 255), 1, cv2.LINE_AA)
    return np.vstack((band, tile))


def decode_count(image: np.ndarray) -> int:
    try:
        ok, decoded, _corners, _grid = cv2.QRCodeDetector().detectAndDecodeMulti(image)
        return sum(bool(text) for text in decoded) if ok else 0
    except cv2.error:
        return 0


def near_anchor(source_time: float, seeds: list[dict]) -> dict | None:
    seed = min(seeds, key=lambda item: abs(item["at"] - source_time))
    return seed if abs(seed["at"] - source_time) <= 0.6 / FPS else None


def projected_roi(image: np.ndarray, box: list[float], zoom: float) -> np.ndarray:
    x1, y1, x2, y2 = [(value - 0.5) * zoom + 0.5 for value in box]
    x_pad, y_pad = (x2 - x1) * 0.45, (y2 - y1) * 0.45
    left, right = max(0, round((x1 - x_pad) * WIDTH)), min(WIDTH, round((x2 + x_pad) * WIDTH))
    top, bottom = max(0, round((y1 - y_pad) * HEIGHT)), min(HEIGHT, round((y2 + y_pad) * HEIGHT))
    return image[top:bottom, left:right]


def compare(movie: Path, job: dict, prefix: str) -> None:
    known = json.loads(KNOWN.read_text(encoding="utf-8"))["clips"][STEM]
    source = ROOT / known["input"]
    receipt = job["verification"]
    if receipt["source_sha256"] != digest(source) or receipt["sha256"] != digest(movie):
        raise SystemExit("Source or downloaded MP4 does not match verification receipt.")
    revised = json.loads(REVIEWED.read_text(encoding="utf-8-sig"))
    if revised["source_sha256"] != receipt["source_sha256"]:
        raise SystemExit("The revised QR regions apply to a different source.")
    selections = choose_frames(receipt["creative"]["shots"], [*known["censor"], *revised["seeds"]])
    observations = []
    tiles = []
    roi_tiles = []
    tail_tiles = []
    final_frame = round(receipt["creative"]["shots"][-1]["output_end"] * FPS) - 1
    for selection in selections:
        number = selection["frame"]
        shot = selection["shot"]
        seconds = number / FPS
        local = number - round(shot["output_start"] * FPS)
        source_time = shot["source_start"] + local / FPS
        frame_count = round((shot["output_end"] - shot["output_start"]) * FPS)
        zoom = shot["zoom_start"] + (shot["zoom_end"] - shot["zoom_start"]) * local / frame_count
        original = source_projection(frame(source, source_time), zoom)
        edited = frame(movie, max(0, (number - 0.04) / FPS))
        old_count = decode_count(original)
        new_count = decode_count(edited)
        observations.append({
            "output_frame": number, "output_seconds": round(seconds, 4), "source_seconds": round(source_time, 4),
            "shot": shot["index"], "zoom": round(zoom, 3), "reason": selection["reason"],
            "source_decoded_qr": old_count, "final_decoded_qr": new_count,
        })
        tiles.append(np.hstack((
            panel(original, f"Source {source_time:.2f}s | {zoom:.2f}x"),
            panel(edited, f"Final {seconds:.2f}s | shot {shot['index'] + 1}"),
        )))
        anchor = near_anchor(source_time, revised["seeds"])
        if anchor:
            source_roi = projected_roi(original, anchor["box"], zoom)
            final_roi = projected_roi(edited, anchor["box"], zoom)
            if source_roi.size and final_roi.size:
                roi_tiles.append(np.hstack((
                    panel(source_roi, f"Source ROI {source_time:.2f}s", 246),
                    panel(final_roi, f"Final ROI {seconds:.2f}s", 246),
                )))
                observations[-1]["compared_roi"] = anchor["box"]
        if number in (final_frame - 2, final_frame):
            x1, y1, x2, y2 = (435, 1055, 735, 1375)
            tail_tiles.append(np.hstack((
                panel(original[y1:y2, x1:x2], f"Source {source_time:.3f}s", 235),
                panel(edited[y1:y2, x1:x2], f"Final {seconds:.3f}s", 235),
            )))
    if roi_tiles:
        roi_name = prefix + "independent_qr_anchor_roi.jpg"
        cv2.imencode(".jpg", np.vstack(roi_tiles), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tofile(
            str(REPORT / "screenshots" / roi_name))
    tail_name = prefix + "independent_qr_last_frame_roi.png"
    cv2.imencode(".png", np.vstack(tail_tiles))[1].tofile(str(REPORT / "screenshots" / tail_name))
    for offset in range(0, len(tiles), 4):
        batch = tiles[offset:offset + 4]
        while len(batch) < 4:
            batch.append(np.full_like(tiles[0], (244, 246, 245)))
        sheet = np.vstack((np.hstack(batch[:2]), np.hstack(batch[2:])))
        name = f"{prefix}independent_qr_comparison_{offset // 4 + 1:02d}.jpg"
        cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 93])[1].tofile(str(REPORT / "screenshots" / name))
        for item in observations[offset:offset + 4]:
            item["contact_sheet"] = "screenshots/" + name
    evidence = {
        "job_id": job["id"],
        "source_sha256": receipt["source_sha256"],
        "downloaded_mp4_sha256": receipt["sha256"],
        "source_seeds": known["censor"],
        "reviewed_source_regions": "logs/reviewed_qr_regions.json",
        "roi_comparison": "screenshots/" + roi_name if roi_tiles else None,
        "tail_roi_comparison": "screenshots/" + tail_name,
        "comparison_method": "Actual source seek projected at the recorded central zoom against decoded downloaded frames. "
                             "QR decode counts are supplemental to visual inspection of the printed badges.",
        "samples": observations,
    }
    (REPORT / "logs" / (prefix + "independent_qr_frame_index.json")).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Compared {len(observations)} downloaded frames, decoded QR count {sum(item['final_decoded_qr'] for item in observations)}.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("movie", type=Path)
    parser.add_argument("job_json", type=Path)
    parser.add_argument("--prefix", default="")
    args = parser.parse_args()
    if args.prefix and not re.fullmatch(r"[a-zA-Z0-9_-]+", args.prefix):
        parser.error("prefix must use letters, numbers, hyphens, or underscores")
    data = json.loads(args.job_json.read_text(encoding="utf-8-sig"))
    data = data.get("body", data)
    compare(args.movie, data.get("job", data), args.prefix + "_" if args.prefix else "")


if __name__ == "__main__":
    main()
