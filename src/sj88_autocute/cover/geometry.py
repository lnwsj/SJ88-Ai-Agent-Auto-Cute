"""Rectangle overlap / IoU helpers shared by the detectors and the adaptive layout planner."""
from __future__ import annotations


def _rect_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h


def _rect_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    inter = _rect_overlap(a, b)
    if inter <= 0:
        return 0.0
    union = _rect_overlap(a, a) + _rect_overlap(b, b) - inter
    return inter / max(1e-6, union)
