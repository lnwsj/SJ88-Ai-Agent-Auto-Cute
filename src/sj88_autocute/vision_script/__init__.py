"""Gemini 3.8 Flash Vision -> Thai product-review script, cover lines, and visual callouts.

Combines Voice8's proven prompts:
- `app/v6_auto_product_review.py` (anti-hallucination, direct viewer-facing Thai review voice)
- `app/video_routes.py` (frame-ordered narration + cover_lines JSON + safety retry)
- Visual callout extraction ("เติมตัวหนังสือตามภาพ") synced to what's actually visible in the frames
"""

from .gemini_client import (
    GEMINI_MODELS_BASE, _SAFETY_CATEGORIES, _RETRYABLE_HTTP, _parse_json,
    FALLBACK_VISION_MODELS, _call_gemini_generate,
)
from .script_writer import (
    CHARS_PER_SEC, parse_dialogue_turns, strip_dialogue_markers, tighten_script_to_fit,
    _clean_callouts, _clean_social_pack, analyze_frames_and_write_script,
)
from .prompts import HOOK_FRAMEWORKS, REVIEW_AND_VISUAL_PROMPT

# Backward compatibility: names the original flat module imported from sibling packages.
from ..config import ApiKeyRing, vision_model

__all__ = [
    "GEMINI_MODELS_BASE",
    "CHARS_PER_SEC",
    "HOOK_FRAMEWORKS",
    "_SAFETY_CATEGORIES",
    "_RETRYABLE_HTTP",
    "REVIEW_AND_VISUAL_PROMPT",
    "_parse_json",
    "FALLBACK_VISION_MODELS",
    "_call_gemini_generate",
    "parse_dialogue_turns",
    "strip_dialogue_markers",
    "tighten_script_to_fit",
    "_clean_callouts",
    "_clean_social_pack",
    "analyze_frames_and_write_script",
    "ApiKeyRing",
    "vision_model",
]
