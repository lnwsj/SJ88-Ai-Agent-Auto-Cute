"""Opening cover renderer (54 presets + per-line custom) and the JPEG preview / thumbnail."""
from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any

from .ass_common import _ass_color, _selected_cover_top, _text_width_em
from .layout import clean_cover_lines, resolve_cover_duration, sanitize_cover_custom
from .overlays import append_watermark_ass
from .registry import _V5_RENDER_TEMPLATES, ALL_COVER_STYLES
from .shapes import _box, _pill_band, _slanted_band
from .templates_classic import (
    _CLASSIC_GRAPHICS, _REVIEW_CENTERS, _REVIEW_FONT_SIZES, _REVIEW_OUTLINES,
    _REVIEW_PILL_TEXT_WIDTH, _REVIEW_TEXT_WIDTHS, COVER_PRESETS, REVIEW_STYLE,
)


def append_opening_cover_ass(
    ass_path: Path,
    *,
    width: int,
    height: int,
    duration: float,
    lines: list[str],
    style: str = "quality_red_ticket",
    font: str = "Bai Jamjuree",
    position: str = "top",
    duration_sec: float = 3.0,
    duration_mode: str = "intro_3s",
    subtitle_position: int = 84,
    adaptive_layout: dict[str, Any] | None = None,
    cover_custom: list[dict[str, Any]] | dict[str, Any] | None = None,
    animate: bool = True,
    text_anim: str = "slide_alt",
    anim_speed: str = "normal",
    enter_anim: bool = False,
) -> dict[str, Any]:
    """Append Voice8 opening cover graphics + styled Thai lines with synchronized enter/exit motion."""
    from ..text_anim import build_animated_dialogues, normalize_text_anim

    if style not in ALL_COVER_STYLES:
        raise ValueError(f"ไม่พบแบบปก {style!r}")
    custom_lines = sanitize_cover_custom(cover_custom)
    limit = 3 if (custom_lines or style == REVIEW_STYLE or style in _V5_RENDER_TEMPLATES) else 2
    cleaned = clean_cover_lines(lines, limit)
    end_sec = resolve_cover_duration(duration, duration_mode=duration_mode, custom_sec=duration_sec)
    if not cleaned or end_sec <= 0:
        return {"status": "unavailable", "style": style, "lines": []}

    scale_mult = float((adaptive_layout or {}).get("scale_factor") or 1.0)
    scale_mult = max(0.65, min(1.0, scale_mult))
    explicit_top_pct = (adaptive_layout or {}).get("top_percent")

    eff_anim = "none" if not animate else normalize_text_anim(text_anim, fallback="slide_alt")
    allow_exit = (duration_mode != "full") or (eff_anim not in {"pop", "none"})
    rows: list[str] = []

    def add_anim(
        layer: int,
        x: int,
        y: int,
        align: int,
        tags: str,
        text: str,
        *,
        item_index: int = 0,
        is_shape: bool = False,
        override_preset: str | None = None,
    ) -> None:
        rows.extend(
            build_animated_dialogues(
                layer=layer,
                start=0.0,
                end=end_sec,
                x=x,
                y=y,
                align=align,
                width=width,
                height=height,
                base_tags=tags,
                enter_text=text,
                preset=(override_preset or eff_anim),
                role="cover",
                item_index=item_index,
                speed=anim_speed,
                is_shape=is_shape,
                allow_enter=enter_anim,
                allow_exit=allow_exit,
            )
        )

    def draw_shape(
        color: str,
        points,
        x: int,
        y: int,
        factor: float,
        layer: int = 1,
        opacity: int = 100,
        *,
        item_index: int = 0,
        override_preset: str | None = None,
    ) -> None:
        if opacity <= 0:
            return
        coords = [f"{round(px * factor)} {round(py * factor)}" for px, py in points]
        alpha = rf"\1a&H{round(255 * (100 - opacity) / 100):02X}&" if opacity < 100 else ""
        add_anim(
            layer, x, y, 7,
            rf"\bord0\shad0\1c{_ass_color(color)}{alpha}\p1",
            f"m {coords[0]} l {' '.join(coords[1:])}",
            item_index=item_index,
            is_shape=True,
            override_preset=override_preset,
        )

    if custom_lines:
        # Per-line custom cover renderer (Voice8 V5_AUTO_CUSTOM_COVERS)
        scale = min(width * 0.90 / 456, height * 0.24 / 208) * scale_mult
        left = round((width - 456 * scale) / 2)
        block = 208 * scale
        top = height * float(explicit_top_pct) / 100.0 if explicit_top_pct is not None else (
            _selected_cover_top(position if position in {"top", "center", "bottom"} else None, height, block) or height * 0.05
        )
        top = round(max(height * 0.03, min(top, height * 0.95 - block)))
        band_rects = ((10, 4, 446, 70), (14, 76, 442, 141), (20, 147, 436, 203))
        band_centers = (37, 108, 175)
        for i, line in enumerate(cleaned):
            spec = custom_lines[min(i, len(custom_lines) - 1)]
            band_pts = _pill_band(*band_rects[i]) if i == 2 else _slanted_band(*band_rects[i])
            draw_shape("#141414", [(px, py + 5) for px, py in band_pts], left, top, scale, layer=1, opacity=45, item_index=i)
            draw_shape(spec["background"], band_pts, left, top, scale, layer=1, item_index=i)
            x = width // 2
            y = top + round(band_centers[i] * scale)
            size = max(16, round(min(spec["size"], 384 / _text_width_em(line)) * scale))
            border = max(0, round(spec["outline_width"] * scale))
            tags = (
                rf"\fn{font}\fs{size}\b1\shad0"
                rf"\bord{border}\1c{_ass_color(spec['color'])}\3c{_ass_color(spec['outline'])}"
            )
            add_anim(3, x, y, 5, tags, line, item_index=i)
    elif style in _V5_RENDER_TEMPLATES:
        preset = _V5_RENDER_TEMPLATES[style]
        scale = min(width * 0.90 / 456, height * 0.24 / 208) * scale_mult
        left = round((width - 456 * scale) / 2)
        block = 208 * scale
        if explicit_top_pct is not None:
            top = height * float(explicit_top_pct) / 100.0
        else:
            top = _selected_cover_top(position if position in {"top", "center", "bottom"} else None, height, block)
        if top is None:
            caption_y = height * subtitle_position / 100
            gap = height * 0.07
            top = height * (0.05 if preset.get("placement") == "top" else 0.42)
            if top - gap <= caption_y <= top + block + gap:
                above = caption_y - gap - block
                top = above if above >= height * 0.04 else caption_y + gap
        top = round(max(height * 0.03, min(top, height * 0.95 - block)))

        if preset.get("frame"):
            thick = max(2, round(min(width, height) * 0.014))
            for rect in (_box(0, 0, width, thick), _box(0, height - thick, width, height),
                         _box(0, thick, thick, height - thick), _box(width - thick, thick, width, height - thick)):
                draw_shape(preset["frame"], rect, 0, 0, 1, override_preset=("pop" if animate else "none"))

        has_per_line_gfx = bool(preset.get("line_graphics"))
        for color, points in preset.get("graphics", ()):
            draw_shape(color, points, left, top, scale, item_index=0)
        for band_idx, band in enumerate(preset.get("line_graphics", ())[:len(cleaned)]):
            for color, points in band:
                draw_shape(color, points, left, top, scale, item_index=band_idx)

        colors = (*preset["colors"], preset.get("third_color", "#FFFFFF"))
        outer_outline = _ass_color(preset.get("outer_outline", "#151616"))
        for i, line in enumerate(cleaned):
            x = width // 2
            y = top + round(preset["line_centers"][i] * scale)
            size = max(16, round(min(preset["font_sizes"][i], 386 / _text_width_em(line)) * scale))
            border = max(1, round(preset["outline_widths"][i] * scale))
            idx_for_anim = i if has_per_line_gfx else 0
            tags = rf"\fn{font}\fs{size}\b1\i1\shad0\1c{_ass_color(colors[i])}"
            add_anim(2, x, y, 5, tags + rf"\bord{border + max(1, round(2.5 * scale))}\3c{outer_outline}", line, item_index=idx_for_anim)
            add_anim(3, x, y, 5, tags + rf"\bord{border}\3c{_ass_color(preset['outline'][i])}", line, item_index=idx_for_anim)
    else:
        preset = COVER_PRESETS[style]
        review = style == REVIEW_STYLE
        colors = (*preset["colors"], "#FFFFFF") if review else preset["colors"]
        scale = min(width * (0.90 if review else 0.84) / 456, height * 0.25 / 208) * scale_mult
        left = round((width - 456 * scale) / 2)
        if explicit_top_pct is not None:
            top = round(max(height * 0.03, min(height * float(explicit_top_pct) / 100.0, height * 0.95 - 208 * scale)))
        else:
            selected_top = _selected_cover_top(position if position in {"top", "center", "bottom"} else None, height, 208 * scale)
            top = round(selected_top if selected_top is not None else height * 0.05)

        for color, polygon in _CLASSIC_GRAPHICS[style]:
            draw_shape(color, polygon, left, top, scale, item_index=0)

        for idx, line in enumerate(cleaned, start=1 if review and len(cleaned) == 1 else 0):
            x = width // 2
            if review:
                tw = _text_width_em(line)
                w_limit = _REVIEW_PILL_TEXT_WIDTH if idx == 1 else _REVIEW_TEXT_WIDTHS[idx]
                fsize = min(_REVIEW_FONT_SIZES[idx], w_limit / tw)
                size = max(16, round(fsize * scale))
                y = top + round(_REVIEW_CENTERS[idx] * scale)
                outline = _REVIEW_OUTLINES[idx]
            else:
                visible = sum(not unicodedata.category(ch).startswith("M") for ch in line)
                size = max(16, round(min(49 if idx == 0 else 38, 390 / max(1, visible) / 0.75) * scale))
                y = top + round((62 if idx == 0 else 151) * scale)
                outline = 2.3
            add_anim(
                2, x, y, 5,
                rf"\fn{font}\fs{size}\b1\i{int(review)}"
                rf"\bord{max(1, round(outline * scale))}\shad0"
                rf"\1c{_ass_color(colors[idx])}\3c{_ass_color(preset['outline'][idx])}",
                line,
                item_index=0,
            )

    with ass_path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + "\n".join(rows) + "\n")

    return {
        "status": "applied",
        "style": "custom" if custom_lines else style,
        "style_name": "Custom Per-Line" if custom_lines else ALL_COVER_STYLES[style]["name"],
        "position": position,
        "scale_factor": scale_mult,
        "duration_mode": duration_mode,
        "duration_seconds": round(end_sec, 2),
        "animated": animate,
        "text_anim": eff_anim,
        "anim_speed": anim_speed,
        "custom": custom_lines or None,
        "lines": cleaned,
    }


def render_cover_preview_jpg(
    frame_jpg: Path,
    out_jpg: Path,
    *,
    width: int,
    height: int,
    lines: list[str],
    style: str,
    font: str,
    fonts_dir: Path,
    position: str = "top",
    adaptive_layout: dict[str, Any] | None = None,
    cover_custom: list[dict[str, Any]] | dict[str, Any] | None = None,
    watermark: str = "",
    platform: str = "clean",
) -> Path:
    """Render an instant JPEG preview / social thumbnail of the opening cover on a real video frame."""
    import tempfile
    from ..config import find_tool
    from ..media import run_subprocess

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cover_prev_") as tmpdir:
        ass = Path(tmpdir) / "preview.ass"
        ass.write_text(
            "\n".join([
                "[Script Info]", "ScriptType: v4.00+", "WrapStyle: 2", "ScaledBorderAndShadow: yes",
                f"PlayResX: {width}", f"PlayResY: {height}", "",
                "[V4+ Styles]",
                "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
                "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
                "Alignment,MarginL,MarginR,MarginV,Encoding",
                f"Style: Default,{font},48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,1,5,20,20,0,1",
                "", "[Events]",
                "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
            ]) + "\n",
            encoding="utf-8",
        )
        append_opening_cover_ass(
            ass, width=width, height=height, duration=3.0, lines=lines,
            style=style, font=font, position=position, adaptive_layout=adaptive_layout,
            cover_custom=cover_custom, animate=False,
        )
        if watermark:
            append_watermark_ass(ass, width=width, height=height, duration=3.0, text=watermark, font=font, platform=platform)

        ass_f = str(ass.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        fdir_f = str(fonts_dir.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},ass='{ass_f}':fontsdir='{fdir_f}'"
        res = run_subprocess([
            find_tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-filter_threads", "1", "-i", str(frame_jpg), "-vf", vf, "-frames:v", "1",
            "-threads:v", "1", "-q:v", "2", str(out_jpg),
        ], timeout=60)
        if res.returncode != 0 or not out_jpg.is_file():
            raise RuntimeError(f"สร้างภาพพรีวิวปกไม่สำเร็จ: {(res.stderr or b'').decode('utf-8', 'replace')[-300:]}")
    return out_jpg
