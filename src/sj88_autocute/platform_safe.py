"""Platform UI safe-zone profiles (TikTok, Reels, Shorts, Clean) and Smart Auto-Reframe helpers."""
from __future__ import annotations

from pathlib import Path
from typing import Any

ASPECT_PRESETS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "4:5": (1080, 1350),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
}

# Normalized UI occlusion rectangles (label, x1, y1, x2, y2) for mobile short-form apps
PLATFORM_PROFILES: dict[str, dict[str, Any]] = {
    "clean": {
        "name": "Clean (No App UI Mask)",
        "top_min_percent": 3.5,
        "callout_default_percent": 6.0,
        "sub_default_percent": 84,
        "sub_max_percent": 90,
        "sub_right_margin_ratio": 0.06,
        "sub_left_margin_ratio": 0.06,
        "watermark_pos": (0.96, 0.965, 3),  # bottom-right (\an3)
        "hud_boxes": [],
    },
    "tiktok": {
        "name": "TikTok 9:16 Safe-Zone",
        "top_min_percent": 7.2,
        "callout_default_percent": 8.6,
        "sub_default_percent": 74,
        "sub_max_percent": 78,
        "sub_right_margin_ratio": 0.16,     # avoid right Like/Comment/Share column
        "sub_left_margin_ratio": 0.06,
        "watermark_pos": (0.05, 0.038, 7),  # top-left safe corner (\an7)
        "hud_boxes": [
            ("TikTok Top", 0.0, 0.0, 1.0, 0.062),
            ("TikTok Actions", 0.84, 0.44, 1.0, 0.87),
            ("TikTok Caption", 0.0, 0.80, 1.0, 1.0),
        ],
    },
    "reels": {
        "name": "Instagram Reels Safe-Zone",
        "top_min_percent": 6.8,
        "callout_default_percent": 8.2,
        "sub_default_percent": 74,
        "sub_max_percent": 78,
        "sub_right_margin_ratio": 0.15,
        "sub_left_margin_ratio": 0.06,
        "watermark_pos": (0.05, 0.036, 7),
        "hud_boxes": [
            ("Reels Top", 0.0, 0.0, 1.0, 0.058),
            ("Reels Actions", 0.85, 0.50, 1.0, 0.86),
            ("Reels Caption", 0.0, 0.80, 1.0, 1.0),
        ],
    },
    "shorts": {
        "name": "YouTube Shorts Safe-Zone",
        "top_min_percent": 6.8,
        "callout_default_percent": 8.2,
        "sub_default_percent": 75,
        "sub_max_percent": 79,
        "sub_right_margin_ratio": 0.15,
        "sub_left_margin_ratio": 0.06,
        "watermark_pos": (0.05, 0.036, 7),
        "hud_boxes": [
            ("Shorts Top", 0.0, 0.0, 1.0, 0.058),
            ("Shorts Actions", 0.85, 0.46, 1.0, 0.86),
            ("Shorts Caption", 0.0, 0.81, 1.0, 1.0),
        ],
    },
}


def get_platform_profile(platform: str | None) -> dict[str, Any]:
    key = (platform or "clean").strip().lower()
    return PLATFORM_PROFILES.get(key, PLATFORM_PROFILES["clean"])


def resolve_subtitle_position(requested_pos: int, platform: str | None, *, explicit: bool = False) -> int:
    """Return a platform-safe subtitle vertical percentage."""
    prof = get_platform_profile(platform)
    if not explicit and (platform or "clean").strip().lower() != "clean":
        return int(prof["sub_default_percent"])
    return max(10, min(int(prof["sub_max_percent"]), int(requested_pos)))


def resolve_aspect_dimensions(src_width: int, src_height: int, aspect: str = "source") -> tuple[int, int]:
    """Compute even target (width, height) for a requested aspect ratio."""
    key = (aspect or "source").strip().lower()
    if key in ASPECT_PRESETS:
        return ASPECT_PRESETS[key]
    w = max(2, (int(src_width) or 1080) // 2 * 2)
    h = max(2, (int(src_height) or 1920) // 2 * 2)
    return (w, h)


def compute_smart_reframe_center(
    frames: list[Path],
    product_boxes: list[dict[str, Any]] | None = None,
) -> tuple[float, float, str]:
    """Find focal (cx, cy) for smart auto-reframe (faces first, then Vision/salient product boxes)."""
    from .cover import detect_faces_3dir, detect_salient_product_boxes

    if frames:
        face_scan = detect_faces_3dir(frames)
        faces = face_scan.get("confirmed") or []
        if faces:
            xs = [(f[0] + f[2]) / 2.0 for f in faces]
            ys = [(f[1] + f[3]) / 2.0 for f in faces]
            cx = max(0.18, min(0.82, sum(xs) / len(xs)))
            cy = max(0.20, min(0.80, sum(ys) / len(ys)))
            return (round(cx, 4), round(cy, 4), "face_tracked")

    boxes = [b["box"] for b in (product_boxes or []) if b.get("box") and len(b["box"]) == 4]
    if not boxes and frames:
        salient = detect_salient_product_boxes(frames)
        boxes = [b["box"] for b in salient if b.get("box") and len(b["box"]) == 4]
    if boxes:
        xs = [(b[0] + b[2]) / 2.0 for b in boxes]
        ys = [(b[1] + b[3]) / 2.0 for b in boxes]
        cx = max(0.20, min(0.80, sum(xs) / len(xs)))
        cy = max(0.22, min(0.78, sum(ys) / len(ys)))
        return (round(cx, 4), round(cy, 4), "product_tracked")

    return (0.5, 0.5, "center")
