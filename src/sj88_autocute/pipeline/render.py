"""`run_autocute`: full pipeline orchestration (video or Photo-to-Reel) and the per-output driver."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ..agent_ops import allocate_sku_stem
from ..batch_report import export_deliverable_zip, generate_html_qa_gallery
from ..config import detect_thai_font
from ..photo_reel import discover_input_media
from ..platform_safe import resolve_subtitle_position
from ..translator import get_language_profile

from .branch_dub import _render_ai_dub
from .branches import _render_original_audio, _render_voice_file
from .finalize import _finalize_output
from .helpers import _make_key_ring
from .photo import _render_photo_reel
from .settings import AutoCuteConfig, VARIANT_COVER_ROTATION, VARIANT_VOICE_ROTATION
from .state import _OutputState
from .video_job import _VideoJob, _prepare_video_job


def run_autocute(cfg: AutoCuteConfig) -> dict[str, Any]:
    """Execute full SJ88 AutoCute v4 pipeline (video or photo-to-reel) and return manifest."""
    started = time.time()
    key_ring = _make_key_ring(cfg.api_keys_raw)

    raw_videos, raw_images = discover_input_media(cfg.input_path)
    is_photo_mode = (not raw_videos and bool(raw_images))
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    eff_sub_pos = resolve_subtitle_position(cfg.sub_position, cfg.platform, explicit=cfg.sub_position_explicit)
    font_family, fonts_dir, font_ttf = detect_thai_font(cfg.font_name)
    whisper_lang = get_language_profile(cfg.target_lang)["whisper_code"]

    # --- Photo-to-Reel Mode (product photos only -> 9:16 commercial reel) ---
    if is_photo_mode:
        return _render_photo_reel(
            cfg,
            started,
            key_ring,
            raw_images,
            eff_sub_pos,
            font_family,
            fonts_dir,
            font_ttf,
            whisper_lang,
        )

    job = _prepare_video_job(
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
    )
    n_outputs = job.n_outputs

    for out_idx in range(1, n_outputs + 1):
        _render_output(job, out_idx)

    cfg = job.cfg
    raw_inputs = job.raw_inputs
    sources = job.sources
    b_sources = job.b_sources
    cut_stats = job.cut_stats
    outputs_summary = job.outputs_summary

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

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if cfg.export_zip:
        manifest["zip_export"] = export_deliverable_zip(manifest, cfg.output_dir / f"{raw_inputs[0].stem}_deliverables.zip")
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return manifest


def _render_output(job: _VideoJob, out_idx: int) -> None:
    """Render one output clip: preamble, the selected audio branch, then burn / QA / export matrix."""

    cfg = job.cfg
    raw_inputs = job.raw_inputs
    voice_cycle = job.voice_cycle
    variant_specs = job.variant_specs
    n_outputs = job.n_outputs

    clip_started = time.time()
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

    ost = _OutputState(
        out_idx=out_idx,
        clip_started=clip_started,
        v_spec=v_spec,
        stem=stem,
        cache_dir=cache_dir,
        voice_id=voice_id,
        eff_cover_style=eff_cover_style,
        pacing_meta=pacing_meta,
        sfx_meta=sfx_meta,
        sfx_events_applied=sfx_events_applied,
        compliance_meta=compliance_meta,
        reframe_meta=reframe_meta,
        social_pack=social_pack,
        vision_data=vision_data,
        product_boxes=product_boxes,
        cut_base_saved=cut_base_saved,
        eff_end_card=eff_end_card,
    )

    if cfg.audio_mode == "original":
        _render_original_audio(job, ost)
    elif cfg.voice_file and Path(cfg.voice_file).is_file():
        _render_voice_file(job, ost)
    else:
        _render_ai_dub(job, ost)
    _finalize_output(job, ost)
