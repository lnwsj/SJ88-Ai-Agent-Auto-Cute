#!/usr/bin/env python3
"""Lightweight Local MCP Server (JSON-RPC 2.0 over stdio, zero extra dependencies) for SJ88 AutoCute v5.

Lets any MCP-compatible AI Agent (Antigravity, Claude Desktop, Codex, Cursor, VS Code) invoke
SJ88 AutoCute tools directly with typed JSON arguments — zero PowerShell quoting/escaping issues!

Usage:
    py -3.11 scripts/mcp_server.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sj88_autocute.agent_ops import run_doctor  # noqa: E402
from sj88_autocute.audio_dsp import AUDIO_MASTER_PRESETS  # noqa: E402
from sj88_autocute.compliance import COMPLIANCE_PROFILES, audit_compliance, auto_rewrite_compliant  # noqa: E402
from sj88_autocute.cover import list_cover_styles  # noqa: E402
from sj88_autocute.google_tts_38 import VIP_VOICES, VOICE_TONE_PROFILES  # noqa: E402
from sj88_autocute.highlights import run_clip_highlights  # noqa: E402
from sj88_autocute.media import COLOR_LOOK_PRESETS  # noqa: E402
from sj88_autocute.pipeline import (  # noqa: E402
    AutoCuteConfig,
    apply_preset_file,
    run_autocute,
    run_draft,
    run_patch,
    run_translate,
)
from sj88_autocute.platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES  # noqa: E402
from sj88_autocute.subtitles import SUBTITLE_STYLES, start_whisper_warmup_background  # noqa: E402
from sj88_autocute.text_anim import TEXT_ANIM_PRESETS  # noqa: E402
from sj88_autocute.timeline import parse_export_matrix  # noqa: E402
from sj88_autocute.translator import LANGUAGE_PROFILES  # noqa: E402
from sj88_autocute.vision_script import HOOK_FRAMEWORKS  # noqa: E402
from sj88_autocute.voice_lab import BGM_MOODS, run_voice_audition  # noqa: E402

SERVER_INFO = {"name": "sj88-auto-cute-mcp", "version": "5.0.0"}
PROTOCOL_VERSION = "2024-11-05"
_WHISPER_WARM_STARTED = False
_WHISPER_WARM_LOCK = threading.Lock()


def _ensure_whisper_warmup() -> None:
    """Start a background Faster-Whisper preload once per MCP process."""
    global _WHISPER_WARM_STARTED
    if os.environ.get("AUTOCUTE_SKIP_WHISPER_WARM", "").strip().lower() in {"1", "true", "yes"}:
        return
    with _WHISPER_WARM_LOCK:
        if _WHISPER_WARM_STARTED:
            return
        start_whisper_warmup_background()
        _WHISPER_WARM_STARTED = True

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
                "tts_tagged_text": {"type": "string", "description": "Same spoken words after pronunciation normalization with English inline vocal events such as <short pause>. Captions use the plain script."},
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
                "cover_art_path": {"type": "string", "description": "Optional path to transparent generated title artwork; overlays a small title badge near the top of the opening video."},
                "cover_art_paths": {"type": "array", "items": {"type": "string"}, "description": "One distinct transparent title badge path per output, in output order."},
                "cover_text_hash": {"type": "string", "description": "SHA256 of the exact cover title text, copied into the cover receipt for pair consistency."},
                "outputs": {"type": "integer", "minimum": 1, "default": 1},
                "cut_mode": {"type": "string", "enum": ["auto", "beat", "smart", "autocute", "abroll", "keep"], "default": "auto"},
                "target_sec": {"type": "number", "minimum": 0, "default": 0},
                "seg_min": {"type": "number", "minimum": 0.4, "default": 1.2},
                "seg_max": {"type": "number", "minimum": 0.4, "default": 1.8},
                "seed": {"type": "integer", "default": 42},
                "audio_mode": {"type": "string", "enum": ["ai", "original"], "default": "ai"},
                "trim_silence": {"type": "boolean", "default": True},
                "reduce_noise": {"type": "boolean", "default": True},
                "enable_subtitles": {"type": "boolean", "default": True},
                "callouts": {"type": "array", "items": {"type": "object", "required": ["start", "end", "text"], "properties": {"start": {"type": "number"}, "end": {"type": "number"}, "text": {"type": "string"}, "art_path": {"type": "string", "description": "Transparent generated PNG with the exact callout text."}}}},
                "callouts_by_output": {"type": "array", "items": {"type": "array", "items": {"type": "object", "required": ["start", "end", "text", "art_path"], "properties": {"start": {"type": "number"}, "end": {"type": "number"}, "text": {"type": "string"}, "art_path": {"type": "string"}}}}, "description": "One array of generated PNG callouts per output, in output order."},
                "preset": {"type": "string", "default": ""},
                "from_draft": {"type": "string", "default": ""},
                "from_timeline": {"type": "string", "default": ""},
                "voice": {"type": "string", "default": "Zephyr"},
                "tone_profile": {"type": "string", "enum": list(VOICE_TONE_PROFILES)},
                "script": {"type": "string", "description": "Plain spoken script used for alignment and captions."},
                "tts_tagged_text": {"type": "string", "description": "Same spoken words after pronunciation normalization with English inline vocal events such as <short pause>. Captions use the plain script."},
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
                "font_size": {"type": "integer", "default": 140, "description": "Subtitle size in pixels; 0 selects automatic sizing."},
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
                "tts_tagged_text": {"type": "string", "description": "Same spoken words after pronunciation normalization with English inline vocal events such as <short pause>. Captions use the plain script."},
                "tone_profile": {"type": "string", "enum": list(VOICE_TONE_PROFILES)},
                "delivery_style": {"type": "string"},
                "script": {"type": "string"},
                "cover_style": {"type": "string"},
                "cover_lines": {"type": "array", "items": {"type": "string"}},
                "cover_art_path": {"type": "string", "description": "Transparent generated title artwork image path; overlays a small title badge near the top of the opening video."},
                "cover_text_hash": {"type": "string", "description": "SHA256 of the exact cover title text, copied into the cover receipt for pair consistency."},
                "callouts": {"type": "array", "items": {"type": "object", "required": ["start", "end", "text"], "properties": {"start": {"type": "number"}, "end": {"type": "number"}, "text": {"type": "string"}, "art_path": {"type": "string", "description": "Transparent generated PNG with the exact callout text."}}}},
                "sub_style": {"type": "string"},
                "font_size": {"type": "integer", "description": "Subtitle size in pixels; 0 selects automatic sizing."},
                "enable_subtitles": {"type": "boolean", "default": True},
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


def _dispatch_tool(name: str, args: dict[str, Any]) -> Any:
    if name == "autocute_doctor":
        return run_doctor(Path(args.get("output_dir") or "output"), ping_api=bool(args.get("ping_api", False)))
    if name == "autocute_list_catalog":
        return {
            "voices": VIP_VOICES,
            "tone_profiles": list(VOICE_TONE_PROFILES.keys()),
            "cover_styles_count": len(list_cover_styles()),
            "subtitle_styles": {k: v["name"] for k, v in SUBTITLE_STYLES.items()},
            "text_animations": {k: v["name"] for k, v in TEXT_ANIM_PRESETS.items()},
            "hook_frameworks": {k: v["name"] for k, v in HOOK_FRAMEWORKS.items()},
            "color_looks": {k: v["name"] for k, v in COLOR_LOOK_PRESETS.items()},
            "audio_master_presets": {k: v["name"] for k, v in AUDIO_MASTER_PRESETS.items()},
            "bgm_moods": {k: v["name"] for k, v in BGM_MOODS.items()},
            "platforms": {k: v["name"] for k, v in PLATFORM_PROFILES.items()},
            "aspects": ["source", *ASPECT_PRESETS.keys()],
            "languages": {k: v["name"] for k, v in LANGUAGE_PROFILES.items()},
            "compliance_profiles": list(COMPLIANCE_PROFILES),
        }
    if name == "autocute_compliance_check":
        prof = str(args.get("profile") or "tiktok_shop")
        if args.get("auto_rewrite"):
            return auto_rewrite_compliant(
                script=str(args.get("script") or ""),
                cover_lines=list(args.get("cover_lines") or []),
                callouts=[],
                end_card=str(args.get("end_card") or ""),
                profile=prof,
            )
        return audit_compliance(
            {"script": args.get("script", ""), "cover_lines": args.get("cover_lines") or [], "end_card": args.get("end_card", "")},
            profile=prof,
        )
    if name == "autocute_audition":
        return run_voice_audition(
            str(args["text"]),
            list(args.get("voices") or ["Zephyr", "Laomedeia", "Puck"]),
            Path(args.get("output_dir") or "output"),
            tone_profile=str(args.get("tone_profile") or "tiktok"),
            delivery_style=str(args.get("delivery_style") or ""),
            tts_tagged_text=str(args.get("tts_tagged_text") or ""),
            target_lang=str(args.get("target_lang") or "th"),
        )
    if name == "autocute_draft":
        cfg = AutoCuteConfig(
            input_path=Path(args.get("input_path") or "input"),
            output_dir=Path(args.get("output_dir") or "output"),
            platform=str(args.get("platform") or "tiktok"),
            variants=int(args.get("variants") or 1),
            note=str(args.get("note") or ""),
        )
        if args.get("preset"):
            apply_preset_file(cfg, Path(args["preset"]))
        return run_draft(cfg)
    if name == "autocute_render":
        cfg = AutoCuteConfig(
            input_path=Path(args.get("input_path") or "input"),
            output_dir=Path(args.get("output_dir") or "output"),
            cover_art_path=Path(args["cover_art_path"]) if args.get("cover_art_path") else None,
            cover_art_paths=[Path(p) for p in (args.get("cover_art_paths") or [])],
            cover_text_hash=str(args.get("cover_text_hash") or ""),
            outputs=int(args.get("outputs", 1)),
            cut_mode=str(args.get("cut_mode") or "auto"),
            target_sec=float(args.get("target_sec", 0)),
            seg_min=float(args.get("seg_min", 1.2)),
            seg_max=float(args.get("seg_max", 1.8)),
            seed=int(args.get("seed", 42)),
            audio_mode=str(args.get("audio_mode") or "ai"),
            trim_silence=bool(args.get("trim_silence", True)),
            reduce_noise=bool(args.get("reduce_noise", True)),
            enable_subtitles=bool(args.get("enable_subtitles", True)),
            callouts_override=list(args.get("callouts") or []),
            callouts_by_output=list(args.get("callouts_by_output") or []),
            from_draft=Path(args["from_draft"]) if args.get("from_draft") else None,
            from_timeline=Path(args["from_timeline"]) if args.get("from_timeline") else None,
            voice=str(args.get("voice") or "Zephyr"),
            tone_profile=str(args.get("tone_profile") or "tiktok"),
            script_override=str(args.get("script") or ""),
            delivery_style=str(args.get("delivery_style") or ""),
            tts_tagged_text=str(args.get("tts_tagged_text") or ""),
            audio_master=str(args.get("audio_master") or "tiktok_punch"),
            platform=str(args.get("platform") or "tiktok"),
            export_matrix=parse_export_matrix(args.get("export_matrix")),
            bgm_mood=str(args.get("bgm_mood") or ""),
            sfx=bool(args.get("sfx", False)),
            bilingual_sub=str(args.get("bilingual_sub") or ""),
            text_anim=str(args.get("text_anim") or "slide_alt"),
            sub_anim=str(args.get("sub_anim") or ""),
            anim_speed=str(args.get("anim_speed") or "normal"),
            sub_style=str(args.get("sub_style") or "karaoke"),
            font_size=int(args.get("font_size", 140)),
            hook_framework=str(args.get("hook_framework") or "auto"),
            loop_ending=bool(args.get("loop_ending", False)),
            look=str(args.get("look") or "standard"),
            motion=str(args.get("motion") or "none"),
            punch_zoom=bool(args.get("punch_zoom", False)),
            progress_bar=bool(args.get("progress_bar", False)),
            basket_cta=str(args.get("basket_cta") or ""),
            reaction_icons=bool(args.get("reaction_icons", False)),
            compliance=str(args.get("compliance") or "none"),
            auto_safe_rewrite=bool(args.get("auto_safe_rewrite", False)),
            end_card=str(args.get("end_card") or ""),
            sku=str(args.get("sku") or ""),
            watermark=str(args.get("watermark") or ""),
            note=str(args.get("note") or ""),
            export_zip=bool(args.get("export_zip", False)),
        )
        if args.get("preset"):
            apply_preset_file(cfg, Path(args["preset"]), set(args))
        return run_autocute(cfg)
    if name == "autocute_patch":
        return run_patch(
            Path(args["cache_dir"]),
            Path(args.get("output_dir") or "output"),
            voice=args.get("voice"),
            delivery_style=args.get("delivery_style"),
            tts_tagged_text=args.get("tts_tagged_text"),
            tone_profile=args.get("tone_profile"),
            script=args.get("script"),
            cover_style=args.get("cover_style"),
            cover_lines=args.get("cover_lines"),
            cover_art_path=Path(args["cover_art_path"]) if args.get("cover_art_path") else None,
            cover_text_hash=str(args.get("cover_text_hash") or ""),
            callouts=args.get("callouts"),
            sub_style=args.get("sub_style"),
            font_size=args.get("font_size"),
            enable_subtitles=bool(args.get("enable_subtitles", True)),
            bilingual_sub=args.get("bilingual_sub"),
            text_anim=args.get("text_anim"),
            sub_anim=args.get("sub_anim"),
            anim_speed=args.get("anim_speed"),
            platform=args.get("platform"),
            end_card=args.get("end_card"),
            output_suffix=str(args.get("suffix") or "patched"),
        )
    if name == "autocute_translate":
        cfg = AutoCuteConfig(
            input_path=Path(args["input_path"]),
            output_dir=Path(args.get("output_dir") or "output"),
            target_lang=str(args.get("target_lang") or "th"),
            bilingual_sub=str(args.get("bilingual_sub") or ""),
            voice=str(args.get("voice") or "Zephyr"),
            platform=str(args.get("platform") or "tiktok"),
        )
        return run_translate(cfg, source_lang=str(args.get("source_lang") or ""))
    if name == "autocute_clip_highlights":
        cfg = AutoCuteConfig(
            input_path=Path(args["input_path"]),
            output_dir=Path(args.get("output_dir") or "output"),
            audio_mode=str(args.get("audio_mode") or "original"),
            platform=str(args.get("platform") or "tiktok"),
            note=str(args.get("note") or ""),
        )
        return run_clip_highlights(
            cfg,
            count=int(args.get("count") or 3),
            min_sec=float(args.get("min_sec") or 12.0),
            max_sec=float(args.get("max_sec") or 45.0),
        )
    raise ValueError(f"Unknown tool: {name}")


def handle_rpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 MCP message and return a response object (or None for notifications)."""
    method = req.get("method", "")
    req_id = req.get("id")
    if method == "notifications/initialized" or req_id is None:
        return None
    if method == "initialize":
        _ensure_whisper_warmup()
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params") or {}
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        try:
            payload = _dispatch_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_rpc_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
