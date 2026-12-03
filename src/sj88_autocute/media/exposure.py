"""Auto exposure: keep a clip well lit without guessing — measured luma, FFmpeg's own `eq` mapping, no blown highlights.

`auto_exposure_filter()` measures the key frames of the source, measures again how the colour look shifts those very
frames (a flat mid-grey frame is only the fallback: a look that lifts grey may leave bright saturated footage alone),
and returns the filter to put in front of the look (or None when the clip is already fine).
Everything is judged on the *final* picture (source x look) against one target curve (`final_target`):
  * a dark clip is lifted by up to NIGHT_GAIN (never past BRIGHTEN_TO: dusk and night scenes only look washed
    out at daylight level), a well-exposed clip keeps its own level through the look (a vignette look may not hand
    back a darker picture), a washed-out clip keeps `WASHED_KEEP` of its excess
  * the lift is a gamma (it pivots on white, so highlights stay put) and never blows more than a little
  * only pixels below the near-white plateau count as blown: light sources and specular highlights may clip
  * a large share of pure white -> only roll the highlights off (the product keeps its exposure)
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from .ffmpeg_tools import probe_video, run_subprocess

BRIGHTEN_TO = 132.0      # final mean luma of a well-exposed clip: the cap of every lift
NIGHT_GAIN = 1.50       # a dark clip (dusk, night) is lifted by up to 50 % — to daylight level it only looks washed out
NEAR_WHITE = 235        # from here a pixel is a light source / specular plateau: it may clip, it is not detail
BRIGHT_ABOVE = 172.0     # a well-exposed clip has at most this mean; above = washed out
WASHED_KEEP = 0.30       # share of the excess a washed-out clip keeps (mean 189 -> 177)
HIGHLIGHT_ROLLOFF = 0.10 # clipped-white share from which highlights are rolled off instead of the whole picture
GAIN = 6.0               # a change smaller than this (luma levels) is not worth a filter
SAMPLES = 16             # evenly spaced frames measured when a clip has too few key frames
SAMPLE_WIDTH = 160       # frames are measured at this width: statistics only, no detail needed
MIN_KEY_FRAMES = 8       # fewer key frames than this (a long-GOP render) -> decode evenly spaced frames instead
MAX_NEW_CLIPPING = 0.004 # at most this share of the picture may turn fully white (on top of 1.15x what already is)
GAMMA_MIN, GAMMA_MAX = 0.50, 2.40  # gamma search range: 1/g pivots on white, so highlights stay put either way
ROLLOFF = "curves=all='0/0 0.70/0.70 1/0.94'"
CACHE_VERSION = "clip-look-factor"  # decisions cached before the look was measured on the clip itself are not reused

_cache: dict[tuple, tuple[str | None, dict[str, Any]]] = {}
REPORTS: dict[str, dict[str, Any]] = {}
_CACHE_FILE = Path(tempfile.gettempdir()) / "sj88_autocute_exposure.json"  # survives the process: restyle / verify can read it
_luts: dict[float, np.ndarray] = {}


def _gray(ffmpeg: str, args: list[str]) -> np.ndarray:
    res = run_subprocess([ffmpeg, "-v", "error", "-nostdin", *args, "-f", "rawvideo", "-pix_fmt", "gray", "-"], timeout=300)
    return np.frombuffer(res.stdout or b"", dtype=np.uint8)


def source_luma(ffmpeg: str, path: Path, extra: Sequence[str] = (), until: float | None = None) -> np.ndarray:
    """Luma of the picture, 160 px wide: every key frame of `path` (a full 4K decode is not needed), or
    `SAMPLES` evenly spaced frames when the clip has too few key frames to be a fair sample. `extra` filters
    (the colour look) run on the same frames before `format=gray`, so one clip can be measured with and without them.
    `until` measures only the first so many seconds (a rendered clip's end card is not its footage)."""
    probe = probe_video(path)
    width, height = max(1, int(probe["width"])), max(1, int(probe["height"]))
    pixels = SAMPLE_WIDTH * max(2, round(SAMPLE_WIDTH * height / width / 2) * 2)
    tail = ",".join([f for f in extra if str(f).strip()] + ["format=gray"])
    limit = ["-t", f"{until:.3f}"] if until else []
    key = _gray(ffmpeg, ["-skip_frame", "nokey", "-i", str(path), *limit, "-an", "-vf", f"scale={SAMPLE_WIDTH}:-2,{tail}"])
    count = key.size // pixels
    if count < MIN_KEY_FRAMES:
        duration = max(1.0, min(float(probe["duration"]), until) if until else float(probe["duration"]))
        return _gray(ffmpeg, ["-i", str(path), "-t", f"{duration:.3f}", "-an", "-vf", f"fps={SAMPLES}/{duration:.3f},scale={SAMPLE_WIDTH}:-2,{tail}"])
    stride = -(-count // 96)  # all-intra sources: keep about a hundred evenly spaced frames
    return key.reshape(count, pixels)[::stride].reshape(-1)


def look_factor(ffmpeg: str, look_filters: Sequence[str]) -> float:
    """How the look shifts a mid-grey picture (1.0 = neutral; the vignette looks come out below 1)."""
    lavfi = "color=c=0x808080:s=108x192"
    chain = ",".join([f for f in look_filters if str(f).strip()] + ["format=gray"])
    frame = _gray(ffmpeg, ["-f", "lavfi", "-i", lavfi, "-vf", chain, "-frames:v", "1"])
    return float(frame.mean()) / 128.0 if frame.size else 1.0


def measured_look_factor(plain: np.ndarray, looked: np.ndarray) -> float | None:
    """How the look shifts THIS clip: mean luma of the same sampled frames with and without it; None without frames."""
    if not plain.size or not looked.size or float(plain.mean()) < 1.0:
        return None
    return float(looked.mean()) / float(plain.mean())


def eq_lut(ffmpeg: str, brightness: float, contrast: float, gamma: float) -> np.ndarray:
    """Exact 256-entry luma mapping FFmpeg's `eq` applies for these parameters, measured on a ramp."""
    from PIL import Image

    cacheable = brightness == 0.0 and contrast == 1.0
    if cacheable and round(gamma, 4) in _luts:
        return _luts[round(gamma, 4)]
    with tempfile.TemporaryDirectory(prefix="sj88_eq_") as tmp:
        ramp = Path(tmp) / "ramp.png"
        Image.fromarray(np.arange(256, dtype=np.uint8).reshape(16, 16)).save(ramp)
        lut = _gray(ffmpeg, ["-i", str(ramp), "-frames:v", "1",
                             "-vf", f"eq=brightness={brightness:.5f}:contrast={contrast:.5f}:gamma={gamma:.5f},format=gray"])
    lut = lut.astype(np.float32)
    if cacheable:
        _luts[round(gamma, 4)] = lut
    return lut


def _gamma_for(luma: np.ndarray, target: float) -> float:
    """Gamma whose closed-form `eq` mapping brings the mean of `luma` closest to `target`.

    `eq=gamma=G` pivots on white: G > 1 lifts the midtones, G < 1 deepens them, and only pixels a hair below
    white can ever reach it — which is exactly the highlight protection a plain brightness/gain lift lacks.
    """
    values = luma.astype(np.float32)
    best, best_gap = 1.0, abs(float(values.mean()) - target)
    for step in range(round((GAMMA_MAX - GAMMA_MIN) * 100) + 1):  # whole hundredths: no float drift at the ends
        gamma = round(GAMMA_MIN + step / 100.0, 2)
        gap = abs(float((255.0 * (values / 255.0) ** (1.0 / gamma)).mean()) - target)
        if gap < best_gap:
            best, best_gap = gamma, gap
    return best


def final_target(mean: float) -> float:
    """Final mean luma a clip with source mean `mean` should have (dark -> lifted by up to NIGHT_GAIN, washed out -> compressed)."""
    if mean < BRIGHTEN_TO:
        return min(BRIGHTEN_TO, mean * NIGHT_GAIN)
    return min(mean, BRIGHT_ABOVE + (mean - BRIGHT_ABOVE) * WASHED_KEEP)


def target_for(mean: float, final: float, white: float) -> tuple[float | None, str]:
    """Final mean to aim for and the mode name; (None, ...) when the exposure itself is left alone."""
    if white >= HIGHLIGHT_ROLLOFF:
        return None, "highlight_rolloff"
    wanted = final_target(mean)
    if abs(wanted - final) <= GAIN:
        return None, "off"
    return wanted, "brighten" if wanted > final else "tone_down"


def choose_exposure(ffmpeg: str, luma: np.ndarray, target: float) -> float | None:
    """Gamma that moves the mean of `luma` to `target` — or as close as `MAX_NEW_CLIPPING` allows; None = no gain."""
    ideal = _gamma_for(luma, target)
    white_before = float((luma >= 250).mean())
    detail = luma < NEAR_WHITE            # the near-white plateau may clip; new white below it is lost detail
    budget = max(MAX_NEW_CLIPPING, white_before * 0.15)

    def whites(gamma: float) -> float:
        # the closed form is good to about one level; FFmpeg's real mapping decides
        return (float((eq_lut(ffmpeg, 0.0, 1.0, gamma)[luma][detail] >= 250).mean() * detail.mean())
                - float((luma[detail] >= 250).mean() * detail.mean()))

    gamma = ideal
    if whites(gamma) > budget:
        good, bad = 1.0, ideal  # too many new whites at the ideal gamma: the strongest allowed one lies in between
        for _ in range(8):
            middle = round((good + bad) / 2, 4)
            if whites(middle) <= budget:
                good = middle
            else:
                bad = middle
        gamma = good
    if abs(gamma - 1.0) < 0.005 or abs(float(eq_lut(ffmpeg, 0.0, 1.0, gamma)[luma].mean()) - float(luma.mean())) < GAIN:
        return None
    return round(gamma, 2)


def _load_cache() -> None:
    if _cache:
        return
    try:
        for raw, value in json.loads(_CACHE_FILE.read_text(encoding="utf-8")).items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[1], dict):
                _cache[tuple(json.loads(raw))] = (value[0], value[1])
                REPORTS[str(value[1].get("source") or "")] = value[1]
    except (OSError, ValueError, TypeError):
        _cache.clear()


def _save_cache() -> None:
    try:
        tmp = _CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({json.dumps(list(key)): list(value) for key, value in _cache.items()}), encoding="utf-8")
        os.replace(tmp, _CACHE_FILE)
    except (OSError, TypeError, ValueError):
        pass


def auto_exposure_filter(ffmpeg: str, path: Path, look_filters: Sequence[str]) -> str | None:
    """Filter chain to put in front of the look, or None when the clip is already well exposed. Cached per source."""
    _load_cache()
    stat = path.stat()
    key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns, tuple(look_filters), CACHE_VERSION)
    if key in _cache:
        result, report = _cache[key]
        REPORTS[path.name] = report
        return result
    luma = source_luma(ffmpeg, path)
    measured = measured_look_factor(luma, source_luma(ffmpeg, path, look_filters)) if any(str(f).strip() for f in look_filters) else None
    factor = measured if measured else look_factor(ffmpeg, look_filters)
    mean = float(luma.mean()) if luma.size else 0.0
    white = float((luma >= 250).mean()) if luma.size else 0.0
    report: dict[str, Any] = {"source": path.name, "mean_before": round(mean, 1), "clipped_white": round(white, 4),
                              "look_factor": round(factor, 3), "look_factor_from": "clip" if measured else "grey", "mode": "off"}
    target, mode = target_for(mean, mean * factor, white)
    gamma = choose_exposure(ffmpeg, luma, target / max(0.5, factor)) if target else None
    parts: list[str] = []
    if gamma is not None:
        parts.append(f"eq=gamma={gamma:.2f}")
        after = float(eq_lut(ffmpeg, 0.0, 1.0, gamma)[luma].mean())
        report.update({"mode": mode, "mean_after": round(after, 1), "mean_final_est": round(after * factor, 1)})
    if white >= HIGHLIGHT_ROLLOFF:
        parts.append(ROLLOFF)
        report["mode"] = "highlight_rolloff"
    result = ",".join(parts) or None
    report["filter"] = result
    REPORTS[path.name] = report
    _cache[key] = (result, report)
    _save_cache()
    return result


def exposure_report(path: Path) -> dict[str, Any]:
    return dict(REPORTS.get(getattr(path, "name", ""), {}) or {})


__all__ = ["BRIGHTEN_TO", "REPORTS", "ROLLOFF", "auto_exposure_filter", "choose_exposure", "eq_lut", "exposure_report",
           "final_target", "look_factor", "measured_look_factor", "source_luma", "target_for"]
