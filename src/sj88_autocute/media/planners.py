"""Cut planners: AutoCute window assignment, Max planner, smart beats and A/B-roll."""
from __future__ import annotations

import math
import random
from typing import Any


# Voice8 AutoCute defaults
CUT_OVERSHOOT = 1.08


SCRIPT_LENGTH_SCALE = 0.88


# ---------------------------------------------------------------------------
# Voice8 AutoCute Multi-Clip Planner & Cutter
# ---------------------------------------------------------------------------

def _windows(duration: float, seg_min: float, seg_max: float, rng: random.Random) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    t = 0.0
    while t + seg_min <= duration:
        length = rng.uniform(seg_min, seg_max)
        if t + length > duration:
            length = duration - t
        if length < 2.0:
            break
        out.append((round(t, 3), round(length, 3)))
        t += length
    return out


def plan_autocute_outputs(
    sources: list[dict[str, Any]],
    n_outputs: int,
    target_sec: float,
    seg_min: float = 3.0,
    seg_max: float = 5.0,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Assign unique non-overlapping windows across sources (Voice8 autocut_routes.plan_outputs)."""
    rng = random.Random(seed)
    pool: dict[int, list[tuple[float, float]]] = {}
    for s in sources:
        ws = _windows(float(s["seconds"]), seg_min, seg_max, rng)
        rng.shuffle(ws)
        pool[int(s["index"])] = ws
    order = [int(s["index"]) for s in sources]
    pool_seconds = sum(length for ws in pool.values() for _t, length in ws)
    n_windows = sum(len(ws) for ws in pool.values())
    max_unique = int(pool_seconds // target_sec) if target_sec > 0 else 0

    plans: list[dict[str, Any]] = []
    for k in range(n_outputs):
        chosen: list[dict[str, Any]] = []
        total = 0.0
        rot = order[k % len(order):] + order[:k % len(order)]
        while total < target_sec:
            progressed = False
            for i in rot:
                if pool[i]:
                    t, length = pool[i].pop()
                    chosen.append({"src": i, "start": t, "len": length})
                    total += length
                    progressed = True
                    if total >= target_sec:
                        break
            if not progressed:
                break
        plans.append({
            "segments": chosen,
            "seconds": round(total, 2),
            "short": total < target_sec * 0.6,
        })
    return plans, {
        "pool_seconds": round(pool_seconds, 1),
        "max_unique_outputs": max_unique,
        "windows": n_windows,
    }


def plan_autocute_maximum(
    durations: list[float],
    target_sec: float,
    seg_min: float = 3.0,
    seg_max: float = 5.0,
    seed: int = 42,
    overshoot: float = CUT_OVERSHOOT,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Compute maximum complete non-repeating AutoCute outputs (ported from Voice8 `app/tt_autocute_plan.py`)."""
    if (not durations or any(not math.isfinite(x) or x <= 0 for x in durations)
            or not 6 <= target_sec <= 90 or not 2 <= seg_min <= 8 or not seg_min <= seg_max <= 10):
        raise ValueError("ค่าตั้งวางแผน AutoCute maximum ไม่ถูกต้อง")
    sources = [{"index": i, "seconds": float(sec)} for i, sec in enumerate(durations)]
    total = sum(durations)

    def calculate(seconds: float) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        goal = seconds * overshoot
        plans, stats = plan_autocute_outputs(sources, max(1, int(total // goal) + 1), goal, seg_min, seg_max, seed)
        complete = [p for p in plans if p["segments"] and float(p["seconds"]) + 0.011 >= goal]
        return complete, stats

    complete_plans, stats = calculate(target_sec)
    used = sum(sum(float(s["len"]) for s in p["segments"]) for p in complete_plans)
    suggested = None
    if not complete_plans:
        suggested = next(
            (s for s in (60, 45, 30, 20, 15, 10, 8) if s < target_sec and calculate(float(s))[0]),
            None,
        )
    summary = {
        "strategy": "maximum",
        "maximum_outputs": len(complete_plans),
        "source_count": len(durations),
        "input_seconds": round(total, 2),
        "usable_seconds": stats["pool_seconds"],
        "target_seconds": round(target_sec, 2),
        "planned_seconds": round(used, 2),
        "remaining_seconds": round(max(0.0, total - used), 2),
        "suggested_target_seconds": suggested,
        "repeats_footage": False,
    }
    return complete_plans, summary


def plan_smart_beats(duration: float, *, beat_sec: float = 3.2) -> dict[str, Any]:
    """Chronological beat-cut plan with subtle punch-in framing for single-clip product videos.

    Alternates establishing wide shots with crisp punch-ins (product label / hero detail)
    so a single handheld take feels intentionally edited for TikTok/Reels.
    """
    dur = max(2.0, float(duration))
    n_beats = max(2, min(6, int(round(dur / max(2.2, beat_sec)))))
    # Subtle, appetizing framing rhythm: wide -> detail punch-in -> label focus -> tight hero -> wide outro
    framing_cycle = [
        (1.00, 0.50, 0.50, "wide_hook"),
        (1.13, 0.50, 0.58, "punch_hero"),
        (1.12, 0.50, 0.36, "punch_product"),
        (1.16, 0.50, 0.64, "closeup_detail"),
        (1.00, 0.50, 0.50, "wide_outro"),
        (1.10, 0.50, 0.45, "mid_recap"),
    ]
    step = dur / n_beats
    segments: list[dict[str, Any]] = []
    for i in range(n_beats):
        start = round(i * step, 3)
        length = round((dur - start) if i == n_beats - 1 else step, 3)
        if i == n_beats - 1 and n_beats >= 3:
            zoom, cx, cy, label = (1.00, 0.50, 0.50, "wide_outro")
        else:
            zoom, cx, cy, label = framing_cycle[i % len(framing_cycle)]
        segments.append({
            "src": 0,
            "start": start,
            "len": length,
            "zoom": zoom,
            "cx": cx,
            "cy": cy,
            "shot": label,
        })
    return {"segments": segments, "seconds": round(dur, 2), "short": False}


def plan_beat_synced_cuts(
    source_duration: float,
    voice_duration: float,
    anchors: list[tuple[float, float, str]] | None = None,
    *,
    product_boxes: list[dict[str, Any]] | None = None,
    min_shot: float = 2.3,
    max_shot: float = 4.2,
    usable_start: float = 0.0,
    usable_end: float | None = None,
    best_hook_window: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Audio-first beat-synced cut plan snapping transitions to real Whisper speech pauses,
    aiming crops onto Vision product_boxes, skipping blurry/dark leader/tail, and optionally opening with a hero teaser.
    """
    u_start = max(0.0, float(usable_start))
    u_end = min(float(source_duration), float(usable_end)) if usable_end is not None else float(source_duration)
    if u_end - u_start < 2.5:
        u_start, u_end = 0.0, float(source_duration)

    avail_span = u_end - u_start
    dur = max(2.0, min(avail_span, float(voice_duration) + 0.4))
    # Collect natural speech pause points from Whisper anchors
    pauses: list[tuple[float, float]] = []
    if anchors:
        for prev, cur in zip(anchors, anchors[1:]):
            gap = float(cur[0]) - float(prev[1])
            if gap >= 0.14:
                mid = (float(prev[1]) + float(cur[0])) / 2.0
                if 1.8 <= mid <= dur - 1.5:
                    pauses.append((mid, gap))

    boundaries: list[float] = [0.0]
    cursor = 0.0
    while cursor + max_shot < dur - 1.2:
        window = [p for p in pauses if cursor + min_shot <= p[0] <= cursor + max_shot]
        if window:
            chosen = max(window, key=lambda p: (p[1], -abs(p[0] - (cursor + 3.1))))[0]
        else:
            chosen = min(dur - 1.4, cursor + 3.1)
        boundaries.append(round(chosen, 3))
        cursor = chosen
    boundaries.append(round(dur, 3))

    focus_targets: list[tuple[float, float, float, str]] = [(1.00, 0.50, 0.50, "wide_hook")]
    boxes = [b["box"] for b in (product_boxes or []) if b.get("box") and len(b["box"]) == 4]
    if len(boxes) >= 2:
        b0, b1 = boxes[0], boxes[1]
        c0x, c0y = (b0[0] + b0[2]) / 2.0, (b0[1] + b0[3]) / 2.0
        c1x, c1y = (b1[0] + b1[2]) / 2.0, (b1[1] + b1[3]) / 2.0
        focus_targets.extend([
            (1.13, c0x, c0y, "vision_product_focus"),
            (1.16, c1x, c1y, "vision_hero_closeup"),
            (1.12, c0x, max(0.32, c0y), "vision_label_recap"),
        ])
    elif len(boxes) == 1:
        b0 = boxes[0]
        c0x, c0y = (b0[0] + b0[2]) / 2.0, (b0[1] + b0[3]) / 2.0
        focus_targets.extend([
            (1.14, c0x, c0y, "vision_subject_focus"),
            (1.12, 0.50, 0.58, "punch_mid"),
        ])
    else:
        focus_targets.extend([
            (1.13, 0.50, 0.58, "punch_hero"),
            (1.12, 0.50, 0.36, "punch_product"),
            (1.16, 0.50, 0.64, "closeup_detail"),
        ])

    segments: list[dict[str, Any]] = []
    n_segs = len(boundaries) - 1
    for i in range(n_segs):
        s, e = boundaries[i], boundaries[i + 1]
        seg_start = u_start + s
        seg_len = e - s
        if i == 0 and best_hook_window and float(best_hook_window.get("start", 0)) >= u_start + 1.5:
            # Pull the sharpest/richest hero teaser shot to open the first beat!
            h_start = float(best_hook_window["start"])
            h_avail = max(1.2, u_end - h_start)
            seg_start = h_start
            seg_len = min(seg_len, h_avail)
            zoom, cx, cy, label = (1.06, 0.50, 0.54, "hero_best_shot_hook")
        elif i == 0:
            zoom, cx, cy, label = (1.00, 0.50, 0.50, "wide_hook")
        elif i == n_segs - 1 and n_segs >= 3:
            zoom, cx, cy, label = (1.00, 0.50, 0.50, "wide_outro")
        else:
            zoom, cx, cy, label = focus_targets[1 + ((i - 1) % max(1, len(focus_targets) - 1))]
        segments.append({
            "src": 0,
            "start": round(seg_start, 3),
            "len": round(seg_len, 3),
            "zoom": zoom,
            "cx": round(cx, 3),
            "cy": round(cy, 3),
            "shot": label,
            "beat_synced": bool(pauses),
        })
    return {
        "segments": segments,
        "seconds": round(sum(seg["len"] for seg in segments), 2),
        "short": False,
        "beat_synced": bool(pauses),
        "usable_window": [round(u_start, 2), round(u_end, 2)],
        "hero_hook_applied": bool(best_hook_window),
    }


def plan_abroll_segments(
    a_duration: float,
    b_sources: list[dict[str, Any]],
    *,
    a_sec: float = 3.0,
    b_sec: float = 2.8,
    seed: int = 42,
) -> dict[str, Any]:
    """Build alternating A-roll (index 0) and B-roll (indices 1..N) cutaways (Voice8 V4_AB_ROLL)."""
    rng = random.Random(seed)
    b_cursors = {int(s["index"]): 0.0 for s in b_sources}
    b_order = [int(s["index"]) for s in b_sources]
    b_durs = {int(s["index"]): float(s["seconds"]) for s in b_sources}

    segments: list[dict[str, Any]] = []
    t = 0.0
    use_b = False
    b_idx = 0
    while t < a_duration - 0.2:
        chunk = min(a_duration - t, b_sec if use_b else a_sec)
        if chunk < 0.4:
            if segments:
                segments[-1]["len"] = round(segments[-1]["len"] + chunk, 3)
            break
        if use_b and b_order:
            src_i = b_order[b_idx % len(b_order)]
            b_idx += 1
            b_dur = max(0.5, b_durs[src_i])
            start = b_cursors[src_i]
            if start + chunk > b_dur:
                start = rng.uniform(0.0, max(0.0, b_dur - chunk)) if b_dur > chunk else 0.0
            b_cursors[src_i] = (start + chunk) % max(0.5, b_dur)
            segments.append({"src": src_i, "start": round(start, 3), "len": round(min(chunk, b_dur), 3), "shot": "b_roll"})
        else:
            segments.append({"src": 0, "start": round(t, 3), "len": round(chunk, 3), "shot": "a_roll"})
        t += chunk
        use_b = not use_b
    return {"segments": segments, "seconds": round(a_duration, 2), "short": False}
