"""Ken Burns / punch-zoom trajectories shared by the render (`zoompan` expressions) and the censor stickers (numbers)."""
from __future__ import annotations

from typing import Any

LEGACY_ZOOM_MAX = 1.26
RENDER_SHOTS: dict[str, list[dict[str, Any]]] = {}


def ken_burns(shot: int, zoom: float, *, zoom_max: float = LEGACY_ZOOM_MAX, drift: bool = True, punch: bool = False,
              fps: int = 30, n_frames: int = 2) -> dict[str, Any]:
    """Zoom trajectory of one shot: `lo` -> `hi` (odd shots travel back) plus the punch-in after a cut.

    The legacy presets were tuned for a 1.26 cap; a higher `zoom_max` (a 4K source rendered at 1080p) scales the
    same shapes up, so the `zoom` values the planners emit keep their meaning.
    """
    span = max(0.0, zoom_max - 1.0)
    scale = span / 0.26
    lo = min(zoom_max, max(1.0, 1.0 + (zoom - 1.0) * scale))
    travel = min(span * 0.55, 0.055 * scale)
    hi = lo if not drift else min(zoom_max, lo + travel)
    return {"lo": lo, "hi": hi, "out": bool(drift and shot % 2 == 1 and (lo > 1.04 or zoom_max >= 1.5)),
            "punch": min(0.28, 0.12 * scale) if punch else 0.0,
            "punch_frames": max(4, round(fps * 0.20)), "cap": zoom_max * 1.05}


def zoom_at(kb: dict[str, Any], on: int, n_frames: int) -> float:
    """Zoom factor of output frame `on` (1-based) of a shot described by `ken_burns()`."""
    t = min(1.0, on / max(1, n_frames))
    z = kb["hi"] - (kb["hi"] - kb["lo"]) * t if kb["out"] else kb["lo"] + (kb["hi"] - kb["lo"]) * t
    return min(kb["cap"], z + kb["punch"] * max(0.0, 1.0 - on / kb["punch_frames"]) ** 2)


def ken_burns_expr(kb: dict[str, Any], n_frames: int) -> str:
    """The same trajectory as a zoompan `z` expression."""
    lo, hi = kb["lo"], kb["hi"]
    drift = (f"({hi:.3f}-{(hi - lo):.4f}*min(1,on/{n_frames}))" if kb["out"]
             else f"({lo:.3f}+{(hi - lo):.4f}*min(1,on/{n_frames}))")
    if kb["punch"]:
        return f"min({kb['cap']:.3f},{drift}+{kb['punch']:.3f}*pow(max(0,1-on/{kb['punch_frames']}),2))"
    return drift


def segment_offsets(eff_durs: list[float], td: float) -> list[float]:
    """Output time at which every shot starts (xfade overlaps pull later shots `td` seconds forward)."""
    starts = [0.0]
    acc = eff_durs[0]
    for j in range(1, len(eff_durs)):
        offset = max(0.05, round(acc - td, 3))
        starts.append(offset)
        acc = offset + eff_durs[j]
    return starts


__all__ = ["LEGACY_ZOOM_MAX", "RENDER_SHOTS", "ken_burns", "ken_burns_expr", "segment_offsets", "zoom_at"]
