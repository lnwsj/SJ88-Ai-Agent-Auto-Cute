"""Brand watermark, visual callout pills, retention progress bar and floating basket CTA."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .ass_common import _ass_color, _ass_time, _text_width_em
from .shapes import _soft_box


def append_watermark_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    text: str,
    font: str = "Bai Jamjuree",
    platform: str = "clean",
) -> None:
    """Append a subtle brand watermark inside the platform-safe corner (avoiding TikTok/Reels HUD)."""
    from ..platform_safe import get_platform_profile

    clean = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(text or "")).split()).strip()[:36]
    if not clean:
        return
    prof = get_platform_profile(platform)
    wx, wy, align = prof["watermark_pos"]
    fs = max(22, round(min(width, height) * 0.026))
    x = round(width * wx)
    y = round(height * wy)
    cutoff = _ass_time(duration)
    row = (
        f"Dialogue: 4,0:00:00.00,{cutoff},Default,,0,0,0,,"
        rf"{{\an{align}\pos({x},{y})\fn{font}\fs{fs}\b1\bord1.5\shad0\1c&HFFFFFF&\1a&H55&\3c&H000000&\3a&H66&}}{clean}"
    )
    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + row + "\n")


def append_visual_callouts_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    callouts: list[dict[str, Any]],
    font: str = "Bai Jamjuree",
    top_percent: float = 6.8,
    accent_bg: str = "#C81D25",
    accent_fg: str = "#FFFFFF",
    animate: bool = True,
    text_anim: str = "slide_alt",
    anim_speed: str = "normal",
) -> list[dict[str, Any]]:
    """Append crisp top-safe-zone visual callout pills ('เติมตัวหนังสือตามภาพ') with synchronized enter/exit motion."""
    from ..text_anim import build_animated_dialogues, normalize_text_anim

    if not callouts:
        return []

    eff_anim = "none" if not animate else normalize_text_anim(text_anim, fallback="slide_alt")
    rows: list[str] = []
    applied: list[dict[str, Any]] = []
    center_x = width // 2
    center_y = round(height * top_percent / 100.0)
    base_fs = max(40, round(min(width, height) * 0.052))

    for idx, item in enumerate(callouts):
        text = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(item.get("text") or "")).split()).strip()
        if not text:
            continue
        start = float(item.get("start", 0))
        end = float(item.get("end", 0))
        if end <= start + 0.3:
            continue

        em = _text_width_em(text)
        fs = min(base_fs, max(28, round((width * 0.80) / em)))
        pill_w = min(round(width * 0.90), max(round(width * 0.48), round(em * fs + fs * 1.8)))
        pill_h = round(fs * 1.68)
        radius = min(pill_h // 2, round(fs * 0.55))
        left = center_x - pill_w // 2
        top = center_y - pill_h // 2
        pts = _soft_box(0, 0, pill_w, pill_h, radius)
        coords = [f"{round(px)} {round(py)}" for px, py in pts]
        shape_body = f"m {coords[0]} l {' '.join(coords[1:])}"

        # Shadow + crisp white-rimmed accent pill + optional ROI downward pointer + bold Thai text in exact lockstep!
        rows.extend(build_animated_dialogues(
            layer=1, start=start, end=end, x=left, y=top + 7, align=7,
            width=width, height=height, base_tags=r"\bord0\shad0\1c&H000000&\1a&H7A&\p1",
            enter_text=shape_body, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=True,
        ))
        rows.extend(build_animated_dialogues(
            layer=2, start=start, end=end, x=left, y=top, align=7,
            width=width, height=height,
            base_tags=rf"\bord3\shad0\1c{_ass_color(accent_bg)}\3c&HFFFFFF&\1a&H08&\p1",
            enter_text=shape_body, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=True,
        ))
        # Subtle centered downward pointer arrow beneath the pill connecting eyes to product below
        ptr_w = max(24, round(fs * 0.48))
        ptr_h = max(14, round(fs * 0.28))
        ptr_body = f"m 0 0 l {ptr_w} 0 {ptr_w // 2} {ptr_h}"
        rows.extend(build_animated_dialogues(
            layer=2, start=start, end=end, x=center_x - ptr_w // 2, y=top + pill_h - 2, align=7,
            width=width, height=height,
            base_tags=rf"\bord2\shad0\1c{_ass_color(accent_bg)}\3c&HFFFFFF&\p1",
            enter_text=ptr_body, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=True,
        ))
        rows.extend(build_animated_dialogues(
            layer=3, start=start, end=end, x=center_x, y=center_y, align=5,
            width=width, height=height,
            base_tags=rf"\fn{font}\fs{fs}\b1\bord2.5\shad0\1c{_ass_color(accent_fg)}\3c&H141414&",
            enter_text=text, preset=eff_anim, role="callout", item_index=idx,
            speed=anim_speed, is_shape=False,
        ))
        applied.append({"start": round(start, 2), "end": round(end, 2), "text": text})

    if rows:
        with ass_path.open("a", encoding="utf-8") as stream:
            stream.write("\n" + "\n".join(rows) + "\n")
    return applied


def append_progress_bar_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    color: str = "#FFE84D",
    track_color: str = "#000000",
    bar_height: int = 10,
) -> dict[str, Any]:
    """Append a sleek retention progress bar smoothly filling 0% -> 100% along the very top edge."""
    dur = max(0.5, float(duration))
    h = max(6, min(16, int(bar_height)))
    t0, t1 = _ass_time(0.0), _ass_time(dur)
    dur_ms = max(100, int(round(dur * 1000)))
    rect_path = f"m 0 0 l {width} 0 {width} {h} 0 {h}"
    rows = [
        f"Dialogue: 4,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\pos(0,0)\bord0\shad0\1c{_ass_color(track_color)}\1a&H99&\p1}}{rect_path}",
        f"Dialogue: 5,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\pos(0,0)\bord0\shad0\1c{_ass_color(color)}\clip(0,0,0,{h})\t(0,{dur_ms},\clip(0,0,{width},{h}))\p1}}{rect_path}",
    ]
    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + "\n".join(rows) + "\n")
    return {"applied": True, "height_px": h, "color": color}


def append_basket_cta_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    text: str = "กดตะกร้าเหลือง!",
    font: str = "Bai Jamjuree",
    platform: str = "tiktok",
    window_sec: float = 3.2,
) -> dict[str, Any]:
    """Append an eye-catching animated lower-left floating yellow-basket CTA badge + bouncing downward arrow
    during the final ~3.2s WHILE the product video is still moving!"""
    clean = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(text or "")).split()).strip()[:28]
    dur = float(duration)
    if not clean or dur < 3.6:
        return {"applied": False}

    st = max(1.5, dur - max(1.8, min(5.0, float(window_sec))))
    en = max(st + 1.0, dur - 0.08)
    t0, t1 = _ass_time(st), _ass_time(en)

    fs = max(32, min(46, round(min(width, height) * 0.038)))
    em = _text_width_em(clean)
    pill_w = min(round(width * 0.58), max(round(width * 0.36), round(em * fs + fs * 1.4)))
    pill_h = round(fs * 1.65)
    rad = min(pill_h // 2, 26)
    left = round(width * 0.055)
    # Position neatly right above TikTok Shop's real lower-left yellow basket icon (never colliding with 74% subs!)
    top = round(height * (0.815 if platform != "clean" else 0.865))
    cx = left + pill_w // 2
    cy = top + pill_h // 2

    pts = _soft_box(0, 0, pill_w, pill_h, rad)
    coords = [f"{round(px)} {round(py)}" for px, py in pts]
    pill_body = f"m {coords[0]} l {' '.join(coords[1:])}"

    # Bouncing downward arrow pointing straight at the basket corner
    aw, ah = 36, 28
    arrow_x = left + round(pill_w * 0.24)
    arrow_y = top + pill_h + 6
    arrow_body = f"m 12 0 l 24 0 24 14 36 14 18 28 0 14 12 14"

    slide_x = -pill_w - 40
    rows = [
        # Drop shadow
        f"Dialogue: 4,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\move({slide_x},{top + 6},{left},{top + 6},0,240)\bord0\shad0\1c&H000000&\1a&H77&\fad(60,120)\p1}}{pill_body}",
        # Golden yellow pill with crisp red border
        f"Dialogue: 5,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an7\move({slide_x},{top},{left},{top},0,240)\bord3.5\shad0\1c{_ass_color('#FFE84D')}\3c{_ass_color('#D30916')}\fad(60,120)\p1}}{pill_body}",
        # Bold dark Thai CTA label with gentle attention pulse
        f"Dialogue: 6,{t0},{t1},Default,,0,0,0,,"
        rf"{{\an5\move({slide_x + pill_w // 2},{cy},{cx},{cy},0,240)\fn{font}\fs{fs}\b1\bord0\shad0\1c&H141414&\fad(60,120)"
        rf"\t(400,650,\fscx106\fscy106)\t(650,900,\fscx100\fscy100)\t(1200,1450,\fscx106\fscy106)\t(1450,1700,\fscx100\fscy100)}}{clean}",
    ]
    # Emit rhythmic vertical bouncing arrow cycles so viewers' eyes drop right to the yellow basket
    cur_t = st + 0.22
    step = 0.48
    while cur_t < en - 0.15:
        seg_e = min(en, cur_t + step)
        mid_t = cur_t + (seg_e - cur_t) * 0.5
        rows.append(
            f"Dialogue: 6,{_ass_time(cur_t)},{_ass_time(mid_t)},Default,,0,0,0,,"
            rf"{{\an7\move({arrow_x},{arrow_y},{arrow_x},{arrow_y + 16},0,{int((mid_t - cur_t) * 1000)})\bord2.5\shad0\1c{_ass_color('#FFE84D')}\3c{_ass_color('#D30916')}\p1}}{arrow_body}"
        )
        rows.append(
            f"Dialogue: 6,{_ass_time(mid_t)},{_ass_time(seg_e)},Default,,0,0,0,,"
            rf"{{\an7\move({arrow_x},{arrow_y + 16},{arrow_x},{arrow_y},0,{int((seg_e - mid_t) * 1000)})\bord2.5\shad0\1c{_ass_color('#FFE84D')}\3c{_ass_color('#D30916')}\p1}}{arrow_body}"
        )
        cur_t = seg_e

    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + "\n".join(rows) + "\n")
    return {"applied": True, "text": clean, "start": round(st, 2), "end": round(en, 2)}
