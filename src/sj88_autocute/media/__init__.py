"""Video probing, frame extraction, AutoCute & smart beat cutting, audio mastering, and muxing.

Ported from Voice8 `app/video_routes.py` and `app/autocut_routes.py`, extended with:
- Single-clip smart rhythmic beat cutting (punch-in framing cuts for handheld 9:16 footage)
- Studio audio mastering (highpass + loudnorm) for Google TTS 3.8 WAV output
"""

from .ffmpeg_tools import (
    _ENC_CACHE, run_subprocess, has_encoder, discover_input_videos, filter_complex_args, media_duration,
    probe_video, extract_frames,
)
from .planners import (
    CUT_OVERSHOOT, SCRIPT_LENGTH_SCALE, _windows, plan_autocute_outputs, plan_autocute_maximum,
    plan_smart_beats, plan_beat_synced_cuts, plan_abroll_segments,
)
from .render import (
    composite_green, _video_encoder_args, _XFADE_MAP, COLOR_LOOK_PRESETS, render_cut,
)
from .ken_burns import LEGACY_ZOOM_MAX, RENDER_SHOTS, ken_burns, ken_burns_expr, segment_offsets, zoom_at
from .mux import compute_autofit_pacing, master_voice_wav, mux_video_and_audio

# Backward compatibility: names the original flat module imported from sibling packages.
from ..config import VIDEO_SUFFIXES, find_tool

__all__ = [
    "_ENC_CACHE",
    "CUT_OVERSHOOT",
    "SCRIPT_LENGTH_SCALE",
    "run_subprocess",
    "has_encoder",
    "discover_input_videos",
    "filter_complex_args",
    "media_duration",
    "probe_video",
    "extract_frames",
    "_windows",
    "plan_autocute_outputs",
    "plan_autocute_maximum",
    "plan_smart_beats",
    "plan_beat_synced_cuts",
    "plan_abroll_segments",
    "composite_green",
    "_video_encoder_args",
    "_XFADE_MAP",
    "COLOR_LOOK_PRESETS",
    "render_cut",
    "LEGACY_ZOOM_MAX",
    "RENDER_SHOTS",
    "ken_burns",
    "ken_burns_expr",
    "segment_offsets",
    "zoom_at",
    "compute_autofit_pacing",
    "master_voice_wav",
    "mux_video_and_audio",
    "VIDEO_SUFFIXES",
    "find_tool",
]
