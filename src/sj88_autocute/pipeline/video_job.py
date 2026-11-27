"""`_VideoJob`: shared per-render state and the standard-video prelude builder."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..media import (
    CUT_OVERSHOOT, composite_green, discover_input_videos, extract_frames,
    plan_abroll_segments, plan_autocute_maximum, plan_autocute_outputs, probe_video,
)
from ..platform_safe import resolve_aspect_dimensions
from ..shot_scorer import score_video_timeline
from ..timeline import load_timeline_json
from ..vision_script import analyze_frames_and_write_script

from .settings import AutoCuteConfig


@dataclass
class _VideoJob:
    """State shared by every output of one `run_autocute` call (computed before the per-output loop)."""

    cfg: AutoCuteConfig
    started: Any
    key_ring: Any
    raw_videos: Any
    raw_images: Any
    eff_sub_pos: Any
    font_family: Any
    fonts_dir: Any
    font_ttf: Any
    whisper_lang: Any
    raw_inputs: Any
    first_info: Any
    width: Any
    height: Any
    input_videos: Any
    chroma_info: Any
    sources: Any
    paths_by_idx: Any
    b_sources: Any
    shot_quality: Any
    rescue_vf: Any
    cut_mode: Any
    draft_data: Any
    timeline_data: Any
    voice_cycle: Any
    pre_plans: Any
    cut_stats: Any
    shared_vision: Any
    variant_specs: Any
    n_outputs: Any
    outputs_summary: Any


def _prepare_video_job(
    cfg,
    started,
    key_ring,
    raw_videos,
    raw_images,
    eff_sub_pos,
    font_family,
    fonts_dir,
    font_ttf,
    whisper_lang,
) -> _VideoJob:
    """Standard-video prelude: sources, cut plan and Vision setup shared by all outputs."""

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
            pre_plans, cut_stats = plan_autocute_outputs(
                sources, cfg.outputs, target_sec * CUT_OVERSHOOT, cfg.seg_min, cfg.seg_max, cfg.seed
            )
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

    outputs_summary: list[dict[str, Any]] = []

    return _VideoJob(
        cfg=cfg,
        started=started,
        key_ring=key_ring,
        raw_videos=raw_videos,
        raw_images=raw_images,
        eff_sub_pos=eff_sub_pos,
        font_family=font_family,
        fonts_dir=fonts_dir,
        font_ttf=font_ttf,
        whisper_lang=whisper_lang,
        raw_inputs=raw_inputs,
        first_info=first_info,
        width=width,
        height=height,
        input_videos=input_videos,
        chroma_info=chroma_info,
        sources=sources,
        paths_by_idx=paths_by_idx,
        b_sources=b_sources,
        shot_quality=shot_quality,
        rescue_vf=rescue_vf,
        cut_mode=cut_mode,
        draft_data=draft_data,
        timeline_data=timeline_data,
        voice_cycle=voice_cycle,
        pre_plans=pre_plans,
        cut_stats=cut_stats,
        shared_vision=shared_vision,
        variant_specs=variant_specs,
        n_outputs=n_outputs,
        outputs_summary=outputs_summary,
    )
