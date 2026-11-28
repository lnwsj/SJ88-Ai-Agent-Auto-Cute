"""Tracker: follow a patch of the source through the clip (a QR badge, a logo, a phone number) at 10 fps.

`track_seeds()` takes seeds — a source time and the box of the target, read off a gridded frame — and returns one
track per seed: samples (source time, centre, size, normalised to the source frame). `map_to_output()` pushes a
track through the cut (shot table recorded by `media.render_cut`).

How a patch is followed (`_run`, from the seed frame in both directions):
  * a red frame around a white square — the "Scan QR" badge — is found by colour in every frame. Such a blob
    gives position and size directly, is verified with the seed patch, and re-locks the target at once when it
    jumped, turned or changed distance; when the badge is blurred or covered the blob still says where it is;
  * otherwise (any other target) the adapted template is looked for around the predicted position, and a match
    only counts while the patch still looks like the untouched seed (`SEED_MIN`);
  * when that fails the seed patch itself is searched nearby and — if the target was lost — over the whole frame;
    a far hit is only followed when it is clear and better than the near one;
  * while the target is only held the box is drawn a little bigger; after `HOLD_FRAMES` lost frames in a row no
    box is shown until the target is found again.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..config import find_tool
from ..media.ffmpeg_tools import probe_video
from ..media.ken_burns import zoom_at

ANALYSIS_FPS = 10          # tracking rate: one track sample per 100 ms of source
ANALYSIS_WIDTH = 720       # frames are decoded at this width (greyscale for the templates, colour for the badge finder)
ACCEPT = 0.50              # sticker target: correlation below this = the patch was not recognised (colour still holds the box)
LIGHT_ACCEPT = 0.40        # decorative targets (FX seeds) take weaker matches
ADAPT = 0.66               # correlation from which the template is refreshed with what was matched (10 % at a time)
SEED_MIN = 0.50            # sticker target: every template match must still correlate this well with the untouched seed patch
LIGHT_SEED_MIN = 0.40      # ... and the same for decorative targets
REACQUIRE = 0.60           # a hit far from where the target was expected has to be this clear to be followed
BLOB_ACCEPT = 0.55         # ... a colour blob near the expectation this clear (between: the template path decides first)
HOLD_FRAMES = 25           # the box is held this many lost frames in a row, then nothing is shown until it is found
SCALE_MIN, SCALE_MAX = 0.40, 1.60  # how far a tracked patch may shrink / grow relative to its seed (distance, perspective)
SHRINK_COST, GROW_COST = 0.22, 0.02  # correlation points a scale step has to make up (shrinking is expensive)
LOST_PAD = 1.20            # while the target is only held the box grows by this: coverage beats neatness
NEAR_STEPS = (1.0, 0.95, 1.05, 0.90, 1.11, 0.85, 1.18)  # scale ladder around the current size
WIDE_STEPS = (1.0, 0.8, 1.25, 0.63, 0.5, 1.6, 0.4)      # ... and around the seed size for a whole-frame look
BLOB_STEPS = (1.0, 0.9, 0.8, 0.7, 0.63, 0.56, 0.5, 1.1, 1.25, 1.4, 1.6, 0.45, 0.4)  # size range checked at a colour blob
REANCHOR_EVERY = 10        # frames between whole-frame checks (targets without a badge finder) against a drifting template
BADGE_WHITE = 0.22         # share of near-white pixels a red blob needs to count as a badge around something white
FLAT_STD = 10.0            # image patches with less luma spread than this (background, padded border) never match

_frames_cache: dict[tuple, tuple[np.ndarray, np.ndarray, np.ndarray, int, int]] = {}
_track_cache: dict[tuple, list[list[dict[str, Any]]]] = {}
TRACE: list[str] | None = None  # set to a list to collect one line per tracked frame (debugging)


def _frames(ffmpeg: str, video: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
    """Every ANALYSIS_FPS frame of `video` (display orientation) as a greyscale stack, plus bit-packed 'strongly red'
    and 'near white' masks for the badge finder. Decoded once per clip."""
    stat = video.stat()
    key = (str(video.resolve()), stat.st_size, stat.st_mtime_ns)
    if key not in _frames_cache:
        probe = probe_video(video)
        width = ANALYSIS_WIDTH
        height = round(width * int(probe["height"]) / int(probe["width"]) / 2) * 2
        process = subprocess.Popen(
            [ffmpeg, "-v", "error", "-nostdin", "-i", str(video), "-an", "-vf", f"fps={ANALYSIS_FPS},scale={width}:{height}",
             "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        grays, reds, whites, size = [], [], [], width * height * 3
        while True:
            raw = process.stdout.read(size)
            if len(raw) < size:
                break
            rgb = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
            grays.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
            r, g, b = cv2.split(rgb)
            red = (r > 110) & (cv2.absdiff(r, g) > 60) & (cv2.absdiff(r, b) > 60)
            top, bottom = cv2.max(cv2.max(r, g), b), cv2.min(cv2.min(r, g), b)
            white = (top > 175) & (cv2.absdiff(top, bottom) < 50)
            reds.append(np.packbits(red))
            whites.append(np.packbits(white))
        process.stdout.close()
        process.wait()
        _frames_cache.clear()  # one clip at a time
        _frames_cache[key] = (np.stack(grays) if grays else np.zeros((0, height, width), np.uint8), np.stack(reds), np.stack(whites), width, height)
    return _frames_cache[key]


def _mask(packed: np.ndarray, width: int, height: int) -> np.ndarray:
    return np.unpackbits(packed)[:width * height].reshape(height, width)


def _badges(red: np.ndarray, white: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Red blobs with a good share of white inside — the "Scan QR" badge among them — as (cx, cy, w, h) in pixels."""
    red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(red, connectivity=8)
    out = []
    for x, y, w, h, _area in stats[1:]:
        if w >= 14 and h >= 14 and 0.3 <= w / h <= 3.0 and float(white[y:y + h, x:x + w].mean()) >= BADGE_WHITE:
            out.append((x + w / 2, y + h / 2, float(w), float(h)))
    return out


def _match(frame: np.ndarray, template: np.ndarray, cx: float, cy: float, scale: float, search: int,
           steps: tuple[float, ...] = NEAR_STEPS) -> tuple[float, float, float, float]:
    """Best (score, cx, cy, scale) of `template` around (cx, cy) over a ladder of scale `steps`.

    A small patch correlates more easily than a big one, so an unconstrained ladder shrinks onto whatever is left
    when a hand covers the target. The size stays within `SCALE_MIN..SCALE_MAX` of the seed, shrinking has to pay
    `SHRINK_COST` per log-step and growing almost nothing (a sticker may be big, never small).
    """
    th, tw = template.shape
    factor = 1
    if max(th, tw) > 160:  # a big patch is matched at half size (16x cheaper, still within ~2 px)
        factor = 2
        frame = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        template = cv2.resize(template, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        th, tw = template.shape
        cx, cy, search = cx / 2, cy / 2, max(4, search // 2)
    best = (-1.0, cx, cy, scale)
    tried: set[float] = set()
    for step in steps:
        s = round(min(SCALE_MAX, max(SCALE_MIN, scale * step)), 4)
        if s in tried:
            continue
        tried.add(s)
        w, h = max(12, int(round(tw * s))), max(12, int(round(th * s)))
        if w >= frame.shape[1] or h >= frame.shape[0]:
            continue
        tpl = template if (w, h) == (tw, th) else cv2.resize(template, (w, h), interpolation=cv2.INTER_AREA)
        # the window lets the template centre move +- `search` around (cx, cy). It never leaves the frame: a patch
        # hanging over the edge would be compared with repeated border pixels, and the white studio background
        # "matched" the QR badge at the frame edge often enough to park the sticker there (MVI_6889, 2026-11-28)
        wx1, wy1 = max(0, int(round(cx - search - w / 2.0))), max(0, int(round(cy - search - h / 2.0)))
        wx2, wy2 = min(frame.shape[1], wx1 + 2 * search + w), min(frame.shape[0], wy1 + 2 * search + h)
        if wx2 - wx1 < w or wy2 - wy1 < h:
            continue
        window = frame[wy1:wy2, wx1:wx2]
        result = cv2.matchTemplate(window, tpl, cv2.TM_CCOEFF_NORMED)
        # a flat patch (studio background) has nothing to normalise by: TM_CCOEFF_NORMED divides by ~0 there and
        # returns noise — such windows are no match at all
        flat = window.astype(np.float32)
        mean = cv2.boxFilter(flat, -1, (w, h), anchor=(0, 0), borderType=cv2.BORDER_CONSTANT)[:result.shape[0], :result.shape[1]]
        squares = cv2.boxFilter(flat * flat, -1, (w, h), anchor=(0, 0), borderType=cv2.BORDER_CONSTANT)[:result.shape[0], :result.shape[1]]
        result = np.nan_to_num(result, nan=-1.0, posinf=-1.0, neginf=-1.0)
        result[squares - mean * mean < FLAT_STD ** 2] = -1.0
        _, score, _, location = cv2.minMaxLoc(result)
        score -= (GROW_COST if s > scale else SHRINK_COST) * abs(math.log(s / scale))
        x, y = int(location[0]), int(location[1])
        if score > best[0]:
            best = (score, wx1 + x + w / 2.0, wy1 + y + h / 2.0, s)
    return best[0], best[1] * factor, best[2] * factor, best[3]


def _ncc(frame: np.ndarray, template: np.ndarray, cx: float, cy: float, scale: float) -> float:
    """Correlation of `template` (at `scale`) with the patch centred on (cx, cy); 0 when the patch is not fully
    inside the frame or has no texture."""
    w, h = max(12, int(round(template.shape[1] * scale))), max(12, int(round(template.shape[0] * scale)))
    x1, y1 = int(round(cx - w / 2.0)), int(round(cy - h / 2.0))
    if x1 < 0 or y1 < 0 or x1 + w > frame.shape[1] or y1 + h > frame.shape[0]:
        return 0.0
    patch = frame[y1:y1 + h, x1:x1 + w]
    if float(patch.std()) < FLAT_STD:  # nothing to correlate with
        return 0.0
    tpl = template if (w, h) == template.shape else cv2.resize(template, (w, h), interpolation=cv2.INTER_AREA)
    return float(cv2.matchTemplate(patch, tpl, cv2.TM_CCOEFF_NORMED)[0, 0])


def _run(frames: np.ndarray, reds: np.ndarray, whites: np.ndarray, first: int, last: int,
         seed_box: tuple[int, int, int, int], light: bool = False) -> list[dict[str, Any]]:
    """Follow the seed box from frame `first` to frame `last` (either direction) — see the module docstring.

    `light` (decorative targets such as FX seeds): no badge finder and no whole-frame looks, only the local match.
    """
    step = 1 if last >= first else -1
    x1, y1, x2, y2 = seed_box
    bw, bh = x2 - x1, y2 - y1
    frame_h, frame_w = frames.shape[1], frames.shape[2]
    origin = frames[first]
    seed_template = origin[y1:y2, x1:x2].copy()
    seed_small = cv2.resize(seed_template, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    template = seed_template.copy()
    # the badge finder works when the seed box sits in a red blob with white inside: the blob's centre and size
    # then give the box centre and size in every frame (offset and ratio measured on the seed frame)
    badge = None if light else next(((bx, by, w, h) for bx, by, w, h in _badges(_mask(reds[first], frame_w, frame_h), _mask(whites[first], frame_w, frame_h))
                  if (min(x2, bx + w / 2) - max(x1, bx - w / 2)) * (min(y2, by + h / 2) - max(y1, by - h / 2)) >= 0.5 * bw * bh), None)
    off = ((x1 + x2) / 2 - badge[0], (y1 + y2) / 2 - badge[1]) if badge else (0.0, 0.0)
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    scale, vx, vy, lost, ticks = 1.0, 0.0, 0.0, 0, 0
    # how far the target may travel between two frames, with slack: a sticker target gets the wide radius (a pouch
    # swings 100+ px per 100 ms); the light mode (FX seeds) stays cheap
    reach = int(max(60, min(170, 0.6 * max(bw, bh)))) if light else int(max(90, min(220, 1.2 * max(bw, bh))))
    accept, seed_min = (LIGHT_ACCEPT, LIGHT_SEED_MIN) if light else (ACCEPT, SEED_MIN)  # a sticker target is held to stricter bars
    samples: list[dict[str, Any]] = []

    def anywhere(frame: np.ndarray) -> tuple[float, float, float, float] | None:
        """The seed patch over the whole frame at half size, confirmed at full size; None when there is no clear hit."""
        small = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        gscore, gx, gy, gs = _match(small, seed_small, small.shape[1] / 2, small.shape[0] / 2, 1.0, max(small.shape[:2]), WIDE_STEPS)
        fine = _match(frame, seed_template, gx * 2, gy * 2, gs, 40) if gscore >= 0.50 else None
        return fine if fine is not None and fine[0] >= REACQUIRE else None

    index = first
    while (step == 1 and index <= last) or (step == -1 and index >= last):
        frame = frames[index]
        found: tuple[float, float, float, float] | None = None
        fresh, sure = False, True  # (re-)locked by the seed patch alone / the patch itself was recognised
        if index != first:
            px, py = cx + vx, cy + vy
            held: tuple[float, float, float, float] | None = None  # the badge by colour, patch not recognised
            away = close = None
            if badge is not None:
                # every red blob with white inside is checked with the seed patch over the whole size range (a blob
                # merged with its neighbours, or cut by a thumb, says where to look, not how big)
                options = []
                for bx, by, w, h in _badges(_mask(reds[index], frame_w, frame_h), _mask(whites[index], frame_w, frame_h)):
                    hit = _match(frame, seed_template, bx + off[0], by + off[1], 1.0, max(20, int(0.5 * min(w, h))), BLOB_STEPS)
                    options.append((*hit, math.hypot(hit[1] - px, hit[2] - py)))
                plausible = [o for o in options if lost >= 2 or abs(math.log(o[3] / scale)) < 0.45]
                close = max((o for o in plausible if o[0] >= BLOB_ACCEPT and o[4] <= reach * scale * 1.5), key=lambda o: o[0], default=None)
                away = max((o for o in options if o[0] >= REACQUIRE), key=lambda o: o[0], default=None)
            if found is None and lost < 2:  # 1) the adapted template where the target should be (strict bars)
                score, nx, ny, ns = _match(frame, template, px, py, scale, int(reach * scale))
                if score >= accept and _ncc(frame, seed_template, nx, ny, ns) >= seed_min:
                    found = (score, nx, ny, ns)
            if found is None and close is not None:  # 2) the recognised badge where the target should be (it moved fast)
                found = close[:4]
            if found is None and away is not None:  # 3) the recognised badge further away: it jumped
                found, fresh = away[:4], True
            if found is None and (lost >= 2 or (badge is None and not light)):  # 4) the seed patch nearby, then anywhere
                best = _match(frame, seed_template, px, py, scale, int(reach * scale) + (120 if light else 200))
                best = best if best[0] >= accept else None
                if lost >= 2 and not light:
                    far = anywhere(frame)
                    if far is not None and (best is None or far[0] >= best[0] + 0.10):
                        best = far
                if best is not None:
                    found, fresh = best, True
            if found is None and badge is not None and close is not None and close[0] >= accept:
                found = close[:4]  # (a weaker but still recognised badge near the prediction)
            if found is None and badge is not None:
                weak = [o for o in plausible if o[4] <= reach * scale]  # 5) an unrecognised blob near the prediction
                if weak:                                                  # (blurred, covered) still says where the box goes
                    held = min(weak, key=lambda o: o[4])[:4]
            ticks += 1
            if found is None and held is not None and lost < HOLD_FRAMES:  # hold the badge's box (counted like a lost frame,
                found, sure = held, False  # so a long blur still ends the run)
            if TRACE is not None:
                TRACE.append(f"{index} pred=({px:.0f},{py:.0f}) s={scale:.2f} lost={lost} blobs={[(round(o[0], 2), round(o[4])) for o in options] if badge is not None else '-'}"
                             f" found={None if found is None else (round(found[0], 2), round(found[1]), round(found[2]), round(found[3], 2))} fresh={fresh} sure={sure}")
            if found is not None and badge is None and not light and ticks % REANCHOR_EVERY == 0:  # a clear hit elsewhere: the template drifted
                far = anywhere(frame)
                if far is not None and math.hypot(far[1] - cx, far[2] - cy) > max(bw, bh) * scale and far[0] >= _ncc(frame, seed_template, cx, cy, scale) + 0.15:
                    found, fresh = far, True
            if found is not None:
                score, nx, ny, ns = found
                if fresh:
                    template, vx, vy = seed_template.copy(), 0.0, 0.0
                elif sure and score >= ADAPT:  # refresh the template with what was matched, a little at a time
                    tw, th = max(12, int(round(bw * ns))), max(12, int(round(bh * ns)))
                    qx, qy = int(round(nx - tw / 2)), int(round(ny - th / 2))
                    patch = frame[max(0, qy):qy + th, max(0, qx):qx + tw]
                    if patch.shape == template.shape:
                        template = cv2.addWeighted(template, 0.90, patch, 0.10, 0)
                vx, vy = 0.6 * vx + 0.4 * (nx - cx), 0.6 * vy + 0.4 * (ny - cy)
                cx, cy, scale, lost = nx, ny, ns, 0 if sure else lost + 1
            else:
                lost += 1
                cx, cy = px, py
                vx, vy, sure = 0.5 * vx, 0.5 * vy, False
                if lost > HOLD_FRAMES:  # gone for long: no box until the target is found again
                    index += step
                    continue
        samples.append({"i": index, "cx": cx / frame_w, "cy": cy / frame_h,
                        "w": bw * scale / frame_w, "h": bh * scale / frame_h, "lost": not sure})
        index += step
    return samples


def _smooth(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Median position over 3 samples and a running maximum size over 5 (a sticker may be big, never small);
    samples where the target was only held count `LOST_PAD` bigger. Neighbours are taken by time, so a gap in the
    track (target gone) is never bridged."""
    out = []
    for s in samples:
        near = [n for n in samples if abs(n["i"] - s["i"]) <= 1]
        wide = [n for n in samples if abs(n["i"] - s["i"]) <= 2]
        pad = lambda n: LOST_PAD if n["lost"] else 1.0  # noqa: E731
        out.append({"t": round(s["i"] / ANALYSIS_FPS, 3),
                    "cx": float(np.median([n["cx"] for n in near])), "cy": float(np.median([n["cy"] for n in near])),
                    "w": max(n["w"] * pad(n) for n in wide), "h": max(n["h"] * pad(n) for n in wide)})
    return out


def track_seeds(video: Path, seeds: list[dict[str, Any]], light: bool = False) -> list[list[dict[str, Any]]]:
    """One source-time track (samples normalised to the source frame) per seed, in seed order. Cached per video + seeds.

    Several seeds of one target split the clip between them (each is tracked up to the next seed); a seed may also
    limit itself with `since` / `until` (source seconds) — a second seed for a passage the first one cannot bridge.
    """
    stat = video.stat()
    limits = lambda s: (s.get("since"), s.get("until"))  # noqa: E731
    key = (str(video.resolve()), stat.st_size, stat.st_mtime_ns,
           repr(sorted((s.get("at"), tuple(s.get("box", ())), *limits(s)) for s in seeds)), light)
    if key in _track_cache:
        return _track_cache[key]
    marks = sorted((float(s["at"]), [float(v) for v in s["box"]], float(s.get("since", 0.0)), float(s.get("until", 1e9)))
                   for s in seeds if s.get("at") is not None and s.get("box"))
    frames, reds, whites, width, height = _frames(find_tool("ffmpeg"), video)
    count = frames.shape[0]
    tracks: list[list[dict[str, Any]]] = []
    for k, (at, box, since, until) in enumerate(marks):
        x1, y1, x2, y2 = (int(round(box[0] * width)), int(round(box[1] * height)), int(round(box[2] * width)), int(round(box[3] * height)))
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        first = min(count - 1, max(0, int(round(at * ANALYSIS_FPS))))
        prev_seed = int(round(marks[k - 1][0] * ANALYSIS_FPS)) if k else -1
        next_seed = int(round(marks[k + 1][0] * ANALYSIS_FPS)) if k + 1 < len(marks) else count
        last = max(first, min(count - 1 if next_seed >= count else next_seed - 1, int(round(until * ANALYSIS_FPS))))
        earliest = min(first, max(0 if prev_seed < 0 else prev_seed + 1, int(round(since * ANALYSIS_FPS))))
        forward = _run(frames, reds, whites, first, last, (x1, y1, x2, y2), light)
        backward = _run(frames, reds, whites, first, earliest, (x1, y1, x2, y2), light)
        tracks.append(_smooth(sorted(forward + backward[1:], key=lambda s: s["i"])))
    _track_cache[key] = tracks
    return tracks


def map_to_output(track: list[dict[str, Any]], shots: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Push source-time samples through the cut: one run of output-time samples per shot that shows the source."""
    runs: list[list[dict[str, Any]]] = []
    for shot in shots:
        if int(shot.get("src", 0)) != 0:
            continue
        fps, dur = int(shot["fps"]), float(shot["dur"])
        view_x, view_y, view_w, view_h = shot.get("view", (0.0, 0.0, 1.0, 1.0))
        run: list[dict[str, Any]] = []
        for s in track:
            offset = (s["t"] - float(shot["start"])) / float(shot["tempo"])
            if offset < -1e-6 or offset > dur:
                continue
            on = min(int(shot["n_frames"]), int(round(offset * fps)) + 1)  # zoompan counts output frames from 1
            z = zoom_at(shot["zoom"], on, int(shot["n_frames"]))
            working_cx, working_cy = (s["cx"] - view_x) / view_w, (s["cy"] - view_y) / view_h
            x0 = min(max(float(shot["cx"]) - 0.5 / z, 0.0), 1.0 - 1.0 / z)
            y0 = min(max(float(shot["cy"]) - 0.5 / z, 0.0), 1.0 - 1.0 / z)
            run.append({"t": round(float(shot["out_start"]) + offset, 3), "cx": (working_cx - x0) * z, "cy": (working_cy - y0) * z,
                        "w": s["w"] / view_w * z, "h": s["h"] / view_h * z})
        if run:
            runs.append(run)
    return runs


__all__ = ["ANALYSIS_FPS", "LOST_PAD", "map_to_output", "track_seeds"]
