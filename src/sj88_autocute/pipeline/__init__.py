"""End-to-end SJ88 AutoCute v4 pipeline integrating Voice8 workflows + Google TTS 3.8.

v2 + v3 + v4 capabilities:
- Photo-to-Reel slideshow (`discover_input_media` + `render_photo_reel`) + PNG Logo + Animated CTA End-Card
- CV Shot Quality Scorer (`auto_trim_junk`, `hook_best_shot`, `auto_rescue`)
- Platform UI Safe-Zones (TikTok/Reels/Shorts/Clean) + Smart Auto-Reframe (9:16/4:5/1:1/16:9)
- Cinematic Motion (Ken Burns / Xfade) + Per-Line Custom Covers + Procedural SFX + Procedural Mood BGM
- Frame-Accurate Dual-Track Alignment + Auto-Fit Pacing + Voice DSP + BGM Auto-Ducking + Original/Voice-File/Dialogue modes
- Multi-Language Auto-Dubbing (`translate`) + Bilingual Dual-Line Subtitles (`--bilingual-sub`)
- Voice Audition Lab (`audition`), Thai Delivery-Style Translator, Hook A/B/C Lab, AutoCute Max Planner (`--outputs max`)
- AI-Agent Control Plane: `doctor`, Smart 3-Tier `patch`, Atomic SKU Filenames (`--sku`), Usage Ledger, `batch --resume`, `watch`, HTML QA Gallery & ZIP
"""

from .settings import (
    PRESET_FIELDS, VARIANT_COVER_ROTATION, VARIANT_VOICE_ROTATION, AutoCuteConfig,
    apply_preset_file, save_preset_file,
)
from .helpers import (
    _sha256_file, _make_key_ring, _resolve_cover_lines, _synthesize_single_or_dialogue,
    _resolve_bgm_path,
)
from .burn import _render_overlays_and_burn
from .draft import run_draft
from .render import run_autocute
from .restyle import run_restyle
from .patch import run_patch
from .translate import run_translate
from .automation import _job_fingerprint, run_batch, run_watch

# Backward compatibility: names the original flat module imported from sibling packages.
from ..agent_ops import allocate_sku_stem, append_usage_log
from ..audio_dsp import (
    concat_dialogue_wavs, mix_sfx_into_wav, prepare_original_media, process_voice_audio,
)
from ..batch_report import (
    discover_batch_jobs, export_deliverable_zip, generate_html_qa_gallery, write_social_pack,
)
from ..compliance import audit_compliance, auto_rewrite_compliant
from ..config import ApiKeyRing, VIDEO_SUFFIXES, detect_thai_font
from ..cover import (
    append_basket_cta_ass, append_opening_cover_ass, append_progress_bar_ass,
    append_visual_callouts_ass, append_watermark_ass, choose_adaptive_cover_layout,
    choose_callout_top_percent, clean_cover_lines, render_cover_preview_jpg,
    resolve_cover_duration, sanitize_cover_custom,
)
from ..google_tts_38 import synthesize_tts_38
from ..media import (
    CUT_OVERSHOOT, SCRIPT_LENGTH_SCALE, composite_green, compute_autofit_pacing,
    discover_input_videos, extract_frames, media_duration, mux_video_and_audio,
    plan_abroll_segments, plan_autocute_maximum, plan_autocute_outputs, plan_beat_synced_cuts,
    plan_smart_beats, probe_video, render_cut,
)
from ..photo_reel import (
    IMAGE_SUFFIXES, append_cta_end_card, discover_input_media, overlay_brand_logo,
    render_photo_reel,
)
from ..platform_safe import (
    compute_smart_reframe_center, get_platform_profile, resolve_aspect_dimensions,
    resolve_subtitle_position,
)
from ..qa_verify import run_qa_audit, text_similarity
from ..shot_scorer import score_video_timeline
from ..spoken_hook import choose_spoken_hooks
from ..subtitles import anchors_from_audio, build_cues, burn_ass_to_mp4, write_ass, write_srt
from ..thai_normalizer import normalize_for_tts
from ..timeline import export_timeline_json, load_timeline_json, parse_export_matrix
from ..translator import (
    get_language_profile, transcribe_source_speech, translate_and_adapt_script,
    translate_cues_bilingual,
)
from ..vision_script import (
    CHARS_PER_SEC, analyze_frames_and_write_script, parse_dialogue_turns,
    strip_dialogue_markers, tighten_script_to_fit,
)
from ..voice_lab import synthesize_mood_bgm

__all__ = [
    "PRESET_FIELDS",
    "VARIANT_COVER_ROTATION",
    "VARIANT_VOICE_ROTATION",
    "AutoCuteConfig",
    "apply_preset_file",
    "save_preset_file",
    "_sha256_file",
    "_make_key_ring",
    "_resolve_cover_lines",
    "_synthesize_single_or_dialogue",
    "_resolve_bgm_path",
    "_render_overlays_and_burn",
    "run_draft",
    "run_autocute",
    "run_restyle",
    "run_patch",
    "run_translate",
    "_job_fingerprint",
    "run_batch",
    "run_watch",
    "allocate_sku_stem",
    "append_usage_log",
    "concat_dialogue_wavs",
    "mix_sfx_into_wav",
    "prepare_original_media",
    "process_voice_audio",
    "discover_batch_jobs",
    "export_deliverable_zip",
    "generate_html_qa_gallery",
    "write_social_pack",
    "audit_compliance",
    "auto_rewrite_compliant",
    "ApiKeyRing",
    "VIDEO_SUFFIXES",
    "detect_thai_font",
    "append_basket_cta_ass",
    "append_opening_cover_ass",
    "append_progress_bar_ass",
    "append_visual_callouts_ass",
    "append_watermark_ass",
    "choose_adaptive_cover_layout",
    "choose_callout_top_percent",
    "clean_cover_lines",
    "render_cover_preview_jpg",
    "resolve_cover_duration",
    "sanitize_cover_custom",
    "synthesize_tts_38",
    "CUT_OVERSHOOT",
    "SCRIPT_LENGTH_SCALE",
    "composite_green",
    "compute_autofit_pacing",
    "discover_input_videos",
    "extract_frames",
    "media_duration",
    "mux_video_and_audio",
    "plan_abroll_segments",
    "plan_autocute_maximum",
    "plan_autocute_outputs",
    "plan_beat_synced_cuts",
    "plan_smart_beats",
    "probe_video",
    "render_cut",
    "IMAGE_SUFFIXES",
    "append_cta_end_card",
    "discover_input_media",
    "overlay_brand_logo",
    "render_photo_reel",
    "compute_smart_reframe_center",
    "get_platform_profile",
    "resolve_aspect_dimensions",
    "resolve_subtitle_position",
    "run_qa_audit",
    "text_similarity",
    "score_video_timeline",
    "choose_spoken_hooks",
    "anchors_from_audio",
    "build_cues",
    "burn_ass_to_mp4",
    "write_ass",
    "write_srt",
    "normalize_for_tts",
    "export_timeline_json",
    "load_timeline_json",
    "parse_export_matrix",
    "get_language_profile",
    "transcribe_source_speech",
    "translate_and_adapt_script",
    "translate_cues_bilingual",
    "CHARS_PER_SEC",
    "analyze_frames_and_write_script",
    "parse_dialogue_turns",
    "strip_dialogue_markers",
    "tighten_script_to_fit",
    "synthesize_mood_bgm",
]
