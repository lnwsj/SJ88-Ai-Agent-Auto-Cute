"""OpenCV subject detection: 3-direction faces (multi-frame confirmed) and salient product ROI."""
from __future__ import annotations

from itertools import islice
from pathlib import Path
from typing import Any

from .geometry import _rect_iou


def detect_faces_3dir(frames: list[Path]) -> dict[str, Any]:
    """3-direction OpenCV face detector (frontal-alt2 + left/right profile) with multi-frame confirmation.

    Ported from Voice8 V6 `v6_autocute_pro_face_geometry.py` + `cover_face_placement.py`.
    Single-frame accidental detections (lamps, plates) are downgraded unless confirmed across
    frames or by multiple detectors.
    """
    try:
        import cv2
        casc_dir = Path(cv2.data.haarcascades)
        frontal = cv2.CascadeClassifier(str(casc_dir / "haarcascade_frontalface_alt2.xml"))
        if frontal.empty():
            frontal = cv2.CascadeClassifier(str(casc_dir / "haarcascade_frontalface_default.xml"))
        profile = cv2.CascadeClassifier(str(casc_dir / "haarcascade_profileface.xml"))
        if frontal.empty():
            return {"confirmed": [], "single": [], "sampled": 0, "available": False}
    except Exception:
        return {"confirmed": [], "single": [], "sampled": 0, "available": False}

    raw_hits: list[tuple[int, str, tuple[float, float, float, float]]] = []
    sampled = 0
    for f_idx, frame in enumerate(islice(frames, 6)):
        img = cv2.imread(str(frame), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        sampled += 1
        fh, fw = img.shape
        ratio = min(1.0, 640.0 / max(fh, fw))
        if ratio < 1.0:
            img = cv2.resize(img, (max(1, round(fw * ratio)), max(1, round(fh * ratio))), interpolation=cv2.INTER_AREA)
        fh, fw = img.shape
        eq = cv2.equalizeHist(img)
        min_side = max(24, round(min(fw, fh) * 0.08))

        detectors = [("frontal", frontal, eq, False)]
        if not profile.empty():
            detectors.append(("profile_l", profile, eq, False))
            detectors.append(("profile_r", profile, cv2.flip(eq, 1), True))

        for det_name, det, src, mirrored in detectors:
            found = det.detectMultiScale(src, scaleFactor=1.08, minNeighbors=5, minSize=(min_side, min_side))
            for x, y, w, h in found[:4]:
                x, y, w, h = int(x), int(y), int(w), int(h)
                if mirrored:
                    x = fw - x - w
                box = (
                    max(0.0, (x - w * 0.14) / fw),
                    max(0.0, (y - h * 0.22) / fh),
                    min(1.0, (x + w * 1.14) / fw),
                    min(1.0, (y + h * 1.14) / fh),
                )
                raw_hits.append((f_idx, det_name, box))

    # Cluster overlapping detections across frames/detectors
    clusters: list[dict[str, Any]] = []
    for f_idx, det_name, box in raw_hits:
        matched = None
        for cl in clusters:
            if _rect_iou(cl["box"], box) >= 0.30:
                matched = cl
                break
        if matched is None:
            clusters.append({"frames": {f_idx}, "detectors": {det_name}, "boxes": [box], "box": box})
        else:
            matched["frames"].add(f_idx)
            matched["detectors"].add(det_name)
            matched["boxes"].append(box)
            xs1, ys1, xs2, ys2 = zip(*matched["boxes"])
            matched["box"] = (
                sum(xs1) / len(xs1), sum(ys1) / len(ys1),
                sum(xs2) / len(xs2), sum(ys2) / len(ys2),
            )

    confirmed: list[tuple[float, float, float, float]] = []
    single: list[tuple[float, float, float, float]] = []
    for cl in clusters:
        if len(cl["frames"]) >= 2 or len(cl["detectors"]) >= 2 or sampled <= 1:
            confirmed.append(cl["box"])
        else:
            single.append(cl["box"])
    return {"confirmed": confirmed, "single": single, "sampled": sampled, "available": True}


def detect_salient_product_boxes(frames: list[Path]) -> list[dict[str, Any]]:
    """Fallback edge-density ROI detector when Vision product_boxes are unavailable."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return []
    if not frames:
        return []
    img = cv2.imread(str(frames[0]))
    if img is None:
        return []
    small = cv2.resize(img, (240, 426), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 70, 160)
    # Inspect high-detail central band (y=12%..82%) for main product/label cluster
    h, w = edges.shape
    roi = edges[int(h * 0.12):int(h * 0.82), int(w * 0.08):int(w * 0.92)]
    ys, xs = np.where(roi > 0)
    if len(xs) < 400:
        return []
    x1 = (int(np.percentile(xs, 10)) + int(w * 0.08)) / w
    x2 = (int(np.percentile(xs, 90)) + int(w * 0.08)) / w
    y1 = (int(np.percentile(ys, 10)) + int(h * 0.12)) / h
    y2 = (int(np.percentile(ys, 90)) + int(h * 0.12)) / h
    if x2 - x1 < 0.15 or y2 - y1 < 0.15:
        return []
    return [{"kind": "product", "label": "salient_subject", "box": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)]}]
