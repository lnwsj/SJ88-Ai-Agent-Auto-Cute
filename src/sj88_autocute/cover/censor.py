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


__all__ = ["COVER_PAD", "LAYER", "append_censor_ass", "censor_runs", "map_to_output", "sticker_layers", "track_seeds"]
