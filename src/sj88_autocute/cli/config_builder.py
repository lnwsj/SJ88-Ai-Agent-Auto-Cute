"""Translate parsed CLI flags into the shared `AutoCuteConfig`."""
from __future__ import annotations

from pathlib import Path

from ..pipeline import AutoCuteConfig, apply_preset_file, save_preset_file
from ..timeline import parse_export_matrix

from .parser import _parse_callouts, _parse_cover_custom


def build_config(args, explicit: set[str]) -> AutoCuteConfig:
    """Build the shared `AutoCuteConfig` for render / draft / translate / batch / watch."""

    # --- Shared AutoCuteConfig for render, draft, translate, batch, watch ---
    outputs_raw = str(args.outputs).strip().lower()
    outputs_max = outputs_raw == "max"
    outputs_int = 1 if outputs_max else max(1, int(outputs_raw))
    script_override = args.script or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")

    cfg = AutoCuteConfig(
        input_path=Path(args.input),
        output_dir=Path(args.output),
        outputs=outputs_int,
        outputs_max=outputs_max,
        variants=max(1, min(3, args.variants)),
        cut_mode=args.cut_mode,
        target_sec=args.target_sec,
        seg_min=args.seg_min,
        seg_max=args.seg_max,
        seed=args.seed,
        color_grade=not args.no_color_grade,
        platform=args.platform,
        aspect=args.aspect,
        fit_mode=args.fit,
        motion=args.motion,
        punch_zoom=args.punch_zoom,
        look=args.look,
        hook_framework=args.hook_framework,
        loop_ending=args.loop_ending,
        progress_bar=args.progress_bar,
        basket_cta=args.basket_cta,
        reaction_icons=args.reaction_icons,
        transition=args.transition,
        transition_sec=args.transition_sec,
        fit_pace=args.fit_pace,
        auto_trim_junk=args.auto_trim_junk,
        hook_best_shot=args.hook_best_shot,
        auto_rescue=args.auto_rescue,
        logo_path=Path(args.logo) if args.logo else None,
        logo_pos=args.logo_pos,
        logo_scale=args.logo_scale,
        end_card=args.end_card,
        end_card_sub=args.end_card_sub,
        end_card_sec=args.end_card_sec,
        target_lang=args.target_lang,
        bilingual_sub=args.bilingual_sub,
        sku=args.sku,
        audio_master=args.audio_master,
        highlight_keywords=args.highlight_keywords,
        compliance=args.compliance,
        auto_safe_rewrite=args.auto_safe_rewrite,
        export_matrix=parse_export_matrix(args.export_matrix),
        from_timeline=Path(args.from_timeline) if args.from_timeline else None,
        b_roll_path=Path(args.b_roll) if args.b_roll else None,
        ab_a_sec=args.ab_a_sec,
        ab_b_sec=args.ab_b_sec,
        chroma_bg=Path(args.chroma_bg) if args.chroma_bg else None,
        chroma_key=args.chroma_key,
        chroma_similarity=args.chroma_similarity,
        chroma_blend=args.chroma_blend,
        chroma_despill=args.chroma_despill,
        audio_mode=args.audio_mode,
        voice_file=Path(args.voice_file) if args.voice_file else None,
        dialogue=args.dialogue,
        voice_b=args.voice_b,
        trim_silence=not args.no_trim_silence,
        reduce_noise=not args.no_denoise,
        voice=args.voice,
        voices=[v.strip() for v in args.voices.split(",") if v.strip()] if args.voices else [],
        tone=args.tone,
        tone_profile=args.tone_profile,
        delivery_style=args.delivery_style,
        note=args.note,
        length_scale=args.length_scale,
        pronunciation_file=Path(args.pronunciation_file) if args.pronunciation_file else None,
        voice_speed=args.voice_speed,
        voice_pitch=args.voice_pitch,
        voice_gain_db=args.voice_gain_db,
        bgm_path=Path(args.bgm) if args.bgm else None,
        bgm_mood=args.bgm_mood,
        bgm_volume=args.bgm_volume,
        bgm_ducking=not args.no_bgm_ducking,
        sfx=args.sfx,
        sfx_volume=args.sfx_volume,
        mix_mode=args.mix,
        original_volume=args.original_volume,
        enable_cover=not args.no_cover,
        cover_style=args.cover_style,
        cover_position=args.cover_position,
        cover_duration=args.cover_duration,
        cover_duration_mode=args.cover_duration_mode,
        cover_custom=_parse_cover_custom(args.cover_custom),
        cover_source=args.cover_source,
        cover_lines_override=[l.strip() for l in args.cover_lines.split("|") if l.strip()] if args.cover_lines else [],
        enable_callouts=not args.no_callouts,
        callout_count=args.callout_count,
        callout_bg=args.callout_bg,
        callouts_override=_parse_callouts(args.callouts, args.callouts_json),
        animate_overlays=not args.no_animate,
        text_anim=args.text_anim,
        sub_anim=args.sub_anim,
        anim_speed=args.anim_speed,
        watermark=args.watermark,
        enable_subtitles=not args.no_subtitles,
        sub_style=args.sub_style,
        sub_position=args.sub_position,
        sub_position_explicit=("sub_position" in explicit),
        font_size=args.font_size,
        wordsub=not args.phrase_sub,
        font_name=args.font,
        script_override=script_override,
        from_draft=Path(args.from_draft) if args.from_draft else None,
        keep_cache=not args.no_cache,
        run_verify=not args.no_verify,
        self_retry_tts=not args.no_self_retry,
        export_html=not args.no_html,
        export_zip=args.zip,
        whisper_model=args.whisper_model,
        whisper_device=args.whisper_device,
        api_keys_raw=args.api_keys,
    )
    if args.preset:
        apply_preset_file(cfg, Path(args.preset), explicit)
    if args.save_preset:
        save_preset_file(cfg, Path(args.save_preset))
    return cfg
