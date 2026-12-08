"""End-to-end SJ88 AutoCute pipeline integrating Voice8 workflows + Google TTS 3.8.

Focused orchestration lives here (`run_draft` / `run_autocute` / `run_translate`).
Config, overlay burn, restyle/patch, and batch/watch are split into sibling modules
and re-exported for backward-compatible imports.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import time
from typing import Any

from .agent_ops import allocate_sku_stem, append_usage_log
from .audio_dsp import mix_sfx_into_wav, prepare_original_media, process_voice_audio
from .batch_report import export_deliverable_zip, generate_html_qa_gallery, write_social_pack
from .compliance import audit_compliance, auto_rewrite_compliant
from .config import detect_thai_font
from .config_model import (
    PRESET_FIELDS,
    VARIANT_COVER_ROTATION,
    VARIANT_VOICE_ROTATION,
    AutoCuteConfig,
    apply_preset_file,
    save_preset_file,
    validate_config_enums,
)
from .contracts import dump_cache_state, empty_vision_result, stamp_manifest
from .cover import clean_cover_lines, resolve_cover_duration, sanitize_cover_custom
from .factory import run_batch, run_watch
from .iterate import run_patch, run_restyle
from .logging_util import get_logger
from .media import (
    composite_green,
    compute_autofit_pacing,
    discover_input_videos,
    extract_frames,
    media_duration,
    mux_video_and_audio,
    plan_abroll_segments,
    plan_autocute_maximum,
    plan_varied_autocute_outputs,
    plan_beat_synced_cuts,
    plan_smart_beats,
    probe_video,
    render_cut,
)
from .overlay_burn import render_overlays_and_burn
from .photo_reel import discover_input_media, render_photo_reel
from .pipeline_ops import (
    make_key_ring,
    normalize_voice_script,
    separate_voice_directions,
    resolve_bgm_path,
    resolve_cover_lines,
    sha256_file,
    synthesize_single_or_dialogue,
)
from .platform_safe import (
    compute_smart_reframe_center,
    resolve_aspect_dimensions,
    resolve_subtitle_position,
)
from .qa_verify import run_qa_audit, text_similarity
from .shot_scorer import score_video_timeline
from .spoken_hook import choose_spoken_hooks
from .subtitles import anchors_from_audio
from .timeline import export_timeline_json, load_timeline_json
from .translator import (
    get_language_profile,
    transcribe_source_speech,
    translate_and_adapt_script,
)
from .vision_script import (
    CHARS_PER_SEC,
    analyze_frames_and_write_script,
    strip_dialogue_markers,
    tighten_script_to_fit,
)

# Backward-compatible private aliases used by existing unit tests / internal callers.
_sha256_file = sha256_file
_make_key_ring = make_key_ring
_resolve_cover_lines = resolve_cover_lines
_synthesize_single_or_dialogue = synthesize_single_or_dialogue
_resolve_bgm_path = resolve_bgm_path
_render_overlays_and_burn = render_overlays_and_burn

_log = get_logger("pipeline")

__all__ = [
    "PRESET_FIELDS",
    "VARIANT_COVER_ROTATION",
    "VARIANT_VOICE_ROTATION",
    "AutoCuteConfig",
    "apply_preset_file",
    "save_preset_file",
    "validate_config_enums",
    "run_draft",
    "run_autocute",
    "run_restyle",
    "run_patch",
    "run_translate",
    "run_batch",
    "run_watch",
    "_synthesize_single_or_dialogue",
    "_render_overlays_and_burn",
]


def run_draft(cfg: AutoCuteConfig) -> dict[str, Any]:
    """Run Vision analysis + adaptive cover layout + social pack + real-frame JPEG preview without spending TTS."""
    started = time.time()
    key_ring = make_key_ring(cfg.api_keys_raw)
    videos, images = discover_input_media(cfg.input_path)
    is_photo_mode = (not videos and bool(images))

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    if is_photo_mode:
        primary = images[0]
        stem = cfg.input_path.stem if cfg.input_path.is_dir() else primary.stem
        width, height = resolve_aspect_dimensions(1080, 1920, cfg.aspect if cfg.aspect != "source" else "9:16")
        est_dur = cfg.target_sec if cfg.target_sec > 0 else min(22.0, max(9.0, len(images) * 3.2))
        info = {"duration": est_dur, "width": width, "height": height, "photo_count": len(images)}
        frames = images[:8]
        opening_frames = images[:3]
    else:
        primary = videos[0]
        stem = primary.stem
        info = probe_video(primary)
        width, height = resolve_aspect_dimensions(int(info["width"]), int(info["height"]), cfg.aspect)
        draft_dir = cfg.output_dir / ".cache" / stem / "draft_frames"
        frames = extract_frames(primary, draft_dir / "all", count=8)
        opening_frames = extract_frames(primary, draft_dir / "opening", count=4, opening_seconds=3.0)

    eff_sub_pos = resolve_subtitle_position(cfg.sub_position, cfg.platform, explicit=cfg.sub_position_explicit)
    print("[draft] Analyzing visuals with Gemini Vision (no TTS spent)...", file=sys.stderr, flush=True)
    vision_data = analyze_frames_and_write_script(
        frames,
        info["duration"],
        tone=cfg.tone,
        note=cfg.note,
        length_scale=cfg.length_scale,
        cover_line_count=3,
        callout_count=cfg.callout_count if cfg.enable_callouts else 0,
        variants=cfg.variants,
        dialogue=cfg.dialogue or bool(cfg.voice_b),
        key_ring=key_ring,
    )

    raw_script = cfg.script_override.strip() or vision_data["script"]
    raw_script, tagged = separate_voice_directions(raw_script, cfg.tts_tagged_text)
    display_script = strip_dialogue_markers(raw_script)
    norm = normalize_voice_script(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
    tts_text = norm.tts_text if norm else raw_script
    cover_lines = resolve_cover_lines(cfg, display_script, vision_data)
    product_boxes = vision_data.get("product_boxes") or []

    placement = choose_adaptive_cover_layout(
        opening_frames,
        width,
        height,
        requested_position=cfg.cover_position,
        subtitle_position=eff_sub_pos,
        subtitles_enabled=cfg.enable_subtitles,
        product_boxes=product_boxes,
        platform=cfg.platform,
    )

    font_family, fonts_dir, _ = detect_thai_font(cfg.font_name)
    preview_jpg = cfg.output_dir / f"{stem}_cover_preview.jpg"
    if cfg.enable_cover and cover_lines:
        render_cover_preview_jpg(
            opening_frames[min(1, len(opening_frames) - 1)],
            preview_jpg,
            width=width,
            height=height,
            lines=cover_lines,
            style=cfg.cover_style,
            font=font_family,
            fonts_dir=fonts_dir,
            position=placement["position"],
            adaptive_layout=placement,
            cover_custom=cfg.cover_custom or None,
            watermark=cfg.watermark,
            platform=cfg.platform,
        )

    social_files = (
        write_social_pack(cfg.output_dir, stem, vision_data.get("social_pack"), product_name=vision_data.get("product_name", ""))
        if cfg.export_social else None
    )

    draft = {
        "ok": True,
        "mode": "draft",
        "photo_mode": is_photo_mode,
        "source_video": str(primary),
        "source_info": info,
        "platform": cfg.platform,
        "aspect": cfg.aspect,
        "product_name": vision_data.get("product_name", ""),
        "raw_script": raw_script,
        "tts_tagged_text": tagged or "",
        "display_script": display_script,
        "tts_script": tts_text,
        "normalization_rules": norm.rules_applied if norm else [],
        "cover_style": cfg.cover_style,
        "cover_lines": cover_lines,
        "cover_placement": placement,
        "visual_callouts": cfg.callouts_override or vision_data.get("visual_callouts") or [],
        "product_boxes": product_boxes,
        "social_pack": vision_data.get("social_pack") or {},
        "social_files": social_files,
        "variants": vision_data.get("variants") or [],
        "cover_preview_jpg": str(preview_jpg) if preview_jpg.is_file() else None,
        "elapsed_seconds": round(time.time() - started, 2),
    }
    draft_path = cfg.output_dir / f"{stem}_draft.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    draft["draft_path"] = str(draft_path)
    append_usage_log(cfg.output_dir, {
        "cmd": "draft",
        "stem": stem,
        "vision_calls": 1,
        "tts_chars": 0,
        "tts_calls": 0,
        "elapsed_seconds": draft["elapsed_seconds"],
        "api_key_slot": vision_data.get("api_key_slot"),
    })
    return draft


# ---------------------------------------------------------------------------
# Stage 2 Command: `render` (Full End-to-End v4 Pipeline)
# ---------------------------------------------------------------------------


def run_autocute(cfg: AutoCuteConfig) -> dict[str, Any]:
    """Execute full SJ88 AutoCute v4 pipeline (video or photo-to-reel) and return manifest."""
    started = time.time()
    key_ring = make_key_ring(cfg.api_keys_raw)

    raw_videos, raw_images = discover_input_media(cfg.input_path)
    is_photo_mode = (not raw_videos and bool(raw_images))
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    eff_sub_pos = resolve_subtitle_position(cfg.sub_position, cfg.platform, explicit=cfg.sub_position_explicit)
    font_family, fonts_dir, font_ttf = detect_thai_font(cfg.font_name)
    whisper_lang = get_language_profile(cfg.target_lang)["whisper_code"]

    # --- Photo-to-Reel Mode (product photos only -> 9:16 commercial reel) ---
    if is_photo_mode:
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
        ) if not cfg.script_override.strip() else empty_vision_result(script=cfg.script_override)

        raw_script = cfg.script_override.strip() or vision_data["script"]
        raw_script, tagged = separate_voice_directions(raw_script, cfg.tts_tagged_text)
        display_script = strip_dialogue_markers(raw_script)
        norm = normalize_voice_script(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
        tts_script = norm.tts_text if norm else raw_script
        if tagged and cfg.target_lang == "th":
            tagged = normalize_voice_script(tagged, cfg.pronunciation_file).tts_text
        raw_wav = cache_dir / "voice_raw.wav"
        voice_wav = cfg.output_dir / f"{base_stem}_voice.wav"

        print(f"[photo-reel] Synthesizing Google TTS 3.8 ({cfg.voice}, lang={cfg.target_lang})...", file=sys.stderr, flush=True)
        tts_receipt = synthesize_single_or_dialogue(
            tts_script,
            voice_a=cfg.voice, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
            tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
            tagged_text=tagged,
            key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
        )
        raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
        bgm_resolved = resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, raw_dur, cache_dir)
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
        cover_lines = resolve_cover_lines(cfg, display_script, vision_data)
        if cfg.callouts_by_output and len(cfg.callouts_by_output) != 1:
            raise ValueError("โหมดภาพนิ่งหนึ่ง output ต้องมี callouts_by_output หนึ่งรายการ")
        raw_callouts = (cfg.callouts_by_output[0] if cfg.callouts_by_output else cfg.callouts_override) or vision_data.get("visual_callouts") or []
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
        burn_enc, sub_meta, cover_rec, callouts_app, _, thumb_out, brand_meta = render_overlays_and_burn(
            muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
            width=width, height=height, final_duration=final_dur,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
            anchors=anchors, opening_frames=opening_frames, product_boxes=vision_data.get("product_boxes") or [],
            cover_lines=cover_lines, raw_callouts=raw_callouts,
            enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=eff_sub_pos,
            font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
            highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
            enable_cover=cfg.enable_cover, cover_style=cfg.cover_style, cover_position=cfg.cover_position,
            cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
            cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
            watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
            end_card=cfg.end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
            platform=cfg.platform, animate_overlays=cfg.animate_overlays,
            text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
            progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
            font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
            cover_art_path=cfg.cover_art_path,
            cover_text_hash=cfg.cover_text_hash,
        )
        qa_rep = run_qa_audit(
            final_mp4=final_mp4, clean_mp4=muxed_mp4, srt_path=srt_path if cfg.enable_subtitles else None,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script), asr_observed_text=asr_observed,
            cover_receipt=cover_rec, allowed_context=f"{cfg.note} {vision_data.get('product_name', '')}",
            qa_sheet_path=cfg.output_dir / f"{base_stem}_qa_sheet.jpg", platform=cfg.platform,
        ) if cfg.run_verify else {"skipped": True}

        dump_cache_state({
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
            "tts_tagged_text": tagged or "",
            "tone_profile": cfg.tone_profile, "delivery_style": cfg.delivery_style, "sfx": cfg.sfx, "bgm_mood": cfg.bgm_mood,
            "platform": cfg.platform, "animate_overlays": cfg.animate_overlays, "watermark": cfg.watermark,
            "logo_path": str(cfg.logo_path) if cfg.logo_path else "", "logo_pos": cfg.logo_pos,
            "end_card": cfg.end_card, "end_card_sub": cfg.end_card_sub, "end_card_sec": cfg.end_card_sec,
            "note": cfg.note, "product_name": vision_data.get("product_name", ""),
        }, cache_dir / "state.json")

        out_entry = {
            "index": 1, "photo_mode": True, "final_mp4": str(final_mp4), "final_sha256": sha256_file(final_mp4),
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
        manifest = stamp_manifest(manifest)
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if cfg.export_zip:
            manifest["zip_export"] = export_deliverable_zip(manifest, cfg.output_dir / f"{base_stem}_deliverables.zip")
            manifest = stamp_manifest(manifest)
            mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        append_usage_log(cfg.output_dir, {
            "cmd": "render_photo_reel",
            "stem": base_stem,
            "elapsed_seconds": manifest["total_elapsed_seconds"],
            "qa_passed": qa_rep.get("passed"),
            "vision_calls": 0 if cfg.script_override.strip() else 1,
            "tts_chars": len(strip_dialogue_markers(tts_script)),
            "tts_calls": 1,
            "api_key_slot": tts_receipt.get("api_key_slot"),
            "whisper_sec": float((whisper_meta or {}).get("elapsed_seconds") or 0.0),
        })
        return manifest

    # --- Standard Video Pipeline ---
    raw_inputs = raw_videos
    first_info = probe_video(raw_inputs[0])
    width, height = resolve_aspect_dimensions(int(first_info["width"]), int(first_info["height"]), cfg.aspect)

    input_videos = list(raw_inputs)
    chroma_info: dict[str, Any] = {"enabled": False}
    if cfg.chroma_bg and Path(cfg.chroma_bg).is_file():
        print("[pre] Compositing green-screen inputs over background...", file=sys.stderr, flush=True)
        chroma_dir = cfg.output_dir / ".cache" / "_chroma"
        composited: list[Path] = []
        enc_g = "libx264"
        for idx, vp in enumerate(raw_inputs):
            out_g = chroma_dir / f"green_{idx:02d}_{vp.stem}.mp4"
            enc_g = composite_green(
                vp, Path(cfg.chroma_bg), out_g, width, height,
                key_color=cfg.chroma_key, similarity=cfg.chroma_similarity,
                blend=cfg.chroma_blend, despill=cfg.chroma_despill,
            )
            composited.append(out_g)
        input_videos = composited
        chroma_info = {"enabled": True, "background": str(cfg.chroma_bg), "key_color": cfg.chroma_key, "encoder": enc_g}

    sources: list[dict[str, Any]] = []
    paths_by_idx: dict[int, Path] = {}
    for idx, vpath in enumerate(input_videos):
        info = probe_video(vpath)
        sources.append({
            "index": idx, "name": vpath.name, "path": str(vpath),
            "seconds": info["duration"], "width": info["width"], "height": info["height"],
            "fps": info["fps"], "has_audio": info["has_audio"],
        })
        paths_by_idx[idx] = vpath

    b_sources: list[dict[str, Any]] = []
    if cfg.b_roll_path:
        b_videos = discover_input_videos(cfg.b_roll_path)
        for offset, bp in enumerate(b_videos):
            idx = len(sources) + offset
            binfo = probe_video(bp)
            b_sources.append({
                "index": idx, "name": bp.name, "path": str(bp),
                "seconds": binfo["duration"], "width": binfo["width"], "height": binfo["height"],
            })
            paths_by_idx[idx] = bp

    # Optional v4 CV Shot Quality Scorer
    shot_quality: dict[str, Any] = {"available": False}
    if cfg.auto_trim_junk or cfg.hook_best_shot or cfg.auto_rescue:
        print("[cv] Scoring video timeline (sharpness, exposure, scene cuts, best hook)...", file=sys.stderr, flush=True)
        shot_quality = score_video_timeline(input_videos[0])
    rescue_vf = shot_quality.get("rescue_filter", "") if (cfg.auto_rescue and shot_quality.get("needs_exposure_rescue")) else ""

    cut_mode = cfg.cut_mode.strip().lower()
    if cut_mode == "auto":
        if b_sources:
            cut_mode = "abroll"
        elif cfg.outputs_max or len(sources) > 1 or cfg.outputs > 1:
            cut_mode = "autocute"
        elif cfg.audio_mode == "ai" or cfg.voice_file:
            cut_mode = "beat"
        else:
            cut_mode = "smart"

    draft_data: dict[str, Any] = {}
    if cfg.from_draft and Path(cfg.from_draft).is_file():
        draft_data = json.loads(Path(cfg.from_draft).read_text(encoding="utf-8"))

    timeline_data: dict[str, Any] = {}
    if cfg.from_timeline and Path(cfg.from_timeline).is_file():
        timeline_data = load_timeline_json(Path(cfg.from_timeline))

    voice_cycle = [v for v in cfg.voices if v.strip()] or [cfg.voice]

    pre_plans: list[dict[str, Any]] | None = None
    cut_stats: dict[str, Any] = {"mode": cut_mode, "source_seconds": sources[0]["seconds"]}
    if cut_mode == "autocute":
        target_sec = cfg.target_sec if cfg.target_sec > 0 else min(24.0, sum(s["seconds"] for s in sources))
        if cfg.outputs_max:
            pre_plans, cut_stats = plan_autocute_maximum(
                [float(s["seconds"]) for s in sources], target_sec, cfg.seg_min, cfg.seg_max, cfg.seed
            )
            if not pre_plans:
                sug = cut_stats.get("suggested_target_seconds")
                raise ValueError(
                    f"ฟุตเทจยาวรวม {cut_stats['input_seconds']}s ไม่พอสร้างคลิปเต็มความยาว {target_sec}s"
                    + (f" — ลองปรับ --target-sec {sug}" if sug else "")
                )
        else:
            pre_plans, cut_stats = plan_varied_autocute_outputs(
                sources, cfg.outputs, target_sec, cfg.seg_min, cfg.seg_max, cfg.seed
            )
            if any(p.get("short") for p in pre_plans):
                raise ValueError("ฟุตเทจไม่พอสร้างช็อตที่ไม่ซ้ำภายในคลิปตามความยาวที่กำหนด")
    elif cut_mode == "abroll":
        if not b_sources:
            raise ValueError("โหมด --cut-mode abroll ต้องระบุคลิป B-Roll ผ่าน --b-roll")
        pre_plans = [
            plan_abroll_segments(sources[0]["seconds"], b_sources, a_sec=cfg.ab_a_sec, b_sec=cfg.ab_b_sec, seed=cfg.seed + k)
            for k in range(max(1, cfg.outputs))
        ]
        cut_stats = {"mode": "abroll", "a_seconds": sources[0]["seconds"], "b_clips": len(b_sources)}

    shared_vision: dict[str, Any] | None = None
    variant_specs: list[dict[str, Any] | None] = [None]
    if cfg.variants > 1 and pre_plans is None and cfg.audio_mode == "ai" and not cfg.voice_file:
        if draft_data and draft_data.get("variants"):
            shared_vision = draft_data
        else:
            v_frames = extract_frames(input_videos[0], cfg.output_dir / ".cache" / raw_inputs[0].stem / "variant_frames", count=8)
            print(f"[variants] Generating {cfg.variants} Hook A/B/C variants in 1 Gemini Vision call...", file=sys.stderr, flush=True)
            shared_vision = analyze_frames_and_write_script(
                v_frames, sources[0]["seconds"], tone=cfg.tone, note=cfg.note, length_scale=cfg.length_scale,
                cover_line_count=3, callout_count=cfg.callout_count if cfg.enable_callouts else 0,
                variants=cfg.variants, dialogue=cfg.dialogue or bool(cfg.voice_b), key_ring=key_ring,
            )
        variant_specs = list((shared_vision.get("variants") or [])[:cfg.variants]) or [None]
        n_outputs = len(variant_specs)
    else:
        n_outputs = len(pre_plans) if pre_plans is not None else max(1, cfg.outputs)
        variant_specs = [None] * n_outputs

    if cfg.cover_art_paths:
        if len(cfg.cover_art_paths) != n_outputs:
            raise ValueError(f"ต้องระบุ cover_art_paths ให้ครบ {n_outputs} ภาพ ตามจำนวนเอาต์พุต")
        if len({str(Path(p).resolve()) for p in cfg.cover_art_paths}) != n_outputs:
            raise ValueError("ภาพปกของแต่ละเอาต์พุตต้องเป็นไฟล์แยกกัน")
        missing_covers = [str(p) for p in cfg.cover_art_paths if not Path(p).is_file()]
        if missing_covers:
            raise FileNotFoundError("ไม่พบภาพปก: " + ", ".join(missing_covers))
    elif cfg.cover_art_path and n_outputs > 1:
        raise ValueError("หลายเอาต์พุตต้องระบุ cover_art_paths แยกตามแต่ละคลิป")
    if cfg.callouts_by_output and len(cfg.callouts_by_output) != n_outputs:
        raise ValueError(f"ต้องระบุ callouts_by_output ให้ครบ {n_outputs} รายการ ตามจำนวนเอาต์พุต")

    outputs_summary: list[dict[str, Any]] = []

    for out_idx in range(1, n_outputs + 1):
        clip_started = time.time()
        output_cover_art = Path(cfg.cover_art_paths[out_idx - 1]) if cfg.cover_art_paths else cfg.cover_art_path
        output_callouts = cfg.callouts_by_output[out_idx - 1] if cfg.callouts_by_output else cfg.callouts_override
        v_spec = variant_specs[out_idx - 1]
        if cfg.sku.strip():
            stem = allocate_sku_stem(cfg.output_dir, cfg.sku)
        elif v_spec is not None:
            stem = f"{raw_inputs[0].stem}_var{v_spec['label']}"
        elif n_outputs == 1:
            stem = raw_inputs[0].stem
        else:
            stem = f"{raw_inputs[0].stem}_cut{out_idx:02d}"

        cache_dir = cfg.output_dir / ".cache" / stem
        cache_dir.mkdir(parents=True, exist_ok=True)

        if v_spec is not None and not cfg.voices:
            voice_id = cfg.voice if out_idx == 1 else VARIANT_VOICE_ROTATION[(out_idx - 1) % len(VARIANT_VOICE_ROTATION)]
            eff_cover_style = cfg.cover_style if out_idx == 1 else VARIANT_COVER_ROTATION[(out_idx - 1) % len(VARIANT_COVER_ROTATION)]
        else:
            voice_id = voice_cycle[(out_idx - 1) % len(voice_cycle)]
            eff_cover_style = cfg.cover_style

        pacing_meta: dict[str, Any] = {"strategy": "natural", "effective_voice_speed": cfg.voice_speed, "video_tempo": 1.0}
        sfx_meta: dict[str, Any] = {"sfx_used": False, "event_count": 0}
        sfx_events_applied: list[tuple[float, str]] = []
        compliance_meta: dict[str, Any] = {"profile": cfg.compliance, "passed": True, "blocker_count": 0, "warning_count": 0, "violations": []}
        reframe_meta: dict[str, Any] = {"fit_mode": cfg.fit_mode, "cx": 0.5, "cy": 0.5, "strategy": "center"}
        social_pack: dict[str, Any] = {}
        vision_data: dict[str, Any] = {}
        product_boxes: list[dict[str, Any]] = []
        cut_base_saved: Path | None = None
        eff_end_card = cfg.end_card

        # Branch A: Original Audio Mode
        tagged = None
        if cfg.audio_mode == "original":
            print(f"[{out_idx}/{n_outputs}] Original-audio mode: prepare sound and video...", file=sys.stderr, flush=True)
            prep_mp4 = cache_dir / "orig_prepared.mp4"
            orig_wav = cache_dir / "orig_16k.wav"
            if cut_mode == "autocute" and pre_plans is not None:
                plan = pre_plans[out_idx - 1]
                if not plan.get("segments"):
                    raise ValueError("ไม่มีช็อตสำหรับเอาต์พุตนี้")
                cut_mp4 = cache_dir / "cut_base.mp4"
                cut_encoder = render_cut(
                    paths_by_idx, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                    fit_mode=cfg.fit_mode, motion=cfg.motion, transition=cfg.transition,
                    transition_sec=cfg.transition_sec, extra_vf=rescue_vf, include_original_audio=True,
                )
                cut_base_saved = cut_mp4
                # Silence trimming after montage would remove arbitrary planned shots.
                prep_meta = prepare_original_media(cut_mp4, prep_mp4, orig_wav, trim_silence=False, reduce_noise=cfg.reduce_noise)
                prep_meta["trim_silence_requested"] = bool(cfg.trim_silence)
                prep_meta["trim_silence_skipped_reason"] = "preserve_montage_shots" if cfg.trim_silence else ""
                muxed_mp4 = prep_mp4
                mux_info = {"mode": "original_per_segment", "fit": "exact", "duration": prep_meta["processed_duration"]}
            else:
                prep_meta = prepare_original_media(
                    input_videos[0], prep_mp4, orig_wav,
                    trim_silence=cfg.trim_silence, reduce_noise=cfg.reduce_noise,
                )
            if cut_mode == "abroll" and b_sources:
                plan = plan_abroll_segments(prep_meta["processed_duration"], b_sources, a_sec=cfg.ab_a_sec, b_sec=cfg.ab_b_sec, seed=cfg.seed)
                ab_paths = {**paths_by_idx, 0: prep_mp4}
                cut_mp4 = cache_dir / "cut_base.mp4"
                cut_encoder = render_cut(
                    ab_paths, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                    fit_mode=cfg.fit_mode, motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
                )
                cut_base_saved = cut_mp4
                muxed_mp4 = cache_dir / "muxed.mp4"
                mux_info = mux_video_and_audio(cut_mp4, orig_wav, muxed_mp4, mode="replace")
            elif cut_mode != "autocute" or pre_plans is None:
                plan = {"segments": [], "seconds": prep_meta["processed_duration"]}
                cut_encoder = "copy"
                cut_base_saved = prep_mp4
                muxed_mp4 = prep_mp4
                mux_info = {
                    "mode": "original", "fit": "exact", "duration": prep_meta["processed_duration"],
                    "source_seconds": prep_meta["source_duration"], "voice_seconds": prep_meta["processed_duration"],
                }

            # A text-only generated cover still needs a transcript even when
            # subtitles are disabled. An image cover does not need ASR.
            needs_transcript = cfg.enable_subtitles or (
                cfg.enable_cover and not output_cover_art and not cfg.cover_lines_override
            )
            if needs_transcript:
                anchors, anchor_mode, whisper_meta = anchors_from_audio(
                    orig_wav, "", whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
                )
            else:
                anchors, anchor_mode, whisper_meta = [], "skipped", {"asr_text": "", "reason": "subtitles_disabled"}
            display_script = cfg.script_override.strip() or whisper_meta.get("asr_text", "") or "(original audio; no transcript)"
            tts_script = display_script
            tts_receipt: dict[str, Any] = {"provider": "original_audio", "tts_used": False, "audio_cleanup": prep_meta}
            voice_wav = cfg.output_dir / f"{stem}_voice.wav"
            shutil.copyfile(orig_wav, voice_wav)
            opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)
            raw_callouts = list(output_callouts)
            cover_lines = resolve_cover_lines(cfg, display_script, vision_data)
            final_duration = float(mux_info["duration"])
            asr_observed = whisper_meta.get("asr_text", "")

        # Branch B: AutoClip Voice-File Mode (`--voice-file`)
        elif cfg.voice_file and Path(cfg.voice_file).is_file():
            print(f"[{out_idx}/{n_outputs}] AutoClip voice-file mode: mastering audio + Whisper alignment...", file=sys.stderr, flush=True)
            voice_wav = cfg.output_dir / f"{stem}_voice.wav"
            vf_dur = media_duration(Path(cfg.voice_file))
            bgm_resolved = resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, vf_dur, cache_dir)
            dsp_meta = process_voice_audio(
                Path(cfg.voice_file), voice_wav,
                speed=cfg.voice_speed, pitch=cfg.voice_pitch, gain_db=cfg.voice_gain_db,
                tail_pad_sec=0.30, bgm_path=bgm_resolved, bgm_volume=cfg.bgm_volume, bgm_ducking=cfg.bgm_ducking,
                master_preset=cfg.audio_master,
            )
            anchors, anchor_mode, whisper_meta = anchors_from_audio(
                voice_wav, cfg.script_override, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
            )
            asr_observed = whisper_meta.get("asr_text", "")
            display_script = cfg.script_override.strip() or asr_observed
            tts_script = display_script
            tts_receipt = {"provider": "voice_file", "tts_used": False, "source_audio": str(cfg.voice_file), "dsp": dsp_meta}

            frames = extract_frames(input_videos[0], cache_dir / "frames", count=6)
            rcx, rcy, rstrat = compute_smart_reframe_center(frames, [])
            reframe_meta = {"fit_mode": cfg.fit_mode, "cx": rcx, "cy": rcy, "strategy": rstrat}
            if cut_mode == "autocute" and pre_plans is not None:
                if cfg.outputs_max:
                    plan = pre_plans[out_idx - 1]
                else:
                    voice_plans, _ = plan_varied_autocute_outputs(
                        sources, 1, float(dsp_meta["duration_seconds"]), cfg.seg_min, cfg.seg_max,
                        cfg.seed + (out_idx - 1) * 104729,
                    )
                    plan = voice_plans[0]
                    if plan.get("short"):
                        raise ValueError("ฟุตเทจไม่พอสำหรับความยาวไฟล์เสียงโดยไม่ซ้ำภายในคลิป")
            else:
                plan = plan_beat_synced_cuts(
                    sources[0]["seconds"], dsp_meta["duration_seconds"], anchors,
                    usable_start=shot_quality.get("usable_start", 0.0) if cfg.auto_trim_junk else 0.0,
                    usable_end=shot_quality.get("usable_end") if cfg.auto_trim_junk else None,
                    best_hook_window=shot_quality.get("best_hook") if cfg.hook_best_shot else None,
                )
            cut_mp4 = cache_dir / "cut_base.mp4"
            cut_encoder = render_cut(
                paths_by_idx, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                fit_mode=cfg.fit_mode, reframe_cx=rcx, reframe_cy=rcy,
                motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
            )
            cut_base_saved = cut_mp4
            muxed_mp4 = cache_dir / "muxed.mp4"
            mux_info = mux_video_and_audio(cut_mp4, voice_wav, muxed_mp4, mode=cfg.mix_mode, original_volume=cfg.original_volume)
            final_duration = float(mux_info["duration"] or dsp_meta["duration_seconds"])
            opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)
            raw_callouts = list(output_callouts)
            hooks = choose_spoken_hooks(display_script, max_lines=3)
            cover_lines = clean_cover_lines(
                cfg.cover_lines_override or ((hooks.get("selected_hook") or {}).get("lines") or []), 3
            ) if cfg.enable_cover else []

        # Branch C: AI Dubbing Mode
        else:
            audio_first = (cut_mode == "beat")
            if not audio_first:
                plan = pre_plans[out_idx - 1] if pre_plans is not None else (
                    plan_smart_beats(sources[0]["seconds"]) if cut_mode == "smart" else {"segments": [], "seconds": sources[0]["seconds"]}
                )
                if cut_mode in {"smart", "autocute", "abroll"} and plan.get("segments"):
                    print(f"[{out_idx}/{n_outputs}] Cutting video ({cut_mode})...", file=sys.stderr, flush=True)
                    pre_frames = extract_frames(input_videos[0], cache_dir / "reframe_frames", count=4)
                    rcx, rcy, rstrat = compute_smart_reframe_center(pre_frames, [])
                    reframe_meta = {"fit_mode": cfg.fit_mode, "cx": rcx, "cy": rcy, "strategy": rstrat}
                    cut_mp4 = cache_dir / "cut_base.mp4"
                    cut_encoder = render_cut(
                        paths_by_idx, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                        fit_mode=cfg.fit_mode, reframe_cx=rcx, reframe_cy=rcy,
                        motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
                    )
                    cut_base_saved = cut_mp4
                    analysis_video = cut_mp4
                else:
                    cut_encoder = "copy"
                    cut_base_saved = input_videos[0]
                    analysis_video = input_videos[0]
            else:
                plan = {}
                cut_encoder = "pending"
                analysis_video = input_videos[0]

            analysis_info = probe_video(analysis_video)
            print(f"[{out_idx}/{n_outputs}] Extracting frames for Vision & ROI analysis...", file=sys.stderr, flush=True)
            frames = extract_frames(analysis_video, cache_dir / "frames", count=8)

            if shared_vision is not None:
                vision_data = shared_vision
            elif draft_data:
                vision_data = {
                    "product_name": draft_data.get("product_name", ""),
                    "script": draft_data.get("raw_script") or draft_data.get("display_script", ""),
                    "cover_lines": draft_data.get("cover_lines") or [],
                    "visual_callouts": draft_data.get("visual_callouts") or [],
                    "product_boxes": draft_data.get("product_boxes") or [],
                    "social_pack": draft_data.get("social_pack") or {},
                }
            else:
                need_vision = (
                    not cfg.script_override.strip()
                    or (cfg.enable_cover and cfg.cover_source == "vision" and not cfg.cover_lines_override)
                    or (cfg.enable_callouts and not output_callouts)
                    or audio_first
                )
                if need_vision:
                    print(f"[{out_idx}/{n_outputs}] Analyzing visuals & writing script...", file=sys.stderr, flush=True)
                    vision_data = analyze_frames_and_write_script(
                        frames, analysis_info["duration"], tone=cfg.tone, note=cfg.note, length_scale=cfg.length_scale,
                        cover_line_count=3, callout_count=cfg.callout_count if cfg.enable_callouts else 0,
                        dialogue=cfg.dialogue or bool(cfg.voice_b),
                        hook_framework=cfg.hook_framework, loop_ending=cfg.loop_ending, key_ring=key_ring,
                    )

            if timeline_data:
                tl_script = (timeline_data.get("script") or {}).get("display") or ""
                tl_cover = (timeline_data.get("cover") or {}).get("lines") or []
                tl_callouts = timeline_data.get("visual_callouts") or []
                tl_end = ((timeline_data.get("branding") or {}).get("end_card") or {}).get("cta_text") or ""
                vision_data = {
                    "product_name": vision_data.get("product_name", ""),
                    "script": tl_script or vision_data.get("script", ""),
                    "cover_lines": tl_cover or vision_data.get("cover_lines") or [],
                    "visual_callouts": tl_callouts or vision_data.get("visual_callouts") or [],
                    "product_boxes": vision_data.get("product_boxes") or [],
                    "social_pack": vision_data.get("social_pack") or {},
                }
                if tl_end and not eff_end_card:
                    eff_end_card = tl_end

            raw_script = cfg.script_override.strip() or (v_spec["script"] if v_spec else vision_data.get("script", ""))
            authored_tags = cfg.tts_tagged_text or (draft_data.get("tts_tagged_text") if cfg.from_draft and not cfg.script_override.strip() else None)
            raw_script, tagged = separate_voice_directions(raw_script, authored_tags)
            raw_callouts = output_callouts or (v_spec["visual_callouts"] if v_spec else (vision_data.get("visual_callouts") or []))
            cover_lines = resolve_cover_lines(cfg, strip_dialogue_markers(raw_script), vision_data, variant_cover=(v_spec["cover_lines"] if v_spec else None))

            # v5 Pre-TTS E-Commerce Compliance Guard (TikTok Shop / Shopee / Thai FDA)
            if cfg.compliance and cfg.compliance != "none":
                if cfg.auto_safe_rewrite:
                    print(f"[{out_idx}/{n_outputs}] Running compliance guard & auto-safe rewrite ({cfg.compliance})...", file=sys.stderr, flush=True)
                    cw = auto_rewrite_compliant(
                        script=raw_script, cover_lines=cover_lines, callouts=raw_callouts,
                        end_card=eff_end_card, profile=cfg.compliance, key_ring=key_ring,
                    )
                    raw_script = cw["script"]
                    cover_lines = cw["cover_lines"]
                    raw_callouts = cw["callouts"]
                    eff_end_card = cw["end_card"]
                    compliance_meta = {**cw["audit"], "rewritten": cw["rewritten"]}
                else:
                    compliance_meta = audit_compliance(
                        {"script": raw_script, "cover_lines": cover_lines, "callouts": raw_callouts, "end_card": eff_end_card},
                        profile=cfg.compliance,
                    )

            display_script = strip_dialogue_markers(raw_script)
            norm = normalize_voice_script(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
            tts_script = norm.tts_text if norm else raw_script
            if tagged and cfg.target_lang == "th":
                tagged = normalize_voice_script(tagged, cfg.pronunciation_file).tts_text
            norm_rules = norm.rules_applied if norm else []
            product_boxes = vision_data.get("product_boxes") or []
            social_pack = vision_data.get("social_pack") or {}

            rcx, rcy, rstrat = compute_smart_reframe_center(frames, product_boxes)
            reframe_meta = {"fit_mode": cfg.fit_mode, "cx": rcx, "cy": rcy, "strategy": rstrat}

            raw_wav = cache_dir / "voice_raw.wav"
            voice_wav = cfg.output_dir / f"{stem}_voice.wav"
            tts_attempts = 2 if cfg.self_retry_tts else 1
            anchors: list[tuple[float, float, str]] = []
            anchor_mode = "none"
            whisper_meta: dict[str, Any] = {}
            asr_observed = ""
            tts_receipt: dict[str, Any] = {}
            dsp_meta: dict[str, Any] = {}

            for attempt_no in range(1, tts_attempts + 1):
                label = f" (retry {attempt_no})" if attempt_no > 1 else ""
                print(f"[{out_idx}/{n_outputs}] Synthesizing Google TTS 3.8 ({voice_id}, lang={cfg.target_lang}){label}...", file=sys.stderr, flush=True)
                tts_receipt = synthesize_single_or_dialogue(
                    tts_script,
                    voice_a=voice_id, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
                    tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
                    tagged_text=tagged,
                    key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
                )

                raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
                pacing_meta = compute_autofit_pacing(
                    analysis_info["duration"], raw_dur, cfg.voice_speed, enabled=(cfg.fit_pace == "auto" and audio_first),
                )
                if pacing_meta.get("needs_script_tighten") and attempt_no == 1 and not tagged and not cfg.script_override.strip() and not (cfg.dialogue or cfg.voice_b) and cfg.target_lang == "th":
                    target_chars = max(55, int(analysis_info["duration"] * CHARS_PER_SEC * 0.86))
                    print(f"[{out_idx}/{n_outputs}] Voice ({raw_dur:.1f}s) overflows video ({analysis_info['duration']:.1f}s) — tightening script...", file=sys.stderr, flush=True)
                    raw_script = tighten_script_to_fit(raw_script, target_chars, key_ring=key_ring)
                    display_script = strip_dialogue_markers(raw_script)
                    norm = normalize_voice_script(raw_script, pronunciation_file=cfg.pronunciation_file)
                    tts_script = norm.tts_text
                    norm_rules = norm.rules_applied
                    tts_receipt = synthesize_single_or_dialogue(
                        tts_script,
                        voice_a=voice_id, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
                        tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
                        tagged_text=tagged,
                        key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
                    )
                    raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
                    pacing_meta = compute_autofit_pacing(
                        analysis_info["duration"], raw_dur, cfg.voice_speed, enabled=(cfg.fit_pace == "auto" and audio_first)
                    )

                eff_voice_speed = float(pacing_meta["effective_voice_speed"])
                bgm_resolved = resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, raw_dur / max(0.5, eff_voice_speed), cache_dir)
                dsp_meta = process_voice_audio(
                    raw_wav, voice_wav,
                    speed=eff_voice_speed, pitch=cfg.voice_pitch, gain_db=cfg.voice_gain_db,
                    tail_pad_sec=0.35, bgm_path=bgm_resolved, bgm_volume=cfg.bgm_volume, bgm_ducking=cfg.bgm_ducking,
                    master_preset=cfg.audio_master,
                )
                align_wav = raw_wav if (abs(eff_voice_speed - 1.0) < 1e-4 and abs(cfg.voice_pitch) < 1e-4 and not bgm_resolved) else voice_wav
                print(f"[{out_idx}/{n_outputs}] Aligning words with Whisper ({whisper_lang})...", file=sys.stderr, flush=True)
                anchors, anchor_mode, whisper_meta = anchors_from_audio(
                    align_wav, display_script, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
                )
                asr_observed = whisper_meta.get("asr_text", "")
                spoken_ref = strip_dialogue_markers(tts_script)
                sim = text_similarity(spoken_ref, asr_observed) if asr_observed else 1.0
                tts_receipt["pronunciation_similarity"] = sim
                tts_receipt["attempt"] = attempt_no
                if sim >= 0.62 or attempt_no == tts_attempts:
                    break
                print(f"[{out_idx}/{n_outputs}] Low TTS/ASR match ({sim:.2f}), retrying Google TTS 3.8...", file=sys.stderr, flush=True)

            tts_receipt["dsp"] = dsp_meta
            tts_receipt["normalization_rules"] = norm_rules

            video_tempo = float(pacing_meta.get("video_tempo") or 1.0)
            if audio_first:
                print(f"[{out_idx}/{n_outputs}] Cutting video beat-synced (motion={cfg.motion}, tr={cfg.transition}, tempo={video_tempo:.2f}x)...", file=sys.stderr, flush=True)
                if timeline_data and timeline_data.get("video_track"):
                    plan = {"segments": list(timeline_data["video_track"]), "seconds": sum(float(s.get("len", 0)) for s in timeline_data["video_track"])}
                else:
                    scaled_anchors = [(s * video_tempo, e * video_tempo, txt) for s, e, txt in anchors] if abs(video_tempo - 1.0) > 1e-3 else anchors
                    plan = plan_beat_synced_cuts(
                        sources[0]["seconds"],
                        dsp_meta["duration_seconds"] * video_tempo,
                        scaled_anchors,
                        product_boxes=product_boxes,
                        min_shot=(1.8 if (cfg.motion == "dynamic" or cfg.punch_zoom) else 2.3),
                        max_shot=(3.0 if (cfg.motion == "dynamic" or cfg.punch_zoom) else 4.2),
                        usable_start=shot_quality.get("usable_start", 0.0) if cfg.auto_trim_junk else 0.0,
                        usable_end=shot_quality.get("usable_end") if cfg.auto_trim_junk else None,
                        best_hook_window=shot_quality.get("best_hook") if cfg.hook_best_shot else None,
                    )
                cut_mp4 = cache_dir / "cut_base.mp4"
                cut_encoder = render_cut(
                    paths_by_idx, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                    look=cfg.look, fit_mode=cfg.fit_mode, reframe_cx=rcx, reframe_cy=rcy,
                    motion=cfg.motion, punch_zoom=cfg.punch_zoom, transition=cfg.transition, transition_sec=cfg.transition_sec,
                    video_tempo=video_tempo, extra_vf=rescue_vf,
                )
                cut_base_saved = cut_mp4
                base_video = cut_mp4
            else:
                base_video = analysis_video

            if cfg.sfx:
                sfx_events: list[tuple[float, str]] = []
                if timeline_data and timeline_data.get("sfx_track"):
                    sfx_events = [(float(e["time"]), str(e["kind"])) for e in timeline_data["sfx_track"]]
                else:
                    eff_cov_d = resolve_cover_duration(dsp_meta["duration_seconds"], cfg.cover_duration_mode, cfg.cover_duration)
                    if cfg.enable_cover and cover_lines:
                        sfx_events.append((0.04, "impact_sub"))
                        if cfg.cover_duration_mode != "full" and eff_cov_d >= 1.2:
                            sfx_events.append((max(0.5, eff_cov_d - 0.44), "whoosh_out"))
                    for seg_i, seg in enumerate(plan.get("segments") or []):
                        if seg_i >= 1:
                            t_seg = float(seg["start"]) / max(0.5, video_tempo)
                            sfx_events.append((t_seg, "impact_sub" if seg_i == 1 else "whoosh"))
                    for c in raw_callouts:
                        st = float(c.get("start", 0))
                        if st >= 2.5:
                            sfx_events.append((st, "pop"))
                    # Riser + sparkle ding right when the floating yellow basket CTA appears!
                    if cfg.basket_cta.strip() and dsp_meta["duration_seconds"] >= 4.0:
                        t_bask = max(1.6, dsp_meta["duration_seconds"] - 3.2)
                        sfx_events.append((max(0.8, t_bask - 0.46), "riser"))
                        sfx_events.append((t_bask, "ding_cta"))
                sfx_events_applied = list(sfx_events)
                sfx_meta = mix_sfx_into_wav(voice_wav, sfx_events, voice_wav, sfx_volume=cfg.sfx_volume)

            print(f"[{out_idx}/{n_outputs}] Muxing edited video + mastered voice ({dsp_meta['duration_seconds']}s)...", file=sys.stderr, flush=True)
            muxed_mp4 = cache_dir / "muxed.mp4"
            mux_info = mux_video_and_audio(
                base_video, voice_wav, muxed_mp4, mode=cfg.mix_mode, original_volume=cfg.original_volume
            )
            final_duration = float(mux_info["duration"] or dsp_meta["duration_seconds"])
            opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)

        script_path = cfg.output_dir / f"{stem}_script.txt"
        script_path.write_text(display_script + "\n", encoding="utf-8")
        social_files = (
            write_social_pack(cfg.output_dir, stem, social_pack, product_name=vision_data.get("product_name", ""))
            if (cfg.export_social and social_pack) else None
        )

        print(f"[{out_idx}/{n_outputs}] Burning adaptive overlays (platform={cfg.platform})...", file=sys.stderr, flush=True)
        ass_path = cfg.output_dir / f"{stem}_subtitles.ass"
        srt_path = cfg.output_dir / f"{stem}_subtitles.srt"
        final_mp4 = cfg.output_dir / f"{stem}_edited.mp4"
        thumb_path = (cfg.output_dir / f"{stem}_thumbnail.jpg") if cfg.export_thumbnail else None

        burn_encoder, sub_meta, cover_receipt, callouts_applied, rendered_cues, thumb_out, brand_meta = render_overlays_and_burn(
            muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
            width=width, height=height, final_duration=final_duration,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
            anchors=anchors, opening_frames=opening_frames, product_boxes=product_boxes,
            cover_lines=cover_lines, raw_callouts=raw_callouts,
            enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=eff_sub_pos,
            font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
            highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
            enable_cover=cfg.enable_cover, cover_style=eff_cover_style, cover_position=cfg.cover_position,
            cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
            cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
            watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
            end_card=eff_end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
            platform=cfg.platform, animate_overlays=cfg.animate_overlays,
            text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
            progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
            font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
            cover_art_path=output_cover_art,
            cover_text_hash=cfg.cover_text_hash,
        )
        final_info = probe_video(final_mp4)

        timeline_path = export_timeline_json(
            cfg.output_dir / f"{stem}_timeline.json",
            stem=stem, source_video=str(input_videos[0]), width=width, height=height,
            duration=final_duration, platform=cfg.platform, aspect=cfg.aspect,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
            cut_segments=plan.get("segments", []), cover=cover_receipt,
            visual_callouts=callouts_applied, cues=rendered_cues, sfx_events=sfx_events_applied,
            audio={"voice": voice_id, "master_preset": cfg.audio_master, "bgm_mood": cfg.bgm_mood, "sfx": cfg.sfx},
            branding=brand_meta,
        )

        # Persist complete cache state supporting 3-tier incremental `patch` + instant `restyle`
        cache_state = {
            "stem": stem,
            "width": width,
            "height": height,
            "final_duration": final_duration,
            "cut_base_mp4": str(cut_base_saved) if cut_base_saved else str(muxed_mp4),
            "muxed_mp4": str(muxed_mp4),
            "opening_frames": [str(p) for p in opening_frames],
            "display_script": display_script,
            "tts_script": strip_dialogue_markers(tts_script),
            "asr_observed": asr_observed,
            "anchors": anchors,
            "anchor_mode": anchor_mode,
            "product_boxes": product_boxes,
            "cover_lines": cover_lines,
            "cover_art_path": str(output_cover_art) if output_cover_art else "",
            "cover_text_hash": cfg.cover_text_hash,
            "cover_style": eff_cover_style,
            "cover_position": cfg.cover_position,
            "cover_duration": cfg.cover_duration,
            "cover_duration_mode": cfg.cover_duration_mode,
            "cover_custom": sanitize_cover_custom(cfg.cover_custom),
            "visual_callouts": raw_callouts,
            "callout_bg": cfg.callout_bg,
            "sub_style": cfg.sub_style,
            "sub_position": eff_sub_pos,
            "font_size": cfg.font_size,
            "wordsub": cfg.wordsub,
            "bilingual_sub": cfg.bilingual_sub,
            "highlight_keywords": cfg.highlight_keywords,
            "audio_master": cfg.audio_master,
            "target_lang": cfg.target_lang,
            "voice": voice_id,
            "voice_speed": cfg.voice_speed,
            "voice_pitch": cfg.voice_pitch,
            "voice_gain_db": cfg.voice_gain_db,
            "tts_tagged_text": tagged or "",
            "tone_profile": cfg.tone_profile,
            "delivery_style": cfg.delivery_style,
            "sfx": cfg.sfx,
            "sfx_volume": cfg.sfx_volume,
            "bgm_mood": cfg.bgm_mood,
            "bgm_volume": cfg.bgm_volume,
            "mix_mode": cfg.mix_mode,
            "original_volume": cfg.original_volume,
            "platform": cfg.platform,
            "animate_overlays": cfg.animate_overlays,
            "text_anim": cfg.text_anim,
            "sub_anim": cfg.sub_anim,
            "anim_speed": cfg.anim_speed,
            "progress_bar": cfg.progress_bar,
            "basket_cta": cfg.basket_cta,
            "reaction_icons": cfg.reaction_icons,
            "look": cfg.look,
            "watermark": cfg.watermark,
            "logo_path": str(cfg.logo_path) if cfg.logo_path else "",
            "logo_pos": cfg.logo_pos,
            "logo_scale": cfg.logo_scale,
            "end_card": cfg.end_card,
            "end_card_sub": cfg.end_card_sub,
            "end_card_sec": cfg.end_card_sec,
            "note": cfg.note,
            "product_name": vision_data.get("product_name", ""),
        }
        dump_cache_state(cache_state, cache_dir / "state.json")

        qa_report: dict[str, Any] = {"skipped": True}
        if cfg.run_verify:
            print(f"[{out_idx}/{n_outputs}] Running automated QA Gate & Contact Sheet...", file=sys.stderr, flush=True)
            qa_report = run_qa_audit(
                final_mp4=final_mp4, clean_mp4=muxed_mp4, srt_path=srt_path if cfg.enable_subtitles else None,
                display_script=display_script, tts_script=strip_dialogue_markers(tts_script), asr_observed_text=asr_observed,
                cover_receipt=cover_receipt, allowed_context=f"{cfg.note} {vision_data.get('product_name', '')}",
                qa_sheet_path=cfg.output_dir / f"{stem}_qa_sheet.jpg", platform=cfg.platform,
            )

        if not cfg.keep_cache and not cfg.export_matrix:
            shutil.rmtree(cache_dir, ignore_errors=True)

        outputs_summary.append({
            "index": out_idx,
            "variant_label": v_spec["label"] if v_spec else None,
            "variant_angle": v_spec["angle"] if v_spec else None,
            "sku": cfg.sku or None,
            "final_mp4": str(final_mp4),
            "final_sha256": sha256_file(final_mp4),
            "final_probe": final_info,
            "thumbnail_jpg": thumb_out,
            "timeline_json": timeline_path,
            "voice_wav": str(voice_wav),
            "script_txt": str(script_path),
            "subtitles_srt": str(srt_path) if cfg.enable_subtitles else None,
            "subtitles_ass": str(ass_path),
            "cache_dir": str(cache_dir) if cfg.keep_cache else None,
            "product_name": vision_data.get("product_name", ""),
            "display_script": display_script,
            "tts_script": strip_dialogue_markers(tts_script),
            "script": display_script,
            "social_pack": social_pack,
            "social_files": social_files,
            "compliance": compliance_meta if cfg.compliance != "none" else None,
            "audio_mode": "voice_file" if cfg.voice_file else cfg.audio_mode,
            "audio_master": cfg.audio_master,
            "target_lang": cfg.target_lang,
            "bilingual_sub": cfg.bilingual_sub or None,
            "cut_mode": cut_mode,
            "cut_segments": plan.get("segments", []),
            "cut_encoder": cut_encoder,
            "burn_encoder": burn_encoder,
            "platform": cfg.platform,
            "aspect": cfg.aspect,
            "reframe": reframe_meta,
            "shot_quality": shot_quality if shot_quality.get("available") else None,
            "branding": brand_meta,
            "motion": cfg.motion,
            "transition": cfg.transition,
            "pacing": pacing_meta,
            "sfx": sfx_meta,
            "chroma": chroma_info,
            "tts": tts_receipt,
            "mux": mux_info,
            "cover": cover_receipt,
            "visual_callouts": callouts_applied,
            "product_boxes": product_boxes,
            "subtitles": {
                "enabled": cfg.enable_subtitles, "wordsub": cfg.wordsub, "anchor_mode": anchor_mode,
                "whisper": {k: v for k, v in whisper_meta.items() if k != "asr_text"}, **sub_meta,
            },
            "qa": qa_report,
            "elapsed_seconds": round(time.time() - clip_started, 2),
        })

        # v5 One-Shot Multi-Platform Export Matrix (0 extra Vision / 0 extra TTS / 0 extra Whisper!)
        for m_target in cfg.export_matrix:
            tp, ta, tsuf = m_target["platform"], m_target["aspect"], m_target["suffix"]
            tw, th = resolve_aspect_dimensions(int(first_info["width"]), int(first_info["height"]), ta)
            if tp == cfg.platform and (tw, th) == (width, height):
                continue
            print(f"[matrix] Exporting {stem}_{tsuf}.mp4 (platform={tp}, aspect={ta} {tw}x{th}, 0 extra TTS)...", file=sys.stderr, flush=True)
            if (tw, th) == (width, height):
                m_res = run_restyle(
                    cache_dir, cfg.output_dir,
                    platform=tp, output_suffix=tsuf, run_verify=cfg.run_verify,
                    bilingual_sub=cfg.bilingual_sub, end_card=eff_end_card, end_card_sub=cfg.end_card_sub,
                    api_keys_raw=cfg.api_keys_raw,
                )
                outputs_summary.append({
                    "index": len(outputs_summary) + 1,
                    "matrix_source": stem,
                    "final_mp4": m_res["final_mp4"],
                    "final_sha256": m_res["final_sha256"],
                    "final_probe": m_res["final_probe"],
                    "thumbnail_jpg": m_res.get("thumbnail_jpg"),
                    "voice_wav": str(voice_wav),
                    "audio_master": cfg.audio_master,
                    "product_name": vision_data.get("product_name", ""),
                    "display_script": display_script,
                    "tts_script": strip_dialogue_markers(tts_script),
                    "social_pack": social_pack,
                    "social_files": social_files,
                    "cut_mode": f"matrix_{cut_mode}",
                    "cut_segments": plan.get("segments", []),
                    "platform": tp,
                    "aspect": ta,
                    "tts": {"voice": voice_id, "reused": True},
                    "cover": m_res["cover"],
                    "visual_callouts": m_res["visual_callouts"],
                    "subtitles": m_res["subtitles"],
                    "qa": m_res["qa"],
                    "elapsed_seconds": m_res["elapsed_seconds"],
                })
            else:
                m_start = time.time()
                m_stem = f"{stem}_{tsuf}"
                m_cut = cache_dir / f"cut_{tsuf}.mp4"
                m_mux = cache_dir / f"mux_{tsuf}.mp4"
                m_plan = plan if plan.get("segments") else {"segments": [{"src": 0, "start": 0.0, "len": sources[0]["seconds"]}]}
                render_cut(
                    paths_by_idx, m_plan, m_cut, tw, th, fps=30, color_grade=cfg.color_grade,
                    fit_mode=cfg.fit_mode, reframe_cx=float(reframe_meta["cx"]), reframe_cy=float(reframe_meta["cy"]),
                    motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec,
                    video_tempo=float(pacing_meta.get("video_tempo") or 1.0), extra_vf=rescue_vf,
                )
                m_mux_info = mux_video_and_audio(m_cut, voice_wav, m_mux, mode=cfg.mix_mode, original_volume=cfg.original_volume)
                m_open = extract_frames(m_mux, cache_dir / f"open_{tsuf}", count=3, opening_seconds=3.0)
                m_mp4 = cfg.output_dir / f"{m_stem}.mp4"
                m_ass = cfg.output_dir / f"{m_stem}.ass"
                m_srt = cfg.output_dir / f"{m_stem}.srt"
                m_sub_pos = resolve_subtitle_position(cfg.sub_position, tp, explicit=False)
                _, m_sub_meta, m_cov, m_cal, _, m_thumb, m_brand = render_overlays_and_burn(
                    muxed_mp4=m_mux, final_mp4=m_mp4, ass_path=m_ass, srt_path=m_srt,
                    width=tw, height=th, final_duration=float(m_mux_info["duration"] or final_duration),
                    display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
                    anchors=anchors, opening_frames=m_open, product_boxes=product_boxes,
                    cover_lines=cover_lines, raw_callouts=raw_callouts,
                    enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=m_sub_pos,
                    font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
                    highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
                    enable_cover=cfg.enable_cover, cover_style=eff_cover_style, cover_position=cfg.cover_position,
                    cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
                    cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
                    watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
                    end_card=eff_end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
                    platform=tp, animate_overlays=cfg.animate_overlays,
                    text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
                    progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
                    font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf,
                    thumbnail_path=cfg.output_dir / f"{m_stem}_thumbnail.jpg",
                    cover_art_path=output_cover_art,
                    cover_text_hash=cfg.cover_text_hash,
                )
                m_qa = run_qa_audit(
                    final_mp4=m_mp4, clean_mp4=m_mux, srt_path=m_srt if cfg.enable_subtitles else None,
                    display_script=display_script, tts_script=strip_dialogue_markers(tts_script), asr_observed_text=asr_observed,
                    cover_receipt=m_cov, allowed_context=f"{cfg.note} {vision_data.get('product_name', '')}",
                    qa_sheet_path=cfg.output_dir / f"{m_stem}_qa_sheet.jpg", platform=tp,
                ) if cfg.run_verify else {"skipped": True}
                outputs_summary.append({
                    "index": len(outputs_summary) + 1,
                    "matrix_source": stem,
                    "final_mp4": str(m_mp4),
                    "final_sha256": sha256_file(m_mp4),
                    "final_probe": probe_video(m_mp4),
                    "thumbnail_jpg": m_thumb,
                    "voice_wav": str(voice_wav),
                    "audio_master": cfg.audio_master,
                    "product_name": vision_data.get("product_name", ""),
                    "display_script": display_script,
                    "tts_script": strip_dialogue_markers(tts_script),
                    "social_pack": social_pack,
                    "social_files": social_files,
                    "cut_mode": f"matrix_{cut_mode}",
                    "cut_segments": m_plan.get("segments", []),
                    "platform": tp,
                    "aspect": ta,
                    "branding": m_brand,
                    "tts": {"voice": voice_id, "reused": True},
                    "cover": m_cov,
                    "visual_callouts": m_cal,
                    "subtitles": m_sub_meta,
                    "qa": m_qa,
                    "elapsed_seconds": round(time.time() - m_start, 2),
                })

        if not cfg.keep_cache and cfg.export_matrix:
            shutil.rmtree(cache_dir, ignore_errors=True)

        append_usage_log(cfg.output_dir, {
            "cmd": "render",
            "stem": stem,
            "voice": voice_id,
            "target_lang": cfg.target_lang,
            "api_key_slot": tts_receipt.get("api_key_slot"),
            "lufs": (qa_report.get("audio") or {}).get("integrated_lufs"),
            "qa_passed": qa_report.get("passed"),
            "elapsed_seconds": round(time.time() - clip_started, 2),
            "tts_chars": len(strip_dialogue_markers(tts_script or "")),
            "tts_calls": 1 if tts_receipt.get("provider", "").startswith("gemini") else 0,
            "vision_calls": 1 if vision_data.get("script") else 0,
            "whisper_sec": float((whisper_meta or {}).get("elapsed_seconds") or 0.0),
            "warnings": list((qa_report.get("warnings") or [])[:12]),
        })

    manifest = {
        "ok": True,
        "inputs": sources,
        "b_roll": b_sources,
        "cut_stats": cut_stats,
        "font": {"family": font_family, "dir": str(fonts_dir)},
        "outputs": outputs_summary,
        "total_elapsed_seconds": round(time.time() - started, 2),
    }
    manifest_path = cfg.output_dir / "manifest.json"
    manifest["manifest_path"] = str(manifest_path)

    if cfg.export_html:
        manifest["html_report"] = generate_html_qa_gallery(manifest, cfg.output_dir / "report.html")

    manifest = stamp_manifest(manifest)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if cfg.export_zip:
        manifest["zip_export"] = export_deliverable_zip(manifest, cfg.output_dir / f"{raw_inputs[0].stem}_deliverables.zip")
        manifest = stamp_manifest(manifest)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return manifest


def run_translate(cfg: AutoCuteConfig, *, source_lang: str = "") -> dict[str, Any]:
    """Transcribe source video speech (any language), localize into `--target-lang`, and dub with Google TTS 3.8."""
    videos = discover_input_videos(cfg.input_path)
    primary = videos[0]
    info = probe_video(primary)
    key_ring = make_key_ring(cfg.api_keys_raw)

    print(f"[translate] Transcribing source speech from {primary.name} (source_lang={source_lang or 'auto'})...", file=sys.stderr, flush=True)
    asr = transcribe_source_speech(primary, source_lang=source_lang, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device)
    src_text = asr.get("text", "").strip()
    if not src_text:
        # Fallback to visual description when the foreign video has only music/no spoken dialogue
        print("[translate] No speech detected; using Gemini Vision OCR instead...", file=sys.stderr, flush=True)
        frames = extract_frames(primary, cfg.output_dir / ".cache" / primary.stem / "tr_frames", count=6)
        vis = analyze_frames_and_write_script(frames, info["duration"], tone=cfg.tone, note=cfg.note, key_ring=key_ring)
        src_text = vis["script"]

    print(f"[translate] Localizing ({asr.get('detected_language')} -> {cfg.target_lang})...", file=sys.stderr, flush=True)
    loc = translate_and_adapt_script(
        src_text, target_lang=cfg.target_lang, duration=info["duration"],
        tone=cfg.tone, note=cfg.note, key_ring=key_ring,
    )
    run_cfg = deepcopy(cfg)
    run_cfg.script_override = loc["script"]
    if loc.get("cover_lines") and not run_cfg.cover_lines_override:
        run_cfg.cover_lines_override = loc["cover_lines"]
    manifest = run_autocute(run_cfg)
    manifest["translation"] = {
        "source_language": asr.get("detected_language"),
        "target_language": cfg.target_lang,
        "source_transcript": src_text,
        "localized_script": loc["script"],
    }
    append_usage_log(cfg.output_dir, {
        "cmd": "translate",
        "stem": primary.stem,
        "source_lang": asr.get("detected_language"),
        "target_lang": cfg.target_lang,
        "vision_calls": 0 if asr.get("text", "").strip() else 1,
        "text_calls": 1,
        "tts_chars": len(loc.get("script") or ""),
        "tts_calls": 1,
        "elapsed_seconds": manifest.get("total_elapsed_seconds"),
        "qa_passed": all(bool((o.get("qa") or {}).get("passed", True)) for o in manifest.get("outputs") or []),
    })
    return manifest

