"""Audio branches A (original audio) and B (user supplied voice file) of one output render."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from ..audio_dsp import prepare_original_media, process_voice_audio
from ..cover import clean_cover_lines
from ..media import (
    extract_frames, media_duration, mux_video_and_audio, plan_abroll_segments,
    plan_beat_synced_cuts, render_cut,
)
from ..platform_safe import compute_smart_reframe_center
from ..spoken_hook import choose_spoken_hooks
from ..subtitles import anchors_from_audio

from .helpers import _resolve_bgm_path, _resolve_cover_lines
from .state import _OutputState
from .video_job import _VideoJob


def _render_original_audio(job: _VideoJob, ost: _OutputState) -> None:
    """Branch A: original audio (silence trim + denoise + ASR)."""

    cfg = job.cfg
    whisper_lang = job.whisper_lang
    width = job.width
    height = job.height
    input_videos = job.input_videos
    paths_by_idx = job.paths_by_idx
    b_sources = job.b_sources
    rescue_vf = job.rescue_vf
    cut_mode = job.cut_mode
    n_outputs = job.n_outputs

    out_idx = ost.out_idx
    stem = ost.stem
    cache_dir = ost.cache_dir
    vision_data = ost.vision_data
    cut_base_saved = ost.cut_base_saved

    # Branch A: Original Audio Mode
    print(f"[{out_idx}/{n_outputs}] Original-audio mode: silence trim + denoise + ASR...", file=sys.stderr, flush=True)
    prep_mp4 = cache_dir / "orig_prepared.mp4"
    orig_wav = cache_dir / "orig_16k.wav"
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
    else:
        plan = {"segments": [], "seconds": prep_meta["processed_duration"]}
        cut_encoder = "copy"
        cut_base_saved = prep_mp4
        muxed_mp4 = prep_mp4
        mux_info = {
            "mode": "original", "fit": "exact", "duration": prep_meta["processed_duration"],
            "source_seconds": prep_meta["source_duration"], "voice_seconds": prep_meta["processed_duration"],
        }

    anchors, anchor_mode, whisper_meta = anchors_from_audio(
        orig_wav, "", whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
    )
    display_script = cfg.script_override.strip() or whisper_meta.get("asr_text", "")
    tts_script = display_script
    tts_receipt: dict[str, Any] = {"provider": "original_audio", "tts_used": False, "audio_cleanup": prep_meta}
    voice_wav = cfg.output_dir / f"{stem}_voice.wav"
    shutil.copyfile(orig_wav, voice_wav)
    opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)
    raw_callouts = list(cfg.callouts_override)
    cover_lines = _resolve_cover_lines(cfg, display_script, vision_data)
    final_duration = float(mux_info["duration"])
    asr_observed = whisper_meta.get("asr_text", "")

    ost.plan = plan
    ost.cut_encoder = cut_encoder
    ost.cut_base_saved = cut_base_saved
    ost.muxed_mp4 = muxed_mp4
    ost.mux_info = mux_info
    ost.anchors = anchors
    ost.anchor_mode = anchor_mode
    ost.whisper_meta = whisper_meta
    ost.display_script = display_script
    ost.tts_script = tts_script
    ost.tts_receipt = tts_receipt
    ost.voice_wav = voice_wav
    ost.opening_frames = opening_frames
    ost.raw_callouts = raw_callouts
    ost.cover_lines = cover_lines
    ost.final_duration = final_duration
    ost.asr_observed = asr_observed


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
        motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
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
