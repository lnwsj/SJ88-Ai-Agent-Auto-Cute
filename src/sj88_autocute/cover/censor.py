"""Censor stickers: hide something that moves through the shot (a QR code on a pouch, a phone number, a face).

The agent names one or more *seeds* — a source time and the box of the thing to hide (read off a gridded frame).
`track_seeds()` (cover/tracker.py) follows each seed through the source, `map_to_output()` pushes that track
through the cut (shot table recorded by `media.render_cut`) and `append_censor_ass()` writes the sticker rows on
top of every other overlay.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .ass_common import _ass_color, _ass_time
from .product_fx import _insert_rows
from .tracker import map_to_output, track_seeds

COVER_PAD = 1.42           # sticker size = tracked box x this + a margin: coverage beats neatness
LAYER = 8                  # above subtitles, callouts, watermark, progress bar and basket CTA


def censor_runs(tracks: list[list[dict[str, Any]]], shots: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Output-time runs of every track, flattened: one run per shot that shows the source (what `append_censor_ass` takes)."""
    return [run for track in tracks for run in map_to_output(track, shots) if run]


def _rounded(half: int, radius: int) -> str:
    k = round(radius * 0.5523)
    return (f"m {-(half - radius)} {-half} l {half - radius} {-half} b {half - radius + k} {-half} {half} {-(half - radius - k)} {half} {-(half - radius)} "
            f"l {half} {half - radius} b {half} {half - radius + k} {half - radius + k} {half} {half - radius} {half} "
            f"l {-(half - radius)} {half} b {-(half - radius - k)} {half} {-half} {half - radius + k} {-half} {half - radius} "
            f"l {-half} {-(half - radius)} b {-half} {-(half - radius - k)} {-(half - radius - k)} {-half} {-(half - radius)} {-half}")


def _circle(x: int, y: int, r: int) -> str:
    k = round(r * 0.5523)
    return (f"m {x - r} {y} b {x - r} {y - k} {x - k} {y - r} {x} {y - r} b {x + k} {y - r} {x + r} {y - k} {x + r} {y} "
            f"b {x + r} {y + k} {x + k} {y + r} {x} {y + r} b {x - k} {y + r} {x - r} {y + k} {x - r} {y}")


def sticker_layers() -> list[tuple[str, str, bool]]:
    """(fill colour, drawing, face) from back to front: die-cut white border, yellow face, then the smiley
    (eyes, smile, cheeks). Everything lives in a 200x200 unit box centred on the origin; `face` layers keep
    their proportions (square scale) while the two rounded rectangles follow the tracked box."""
    dark = _ass_color("#3A2418")
    return [
        ("&HFFFFFF&", _rounded(100, 36), False),
        (_ass_color("#FFD23C"), _rounded(85, 29), False),
        (dark, _circle(-27, -18, 10), True),
        (dark, _circle(27, -18, 10), True),
        (dark, "m -40 12 b -22 58 22 58 40 12 b 22 40 -22 40 -40 12", True),
        (_ass_color("#FF8A9B", 35), _circle(-54, 10, 14), True),
        (_ass_color("#FF8A9B", 35), _circle(54, 10, 14), True),
    ]


def _visible(sample: dict[str, Any]) -> bool:
    return -0.6 < sample["cx"] < 1.6 and -0.6 < sample["cy"] < 1.6


def _kept(value: float, inside: float) -> float:
    """A centre pulled back to at least `inside` (normalised) from both frame edges."""
    return min(max(value, inside), 1.0 - inside)


def append_censor_ass(ass_path: Path, *, width: int, height: int, runs: list[list[dict[str, Any]]],
                      animate_edges: bool = True) -> dict[str, Any]:
    """Write the sticker rows for output-time `runs` (see `censor_runs`). Returns a small receipt.

    Every layer is anchored with `\\an7`: libass puts the *origin* of a `\\p1` drawing on a top-left anchor, while
    the other alignments shift the drawing by its own bounding box (a `\\an5` rect landed half a sticker up-left,
    the eyes somewhere else), so the layers would not stay registered.
    """
    layers = sticker_layers()
    margin = round(width * 0.022)
    rows: list[str] = []
    covered = 0.0
    for run in runs:
        points = [s for s in run if _visible(s)]
        if len(points) < 2:
            continue
        covered += points[-1]["t"] - points[0]["t"]
        for k, (a, b) in enumerate(zip(points, points[1:])):
            start_ms = int(round((b["t"] - a["t"]) * 1000))
            if start_ms <= 0:
                continue
            w1, h1 = round(a["w"] * width * COVER_PAD) + margin, round(a["h"] * height * COVER_PAD) + margin
            w2, h2 = round(b["w"] * width * COVER_PAD) + margin, round(b["h"] * height * COVER_PAD) + margin
            # the sticker never leaves the frame: its centre stays at least 80 % of its half-size inside every edge,
            # so a target sitting on the frame edge (the pouch swings there) stays covered
            x1, y1 = round(_kept(a["cx"], 0.4 * w1 / width) * width), round(_kept(a["cy"], 0.4 * h1 / height) * height)
            x2, y2 = round(_kept(b["cx"], 0.4 * w2 / width) * width), round(_kept(b["cy"], 0.4 * h2 / height) * height)
            if animate_edges and k == 0:
                w1, h1 = round(w1 * 0.25), round(h1 * 0.25)  # pop in
            tilt_a, tilt_b = (-5 if k % 2 else 5), (5 if k % 2 else -5)
            fade = ""
            if animate_edges:
                fade = (r"\fad(70,0)" if k == 0 else "") + (r"\fad(0,70)" if k == len(points) - 2 else "")
            move = rf"\an7\move({x1},{y1},{x2},{y2},0,{start_ms})"
            for colour, body, face in layers:
                sx1, sy1 = (min(w1, h1),) * 2 if face else (w1, h1)      # 200 units -> this many pixels
                sx2, sy2 = (min(w2, h2),) * 2 if face else (w2, h2)
                motion = (rf"{move}\fscx{sx1 / 2:.1f}\fscy{sy1 / 2:.1f}\frz{tilt_a}"
                          rf"\t(0,{start_ms},\fscx{sx2 / 2:.1f}\fscy{sy2 / 2:.1f}\frz{tilt_b}){fade}")
                rows.append(f"Dialogue: {LAYER},{_ass_time(a['t'])},{_ass_time(b['t'])},SJ88FX,,0,0,0,,"
                            rf"{{{motion}\p1\bord0\shad0\1c{colour}}}{body}")
    if rows:
        _insert_rows(ass_path, rows)
    return {"applied": bool(rows), "runs": len(runs), "rows": len(rows), "covered_seconds": round(covered, 2)}


LOUPE_CENTER_FRAC = (0.41, 0.41)
LOUPE_DIAM_FRAC = 0.68


def build_loupe_png(
    source_mp4: Path,
    *,
    sample_at: float = 4.0,
    crop_box: tuple[float, float, float, float] = (0.18, 0.30, 0.82, 0.72),
    out_png: Path,
    size: int = 512,
) -> Path:
    """Render a transparent magnifying-glass PNG ('แว่นขยาย') filled with a zoomed food crop from `source_mp4`."""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    cap = cv2.VideoCapture(str(source_mp4))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        idx = max(0, min(max(0, total - 1), int(round(sample_at * fps))))
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame_bgr = cap.read()
        if not ok or frame_bgr is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame_bgr = cap.read()
        if not ok or frame_bgr is None:
            raise RuntimeError(f"ไม่สามารถอ่านเฟรมสำหรับแว่นขยายจาก {source_mp4}")
    finally:
        cap.release()

    fh, fw = frame_bgr.shape[:2]
    x1 = max(0, min(fw - 2, int(round(crop_box[0] * fw))))
    y1 = max(0, min(fh - 2, int(round(crop_box[1] * fh))))
    x2 = max(x1 + 2, min(fw, int(round(crop_box[2] * fw))))
    y2 = max(y1 + 2, min(fh, int(round(crop_box[3] * fh))))
    crop_rgb = cv2.cvtColor(frame_bgr[y1:y2, x1:x2], cv2.COLOR_BGR2RGB)
    # Center-square the crop so the circular lens has zero aspect distortion
    ch, cw = crop_rgb.shape[:2]
    side = min(ch, cw)
    sy, sx = (ch - side) // 2, (cw - side) // 2
    square_img = Image.fromarray(crop_rgb[sy:sy + side, sx:sx + side])

    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cx, cy = int(round(size * LOUPE_CENTER_FRAC[0])), int(round(size * LOUPE_CENTER_FRAC[1]))
    radius = int(round(size * LOUPE_DIAM_FRAC * 0.5))
    ring_w = max(8, int(round(size * 0.036)))

    # 1. Soft drop shadow behind lens + handle
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    off = max(4, int(round(size * 0.016)))
    handle_start = (cx + int(round(radius * 0.68)), cy + int(round(radius * 0.68)))
    handle_end = (int(round(size * 0.90)), int(round(size * 0.90)))
    handle_w = max(14, int(round(size * 0.072)))
    sd.line([ (handle_start[0] + off, handle_start[1] + off), (handle_end[0] + off, handle_end[1] + off) ],
            fill=(0, 0, 0, 120), width=handle_w)
    sd.ellipse([handle_end[0] + off - handle_w // 2, handle_end[1] + off - handle_w // 2,
                handle_end[0] + off + handle_w // 2, handle_end[1] + off + handle_w // 2], fill=(0, 0, 0, 120))
    sd.ellipse([cx - radius - ring_w + off, cy - radius - ring_w + off,
                cx + radius + ring_w + off, cy + radius + ring_w + off], fill=(0, 0, 0, 130))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(6, size // 48)))
    canvas.alpha_composite(shadow)

    # 2. Ergonomic walnut-brown & gold-collar handle pointing down-right
    handle_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    hd = ImageDraw.Draw(handle_layer)
    collar_end = (cx + int(round(radius * 0.92)), cy + int(round(radius * 0.92)))
    hd.line([handle_start, collar_end], fill=(235, 190, 82, 255), width=max(10, int(round(handle_w * 0.72))))
    hd.line([collar_end, handle_end], fill=(78, 46, 28, 255), width=handle_w)
    hd.ellipse([handle_end[0] - handle_w // 2, handle_end[1] - handle_w // 2,
                handle_end[0] + handle_w // 2, handle_end[1] + handle_w // 2], fill=(78, 46, 28, 255))
    # Subtle highlight stripe along top edge of handle
    hl_off = max(2, handle_w // 5)
    hd.line([(collar_end[0] + hl_off, collar_end[1] - hl_off), (handle_end[0] - hl_off, handle_end[1] - hl_off * 2)],
            fill=(145, 96, 62, 160), width=max(3, handle_w // 5))
    canvas.alpha_composite(handle_layer)

    # 3. Outer white + metallic gold bezel ring
    bezel = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bezel)
    outer_r = radius + ring_w
    bd.ellipse([cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r], fill=(255, 252, 242, 255))
    mid_r = radius + int(round(ring_w * 0.68))
    bd.ellipse([cx - mid_r, cy - mid_r, cx + mid_r, cy + mid_r], fill=(238, 186, 68, 255))
    inner_r = radius + max(2, int(round(ring_w * 0.18)))
    bd.ellipse([cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r], fill=(255, 255, 255, 255))
    canvas.alpha_composite(bezel)

    # 4. Circular zoomed-in food photo inside the lens
    diam = radius * 2
    food_resized = square_img.resize((diam, diam), Image.Resampling.LANCZOS).convert("RGBA")
    mask = Image.new("L", (diam, diam), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, diam - 1, diam - 1], fill=255)
    canvas.paste(food_resized, (cx - radius, cy - radius), mask)

    # 5. Subtle curved glass reflection sheen in upper-left quadrant
    glint = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glint)
    arc_box = [cx - int(round(radius * 0.84)), cy - int(round(radius * 0.84)),
               cx + int(round(radius * 0.84)), cy + int(round(radius * 0.84))]
    gd.arc(arc_box, start=198, end=258, fill=(255, 255, 255, 175), width=max(5, int(round(size * 0.020))))
    glint = glint.filter(ImageFilter.GaussianBlur(radius=1.5))
    canvas.alpha_composite(glint)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out_png), format="PNG")
    return out_png


def _sample_at_t(points: list[dict[str, Any]], t: float) -> dict[str, Any] | None:
    """Linearly interpolate `(cx, cy, w, h)` for timestamp `t` along one censor run."""
    if not points or t < points[0]["t"] - 0.04 or t > points[-1]["t"] + 0.04:
        return None
    if t <= points[0]["t"]:
        return {**points[0], "_fade": min(1.0, max(0.25, (t - points[0]["t"] + 0.04) / 0.04))}
    if t >= points[-1]["t"]:
        return {**points[-1], "_fade": min(1.0, max(0.25, (points[-1]["t"] + 0.04 - t) / 0.04))}
    lo, hi = 0, len(points) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if points[mid]["t"] <= t:
            lo = mid
        else:
            hi = mid
    a, b = points[lo], points[hi]
    span = max(1e-6, b["t"] - a["t"])
    u = max(0.0, min(1.0, (t - a["t"]) / span))
    # Smooth pop-in over first 0.14s of a run
    pop = min(1.0, 0.35 + 0.65 * max(0.0, (t - points[0]["t"]) / 0.14))
    return {
        "cx": a["cx"] + (b["cx"] - a["cx"]) * u,
        "cy": a["cy"] + (b["cy"] - a["cy"]) * u,
        "w": (a["w"] + (b["w"] - a["w"]) * u) * pop,
        "h": (a["h"] + (b["h"] - a["h"]) * u) * pop,
        "_fade": 1.0,
    }


def overlay_censor_loupe(
    src_mp4: Path,
    out_mp4: Path,
    *,
    loupe_png: Path,
    width: int,
    height: int,
    runs: list[list[dict[str, Any]]],
) -> dict[str, Any]:
    """Alpha-composite the tracked magnifying-glass PNG onto `src_mp4` along every run in `runs`."""
    import subprocess
    import cv2
    import numpy as np

    valid_runs = [ [s for s in run if _visible(s)] for run in runs ]
    valid_runs = [ pts for pts in valid_runs if len(pts) >= 2 ]
    if not valid_runs:
        return {"applied": False, "style": "loupe", "runs": 0, "covered_seconds": 0.0}

    loupe_bgra = cv2.imread(str(loupe_png), cv2.IMREAD_UNCHANGED)
    if loupe_bgra is None or loupe_bgra.shape[2] != 4:
        raise RuntimeError(f"ไม่สามารถโหลดไฟล์แว่นขยาย RGBA: {loupe_png}")

    cap = cv2.VideoCapture(str(src_mp4))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or width
    fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or height

    tmp_out = out_mp4.with_suffix(".loupe_tmp.mp4")
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{fw}x{fh}", "-r", f"{fps:.6f}", "-i", "pipe:0",
        "-i", str(src_mp4),
        "-map", "0:v:0", "-map", "1:a?",
        "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart",
        str(tmp_out),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    margin = round(fw * 0.025)
    frame_idx = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            t = frame_idx / fps
            for pts in valid_runs:
                s = _sample_at_t(pts, t)
                if s is None:
                    continue
                box_w = round(s["w"] * fw * COVER_PAD) + margin
                box_h = round(s["h"] * fh * COVER_PAD) + margin
                # Circular lens diameter must cover the diagonal/larger side of the tracked QR box
                lens_diam = max(72, int(round(max(box_w, box_h) * 1.18)))
                png_side = max(96, min(int(min(fw, fh) * 0.62), int(round(lens_diam / LOUPE_DIAM_FRAC))))
                cx_px = round(_kept(s["cx"], 0.40 * lens_diam / fw) * fw)
                cy_px = round(_kept(s["cy"], 0.40 * lens_diam / fh) * fh)
                x0 = cx_px - int(round(png_side * LOUPE_CENTER_FRAC[0]))
                y0 = cy_px - int(round(png_side * LOUPE_CENTER_FRAC[1]))
                resized = cv2.resize(loupe_bgra, (png_side, png_side), interpolation=cv2.INTER_AREA)
                # Clip to frame bounds
                fx1, fy1 = max(0, x0), max(0, y0)
                fx2, fy2 = min(fw, x0 + png_side), min(fh, y0 + png_side)
                if fx2 <= fx1 or fy2 <= fy1:
                    continue
                ox1, oy1 = fx1 - x0, fy1 - y0
                ox2, oy2 = ox1 + (fx2 - fx1), oy1 + (fy2 - fy1)
                patch = resized[oy1:oy2, ox1:ox2]
                alpha = (patch[:, :, 3:4].astype(np.float32) / 255.0) * float(s.get("_fade", 1.0))
                roi = frame[fy1:fy2, fx1:fx2].astype(np.float32)
                blended = patch[:, :, :3].astype(np.float32) * alpha + roi * (1.0 - alpha)
                frame[fy1:fy2, fx1:fx2] = blended.astype(np.uint8)
                break  # one magnifying glass at a time per target
            assert proc.stdin is not None
            proc.stdin.write(frame.tobytes())
            frame_idx += 1
    finally:
        cap.release()
        if proc.stdin:
            proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            if tmp_out.exists():
                tmp_out.unlink(missing_ok=True)
            raise RuntimeError(f"FFmpeg overlay_censor_loupe ล้มเหลว (exit={ret})")

    tmp_out.replace(out_mp4)
    covered = sum(pts[-1]["t"] - pts[0]["t"] for pts in valid_runs)
    return {"applied": True, "style": "loupe", "runs": len(valid_runs), "covered_seconds": round(covered, 2)}


__all__ = [
    "COVER_PAD", "LAYER", "LOUPE_CENTER_FRAC", "LOUPE_DIAM_FRAC",
    "append_censor_ass", "build_loupe_png", "censor_runs", "map_to_output",
    "overlay_censor_loupe", "sticker_layers", "track_seeds",
]
