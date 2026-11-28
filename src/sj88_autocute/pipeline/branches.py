"""Audio branches A (original audio) and B (user supplied voice file) of one output render."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from ..audio_dsp import (
    denoise_wav, mix_sfx_into_wav, plan_speech, prepare_original_media, process_voice_audio, to_output_time, trim_speech_audio,
)
from ..compliance import audit_compliance
from ..cover import clean_cover_lines
from ..media import (
    RENDER_SHOTS, extract_frames, media_duration, mux_video_and_audio, plan_abroll_segments,
    plan_beat_synced_cuts, render_cut,
)
from ..platform_safe import compute_smart_reframe_center
from ..qa_verify import text_similarity
from ..spoken_hook import choose_spoken_hooks
from ..subtitles import anchors_from_audio
from ..vision_script import strip_dialogue_markers

from .helpers import _draft_vision, _resolve_bgm_path, _resolve_cover_lines, stock_sfx_events
from .state import _OutputState
from .video_job import _VideoJob


def _render_original_audio(job: _VideoJob, ost: _OutputState) -> None:
    """Branch A: the presenter's own speech — dead air cut on the voice activity, decorated like a voice-over clip.

    The cut plan comes from `audio_dsp.speech.plan_speech` (source time, so tracked stickers / FX still map through
    `RENDER_SHOTS`); the speech track is trimmed by exactly the same sections, then mastered, given BGM + SFX and
    muxed, so lips and words stay together across every jump. Subtitles are the draft's transcript (or the ASR text
    when there is none) aligned with Whisper.
    """

    cfg = job.cfg
    whisper_lang = job.whisper_lang
    width = job.width
    height = job.height
    input_videos = job.input_videos
    paths_by_idx = job.paths_by_idx
    b_sources = job.b_sources
    rescue_vf = job.rescue_vf
    cut_mode = job.cut_mode
    draft_data = job.draft_data
    n_outputs = job.n_outputs

    out_idx = ost.out_idx
    stem = ost.stem
    cache_dir = ost.cache_dir
    pacing_meta = ost.pacing_meta
    sfx_meta = ost.sfx_meta
    sfx_events_applied = ost.sfx_events_applied
    compliance_meta = ost.compliance_meta
    cut_base_saved = ost.cut_base_saved
    eff_end_card = ost.eff_end_card

    # Branch A: Original Audio Mode
    print(f"[{out_idx}/{n_outputs}] Original-audio mode: voice-activity cut + denoise + ASR...", file=sys.stderr, flush=True)
    source = input_videos[0]
    vision_data = _draft_vision(draft_data)
    raw_script = cfg.script_override.strip() or vision_data.get("script", "")
    raw_callouts = cfg.callouts_override or (vision_data.get("visual_callouts") or [])
    cover_lines = _resolve_cover_lines(cfg, strip_dialogue_markers(raw_script), vision_data)
    if cfg.compliance and cfg.compliance != "none":  # a transcript is what was said: audited, never rewritten
        compliance_meta = audit_compliance(
            {"script": raw_script, "cover_lines": cover_lines, "callouts": raw_callouts, "end_card": eff_end_card},
            profile=cfg.compliance,
        )
    product_boxes = vision_data.get("product_boxes") or []
    social_pack = vision_data.get("social_pack") or {}

    dsp_meta: dict[str, Any] = {}
    cleanup: dict[str, Any] = {}
    sections: list[list[float]] = []
    voice_wav = cfg.output_dir / f"{stem}_voice.wav"
    if cut_mode == "abroll" and b_sources:  # legacy A-roll + B-roll: trimmed A-roll, its own audio, no BGM / SFX
        prep_mp4 = cache_dir / "orig_prepared.mp4"
        orig_wav = cache_dir / "orig_16k.wav"
        prep_meta = prepare_original_media(
            source, prep_mp4, orig_wav, trim_silence=cfg.trim_silence, reduce_noise=cfg.reduce_noise,
        )
        plan = plan_abroll_segments(prep_meta["processed_duration"], b_sources, a_sec=cfg.ab_a_sec, b_sec=cfg.ab_b_sec, seed=cfg.seed)
        cut_mp4 = cache_dir / "cut_base.mp4"
        cut_encoder = render_cut(
            {**paths_by_idx, 0: prep_mp4}, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
            fit_mode=cfg.fit_mode, motion=cfg.motion, look=cfg.look, punch_zoom=cfg.punch_zoom, zoom_max=cfg.zoom_max, exposure=cfg.exposure, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
        )
        cut_base_saved = cut_mp4
        muxed_mp4 = cache_dir / "muxed.mp4"
        mux_info = mux_video_and_audio(cut_mp4, orig_wav, muxed_mp4, mode="replace")
        align_wav, cleanup = orig_wav, prep_meta
        shutil.copyfile(orig_wav, voice_wav)
        pacing_meta = {**pacing_meta, "strategy": "original_speech_abroll"}
    else:
        speech = plan_speech(source, seg_min=cfg.seg_min, seg_max=cfg.seg_max, trim=cfg.trim_silence)
        plan = {"segments": speech["segments"], "seconds": speech["seconds"], "cuts": speech["cuts"]}
        cut_mp4 = cache_dir / "cut_base.mp4"
        cut_encoder = render_cut(
            {0: source}, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
            fit_mode=cfg.fit_mode, motion=cfg.motion, look=cfg.look, punch_zoom=cfg.punch_zoom, zoom_max=cfg.zoom_max, exposure=cfg.exposure, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
        )
        cut_base_saved = cut_mp4
        raw_wav = cache_dir / "voice_raw.wav"
        trim_speech_audio(source, speech["sections"], raw_wav, reduce_noise=False)
        denoise = denoise_wav(raw_wav, raw_wav, getattr(cfg, "speech_denoise", "auto")) if cfg.reduce_noise else {"tool": "off"}
        dsp_meta = process_voice_audio(
            raw_wav, voice_wav, speed=1.0, pitch=0.0, gain_db=0.0, tail_pad_sec=0.0,  # the last section already carries TAIL
            bgm_path=_resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, speech["seconds"], cache_dir),
            bgm_volume=cfg.bgm_volume, bgm_ducking=cfg.bgm_ducking, master_preset=cfg.audio_master,
        )
        align_wav = source  # the source keeps its natural pauses: the recogniser reads the trimmed track much worse
        sections = speech["sections"]
        cleanup = {**{key: speech[key] for key in ("detector", "source_duration", "kept_seconds", "speech_seconds", "head", "tail", "cuts")}, "denoise": denoise}
        pacing_meta = {**pacing_meta, "strategy": "original_speech", "removed_seconds": round(speech["source_duration"] - speech["kept_seconds"], 3)}
        if cfg.sfx:
            shots = RENDER_SHOTS.get(str(cut_mp4.resolve()), [])
            sfx_events_applied = stock_sfx_events(cfg, cover_lines, raw_callouts, [shot["out_start"] for shot in shots], dsp_meta["duration_seconds"])
            sfx_meta = mix_sfx_into_wav(voice_wav, sfx_events_applied, voice_wav, sfx_volume=cfg.sfx_volume)
        muxed_mp4 = cache_dir / "muxed.mp4"
        mux_info = mux_video_and_audio(cut_mp4, voice_wav, muxed_mp4, mode="replace")

    print(f"[{out_idx}/{n_outputs}] Aligning words with Whisper ({whisper_lang})...", file=sys.stderr, flush=True)
    anchors, anchor_mode, whisper_meta = anchors_from_audio(
        align_wav, strip_dialogue_markers(raw_script), whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
    )
    if sections:  # recognised in source time -> the final timeline; a word inside a removed pause was not a word
        anchors = [(a, b, text) for a, b, text in
                   ((to_output_time(sections, start), to_output_time(sections, end), text) for start, end, text in anchors) if b - a >= 0.02]
    asr_observed = whisper_meta.get("asr_text", "")
    display_script = strip_dialogue_markers(raw_script) or asr_observed
    spoken = text_similarity(display_script, asr_observed) if (display_script and asr_observed) else None
    tts_receipt: dict[str, Any] = {
        "provider": "original_audio", "tts_used": False, "audio_cleanup": cleanup, "dsp": dsp_meta,
        "duration_seconds": dsp_meta.get("duration_seconds") or media_duration(align_wav),
        "pronunciation_similarity": spoken,
    }
    opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)
    final_duration = float(mux_info["duration"])

    ost.plan = plan
    ost.cut_encoder = cut_encoder
    ost.cut_base_saved = cut_base_saved
    ost.vision_data = vision_data
    ost.raw_callouts = raw_callouts
    ost.cover_lines = cover_lines
    ost.compliance_meta = compliance_meta
    ost.display_script = display_script
    ost.tts_script = display_script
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


def _render_voice_file(job: _VideoJob, ost: _OutputState) -> None:
    """Branch B: user supplied voice file, mastered and cut to the video."""

    cfg = job.cfg
    whisper_lang = job.whisper_lang
    width = job.width
    height = job.height
    input_videos = job.input_videos
    sources = job.sources
    paths_by_idx = job.paths_by_idx
    shot_quality = job.shot_quality
    rescue_vf = job.rescue_vf
    n_outputs = job.n_outputs

    out_idx = ost.out_idx
    stem = ost.stem
    cache_dir = ost.cache_dir
    reframe_meta = ost.reframe_meta
    cut_base_saved = ost.cut_base_saved

    # Branch B: AutoClip Voice-File Mode (`--voice-file`)
    print(f"[{out_idx}/{n_outputs}] AutoClip voice-file mode: mastering audio + Whisper alignment...", file=sys.stderr, flush=True)
    voice_wav = cfg.output_dir / f"{stem}_voice.wav"
    vf_dur = media_duration(Path(cfg.voice_file))
    bgm_resolved = _resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, vf_dur, cache_dir)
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
        motion=cfg.motion, look=cfg.look, punch_zoom=cfg.punch_zoom, zoom_max=cfg.zoom_max, exposure=cfg.exposure, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
    )
    cut_base_saved = cut_mp4
    muxed_mp4 = cache_dir / "muxed.mp4"
    mux_info = mux_video_and_audio(cut_mp4, voice_wav, muxed_mp4, mode=cfg.mix_mode, original_volume=cfg.original_volume)
    final_duration = float(mux_info["duration"] or dsp_meta["duration_seconds"])
    opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)
    raw_callouts = list(cfg.callouts_override)
    hooks = choose_spoken_hooks(display_script, max_lines=3)
    cover_lines = clean_cover_lines(
        cfg.cover_lines_override or ((hooks.get("selected_hook") or {}).get("lines") or []), 3
    ) if cfg.enable_cover else []

    ost.voice_wav = voice_wav
    ost.anchors = anchors
    ost.anchor_mode = anchor_mode
    ost.whisper_meta = whisper_meta
    ost.asr_observed = asr_observed
    ost.display_script = display_script
    ost.tts_script = tts_script
    ost.tts_receipt = tts_receipt
    ost.reframe_meta = reframe_meta
    ost.plan = plan
    ost.cut_encoder = cut_encoder
    ost.cut_base_saved = cut_base_saved
    ost.muxed_mp4 = muxed_mp4
    ost.mux_info = mux_info
    ost.final_duration = final_duration
    ost.opening_frames = opening_frames
    ost.raw_callouts = raw_callouts
    ost.cover_lines = cover_lines
