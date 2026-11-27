"""Simple CLI commands: catalogs, compliance, doctor, audition, verify."""
from __future__ import annotations

import json
from pathlib import Path

from ..agent_ops import run_doctor
from ..audio_dsp import AUDIO_MASTER_PRESETS
from ..compliance import COMPLIANCE_PROFILES, audit_compliance, auto_rewrite_compliant
from ..cover import list_cover_styles
from ..google_tts_38 import VIP_VOICES, VOICE_TONE_PROFILES
from ..media import COLOR_LOOK_PRESETS
from ..platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES
from ..qa_verify import run_qa_audit
from ..subtitles import SUBTITLE_STYLES
from ..text_anim import ANIM_SPEED_SCALES, TEXT_ANIM_PRESETS
from ..translator import LANGUAGE_PROFILES
from ..vision_script import HOOK_FRAMEWORKS
from ..voice_lab import BGM_MOODS, run_voice_audition


def _cmd_list(args) -> int:
    """Print a catalog (`--list-voices` / `--list-covers` / `--list-styles`)."""

    if args.list_voices:
        print(json.dumps(VIP_VOICES, ensure_ascii=False, indent=2) if args.json else
              "\n".join(f"{vid:16s}  {label}" for vid, label in VIP_VOICES.items()))
        return 0
    if args.list_covers:
        styles = list_cover_styles()
        print(json.dumps(styles, ensure_ascii=False, indent=2) if args.json else
              "\n".join(f"{item['id']:24s} [{item['category']:17s}] {item['name']}" for item in styles))
        return 0
    if args.list_styles:
        print(json.dumps({
            "subtitle_styles": {k: v["name"] for k, v in SUBTITLE_STYLES.items()},
            "text_animations": {k: v["name"] for k, v in TEXT_ANIM_PRESETS.items()},
            "anim_speeds": list(ANIM_SPEED_SCALES.keys()),
            "hook_frameworks": {k: v["name"] for k, v in HOOK_FRAMEWORKS.items()},
            "color_looks": {k: v["name"] for k, v in COLOR_LOOK_PRESETS.items()},
            "tone_profiles": list(VOICE_TONE_PROFILES.keys()),
            "audio_master_presets": {k: v["name"] for k, v in AUDIO_MASTER_PRESETS.items()},
            "platforms": {k: v["name"] for k, v in PLATFORM_PROFILES.items()},
            "aspects": ["source", *ASPECT_PRESETS.keys()],
            "bgm_moods": {k: v["name"] for k, v in BGM_MOODS.items()},
            "languages": {k: v["name"] for k, v in LANGUAGE_PROFILES.items()},
            "compliance_profiles": list(COMPLIANCE_PROFILES),
        }, ensure_ascii=False, indent=2))
        return 0

    # --- Standalone Compliance Check / Rewrite ---
    raise AssertionError("unreachable: a --list-* flag is always set")


def _cmd_compliance(args) -> int:
    """Standalone compliance audit / auto-safe rewrite (0 render, 0 TTS)."""

    script_txt = args.text.strip() or args.script.strip() or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")
    cover_ov = [l.strip() for l in args.cover_lines.split("|") if l.strip()] if args.cover_lines else []
    prof = args.compliance if args.compliance != "none" else "tiktok_shop"
    if args.auto_safe_rewrite:
        res = auto_rewrite_compliant(
            script=script_txt, cover_lines=cover_ov, callouts=[], end_card=args.end_card, profile=prof,
        )
    else:
        res = audit_compliance({"script": script_txt, "cover_lines": cover_ov, "end_card": args.end_card}, profile=prof)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    passed = res["audit"]["passed"] if "audit" in res else res["passed"]
    return 0 if passed else 1


def _cmd_doctor(args) -> int:
    """Pre-flight diagnostics (`doctor`)."""

    rep = run_doctor(Path(args.output), ping_api=args.ping_api)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        c = rep["checks"]
        print(f"SJ88 AutoCute v4 Doctor — ready={rep['ready_for_render']} issues={rep['issues']}")
        print(f"  Python:   {c['python']['version']}  packages={c['python']['packages']}")
        print(f"  FFmpeg:   nvenc={c['ffmpeg']['h264_nvenc']}  path={c['ffmpeg']['ffmpeg']}")
        print(f"  Compute:  cuda={c['compute']['cuda_available']} ({c['compute']['gpu_name']})  whisper_cache={c['compute']['whisper_cached_models']}")
        print(f"  Font:     {c['thai_font']['family']} (ttf={c['thai_font']['ttf_found']})")
        print(f"  API Keys: {c['api_keys']['count']} slots {[s['hint'] for s in c['api_keys']['slots']]}  ping={c['api_keys']['ping']}")
        print(f"  Storage:  {c['storage']['free_gb']} GB free  logged_runs={c['storage']['usage_log_entries']}")
    return 0 if rep["ok"] else 1


def _cmd_audition(args) -> int:
    """Parallel voice audition lab (`audition`)."""

    sample_text = args.text.strip() or args.script.strip() or "ทุกคนนน! วันนี้พามาลองซอสเคลือบไก่สูตรเผ็ด x2 แค่คลุกก็หอมฉ่ำน่ากินสุด ๆ!"
    v_list = [v.strip() for v in args.voices.split(",") if v.strip()] if args.voices else ["Zephyr", "Laomedeia", "Puck", "Fenrir"]
    res = run_voice_audition(
        sample_text, v_list, Path(args.output),
        tone_profile=args.tone_profile, delivery_style=args.delivery_style, target_lang=args.target_lang,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"OK [audition] — สร้างตัวอย่าง {len(res['voices'])} เสียงใน {res['elapsed_seconds']}s")
        for item in res["voices"]:
            print(f"  {item['voice']:12s} ({item['duration_seconds']}s) -> {item['wav']}")
        print(f"  HTML Player: {res['html_player']}")
    return 0


def _cmd_verify(args) -> int:
    """Standalone QA audit of one MP4 (`verify`)."""

    video_p = Path(args.video or args.input)
    srt_p = Path(args.srt) if args.srt else None
    script_txt = args.script or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")
    qa = run_qa_audit(
        final_mp4=video_p, clean_mp4=None, srt_path=srt_p,
        display_script=script_txt, tts_script=script_txt, asr_observed_text="",
        cover_receipt={"status": "unknown"}, allowed_context=args.note,
        qa_sheet_path=Path(args.output) / f"{video_p.stem}_qa_sheet.jpg", platform=args.platform,
    )
    print(json.dumps(qa, ensure_ascii=False, indent=2))
    return 0 if qa["passed"] else 1
