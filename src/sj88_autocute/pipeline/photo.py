"""Photo-to-Reel branch of the render pipeline."""
from __future__ import annotations

import json
import sys
import time
from typing import Any

from ..agent_ops import allocate_sku_stem, append_usage_log
from ..audio_dsp import mix_sfx_into_wav, process_voice_audio
from ..batch_report import export_deliverable_zip, generate_html_qa_gallery, write_social_pack
from ..cover import sanitize_cover_custom
from ..media import extract_frames, media_duration, mux_video_and_audio, probe_video
from ..photo_reel import render_photo_reel
from ..platform_safe import resolve_aspect_dimensions
from ..qa_verify import run_qa_audit
from ..subtitles import anchors_from_audio
from ..thai_normalizer import normalize_for_tts
from ..vision_script import analyze_frames_and_write_script, strip_dialogue_markers

from .burn import _render_overlays_and_burn
from .helpers import (
    _resolve_bgm_path, _resolve_cover_lines, _sha256_file, _synthesize_single_or_dialogue,
)


def _render_photo_reel(
    cfg,
    started,
    key_ring,
    raw_images,
    eff_sub_pos,
    font_family,
    fonts_dir,
    font_ttf,
    whisper_lang,
) -> dict[str, Any]:
    """Photo-to-Reel branch of `run_autocute`: product photos only -> vertical commercial reel."""

    width, height = resolve_aspect_dimensions(1080, 1920, cfg.aspect if cfg.aspect != "source" else "9:16")
    base_stem = allocate_sku_stem(cfg.output_dir, cfg.sku) if cfg.sku.strip() else (
        cfg.input_path.stem if cfg.input_path.is_dir() else raw_images[0].stem
    )
    cache_dir = cfg.output_dir / ".cache" / base_stem
    cache_dir.mkdir(parents=True, exist_ok=True)
    est_dur = cfg.target_sec if cfg.target_sec > 0 else min(22.0, max(9.0, len(raw_images) * 3.2))

    print(f"[photo-reel] Analyzing {len(raw_images)} product photos with Gemini Vision...", file=sys.stderr, flush=True)
    vision_data = analyze_frames_and_write_script(
        raw_images[:8],
        est_dur,
        tone=cfg.tone,
        note=cfg.note,
        length_scale=cfg.length_scale,
        cover_line_count=3,
        callout_count=cfg.callout_count if cfg.enable_callouts else 0,
        dialogue=cfg.dialogue or bool(cfg.voice_b),
        key_ring=key_ring,
    ) if not cfg.script_override.strip() else {"product_name": "", "script": cfg.script_override, "cover_lines": [], "visual_callouts": [], "product_boxes": [], "social_pack": {}}

    raw_script = cfg.script_override.strip() or vision_data["script"]
    display_script = strip_dialogue_markers(raw_script)
    norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
    tts_script = norm.tts_text if norm else raw_script
    raw_wav = cache_dir / "voice_raw.wav"
    voice_wav = cfg.output_dir / f"{base_stem}_voice.wav"

    print(f"[photo-reel] Synthesizing Google TTS 3.8 ({cfg.voice}, lang={cfg.target_lang})...", file=sys.stderr, flush=True)
    tts_receipt = _synthesize_single_or_dialogue(
        tts_script,
        voice_a=cfg.voice, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
        tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
        key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
    )
    raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
    bgm_resolved = _resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, raw_dur, cache_dir)
    dsp_meta = process_voice_audio(
        raw_wav, voice_wav, speed=cfg.voice_speed, pitch=cfg.voice_pitch, gain_db=cfg.voice_gain_db,
        tail_pad_sec=0.35, bgm_path=bgm_resolved, bgm_volume=cfg.bgm_volume, bgm_ducking=cfg.bgm_ducking,
        master_preset=cfg.audio_master,
    )
    align_wav = raw_wav if (abs(cfg.voice_speed - 1.0) < 1e-4 and abs(cfg.voice_pitch) < 1e-4 and not bgm_resolved) else voice_wav
    anchors, anchor_mode, whisper_meta = anchors_from_audio(
        align_wav, display_script, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
    )
    asr_observed = whisper_meta.get("asr_text", "")
    cut_mp4 = cache_dir / "cut_base.mp4"
    print(f"[photo-reel] Rendering {len(raw_images)} photos -> {width}x{height} Ken Burns reel ({dsp_meta['duration_seconds']}s)...", file=sys.stderr, flush=True)
    cut_encoder, segs = render_photo_reel(
        raw_images, cut_mp4, width, height,
        total_duration=dsp_meta["duration_seconds"] + 0.35,
        transition=(cfg.transition if cfg.transition != "cut" else "fade"),
        transition_sec=max(0.25, cfg.transition_sec),
        color_grade=cfg.color_grade,
        fit_mode=cfg.fit_mode,
    )
    cover_lines = _resolve_cover_lines(cfg, display_script, vision_data)
    raw_callouts = cfg.callouts_override or vision_data.get("visual_callouts") or []
    sfx_meta: dict[str, Any] = {"sfx_used": False, "event_count": 0}
    if cfg.sfx:
        evs = [(0.08, "pop")] + [(s["start"], "whoosh") for s in segs[1:]] + [(float(c["start"]), "pop") for c in raw_callouts if float(c.get("start", 0)) >= 2.5]
        sfx_meta = mix_sfx_into_wav(voice_wav, evs, voice_wav, sfx_volume=cfg.sfx_volume)

    muxed_mp4 = cache_dir / "muxed.mp4"
    mux_info = mux_video_and_audio(cut_mp4, voice_wav, muxed_mp4, mode="replace")
    final_dur = float(mux_info["duration"] or dsp_meta["duration_seconds"])
    opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)

    script_path = cfg.output_dir / f"{base_stem}_script.txt"
    script_path.write_text(display_script + "\n", encoding="utf-8")
    social_pack = vision_data.get("social_pack") or {}
    social_files = write_social_pack(cfg.output_dir, base_stem, social_pack, product_name=vision_data.get("product_name", "")) if (cfg.export_social and social_pack) else None

    ass_path = cfg.output_dir / f"{base_stem}_subtitles.ass"
    srt_path = cfg.output_dir / f"{base_stem}_subtitles.srt"
    final_mp4 = cfg.output_dir / f"{base_stem}_edited.mp4"
    thumb_path = (cfg.output_dir / f"{base_stem}_thumbnail.jpg") if cfg.export_thumbnail else None
    burn_enc, sub_meta, cover_rec, callouts_app, _, thumb_out, brand_meta = _render_overlays_and_burn(
        muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=width, height=height, final_duration=final_dur,
        display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
        anchors=anchors, opening_frames=opening_frames, product_boxes=vision_data.get("product_boxes") or [],
        cover_lines=cover_lines, raw_callouts=raw_callouts,
        enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=eff_sub_pos,
        font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
        highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
        enable_cover=cfg.enable_cover, cover_style=cfg.cover_style, cover_position=cfg.cover_position,
        cover_scale=cfg.cover_scale,
        cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
        cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
        watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
        end_card=cfg.end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
        platform=cfg.platform, animate_overlays=cfg.animate_overlays,
        text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
        progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
        font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
        fx_events=cfg.fx_events,
    )
    qa_rep = run_qa_audit(
        final_mp4=final_mp4, clean_mp4=muxed_mp4, srt_path=srt_path if cfg.enable_subtitles else None,
        display_script=display_script, tts_script=strip_dialogue_markers(tts_script), asr_observed_text=asr_observed,
        cover_receipt=cover_rec, allowed_context=f"{cfg.note} {vision_data.get('product_name', '')}",
        qa_sheet_path=cfg.output_dir / f"{base_stem}_qa_sheet.jpg", platform=cfg.platform,
    ) if cfg.run_verify else {"skipped": True}

    (cache_dir / "state.json").write_text(json.dumps({
        "stem": base_stem, "width": width, "height": height, "final_duration": final_dur,
        "cut_base_mp4": str(cut_mp4), "muxed_mp4": str(muxed_mp4),
        "opening_frames": [str(p) for p in opening_frames],
        "display_script": display_script, "tts_script": strip_dialogue_markers(tts_script),
        "asr_observed": asr_observed, "anchors": anchors, "anchor_mode": anchor_mode,
        "product_boxes": vision_data.get("product_boxes") or [],
        "cover_lines": cover_lines, "cover_style": cfg.cover_style, "cover_position": cfg.cover_position,
        "cover_duration": cfg.cover_duration, "cover_duration_mode": cfg.cover_duration_mode,
        "cover_custom": sanitize_cover_custom(cfg.cover_custom),
        "visual_callouts": raw_callouts, "callout_bg": cfg.callout_bg,
        "sub_style": cfg.sub_style, "sub_position": eff_sub_pos, "font_size": cfg.font_size, "wordsub": cfg.wordsub,
        "bilingual_sub": cfg.bilingual_sub, "target_lang": cfg.target_lang,
        "voice": cfg.voice, "voice_speed": cfg.voice_speed, "voice_pitch": cfg.voice_pitch,
        "tone_profile": cfg.tone_profile, "delivery_style": cfg.delivery_style, "sfx": cfg.sfx, "bgm_mood": cfg.bgm_mood,
        "platform": cfg.platform, "animate_overlays": cfg.animate_overlays, "watermark": cfg.watermark,
        "logo_path": str(cfg.logo_path) if cfg.logo_path else "", "logo_pos": cfg.logo_pos,
        "end_card": cfg.end_card, "end_card_sub": cfg.end_card_sub, "end_card_sec": cfg.end_card_sec,
        "note": cfg.note, "product_name": vision_data.get("product_name", ""),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    out_entry = {
        "index": 1, "photo_mode": True, "final_mp4": str(final_mp4), "final_sha256": _sha256_file(final_mp4),
        "final_probe": probe_video(final_mp4), "thumbnail_jpg": thumb_out, "voice_wav": str(voice_wav),
        "script_txt": str(script_path), "subtitles_srt": str(srt_path), "subtitles_ass": str(ass_path),
        "cache_dir": str(cache_dir) if cfg.keep_cache else None,
        "product_name": vision_data.get("product_name", ""), "display_script": display_script,
        "tts_script": strip_dialogue_markers(tts_script), "social_pack": social_pack, "social_files": social_files,
        "audio_mode": "ai", "cut_mode": "photo_reel", "cut_segments": segs, "cut_encoder": cut_encoder,
        "burn_encoder": burn_enc, "platform": cfg.platform, "aspect": cfg.aspect, "branding": brand_meta,
        "pacing": {"strategy": "photo_sync_exact", "effective_voice_speed": cfg.voice_speed, "video_tempo": 1.0},
        "sfx": sfx_meta, "tts": tts_receipt, "mux": mux_info, "cover": cover_rec,
        "visual_callouts": callouts_app, "subtitles": {"enabled": cfg.enable_subtitles, **sub_meta},
        "qa": qa_rep, "elapsed_seconds": round(time.time() - started, 2),
    }
    manifest: dict[str, Any] = {
        "ok": True, "photo_mode": True, "inputs": [{"name": p.name, "path": str(p)} for p in raw_images],
        "font": {"family": font_family, "dir": str(fonts_dir)}, "outputs": [out_entry],
        "total_elapsed_seconds": round(time.time() - started, 2),
    }
    mp = cfg.output_dir / "manifest.json"
    manifest["manifest_path"] = str(mp)
    if cfg.export_html:
        manifest["html_report"] = generate_html_qa_gallery(manifest, cfg.output_dir / "report.html")
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if cfg.export_zip:
        manifest["zip_export"] = export_deliverable_zip(manifest, cfg.output_dir / f"{base_stem}_deliverables.zip")
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    append_usage_log(cfg.output_dir, {"cmd": "render_photo_reel", "stem": base_stem, "elapsed": manifest["total_elapsed_seconds"], "qa_passed": qa_rep.get("passed")})
    return manifest
