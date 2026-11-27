"""Typed JSON schemas of the MCP tools exposed by the server."""
from __future__ import annotations

from typing import Any

from ..compliance import COMPLIANCE_PROFILES
from ..media import COLOR_LOOK_PRESETS
from ..subtitles import SUBTITLE_STYLES
from ..text_anim import TEXT_ANIM_PRESETS
from ..vision_script import HOOK_FRAMEWORKS


TOOLS: list[dict[str, Any]] = [
    {
        "name": "autocute_doctor",
        "description": "Run pre-flight diagnostics (FFmpeg/NVENC, CUDA/Whisper cache, Thai font, redacted API keys, disk space).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "output_dir": {"type": "string", "default": "output"},
                "ping_api": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "autocute_list_catalog",
        "description": "List all 30 Google TTS 3.8 voices, 55 cover templates, subtitle styles, audio master presets, BGM moods, platforms, and compliance profiles.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "autocute_compliance_check",
        "description": "Audit Thai script/cover/callouts/end-card against TikTok Shop, Shopee Video, or Thai FDA rules, with optional auto-safe rewrite.",
        "inputSchema": {
            "type": "object",
            "required": ["script"],
            "properties": {
                "script": {"type": "string"},
                "cover_lines": {"type": "array", "items": {"type": "string"}},
                "end_card": {"type": "string", "default": ""},
                "profile": {"type": "string", "enum": list(COMPLIANCE_PROFILES), "default": "tiktok_shop"},
                "auto_rewrite": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "autocute_audition",
        "description": "Synthesize a short Thai/multi-language hook across 2-6 Google TTS 3.8 voices in parallel with an interactive HTML audition player.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string"},
                "voices": {"type": "array", "items": {"type": "string"}, "default": ["Zephyr", "Laomedeia", "Puck"]},
                "tone_profile": {"type": "string", "default": "tiktok"},
                "delivery_style": {"type": "string", "default": ""},
                "target_lang": {"type": "string", "default": "th"},
                "output_dir": {"type": "string", "default": "output"},
            },
        },
    },
    {
        "name": "autocute_draft",
        "description": "Analyze input video/photos with Gemini Vision, generate script/cover/social pack & real-frame cover preview JPG without spending TTS.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string", "default": "input"},
                "output_dir": {"type": "string", "default": "output"},
                "preset": {"type": "string", "default": ""},
                "platform": {"type": "string", "default": "tiktok"},
                "variants": {"type": "integer", "default": 1},
                "note": {"type": "string", "default": ""},
            },
        },
    },
    {
        "name": "autocute_render",
        "description": "Render full short-form video (or Photo-to-Reel) with Google TTS 3.8, adaptive covers, clause-aware Thai/bilingual subtitles, compliance guard, export matrix & QA Gate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string", "default": "input"},
                "output_dir": {"type": "string", "default": "output"},
                "preset": {"type": "string", "default": ""},
                "from_draft": {"type": "string", "default": ""},
                "from_timeline": {"type": "string", "default": ""},
                "voice": {"type": "string", "default": "Zephyr"},
                "delivery_style": {"type": "string", "default": ""},
                "audio_master": {"type": "string", "default": "tiktok_punch"},
                "platform": {"type": "string", "default": "tiktok"},
                "export_matrix": {"type": "string", "default": ""},
                "bgm_mood": {"type": "string", "default": ""},
                "sfx": {"type": "boolean", "default": False},
                "bilingual_sub": {"type": "string", "default": ""},
                "text_anim": {"type": "string", "enum": sorted(TEXT_ANIM_PRESETS.keys()), "default": "slide_alt"},
                "sub_anim": {"type": "string", "default": ""},
                "anim_speed": {"type": "string", "enum": ["fast", "normal", "smooth"], "default": "normal"},
                "sub_style": {"type": "string", "enum": sorted(SUBTITLE_STYLES.keys()), "default": "karaoke"},
                "hook_framework": {"type": "string", "enum": sorted(HOOK_FRAMEWORKS.keys()), "default": "auto"},
                "loop_ending": {"type": "boolean", "default": False},
                "look": {"type": "string", "enum": sorted(COLOR_LOOK_PRESETS.keys()), "default": "standard"},
                "motion": {"type": "string", "enum": ["none", "kenburns", "dynamic"], "default": "none"},
                "punch_zoom": {"type": "boolean", "default": False},
                "progress_bar": {"type": "boolean", "default": False},
                "basket_cta": {"type": "string", "default": ""},
                "reaction_icons": {"type": "boolean", "default": False},
                "compliance": {"type": "string", "default": "none"},
                "auto_safe_rewrite": {"type": "boolean", "default": False},
                "end_card": {"type": "string", "default": ""},
                "sku": {"type": "string", "default": ""},
                "watermark": {"type": "string", "default": ""},
                "note": {"type": "string", "default": ""},
                "export_zip": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "autocute_patch",
        "description": "Smart incremental edit from cache: Tier 0 (~4s, 0 API) for overlay/platform tweaks, or Tier 1 (~12s, 0 Vision/0 video cut) for voice/script/BGM changes.",
        "inputSchema": {
            "type": "object",
            "required": ["cache_dir"],
            "properties": {
                "cache_dir": {"type": "string"},
                "output_dir": {"type": "string", "default": "output"},
                "voice": {"type": "string"},
                "delivery_style": {"type": "string"},
                "script": {"type": "string"},
                "cover_style": {"type": "string"},
                "cover_lines": {"type": "array", "items": {"type": "string"}},
                "sub_style": {"type": "string"},
                "bilingual_sub": {"type": "string"},
                "text_anim": {"type": "string"},
                "sub_anim": {"type": "string"},
                "anim_speed": {"type": "string"},
                "platform": {"type": "string"},
                "end_card": {"type": "string"},
                "suffix": {"type": "string", "default": "patched"},
            },
        },
    },
    {
        "name": "autocute_translate",
        "description": "Transcribe foreign speech and dub/localize into target language (th/en/zh/ja/ko/vi/id) with optional bilingual subtitles.",
        "inputSchema": {
            "type": "object",
            "required": ["input_path"],
            "properties": {
                "input_path": {"type": "string"},
                "output_dir": {"type": "string", "default": "output"},
                "source_lang": {"type": "string", "default": ""},
                "target_lang": {"type": "string", "default": "th"},
                "bilingual_sub": {"type": "string", "default": ""},
                "voice": {"type": "string", "default": "Zephyr"},
                "platform": {"type": "string", "default": "tiktok"},
            },
        },
    },
    {
        "name": "autocute_clip_highlights",
        "description": "Automatically clip a long video/live recording into top N viral 9:16 highlight shorts with covers, subtitles, and HTML gallery.",
        "inputSchema": {
            "type": "object",
            "required": ["input_path"],
            "properties": {
                "input_path": {"type": "string"},
                "output_dir": {"type": "string", "default": "output"},
                "count": {"type": "integer", "default": 3},
                "min_sec": {"type": "number", "default": 12.0},
                "max_sec": {"type": "number", "default": 45.0},
                "audio_mode": {"type": "string", "default": "original"},
                "platform": {"type": "string", "default": "tiktok"},
                "note": {"type": "string", "default": ""},
            },
        },
    },
]
