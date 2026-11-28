"""Adaptive 3-stage cover / callout placement that avoids faces, product ROIs, subtitles and UI."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from .detection import detect_faces_3dir, detect_salient_product_boxes
from .geometry import _rect_overlap


def choose_adaptive_cover_layout(
    frames: list[Path],
    width: int,
    height: int,
    *,
    requested_position: str = "auto",
    requested_scale: float = 1.0,
    subtitle_position: int = 84,
    subtitles_enabled: bool = True,
    product_boxes: list[dict[str, Any]] | None = None,
    platform: str = "clean",
) -> dict[str, Any]:
    """3-stage adaptive cover placement (standard -> shifted -> scaled) avoiding faces, product labels, subs, and app UI.

    Ported from Voice8 V6 `V6_AUTOCUTE_PRO_FACE_PLACEMENT.md` adaptive fallback spec.
    """
    from ..platform_safe import get_platform_profile

    prof = get_platform_profile(platform)
    top_floor = float(prof["top_min_percent"])
    eff_sub_pos = min(int(prof["sub_max_percent"]), int(subtitle_position)) if platform != "clean" else int(subtitle_position)

    face_scan = detect_faces_3dir(frames)
    faces = face_scan["confirmed"]
    prod_items = list(product_boxes or [])
    if not prod_items and frames:
        prod_items = detect_salient_product_boxes(frames)
    prod_rects = [tuple(item["box"]) for item in prod_items if item.get("box") and len(item["box"]) == 4]

    protected_boxes = [
        *[{"kind": "face", "label": "face", "box": [round(v, 4) for v in f]} for f in faces],
        *prod_items,
    ]

    base_scale = min(width * 0.90 / 456, height * 0.24 / 208)
    base_w_norm = (456 * base_scale) / max(1, width)
    base_h_norm = (208 * base_scale) / max(1, height)

    def make_rect(top_pct: float, scale_factor: float) -> tuple[float, float, float, float]:
        w_n = min(0.96, base_w_norm * scale_factor)
        h_n = min(0.40, base_h_norm * scale_factor)
        x1 = max(0.02, (1.0 - w_n) / 2.0)
        y1 = max(top_floor / 100.0, min(0.95 - h_n, top_pct / 100.0))
        return (x1, y1, x1 + w_n, y1 + h_n)

    sub_y = eff_sub_pos / 100.0
    sub_band = (0.0, max(0.0, sub_y - 0.065), 1.0, min(1.0, sub_y + 0.065)) if subtitles_enabled else None

    def evaluate(rect: tuple[float, float, float, float], pref_y: float) -> tuple[float, float, float, float, float]:
        rect_area = max(1e-6, _rect_overlap(rect, rect))
        sub_ov = (_rect_overlap(rect, sub_band) / rect_area) if sub_band else 0.0
        face_ov = max((_rect_overlap(rect, f) / max(1e-6, _rect_overlap(f, f)) for f in faces), default=0.0)
        # Track both fraction of product occluded and fraction of cover box sitting on top of products
        prod_ov = max((_rect_overlap(rect, p) / max(1e-6, _rect_overlap(p, p)) for p in prod_rects), default=0.0)
        cover_on_prod = max((_rect_overlap(rect, p) / rect_area for p in prod_rects), default=0.0)
        return (sub_ov, face_ov, prod_ov, cover_on_prod, abs(rect[1] - pref_y))

    pref_top = max(4.8, top_floor)
    if requested_position in {"top", "center", "bottom"}:
        # `requested_scale` < 1 shrinks the cover (a close-up whose product name sits mid-frame needs a smaller
        # block to leave the name visible above the subtitles)
        scale = max(0.5, min(1.0, float(requested_scale or 1.0)))
        cover_h = base_h_norm * scale
        pos_top = {
            "top": pref_top,
            "center": (1.0 - cover_h) * 50.0,
            "bottom": max(pref_top, (min(0.92, (eff_sub_pos - 6) / 100.0) - cover_h) * 100.0),
        }[requested_position]
        rect = make_rect(pos_top, scale)
        sub_ov, face_ov, prod_ov, _, _ = evaluate(rect, rect[1])
        return {
            "stage": "manual",
            "strategy": "manual",
            "platform": platform,
            "position": requested_position,
            "top_percent": round(rect[1] * 100.0, 2),
            "scale_factor": scale,
            "selected_rect": [round(v, 4) for v in rect],
            "selected_face_overlap": round(face_ov, 4),
            "selected_product_overlap": round(prod_ov, 4),
            "selected_sub_overlap": round(sub_ov, 4),
            "face_count": len(faces),
            "single_frame_faces": len(face_scan["single"]),
            "protected_boxes": protected_boxes,
        }

    # Check if the default top safe zone is free of confirmed faces
    top_ref_rect = make_rect(pref_top, 1.0)
    _, top_face_ov, _, _, _ = evaluate(top_ref_rect, pref_top / 100.0)
    top_face_free = top_face_ov <= 0.02

    def candidate_allowed(top_pct: float, prod_ov: float, cover_on_prod: float) -> bool:
        """Prevent dropping covers onto middle/lower full-bleed food/subjects when no face blocks the top."""
        if not top_face_free or top_pct < 20.0:
            return True
        # Only move below the top safe zone without a face forcing us if the lower slot is genuinely clear
        return prod_ov <= 0.05 and cover_on_prod <= 0.08

    # Stage 1: standard positions (top, center, bottom) at full scale 1.0
    std_candidates = [
        ("top", pref_top),
        ("center", (1.0 - base_h_norm) * 50.0),
        ("bottom", max(pref_top, (0.90 - base_h_norm) * 100.0)),
    ]
    best = None
    for pos_name, top_pct in std_candidates:
        rect = make_rect(top_pct, 1.0)
        sub_ov, face_ov, prod_ov, cover_on_prod, dist = evaluate(rect, pref_top / 100.0)
        if not candidate_allowed(top_pct, prod_ov, cover_on_prod):
            continue
        score = (sub_ov > 0.02, face_ov > 0.02, round(face_ov, 3), round(prod_ov, 3), dist)
        cand = (score, "standard", pos_name, rect, 1.0, face_ov, prod_ov, sub_ov)
        if best is None or cand[0] < best[0]:
            best = cand

    # Stage 2: shifted vertical sweep if standard overlaps faces or >18% of a product box
    if best and (best[5] > 0.02 or best[6] > 0.18 or best[7] > 0.02):
        for top_pct in [max(3.2, top_floor), max(4.0, top_floor), max(5.5, top_floor + 0.5), 8.5, 12.0, 18.0, 26.0, 38.0, 52.0, 62.0]:
            rect = make_rect(top_pct, 1.0)
            sub_ov, face_ov, prod_ov, cover_on_prod, dist = evaluate(rect, pref_top / 100.0)
            if not candidate_allowed(top_pct, prod_ov, cover_on_prod):
                continue
            score = (sub_ov > 0.02, face_ov > 0.02, round(face_ov, 3), round(prod_ov, 3), dist)
            pos_name = "top" if top_pct < 25 else ("center" if top_pct < 55 else "bottom")
            cand = (score, "shifted", pos_name, rect, 1.0, face_ov, prod_ov, sub_ov)
            if cand[0] < best[0]:
                best = cand

    # Stage 3: scaled fallback — reserve deep scaling (0.78/0.72) for face avoidance; use gentle 0.88 for top product clearance
    if best and (best[5] > 0.02 or best[6] > 0.22 or best[7] > 0.02):
        scale_ladder = (0.88, 0.78, 0.72) if not top_face_free else (0.88,)
        sweep_tops = (
            [max(3.2, top_floor), max(4.5, top_floor), 8.0, 11.0, 52.0, 60.0]
            if not top_face_free
            else [max(3.2, top_floor), max(4.0, top_floor), max(5.0, top_floor + 0.5), 52.0, 60.0]
        )
        for sf in scale_ladder:
            for top_pct in sweep_tops:
                rect = make_rect(top_pct, sf)
                sub_ov, face_ov, prod_ov, cover_on_prod, dist = evaluate(rect, top_floor / 100.0)
                if not candidate_allowed(top_pct, prod_ov, cover_on_prod):
                    continue
                score = (sub_ov > 0.02, face_ov > 0.02, round(face_ov, 3), round(prod_ov, 3), dist + (1.0 - sf) * 0.25)
                pos_name = "top" if top_pct < 25 else ("center" if top_pct < 55 else "bottom")
                cand = (score, "scaled", pos_name, rect, sf, face_ov, prod_ov, sub_ov)
                if cand[0] < best[0]:
                    best = cand

    _, stage, pos_name, rect, sf, face_ov, prod_ov, sub_ov = best
    return {
        "stage": stage,
        "strategy": "adaptive_face_product" if (faces or prod_rects) else "default_top",
        "platform": platform,
        "position": pos_name,
        "top_percent": round(rect[1] * 100.0, 2),
        "scale_factor": sf,
        "selected_rect": [round(v, 4) for v in rect],
        "selected_face_overlap": round(face_ov, 4),
        "selected_product_overlap": round(prod_ov, 4),
        "selected_sub_overlap": round(sub_ov, 4),
        "face_count": len(faces),
        "single_frame_faces": len(face_scan["single"]),
        "protected_boxes": protected_boxes,
    }


def detect_face_safe_position(
    frames: list[Path],
    width: int,
    height: int,
    subtitle_position: int = 84,
    *,
    product_boxes: list[dict[str, Any]] | None = None,
    platform: str = "clean",
) -> dict[str, Any]:
    """Backward-compatible wrapper around `choose_adaptive_cover_layout`."""
    return choose_adaptive_cover_layout(
        frames, width, height,
        requested_position="auto",
        subtitle_position=subtitle_position,
        product_boxes=product_boxes,
        platform=platform,
    )


def choose_callout_top_percent(
    protected_boxes: list[dict[str, Any]] | None,
    *,
    subtitle_position: int = 84,
    default_top_percent: float = 6.2,
    platform: str = "clean",
) -> float:
    """Pick the cleanest safe vertical slot for top visual callout badges respecting platform UI."""
    from ..platform_safe import get_platform_profile

    prof = get_platform_profile(platform)
    min_top = float(prof["callout_default_percent"]) if platform != "clean" else 5.2
    eff_default = max(min_top, float(default_top_percent))
    if not protected_boxes:
        return round(eff_default, 2)
    faces = [tuple(b["box"]) for b in protected_boxes if b.get("kind") == "face" and b.get("box")]
    prods = [tuple(b["box"]) for b in protected_boxes if b.get("kind") != "face" and b.get("box")]
    sub_y = subtitle_position / 100.0
    sub_band = (0.0, max(0.0, sub_y - 0.06), 1.0, min(1.0, sub_y + 0.06))

    top_candidates = sorted({round(max(min_top, p), 2) for p in (5.2, 6.2, 7.8, 10.0, 12.5)})
    lower_pct = max(16.0, subtitle_position - 13.0)

    def score_slot(pct: float) -> tuple[bool, float, float, float, float]:
        rect = (0.10, max(0.02, pct / 100.0 - 0.026), 0.90, min(0.95, pct / 100.0 + 0.026))
        sub_ov = _rect_overlap(rect, sub_band)
        face_ov = max((_rect_overlap(rect, f) / max(1e-6, _rect_overlap(f, f)) for f in faces), default=0.0)
        prod_ov = max((_rect_overlap(rect, p) / max(1e-6, _rect_overlap(p, p)) for p in prods), default=0.0)
        return (sub_ov > 0.001, round(face_ov, 3), round(prod_ov, 3), abs(pct - eff_default), pct)

    top_scored = [score_slot(p) for p in top_candidates]
    best = min(top_scored, key=lambda s: s[:4])

    low = score_slot(lower_pct)
    top_has_face = best[1] > 0.02
    lower_is_genuinely_clear = (not low[0]) and (low[1] <= 0.02) and (low[2] <= 0.03)
    if (top_has_face and low[:3] < best[:3]) or (best[2] > 0.08 and lower_is_genuinely_clear):
        best = low
    return round(best[4], 2)


def resolve_cover_duration(video_duration: float, duration_mode: str = "intro_3s", custom_sec: float = 3.0) -> float:
    """Resolve Voice8 cover duration modes (`intro_3s` | `intro_5s` | `full` | `custom`)."""
    dur = max(0.5, float(video_duration))
    mode = (duration_mode or "intro_3s").strip().lower()
    if mode == "full":
        return dur
    if mode == "intro_5s":
        return min(dur, 5.0)
    if mode == "custom":
        return min(dur, max(0.5, float(custom_sec)))
    return min(dur, max(0.5, float(custom_sec) if custom_sec != 3.0 else 3.0))


def sanitize_cover_custom(custom: list[dict[str, Any]] | dict[str, Any] | None) -> list[dict[str, Any]]:
    """Validate per-line custom cover overrides (ported from Voice8 V5_AUTO_CUSTOM_COVERS)."""
    if not custom:
        return []
    raw_lines = custom.get("lines") if isinstance(custom, dict) else custom
    if not isinstance(raw_lines, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_lines[:3]:
        if not isinstance(item, dict):
            continue
        def _hex(val: Any, fallback: str) -> str:
            s = str(val or "").strip()
            return s.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", s) else fallback

        size = int(item.get("size") or 76)
        ow = int(item.get("outline_width") if item.get("outline_width") is not None else 4)
        out.append({
            "color": _hex(item.get("color"), "#FFFFFF"),
            "background": _hex(item.get("background"), "#C81D25"),
            "outline": _hex(item.get("outline"), "#141414"),
            "size": max(32, min(96, size)),
            "outline_width": max(0, min(8, ow)),
        })
    return out


def clean_cover_lines(value: list[str] | None, limit: int = 3) -> list[str]:
    if not value:
        return []
    result: list[str] = []
    for line in value[:limit]:
        if not isinstance(line, str):
            continue
        clean = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", line).split())
        if len(clean) > 44:
            clean = clean[:43]
            while clean and unicodedata.category(clean[-1]).startswith("M"):
                clean = clean[:-1]
            clean += "…"
        if clean:
            result.append(clean)
    return result
