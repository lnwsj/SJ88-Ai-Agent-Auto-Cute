"""Computer-Vision Shot Quality Scorer: junk leader/tail trimming, best-shot hook picker & auto exposure rescue."""
from __future__ import annotations

from pathlib import Path
from typing import Any


def _colorfulness_score(bgr) -> float:
    """Hasler & Süsstrunk (2003) colorfulness metric normalized roughly to 0..1."""
    import numpy as np

    b, g, r = bgr[:, :, 0].astype(np.float32), bgr[:, :, 1].astype(np.float32), bgr[:, :, 2].astype(np.float32)
    rg = np.abs(r - g)
    yb = np.abs(0.5 * (r + g) - b)
    std_root = float(np.sqrt(np.var(rg) + np.var(yb)))
    mean_root = float(np.sqrt(np.mean(rg) ** 2 + np.mean(yb) ** 2))
    raw = std_root + 0.3 * mean_root
    return max(0.0, min(1.0, raw / 90.0))


def score_video_timeline(
    video_path: Path,
    *,
    sample_fps: float = 2.0,
    hook_len: float = 2.2,
) -> dict[str, Any]:
    """Scan video frames at ~2fps for sharpness, brightness, colorfulness, scene cuts, junk leader/tail & hero hook window."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return {"available": False, "samples": [], "usable_start": 0.0, "usable_end": None, "best_hook": None}

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"available": False, "samples": [], "usable_start": 0.0, "usable_end": None, "best_hook": None}

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = (total_frames / fps) if (fps > 0 and total_frames > 0) else 0.0
    step = max(1, int(round(fps / max(0.5, sample_fps))))

    samples: list[dict[str, Any]] = []
    prev_hist = None
    scene_cuts: list[float] = []
    frame_idx = 0
    try:
        while True:
            ok = cap.grab()
            if not ok:
                break
            if frame_idx % step == 0:
                ok_ret, frame = cap.retrieve()
                if not ok_ret or frame is None:
                    break
                ts = frame_idx / fps if fps > 0 else 0.0
                small = cv2.resize(frame, (240, 426), interpolation=cv2.INTER_AREA)
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)

                lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                sharp_norm = min(1.0, lap_var / 220.0)
                brightness = float(np.mean(gray))
                contrast = float(np.std(gray))
                # Penalize very dark (<38) or blown-out (>235) frames
                if brightness < 38.0:
                    exp_score = brightness / 38.0
                elif brightness > 235.0:
                    exp_score = max(0.0, (255.0 - brightness) / 20.0)
                else:
                    exp_score = 1.0 - abs(brightness - 135.0) / 170.0
                color_norm = _colorfulness_score(small)

                # Histogram diff for scene cuts
                hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
                cv2.normalize(hist, hist)
                diff = 0.0
                if prev_hist is not None:
                    corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
                    diff = max(0.0, 1.0 - corr)
                    if diff >= 0.38 and ts >= 1.2:
                        scene_cuts.append(round(ts, 2))
                prev_hist = hist

                quality = round(0.45 * sharp_norm + 0.30 * max(0.0, exp_score) + 0.25 * color_norm, 3)
                is_junk = (lap_var < 18.0) or (brightness < 24.0) or (brightness > 245.0) or (contrast < 10.0)
                samples.append({
                    "t": round(ts, 2),
                    "sharpness": round(lap_var, 1),
                    "brightness": round(brightness, 1),
                    "contrast": round(contrast, 1),
                    "colorfulness": round(color_norm, 3),
                    "scene_diff": round(diff, 3),
                    "quality": quality,
                    "is_junk": is_junk,
                })
            frame_idx += 1
    finally:
        cap.release()

    if not samples:
        return {"available": False, "samples": [], "usable_start": 0.0, "usable_end": duration, "best_hook": None}

    if duration <= 0:
        duration = samples[-1]["t"] + (1.0 / max(0.5, sample_fps))

    # Determine usable non-junk leader/tail bounds (never trim away >40% of the clip)
    good = [s for s in samples if not s["is_junk"]]
    usable_start = 0.0
    usable_end = round(duration, 2)
    if good:
        cand_start = good[0]["t"]
        cand_end = min(duration, good[-1]["t"] + 0.5)
        if cand_end - cand_start >= max(3.5, duration * 0.60):
            usable_start = round(cand_start, 2)
            usable_end = round(cand_end, 2)

    # Find sharpest, richest hero hook window (after the first 2.5s so it truly teases a highlight!)
    best_hook = None
    win_len = max(1.5, min(3.0, float(hook_len)))
    if duration >= win_len + 3.0:
        best_score = -1.0
        for s in samples:
            st = s["t"]
            if st < max(usable_start + 2.0, 2.5) or st + win_len > usable_end - 0.5:
                continue
            in_win = [x for x in samples if st <= x["t"] <= st + win_len]
            if not in_win or any(x["is_junk"] for x in in_win):
                continue
            avg_q = sum(x["quality"] for x in in_win) / len(in_win)
            if avg_q > best_score:
                best_score = avg_q
                best_hook = {"start": round(st, 2), "len": round(win_len, 2), "score": round(avg_q, 3)}

    # Auto-exposure rescue recommendation for dark or washed-out clips
    avg_bright = sum(s["brightness"] for s in samples) / len(samples)
    avg_contrast = sum(s["contrast"] for s in samples) / len(samples)
    rescue_filter = ""
    if avg_bright < 78.0:
        lift = min(0.14, round((92.0 - avg_bright) / 260.0, 3))
        gamma = min(1.28, round(1.0 + (92.0 - avg_bright) / 180.0, 3))
        rescue_filter = f"eq=brightness={lift}:gamma={gamma}:contrast=1.08:saturation=1.10"
    elif avg_contrast < 28.0:
        rescue_filter = "eq=contrast=1.14:saturation=1.10"

    return {
        "available": True,
        "duration": round(duration, 2),
        "sample_count": len(samples),
        "mean_brightness": round(avg_bright, 1),
        "mean_contrast": round(avg_contrast, 1),
        "mean_quality": round(sum(s["quality"] for s in samples) / len(samples), 3),
        "junk_frames": sum(1 for s in samples if s["is_junk"]),
        "usable_start": usable_start,
        "usable_end": usable_end,
        "trimmed_junk_seconds": round(max(0.0, usable_start + max(0.0, duration - usable_end)), 2),
        "scene_cuts": scene_cuts[:20],
        "best_hook": best_hook,
        "needs_exposure_rescue": bool(rescue_filter),
        "rescue_filter": rescue_filter,
    }
