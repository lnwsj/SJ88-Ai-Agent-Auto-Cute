"""Extract actual output frames and compare them to the planned source windows."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

REPORT = Path(__file__).resolve().parent


def frame_at(path: str, seconds: float) -> np.ndarray:
    capture = cv2.VideoCapture(path)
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
    mode = sys.argv[1] if len(sys.argv) > 1 else "pilot"
    response = json.loads((REPORT / "api" / mode / "response.json").read_text(encoding="utf-8"))
    payload = json.loads(response["result"]["content"][0]["text"])
    inputs = {int(source["index"]): source for source in payload["inputs"]}
    all_checks = []
    for index, output in enumerate(payload["outputs"], 1):
        segments = output["cut_segments"]
        width, height = 180, 320
        sheet = Image.new("RGB", (width * 5, (height + 40) * 2), "#121722")
        draw = ImageDraw.Draw(sheet)
        t = 0.0
        checks = []
        for j, segment in enumerate(segments):
            mid = float(segment["len"]) / 2
            source = inputs[int(segment["src"])]
            original = frame_at(source["path"], float(segment["start"]) + mid)
            rendered = frame_at(output["final_mp4"], t + mid)
            original = cv2.resize(original, (180, 320), interpolation=cv2.INTER_AREA)
            rendered = cv2.resize(rendered, (180, 320), interpolation=cv2.INTER_AREA)
            # The top title badge occupies part of the first three seconds.
            region_original = original[95:, :, :].astype(np.float32)
            region_rendered = rendered[95:, :, :].astype(np.float32)
            mae = float(np.mean(np.abs(region_original - region_rendered)))
            corr = float(np.corrcoef(region_original.ravel(), region_rendered.ravel())[0, 1])
            row, col = divmod(j, 5)
            if row < 2:
                x, y = col * width, row * (height + 40)
                sheet.paste(Image.fromarray(rendered), (x, y + 40))
                draw.text((x + 4, y + 4), f"{j+1:02d}  src {segment['src']+1} @ {segment['start']:.1f}s", fill="white")
                draw.text((x + 4, y + 20), f"out {t+mid:.1f}s  corr {corr:.2f}", fill="#b7c4da")
            checks.append({"shot": j + 1, "source_index": segment["src"], "source_name": source["name"], "source_time": round(float(segment["start"]) + mid, 3), "output_time": round(t + mid, 3), "mean_absolute_difference": round(mae, 2), "pixel_correlation": round(corr, 4)})
            t += float(segment["len"])
        path = REPORT / "frames" / f"{mode}_{index:02d}_shots.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(path, quality=90)
        all_checks.append({"output": output["final_mp4"], "contact_sheet": str(path), "shots": checks})
    (REPORT / "frames" / f"{mode}_frame_comparison.json").write_text(json.dumps(all_checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"mode": mode, "outputs": len(all_checks), "min_correlation": min(s["pixel_correlation"] for o in all_checks for s in o["shots"]), "contact_sheets": [x["contact_sheet"] for x in all_checks]}))


if __name__ == "__main__":
    main()
