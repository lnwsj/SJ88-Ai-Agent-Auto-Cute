"""Audio branch C (AI dubbing) of one output render: Vision, compliance, TTS, alignment, cut, mux."""
from __future__ import annotations

import sys
from typing import Any

from ..audio_dsp import mix_sfx_into_wav, process_voice_audio
from ..compliance import audit_compliance, auto_rewrite_compliant
from ..cover import resolve_cover_duration
from ..media import (
    compute_autofit_pacing, extract_frames, media_duration, mux_video_and_audio,
    plan_beat_synced_cuts, plan_smart_beats, probe_video, render_cut,
)
from ..platform_safe import compute_smart_reframe_center
from ..qa_verify import text_similarity
from ..subtitles import anchors_from_audio
from ..thai_normalizer import normalize_for_tts
from ..vision_script import (
    CHARS_PER_SEC, analyze_frames_and_write_script, strip_dialogue_markers,
    tighten_script_to_fit,
)

from .helpers import _resolve_bgm_path, _resolve_cover_lines, _synthesize_single_or_dialogue
from .state import _OutputState
from .video_job import _VideoJob


def _render_ai_dub(job: _VideoJob, ost: _OutputState) -> None:
    """Branch C: Gemini script -> compliance -> TTS -> Whisper -> SFX -> mux."""

    cfg = job.cfg
    key_ring = job.key_ring
    whisper_lang = job.whisper_lang
    width = job.width
    height = job.height
    input_videos = job.input_videos
    sources = job.sources
    paths_by_idx = job.paths_by_idx
    shot_quality = job.shot_quality
    rescue_vf = job.rescue_vf
    cut_mode = job.cut_mode
    draft_data = job.draft_data
    timeline_data = job.timeline_data
    pre_plans = job.pre_plans
    shared_vision = job.shared_vision
    n_outputs = job.n_outputs

    out_idx = ost.out_idx
    v_spec = ost.v_spec
    stem = ost.stem
    cache_dir = ost.cache_dir
    voice_id = ost.voice_id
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

    # Branch C: AI Dubbing Mode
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
            or (cfg.enable_callouts and not cfg.callouts_override)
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
    raw_callouts = cfg.callouts_override or (v_spec["visual_callouts"] if v_spec else (vision_data.get("visual_callouts") or []))
    cover_lines = _resolve_cover_lines(cfg, strip_dialogue_markers(raw_script), vision_data, variant_cover=(v_spec["cover_lines"] if v_spec else None))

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
    norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
    tts_script = norm.tts_text if norm else raw_script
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
        tts_receipt = _synthesize_single_or_dialogue(
            tts_script,
            voice_a=voice_id, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
            tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
            key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
        )

        raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
        pacing_meta = compute_autofit_pacing(
            analysis_info["duration"], raw_dur, cfg.voice_speed, enabled=(cfg.fit_pace == "auto" and audio_first),
        )
        if pacing_meta.get("needs_script_tighten") and attempt_no == 1 and not cfg.script_override.strip() and not (cfg.dialogue or cfg.voice_b) and cfg.target_lang == "th":
            target_chars = max(55, int(analysis_info["duration"] * CHARS_PER_SEC * 0.86))
            print(f"[{out_idx}/{n_outputs}] Voice ({raw_dur:.1f}s) overflows video ({analysis_info['duration']:.1f}s) — tightening script...", file=sys.stderr, flush=True)
            raw_script = tighten_script_to_fit(raw_script, target_chars, key_ring=key_ring)
            display_script = strip_dialogue_markers(raw_script)
            norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file)
            tts_script = norm.tts_text
            norm_rules = norm.rules_applied
            tts_receipt = _synthesize_single_or_dialogue(
                tts_script,
                voice_a=voice_id, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
                tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
                key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
            )
            raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
            pacing_meta = compute_autofit_pacing(
                analysis_info["duration"], raw_dur, cfg.voice_speed, enabled=(cfg.fit_pace == "auto" and audio_first)
            )

        eff_voice_speed = float(pacing_meta["effective_voice_speed"])
        bgm_resolved = _resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, raw_dur / max(0.5, eff_voice_speed), cache_dir)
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

    ost.plan = plan
    ost.reframe_meta = reframe_meta
    ost.cut_encoder = cut_encoder
    ost.cut_base_saved = cut_base_saved
    ost.vision_data = vision_data
    ost.eff_end_card = eff_end_card
    ost.raw_callouts = raw_callouts
    ost.cover_lines = cover_lines
    ost.compliance_meta = compliance_meta
    ost.display_script = display_script
    ost.tts_script = tts_script
    ost.product_boxes = product_boxes
    ost.social_pack = social_pack
    ost.voice_wav = voice_wav
    ost.anchors = anchors
    ost.anchor_mode = anchor_mode
    ost.whisper_meta = whisper_meta
    ost.asr_observed = asr_observed
    ost.tts_receipt = tts_receipt
    ost.pacing_meta = pacing_meta
    ost.sfx_events_applied = sfx_events_applied
    ost.sfx_meta = sfx_meta
    ost.muxed_mp4 = muxed_mp4
    ost.mux_info = mux_info
    ost.final_duration = final_duration
    ost.opening_frames = opening_frames
