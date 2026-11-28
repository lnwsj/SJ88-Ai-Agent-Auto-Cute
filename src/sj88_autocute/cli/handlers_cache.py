"""CLI commands that rebuild from a render cache: `restyle` and `patch`."""
from __future__ import annotations

import json
from pathlib import Path

from ..pipeline import run_patch, run_restyle

from .parser import _parse_callouts, _parse_cover_custom, _parse_fx_json


def _cmd_restyle_patch(args, explicit) -> int:
    """Tier-0 `restyle` and smart Tier-0 / Tier-1 `patch` from a render cache."""

    if not args.cache:
        raise SystemExit(f"คำสั่ง {args.command} ต้องระบุ --cache (เช่น --cache output/.cache/VID_...)")
    cover_ov = [l.strip() for l in args.cover_lines.split("|") if l.strip()] if args.cover_lines else None
    callouts_ov = _parse_callouts(args.callouts, args.callouts_json) if (args.callouts or args.callouts_json) else None
    custom_ov = _parse_cover_custom(args.cover_custom) if args.cover_custom else None
    fx_ov = _parse_fx_json(args.fx_json) if args.fx_json else None
    script_ov = (args.script or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")) if "script" in explicit else None

    if args.command == "patch":
        res = run_patch(
            Path(args.cache), Path(args.output),
            voice=args.voice if "voice" in explicit else None,
            voice_speed=args.voice_speed if "voice_speed" in explicit else None,
            voice_pitch=args.voice_pitch if "voice_pitch" in explicit else None,
            voice_gain_db=args.voice_gain_db if "voice_gain_db" in explicit else None,
            tone_profile=args.tone_profile if "tone_profile" in explicit else None,
            delivery_style=args.delivery_style if "delivery_style" in explicit else None,
            script=script_ov,
            sfx=args.sfx if "sfx" in explicit else None,
            bgm_mood=args.bgm_mood if "bgm_mood" in explicit else None,
            bgm_path=Path(args.bgm) if ("bgm_path" in explicit and args.bgm) else None,
            target_lang=args.target_lang if "target_lang" in explicit else None,
            cover_style=args.cover_style if "cover_style" in explicit else None,
            cover_position=args.cover_position if "cover_position" in explicit else None,
            cover_scale=args.cover_scale if "cover_scale" in explicit else None,
            cover_duration=args.cover_duration if "cover_duration" in explicit else None,
            cover_duration_mode=args.cover_duration_mode if "cover_duration_mode" in explicit else None,
            cover_custom=custom_ov, cover_lines=cover_ov, callouts=callouts_ov,
            callout_bg=args.callout_bg if "callout_bg" in explicit else None,
            fx_events=fx_ov,
            sub_style=args.sub_style if "sub_style" in explicit else None,
            sub_position=args.sub_position if "sub_position" in explicit else None,
            bilingual_sub=args.bilingual_sub if "bilingual_sub" in explicit else None,
            platform=args.platform if "platform" in explicit else None,
            text_anim=args.text_anim if "text_anim" in explicit else None,
            sub_anim=args.sub_anim if "sub_anim" in explicit else None,
            anim_speed=args.anim_speed if "anim_speed" in explicit else None,
            progress_bar=args.progress_bar if "progress_bar" in explicit else None,
            basket_cta=args.basket_cta if "basket_cta" in explicit else None,
            reaction_icons=args.reaction_icons if "reaction_icons" in explicit else None,
            watermark=args.watermark if "watermark" in explicit else None,
            logo_path=Path(args.logo) if ("logo_path" in explicit and args.logo) else None,
            logo_pos=args.logo_pos if "logo_pos" in explicit else None,
            end_card=args.end_card if "end_card" in explicit else None,
            end_card_sub=args.end_card_sub if "end_card_sub" in explicit else None,
            output_suffix=args.suffix or "patched",
            run_verify=not args.no_verify,
            api_keys_raw=args.api_keys,
        )
    else:
        res = run_restyle(
            Path(args.cache), Path(args.output),
            cover_style=args.cover_style if "cover_style" in explicit else None,
            cover_position=args.cover_position if "cover_position" in explicit else None,
            cover_scale=args.cover_scale if "cover_scale" in explicit else None,
            cover_duration=args.cover_duration if "cover_duration" in explicit else None,
            cover_duration_mode=args.cover_duration_mode if "cover_duration_mode" in explicit else None,
            cover_custom=custom_ov, cover_lines=cover_ov,
            enable_cover=not args.no_cover, callouts=callouts_ov,
            callout_bg=args.callout_bg if "callout_bg" in explicit else None,
            fx_events=fx_ov,
            enable_callouts=not args.no_callouts,
            sub_style=args.sub_style if "sub_style" in explicit else None,
            sub_position=args.sub_position if "sub_position" in explicit else None,
            font_size=args.font_size if "font_size" in explicit else None,
            wordsub=(not args.phrase_sub) if "wordsub" in explicit else None,
            bilingual_sub=args.bilingual_sub if "bilingual_sub" in explicit else None,
            enable_subtitles=not args.no_subtitles,
            platform=args.platform if "platform" in explicit else None,
            animate_overlays=(not args.no_animate) if "animate_overlays" in explicit else None,
            text_anim=args.text_anim if "text_anim" in explicit else None,
            sub_anim=args.sub_anim if "sub_anim" in explicit else None,
            anim_speed=args.anim_speed if "anim_speed" in explicit else None,
            progress_bar=args.progress_bar if "progress_bar" in explicit else None,
            basket_cta=args.basket_cta if "basket_cta" in explicit else None,
            reaction_icons=args.reaction_icons if "reaction_icons" in explicit else None,
            watermark=args.watermark if "watermark" in explicit else None,
            logo_path=Path(args.logo) if ("logo_path" in explicit and args.logo) else None,
            logo_pos=args.logo_pos if "logo_pos" in explicit else None,
            end_card=args.end_card if "end_card" in explicit else None,
            end_card_sub=args.end_card_sub if "end_card_sub" in explicit else None,
            end_card_sec=args.end_card_sec if "end_card_sec" in explicit else None,
            font_name=args.font, output_suffix=args.suffix or "restyled",
            run_verify=not args.no_verify, api_keys_raw=args.api_keys,
        )

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"OK [{res['mode']} Tier-{res.get('tier', 0)}] — เสร็จใน {res['elapsed_seconds']}s (skipped={res.get('stages_skipped')})")
        print(f"  MP4: {res['final_mp4']}")
        if res.get("qa", {}).get("qa_sheet"):
            print(f"  QA:  passed={res['qa']['passed']} warnings={res['qa']['warnings']} sheet={res['qa']['qa_sheet']}")
    return 0
