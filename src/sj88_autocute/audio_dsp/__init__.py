"""Voice DSP tuning, BGM sidechain auto-ducking, and Original-Audio silence-trim/denoise.

Ported from Voice8 `app/v4_voice_dsp.py` and `app/pf_media.py`.
"""

from .denoise import MODES as DENOISE_MODES, deepfilter_available, denoise_wav, noise_floor, resolve_mode
from .original_audio import (
    SILENCE_FILTER, DENOISE_FILTER, EDGE_PADDING, _SILENCE_EVENT, kept_sections,
    prepare_original_media,
)
from .mastering import (
    AUDIO_MASTER_PRESETS, build_voice_dsp_filter, process_voice_audio, concat_dialogue_wavs,
)
from .sfx import SFX_KINDS, _load_custom_sfx_mono, synthesize_sfx_track, mix_sfx_into_wav
from .speech import (
    KEEP_GAP, MIN_GAP, MIN_SHOT, TAIL, decode_mono, plan_speech, shot_plan, speech_sections, to_output_time, to_source_time,
    trim_speech_audio, vad_segments,
)

# Backward compatibility: names the original flat module imported from sibling packages.
from ..config import find_tool
from ..media import has_encoder, media_duration, probe_video, run_subprocess

__all__ = [
    "SILENCE_FILTER",
    "DENOISE_FILTER",
    "DENOISE_MODES",
    "deepfilter_available",
    "denoise_wav",
    "noise_floor",
    "resolve_mode",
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
    "KEEP_GAP",
    "MIN_GAP",
    "MIN_SHOT",
    "TAIL",
    "decode_mono",
    "plan_speech",
    "shot_plan",
    "speech_sections",
    "to_output_time",
    "to_source_time",
    "trim_speech_audio",
    "vad_segments",
    "find_tool",
    "has_encoder",
    "media_duration",
    "probe_video",
    "run_subprocess",
]
