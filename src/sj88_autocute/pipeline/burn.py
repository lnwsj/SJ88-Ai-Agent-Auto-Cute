"""Shared overlay + burn step: cues, bilingual subs, cover, callouts, watermark, logo, CTA, thumbnail."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from ..config import ApiKeyRing
from ..cover import (
    append_basket_cta_ass, append_opening_cover_ass, append_progress_bar_ass,
    append_visual_callouts_ass, append_watermark_ass, choose_adaptive_cover_layout,
    choose_callout_top_percent, render_cover_preview_jpg, resolve_cover_duration,
)
from ..photo_reel import append_cta_end_card, overlay_brand_logo
from ..platform_safe import get_platform_profile
from ..subtitles import build_cues, burn_ass_to_mp4, write_ass, write_srt
from ..translator import translate_cues_bilingual


def _render_overlays_and_burn(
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
    cover_receipt: dict[str, Any] = {"status": "disabled"}
    if enable_cover and cover_lines:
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
    if enable_callouts and raw_callouts and cover_duration_mode != "full":
        bounded = []
        for c in raw_callouts:
            st = max(eff_cover_dur + 0.15, float(c.get("start", 0)))
            en = min(final_duration - 0.25, float(c.get("end", 0)))
            if en - st >= 0.85:
                bounded.append({"start": st, "end": en, "text": c.get("text", "")})
        callout_top = choose_callout_top_percent(
            placement_info.get("protected_boxes"),
            subtitle_position=sub_position,
            default_top_percent=float(get_platform_profile(platform)["callout_default_percent"]),
            platform=platform,
        )
        callouts_applied = append_visual_callouts_ass(
            ass_path,
            width=width,
            height=height,
            callouts=bounded,
            font=font_family,
            top_percent=callout_top,
            accent_bg=callout_bg,
            animate=animate_overlays,
            text_anim=text_anim,
            anim_speed=anim_speed,
        )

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
    if thumbnail_path and opening_frames:
        frame_pick = opening_frames[min(1, len(opening_frames) - 1)]
        if enable_cover and cover_lines:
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

    burn_encoder = burn_ass_to_mp4(muxed_mp4, ass_path, final_mp4, fonts_dir=fonts_dir)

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
