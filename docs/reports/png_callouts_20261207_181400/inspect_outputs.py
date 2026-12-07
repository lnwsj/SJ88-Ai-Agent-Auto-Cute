"""Inspect real PNG callout frames, timing, source hashes and copied audio."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[2]
sys.path.insert(0, str(ROOT / "src"))
from sj88_autocute.config import find_tool  # noqa: E402
from sj88_autocute.media import probe_video  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest()


def audio_hash(path: Path) -> str:
    result = subprocess.run([find_tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-i", str(path),
                             "-map", "0:a:0", "-c:a", "copy", "-f", "hash", "-hash", "sha256", "-"],
                            capture_output=True, check=True, timeout=120)
    return result.stdout.decode("ascii").strip().partition("=")[2].lower()


def frame_at(path: Path, seconds: float) -> np.ndarray:
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise RuntimeError(f"Cannot open {path}")
        capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        ok, frame = capture.read()
        if not ok:
            raise RuntimeError(f"Cannot decode {path} at {seconds}")
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    finally:
        capture.release()


def main() -> None:
    previous = ROOT / "docs/reports/varied_montage_20261207_174200"
    baseline = json.loads((previous / "source_hash_validation.json").read_text(encoding="utf-8"))
    previous_response = json.loads((previous / "api/final/response.json").read_text(encoding="utf-8"))
    previous_payload = json.loads(previous_response["result"]["content"][0]["text"])
    source_hashes = [{"path": s["path"], "expected_sha256": s["after_sha256"],
                      "current_sha256": sha256(Path(s["path"]))} for s in baseline]
    for source in source_hashes:
        source["unchanged"] = source["expected_sha256"] == source["current_sha256"]
    results = []
    overview = Image.new("RGB", (900, 6 * 235), (22, 26, 35))
    overview_draw = ImageDraw.Draw(overview)
    for i in range(1, 7):
        case = REPORT / "api" / f"clip_{i:02d}"
        request = json.loads((case / "request.json").read_text(encoding="utf-8"))
        response = json.loads((case / "response.json").read_text(encoding="utf-8"))
        payload = json.loads(response["result"]["content"][0]["text"])
        video = Path(payload["final_mp4"])
        base = previous / "output/final" / f"VID_20261202_193846_cut{i:02d}_edited.mp4"
        cache = Path(request["params"]["arguments"]["cache_dir"])
        cache_state = json.loads((cache / "state.json").read_text(encoding="utf-8"))
        clean = Path(cache_state["muxed_mp4"])
        callouts = payload["visual_callouts"]
        differences = []
        board = Image.new("RGB", (360 * 4, 690), (23, 26, 35))
        draw = ImageDraw.Draw(board)
        for j, (seconds, should_show) in enumerate([(3.05, False), (4.5, True), (7.0, False), (10.4, True), (11.9, False)]):
            actual = frame_at(video, seconds)
            original = frame_at(clean, seconds)
            region = slice(0, round(actual.shape[0] * 0.25))
            delta = np.max(np.abs(actual[region].astype(np.int16) - original[region].astype(np.int16)), axis=2)
            ratio = float((delta > 30).mean())
            differences.append({"time_seconds": seconds, "should_show_callout": should_show,
                                "top_region_changed_ratio": round(ratio, 4)})
            if j in (0, 1, 2, 3):
                image = Image.fromarray(actual)
                image.thumbnail((360, 640))
                board.paste(image, (j * 360, 50))
                draw.text((j * 360 + 8, 10), f"{seconds:.2f}s  diff {ratio:.3f}", fill="white")
            if j in (1, 3):
                crop = Image.fromarray(actual[:round(actual.shape[0] * 0.25)])
                crop.thumbnail((450, 200))
                overview.paste(crop, ((0 if j == 1 else 450), (i - 1) * 235 + 30))
        overview_draw.text((8, (i - 1) * 235 + 8), f"VIDEO {i:02d}: FIRST CALLOUT", fill="white")
        overview_draw.text((458, (i - 1) * 235 + 8), f"VIDEO {i:02d}: SECOND CALLOUT", fill="white")
        sheet = REPORT / "frames" / f"clip_{i:02d}_timing.jpg"
        board.save(sheet, quality=92)
        probe = probe_video(video)
        checks = {
            "request_response_id_match": request["id"] == response["id"],
            "api_ok": bool(payload.get("ok")) and not response["result"]["isError"],
            "output_sha256_matches": sha256(video) == payload["final_sha256"],
            "portrait_1080x1920": (probe["width"], probe["height"]) == (1080, 1920),
            "duration_12_seconds": abs(probe["duration"] - 12) <= 0.05,
            "audio_stream_copied": audio_hash(video) == audio_hash(base),
            "baseline_matches_previous_manifest": sha256(base) == previous_payload["outputs"][i - 1]["final_sha256"],
            "baseline_has_10_shots_from_6_sources": (
                len(previous_payload["outputs"][i - 1]["cut_segments"]) == 10
                and len({s["src"] for s in previous_payload["outputs"][i - 1]["cut_segments"]}) == 6
            ),
            "two_png_callouts": len(callouts) == 2 and all(c["mode"] == "png_image_art" for c in callouts),
            "art_sha256_matches": len(callouts) == 2 and all(sha256(Path(c["art_path"])) == c["art_sha256"] for c in callouts),
            "qa_passed": payload["qa"]["passed"] is True,
            "visible_during_first": differences[1]["top_region_changed_ratio"] > 0.03,
            "visible_during_second": differences[3]["top_region_changed_ratio"] > 0.03,
            "absent_between": differences[2]["top_region_changed_ratio"] < 0.03,
            "absent_after": differences[4]["top_region_changed_ratio"] < 0.03,
        }
        results.append({"index": i, "video": str(video), "source_video": str(base), "output_sha256": sha256(video),
                        "baseline_sha256": sha256(base), "checks": checks, "differences": differences,
                        "callouts": callouts, "frame_sheet": str(sheet), "warnings": payload["qa"]["warnings"]})
    overview.save(REPORT / "frames" / "all_callouts_overview.jpg", quality=93)
    (REPORT / "source_hash_validation.json").write_text(json.dumps(source_hashes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (REPORT / "media_validation.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"outputs": len(results), "all_checks_passed": sum(all(r["checks"].values()) for r in results),
                      "source_hashes_unchanged": all(s["unchanged"] for s in source_hashes),
                      "failed_checks": [{"index": r["index"], "checks": [k for k,v in r["checks"].items() if not v]} for r in results if not all(r["checks"].values())]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
