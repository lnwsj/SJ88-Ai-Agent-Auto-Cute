"""Voice DSP tuning, BGM sidechain auto-ducking, and Original-Audio silence-trim/denoise.

Ported from Voice8 `app/v4_voice_dsp.py` and `app/pf_media.py`.
"""

from .original_audio import (
    SILENCE_FILTER, DENOISE_FILTER, EDGE_PADDING, _SILENCE_EVENT, kept_sections,
    prepare_original_media,
)
from .mastering import (
    AUDIO_MASTER_PRESETS, build_voice_dsp_filter, process_voice_audio, concat_dialogue_wavs,
)
from .sfx import SFX_KINDS, _load_custom_sfx_mono, synthesize_sfx_track, mix_sfx_into_wav

# Backward compatibility: names the original flat module imported from sibling packages.
from ..config import find_tool
from ..media import has_encoder, media_duration, probe_video, run_subprocess

__all__ = [
    "SILENCE_FILTER",
    "DENOISE_FILTER",
    "EDGE_PADDING",
    "_SILENCE_EVENT",
    "AUDIO_MASTER_PRESETS",
    "build_voice_dsp_filter",
    "process_voice_audio",
    "kept_sections",
    "prepare_original_media",
    "SFX_KINDS",
    "_load_custom_sfx_mono",
    "synthesize_sfx_track",
    "mix_sfx_into_wav",
    "concat_dialogue_wavs",
    "find_tool",
    "has_encoder",
    "media_duration",
    "probe_video",
    "run_subprocess",
]
