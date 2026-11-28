"""One-shot multi-platform export matrix of one output render."""
from __future__ import annotations

import sys
import time
from typing import Any

from ..cover import fx_view_for_output
from ..media import RENDER_SHOTS, extract_frames, mux_video_and_audio, probe_video, render_cut
from ..platform_safe import resolve_aspect_dimensions, resolve_subtitle_position
from ..qa_verify import run_qa_audit
from ..vision_script import strip_dialogue_markers

from .burn import _render_overlays_and_burn
from .helpers import _sha256_file
from .restyle import run_restyle
from .state import _OutputState
from .video_job import _VideoJob


def _export_matrix(job: _VideoJob, ost: _OutputState, social_files: Any) -> None:
    """One-shot multi-platform export matrix: reuses voice, anchors and Vision ROIs (0 extra TTS)."""

    cfg = job.cfg
    key_ring = job.key_ring
    font_family = job.font_family
    fonts_dir = job.fonts_dir
    font_ttf = job.font_ttf
    first_info = job.first_info
    width = job.width
    height = job.height
    sources = job.sources
    paths_by_idx = job.paths_by_idx
    rescue_vf = job.rescue_vf
    cut_mode = job.cut_mode
    outputs_summary = job.outputs_summary

    stem = ost.stem
    cache_dir = ost.cache_dir
    voice_id = ost.voice_id
    eff_cover_style = ost.eff_cover_style
    pacing_meta = ost.pacing_meta
    reframe_meta = ost.reframe_meta
    social_pack = ost.social_pack
    vision_data = ost.vision_data
    product_boxes = ost.product_boxes
    eff_end_card = ost.eff_end_card
    plan = ost.plan
    anchors = ost.anchors
    display_script = ost.display_script
    tts_script = ost.tts_script
    voice_wav = ost.voice_wav
    raw_callouts = ost.raw_callouts
    cover_lines = ost.cover_lines
    final_duration = ost.final_duration
    asr_observed = ost.asr_observed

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
                "branding": m_res.get("branding"),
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
                look=cfg.look, punch_zoom=cfg.punch_zoom, zoom_max=cfg.zoom_max, exposure=cfg.exposure,
                motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec,
                video_tempo=float(pacing_meta.get("video_tempo") or 1.0), extra_vf=rescue_vf,
            )
            m_mux_info = mux_video_and_audio(m_cut, voice_wav, m_mux, mode=cfg.mix_mode, original_volume=cfg.original_volume)
            m_open = extract_frames(m_mux, cache_dir / f"open_{tsuf}", count=3, opening_seconds=3.0)
            m_mp4 = cfg.output_dir / f"{m_stem}.mp4"
            m_ass = cfg.output_dir / f"{m_stem}.ass"
            m_srt = cfg.output_dir / f"{m_stem}.srt"
            m_sub_pos = resolve_subtitle_position(cfg.sub_position, tp, explicit=False)
            _, m_sub_meta, m_cov, m_cal, _, m_thumb, m_brand = _render_overlays_and_burn(
                muxed_mp4=m_mux, final_mp4=m_mp4, ass_path=m_ass, srt_path=m_srt,
                width=tw, height=th, final_duration=float(m_mux_info["duration"] or final_duration),
                display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
                anchors=anchors, opening_frames=m_open, product_boxes=product_boxes,
                cover_lines=cover_lines, raw_callouts=raw_callouts,
                enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=m_sub_pos,
                font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
                highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
                enable_cover=cfg.enable_cover, cover_style=eff_cover_style, cover_position=cfg.cover_position,
                cover_scale=cfg.cover_scale,
                cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
                cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
                watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
                end_card=eff_end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
                platform=tp, animate_overlays=cfg.animate_overlays,
                text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
                progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
                font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf,
                thumbnail_path=cfg.output_dir / f"{m_stem}_thumbnail.jpg",
                censor_seeds=cfg.censor or vision_data.get("censor") or [], censor_shots=RENDER_SHOTS.get(str(m_cut.resolve())),
                censor_source=job.input_videos[0],
                fx_events=cfg.fx_events or vision_data.get("fx") or [],
                fx_view=fx_view_for_output(
                    (first_info["width"], first_info["height"]), (width, height), (tw, th),
                    (float(reframe_meta["cx"]), float(reframe_meta["cy"])),
                ),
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
                "final_sha256": _sha256_file(m_mp4),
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
