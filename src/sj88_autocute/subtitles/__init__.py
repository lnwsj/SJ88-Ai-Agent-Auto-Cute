"""Timed Thai subtitles ported from Voice8 `app/subtitle_routes.py` + `app/subtitle_layout.py`.

Uses `faster-whisper` as a speech-rate timing oracle (`_TimeMap`) so the exact Thai script sent
to Google TTS 3.8 is projected onto real spoken timestamps with zero ASR spelling errors.
"""

from .chunker import MIN_CUE_SEC, MAX_WORDS_WORDSUB, build_lines, _render_line, build_cues
from .ass_common import (
    SIDE_MARGIN, CaptionWidthFitter, _ass_color, _ass_time, _srt_time, _ass_escape,
    _is_highlight_word,
)
from .lexicon import (
    EXTRA_WORDS, _DANGLING_TAIL_WORDS, _ATTACH_PREV_WORDS, _POWER_KEYWORDS, _tokenize,
)
from .styles import (
    SUBTITLE_STYLES, _ICON_RULES, _detect_cue_icon, _rounded_rect_ass_path, _vector_icon_rows,
)
from .alignment import (
    _WHISPER_CACHE, _load_whisper, reassemble_thai_asr, anchors_from_audio, _TimeMap,
)
from .writer import write_ass
from .export import write_srt, _filter_path, burn_ass_to_mp4

# Backward compatibility: names the original flat module imported from sibling packages.
from ..config import detect_thai_font, find_tool, load_env_files
from ..media import has_encoder, media_duration, run_subprocess

__all__ = [
    "MIN_CUE_SEC",
    "MAX_WORDS_WORDSUB",
    "SIDE_MARGIN",
    "EXTRA_WORDS",
    "_DANGLING_TAIL_WORDS",
    "_ATTACH_PREV_WORDS",
    "_POWER_KEYWORDS",
    "SUBTITLE_STYLES",
    "_ICON_RULES",
    "_detect_cue_icon",
    "_rounded_rect_ass_path",
    "_vector_icon_rows",
    "_TOKENIZER",
    "_WHISPER_CACHE",
    "_tokenize",
    "_load_whisper",
    "reassemble_thai_asr",
    "anchors_from_audio",
    "_TimeMap",
    "build_lines",
    "_render_line",
    "build_cues",
    "CaptionWidthFitter",
    "_ass_color",
    "_ass_time",
    "_srt_time",
    "_ass_escape",
    "_is_highlight_word",
    "write_ass",
    "write_srt",
    "_filter_path",
    "burn_ass_to_mp4",
    "detect_thai_font",
    "find_tool",
    "load_env_files",
    "has_encoder",
    "media_duration",
    "run_subprocess",
]



def __getattr__(name: str):
    """Resolve module globals that a submodule rebinds at runtime (PEP 562)."""
    if name == '_TOKENIZER':
        from . import lexicon
        return lexicon._TOKENIZER
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
