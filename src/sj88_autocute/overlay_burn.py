"""Shared ASS overlay composition + burn path used by render / restyle / patch."""
from __future__ import annotations

from pathlib import Path
import hashlib
import shutil
from typing import Any

from PIL import Image, ImageOps

from .media import probe_video
from .config import ApiKeyRing
from .cover import (
    append_basket_cta_ass,
    append_opening_cover_ass,
    append_progress_bar_ass,
    append_visual_callouts_ass,
    append_watermark_ass,
    choose_adaptive_cover_layout,
    choose_callout_top_percent,
    render_cover_preview_jpg,
    resolve_cover_duration,
)
from .photo_reel import append_cta_end_card, overlay_brand_logo
from .platform_safe import get_platform_profile
from .subtitles import build_cues, burn_ass_to_mp4, write_ass, write_srt
from .translator import translate_cues_bilingual


def _trim_transparent_art(image: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Trim empty alpha margins while retaining a small transparent safety border."""
    art = image.convert("RGBA")
    alpha_mask = art.getchannel("A").point(lambda value: 255 if value > 12 else 0)
    bounds = alpha_mask.getbbox()
    if bounds is None:
        return art, (0, 0, art.width, art.height)
    left, top, right, bottom = bounds
    padding = max(2, int(round(max(right - left, bottom - top) * 0.015)))
    padded_bounds = (
        max(0, left - padding),
        max(0, top - padding),
        min(art.width, right + padding),
        min(art.height, bottom + padding),
    )
    return art.crop(padded_bounds), padded_bounds


def render_overlays_and_burn(
    *,
    muxed_mp4: Path,
    final_mp4: Path,
    ass_path: Path,
    srt_path: Path,
    width: int,
    height: int,
    final_duration: float,
    display_script: str,
    tts_script: str,
    anchors: list[tuple[float, float, str]],
    opening_frames: list[Path],
    product_boxes: list[dict[str, Any]],
    cover_lines: list[str],
    raw_callouts: list[dict[str, Any]],
    enable_subtitles: bool,
    sub_style: str,
    sub_position: int,
    font_size: int,
    wordsub: bool,
    bilingual_sub: str,
    highlight_keywords: str | list[str] | None = "auto",
    key_ring: ApiKeyRing | None,
    enable_cover: bool,
    cover_style: str,
    cover_position: str,
    cover_duration: float,
    cover_duration_mode: str,
    cover_custom: list[dict[str, Any]] | None,
    enable_callouts: bool,
    callout_bg: str,
    watermark: str,
    logo_path: Path | None,
    logo_pos: str,
    logo_scale: float,
    end_card: str,
    end_card_sub: str,
    end_card_sec: float,
    platform: str,
    animate_overlays: bool,
    text_anim: str = "slide_alt",
    sub_anim: str = "",
    anim_speed: str = "normal",
    progress_bar: bool = False,
    basket_cta: str = "",
    reaction_icons: bool = False,
    font_family: str,
    fonts_dir: Path,
    font_ttf: Path | None,
    thumbnail_path: Path | None = None,
    cover_art_path: Path | None = None,
    cover_text_hash: str = "",
) -> tuple[str, dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], str | None, dict[str, Any]]:
    """Shared ASS + Bilingual + Keyword Highlight + Logo + CTA End-Card + Thumbnail + NVENC/x264 burn path."""
    cues: list[dict[str, Any]] = []
    if enable_subtitles and display_script.strip():
        eff_fs = font_size if font_size > 0 else max(44, int(round(min(width, height) * 0.095)))
        max_chars = max(8, int((width * 0.84) / (eff_fs * 0.56)))
        cues = build_cues(display_script, anchors, max_chars, wordsub=wordsub, tts_script=tts_script)
        if bilingual_sub and bilingual_sub.strip() and cues:
            cues = translate_cues_bilingual(cues, target_lang=bilingual_sub.strip().lower(), key_ring=key_ring)
        write_srt(cues, srt_path)

    sub_meta = write_ass(
        cues,
        ass_path,
        width=width,
        height=height,
        style_id=sub_style,
        position_percent=sub_position,
        font_size=font_size,
        font_family=font_family,
        font_ttf=font_ttf,
        platform=platform,
        animate=animate_overlays,
        text_anim=(sub_anim or text_anim),
        anim_speed=anim_speed,
        highlight_keywords=highlight_keywords,
        reaction_icons=reaction_icons,
    )

    placement_info = choose_adaptive_cover_layout(
        opening_frames,
        width,
        height,
        requested_position=cover_position,
        subtitle_position=sub_position,
        subtitles_enabled=enable_subtitles,
        product_boxes=product_boxes,
        platform=platform,
    )

    eff_cover_dur = resolve_cover_duration(final_duration, duration_mode=cover_duration_mode, custom_sec=cover_duration)
    cover_art = Path(cover_art_path) if cover_art_path else None
    if enable_cover and cover_art and not cover_art.is_file():
        raise FileNotFoundError(f"ไม่พบภาพปกที่ระบุ: {cover_art}")
    cover_receipt: dict[str, Any] = {"status": "disabled"}
    if enable_cover and cover_art:
        with cover_art.open("rb") as art_file:
            art_sha256 = hashlib.sha256(art_file.read()).hexdigest()
        with Image.open(cover_art) as art_image:
            art_width, art_height = art_image.size
            trimmed_art, alpha_bounds = _trim_transparent_art(art_image)
        display_probe = probe_video(muxed_mp4)
        cover_receipt = {
            "status": "applied",
            "mode": "top_overlay_image_art",
            "art_path": str(cover_art.resolve()),
            "art_sha256": art_sha256,
            "art_width": art_width,
            "art_height": art_height,
            "duration_sec": round(eff_cover_dur, 3),
            "display_width": int(display_probe["width"]),
            "display_height": int(display_probe["height"]),
            "overlay_max_width_percent": 82.0,
            "overlay_max_height_percent": 22.0,
            "overlay_top_margin_percent": 3.5,
            "visible_art_width": trimmed_art.width,
            "visible_art_height": trimmed_art.height,
            "alpha_content_bounds": list(alpha_bounds),
        }
        if cover_text_hash:
            cover_receipt["text_sha256"] = str(cover_text_hash)
    elif enable_cover and cover_lines:
        cover_receipt = append_opening_cover_ass(
            ass_path,
            width=width,
            height=height,
            duration=final_duration,
            lines=cover_lines,
            style=cover_style,
            font=font_family,
            position=placement_info["position"],
            duration_sec=cover_duration,
            duration_mode=cover_duration_mode,
            subtitle_position=sub_position,
            adaptive_layout=placement_info,
            cover_custom=cover_custom,
            animate=animate_overlays,
            text_anim=text_anim,
            anim_speed=anim_speed,
        )
        cover_receipt["placement"] = placement_info

    callouts_applied: list[dict[str, Any]] = []
    png_callouts: list[dict[str, Any]] = []
    if any(c.get("art_path") for c in raw_callouts) and (not enable_callouts or cover_duration_mode == "full"):
        raise ValueError("ไม่สามารถแสดงภาพข้อความ PNG เมื่อปิด callouts หรือใช้ปกเต็มคลิป")
    if enable_callouts and raw_callouts and cover_duration_mode != "full":
        bounded = []
        for c in raw_callouts:
            if "art_path" in c and not c.get("art_path"):
                raise ValueError("เมื่อระบุ art_path ต้องเป็นพาธภาพ PNG ที่ไม่ว่าง")
            st = max(eff_cover_dur + 0.15, float(c.get("start", 0)))
            en = min(final_duration - 0.25, float(c.get("end", 0)))
            if en - st >= 0.85:
                bounded.append({"start": st, "end": en, "text": c.get("text", ""), "art_path": c.get("art_path")})
            elif c.get("art_path"):
                raise ValueError("ช่วงเวลาภาพข้อความต้องยาวอย่างน้อย 0.85 วินาทีหลังหักช่วงปกและท้ายคลิป")
        callout_top = choose_callout_top_percent(
            placement_info.get("protected_boxes"),
            subtitle_position=sub_position,
            default_top_percent=float(get_platform_profile(platform)["callout_default_percent"]),
            platform=platform,
        )
        text_callouts = [c for c in bounded if not c.get("art_path")]
        callouts_applied = append_visual_callouts_ass(
            ass_path,
            width=width,
            height=height,
            callouts=text_callouts,
            font=font_family,
            top_percent=callout_top,
            accent_bg=callout_bg,
            animate=animate_overlays,
            text_anim=text_anim,
            anim_speed=anim_speed,
        )
        for item in bounded:
            if not item.get("art_path"):
                continue
            art_path = Path(item["art_path"]).expanduser().resolve()
            if not art_path.is_file():
                raise FileNotFoundError(f"ไม่พบภาพข้อความ PNG: {art_path}")
            with Image.open(art_path) as art_image:
                if art_image.format != "PNG" or "A" not in art_image.getbands():
                    raise ValueError(f"ภาพข้อความต้องเป็น PNG พื้นหลังโปร่งใส: {art_path}")
                alpha = art_image.getchannel("A")
                if alpha.getextrema()[0] != 0 or alpha.getbbox() is None:
                    raise ValueError(f"ภาพข้อความต้องมีส่วนโปร่งใสและตัวอักษรที่มองเห็น: {art_path}")
            art_hash = hashlib.sha256(art_path.read_bytes()).hexdigest()
            text = str(item.get("text") or "").strip()
            if not text:
                raise ValueError("ภาพข้อความ PNG ต้องระบุ text เพื่อผูกกับคำที่ขอ")
            receipt = {
                "start": round(item["start"], 2), "end": round(item["end"], 2), "text": text,
                "mode": "png_image_art", "art_path": str(art_path), "art_sha256": art_hash,
                "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "max_width_percent": 90.0, "max_height_percent": 15.0, "top_percent": callout_top,
            }
            png_callouts.append(receipt)
            callouts_applied.append(receipt)
        callouts_applied.sort(key=lambda c: float(c.get("start", 0)))
        if any(a["end"] > b["start"] and (a.get("mode") == "png_image_art" or b.get("mode") == "png_image_art")
               for a, b in zip(callouts_applied, callouts_applied[1:])):
            raise ValueError("ช่วงเวลาภาพข้อความ PNG ซ้อนกัน กรุณาแยกเวลาแต่ละภาพ")

    if watermark.strip():
        append_watermark_ass(
            ass_path, width=width, height=height, duration=final_duration,
            text=watermark, font=font_family, platform=platform,
        )

    progress_meta: dict[str, Any] = {"applied": False}
    if progress_bar:
        progress_meta = append_progress_bar_ass(
            ass_path, width=width, height=height, duration=final_duration,
        )

    basket_meta: dict[str, Any] = {"applied": False}
    if basket_cta and basket_cta.strip():
        basket_meta = append_basket_cta_ass(
            ass_path, width=width, height=height, duration=final_duration,
            text=basket_cta, font=font_family, platform=platform,
        )

    thumb_out: str | None = None
    if thumbnail_path and cover_art and enable_cover:
        thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
        display_width = int(cover_receipt.get("display_width") or width)
        display_height = int(cover_receipt.get("display_height") or height)
        if opening_frames:
            with Image.open(opening_frames[min(1, len(opening_frames) - 1)]) as frame_image:
                thumb = ImageOps.fit(
                    frame_image.convert("RGBA"),
                    (display_width, display_height),
                    method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.5),
                )
        else:
            thumb = Image.new("RGBA", (display_width, display_height), (0, 0, 0, 255))
        art_overlay = trimmed_art.copy()
        art_overlay.thumbnail(
            (max(2, int(display_width * 0.82)), max(2, int(display_height * 0.22))),
            Image.Resampling.LANCZOS,
        )
        overlay_x = (display_width - art_overlay.width) // 2
        overlay_y = int(round(display_height * 0.035))
        thumb.alpha_composite(art_overlay, (overlay_x, overlay_y))
        thumb.convert("RGB").save(thumbnail_path, format="JPEG", quality=94, optimize=True)
        thumb_out = str(thumbnail_path)
    elif thumbnail_path and opening_frames:
        frame_pick = opening_frames[min(1, len(opening_frames) - 1)]
        if enable_cover and cover_lines and not cover_art:
            render_cover_preview_jpg(
                frame_pick,
                thumbnail_path,
                width=width,
                height=height,
                lines=cover_lines,
                style=cover_style,
                font=font_family,
                fonts_dir=fonts_dir,
                position=placement_info["position"],
                adaptive_layout=placement_info,
                cover_custom=cover_custom,
                watermark=watermark,
                platform=platform,
            )
            thumb_out = str(thumbnail_path)
        else:
            shutil.copyfile(frame_pick, thumbnail_path)
            thumb_out = str(thumbnail_path)

    burn_art_path = cover_art if enable_cover else None
    normalized_art_path: Path | None = None
    normalized_callout_paths: list[Path] = []
    try:
        if enable_cover and cover_art:
            normalized_art_path = final_mp4.with_name(f".{final_mp4.stem}.cover-overlay.png")
            trimmed_art.save(normalized_art_path, format="PNG", optimize=True)
            burn_art_path = normalized_art_path
        image_overlays: list[dict[str, Any]] = []
        for index, item in enumerate(png_callouts):
            normalized_path = final_mp4.with_name(f".{final_mp4.stem}.callout-{index:03d}.png")
            normalized_callout_paths.append(normalized_path)
            with Image.open(item["art_path"]) as art_image:
                cropped_art, _ = _trim_transparent_art(art_image)
                cropped_art.save(normalized_path, format="PNG", optimize=True)
            image_overlays.append({
                "path": normalized_path, "start": item["start"], "end": item["end"],
                "max_width_percent": item["max_width_percent"], "max_height_percent": item["max_height_percent"],
                "top_percent": item["top_percent"],
            })
        burn_encoder = burn_ass_to_mp4(
            muxed_mp4,
            ass_path,
            final_mp4,
            fonts_dir=fonts_dir,
            cover_art_path=burn_art_path,
            cover_duration_sec=eff_cover_dur if enable_cover and cover_art else None,
            callout_art_overlays=image_overlays,
            width=width,
            height=height,
        )
    finally:
        if normalized_art_path:
            normalized_art_path.unlink(missing_ok=True)
        for path in normalized_callout_paths:
            path.unlink(missing_ok=True)

    # Optional v4/v6 Brand PNG Logo, Progress Bar, Floating Basket CTA & End-Card metadata
    branding_meta: dict[str, Any] = {
        "logo_applied": False,
        "progress_bar": progress_meta,
        "basket_cta": basket_meta,
        "end_card": {"applied": False},
    }
    if logo_path and Path(logo_path).is_file():
        overlay_brand_logo(
            final_mp4, Path(logo_path), final_mp4,
            width=width, height=height, position=logo_pos, scale_ratio=logo_scale, platform=platform,
        )
        branding_meta["logo_applied"] = True
        branding_meta["logo_path"] = str(logo_path)
        branding_meta["logo_pos"] = logo_pos

    if end_card and end_card.strip():
        ec_meta = append_cta_end_card(
            final_mp4, final_mp4,
            cta_text=end_card, sub_text=end_card_sub, duration_sec=end_card_sec,
            accent_bg=callout_bg, font_family=font_family, fonts_dir=fonts_dir, platform=platform,
            text_anim=(text_anim if animate_overlays else "none"), anim_speed=anim_speed,
        )
        branding_meta["end_card"] = ec_meta

    return burn_encoder, sub_meta, cover_receipt, callouts_applied, cues, thumb_out, branding_meta
