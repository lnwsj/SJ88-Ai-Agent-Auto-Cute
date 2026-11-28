"""`restyle` command: Tier-0 instant re-burn of overlays from the render cache."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from ..agent_ops import append_usage_log
from ..config import detect_thai_font
from ..media import probe_video
from ..platform_safe import resolve_subtitle_position
from ..qa_verify import run_qa_audit

from .burn import _render_overlays_and_burn
from .helpers import _make_key_ring, _sha256_file


# ---------------------------------------------------------------------------
# Stage 3 Command: `restyle` (Tier-0 Instant Re-Burn from Cache, 0 API/Whisper)
# ---------------------------------------------------------------------------

def run_restyle(
    cache_dir: Path,
    output_dir: Path,
    *,
    cover_style: str | None = None,
    cover_position: str | None = None,
    cover_scale: float | None = None,
    cover_duration: float | None = None,
    cover_duration_mode: str | None = None,
    cover_custom: list[dict[str, Any]] | None = None,
    cover_lines: list[str] | None = None,
    enable_cover: bool = True,
    callouts: list[dict[str, Any]] | None = None,
    callout_bg: str | None = None,
    enable_callouts: bool = True,
    sub_style: str | None = None,
    sub_position: int | None = None,
    font_size: int | None = None,
    wordsub: bool | None = None,
    bilingual_sub: str | None = None,
    enable_subtitles: bool = True,
    platform: str | None = None,
    animate_overlays: bool | None = None,
    text_anim: str | None = None,
    sub_anim: str | None = None,
    anim_speed: str | None = None,
    progress_bar: bool | None = None,
    basket_cta: str | None = None,
    reaction_icons: bool | None = None,
    watermark: str | None = None,
    fx_events: list[dict[str, Any]] | None = None,
    logo_path: Path | None = None,
    logo_pos: str | None = None,
    end_card: str | None = None,
    end_card_sub: str | None = None,
    end_card_sec: float | None = None,
    font_name: str = "",
    output_suffix: str = "restyled",
    run_verify: bool = True,
    api_keys_raw: str = "",
) -> dict[str, Any]:
    """Re-render overlays onto cached muxed video in ~4s (0 Vision/TTS/Whisper calls unless bilingual translation requested)."""
    started = time.time()
    state_path = Path(cache_dir) / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"ไม่พบแคช state.json ใน {cache_dir} — รัน render ก่อนจึงจะใช้ restyle ได้")

    state = json.loads(state_path.read_text(encoding="utf-8"))
    muxed_mp4 = Path(state["muxed_mp4"])
    if not muxed_mp4.is_file():
        raise FileNotFoundError(f"ไม่พบไฟล์แคช {muxed_mp4}")

    opening_frames = [Path(p) for p in state.get("opening_frames", []) if Path(p).is_file()]
    anchors = [(float(a[0]), float(a[1]), str(a[2])) for a in state.get("anchors", [])]
    font_family, fonts_dir, font_ttf = detect_thai_font(font_name)

    stem = state["stem"]
    out_stem = f"{stem}_{output_suffix}" if output_suffix else f"{stem}_edited"
    output_dir.mkdir(parents=True, exist_ok=True)
    ass_path = output_dir / f"{out_stem}.ass"
    srt_path = output_dir / f"{out_stem}.srt"
    final_mp4 = output_dir / f"{out_stem}.mp4"
    thumb_path = output_dir / f"{out_stem}_thumbnail.jpg"

    eff_platform = platform or state.get("platform", "clean")
    eff_cover_style = cover_style or state.get("cover_style", "quality_red_ticket")
    eff_cover_pos = cover_position or state.get("cover_position", "auto")
    eff_cover_dur = float(cover_duration if cover_duration is not None else state.get("cover_duration", 3.0))
    eff_cover_dur_mode = cover_duration_mode or state.get("cover_duration_mode", "intro_3s")
    eff_cover_custom = cover_custom if cover_custom is not None else (state.get("cover_custom") or None)
    eff_cover_lines = cover_lines if cover_lines is not None else list(state.get("cover_lines") or [])
    eff_callouts = callouts if callouts is not None else list(state.get("visual_callouts") or [])
    eff_callout_bg = callout_bg or state.get("callout_bg", "#C81D25")
    eff_sub_style = sub_style or state.get("sub_style", "karaoke")
    eff_sub_pos = resolve_subtitle_position(
        int(sub_position if sub_position is not None else state.get("sub_position", 84)),
        eff_platform,
        explicit=(sub_position is not None),
    )
    eff_font_size = int(font_size if font_size is not None else state.get("font_size", 0))
    eff_wordsub = bool(wordsub if wordsub is not None else state.get("wordsub", True))
    eff_bilingual = bilingual_sub if bilingual_sub is not None else state.get("bilingual_sub", "")
    eff_animate = bool(animate_overlays if animate_overlays is not None else state.get("animate_overlays", True))
    eff_text_anim = text_anim if text_anim is not None else str(state.get("text_anim", "slide_alt"))
    eff_sub_anim = sub_anim if sub_anim is not None else str(state.get("sub_anim", ""))
    eff_anim_speed = anim_speed if anim_speed is not None else str(state.get("anim_speed", "normal"))
    eff_progress_bar = bool(progress_bar if progress_bar is not None else state.get("progress_bar", False))
    eff_basket_cta = basket_cta if basket_cta is not None else str(state.get("basket_cta", ""))
    eff_reaction_icons = bool(reaction_icons if reaction_icons is not None else state.get("reaction_icons", False))
    eff_fx = fx_events if fx_events is not None else list(state.get("fx") or [])
    eff_watermark = watermark if watermark is not None else state.get("watermark", "")
    eff_logo = logo_path if logo_path is not None else (Path(state["logo_path"]) if state.get("logo_path") else None)
    eff_logo_pos = logo_pos or state.get("logo_pos", "top_right")
    eff_end_card = end_card if end_card is not None else state.get("end_card", "")
    eff_end_sub = end_card_sub if end_card_sub is not None else state.get("end_card_sub", "")
    eff_end_sec = float(end_card_sec if end_card_sec is not None else state.get("end_card_sec", 1.8))

    key_ring = _make_key_ring(api_keys_raw) if eff_bilingual else None
    print(f"[restyle] Re-burning {out_stem}.mp4 from cache (0 TTS / 0 Whisper calls)...", file=sys.stderr, flush=True)
    burn_encoder, sub_meta, cover_receipt, callouts_applied, _, thumb_out, brand_meta = _render_overlays_and_burn(
        muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=int(state["width"]), height=int(state["height"]), final_duration=float(state["final_duration"]),
        display_script=state["display_script"], tts_script=state.get("tts_script", state["display_script"]),
        anchors=anchors, opening_frames=opening_frames, product_boxes=state.get("product_boxes") or [],
        cover_lines=eff_cover_lines, raw_callouts=eff_callouts,
        enable_subtitles=enable_subtitles, sub_style=eff_sub_style, sub_position=eff_sub_pos,
        font_size=eff_font_size, wordsub=eff_wordsub, bilingual_sub=eff_bilingual,
        highlight_keywords=str(state.get("highlight_keywords", "auto")), key_ring=key_ring,
        enable_cover=enable_cover, cover_style=eff_cover_style, cover_position=eff_cover_pos,
        cover_scale=cover_scale if cover_scale is not None else float(state.get("cover_scale", 1.0)),
        cover_duration=eff_cover_dur, cover_duration_mode=eff_cover_dur_mode, cover_custom=eff_cover_custom,
        enable_callouts=enable_callouts, callout_bg=eff_callout_bg, watermark=eff_watermark,
        logo_path=eff_logo, logo_pos=eff_logo_pos, logo_scale=float(state.get("logo_scale", 0.14)),
        end_card=eff_end_card, end_card_sub=eff_end_sub, end_card_sec=eff_end_sec,
        platform=eff_platform, animate_overlays=eff_animate,
        text_anim=eff_text_anim, sub_anim=eff_sub_anim, anim_speed=eff_anim_speed,
        progress_bar=eff_progress_bar, basket_cta=eff_basket_cta, reaction_icons=eff_reaction_icons,
        font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
        fx_events=eff_fx,
        censor_seeds=state.get("censor") or None, censor_track=state.get("censor_track") or None,
        censor_shots=state.get("shots") or None, censor_source=Path(state["source_video"]) if state.get("source_video") else None,
    )

    qa_report: dict[str, Any] = {"skipped": True}
    if run_verify:
        qa_report = run_qa_audit(
            final_mp4=final_mp4, clean_mp4=muxed_mp4, srt_path=srt_path if enable_subtitles else None,
            display_script=state["display_script"], tts_script=state.get("tts_script", state["display_script"]),
            asr_observed_text=state.get("asr_observed", ""), cover_receipt=cover_receipt,
            allowed_context=f"{state.get('note', '')} {state.get('product_name', '')}",
            qa_sheet_path=output_dir / f"{out_stem}_qa_sheet.jpg", platform=eff_platform,
        )

    append_usage_log(output_dir, {"cmd": "restyle", "stem": out_stem, "elapsed_seconds": round(time.time() - started, 2), "qa_passed": qa_report.get("passed")})
    return {
        "ok": True,
        "mode": "restyle",
        "tier": 0,
        "stages_skipped": ["vision", "video_cut", "tts", "whisper"],
        "reused_cache": str(cache_dir),
        "api_calls_spent": 1 if eff_bilingual else 0,
        "platform": eff_platform,
        "final_mp4": str(final_mp4),
        "final_sha256": _sha256_file(final_mp4),
        "final_probe": probe_video(final_mp4),
        "thumbnail_jpg": thumb_out,
        "branding": brand_meta,
        "burn_encoder": burn_encoder,
        "cover": cover_receipt,
        "visual_callouts": callouts_applied,
        "subtitles": sub_meta,
        "qa": qa_report,
        "elapsed_seconds": round(time.time() - started, 2),
    }
