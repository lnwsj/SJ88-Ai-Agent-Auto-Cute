"""Video probing, frame extraction, AutoCute & smart beat cutting, audio mastering, and muxing.

Ported from Voice8 `app/video_routes.py` and `app/autocut_routes.py`, extended with:
- Single-clip smart rhythmic beat cutting (punch-in framing cuts for handheld 9:16 footage)
- Studio audio mastering (highpass + loudnorm) for Google TTS 3.8 WAV output
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
from typing import Any
import uuid

from .config import VIDEO_SUFFIXES, find_tool

_ENC_CACHE: dict[str, bool] = {}

# Voice8 AutoCute defaults
CUT_OVERSHOOT = 1.08
SCRIPT_LENGTH_SCALE = 0.88


def run_subprocess(args: list[str], *, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, check=False)


def has_encoder(name: str) -> bool:
    if name not in _ENC_CACHE:
        res = run_subprocess([find_tool("ffmpeg"), "-hide_banner", "-encoders"], timeout=30)
        _ENC_CACHE[name] = name in (res.stdout or b"").decode("utf-8", "replace")
    return _ENC_CACHE[name]


def discover_input_videos(input_path: Path) -> list[Path]:
    """Collect one video file or all sorted video files inside a directory."""
    p = Path(input_path)
    if p.is_file():
        if p.suffix.lower() not in VIDEO_SUFFIXES:
            raise ValueError(f"ไม่รองรับไฟล์ {p.name} — รองรับเฉพาะ {sorted(VIDEO_SUFFIXES)}")
        return [p]
    if p.is_dir():
        videos = sorted(
            child for child in p.iterdir()
            if child.is_file() and child.suffix.lower() in VIDEO_SUFFIXES
        )
        if not videos:
            raise FileNotFoundError(f"ไม่พบไฟล์วิดีโอในโฟลเดอร์ {p}")
        return videos
    raise FileNotFoundError(f"ไม่พบไฟล์หรือโฟลเดอร์อินพุต: {p}")


def media_duration(path: Path) -> float:
    res = run_subprocess([
        find_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ], timeout=60)
    try:
        return float((res.stdout or b"").decode().strip())
    except (ValueError, AttributeError):
        return 0.0


def probe_video(path: Path) -> dict[str, Any]:
    """Rotation-aware ffprobe (exact port of Voice8 video_routes._probe)."""
    res = run_subprocess([
        find_tool("ffprobe"), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ], timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"อ่านไฟล์วิดีโอไม่ได้: {path}")

    data = json.loads(res.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise RuntimeError(f"ไฟล์ไม่มีภาพวิดีโอ: {path}")

    def parse_fps(value: str) -> float:
        try:
            num, _, den = str(value).partition("/")
            return round(float(num) / float(den or 1), 2)
        except Exception:
            return 0.0

    rotation = 0
    for sd in video.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rotation = int(round(float(sd["rotation"])))
            except (TypeError, ValueError):
                pass
    if not rotation:
        try:
            rotation = int(float((video.get("tags") or {}).get("rotate") or 0))
        except (TypeError, ValueError):
            rotation = 0

    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width

    return {
        "duration": round(float(data.get("format", {}).get("duration") or 0), 2),
        "size": int(data.get("format", {}).get("size") or 0),
        "width": width,
        "height": height,
        "rotation": rotation,
        "codec": video.get("codec_name"),
        "fps": parse_fps(video.get("r_frame_rate") or "0/1"),
        "has_audio": bool(audio),
        "audio_codec": audio.get("codec_name") if audio else None,
        "portrait": height > width,
    }


def _frame_midpoint_timestamps(duration: float, count: int) -> list[float]:
    if duration <= 0:
        return [0.0] * count
    return [duration * (i + 0.5) / count for i in range(count)]


def _collect_numbered_frames(out_dir: Path, count: int) -> list[Path]:
    paths: list[Path] = []
    for i in range(count):
        out = out_dir / f"f{i:02d}.jpg"
        if out.is_file() and out.stat().st_size > 0:
            paths.append(out)
    return paths


def _extract_frames_single_pass(
    ffmpeg: str,
    source: Path,
    out_dir: Path,
    *,
    duration: float,
    count: int,
    scale_width: int,
) -> list[Path]:
    """Decode once: trim to first midpoint, then sample ``count`` frames at count/duration fps."""
    if duration <= 0:
        return []
    first = duration * 0.5 / count
    fps = count / duration
    # Keep a tiny tail pad so the last midpoint is still inside the trimmed window.
    window = max(duration - first + (duration / count) * 0.25, duration / count)
    pattern = str(out_dir / "f%02d.jpg")
    res = run_subprocess([
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", str(source),
        "-vf", (
            f"trim=start={first:.4f}:duration={window:.4f},setpts=PTS-STARTPTS,"
            f"fps={fps:.10f},scale={scale_width}:-2"
        ),
        "-frames:v", str(count),
        "-q:v", "3",
        "-start_number", "0",
        pattern,
    ], timeout=180)
    if res.returncode != 0:
        return []
    return _collect_numbered_frames(out_dir, count)


def _extract_one_frame_at(
    ffmpeg: str,
    source: Path,
    ts: float,
    out: Path,
    scale_width: int,
) -> Path | None:
    res = run_subprocess([
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-ss", f"{ts:.3f}", "-i", str(source),
        "-frames:v", "1", "-q:v", "3", "-vf", f"scale={scale_width}:-2", str(out),
    ], timeout=120)
    if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
        return out
    return None


def _extract_frames_parallel(
    ffmpeg: str,
    source: Path,
    out_dir: Path,
    timestamps: list[float],
    scale_width: int,
) -> list[Path]:
    """Seek each midpoint concurrently (exact legacy timestamps; used as fallback)."""
    workers = max(1, min(len(timestamps), 8))
    found: dict[int, Path] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                _extract_one_frame_at,
                ffmpeg,
                source,
                ts,
                out_dir / f"f{i:02d}.jpg",
                scale_width,
            ): i
            for i, ts in enumerate(timestamps)
        }
        for fut in as_completed(futures):
            idx = futures[fut]
            path = fut.result()
            if path is not None:
                found[idx] = path
    return [found[i] for i in range(len(timestamps)) if i in found]


def extract_frames(
    source: Path,
    out_dir: Path,
    *,
    count: int = 8,
    opening_seconds: float = 0.0,
    scale_width: int = 768,
) -> list[Path]:
    """Extract evenly-spaced display-oriented JPEG frames (ported from Voice8 video_routes).

    Prefers a single FFmpeg decode pass; falls back to parallel seeks if the
    pass returns too few frames (keeps the original midpoint sampling contract).
    """
    info = probe_video(source)
    duration = float(info.get("duration") or 0)
    if opening_seconds > 0:
        duration = min(duration, opening_seconds)
    count = max(2, min(16, int(count)))
    timestamps = _frame_midpoint_timestamps(duration, count)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_tool("ffmpeg")
    paths = _extract_frames_single_pass(
        ffmpeg, source, out_dir, duration=duration, count=count, scale_width=scale_width,
    )
    if len(paths) < count:
        for leftover in out_dir.glob("f*.jpg"):
            leftover.unlink(missing_ok=True)
        paths = _extract_frames_parallel(ffmpeg, source, out_dir, timestamps, scale_width)

    if not paths:
        raise RuntimeError(f"แตกเฟรมไม่สำเร็จจาก {source}")
    return paths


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
        if length < seg_min:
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


def plan_varied_autocute_outputs(
    sources: list[dict[str, Any]],
    n_outputs: int,
    target_sec: float,
    seg_min: float = 1.2,
    seg_max: float = 1.8,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Prioritize many short shots and different sources within each output.

    Windows do not overlap within an output. Different outputs may reuse footage,
    but get separate seeded orders and windows. Use AutoCute maximum instead when
    footage must remain unique across the entire batch.
    """
    if not sources or n_outputs < 1 or not math.isfinite(target_sec) or target_sec <= 0:
        raise ValueError("ต้องมีวิดีโอ จำนวนเอาต์พุต และความยาวเป้าหมายที่ถูกต้อง")
    if not (math.isfinite(seg_min) and math.isfinite(seg_max) and 0.4 <= seg_min <= seg_max):
        raise ValueError("ความยาวช็อตต้องเป็น 0.4 <= seg_min <= seg_max")
    ids = [int(source["index"]) for source in sources]
    if len(ids) != len(set(ids)):
        raise ValueError("source index ต้องไม่ซ้ำกัน")
    durations = {int(source["index"]): float(source["seconds"]) for source in sources}
    if any(not math.isfinite(d) or d <= 0 for d in durations.values()):
        raise ValueError("ความยาววิดีโอต้นฉบับต้องเป็นจำนวนบวก")

    # The minimum comfortable shot length sets the highest practical shot count.
    desired_count = max(1, int(math.floor((target_sec + 1e-8) / seg_min)))
    shot_len = target_sec / desired_count
    if shot_len > seg_max:
        desired_count = max(1, int(math.ceil(target_sec / seg_max)))
        shot_len = target_sec / desired_count

    plans: list[dict[str, Any]] = []
    for output_index in range(n_outputs):
        rng = random.Random(seed + output_index * 104729)
        pools: dict[int, list[float]] = {}
        for source_id in ids:
            duration = durations[source_id]
            slot_count = int(math.floor((duration + 1e-8) / shot_len))
            free = max(0.0, duration - slot_count * shot_len)
            offset = rng.uniform(0.0, free) if slot_count else 0.0
            starts = [offset + i * shot_len for i in range(slot_count)]
            rng.shuffle(starts)
            pools[source_id] = starts
        order = ids[:]
        rng.shuffle(order)
        chosen: list[dict[str, Any]] = []
        while len(chosen) < desired_count and any(pools.values()):
            for source_id in order:
                if not pools[source_id]:
                    continue
                if chosen and source_id == chosen[-1]["src"] and any(
                    pools[other] for other in order if other != source_id
                ):
                    continue
                chosen.append({"src": source_id, "start": round(pools[source_id].pop(), 3), "len": round(shot_len, 3)})
                if len(chosen) == desired_count:
                    break
        seconds = round(sum(s["len"] for s in chosen), 3)
        plans.append({
            "segments": chosen,
            "seconds": seconds,
            "short": len(chosen) < desired_count,
            "distinct_source_count": len({s["src"] for s in chosen}),
        })
    return plans, {
        "strategy": "varied_per_output",
        "source_count": len(sources),
        "target_seconds": target_sec,
        "requested_shots_per_output": desired_count,
        "nominal_shot_seconds": round(shot_len, 3),
        "reuse_between_outputs_allowed": n_outputs > 1,
        "repeats_footage_within_output": False,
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
            or not 6 <= target_sec <= 90 or not 0.4 <= seg_min <= 8 or not seg_min <= seg_max <= 10):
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


def composite_green(
    src: Path,
    background: Path,
    out: Path,
    width: int,
    height: int,
    *,
    key_color: str = "#00FF00",
    similarity: float = 0.29,
    blend: float = 0.04,
    despill: float = 0.32,
    fps: int = 30,
) -> str:
    """Chroma-key green/blue screen video over image or video background (Voice8 autocut_green_routes.py)."""
    c = key_color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        raise ValueError("สี chroma key ต้องเป็น #RRGGBB")
    hex_key = "0x" + c.upper()
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    despill_type = "green" if (g > r and g > b) else ("blue" if (b > r and b > g) else None)

    info = probe_video(src)
    duration = float(info["duration"])
    bg_is_img = background.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    bg_args = ["-loop", "1"] if bg_is_img else ["-stream_loop", "-1"]

    sim = max(0.01, min(1.0, float(similarity)))
    bl = max(0.0, min(1.0, float(blend)))
    fg = (
        f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x00000000,"
        f"setsar=1,fps={fps},format=yuva420p,chromakey={hex_key}:{sim:.3f}:{bl:.3f}"
    )
    if despill_type and despill > 0:
        fg += f",despill=type={despill_type}:mix={max(0.0, min(1.0, float(despill))):.3f}"
    fg += "[fg]"
    bg = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps={fps},format=yuv420p[bg]"
    )
    fc = f"{bg};{fg};[bg][fg]overlay=0:0:eof_action=pass,format=yuv420p[v]"

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")
    ffmpeg = find_tool("ffmpeg")
    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                *bg_args, "-i", str(background), "-i", str(src),
                "-filter_complex", fc, "-map", "[v]", "-map", "1:a:0?",
                "-t", f"{max(0.2, duration):.3f}",
                *_video_encoder_args(enc), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(tmp),
            ], timeout=900)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                os.replace(tmp, out)
                return enc
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-800:]
        raise RuntimeError(f"ตัดฉากเขียวไม่สำเร็จ: {last_err}")
    finally:
        tmp.unlink(missing_ok=True)


def _video_encoder_args(enc: str) -> list[str]:
    if enc == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]


_XFADE_MAP = {
    "fade": "fade",
    "whip": "smoothleft",
    "zoom": "zoomin",
}

COLOR_LOOK_PRESETS: dict[str, dict[str, Any]] = {
    "standard": {
        "name": "มาตรฐาน (คมใสธรรมชาติ)",
        "filters": ["eq=contrast=1.04:saturation=1.08:brightness=0.01", "unsharp=3:3:0.35:3:3:0.0"],
    },
    "appetizing_warm": {
        "name": "อาหารฉ่ำอุ่น (Appetizing Warm)",
        "filters": [
            "eq=contrast=1.08:saturation=1.22:brightness=0.02",
            "colorbalance=rs=0.045:gs=0.01:bs=-0.035",
            "unsharp=3:3:0.45:3:3:0.0",
            "vignette=PI/6",
        ],
    },
    "viral_vivid": {
        "name": "สดเด้งป้ายยา (Viral Vivid)",
        "filters": [
            "eq=contrast=1.10:saturation=1.24:brightness=0.01",
            "unsharp=3:3:0.45:3:3:0.0",
            "vignette=PI/7",
        ],
    },
    "clean_beauty": {
        "name": "สกินแคร์คลีนสว่าง (Clean Beauty)",
        "filters": [
            "eq=contrast=1.03:saturation=1.06:brightness=0.04:gamma=1.04",
            "unsharp=3:3:0.25:3:3:0.0",
        ],
    },
    "tech_punch": {
        "name": "แก็ดเจ็ตคมจัด (Tech Punch)",
        "filters": [
            "eq=contrast=1.12:saturation=1.10:brightness=0.0",
            "colorbalance=rs=-0.025:gs=0.0:bs=0.04",
            "unsharp=5:5:0.55:3:3:0.0",
        ],
    },
    "film_moody": {
        "name": "ฟิล์มซีนีม่า (Film Moody)",
        "filters": [
            "eq=contrast=1.12:saturation=0.96:brightness=-0.01",
            "colorbalance=rs=0.03:gs=-0.01:bs=0.04:rh=0.03:bh=-0.03",
            "vignette=PI/5",
        ],
    },
}


def render_cut(
    paths: dict[int, Path],
    plan: dict[str, Any],
    out: Path,
    width: int,
    height: int,
    *,
    fps: int = 30,
    color_grade: bool = True,
    look: str = "standard",
    fit_mode: str = "smart_crop",
    reframe_cx: float = 0.5,
    reframe_cy: float = 0.5,
    motion: str = "none",
    punch_zoom: bool = False,
    transition: str = "cut",
    transition_sec: float = 0.22,
    video_tempo: float = 1.0,
    extra_vf: str = "",
    include_original_audio: bool = False,
) -> str:
    """One-pass FFmpeg cut + smart auto-reframe + Ken Burns/Impact Punch-Zoom, xfade transitions & cinematic looks."""
    segs = plan.get("segments") or []
    if not segs:
        raise ValueError("ไม่มีฉากให้ตัดต่อ")

    width = width - (width % 2)
    height = height - (height % 2)
    tempo = max(0.84, min(1.18, float(video_tempo)))
    tr_key = (transition or "cut").strip().lower()
    use_xfade = tr_key in _XFADE_MAP and len(segs) > 1
    td = max(0.12, min(0.45, float(transition_sec))) if use_xfade else 0.0
    motion_key = (motion or "none").strip().lower()
    use_kenburns = motion_key in {"kenburns", "dynamic"}
    use_punch = bool(punch_zoom) or (motion_key == "dynamic")
    look_key = (look or "standard").strip().lower()
    look_filters = (COLOR_LOOK_PRESETS.get(look_key) or COLOR_LOOK_PRESETS["standard"])["filters"]
    fit = (fit_mode or "smart_crop").strip().lower()

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")

    # Probe source durations to safely pad segment trims for xfade overlap
    source_info = {idx: probe_video(p) for idx, p in paths.items()} if include_original_audio else {}
    if include_original_audio and not any(info.get("has_audio") for info in source_info.values()):
        raise ValueError("ไม่มีแทร็กเสียงต้นฉบับในวิดีโอที่เลือก")
    src_durs: dict[int, float] = {
        idx: float(source_info[idx]["duration"]) if source_info else media_duration(p)
        for idx, p in paths.items()
    }

    ffmpeg = find_tool("ffmpeg")
    args: list[str] = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    eff_durs: list[float] = []
    for j, s in enumerate(segs):
        src_i = int(s["src"])
        st = float(s["start"])
        seg_len = float(s["len"])
        pad_tail = (td * tempo) if (use_xfade and j + 1 < len(segs)) else 0.0
        avail = max(0.4, src_durs.get(src_i, st + seg_len + pad_tail) - st)
        raw_len = min(avail, seg_len + pad_tail)
        args += ["-ss", f"{st:.3f}", "-t", f"{raw_len:.3f}", "-i", str(paths[src_i])]
        eff_durs.append(max(0.35, raw_len / tempo))

    parts: list[str] = []
    rcx = max(0.15, min(0.85, float(reframe_cx)))
    rcy = max(0.15, min(0.85, float(reframe_cy)))

    for j, s in enumerate(segs):
        seg_cx = max(0.15, min(0.85, float(s.get("cx", rcx))))
        seg_cy = max(0.15, min(0.85, float(s.get("cy", rcy))))
        zoom = float(s.get("zoom") or 1.0)
        n_frames = max(2, int(round(eff_durs[j] * fps)))

        if fit == "blur_pad":
            # Voice8-style blurred background pillarbox/letterbox for cross-aspect preservation
            pre = f"[{j}:v]"
            if abs(tempo - 1.0) > 1e-3:
                pre += f"setpts=PTS/{tempo:.5f},"
            parts.append(
                f"{pre}fps={fps},split=2[bg_in{j}][fg_in{j}];"
                f"[bg_in{j}]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},boxblur=24:2[bg_b{j}];"
                f"[fg_in{j}]scale={width}:{height}:force_original_aspect_ratio=decrease[fg_s{j}];"
                f"[bg_b{j}][fg_s{j}]overlay=(W-w)/2:(H-h)/2[base{j}]"
            )
            src_label = f"[base{j}]"
            chain: list[str] = []
        else:
            src_label = f"[{j}:v]"
            crop_x = f"'max(0,min(iw-{width},iw*{rcx:.4f}-{width}/2))'" if fit == "smart_crop" else f"(iw-{width})/2"
            crop_y = f"'max(0,min(ih-{height},ih*{rcy:.4f}-{height}/2))'" if fit == "smart_crop" else f"(ih-{height})/2"
            chain = []
            if abs(tempo - 1.0) > 1e-3:
                chain.append(f"setpts=PTS/{tempo:.5f}")
            chain.extend([
                f"scale={width}:{height}:force_original_aspect_ratio=increase",
                f"crop=w={width}:h={height}:x={crop_x}:y={crop_y}",
                f"fps={fps}",
            ])

        if use_kenburns or use_punch:
            # Smooth Ken Burns drift + optional snappy 180ms Impact Punch-Zoom settle on cut beats!
            z0 = max(1.0, zoom)
            z1 = min(1.26, z0 + 0.055)
            drift_expr = (
                f"({z1:.3f}-{(z1 - z0):.4f}*min(1,on/{n_frames}))"
                if (j % 2 == 1 and z0 > 1.04)
                else f"({z0:.3f}+{(z1 - z0):.4f}*min(1,on/{n_frames}))"
            )
            if use_punch and j >= 1:
                punch_f = max(4, round(fps * 0.20))
                z_expr = f"min(1.32,{drift_expr}+0.12*pow(max(0,1-on/{punch_f}),2))"
            elif use_kenburns:
                z_expr = drift_expr
            else:
                z_expr = f"{z0:.3f}"
            x_expr = f"max(0,min(iw-iw/zoom,iw*{seg_cx:.3f}-(iw/zoom)/2))"
            y_expr = f"max(0,min(ih-ih/zoom,ih*{seg_cy:.3f}-(ih/zoom)/2))"
            chain.append(f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d=1:s={width}x{height}:fps={fps}")
        elif zoom > 1.005:
            cw = max(64, int(round(width / zoom)) // 2 * 2)
            ch = max(64, int(round(height / zoom)) // 2 * 2)
            x = max(0, min(width - cw, int(round(width * seg_cx - cw / 2))))
            y = max(0, min(height - ch, int(round(height * seg_cy - ch / 2))))
            chain.append(f"crop={cw}:{ch}:{x}:{y}")
            chain.append(f"scale={width}:{height}:flags=lanczos")

        if extra_vf.strip():
            chain.append(extra_vf.strip())
        elif color_grade:
            chain.extend(look_filters)
        # Enforce each shot's frame budget after fps conversion. Otherwise a
        # rounded seek can add one frame at each cut and drift from the plan.
        chain.extend([f"trim=end_frame={n_frames}", "setsar=1", "format=yuv420p", "setpts=PTS-STARTPTS"])
        if use_xfade:
            chain.append("settb=AVTB")
        parts.append(f"{src_label}" + ",".join(chain) + f"[v{j}]")

        if include_original_audio:
            if source_info[int(s["src"])].get("has_audio"):
                audio_chain = f"[{j}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
                if abs(tempo - 1.0) > 1e-3:
                    audio_chain += f",atempo={tempo:.5f}"
            else:
                audio_chain = "anullsrc=r=48000:cl=stereo"
            fade = min(0.025, eff_durs[j] / 4.0)
            parts.append(
                f"{audio_chain},apad,atrim=duration={eff_durs[j]:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={fade:.3f},"
                f"afade=t=out:st={max(0.0, eff_durs[j] - fade):.3f}:d={fade:.3f}[a{j}]"
            )

    if use_xfade:
        xf_name = _XFADE_MAP[tr_key]
        cur_label = "[v0]"
        acc = eff_durs[0]
        for j in range(1, len(segs)):
            offset = max(0.05, round(acc - td, 3))
            nxt_label = "[out]" if j == len(segs) - 1 else f"[xf{j}]"
            parts.append(f"{cur_label}[v{j}]xfade=transition={xf_name}:duration={td:.3f}:offset={offset:.3f}{nxt_label}")
            cur_label = nxt_label
            acc = offset + eff_durs[j]
        if include_original_audio:
            current_audio = "[a0]"
            for j in range(1, len(segs)):
                next_audio = "[aout]" if j == len(segs) - 1 else f"[ax{j}]"
                parts.append(f"{current_audio}[a{j}]acrossfade=d={td:.3f}{next_audio}")
                current_audio = next_audio
        fc = ";".join(parts)
    else:
        parts.append("".join(f"[v{j}]" for j in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[out]")
        if include_original_audio:
            parts.append("".join(f"[a{j}]" for j in range(len(segs))) + f"concat=n={len(segs)}:v=0:a=1[aout]")
        fc = ";".join(parts)

    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            audio_args = ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"] if include_original_audio else ["-an"]
            res = run_subprocess([
                *args, "-filter_complex_threads", "1", "-filter_complex", fc, "-map", "[out]", *audio_args,
                *_video_encoder_args(enc), "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(tmp),
            ], timeout=900)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                os.replace(tmp, out)
                return enc
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-1500:]
        raise RuntimeError(f"ตัดต่อคลิปไม่สำเร็จ: {last_err}")
    finally:
        tmp.unlink(missing_ok=True)


def compute_autofit_pacing(
    source_duration: float,
    raw_voice_duration: float,
    requested_voice_speed: float = 1.0,
    *,
    enabled: bool = True,
    tail_pad_sec: float = 0.35,
) -> dict[str, Any]:
    """Compute natural voice_speed & video_tempo adjustments so audio & video end together without ugly loops."""
    req_speed = max(0.5, min(2.0, float(requested_voice_speed)))
    src_dur = max(1.0, float(source_duration))
    pad = max(0.0, float(tail_pad_sec))
    expected_voice = max(0.5, float(raw_voice_duration) / req_speed + pad)

    if not enabled:
        return {
            "enabled": False,
            "strategy": "disabled",
            "effective_voice_speed": round(req_speed, 4),
            "video_tempo": 1.0,
            "needs_script_tighten": False,
            "ratio": round(expected_voice / src_dur, 3),
        }

    ratio = expected_voice / src_dur
    # Sweet spot: already fits naturally within [0.94, 1.02] of clip length
    if 0.94 <= ratio <= 1.02:
        return {
            "enabled": True,
            "strategy": "natural_fit",
            "effective_voice_speed": round(req_speed, 4),
            "video_tempo": 1.0,
            "needs_script_tighten": False,
            "ratio": round(ratio, 3),
        }

    # Voice is longer than video: gently nudge voice_speed up (max 1.12) + slow video subtly (min 0.86)
    if ratio > 1.02:
        max_natural_voice = min(1.14, max(req_speed, 1.12))
        speed_boost = min(max_natural_voice, req_speed * min(1.10, ratio * 1.01))
        rem_voice = raw_voice_duration / speed_boost + pad + 0.12
        rem_ratio = rem_voice / src_dur
        if rem_ratio <= 1.00:
            return {
                "enabled": True,
                "strategy": "voice_speed_fit",
                "effective_voice_speed": round(speed_boost, 4),
                "video_tempo": 1.0,
                "needs_script_tighten": False,
                "ratio": round(ratio, 3),
            }
        # Also apply subtle video slow-down down to 0.86x (imperceptible on product shots)
        video_tempo = max(0.86, round(1.0 / (rem_ratio * 1.02), 4))
        still_over = (raw_voice_duration / src_dur) > 1.22 or rem_voice > (src_dur / video_tempo)
        return {
            "enabled": True,
            "strategy": "voice_plus_video_fit" if not still_over else "tighten_recommended",
            "effective_voice_speed": round(speed_boost, 4),
            "video_tempo": video_tempo,
            "needs_script_tighten": still_over,
            "ratio": round(ratio, 3),
        }

    # Voice is slightly shorter than video (0.80..0.94): gently speed up video (up to 1.12x) to preserve ending payoff
    video_tempo = min(1.12, round(1.0 / max(0.86, ratio), 4))
    return {
        "enabled": True,
        "strategy": "video_tempo_preserve_ending",
        "effective_voice_speed": round(req_speed, 4),
        "video_tempo": video_tempo,
        "needs_script_tighten": False,
        "ratio": round(ratio, 3),
    }


def master_voice_wav(raw_wav: Path, out_wav: Path, *, tail_pad_sec: float = 0.35) -> float:
    """Clean & loudness-normalize TTS WAV to broadcast-friendly -15 LUFS with gentle tail breath."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_wav.with_name(f".{out_wav.stem}.{uuid.uuid4().hex[:8]}.wav")
    ffmpeg = find_tool("ffmpeg")
    af = (
        f"highpass=f=75,"
        f"loudnorm=I=-15:TP=-1.5:LRA=9,"
        f"apad=pad_dur={max(0.0, float(tail_pad_sec)):.2f}"
    )
    try:
        res = run_subprocess([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(raw_wav),
            "-af", af,
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(tmp),
        ], timeout=180)
        if res.returncode != 0 or not tmp.is_file():
            # Fallback: copy raw WAV untouched
            shutil.copyfile(raw_wav, out_wav)
        else:
            os.replace(tmp, out_wav)
    finally:
        tmp.unlink(missing_ok=True)
    return round(media_duration(out_wav), 3)


def mux_video_and_audio(
    source_video: Path,
    voice_wav: Path,
    output_mp4: Path,
    *,
    mode: str = "replace",
    original_volume: float = 0.15,
) -> dict[str, Any]:
    """Combine video with narration WAV (Voice8 video_routes._mux_files_locked)."""
    info = probe_video(source_video)
    has_audio = bool(info.get("has_audio"))
    voice_seconds = media_duration(voice_wav)
    video_seconds = float(info.get("duration") or 0)
    if voice_seconds <= 0:
        raise RuntimeError("ไฟล์เสียงพากย์ไม่มีความยาว")

    effective_mode = "mix" if mode == "mix" and has_audio else "replace"
    loops = voice_seconds > video_seconds + 0.3
    fit = "loop" if loops else ("trim" if voice_seconds < video_seconds - 0.3 else "exact")

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_mp4.with_name(f".{output_mp4.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")

    ffmpeg = find_tool("ffmpeg")
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    if loops:
        args += ["-stream_loop", "-1"]
    args += ["-i", str(source_video), "-i", str(voice_wav)]

    if effective_mode == "mix":
        vol = max(0.0, min(1.0, float(original_volume)))
        args += [
            "-filter_complex",
            f"[0:a]volume={vol}[bg];[bg][1:a]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.98:level=false:latency=true[a]",
            "-map", "0:v:0", "-map", "[a]",
        ]
    else:
        args += ["-map", "0:v:0", "-map", "1:a:0"]

    args += [
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-t", f"{max(0.5, voice_seconds):.3f}",
        "-movflags", "+faststart", str(tmp),
    ]
    try:
        res = run_subprocess(args, timeout=600)
        if res.returncode != 0 or not tmp.is_file():
            tail = (res.stderr or b"").decode("utf-8", "replace")[-500:]
            raise RuntimeError(f"รวมเสียงกับวิดีโอไม่สำเร็จ: {tail}")
        probed = probe_video(tmp)
        os.replace(tmp, output_mp4)
    finally:
        tmp.unlink(missing_ok=True)

    return {
        "mode": effective_mode,
        "fit": fit,
        "voice_seconds": round(voice_seconds, 2),
        "source_seconds": round(video_seconds, 2),
        "duration": probed.get("duration"),
        "width": probed.get("width"),
        "height": probed.get("height"),
        "size": output_mp4.stat().st_size,
    }
