"""`patch` command: smart Tier-0 (overlay) / Tier-1 (voice + script) incremental edits."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from ..agent_ops import append_usage_log
from ..audio_dsp import mix_sfx_into_wav, process_voice_audio
from ..config import detect_thai_font
from ..google_tts_38 import synthesize_tts_38
from ..media import mux_video_and_audio
from ..platform_safe import resolve_subtitle_position
from ..qa_verify import run_qa_audit
from ..subtitles import anchors_from_audio
from ..thai_normalizer import normalize_for_tts
from ..translator import get_language_profile

from .burn import _render_overlays_and_burn
from .helpers import _make_key_ring, _resolve_bgm_path, _sha256_file
from .restyle import run_restyle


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
    script: str | None = None,
    sfx: bool | None = None,
    bgm_mood: str | None = None,
    bgm_path: Path | None = None,
    target_lang: str | None = None,
    # Tier-0 overlay overrides
    cover_style: str | None = None,
    cover_position: str | None = None,
    cover_scale: float | None = None,
    cover_duration: float | None = None,
    cover_duration_mode: str | None = None,
    cover_custom: list[dict[str, Any]] | None = None,
    cover_lines: list[str] | None = None,
    callouts: list[dict[str, Any]] | None = None,
    callout_bg: str | None = None,
    sub_style: str | None = None,
    sub_position: int | None = None,
    bilingual_sub: str | None = None,
    platform: str | None = None,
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
    output_suffix: str = "patched",
    run_verify: bool = True,
    api_keys_raw: str = "",
) -> dict[str, Any]:
    """Smart incremental patch: Tier 0 (overlay-only -> instant restyle) or Tier 1 (voice/script -> reuse cut_base + Vision!)."""
    started = time.time()
    state_path = Path(cache_dir) / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"ไม่พบแคช state.json ใน {cache_dir}")
    state = json.loads(state_path.read_text(encoding="utf-8"))

    audio_changed = any(
        x is not None for x in (voice, voice_speed, voice_pitch, voice_gain_db, tone_profile, delivery_style, script, sfx, bgm_mood, bgm_path, target_lang)
    )
    if not audio_changed:
        # Tier 0: Pure overlay patch -> delegate straight to instant restyle (0 TTS / 0 Vision / 0 Cut!)
        res = run_restyle(
            cache_dir, output_dir,
            cover_style=cover_style, cover_position=cover_position, cover_duration=cover_duration,
            cover_duration_mode=cover_duration_mode, cover_custom=cover_custom, cover_lines=cover_lines,
            callouts=callouts, callout_bg=callout_bg, sub_style=sub_style, sub_position=sub_position,
            bilingual_sub=bilingual_sub, platform=platform,
            text_anim=text_anim, sub_anim=sub_anim, anim_speed=anim_speed,
            progress_bar=progress_bar, basket_cta=basket_cta, reaction_icons=reaction_icons, watermark=watermark,
            logo_path=logo_path, logo_pos=logo_pos, end_card=end_card, end_card_sub=end_card_sub,
            output_suffix=output_suffix, run_verify=run_verify, api_keys_raw=api_keys_raw,
            fx_events=fx_events,
        )
        res["mode"] = "patch"
        return res

    # Tier 1: Re-synthesize ONLY audio + Whisper + mux + burn while REUSING cached `cut_base.mp4` and Vision ROIs!
    cut_base = Path(state.get("cut_base_mp4") or state["muxed_mp4"])
    if not cut_base.is_file():
        raise FileNotFoundError(f"ไม่พบไฟล์วิดีโอแคช {cut_base}")

    key_ring = _make_key_ring(api_keys_raw)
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
    norm = normalize_for_tts(display_script) if eff_lang == "th" else None
    tts_script = norm.tts_text if norm else display_script

    stem = state["stem"]
    out_stem = f"{stem}_{output_suffix}" if output_suffix else f"{stem}_patched"
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_wav = Path(cache_dir) / f"{out_stem}_raw.wav"
    voice_wav = output_dir / f"{out_stem}_voice.wav"

    print(f"[patch Tier-1] Re-voicing ({eff_voice}, lang={eff_lang}) while reusing cut_base.mp4 & Vision ROIs...", file=sys.stderr, flush=True)
    _, tts_receipt = synthesize_tts_38(
        tts_script, voice=eff_voice, tone_profile=eff_tone, delivery_style=eff_delivery,
        target_lang=eff_lang, key_ring=key_ring, output_wav=raw_wav,
    )
    raw_dur = float(tts_receipt["duration_seconds"])
    bgm_resolved = _resolve_bgm_path(bgm_path, eff_bgm_mood, raw_dur / max(0.5, eff_speed), Path(cache_dir))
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
    burn_enc, sub_meta, cover_rec, callouts_app, _, thumb_out, brand_meta = _render_overlays_and_burn(
        muxed_mp4=patched_muxed, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=int(state["width"]), height=int(state["height"]), final_duration=final_dur,
        display_script=display_script, tts_script=tts_script, anchors=anchors,
        opening_frames=opening_frames, product_boxes=state.get("product_boxes") or [],
        cover_lines=cover_lines if cover_lines is not None else list(state.get("cover_lines") or []),
        raw_callouts=callouts if callouts is not None else list(state.get("visual_callouts") or []),
        enable_subtitles=True, sub_style=sub_style or state.get("sub_style", "karaoke"),
        sub_position=eff_sub_pos, font_size=int(state.get("font_size", 0)), wordsub=bool(state.get("wordsub", True)),
        bilingual_sub=bilingual_sub if bilingual_sub is not None else state.get("bilingual_sub", ""), key_ring=key_ring,
        enable_cover=True, cover_style=cover_style or state.get("cover_style", "quality_red_ticket"),
        cover_position=cover_position or state.get("cover_position", "auto"),
        cover_scale=cover_scale if cover_scale is not None else float(state.get("cover_scale", 1.0)),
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
        censor_seeds=state.get("censor") or None, censor_track=state.get("censor_track") or None,
        censor_shots=state.get("shots") or None, censor_source=Path(state["source_video"]) if state.get("source_video") else None,
        fx_events=fx_events if fx_events is not None else list(state.get("fx") or []),
    )
    qa_report = run_qa_audit(
        final_mp4=final_mp4, clean_mp4=patched_muxed, srt_path=srt_path,
        display_script=display_script, tts_script=tts_script, asr_observed_text=whisper_meta.get("asr_text", ""),
        cover_receipt=cover_rec, allowed_context=f"{state.get('note', '')} {state.get('product_name', '')}",
        qa_sheet_path=output_dir / f"{out_stem}_qa_sheet.jpg", platform=eff_platform,
    ) if run_verify else {"skipped": True}

    append_usage_log(output_dir, {"cmd": "patch_tier1", "stem": out_stem, "voice": eff_voice, "elapsed_seconds": round(time.time() - started, 2), "qa_passed": qa_report.get("passed")})
    return {
        "ok": True,
        "mode": "patch",
        "tier": 1,
        "stages_skipped": ["vision", "video_cut"],
        "reused_cache": str(cache_dir),
        "final_mp4": str(final_mp4),
        "final_sha256": _sha256_file(final_mp4),
        "thumbnail_jpg": thumb_out,
        "voice_wav": str(voice_wav),
        "tts": tts_receipt,
        "cover": cover_rec,
        "subtitles": sub_meta,
        "branding": brand_meta,
        "qa": qa_report,
        "elapsed_seconds": round(time.time() - started, 2),
    }
