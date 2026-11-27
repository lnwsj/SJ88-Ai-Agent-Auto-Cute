"""Per-output render state passed between the pipeline stages."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class _OutputState:
    """Per-output render state: the loop preamble plus whatever the selected audio branch produced."""

    out_idx: int
    clip_started: Any
    v_spec: Any
    stem: Any
    cache_dir: Any
    voice_id: Any
    eff_cover_style: Any
    pacing_meta: Any
    sfx_meta: Any
    sfx_events_applied: Any
    compliance_meta: Any
    reframe_meta: Any
    social_pack: Any
    vision_data: Any
    product_boxes: Any
    cut_base_saved: Any
    eff_end_card: Any
    plan: Any = None
    cut_encoder: Any = None
    muxed_mp4: Any = None
    mux_info: Any = None
    anchors: Any = None
    anchor_mode: Any = None
    whisper_meta: Any = None
    display_script: Any = None
    tts_script: Any = None
    tts_receipt: Any = None
    voice_wav: Any = None
    opening_frames: Any = None
    raw_callouts: Any = None
    cover_lines: Any = None
    final_duration: Any = None
    asr_observed: Any = None
