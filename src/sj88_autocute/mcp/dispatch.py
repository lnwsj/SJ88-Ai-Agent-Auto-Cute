"""Route one MCP tool call to the matching pipeline function."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..agent_ops import run_doctor
from ..audio_dsp import AUDIO_MASTER_PRESETS
from ..compliance import COMPLIANCE_PROFILES, audit_compliance, auto_rewrite_compliant
from ..cover import list_cover_styles
from ..google_tts_38 import VIP_VOICES, VOICE_TONE_PROFILES
from ..highlights import run_clip_highlights
from ..media import COLOR_LOOK_PRESETS
from ..pipeline import (
    AutoCuteConfig, apply_preset_file, run_autocute, run_draft, run_patch, run_translate,
)
from ..platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES
from ..subtitles import SUBTITLE_STYLES
from ..text_anim import TEXT_ANIM_PRESETS
from ..timeline import parse_export_matrix
from ..translator import LANGUAGE_PROFILES
from ..vision_script import HOOK_FRAMEWORKS
from ..voice_lab import BGM_MOODS, run_voice_audition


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
            from_draft=Path(args["from_draft"]) if args.get("from_draft") else None,
            from_timeline=Path(args["from_timeline"]) if args.get("from_timeline") else None,
            voice=str(args.get("voice") or "Zephyr"),
            delivery_style=str(args.get("delivery_style") or ""),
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
            apply_preset_file(cfg, Path(args["preset"]))
        return run_autocute(cfg)
    if name == "autocute_patch":
        return run_patch(
            Path(args["cache_dir"]),
            Path(args.get("output_dir") or "output"),
            voice=args.get("voice"),
            delivery_style=args.get("delivery_style"),
            script=args.get("script"),
            cover_style=args.get("cover_style"),
            cover_lines=args.get("cover_lines"),
            sub_style=args.get("sub_style"),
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
