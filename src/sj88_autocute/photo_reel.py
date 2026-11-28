"""Photo-to-Reel commercial builder, PNG Brand Logo overlay, and animated CTA End-Card."""
from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
from typing import Any
import uuid

from .config import VIDEO_SUFFIXES, find_tool
from .media import _video_encoder_args, has_encoder, media_duration, probe_video, run_subprocess
from .platform_safe import get_platform_profile

IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp"})

_XFADE_PHOTO_MAP = {
    "fade": "fade",
    "whip": "smoothleft",
    "zoom": "zoomin",
    "cut": "fade",
}


def discover_input_media(input_path: Path) -> tuple[list[Path], list[Path]]:
    """Return `(videos, images)` sorted from a file or directory."""
    p = Path(input_path)
    if p.is_file():
        suf = p.suffix.lower()
        if suf in VIDEO_SUFFIXES:
            return ([p], [])
        if suf in IMAGE_SUFFIXES:
            return ([], [p])
        raise ValueError(f"ไม่รองรับไฟล์ {p.name} — รองรับวิดีโอหรือภาพนิ่ง {sorted(VIDEO_SUFFIXES | IMAGE_SUFFIXES)}")
    if p.is_dir():
        videos = sorted(c for c in p.iterdir() if c.is_file() and c.suffix.lower() in VIDEO_SUFFIXES)
        images = sorted(c for c in p.iterdir() if c.is_file() and c.suffix.lower() in IMAGE_SUFFIXES)
        if not videos and not images:
            raise FileNotFoundError(f"ไม่พบไฟล์วิดีโอหรือภาพสินค้าใน {p}")
        return (videos, images)
    raise FileNotFoundError(f"ไม่พบอินพุต: {p}")


def render_photo_reel(
    images: list[Path],
    out_mp4: Path,
    width: int,
    height: int,
    *,
    total_duration: float = 12.0,
    fps: int = 30,
    transition: str = "fade",
    transition_sec: float = 0.35,
    color_grade: bool = True,
    fit_mode: str = "smart_crop",
) -> tuple[str, list[dict[str, Any]]]:
    """Turn 1..N product photos into a smooth 30fps Ken Burns 9:16 video with xfade transitions."""
    if not images:
        raise ValueError("ต้องมีภาพอย่างน้อย 1 รูปสำหรับโหมด Photo-to-Reel")

    width = width - (width % 2)
    height = height - (height % 2)
    n = len(images)
    total_dur = max(3.5, float(total_duration))
    tr_name = _XFADE_PHOTO_MAP.get((transition or "fade").strip().lower(), "fade")
    td = max(0.15, min(0.55, float(transition_sec))) if n > 1 else 0.0
    # Each photo clip lasts `(total_dur + (n-1)*td) / n` so xfade overlap yields exact `total_dur`
    per_dur = max(1.6, (total_dur + (n - 1) * td) / n)
    n_frames = max(10, int(round(per_dur * fps)))

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_name(f".{out_mp4.stem}.{uuid.uuid4().hex[:8]}.tmp.mp4")

    ffmpeg = find_tool("ffmpeg")
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    for img in images:
        args += ["-loop", "1", "-t", f"{per_dur:.3f}", "-i", str(img)]

    parts: list[str] = []
    segments_meta: list[dict[str, Any]] = []
    cursor = 0.0
    for j, img in enumerate(images):
        if fit_mode == "blur_pad":
            parts.append(
                f"[{j}:v]split=2[bg_in{j}][fg_in{j}];"
                f"[bg_in{j}]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},boxblur=24:2[bg_b{j}];"
                f"[fg_in{j}]scale={width}:{height}:force_original_aspect_ratio=decrease[fg_s{j}];"
                f"[bg_b{j}][fg_s{j}]overlay=(W-w)/2:(H-h)/2[base{j}]"
            )
            src_lbl = f"[base{j}]"
            chain: list[str] = []
        else:
            src_lbl = f"[{j}:v]"
            chain = [
                f"scale={width}:{height}:force_original_aspect_ratio=increase",
                f"crop={width}:{height}",
            ]

        # Alternate gentle zoom-in / zoom-out Ken Burns per product photo
        if j % 2 == 0:
            z_expr = f"1.00+0.09*min(1,on/{n_frames})"
        else:
            z_expr = f"1.09-0.09*min(1,on/{n_frames})"
        chain.append(
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d=1:s={width}x{height}:fps={fps}"
        )
        if color_grade:
            chain.append("eq=contrast=1.04:saturation=1.08:brightness=0.01")
            chain.append("unsharp=3:3:0.35:3:3:0.0")
        chain.extend(["setsar=1", "format=yuv420p", "setpts=PTS-STARTPTS"])
        if n > 1:
            chain.append("settb=AVTB")
        parts.append(f"{src_lbl}" + ",".join(chain) + f"[v{j}]")
        segments_meta.append({
            "src": j,
            "image": img.name,
            "start": round(cursor, 3),
            "len": round(per_dur - (td if j + 1 < n else 0.0), 3),
            "shot": f"photo_kenburns_{j + 1}",
        })
        cursor += per_dur - (td if j + 1 < n else 0.0)

    if n == 1:
        fc = parts[0].rsplit("[v0]", 1)[0] + "[out]"
    else:
        cur = "[v0]"
        acc = per_dur
        for j in range(1, n):
            offset = max(0.1, round(acc - td, 3))
            nxt = "[out]" if j == n - 1 else f"[xf{j}]"
            parts.append(f"{cur}[v{j}]xfade=transition={tr_name}:duration={td:.3f}:offset={offset:.3f}{nxt}")
            cur = nxt
            acc = offset + per_dur
        fc = ";".join(parts)

    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            res = run_subprocess([
                *args, "-filter_complex", fc, "-map", "[out]", "-an",
                *_video_encoder_args(enc), "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(tmp),
            ], timeout=600)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                os.replace(tmp, out_mp4)
                return enc, segments_meta
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-1000:]
        raise RuntimeError(f"สร้างคลิปจากภาพสินค้าไม่สำเร็จ: {last_err}")
    finally:
        tmp.unlink(missing_ok=True)


def overlay_brand_logo(
    src_mp4: Path,
    logo_path: Path,
    out_mp4: Path,
    *,
    width: int,
    height: int,
    position: str = "top_right",
    scale_ratio: float = 0.14,
    opacity: float = 0.90,
    platform: str = "clean",
) -> str:
    """Composite a transparent PNG/WebP brand logo cleanly in a platform-safe corner."""
    if not logo_path.is_file():
        raise FileNotFoundError(f"ไม่พบไฟล์โลโก้: {logo_path}")

    prof = get_platform_profile(platform)
    top_pad = round(height * (float(prof["top_min_percent"]) / 100.0))
    margin_x = round(width * 0.045)
    bottom_pad = round(height * (0.22 if platform != "clean" else 0.045))
    right_pad = round(width * (0.17 if (platform != "clean" and position == "bottom_right") else 0.045))

    logo_w = max(48, min(320, round(min(width, height) * max(0.06, min(0.28, float(scale_ratio)))) // 2 * 2))
    pos_key = (position or "top_right").strip().lower()
    pos_expr = {
        "top_left": (f"{margin_x}", f"{top_pad}"),
        "top_right": (f"W-w-{margin_x}", f"{top_pad}"),
        "bottom_left": (f"{margin_x}", f"H-h-{bottom_pad}"),
        "bottom_right": (f"W-w-{right_pad}", f"H-h-{bottom_pad}"),
    }.get(pos_key, (f"W-w-{margin_x}", f"{top_pad}"))

    alpha = max(0.2, min(1.0, float(opacity)))
    fc = (
        f"[1:v]scale={logo_w}:-1:flags=lanczos,format=rgba,"
        f"colorchannelmixer=aa={alpha:.2f}[lg];"
        f"[0:v][lg]overlay={pos_expr[0]}:{pos_expr[1]}:format=auto[v]"
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_name(f".{out_mp4.stem}.{uuid.uuid4().hex[:8]}.logo.mp4")
    ffmpeg = find_tool("ffmpeg")
    encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
    last_err = ""
    try:
        for enc in encoders:
            tmp.unlink(missing_ok=True)
            res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(src_mp4), "-i", str(logo_path),
                "-filter_complex", fc, "-map", "[v]", "-map", "0:a:0?",
                *_video_encoder_args(enc), "-pix_fmt", "yuv420p", "-c:a", "copy",
                "-movflags", "+faststart", str(tmp),
            ], timeout=600)
            if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                os.replace(tmp, out_mp4)
                return enc
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-600:]
        raise RuntimeError(f"ซ้อนโลโก้แบรนด์ไม่สำเร็จ: {last_err}")
    finally:
        tmp.unlink(missing_ok=True)


def _video_stream_duration(media: Path) -> float:
    """Duration of the first video stream in seconds (0.0 when unknown) — the audio track can outlast the picture."""
    try:
        res = run_subprocess([
            find_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
            "-of", "csv=p=0", str(media),
        ], timeout=30)
        value = float((res.stdout or b"").decode("utf-8", "replace").strip().splitlines()[0])
    except (ValueError, IndexError, OSError, RuntimeError):
        return 0.0
    return value if value > 0 else 0.0


def append_cta_end_card(
    src_mp4: Path,
    out_mp4: Path,
    *,
    cta_text: str,
    sub_text: str = "",
    duration_sec: float = 1.8,
    accent_bg: str = "#C81D25",
    font_family: str = "Bai Jamjuree",
    fonts_dir: Path,
    platform: str = "clean",
    text_anim: str = "slide_alt",
    anim_speed: str = "normal",
) -> dict[str, Any]:
    """Append a crisp animated CTA End-Card on a blurred hold of the final frame."""
    from .cover import _ass_color, _soft_box, _text_width_em
    from .text_anim import build_animated_dialogues, normalize_text_anim

    info = probe_video(src_mp4)
    width = int(info["width"]) // 2 * 2
    height = int(info["height"]) // 2 * 2
    fps = max(24, min(60, int(round(float(info.get("fps") or 30)))))
    src_dur = float(info["duration"])
    video_dur = _video_stream_duration(src_mp4) or src_dur  # seek inside the picture, not the longer audio track
    card_dur = max(0.8, min(4.0, float(duration_sec)))

    clean_cta = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(cta_text or "")).split()).strip()[:42]
    clean_sub = " ".join(re.sub(r"[{}\\\x00-\x1f\x7f]", " ", str(sub_text or "")).split()).strip()[:48]
    if not clean_cta:
        return {"applied": False}

    ffmpeg = find_tool("ffmpeg")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_mp4.with_name(f".{out_mp4.stem}.{uuid.uuid4().hex[:8]}.cta.mp4")

    with tempfile.TemporaryDirectory(prefix="end_card_") as tmpdir:
        td = Path(tmpdir)
        last_jpg = td / "last.jpg"
        # Grab final sharp frame (0.12 s before the last *video* frame)
        grab_t = max(0.0, video_dur - 0.12)
        run_subprocess([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-ss", f"{grab_t:.3f}", "-i", str(src_mp4), "-frames:v", "1", "-q:v", "2", str(last_jpg),
        ], timeout=60)
        if not last_jpg.is_file():
            raise RuntimeError("ดึงเฟรมท้ายสำหรับ CTA End-Card ไม่สำเร็จ")

        # Build ASS animated CTA badge centered in the platform-safe vertical middle
        ass = td / "cta.ass"
        cy = round(height * (0.46 if platform != "clean" else 0.50))
        cx = width // 2
        cta_fs = min(76, max(36, round((width * 0.72) / _text_width_em(clean_cta))))
        pill_w = min(round(width * 0.86), max(round(width * 0.56), round(_text_width_em(clean_cta) * cta_fs + cta_fs * 1.9)))
        pill_h = round(cta_fs * 1.85)
        left = cx - pill_w // 2
        top = cy - pill_h // 2
        pts = _soft_box(0, 0, pill_w, pill_h, min(pill_h // 2, 34))
        coords = [f"{round(px)} {round(py)}" for px, py in pts]
        shape_body = f"m {coords[0]} l {' '.join(coords[1:])}"
        eff_anim = normalize_text_anim(text_anim, fallback="slide_alt")

        rows = [
            "[Script Info]", "ScriptType: v4.00+", "WrapStyle: 2", "ScaledBorderAndShadow: yes",
            f"PlayResX: {width}", f"PlayResY: {height}", "",
            "[V4+ Styles]",
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
            "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
            "Alignment,MarginL,MarginR,MarginV,Encoding",
            f"Style: Default,{font_family},48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,1,5,20,20,0,1",
            "", "[Events]",
            "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
        ]
        rows.extend(build_animated_dialogues(
            layer=1, start=0.0, end=card_dur, x=left, y=top + 8, align=7,
            width=width, height=height, base_tags=r"\bord0\shad0\1c&H000000&\1a&H66&\p1",
            enter_text=shape_body, preset=eff_anim, role="cta", item_index=0, speed=anim_speed, is_shape=True,
        ))
        rows.extend(build_animated_dialogues(
            layer=2, start=0.0, end=card_dur, x=left, y=top, align=7,
            width=width, height=height, base_tags=rf"\bord0\shad0\1c{_ass_color(accent_bg)}\p1",
            enter_text=shape_body, preset=eff_anim, role="cta", item_index=0, speed=anim_speed, is_shape=True,
        ))
        rows.extend(build_animated_dialogues(
            layer=3, start=0.0, end=card_dur, x=cx, y=cy, align=5,
            width=width, height=height,
            base_tags=rf"\fn{font_family}\fs{cta_fs}\b1\bord3\shad0\1c&HFFFFFF&\3c&H141414&",
            enter_text=clean_cta, preset=eff_anim, role="cta", item_index=0, speed=anim_speed, is_shape=False,
        ))
        if clean_sub:
            sub_fs = min(44, max(26, round((width * 0.78) / _text_width_em(clean_sub))))
            rows.extend(build_animated_dialogues(
                layer=3, start=0.0, end=card_dur, x=cx, y=cy + pill_h // 2 + round(sub_fs * 1.15), align=5,
                width=width, height=height,
                base_tags=rf"\fn{font_family}\fs{sub_fs}\b1\bord2.5\shad0\1c&HFFE84D&\3c&H111111&",
                enter_text=clean_sub, preset=eff_anim, role="cta", item_index=1, speed=anim_speed, is_shape=False,
            ))
        ass.write_text("\n".join(rows) + "\n", encoding="utf-8")

        ass_f = str(ass.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        fdir_f = str(fonts_dir.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")

        # Render the end-card clip with dimmed blurred hold + silent stereo 48kHz audio, then concat cleanly
        card_mp4 = td / "card.mp4"
        encoders = ["h264_nvenc", "libx264"] if has_encoder("h264_nvenc") else ["libx264"]
        card_vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
            f"boxblur=16:2,eq=brightness=-0.16:saturation=0.85,ass='{ass_f}':fontsdir='{fdir_f}',"
            f"fps={fps},setsar=1,format=yuv420p"
        )
        last_err = ""
        built = False
        for enc in encoders:
            card_mp4.unlink(missing_ok=True)
            res = run_subprocess([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-loop", "1", "-t", f"{card_dur:.3f}", "-i", str(last_jpg),
                "-f", "lavfi", "-t", f"{card_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-vf", card_vf, "-map", "0:v:0", "-map", "1:a:0",
                *_video_encoder_args(enc), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                "-movflags", "+faststart", str(card_mp4),
            ], timeout=180)
            if res.returncode == 0 and card_mp4.is_file() and card_mp4.stat().st_size > 0:
                built = True
                break
            last_err = (res.stderr or b"").decode("utf-8", "replace")[-500:]
        if not built:
            raise RuntimeError(f"สร้าง CTA End-Card ไม่สำเร็จ: {last_err}")

        # Concatenate main video + CTA end-card cleanly
        try:
            for enc in encoders:
                tmp_out.unlink(missing_ok=True)
                res = run_subprocess([
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                    "-i", str(src_mp4), "-i", str(card_mp4),
                    "-filter_complex",
                    f"[0:v]fps={fps},setsar=1,format=yuv420p[v0];"
                    f"[1:v]fps={fps},setsar=1,format=yuv420p[v1];"
                    f"[0:a]aresample=48000,aformat=channel_layouts=stereo[a0];"
                    f"[1:a]aresample=48000,aformat=channel_layouts=stereo[a1];"
                    f"[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]",
                    "-map", "[v]", "-map", "[a]",
                    *_video_encoder_args(enc), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-movflags", "+faststart", str(tmp_out),
                ], timeout=600)
                if res.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 0:
                    os.replace(tmp_out, out_mp4)
                    return {
                        "applied": True,
                        "cta_text": clean_cta,
                        "sub_text": clean_sub,
                        "duration_seconds": round(card_dur, 2),
                        "total_duration": round(media_duration(out_mp4), 2),
                    }
                last_err = (res.stderr or b"").decode("utf-8", "replace")[-500:]
            raise RuntimeError(f"ต่อ CTA End-Card ไม่สำเร็จ: {last_err}")
        finally:
            tmp_out.unlink(missing_ok=True)
