"""One-pass FFmpeg render: smart reframe, Ken Burns / punch-zoom, xfade transitions and looks."""
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

from ..config import find_tool

from .ffmpeg_tools import has_encoder, media_duration, probe_video, run_subprocess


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
    src_durs: dict[int, float] = {idx: media_duration(p) for idx, p in paths.items()}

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
        chain.extend(["setsar=1", "format=yuv420p", "setpts=PTS-STARTPTS"])
        if use_xfade:
            chain.append("settb=AVTB")
        parts.append(f"{src_label}" + ",".join(chain) + f"[v{j}]")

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
        fc = ";".join(parts)
    else:
        fc = ";".join(parts) + ";" + "".join(f"[v{j}]" for j in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[out]"

    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            res = run_subprocess([
                *args, "-filter_complex", fc, "-map", "[out]", "-an",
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
