"""Common tail of one output render: burn, timeline, cache state, QA, summary, export matrix."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from ..agent_ops import append_usage_log
from ..batch_report import write_social_pack
from ..cover import sanitize_cover_custom
from ..media import probe_video
from ..media import RENDER_SHOTS
from ..qa_verify import run_qa_audit
from ..timeline import export_timeline_json
from ..vision_script import strip_dialogue_markers

from .burn import _render_overlays_and_burn
from .helpers import _sha256_file
from .matrix import _export_matrix
from .state import _OutputState
from .video_job import _VideoJob


def _finalize_output(job: _VideoJob, ost: _OutputState) -> None:
    """Common tail for every output: burn, timeline, cache state, QA, summary and the export matrix."""

    cfg = job.cfg
    key_ring = job.key_ring
    eff_sub_pos = job.eff_sub_pos
    font_family = job.font_family
    fonts_dir = job.fonts_dir
    font_ttf = job.font_ttf
    width = job.width
    height = job.height
    input_videos = job.input_videos
    chroma_info = job.chroma_info
    shot_quality = job.shot_quality
    cut_mode = job.cut_mode
    n_outputs = job.n_outputs
    outputs_summary = job.outputs_summary

    out_idx = ost.out_idx
    clip_started = ost.clip_started
    v_spec = ost.v_spec
    stem = ost.stem
    cache_dir = ost.cache_dir
    voice_id = ost.voice_id
    eff_cover_style = ost.eff_cover_style
    pacing_meta = ost.pacing_meta
    sfx_meta = ost.sfx_meta
    sfx_events_applied = ost.sfx_events_applied
    compliance_meta = ost.compliance_meta
    reframe_meta = ost.reframe_meta
    social_pack = ost.social_pack
    vision_data = ost.vision_data
    product_boxes = ost.product_boxes
    cut_base_saved = ost.cut_base_saved
    eff_end_card = ost.eff_end_card
    plan = ost.plan
    cut_encoder = ost.cut_encoder
    muxed_mp4 = ost.muxed_mp4
    mux_info = ost.mux_info
    anchors = ost.anchors
    anchor_mode = ost.anchor_mode
    whisper_meta = ost.whisper_meta
    display_script = ost.display_script
    tts_script = ost.tts_script
    tts_receipt = ost.tts_receipt
    voice_wav = ost.voice_wav
    opening_frames = ost.opening_frames
    raw_callouts = ost.raw_callouts
    cover_lines = ost.cover_lines
    final_duration = ost.final_duration
    asr_observed = ost.asr_observed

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

    burn_encoder, sub_meta, cover_receipt, callouts_applied, rendered_cues, thumb_out, brand_meta = _render_overlays_and_burn(
        muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=width, height=height, final_duration=final_duration,
        display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
        anchors=anchors, opening_frames=opening_frames, product_boxes=product_boxes,
        cover_lines=cover_lines, raw_callouts=raw_callouts,
        enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=eff_sub_pos,
        font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
        highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
        enable_cover=cfg.enable_cover, cover_style=eff_cover_style, cover_position=cfg.cover_position,
        cover_scale=cfg.cover_scale,
        cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
        cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
        watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
        end_card=eff_end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
        platform=cfg.platform, animate_overlays=cfg.animate_overlays,
        text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
        progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
        font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
        fx_events=cfg.fx_events or vision_data.get("fx") or [],
        censor_seeds=cfg.censor or vision_data.get("censor") or [], censor_shots=RENDER_SHOTS.get(str(Path(cut_base_saved).resolve())),
        censor_source=input_videos[0],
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
        "cover_style": eff_cover_style,
        "cover_position": cfg.cover_position,
        "cover_scale": cfg.cover_scale,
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
        "fx": cfg.fx_events or vision_data.get("fx") or [],
        "censor": cfg.censor or vision_data.get("censor") or [],
        "censor_track": brand_meta.get("censor", {}).get("track") or [],
        "shots": RENDER_SHOTS.get(str(Path(cut_base_saved).resolve()), []),
        "source_video": str(input_videos[0]) if input_videos else "",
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
    (cache_dir / "state.json").write_text(json.dumps(cache_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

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
        "final_sha256": _sha256_file(final_mp4),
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

    _export_matrix(job, ost, social_files=social_files)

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
    })
