"""Product FX: sparkle, shine and flame overlays drawn on a region of the picture (e.g. the food on screen).

An event is ``{"kind": "sparkle" | "shine" | "flame", "box": [x1, y1, x2, y2], "start" | "at", "dur", ...}`` with
the box normalised in the main output frame. ``at`` names a spoken phrase and is resolved with the subtitle cues
(authored text + Whisper timing), so the effect still lands on the word when the voice take changes. Rows are inserted below every other overlay.
"""
from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Callable, Iterable

from .ass_common import _ass_color, _ass_time
from .shapes import _soft_box

PRODUCT_FX_KINDS: tuple[str, ...] = ("sparkle", "shine", "flame")
_FX_DEFAULTS: dict[str, dict[str, float]] = {
    "sparkle": {"dur": 1.2, "count": 6},
    "shine": {"dur": 1.1, "count": 1},
    "flame": {"dur": 1.2, "count": 7},
}
_MIN_BOX = 0.02


def _compact(text: Any) -> str:
    return "".join(str(text or "").split())


def _alpha(percent: float) -> str:
    """ASS alpha tag value from a transparency percentage (0 = opaque, 100 = invisible)."""
    return f"&H{round(max(0.0, min(100.0, float(percent))) * 2.55):02X}&"


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _norm_box(raw: Any) -> tuple[float, float, float, float] | None:
    if not (isinstance(raw, (list, tuple)) and len(raw) == 4 and all(isinstance(v, (int, float)) for v in raw)):
        return None
    x1, y1, x2, y2 = (_clamp01(float(v)) for v in raw)
    if x2 - x1 < _MIN_BOX or y2 - y1 < _MIN_BOX:
        return None
    return (x1, y1, x2, y2)


def _cue_parts(cue: Any) -> tuple[float, str] | None:
    """(start, text) of a subtitle cue dict or a Whisper anchor tuple (start, end, text)."""
    try:
        if isinstance(cue, dict):
            return float(cue["start"]), _compact(cue.get("text"))
        return float(cue[0]), _compact(cue[2])
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def anchor_time(cues: Iterable[Any], needle: str) -> float | None:
    """Start of the first run of cues whose text (spaces removed) contains `needle`.

    Cues carry the authored script text, so a phrase still resolves when Whisper heard a homophone
    ("แซ่บแบบ" transcribed as "แซ็ปเบิบ") — raw ASR anchors would not match.
    """
    want = _compact(needle)
    runs: list[tuple[str, float]] = []
    for cue in cues or []:
        parts = _cue_parts(cue)
        if parts and parts[1]:
            runs.append((parts[1], parts[0]))
    if not want:
        return None
    for index, (first, start) in enumerate(runs):
        joined = ""
        for text, _ in runs[index:index + 16]:
            joined += text
            hit = joined.find(want)
            if hit != -1 and hit < len(first):  # the phrase must begin inside the first cue of the run
                return start
            if len(joined) - len(text) >= len(want):
                break
    return None


def normalize_fx_events(raw: Any, *, duration: float, cues: Iterable[Any] = ()) -> list[dict[str, Any]]:
    """Validate FX events, resolve `at` phrases to times and drop whatever cannot be drawn."""
    cue_list = list(cues or [])
    total = max(0.1, float(duration))
    events: list[dict[str, Any]] = []
    for index, item in enumerate(raw or []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip().lower()
        box = _norm_box(item.get("box"))
        if kind not in PRODUCT_FX_KINDS or box is None:
            continue
        start = item.get("start")
        at = str(item.get("at") or "").strip()
        if start is None and at:
            start = anchor_time(cue_list, at)
        if not isinstance(start, (int, float)) or isinstance(start, bool):
            continue
        start = max(0.0, float(start) + float(item.get("offset") or 0.0))
        end = min(total, start + max(0.25, float(item.get("dur") or _FX_DEFAULTS[kind]["dur"])))
        if end - start < 0.2 - 1e-9:  # 23.2 - 23.0 must still count as 0.2 s
            continue
        defaults = _FX_DEFAULTS[kind]
        event: dict[str, Any] = {
            "kind": kind, "start": round(start, 3), "end": round(end, 3), "box": box,
            "box_end": _norm_box(item.get("box_end")) or box,
            "count": int(max(1, min(24, int(item.get("count") or defaults["count"])))),
            "size": max(0.3, min(3.0, float(item.get("size") or 1.0))),
            "seed": 1000 + index * 97 + int(item.get("seed") or 0),
        }
        if at:
            event["at"] = at
        if isinstance(item.get("seed_at"), (int, float)):
            event["seed_at"] = float(item["seed_at"])  # box is a source-frame seed: the engine follows the object
        events.append(event)
    events.sort(key=lambda e: (e["start"], PRODUCT_FX_KINDS.index(e["kind"])))
    return events


def fx_view_for_output(
    source: tuple[float, float], main: tuple[float, float], out: tuple[float, float], center: tuple[float, float],
) -> tuple[float, float, float, float]:
    """Normalised window, in main-frame axes, of the cover-fitted source that another output shows.

    FX boxes are authored on the main output. Another aspect shows a different crop of the same source, so a box
    has to be shifted and scaled to land on the same object (Ken Burns zoom is not modelled).
    """
    sw, sh = max(1.0, float(source[0])), max(1.0, float(source[1]))
    cx, cy = float(center[0]), float(center[1])

    def window(size: tuple[float, float]) -> tuple[float, float, float, float]:
        w, h = float(size[0]), float(size[1])
        scale = max(w / sw, h / sh)  # force_original_aspect_ratio=increase
        fw, fh = min(1.0, w / (sw * scale)), min(1.0, h / (sh * scale))
        x0 = min(max(0.0, cx - fw / 2), 1.0 - fw)
        y0 = min(max(0.0, cy - fh / 2), 1.0 - fh)
        return (x0, y0, fw, fh)

    mx, my, mw, mh = window(main)
    ox, oy, ow, oh = window(out)
    return ((ox - mx) / mw, (oy - my) / mh, (ox - mx + ow) / mw, (oy - my + oh) / mh)


_FX_STYLE = (
    "Style: SJ88FX,Arial,40,&H00FFFFFF&,&H000000FF&,&H00000000&,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1"
)


def _row(start: float, end: float, tags: str, body: str) -> str:
    # SJ88FX = BorderStyle 1: the subtitle style (BorderStyle 3) paints an opaque box behind every drawing
    return f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},SJ88FX,,0,0,0,,{{{tags}}}{body}"


def _star_body(size: float, waist: float = 0.17) -> str:
    s, k = round(size), round(size * waist)
    return (f"m 0 {-s} b {k} {-k} {k} {-k} {s} 0 b {k} {k} {k} {k} 0 {s} "
            f"b {-k} {k} {-k} {k} {-s} 0 b {-k} {-k} {-k} {-k} 0 {-s}")


def _ellipse_body(rx: float, ry: float) -> str:
    rx, ry, kx, ky = round(rx), round(ry), round(rx * 0.5523), round(ry * 0.5523)
    return (f"m {-rx} 0 b {-rx} {-ky} {-kx} {-ry} 0 {-ry} b {kx} {-ry} {rx} {-ky} {rx} 0 "
            f"b {rx} {ky} {kx} {ry} 0 {ry} b {-kx} {ry} {-rx} {ky} {-rx} 0")


def _flame_body(height: float) -> str:
    r = height * 0.36
    belly = height / 2 - r
    k = r * 0.5523
    n = lambda v: int(round(v))  # noqa: E731
    return (f"m 0 {n(-height / 2)} b {n(r * 0.9)} {n(-height * 0.05)} {n(r)} {n(belly - k)} {n(r)} {n(belly)} "
            f"b {n(r)} {n(belly + k)} {n(k)} {n(belly + r)} 0 {n(belly + r)} "
            f"b {n(-k)} {n(belly + r)} {n(-r)} {n(belly + k)} {n(-r)} {n(belly)} "
            f"b {n(-r)} {n(belly - k)} {n(-r * 0.9)} {n(-height * 0.05)} 0 {n(-height / 2)}")


def _box_at(event: dict[str, Any], frac: float) -> tuple[float, float, float, float]:
    """Box at `frac` of the event window: along a tracked `path` when there is one, else `box` -> `box_end`."""
    f = max(0.0, min(1.0, frac))
    path = event.get("path")
    if path:
        moment = float(event["start"]) + f * max(1e-6, float(event["end"]) - float(event["start"]))
        earlier = [key for key in path if key[0] <= moment] or [path[0]]
        later = [key for key in path if key[0] >= moment] or [path[-1]]
        (t0, a), (t1, b) = earlier[-1], later[0]
        g = 0.0 if t1 <= t0 else (moment - t0) / (t1 - t0)
        return (a[0] + (b[0] - a[0]) * g, a[1] + (b[1] - a[1]) * g, a[2] + (b[2] - a[2]) * g, a[3] + (b[3] - a[3]) * g)
    x1, y1, x2, y2 = event["box"]
    X1, Y1, X2, Y2 = event["box_end"]
    return (x1 + (X1 - x1) * f, y1 + (Y1 - y1) * f, x2 + (X2 - x2) * f, y2 + (Y2 - y2) * f)


def _sparkle_rows(event: dict[str, Any], to_px: Callable[[float, float], tuple[int, int]], width: int, _height: int) -> list[str]:
    """Four-point twinkles: the first one lands exactly on `start`, the rest follow inside the window."""
    rng = random.Random(event["seed"])
    span = event["end"] - event["start"]
    life = min(0.70, span)
    base = max(16.0, width * 0.046) * event["size"]
    grow, settle, end_ms = 150, 260, int(life * 1000)
    rows: list[str] = []
    for index in range(event["count"]):
        offset = 0.0 if index == 0 else rng.random() ** 0.85 * max(0.0, span - life)
        bx1, by1, bx2, by2 = _box_at(event, offset / span)
        u, v = rng.uniform(0.08, 0.92), rng.uniform(0.10, 0.90)
        cx, cy = to_px(bx1 + u * (bx2 - bx1), by1 + v * (by2 - by1))
        size = base * rng.uniform(0.6, 1.3)
        angle = rng.uniform(-40, 40)
        tags = (
            rf"\an5\pos({cx},{cy})\p1\bord{size * 0.34:.1f}\shad0\1c&HFFFFFF&\3c{_ass_color('#FFB400', 30)}"
            rf"\blur{size * 0.14:.1f}\fscx0\fscy0\frz{angle - 35:.0f}"
            rf"\t(0,{grow},\fscx118\fscy118)"
            rf"\t({grow},{settle},\fscx100\fscy100\frz{angle:.0f})"
            rf"\t({max(settle, end_ms - 180)},{end_ms},\fscx0\fscy0\frz{angle + 35:.0f})"
        )
        rows.append(_row(event["start"] + offset, event["start"] + offset + life, tags, _star_body(size)))
    return rows


def _shine_rows(event: dict[str, Any], to_px: Callable[[float, float], tuple[int, int]], width: int, _height: int) -> list[str]:
    """A soft sheen that breathes in, plus one diagonal light sweep clipped to the box (taken at mid-window)."""
    left, top = to_px(*_box_at(event, 0.5)[:2])
    right, bottom = to_px(*_box_at(event, 0.5)[2:])
    box_w, box_h = right - left, bottom - top
    cx, cy = (left + right) / 2, (top + bottom) / 2
    dur_ms = int((event["end"] - event["start"]) * 1000)
    half = dur_ms // 2
    fade = min(160, dur_ms // 4)
    start, end = event["start"], event["end"]

    sheen = (
        rf"\an5\pos({cx:.0f},{cy:.0f})\p1\bord0\shad0\1c{_ass_color('#FFF1D6')}\blur{max(14.0, width * 0.04):.0f}"
        rf"\1a{_alpha(92)}\fscx78\fscy78"
        rf"\t(0,{half},\1a{_alpha(66)}\fscx100\fscy100)\t({half},{dur_ms},\1a{_alpha(97)})"
    )

    tilt = math.radians(26.0)
    band_len = math.hypot(box_w, box_h) * 1.15
    band_th = max(30.0, box_h * 0.18 * event["size"])
    reach = box_w / 2 + band_len * math.cos(tilt) / 2 + band_th
    rise = reach * math.tan(tilt) * 0.75
    clip = " ".join(f"{round(px)} {round(py)}" for px, py in _soft_box(left, top, right, bottom, min(box_w, box_h) * 0.25))
    band = f"m {round(-band_len / 2)} {round(-band_th / 2)} l {round(band_len / 2)} {round(-band_th / 2)} " \
           f"{round(band_len / 2)} {round(band_th / 2)} {round(-band_len / 2)} {round(band_th / 2)}"
    sweep = (
        rf"\an5\move({cx - reach:.0f},{cy + rise:.0f},{cx + reach:.0f},{cy - rise:.0f},0,{dur_ms})\p1\bord0\shad0"
        rf"\1c&HFFFFFF&\1a{_alpha(34)}\blur{band_th * 0.45:.0f}\frz-26\fad({fade},{fade})\clip({clip})"
    )
    return [_row(start, end, sheen, _ellipse_body(box_w * 0.52, box_h * 0.52)), _row(start, end, sweep, band)]


def _flame_rows(event: dict[str, Any], to_px: Callable[[float, float], tuple[int, int]], _width: int, _height: int) -> list[str]:
    """Cartoon flames rising from the bottom edge of the box, two layers per flame, staggered."""
    rng = random.Random(event["seed"])
    start, end, count, size = event["start"], event["end"], event["count"], event["size"]
    span = end - start
    life, cycle = 0.66, 0.40
    end_ms = int(life * 1000)
    rows: list[str] = []
    for index in range(count):
        jitter, lift, sway, tall, phase = rng.uniform(-0.3, 0.3), rng.uniform(0.02, 0.16), rng.uniform(-10, 10), rng.uniform(0.7, 1.3), rng.random()
        moment = start + phase * cycle
        while moment < end - 0.12:
            bx1, by1, bx2, by2 = _box_at(event, (moment - start) / span)
            left, top = to_px(bx1, by1)
            right, bottom = to_px(bx2, by2)
            box_w, box_h = right - left, bottom - top
            fx = left + (index + 0.5) / count * box_w + jitter * box_w / count
            base_y = bottom - box_h * lift
            rise = box_h * 0.50
            height = box_h * 0.34 * size * tall
            outer = (
                rf"\an5\move({fx:.0f},{base_y:.0f},{fx + sway:.0f},{base_y - rise:.0f},0,{end_ms})\p1\bord0\shad0"
                rf"\1c{_ass_color('#FF5A1E')}\1a{_alpha(12)}\blur{max(3.0, box_h * 0.012):.0f}\fscx100\fscy100"
                rf"\t({int(end_ms * 0.45)},{end_ms},\1a{_alpha(94)})\t(0,{end_ms},\fscx48\fscy36)"
            )
            inner = (
                rf"\an5\move({fx:.0f},{base_y - box_h * 0.03:.0f},{fx + sway * 0.7:.0f},{base_y - rise * 0.8:.0f},0,{end_ms})\p1"
                rf"\bord0\shad0\1c{_ass_color('#FFE23C')}\1a{_alpha(0)}\blur{max(2.0, box_h * 0.006):.0f}\fscx62\fscy62"
                rf"\t({int(end_ms * 0.4)},{end_ms},\1a{_alpha(92)})\t(0,{end_ms},\fscx28\fscy22)"
            )
            rows.append(_row(moment, moment + life, outer, _flame_body(height)))
            rows.append(_row(moment, moment + life, inner, _flame_body(height)))
            moment += cycle
    return rows


def _insert_rows(ass_path: Path, rows: list[str]) -> None:
    """Put rows before the first Dialogue so libass draws them underneath the subtitles and callouts."""
    lines = ass_path.read_text(encoding="utf-8").splitlines() if ass_path.is_file() else []
    if not any(line.startswith("Style: SJ88FX,") for line in lines):
        styles = next((i for i, line in enumerate(lines) if line.startswith("Format: Name,")), len(lines) - 1)
        lines.insert(styles + 1, _FX_STYLE)
    at = next((i for i, line in enumerate(lines) if line.startswith("Dialogue:")), len(lines))
    lines[at:at] = rows
    ass_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def append_product_fx_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    events: list[dict[str, Any]],
    view: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0),
) -> list[dict[str, Any]]:
    """Draw normalised FX `events` on this output; `view` is the main-frame window it shows (see `fx_view_for_output`)."""
    vx0, vy0, vx1, vy1 = (float(v) for v in view)
    scale_x, scale_y = width / max(1e-6, vx1 - vx0), height / max(1e-6, vy1 - vy0)

    def to_px(u: float, v: float) -> tuple[int, int]:
        return round((u - vx0) * scale_x), round((v - vy0) * scale_y)

    builders = {"sparkle": _sparkle_rows, "shine": _shine_rows, "flame": _flame_rows}
    rows: list[str] = []
    applied: list[dict[str, Any]] = []
    for event in events:
        x1, y1, x2, y2 = event["box"]
        if x2 <= vx0 or x1 >= vx1 or y2 <= vy0 or y1 >= vy1:
            continue  # this output does not show the region
        rows.extend(builders[event["kind"]](event, to_px, width, height))
        applied.append({key: val for key, val in event.items() if key != "seed"})
    if rows:
        _insert_rows(ass_path, sorted(rows, key=lambda row: row.split(",", 3)[1]))
    return applied
