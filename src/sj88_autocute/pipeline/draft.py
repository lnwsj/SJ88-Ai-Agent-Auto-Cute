"""`draft` command: Vision analysis + adaptive cover layout + social pack + preview JPEG (0 TTS)."""
from __future__ import annotations

import json
import sys
import time
from typing import Any

from ..batch_report import write_social_pack
from ..config import detect_thai_font
from ..cover import choose_adaptive_cover_layout, render_cover_preview_jpg
from ..media import extract_frames, probe_video
from ..photo_reel import discover_input_media
from ..platform_safe import resolve_aspect_dimensions, resolve_subtitle_position
from ..thai_normalizer import normalize_for_tts
from ..vision_script import analyze_frames_and_write_script, strip_dialogue_markers

from .helpers import _make_key_ring, _resolve_cover_lines
from .settings import AutoCuteConfig


# ---------------------------------------------------------------------------
# Stage 1 Command: `draft` (Vision + Script + Social Pack + Preview JPEG, 0 TTS)
# ---------------------------------------------------------------------------

def run_draft(cfg: AutoCuteConfig) -> dict[str, Any]:
    """Run Vision analysis + adaptive cover layout + social pack + real-frame JPEG preview without spending TTS."""
    started = time.time()
    key_ring = _make_key_ring(cfg.api_keys_raw)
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
    display_script = strip_dialogue_markers(raw_script)
    norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
    tts_text = norm.tts_text if norm else raw_script
    cover_lines = _resolve_cover_lines(cfg, display_script, vision_data)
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
        "display_script": display_script,
        "tts_script": tts_text,
        "normalization_rules": norm.rules_applied if norm else [],
        "cover_style": cfg.cover_style,
        "cover_lines": cover_lines,
        "cover_placement": placement,
        "visual_callouts": cfg.callouts_override or vision_data.get("visual_callouts") or [],
        "product_boxes": product_boxes,
        "fx": cfg.fx_events or vision_data.get("fx") or [],
        "censor": cfg.censor or vision_data.get("censor") or [],
        "social_pack": vision_data.get("social_pack") or {},
        "social_files": social_files,
        "variants": vision_data.get("variants") or [],
        "cover_preview_jpg": str(preview_jpg) if preview_jpg.is_file() else None,
        "elapsed_seconds": round(time.time() - started, 2),
    }
    draft_path = cfg.output_dir / f"{stem}_draft.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    draft["draft_path"] = str(draft_path)
    return draft
