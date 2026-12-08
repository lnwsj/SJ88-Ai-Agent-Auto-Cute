"""Tier-0 restyle and Tier-1 smart patch over cached render state."""
from __future__ import annotations

from pathlib import Path
import sys
import time
from typing import Any

from .agent_ops import append_usage_log
from .audio_dsp import mix_sfx_into_wav, process_voice_audio
from .config import detect_thai_font
from .contracts import load_cache_state, stamp_manifest
from .google_tts_38 import synthesize_tts_38
from .pipeline_ops import separate_voice_directions
from .vision_script import strip_dialogue_markers
from .media import mux_video_and_audio, probe_video
from .overlay_burn import render_overlays_and_burn
from .pipeline_ops import make_key_ring, resolve_bgm_path, sha256_file
from .platform_safe import resolve_subtitle_position
from .qa_verify import run_qa_audit
from .subtitles import anchors_from_audio
from .thai_normalizer import normalize_for_tts
from .translator import get_language_profile


def run_restyle(
    cache_dir: Path,
    output_dir: Path,
    *,
    cover_style: str | None = None,
    cover_position: str | None = None,
    cover_duration: float | None = None,
    cover_duration_mode: str | None = None,
    cover_custom: list[dict[str, Any]] | None = None,
    cover_lines: list[str] | None = None,
    cover_art_path: Path | None = None,
    cover_text_hash: str | None = None,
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

    state = load_cache_state(state_path)
    eff_cover_art = cover_art_path or (Path(state["cover_art_path"]) if state.get("cover_art_path") else None)
    eff_cover_text_hash = cover_text_hash or str(state.get("cover_text_hash") or "")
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
    eff_font_size = int(font_size if font_size is not None else state.get("font_size", 140))
    eff_wordsub = bool(wordsub if wordsub is not None else state.get("wordsub", True))
    eff_bilingual = bilingual_sub if bilingual_sub is not None else state.get("bilingual_sub", "")
    eff_animate = bool(animate_overlays if animate_overlays is not None else state.get("animate_overlays", True))
    eff_text_anim = text_anim if text_anim is not None else str(state.get("text_anim", "slide_alt"))
    eff_sub_anim = sub_anim if sub_anim is not None else str(state.get("sub_anim", ""))
    eff_anim_speed = anim_speed if anim_speed is not None else str(state.get("anim_speed", "normal"))
    eff_progress_bar = bool(progress_bar if progress_bar is not None else state.get("progress_bar", False))
    eff_basket_cta = basket_cta if basket_cta is not None else str(state.get("basket_cta", ""))
    eff_reaction_icons = bool(reaction_icons if reaction_icons is not None else state.get("reaction_icons", False))
    eff_watermark = watermark if watermark is not None else state.get("watermark", "")
    eff_logo = logo_path if logo_path is not None else (Path(state["logo_path"]) if state.get("logo_path") else None)
    eff_logo_pos = logo_pos or state.get("logo_pos", "top_right")
    eff_end_card = end_card if end_card is not None else state.get("end_card", "")
    eff_end_sub = end_card_sub if end_card_sub is not None else state.get("end_card_sub", "")
    eff_end_sec = float(end_card_sec if end_card_sec is not None else state.get("end_card_sec", 1.8))

    key_ring = make_key_ring(api_keys_raw) if eff_bilingual else None
    print(f"[restyle] Re-burning {out_stem}.mp4 from cache (0 TTS / 0 Whisper calls)...", file=sys.stderr, flush=True)
    burn_encoder, sub_meta, cover_receipt, callouts_applied, _, thumb_out, brand_meta = render_overlays_and_burn(
        muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=int(state["width"]), height=int(state["height"]), final_duration=float(state["final_duration"]),
        display_script=state["display_script"], tts_script=state.get("tts_script", state["display_script"]),
        anchors=anchors, opening_frames=opening_frames, product_boxes=state.get("product_boxes") or [],
        cover_lines=eff_cover_lines, raw_callouts=eff_callouts,
        enable_subtitles=enable_subtitles, sub_style=eff_sub_style, sub_position=eff_sub_pos,
        font_size=eff_font_size, wordsub=eff_wordsub, bilingual_sub=eff_bilingual,
        highlight_keywords=str(state.get("highlight_keywords", "auto")), key_ring=key_ring,
        enable_cover=enable_cover, cover_style=eff_cover_style, cover_position=eff_cover_pos,
        cover_duration=eff_cover_dur, cover_duration_mode=eff_cover_dur_mode, cover_custom=eff_cover_custom,
        enable_callouts=enable_callouts, callout_bg=eff_callout_bg, watermark=eff_watermark,
        logo_path=eff_logo, logo_pos=eff_logo_pos, logo_scale=float(state.get("logo_scale", 0.14)),
        end_card=eff_end_card, end_card_sub=eff_end_sub, end_card_sec=eff_end_sec,
        platform=eff_platform, animate_overlays=eff_animate,
        text_anim=eff_text_anim, sub_anim=eff_sub_anim, anim_speed=eff_anim_speed,
        progress_bar=eff_progress_bar, basket_cta=eff_basket_cta, reaction_icons=eff_reaction_icons,
        font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
        cover_art_path=eff_cover_art,
        cover_text_hash=eff_cover_text_hash,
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

    append_usage_log(output_dir, {
        "cmd": "restyle",
        "stem": out_stem,
        "elapsed_seconds": round(time.time() - started, 2),
        "qa_passed": qa_report.get("passed"),
        "vision_calls": 0,
        "tts_chars": 0,
        "tts_calls": 0,
        "text_calls": 1 if eff_bilingual else 0,
        "warnings": list((qa_report.get("warnings") or [])[:12]),
    })
    return stamp_manifest({
        "ok": True,
        "mode": "restyle",
        "tier": 0,
        "stages_skipped": ["vision", "video_cut", "tts", "whisper"],
        "reused_cache": str(cache_dir),
        "api_calls_spent": 1 if eff_bilingual else 0,
        "platform": eff_platform,
        "final_mp4": str(final_mp4),
        "final_sha256": sha256_file(final_mp4),
        "final_probe": probe_video(final_mp4),
        "thumbnail_jpg": thumb_out,
        "branding": brand_meta,
        "burn_encoder": burn_encoder,
        "cover": cover_receipt,
        "visual_callouts": callouts_applied,
        "subtitles": sub_meta,
        "qa": qa_report,
        "elapsed_seconds": round(time.time() - started, 2),
    })


# ---------------------------------------------------------------------------
# Stage 4 Command: `patch` (Smart 3-Tier Incremental Cache Edit for AI Agents!)
# ---------------------------------------------------------------------------

def run_patch(
    cache_dir: Path,
    output_dir: Path,
    *,
    # Tier-1 audio/script overrides (reuses cut_base.mp4 + Vision ROIs -> 0 Vision, 0 video cut!)
    voice: str | None = None,
    voice_speed: float | None = None,
    voice_pitch: float | None = None,
    voice_gain_db: float | None = None,
    tone_profile: str | None = None,
    delivery_style: str | None = None,
    tts_tagged_text: str | None = None,
    script: str | None = None,
    sfx: bool | None = None,
    bgm_mood: str | None = None,
    bgm_path: Path | None = None,
    target_lang: str | None = None,
    # Tier-0 overlay overrides
    cover_style: str | None = None,
    cover_position: str | None = None,
    cover_duration: float | None = None,
    cover_duration_mode: str | None = None,
    cover_custom: list[dict[str, Any]] | None = None,
    cover_lines: list[str] | None = None,
    cover_art_path: Path | None = None,
    cover_text_hash: str | None = None,
    callouts: list[dict[str, Any]] | None = None,
    callout_bg: str | None = None,
    sub_style: str | None = None,
    enable_subtitles: bool = True,
    sub_position: int | None = None,
    font_size: int | None = None,
    bilingual_sub: str | None = None,
    platform: str | None = None,
    text_anim: str | None = None,
    sub_anim: str | None = None,
    anim_speed: str | None = None,
    progress_bar: bool | None = None,
    basket_cta: str | None = None,
    reaction_icons: bool | None = None,
    watermark: str | None = None,
    logo_path: Path | None = None,
    logo_pos: str | None = None,
    end_card: str | None = None,
    end_card_sub: str | None = None,
    output_suffix: str = "patched",
    run_verify: bool = True,
    api_keys_raw: str = "",
) -> dict[str, Any]:
    """Smart incremental patch: Tier 0 (overlay-only -> instant restyle) or Tier 1 (voice/script -> reuse cut_base + Vision!)."""
    started = time.time()
    state_path = Path(cache_dir) / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"ไม่พบแคช state.json ใน {cache_dir}")
    state = load_cache_state(state_path)
    eff_cover_art = cover_art_path or (Path(state["cover_art_path"]) if state.get("cover_art_path") else None)
    eff_cover_text_hash = cover_text_hash or str(state.get("cover_text_hash") or "")

    audio_changed = any(
        x is not None for x in (voice, voice_speed, voice_pitch, voice_gain_db, tone_profile, delivery_style, tts_tagged_text, script, sfx, bgm_mood, bgm_path, target_lang)
    )
    if not audio_changed:
        # Tier 0: Pure overlay patch -> delegate straight to instant restyle (0 TTS / 0 Vision / 0 Cut!)
        res = run_restyle(
            cache_dir, output_dir,
            cover_style=cover_style, cover_position=cover_position, cover_duration=cover_duration,
            cover_duration_mode=cover_duration_mode, cover_custom=cover_custom, cover_lines=cover_lines,
            cover_art_path=eff_cover_art,
            cover_text_hash=eff_cover_text_hash,
            callouts=callouts, callout_bg=callout_bg, sub_style=sub_style,
            enable_subtitles=enable_subtitles, sub_position=sub_position, font_size=font_size,
            bilingual_sub=bilingual_sub, platform=platform,
            text_anim=text_anim, sub_anim=sub_anim, anim_speed=anim_speed,
            progress_bar=progress_bar, basket_cta=basket_cta, reaction_icons=reaction_icons, watermark=watermark,
            logo_path=logo_path, logo_pos=logo_pos, end_card=end_card, end_card_sub=end_card_sub,
            output_suffix=output_suffix, run_verify=run_verify, api_keys_raw=api_keys_raw,
        )
        res["mode"] = "patch"
        return res

    # Tier 1: Re-synthesize ONLY audio + Whisper + mux + burn while REUSING cached `cut_base.mp4` and Vision ROIs!
    cut_base = Path(state.get("cut_base_mp4") or state["muxed_mp4"])
    if not cut_base.is_file():
        raise FileNotFoundError(f"ไม่พบไฟล์วิดีโอแคช {cut_base}")

    key_ring = make_key_ring(api_keys_raw)
    eff_lang = target_lang or state.get("target_lang", "th")
    eff_voice = voice or state.get("voice", "Zephyr")
    eff_speed = float(voice_speed if voice_speed is not None else state.get("voice_speed", 1.0))
    eff_pitch = float(voice_pitch if voice_pitch is not None else state.get("voice_pitch", 0.0))
    eff_gain = float(voice_gain_db if voice_gain_db is not None else state.get("voice_gain_db", 0.0))
    eff_tone = tone_profile or state.get("tone_profile", "tiktok")
    eff_delivery = delivery_style if delivery_style is not None else state.get("delivery_style", "")
    eff_sfx = bool(sfx if sfx is not None else state.get("sfx", False))
    eff_bgm_mood = bgm_mood if bgm_mood is not None else state.get("bgm_mood", "")

    display_script = (script or state["display_script"]).strip()
    display_script, tagged = separate_voice_directions(display_script, tts_tagged_text)
    norm = normalize_for_tts(display_script) if eff_lang == "th" else None
    tts_script = norm.tts_text if norm else display_script

    if tagged and eff_lang == "th":
        tagged = normalize_for_tts(tagged).tts_text
    if script is None and eff_lang == state.get("target_lang", "th"):
        tts_script = state.get("tts_script") or tts_script
        if tagged is None:
            tagged = state.get("tts_tagged_text")
    stem = state["stem"]
    out_stem = f"{stem}_{output_suffix}" if output_suffix else f"{stem}_patched"
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_wav = Path(cache_dir) / f"{out_stem}_raw.wav"
    voice_wav = output_dir / f"{out_stem}_voice.wav"

    print(f"[patch Tier-1] Re-voicing ({eff_voice}, lang={eff_lang}) while reusing cut_base.mp4 & Vision ROIs...", file=sys.stderr, flush=True)
    _, tts_receipt = synthesize_tts_38(
        tts_script, voice=eff_voice, tone_profile=eff_tone, delivery_style=eff_delivery,
        tagged_text=strip_dialogue_markers(tagged) if tagged else None,
        target_lang=eff_lang, key_ring=key_ring, output_wav=raw_wav,
    )
    raw_dur = float(tts_receipt["duration_seconds"])
    bgm_resolved = resolve_bgm_path(bgm_path, eff_bgm_mood, raw_dur / max(0.5, eff_speed), Path(cache_dir))
    dsp_meta = process_voice_audio(
        raw_wav, voice_wav, speed=eff_speed, pitch=eff_pitch, gain_db=eff_gain,
        tail_pad_sec=0.35, bgm_path=bgm_resolved, bgm_volume=float(state.get("bgm_volume", 0.16)), bgm_ducking=True,
        master_preset=str(state.get("audio_master", "tiktok_punch")),
    )
    whisper_lang = get_language_profile(eff_lang)["whisper_code"]
    anchors, anchor_mode, whisper_meta = anchors_from_audio(
        raw_wav if (abs(eff_speed - 1.0) < 1e-4 and abs(eff_pitch) < 1e-4 and not bgm_resolved) else voice_wav,
        display_script, language=whisper_lang,
    )
    if eff_sfx:
        mix_sfx_into_wav(voice_wav, [(0.08, "pop")], voice_wav, sfx_volume=float(state.get("sfx_volume", 0.20)))

    patched_muxed = Path(cache_dir) / f"{out_stem}_muxed.mp4"
    mux_info = mux_video_and_audio(
        cut_base, voice_wav, patched_muxed,
        mode=state.get("mix_mode", "replace"), original_volume=float(state.get("original_volume", 0.15)),
    )
    final_dur = float(mux_info["duration"] or dsp_meta["duration_seconds"])
    opening_frames = [Path(p) for p in state.get("opening_frames", []) if Path(p).is_file()]
    font_family, fonts_dir, font_ttf = detect_thai_font("")

    eff_platform = platform or state.get("platform", "clean")
    eff_sub_pos = resolve_subtitle_position(
        int(sub_position if sub_position is not None else state.get("sub_position", 84)),
        eff_platform, explicit=(sub_position is not None),
    )
    ass_path = output_dir / f"{out_stem}.ass"
    srt_path = output_dir / f"{out_stem}.srt"
    final_mp4 = output_dir / f"{out_stem}.mp4"
    burn_enc, sub_meta, cover_rec, callouts_app, _, thumb_out, brand_meta = render_overlays_and_burn(
        muxed_mp4=patched_muxed, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=int(state["width"]), height=int(state["height"]), final_duration=final_dur,
        display_script=display_script, tts_script=tts_script, anchors=anchors,
        opening_frames=opening_frames, product_boxes=state.get("product_boxes") or [],
        cover_lines=cover_lines if cover_lines is not None else list(state.get("cover_lines") or []),
        raw_callouts=callouts if callouts is not None else list(state.get("visual_callouts") or []),
        enable_subtitles=enable_subtitles, sub_style=sub_style or state.get("sub_style", "karaoke"),
        sub_position=eff_sub_pos, font_size=int(font_size if font_size is not None else state.get("font_size", 140)), wordsub=bool(state.get("wordsub", True)),
        bilingual_sub=bilingual_sub if bilingual_sub is not None else state.get("bilingual_sub", ""), key_ring=key_ring,
        enable_cover=True, cover_style=cover_style or state.get("cover_style", "quality_red_ticket"),
        cover_position=cover_position or state.get("cover_position", "auto"),
        cover_duration=float(cover_duration if cover_duration is not None else state.get("cover_duration", 3.0)),
        cover_duration_mode=cover_duration_mode or state.get("cover_duration_mode", "intro_3s"),
        cover_custom=cover_custom if cover_custom is not None else (state.get("cover_custom") or None),
        enable_callouts=True, callout_bg=callout_bg or state.get("callout_bg", "#C81D25"),
        watermark=watermark if watermark is not None else state.get("watermark", ""),
        logo_path=logo_path if logo_path is not None else (Path(state["logo_path"]) if state.get("logo_path") else None),
        logo_pos=logo_pos or state.get("logo_pos", "top_right"), logo_scale=float(state.get("logo_scale", 0.14)),
        end_card=end_card if end_card is not None else state.get("end_card", ""),
        end_card_sub=end_card_sub if end_card_sub is not None else state.get("end_card_sub", ""),
        end_card_sec=float(state.get("end_card_sec", 1.8)),
        platform=eff_platform, animate_overlays=bool(state.get("animate_overlays", True)),
        text_anim=(text_anim if text_anim is not None else str(state.get("text_anim", "slide_alt"))),
        sub_anim=(sub_anim if sub_anim is not None else str(state.get("sub_anim", ""))),
        anim_speed=(anim_speed if anim_speed is not None else str(state.get("anim_speed", "normal"))),
        progress_bar=bool(progress_bar if progress_bar is not None else state.get("progress_bar", False)),
        basket_cta=(basket_cta if basket_cta is not None else str(state.get("basket_cta", ""))),
        reaction_icons=bool(reaction_icons if reaction_icons is not None else state.get("reaction_icons", False)),
        font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf,
        thumbnail_path=output_dir / f"{out_stem}_thumbnail.jpg",
        cover_art_path=eff_cover_art,
        cover_text_hash=eff_cover_text_hash,
    )
    qa_report = run_qa_audit(
        final_mp4=final_mp4, clean_mp4=patched_muxed, srt_path=srt_path if enable_subtitles else None,
        display_script=display_script, tts_script=tts_script, asr_observed_text=whisper_meta.get("asr_text", ""),
        cover_receipt=cover_rec, allowed_context=f"{state.get('note', '')} {state.get('product_name', '')}",
        qa_sheet_path=output_dir / f"{out_stem}_qa_sheet.jpg", platform=eff_platform,
    ) if run_verify else {"skipped": True}

    append_usage_log(output_dir, {
        "cmd": "patch_tier1",
        "stem": out_stem,
        "voice": eff_voice,
        "elapsed_seconds": round(time.time() - started, 2),
        "qa_passed": qa_report.get("passed"),
        "vision_calls": 0,
        "tts_chars": len(tts_script or ""),
        "tts_calls": 1,
        "api_key_slot": tts_receipt.get("api_key_slot"),
        "whisper_sec": float((whisper_meta or {}).get("elapsed_seconds") or 0.0),
        "warnings": list((qa_report.get("warnings") or [])[:12]),
    })
    return stamp_manifest({
        "ok": True,
        "mode": "patch",
        "tier": 1,
        "stages_skipped": ["vision", "video_cut"],
        "reused_cache": str(cache_dir),
        "final_mp4": str(final_mp4),
        "final_sha256": sha256_file(final_mp4),
        "thumbnail_jpg": thumb_out,
        "voice_wav": str(voice_wav),
        "tts": tts_receipt,
        "cover": cover_rec,
        "subtitles": sub_meta,
        "branding": brand_meta,
        "qa": qa_report,
        "elapsed_seconds": round(time.time() - started, 2),
    })
