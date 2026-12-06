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
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from dataclasses import asdict, dataclass, field
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any

from .agent_ops import allocate_sku_stem, append_usage_log, resolve_under_directory, sanitize_job_dirname
from .logging_util import get_logger
from .audio_dsp import AUDIO_MASTER_PRESETS, concat_dialogue_wavs, mix_sfx_into_wav, prepare_original_media, process_voice_audio
from .batch_report import discover_batch_jobs, export_deliverable_zip, generate_html_qa_gallery, write_social_pack
from .compliance import COMPLIANCE_PROFILES, audit_compliance, auto_rewrite_compliant
from .config import ApiKeyRing, VIDEO_SUFFIXES, detect_thai_font
from .contracts import dump_cache_state, empty_vision_result, load_cache_state, stamp_manifest
from .cover import (
    ALL_COVER_STYLES,
    append_basket_cta_ass,
    append_opening_cover_ass,
    append_progress_bar_ass,
    append_visual_callouts_ass,
    append_watermark_ass,
    choose_adaptive_cover_layout,
    choose_callout_top_percent,
    clean_cover_lines,
    render_cover_preview_jpg,
    resolve_cover_duration,
    sanitize_cover_custom,
)
from .google_tts_38 import VIP_VOICES, VOICE_TONE_PROFILES, synthesize_tts_38
from .media import (
    COLOR_LOOK_PRESETS,
    CUT_OVERSHOOT,
    SCRIPT_LENGTH_SCALE,
    composite_green,
    compute_autofit_pacing,
    discover_input_videos,
    extract_frames,
    media_duration,
    mux_video_and_audio,
    plan_abroll_segments,
    plan_autocute_maximum,
    plan_autocute_outputs,
    plan_beat_synced_cuts,
    plan_smart_beats,
    probe_video,
    render_cut,
)
from .photo_reel import (
    IMAGE_SUFFIXES,
    append_cta_end_card,
    discover_input_media,
    overlay_brand_logo,
    render_photo_reel,
)
from .platform_safe import (
    ASPECT_PRESETS,
    PLATFORM_PROFILES,
    compute_smart_reframe_center,
    get_platform_profile,
    resolve_aspect_dimensions,
    resolve_subtitle_position,
)
from .qa_verify import run_qa_audit, text_similarity
from .shot_scorer import score_video_timeline
from .spoken_hook import choose_spoken_hooks
from .subtitles import SUBTITLE_STYLES, anchors_from_audio, build_cues, burn_ass_to_mp4, warmup_whisper, write_ass, write_srt
from .text_anim import ANIM_SPEED_SCALES, TEXT_ANIM_PRESETS
from .thai_normalizer import normalize_for_tts
from .timeline import export_timeline_json, load_timeline_json, parse_export_matrix
from .translator import (
    LANGUAGE_PROFILES,
    get_language_profile,
    transcribe_source_speech,
    translate_and_adapt_script,
    translate_cues_bilingual,
)
from .vision_script import (
    CHARS_PER_SEC,
    HOOK_FRAMEWORKS,
    analyze_frames_and_write_script,
    parse_dialogue_turns,
    strip_dialogue_markers,
    tighten_script_to_fit,
)
from .voice_lab import BGM_MOODS, synthesize_mood_bgm

_log = get_logger("pipeline")

PRESET_FIELDS = (
    "voice", "voice_b", "dialogue", "tone", "tone_profile", "delivery_style", "target_lang", "bilingual_sub",
    "voice_speed", "voice_pitch", "voice_gain_db", "audio_master",
    "bgm_path", "bgm_mood", "bgm_volume", "bgm_ducking", "sfx", "sfx_volume",
    "cover_style", "cover_position", "cover_duration", "cover_duration_mode", "cover_custom",
    "cover_source", "callout_bg", "callout_count", "animate_overlays", "text_anim", "sub_anim", "anim_speed",
    "sub_style", "sub_position", "font_size", "wordsub", "font_name", "highlight_keywords",
    "cut_mode", "color_grade", "look", "motion", "punch_zoom", "transition", "transition_sec",
    "auto_trim_junk", "hook_best_shot", "auto_rescue",
    "hook_framework", "loop_ending", "progress_bar", "basket_cta", "reaction_icons",
    "platform", "aspect", "fit_mode", "fit_pace", "watermark",
    "compliance", "auto_safe_rewrite",
    "logo_path", "logo_pos", "logo_scale", "end_card", "end_card_sub", "end_card_sec",
)

VARIANT_COVER_ROTATION = ("quality_red_ticket", "yellow_flash", "pop_burst")
VARIANT_VOICE_ROTATION = ("Zephyr", "Puck", "Laomedeia")


@dataclass
class AutoCuteConfig:
    input_path: Path
    output_dir: Path
    outputs: int = 1
    outputs_max: bool = False
    variants: int = 1
    cut_mode: str = "auto"          # auto | beat | smart | autocute | abroll | keep
    target_sec: float = 0.0
    seg_min: float = 3.0
    seg_max: float = 5.0
    seed: int = 42
    color_grade: bool = True

    # v3 Platform Safe-Zone, Aspect & Motion/Transition
    platform: str = "clean"         # clean | tiktok | reels | shorts
    aspect: str = "source"          # source | 9:16 | 4:5 | 1:1 | 16:9
    fit_mode: str = "smart_crop"    # smart_crop | blur_pad | center
    motion: str = "none"            # none | kenburns
    transition: str = "cut"         # cut | fade | whip | zoom
    transition_sec: float = 0.22
    fit_pace: str = "auto"          # auto | off

    # v4 CV Shot Quality, Branding & End-Card
    auto_trim_junk: bool = False
    hook_best_shot: bool = False
    auto_rescue: bool = False
    logo_path: Path | None = None
    logo_pos: str = "top_right"
    logo_scale: float = 0.14
    end_card: str = ""
    end_card_sub: str = ""
    end_card_sec: float = 1.8

    # v4 Multi-Language & SKU
    target_lang: str = "th"
    bilingual_sub: str = ""
    sku: str = ""

    # v5 + v6 Viral Edition (Vocal Mastering, Compliance, Export Matrix, Timeline, Hook/Look/CTA)
    audio_master: str = "tiktok_punch"  # tiktok_punch | broadcast | podcast_warm | asmr_soft
    highlight_keywords: str = "auto"    # auto | off | "kw1,kw2"
    compliance: str = "none"            # none | tiktok_shop | shopee | fda_th | all
    auto_safe_rewrite: bool = False
    export_matrix: list[dict[str, str]] = field(default_factory=list)
    from_timeline: Path | None = None
    hook_framework: str = "auto"        # auto | pain_to_payoff | curiosity_gap | challenge | secret_hack | pov_story
    loop_ending: bool = False
    look: str = "standard"              # standard | appetizing_warm | viral_vivid | clean_beauty | tech_punch | film_moody
    punch_zoom: bool = False
    progress_bar: bool = False
    basket_cta: str = ""
    reaction_icons: bool = False

    # A/B-Roll & Green Screen
    b_roll_path: Path | None = None
    ab_a_sec: float = 3.0
    ab_b_sec: float = 2.8
    chroma_bg: Path | None = None
    chroma_key: str = "#00FF00"
    chroma_similarity: float = 0.29
    chroma_blend: float = 0.04
    chroma_despill: float = 0.32

    # Audio / TTS / Voice-File / Dialogue / DSP / BGM / Mood BGM / SFX
    audio_mode: str = "ai"          # ai | original
    voice_file: Path | None = None
    dialogue: bool = False
    voice_b: str = ""
    trim_silence: bool = True
    reduce_noise: bool = True
    voice: str = "Zephyr"
    voices: list[str] = field(default_factory=list)
    tone: str = "รีวิวสายกิน/ขายของ สดใส เป็นกันเอง น่าลอง"
    tone_profile: str = "tiktok"
    delivery_style: str = ""
    note: str = ""
    length_scale: float = SCRIPT_LENGTH_SCALE
    pronunciation_file: Path | None = None
    voice_speed: float = 1.0
    voice_pitch: float = 0.0
    voice_gain_db: float = 0.0
    bgm_path: Path | None = None
    bgm_mood: str = ""              # "" | upbeat | lofi | cooking | luxury
    bgm_volume: float = 0.16
    bgm_ducking: bool = True
    sfx: bool = False
    sfx_volume: float = 0.20

    mix_mode: str = "replace"
    original_volume: float = 0.15

    # Cover / Custom Cover / Callouts / Watermark
    enable_cover: bool = True
    cover_style: str = "quality_red_ticket"
    cover_position: str = "auto"
    cover_duration: float = 3.0
    cover_duration_mode: str = "intro_3s"
    cover_custom: list[dict[str, Any]] = field(default_factory=list)
    cover_source: str = "vision"
    cover_lines_override: list[str] = field(default_factory=list)

    enable_callouts: bool = True
    callout_count: int = 3
    callout_bg: str = "#C81D25"
    callouts_override: list[dict[str, Any]] = field(default_factory=list)
    animate_overlays: bool = True
    text_anim: str = "slide_alt"    # slide_alt | slide_lr | slide_rl | whip_pan | slide_up | drop_in | zoom_pop | pop | none
    sub_anim: str = ""              # "" (inherit text_anim) or explicit subtitle animation preset
    anim_speed: str = "normal"      # fast | normal | smooth
    watermark: str = ""

    # Subtitles
    enable_subtitles: bool = True
    sub_style: str = "karaoke"
    sub_position: int = 84
    sub_position_explicit: bool = False
    font_size: int = 0
    wordsub: bool = True
    font_name: str = ""

    # Overrides, Draft, Cache, Export & QA
    script_override: str = ""
    from_draft: Path | None = None
    keep_cache: bool = True
    run_verify: bool = True
    self_retry_tts: bool = True
    export_thumbnail: bool = True
    export_social: bool = True
    export_html: bool = True
    export_zip: bool = False
    whisper_model: str = ""
    whisper_device: str = ""
    api_keys_raw: str = ""


def _enum_error(field: str, value: Any, allowed: list[str] | tuple[str, ...] | set[str]) -> str:
    choices = ", ".join(sorted(str(x) for x in allowed))
    return f"{field}={value!r} not in [{choices}]"


def validate_config_enums(cfg: AutoCuteConfig, *, source: str = "config") -> None:
    """Fail fast when catalog enums / numeric ranges on ``cfg`` are invalid."""
    errors: list[str] = []

    def _need(field: str, value: Any, allowed: Any, *, allow_empty: bool = False) -> None:
        text = "" if value is None else str(value).strip()
        if allow_empty and not text:
            return
        if text not in allowed:
            errors.append(_enum_error(field, text or value, allowed))

    _need("voice", cfg.voice, VIP_VOICES)
    _need("voice_b", cfg.voice_b, VIP_VOICES, allow_empty=True)
    _need("tone_profile", cfg.tone_profile, VOICE_TONE_PROFILES)
    _need("audio_master", cfg.audio_master, AUDIO_MASTER_PRESETS)
    _need("cover_style", cfg.cover_style, ALL_COVER_STYLES)
    _need("sub_style", cfg.sub_style, SUBTITLE_STYLES)
    _need("text_anim", cfg.text_anim, TEXT_ANIM_PRESETS)
    _need("sub_anim", cfg.sub_anim, TEXT_ANIM_PRESETS, allow_empty=True)
    _need("anim_speed", cfg.anim_speed, ANIM_SPEED_SCALES)
    _need("look", cfg.look, COLOR_LOOK_PRESETS)
    _need("hook_framework", cfg.hook_framework, HOOK_FRAMEWORKS)
    _need("platform", cfg.platform, PLATFORM_PROFILES)
    _need("compliance", cfg.compliance, COMPLIANCE_PROFILES)
    _need("target_lang", cfg.target_lang, LANGUAGE_PROFILES)
    _need("bilingual_sub", cfg.bilingual_sub, LANGUAGE_PROFILES, allow_empty=True)
    _need("bgm_mood", cfg.bgm_mood, BGM_MOODS, allow_empty=True)

    _need("cut_mode", cfg.cut_mode, {"auto", "beat", "smart", "autocute", "abroll", "keep"})
    _need("motion", cfg.motion, {"none", "kenburns", "dynamic"})
    _need("transition", cfg.transition, {"cut", "fade", "whip", "zoom"})
    _need("fit_mode", cfg.fit_mode, {"smart_crop", "blur_pad", "center"})
    _need("fit_pace", cfg.fit_pace, {"auto", "off"})
    _need("cover_position", cfg.cover_position, {"auto", "top", "center", "bottom"})
    _need("cover_duration_mode", cfg.cover_duration_mode, {"intro_3s", "intro_5s", "full", "custom"})
    _need("cover_source", cfg.cover_source, {"vision", "spoken_hook", "manual"})
    _need("logo_pos", cfg.logo_pos, {"top_right", "top_left", "bottom_right", "bottom_left"})
    _need("audio_mode", cfg.audio_mode, {"ai", "original"})
    _need("mix_mode", cfg.mix_mode, {"replace", "mix"})

    aspect = str(cfg.aspect or "source").strip()
    if aspect != "source" and aspect not in ASPECT_PRESETS:
        errors.append(_enum_error("aspect", aspect, ["source", *ASPECT_PRESETS.keys()]))

    hl = str(cfg.highlight_keywords or "auto").strip().lower()
    if hl not in {"auto", "off"} and not str(cfg.highlight_keywords or "").strip():
        errors.append("highlight_keywords must be 'auto', 'off', or a non-empty keyword list")

    def _range(field: str, value: float, lo: float, hi: float) -> None:
        try:
            num = float(value)
        except (TypeError, ValueError):
            errors.append(f"{field}={value!r} is not a number")
            return
        if not (lo <= num <= hi):
            errors.append(f"{field}={num} out of range [{lo}..{hi}]")

    _range("voice_speed", cfg.voice_speed, 0.5, 2.0)
    _range("voice_pitch", cfg.voice_pitch, -12.0, 12.0)
    _range("voice_gain_db", cfg.voice_gain_db, -24.0, 24.0)
    _range("bgm_volume", cfg.bgm_volume, 0.0, 1.0)
    _range("sfx_volume", cfg.sfx_volume, 0.0, 1.0)
    _range("cover_duration", cfg.cover_duration, 0.5, 60.0)
    _range("end_card_sec", cfg.end_card_sec, 0.5, 15.0)
    _range("transition_sec", cfg.transition_sec, 0.05, 2.0)
    _range("sub_position", cfg.sub_position, 0, 100)
    _range("logo_scale", cfg.logo_scale, 0.01, 1.0)
    _range("callout_count", cfg.callout_count, 0, 12)

    if errors:
        raise ValueError(f"Invalid {source}: " + "; ".join(errors))


def apply_preset_file(cfg: AutoCuteConfig, preset_path: Path, explicit_cli_keys: set[str] | None = None) -> AutoCuteConfig:
    """Load Brand Preset JSON into cfg without clobbering explicitly supplied CLI flags."""
    path = Path(preset_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"preset {path.name} must be a JSON object")
    explicit = explicit_cli_keys or set()
    for key in PRESET_FIELDS:
        if key in data and key not in explicit and data[key] is not None:
            val = data[key]
            if key in ("bgm_path", "logo_path") and val:
                val = Path(val)
            setattr(cfg, key, val)
    validate_config_enums(cfg, source=f"preset {path.name}")
    return cfg


def save_preset_file(cfg: AutoCuteConfig, preset_path: Path, name: str = "") -> Path:
    payload: dict[str, Any] = {"name": name or preset_path.stem}
    raw = asdict(cfg)
    for key in PRESET_FIELDS:
        val = raw.get(key)
        payload[key] = str(val) if isinstance(val, Path) else val
    preset_path.parent.mkdir(parents=True, exist_ok=True)
    preset_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return preset_path


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _make_key_ring(raw: str) -> ApiKeyRing:
    if raw.strip():
        return ApiKeyRing([k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()])
    return ApiKeyRing()


def _resolve_cover_lines(
    cfg: AutoCuteConfig,
    display_script: str,
    vision_data: dict[str, Any],
    *,
    variant_cover: list[str] | None = None,
) -> list[str]:
    if not cfg.enable_cover:
        return []
    if cfg.cover_lines_override:
        return clean_cover_lines(cfg.cover_lines_override, 3)
    if variant_cover:
        return clean_cover_lines(variant_cover, 3)
    lines: list[str] = []
    if cfg.cover_source == "spoken_hook":
        hooks = choose_spoken_hooks(display_script, max_lines=3)
        if hooks.get("selected_hook"):
            lines = clean_cover_lines(hooks["selected_hook"]["lines"], 3)
    if not lines:
        lines = clean_cover_lines(vision_data.get("cover_lines"), 3)
    if not lines:
        hooks = choose_spoken_hooks(display_script, max_lines=3)
        if hooks.get("selected_hook"):
            lines = clean_cover_lines(hooks["selected_hook"]["lines"], 3)
    return lines


def _synthesize_single_or_dialogue(
    tts_script: str,
    *,
    voice_a: str,
    voice_b: str,
    dialogue: bool,
    tone_profile: str,
    delivery_style: str,
    target_lang: str,
    key_ring: ApiKeyRing,
    raw_wav: Path,
    cache_dir: Path,
) -> dict[str, Any]:
    """Synthesize standard single-voice or 2-speaker alternating dialogue via Google TTS 3.8.

    Dialogue turns are synthesized concurrently (same pool pattern as Voice Audition Lab)
    then concatenated in script order so A/B latency drops nearly in half on multi-turn scripts.
    """
    turns = parse_dialogue_turns(tts_script) if (dialogue or voice_b) else []
    if len(turns) >= 2:
        vb = voice_b.strip() or ("Puck" if voice_a != "Puck" else "Zephyr")
        cache_dir.mkdir(parents=True, exist_ok=True)

        def _synth_turn(idx: int, speaker: str, line_text: str) -> tuple[int, Path, dict[str, Any]]:
            v_id = voice_a if speaker == "A" else vb
            twav = cache_dir / f"turn_{idx:02d}_{speaker}.wav"
            _, rec = synthesize_tts_38(
                line_text,
                voice=v_id,
                tone_profile=tone_profile,
                delivery_style=delivery_style,
                target_lang=target_lang,
                key_ring=key_ring,
                output_wav=twav,
            )
            return idx, twav, {
                "speaker": speaker,
                "voice": v_id,
                "duration": rec["duration_seconds"],
                "api_key_slot": rec.get("api_key_slot"),
            }

        workers = max(1, min(4, len(turns)))
        completed: dict[int, tuple[Path, dict[str, Any]]] = {}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_synth_turn, idx, speaker, line_text)
                for idx, (speaker, line_text) in enumerate(turns)
            ]
            for fut in as_completed(futures):
                idx, twav, receipt = fut.result()
                completed[idx] = (twav, receipt)

        turn_wavs = [completed[i][0] for i in range(len(turns))]
        turn_receipts = [completed[i][1] for i in range(len(turns))]
        total_dur = concat_dialogue_wavs(turn_wavs, raw_wav, gap_sec=0.12)
        return {
            "provider": "gemini_38_dialogue",
            "model": "gemini-3.8-flash-tts",
            "voice": f"{voice_a} + {vb}",
            "voice_a": voice_a,
            "voice_b": vb,
            "target_lang": target_lang,
            "dialogue_turns": turn_receipts,
            "dialogue_parallel_workers": workers,
            "duration_seconds": total_dur,
            "http": 200,
        }

    clean_spoken = strip_dialogue_markers(tts_script)
    _, receipt = synthesize_tts_38(
        clean_spoken,
        voice=voice_a,
        tone_profile=tone_profile,
        delivery_style=delivery_style,
        target_lang=target_lang,
        key_ring=key_ring,
        output_wav=raw_wav,
    )
    receipt["target_lang"] = target_lang
    return receipt


def _resolve_bgm_path(cfg_bgm_path: Path | None, bgm_mood: str, target_dur: float, cache_dir: Path) -> Path | None:
    if cfg_bgm_path and Path(cfg_bgm_path).is_file():
        return Path(cfg_bgm_path)
    if bgm_mood and bgm_mood.strip():
        return synthesize_mood_bgm(bgm_mood.strip().lower(), target_dur + 1.5, cache_dir / f"mood_{bgm_mood.strip().lower()}.wav")
    return None


def _render_overlays_and_burn(
    *,
    muxed_mp4: Path,
    final_mp4: Path,
    ass_path: Path,
    srt_path: Path,
    width: int,
    height: int,
    final_duration: float,
    display_script: str,
    tts_script: str,
    anchors: list[tuple[float, float, str]],
    opening_frames: list[Path],
    product_boxes: list[dict[str, Any]],
    cover_lines: list[str],
    raw_callouts: list[dict[str, Any]],
    enable_subtitles: bool,
    sub_style: str,
    sub_position: int,
    font_size: int,
    wordsub: bool,
    bilingual_sub: str,
    highlight_keywords: str | list[str] | None = "auto",
    key_ring: ApiKeyRing | None,
    enable_cover: bool,
    cover_style: str,
    cover_position: str,
    cover_duration: float,
    cover_duration_mode: str,
    cover_custom: list[dict[str, Any]] | None,
    enable_callouts: bool,
    callout_bg: str,
    watermark: str,
    logo_path: Path | None,
    logo_pos: str,
    logo_scale: float,
    end_card: str,
    end_card_sub: str,
    end_card_sec: float,
    platform: str,
    animate_overlays: bool,
    text_anim: str = "slide_alt",
    sub_anim: str = "",
    anim_speed: str = "normal",
    progress_bar: bool = False,
    basket_cta: str = "",
    reaction_icons: bool = False,
    font_family: str,
    fonts_dir: Path,
    font_ttf: Path | None,
    thumbnail_path: Path | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], str | None, dict[str, Any]]:
    """Shared ASS + Bilingual + Keyword Highlight + Logo + CTA End-Card + Thumbnail + NVENC/x264 burn path."""
    cues: list[dict[str, Any]] = []
    if enable_subtitles and display_script.strip():
        eff_fs = font_size if font_size > 0 else max(44, int(round(min(width, height) * 0.095)))
        max_chars = max(8, int((width * 0.84) / (eff_fs * 0.56)))
        cues = build_cues(display_script, anchors, max_chars, wordsub=wordsub, tts_script=tts_script)
        if bilingual_sub and bilingual_sub.strip() and cues:
            cues = translate_cues_bilingual(cues, target_lang=bilingual_sub.strip().lower(), key_ring=key_ring)
        write_srt(cues, srt_path)

    sub_meta = write_ass(
        cues,
        ass_path,
        width=width,
        height=height,
        style_id=sub_style,
        position_percent=sub_position,
        font_size=font_size,
        font_family=font_family,
        font_ttf=font_ttf,
        platform=platform,
        animate=animate_overlays,
        text_anim=(sub_anim or text_anim),
        anim_speed=anim_speed,
        highlight_keywords=highlight_keywords,
        reaction_icons=reaction_icons,
    )

    placement_info = choose_adaptive_cover_layout(
        opening_frames,
        width,
        height,
        requested_position=cover_position,
        subtitle_position=sub_position,
        subtitles_enabled=enable_subtitles,
        product_boxes=product_boxes,
        platform=platform,
    )

    eff_cover_dur = resolve_cover_duration(final_duration, duration_mode=cover_duration_mode, custom_sec=cover_duration)
    cover_receipt: dict[str, Any] = {"status": "disabled"}
    if enable_cover and cover_lines:
        cover_receipt = append_opening_cover_ass(
            ass_path,
            width=width,
            height=height,
            duration=final_duration,
            lines=cover_lines,
            style=cover_style,
            font=font_family,
            position=placement_info["position"],
            duration_sec=cover_duration,
            duration_mode=cover_duration_mode,
            subtitle_position=sub_position,
            adaptive_layout=placement_info,
            cover_custom=cover_custom,
            animate=animate_overlays,
            text_anim=text_anim,
            anim_speed=anim_speed,
        )
        cover_receipt["placement"] = placement_info

    callouts_applied: list[dict[str, Any]] = []
    if enable_callouts and raw_callouts and cover_duration_mode != "full":
        bounded = []
        for c in raw_callouts:
            st = max(eff_cover_dur + 0.15, float(c.get("start", 0)))
            en = min(final_duration - 0.25, float(c.get("end", 0)))
            if en - st >= 0.85:
                bounded.append({"start": st, "end": en, "text": c.get("text", "")})
        callout_top = choose_callout_top_percent(
            placement_info.get("protected_boxes"),
            subtitle_position=sub_position,
            default_top_percent=float(get_platform_profile(platform)["callout_default_percent"]),
            platform=platform,
        )
        callouts_applied = append_visual_callouts_ass(
            ass_path,
            width=width,
            height=height,
            callouts=bounded,
            font=font_family,
            top_percent=callout_top,
            accent_bg=callout_bg,
            animate=animate_overlays,
            text_anim=text_anim,
            anim_speed=anim_speed,
        )

    if watermark.strip():
        append_watermark_ass(
            ass_path, width=width, height=height, duration=final_duration,
            text=watermark, font=font_family, platform=platform,
        )

    progress_meta: dict[str, Any] = {"applied": False}
    if progress_bar:
        progress_meta = append_progress_bar_ass(
            ass_path, width=width, height=height, duration=final_duration,
        )

    basket_meta: dict[str, Any] = {"applied": False}
    if basket_cta and basket_cta.strip():
        basket_meta = append_basket_cta_ass(
            ass_path, width=width, height=height, duration=final_duration,
            text=basket_cta, font=font_family, platform=platform,
        )

    thumb_out: str | None = None
    if thumbnail_path and opening_frames:
        frame_pick = opening_frames[min(1, len(opening_frames) - 1)]
        if enable_cover and cover_lines:
            render_cover_preview_jpg(
                frame_pick,
                thumbnail_path,
                width=width,
                height=height,
                lines=cover_lines,
                style=cover_style,
                font=font_family,
                fonts_dir=fonts_dir,
                position=placement_info["position"],
                adaptive_layout=placement_info,
                cover_custom=cover_custom,
                watermark=watermark,
                platform=platform,
            )
            thumb_out = str(thumbnail_path)
        else:
            shutil.copyfile(frame_pick, thumbnail_path)
            thumb_out = str(thumbnail_path)

    burn_encoder = burn_ass_to_mp4(muxed_mp4, ass_path, final_mp4, fonts_dir=fonts_dir)

    # Optional v4/v6 Brand PNG Logo, Progress Bar, Floating Basket CTA & End-Card metadata
    branding_meta: dict[str, Any] = {
        "logo_applied": False,
        "progress_bar": progress_meta,
        "basket_cta": basket_meta,
        "end_card": {"applied": False},
    }
    if logo_path and Path(logo_path).is_file():
        overlay_brand_logo(
            final_mp4, Path(logo_path), final_mp4,
            width=width, height=height, position=logo_pos, scale_ratio=logo_scale, platform=platform,
        )
        branding_meta["logo_applied"] = True
        branding_meta["logo_path"] = str(logo_path)
        branding_meta["logo_pos"] = logo_pos

    if end_card and end_card.strip():
        ec_meta = append_cta_end_card(
            final_mp4, final_mp4,
            cta_text=end_card, sub_text=end_card_sub, duration_sec=end_card_sec,
            accent_bg=callout_bg, font_family=font_family, fonts_dir=fonts_dir, platform=platform,
            text_anim=(text_anim if animate_overlays else "none"), anim_speed=anim_speed,
        )
        branding_meta["end_card"] = ec_meta

    return burn_encoder, sub_meta, cover_receipt, callouts_applied, cues, thumb_out, branding_meta


# ---------------------------------------------------------------------------
# Stage 1 Command: `draft` (Vision + Script + Social Pack + Preview JPEG, 0 TTS)
# ---------------------------------------------------------------------------

def run_draft(cfg: AutoCuteConfig) -> dict[str, Any]:
    """Run Vision analysis + adaptive cover layout + social pack + real-frame JPEG preview without spending TTS."""
    started = time.time()
    key_ring = _make_key_ring(cfg.api_keys_raw)
    videos, images = discover_input_media(cfg.input_path)
    is_photo_mode = (not videos and bool(images))

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    if is_photo_mode:
        primary = images[0]
        stem = cfg.input_path.stem if cfg.input_path.is_dir() else primary.stem
        width, height = resolve_aspect_dimensions(1080, 1920, cfg.aspect if cfg.aspect != "source" else "9:16")
        est_dur = cfg.target_sec if cfg.target_sec > 0 else min(22.0, max(9.0, len(images) * 3.2))
        info = {"duration": est_dur, "width": width, "height": height, "photo_count": len(images)}
        frames = images[:8]
        opening_frames = images[:3]
    else:
        primary = videos[0]
        stem = primary.stem
        info = probe_video(primary)
        width, height = resolve_aspect_dimensions(int(info["width"]), int(info["height"]), cfg.aspect)
        draft_dir = cfg.output_dir / ".cache" / stem / "draft_frames"
        frames = extract_frames(primary, draft_dir / "all", count=8)
        opening_frames = extract_frames(primary, draft_dir / "opening", count=4, opening_seconds=3.0)

    eff_sub_pos = resolve_subtitle_position(cfg.sub_position, cfg.platform, explicit=cfg.sub_position_explicit)
    print("[draft] Analyzing visuals with Gemini Vision (no TTS spent)...", file=sys.stderr, flush=True)
    vision_data = analyze_frames_and_write_script(
        frames,
        info["duration"],
        tone=cfg.tone,
        note=cfg.note,
        length_scale=cfg.length_scale,
        cover_line_count=3,
        callout_count=cfg.callout_count if cfg.enable_callouts else 0,
        variants=cfg.variants,
        dialogue=cfg.dialogue or bool(cfg.voice_b),
        key_ring=key_ring,
    )

    raw_script = cfg.script_override.strip() or vision_data["script"]
    display_script = strip_dialogue_markers(raw_script)
    norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
    tts_text = norm.tts_text if norm else raw_script
    cover_lines = _resolve_cover_lines(cfg, display_script, vision_data)
    product_boxes = vision_data.get("product_boxes") or []

    placement = choose_adaptive_cover_layout(
        opening_frames,
        width,
        height,
        requested_position=cfg.cover_position,
        subtitle_position=eff_sub_pos,
        subtitles_enabled=cfg.enable_subtitles,
        product_boxes=product_boxes,
        platform=cfg.platform,
    )

    font_family, fonts_dir, _ = detect_thai_font(cfg.font_name)
    preview_jpg = cfg.output_dir / f"{stem}_cover_preview.jpg"
    if cfg.enable_cover and cover_lines:
        render_cover_preview_jpg(
            opening_frames[min(1, len(opening_frames) - 1)],
            preview_jpg,
            width=width,
            height=height,
            lines=cover_lines,
            style=cfg.cover_style,
            font=font_family,
            fonts_dir=fonts_dir,
            position=placement["position"],
            adaptive_layout=placement,
            cover_custom=cfg.cover_custom or None,
            watermark=cfg.watermark,
            platform=cfg.platform,
        )

    social_files = (
        write_social_pack(cfg.output_dir, stem, vision_data.get("social_pack"), product_name=vision_data.get("product_name", ""))
        if cfg.export_social else None
    )

    draft = {
        "ok": True,
        "mode": "draft",
        "photo_mode": is_photo_mode,
        "source_video": str(primary),
        "source_info": info,
        "platform": cfg.platform,
        "aspect": cfg.aspect,
        "product_name": vision_data.get("product_name", ""),
        "raw_script": raw_script,
        "display_script": display_script,
        "tts_script": tts_text,
        "normalization_rules": norm.rules_applied if norm else [],
        "cover_style": cfg.cover_style,
        "cover_lines": cover_lines,
        "cover_placement": placement,
        "visual_callouts": cfg.callouts_override or vision_data.get("visual_callouts") or [],
        "product_boxes": product_boxes,
        "social_pack": vision_data.get("social_pack") or {},
        "social_files": social_files,
        "variants": vision_data.get("variants") or [],
        "cover_preview_jpg": str(preview_jpg) if preview_jpg.is_file() else None,
        "elapsed_seconds": round(time.time() - started, 2),
    }
    draft_path = cfg.output_dir / f"{stem}_draft.json"
    draft_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    draft["draft_path"] = str(draft_path)
    append_usage_log(cfg.output_dir, {
        "cmd": "draft",
        "stem": stem,
        "vision_calls": 1,
        "tts_chars": 0,
        "tts_calls": 0,
        "elapsed_seconds": draft["elapsed_seconds"],
        "api_key_slot": vision_data.get("api_key_slot"),
    })
    return draft


# ---------------------------------------------------------------------------
# Stage 2 Command: `render` (Full End-to-End v4 Pipeline)
# ---------------------------------------------------------------------------

def run_autocute(cfg: AutoCuteConfig) -> dict[str, Any]:
    """Execute full SJ88 AutoCute v4 pipeline (video or photo-to-reel) and return manifest."""
    started = time.time()
    key_ring = _make_key_ring(cfg.api_keys_raw)

    raw_videos, raw_images = discover_input_media(cfg.input_path)
    is_photo_mode = (not raw_videos and bool(raw_images))
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    eff_sub_pos = resolve_subtitle_position(cfg.sub_position, cfg.platform, explicit=cfg.sub_position_explicit)
    font_family, fonts_dir, font_ttf = detect_thai_font(cfg.font_name)
    whisper_lang = get_language_profile(cfg.target_lang)["whisper_code"]

    # --- Photo-to-Reel Mode (product photos only -> 9:16 commercial reel) ---
    if is_photo_mode:
        width, height = resolve_aspect_dimensions(1080, 1920, cfg.aspect if cfg.aspect != "source" else "9:16")
        base_stem = allocate_sku_stem(cfg.output_dir, cfg.sku) if cfg.sku.strip() else (
            cfg.input_path.stem if cfg.input_path.is_dir() else raw_images[0].stem
        )
        cache_dir = cfg.output_dir / ".cache" / base_stem
        cache_dir.mkdir(parents=True, exist_ok=True)
        est_dur = cfg.target_sec if cfg.target_sec > 0 else min(22.0, max(9.0, len(raw_images) * 3.2))

        print(f"[photo-reel] Analyzing {len(raw_images)} product photos with Gemini Vision...", file=sys.stderr, flush=True)
        vision_data = analyze_frames_and_write_script(
            raw_images[:8],
            est_dur,
            tone=cfg.tone,
            note=cfg.note,
            length_scale=cfg.length_scale,
            cover_line_count=3,
            callout_count=cfg.callout_count if cfg.enable_callouts else 0,
            dialogue=cfg.dialogue or bool(cfg.voice_b),
            key_ring=key_ring,
        ) if not cfg.script_override.strip() else empty_vision_result(script=cfg.script_override)

        raw_script = cfg.script_override.strip() or vision_data["script"]
        display_script = strip_dialogue_markers(raw_script)
        norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
        tts_script = norm.tts_text if norm else raw_script
        raw_wav = cache_dir / "voice_raw.wav"
        voice_wav = cfg.output_dir / f"{base_stem}_voice.wav"

        print(f"[photo-reel] Synthesizing Google TTS 3.8 ({cfg.voice}, lang={cfg.target_lang})...", file=sys.stderr, flush=True)
        tts_receipt = _synthesize_single_or_dialogue(
            tts_script,
            voice_a=cfg.voice, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
            tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
            key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
        )
        raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
        bgm_resolved = _resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, raw_dur, cache_dir)
        dsp_meta = process_voice_audio(
            raw_wav, voice_wav, speed=cfg.voice_speed, pitch=cfg.voice_pitch, gain_db=cfg.voice_gain_db,
            tail_pad_sec=0.35, bgm_path=bgm_resolved, bgm_volume=cfg.bgm_volume, bgm_ducking=cfg.bgm_ducking,
            master_preset=cfg.audio_master,
        )
        align_wav = raw_wav if (abs(cfg.voice_speed - 1.0) < 1e-4 and abs(cfg.voice_pitch) < 1e-4 and not bgm_resolved) else voice_wav
        anchors, anchor_mode, whisper_meta = anchors_from_audio(
            align_wav, display_script, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
        )
        asr_observed = whisper_meta.get("asr_text", "")
        cut_mp4 = cache_dir / "cut_base.mp4"
        print(f"[photo-reel] Rendering {len(raw_images)} photos -> {width}x{height} Ken Burns reel ({dsp_meta['duration_seconds']}s)...", file=sys.stderr, flush=True)
        cut_encoder, segs = render_photo_reel(
            raw_images, cut_mp4, width, height,
            total_duration=dsp_meta["duration_seconds"] + 0.35,
            transition=(cfg.transition if cfg.transition != "cut" else "fade"),
            transition_sec=max(0.25, cfg.transition_sec),
            color_grade=cfg.color_grade,
            fit_mode=cfg.fit_mode,
        )
        cover_lines = _resolve_cover_lines(cfg, display_script, vision_data)
        raw_callouts = cfg.callouts_override or vision_data.get("visual_callouts") or []
        sfx_meta: dict[str, Any] = {"sfx_used": False, "event_count": 0}
        if cfg.sfx:
            evs = [(0.08, "pop")] + [(s["start"], "whoosh") for s in segs[1:]] + [(float(c["start"]), "pop") for c in raw_callouts if float(c.get("start", 0)) >= 2.5]
            sfx_meta = mix_sfx_into_wav(voice_wav, evs, voice_wav, sfx_volume=cfg.sfx_volume)

        muxed_mp4 = cache_dir / "muxed.mp4"
        mux_info = mux_video_and_audio(cut_mp4, voice_wav, muxed_mp4, mode="replace")
        final_dur = float(mux_info["duration"] or dsp_meta["duration_seconds"])
        opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)

        script_path = cfg.output_dir / f"{base_stem}_script.txt"
        script_path.write_text(display_script + "\n", encoding="utf-8")
        social_pack = vision_data.get("social_pack") or {}
        social_files = write_social_pack(cfg.output_dir, base_stem, social_pack, product_name=vision_data.get("product_name", "")) if (cfg.export_social and social_pack) else None

        ass_path = cfg.output_dir / f"{base_stem}_subtitles.ass"
        srt_path = cfg.output_dir / f"{base_stem}_subtitles.srt"
        final_mp4 = cfg.output_dir / f"{base_stem}_edited.mp4"
        thumb_path = (cfg.output_dir / f"{base_stem}_thumbnail.jpg") if cfg.export_thumbnail else None
        burn_enc, sub_meta, cover_rec, callouts_app, _, thumb_out, brand_meta = _render_overlays_and_burn(
            muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
            width=width, height=height, final_duration=final_dur,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
            anchors=anchors, opening_frames=opening_frames, product_boxes=vision_data.get("product_boxes") or [],
            cover_lines=cover_lines, raw_callouts=raw_callouts,
            enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=eff_sub_pos,
            font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
            highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
            enable_cover=cfg.enable_cover, cover_style=cfg.cover_style, cover_position=cfg.cover_position,
            cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
            cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
            watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
            end_card=cfg.end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
            platform=cfg.platform, animate_overlays=cfg.animate_overlays,
            text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
            progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
            font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
        )
        qa_rep = run_qa_audit(
            final_mp4=final_mp4, clean_mp4=muxed_mp4, srt_path=srt_path if cfg.enable_subtitles else None,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script), asr_observed_text=asr_observed,
            cover_receipt=cover_rec, allowed_context=f"{cfg.note} {vision_data.get('product_name', '')}",
            qa_sheet_path=cfg.output_dir / f"{base_stem}_qa_sheet.jpg", platform=cfg.platform,
        ) if cfg.run_verify else {"skipped": True}

        dump_cache_state({
            "stem": base_stem, "width": width, "height": height, "final_duration": final_dur,
            "cut_base_mp4": str(cut_mp4), "muxed_mp4": str(muxed_mp4),
            "opening_frames": [str(p) for p in opening_frames],
            "display_script": display_script, "tts_script": strip_dialogue_markers(tts_script),
            "asr_observed": asr_observed, "anchors": anchors, "anchor_mode": anchor_mode,
            "product_boxes": vision_data.get("product_boxes") or [],
            "cover_lines": cover_lines, "cover_style": cfg.cover_style, "cover_position": cfg.cover_position,
            "cover_duration": cfg.cover_duration, "cover_duration_mode": cfg.cover_duration_mode,
            "cover_custom": sanitize_cover_custom(cfg.cover_custom),
            "visual_callouts": raw_callouts, "callout_bg": cfg.callout_bg,
            "sub_style": cfg.sub_style, "sub_position": eff_sub_pos, "font_size": cfg.font_size, "wordsub": cfg.wordsub,
            "bilingual_sub": cfg.bilingual_sub, "target_lang": cfg.target_lang,
            "voice": cfg.voice, "voice_speed": cfg.voice_speed, "voice_pitch": cfg.voice_pitch,
            "tone_profile": cfg.tone_profile, "delivery_style": cfg.delivery_style, "sfx": cfg.sfx, "bgm_mood": cfg.bgm_mood,
            "platform": cfg.platform, "animate_overlays": cfg.animate_overlays, "watermark": cfg.watermark,
            "logo_path": str(cfg.logo_path) if cfg.logo_path else "", "logo_pos": cfg.logo_pos,
            "end_card": cfg.end_card, "end_card_sub": cfg.end_card_sub, "end_card_sec": cfg.end_card_sec,
            "note": cfg.note, "product_name": vision_data.get("product_name", ""),
        }, cache_dir / "state.json")

        out_entry = {
            "index": 1, "photo_mode": True, "final_mp4": str(final_mp4), "final_sha256": _sha256_file(final_mp4),
            "final_probe": probe_video(final_mp4), "thumbnail_jpg": thumb_out, "voice_wav": str(voice_wav),
            "script_txt": str(script_path), "subtitles_srt": str(srt_path), "subtitles_ass": str(ass_path),
            "cache_dir": str(cache_dir) if cfg.keep_cache else None,
            "product_name": vision_data.get("product_name", ""), "display_script": display_script,
            "tts_script": strip_dialogue_markers(tts_script), "social_pack": social_pack, "social_files": social_files,
            "audio_mode": "ai", "cut_mode": "photo_reel", "cut_segments": segs, "cut_encoder": cut_encoder,
            "burn_encoder": burn_enc, "platform": cfg.platform, "aspect": cfg.aspect, "branding": brand_meta,
            "pacing": {"strategy": "photo_sync_exact", "effective_voice_speed": cfg.voice_speed, "video_tempo": 1.0},
            "sfx": sfx_meta, "tts": tts_receipt, "mux": mux_info, "cover": cover_rec,
            "visual_callouts": callouts_app, "subtitles": {"enabled": cfg.enable_subtitles, **sub_meta},
            "qa": qa_rep, "elapsed_seconds": round(time.time() - started, 2),
        }
        manifest: dict[str, Any] = {
            "ok": True, "photo_mode": True, "inputs": [{"name": p.name, "path": str(p)} for p in raw_images],
            "font": {"family": font_family, "dir": str(fonts_dir)}, "outputs": [out_entry],
            "total_elapsed_seconds": round(time.time() - started, 2),
        }
        mp = cfg.output_dir / "manifest.json"
        manifest["manifest_path"] = str(mp)
        if cfg.export_html:
            manifest["html_report"] = generate_html_qa_gallery(manifest, cfg.output_dir / "report.html")
        manifest = stamp_manifest(manifest)
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if cfg.export_zip:
            manifest["zip_export"] = export_deliverable_zip(manifest, cfg.output_dir / f"{base_stem}_deliverables.zip")
            manifest = stamp_manifest(manifest)
            mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        append_usage_log(cfg.output_dir, {
            "cmd": "render_photo_reel",
            "stem": base_stem,
            "elapsed_seconds": manifest["total_elapsed_seconds"],
            "qa_passed": qa_rep.get("passed"),
            "vision_calls": 0 if cfg.script_override.strip() else 1,
            "tts_chars": len(strip_dialogue_markers(tts_script)),
            "tts_calls": 1,
            "api_key_slot": tts_receipt.get("api_key_slot"),
            "whisper_sec": float((whisper_meta or {}).get("elapsed_seconds") or 0.0),
        })
        return manifest

    # --- Standard Video Pipeline ---
    raw_inputs = raw_videos
    first_info = probe_video(raw_inputs[0])
    width, height = resolve_aspect_dimensions(int(first_info["width"]), int(first_info["height"]), cfg.aspect)

    input_videos = list(raw_inputs)
    chroma_info: dict[str, Any] = {"enabled": False}
    if cfg.chroma_bg and Path(cfg.chroma_bg).is_file():
        print("[pre] Compositing green-screen inputs over background...", file=sys.stderr, flush=True)
        chroma_dir = cfg.output_dir / ".cache" / "_chroma"
        composited: list[Path] = []
        enc_g = "libx264"
        for idx, vp in enumerate(raw_inputs):
            out_g = chroma_dir / f"green_{idx:02d}_{vp.stem}.mp4"
            enc_g = composite_green(
                vp, Path(cfg.chroma_bg), out_g, width, height,
                key_color=cfg.chroma_key, similarity=cfg.chroma_similarity,
                blend=cfg.chroma_blend, despill=cfg.chroma_despill,
            )
            composited.append(out_g)
        input_videos = composited
        chroma_info = {"enabled": True, "background": str(cfg.chroma_bg), "key_color": cfg.chroma_key, "encoder": enc_g}

    sources: list[dict[str, Any]] = []
    paths_by_idx: dict[int, Path] = {}
    for idx, vpath in enumerate(input_videos):
        info = probe_video(vpath)
        sources.append({
            "index": idx, "name": vpath.name, "path": str(vpath),
            "seconds": info["duration"], "width": info["width"], "height": info["height"],
            "fps": info["fps"], "has_audio": info["has_audio"],
        })
        paths_by_idx[idx] = vpath

    b_sources: list[dict[str, Any]] = []
    if cfg.b_roll_path:
        b_videos = discover_input_videos(cfg.b_roll_path)
        for offset, bp in enumerate(b_videos):
            idx = len(sources) + offset
            binfo = probe_video(bp)
            b_sources.append({
                "index": idx, "name": bp.name, "path": str(bp),
                "seconds": binfo["duration"], "width": binfo["width"], "height": binfo["height"],
            })
            paths_by_idx[idx] = bp

    # Optional v4 CV Shot Quality Scorer
    shot_quality: dict[str, Any] = {"available": False}
    if cfg.auto_trim_junk or cfg.hook_best_shot or cfg.auto_rescue:
        print("[cv] Scoring video timeline (sharpness, exposure, scene cuts, best hook)...", file=sys.stderr, flush=True)
        shot_quality = score_video_timeline(input_videos[0])
    rescue_vf = shot_quality.get("rescue_filter", "") if (cfg.auto_rescue and shot_quality.get("needs_exposure_rescue")) else ""

    cut_mode = cfg.cut_mode.strip().lower()
    if cut_mode == "auto":
        if b_sources:
            cut_mode = "abroll"
        elif cfg.outputs_max or len(sources) > 1 or cfg.outputs > 1:
            cut_mode = "autocute"
        elif cfg.audio_mode == "ai" or cfg.voice_file:
            cut_mode = "beat"
        else:
            cut_mode = "smart"

    draft_data: dict[str, Any] = {}
    if cfg.from_draft and Path(cfg.from_draft).is_file():
        draft_data = json.loads(Path(cfg.from_draft).read_text(encoding="utf-8"))

    timeline_data: dict[str, Any] = {}
    if cfg.from_timeline and Path(cfg.from_timeline).is_file():
        timeline_data = load_timeline_json(Path(cfg.from_timeline))

    voice_cycle = [v for v in cfg.voices if v.strip()] or [cfg.voice]

    pre_plans: list[dict[str, Any]] | None = None
    cut_stats: dict[str, Any] = {"mode": cut_mode, "source_seconds": sources[0]["seconds"]}
    if cut_mode == "autocute":
        target_sec = cfg.target_sec if cfg.target_sec > 0 else min(24.0, sum(s["seconds"] for s in sources))
        if cfg.outputs_max:
            pre_plans, cut_stats = plan_autocute_maximum(
                [float(s["seconds"]) for s in sources], target_sec, cfg.seg_min, cfg.seg_max, cfg.seed
            )
            if not pre_plans:
                sug = cut_stats.get("suggested_target_seconds")
                raise ValueError(
                    f"ฟุตเทจยาวรวม {cut_stats['input_seconds']}s ไม่พอสร้างคลิปเต็มความยาว {target_sec}s"
                    + (f" — ลองปรับ --target-sec {sug}" if sug else "")
                )
        else:
            pre_plans, cut_stats = plan_autocute_outputs(
                sources, cfg.outputs, target_sec * CUT_OVERSHOOT, cfg.seg_min, cfg.seg_max, cfg.seed
            )
    elif cut_mode == "abroll":
        if not b_sources:
            raise ValueError("โหมด --cut-mode abroll ต้องระบุคลิป B-Roll ผ่าน --b-roll")
        pre_plans = [
            plan_abroll_segments(sources[0]["seconds"], b_sources, a_sec=cfg.ab_a_sec, b_sec=cfg.ab_b_sec, seed=cfg.seed + k)
            for k in range(max(1, cfg.outputs))
        ]
        cut_stats = {"mode": "abroll", "a_seconds": sources[0]["seconds"], "b_clips": len(b_sources)}

    shared_vision: dict[str, Any] | None = None
    variant_specs: list[dict[str, Any] | None] = [None]
    if cfg.variants > 1 and pre_plans is None and cfg.audio_mode == "ai" and not cfg.voice_file:
        if draft_data and draft_data.get("variants"):
            shared_vision = draft_data
        else:
            v_frames = extract_frames(input_videos[0], cfg.output_dir / ".cache" / raw_inputs[0].stem / "variant_frames", count=8)
            print(f"[variants] Generating {cfg.variants} Hook A/B/C variants in 1 Gemini Vision call...", file=sys.stderr, flush=True)
            shared_vision = analyze_frames_and_write_script(
                v_frames, sources[0]["seconds"], tone=cfg.tone, note=cfg.note, length_scale=cfg.length_scale,
                cover_line_count=3, callout_count=cfg.callout_count if cfg.enable_callouts else 0,
                variants=cfg.variants, dialogue=cfg.dialogue or bool(cfg.voice_b), key_ring=key_ring,
            )
        variant_specs = list((shared_vision.get("variants") or [])[:cfg.variants]) or [None]
        n_outputs = len(variant_specs)
    else:
        n_outputs = len(pre_plans) if pre_plans is not None else max(1, cfg.outputs)
        variant_specs = [None] * n_outputs

    outputs_summary: list[dict[str, Any]] = []

    for out_idx in range(1, n_outputs + 1):
        clip_started = time.time()
        v_spec = variant_specs[out_idx - 1]
        if cfg.sku.strip():
            stem = allocate_sku_stem(cfg.output_dir, cfg.sku)
        elif v_spec is not None:
            stem = f"{raw_inputs[0].stem}_var{v_spec['label']}"
        elif n_outputs == 1:
            stem = raw_inputs[0].stem
        else:
            stem = f"{raw_inputs[0].stem}_cut{out_idx:02d}"

        cache_dir = cfg.output_dir / ".cache" / stem
        cache_dir.mkdir(parents=True, exist_ok=True)

        if v_spec is not None and not cfg.voices:
            voice_id = cfg.voice if out_idx == 1 else VARIANT_VOICE_ROTATION[(out_idx - 1) % len(VARIANT_VOICE_ROTATION)]
            eff_cover_style = cfg.cover_style if out_idx == 1 else VARIANT_COVER_ROTATION[(out_idx - 1) % len(VARIANT_COVER_ROTATION)]
        else:
            voice_id = voice_cycle[(out_idx - 1) % len(voice_cycle)]
            eff_cover_style = cfg.cover_style

        pacing_meta: dict[str, Any] = {"strategy": "natural", "effective_voice_speed": cfg.voice_speed, "video_tempo": 1.0}
        sfx_meta: dict[str, Any] = {"sfx_used": False, "event_count": 0}
        sfx_events_applied: list[tuple[float, str]] = []
        compliance_meta: dict[str, Any] = {"profile": cfg.compliance, "passed": True, "blocker_count": 0, "warning_count": 0, "violations": []}
        reframe_meta: dict[str, Any] = {"fit_mode": cfg.fit_mode, "cx": 0.5, "cy": 0.5, "strategy": "center"}
        social_pack: dict[str, Any] = {}
        vision_data: dict[str, Any] = {}
        product_boxes: list[dict[str, Any]] = []
        cut_base_saved: Path | None = None
        eff_end_card = cfg.end_card

        # Branch A: Original Audio Mode
        if cfg.audio_mode == "original":
            print(f"[{out_idx}/{n_outputs}] Original-audio mode: silence trim + denoise + ASR...", file=sys.stderr, flush=True)
            prep_mp4 = cache_dir / "orig_prepared.mp4"
            orig_wav = cache_dir / "orig_16k.wav"
            prep_meta = prepare_original_media(
                input_videos[0], prep_mp4, orig_wav,
                trim_silence=cfg.trim_silence, reduce_noise=cfg.reduce_noise,
            )
            if cut_mode == "abroll" and b_sources:
                plan = plan_abroll_segments(prep_meta["processed_duration"], b_sources, a_sec=cfg.ab_a_sec, b_sec=cfg.ab_b_sec, seed=cfg.seed)
                ab_paths = {**paths_by_idx, 0: prep_mp4}
                cut_mp4 = cache_dir / "cut_base.mp4"
                cut_encoder = render_cut(
                    ab_paths, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                    fit_mode=cfg.fit_mode, motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
                )
                cut_base_saved = cut_mp4
                muxed_mp4 = cache_dir / "muxed.mp4"
                mux_info = mux_video_and_audio(cut_mp4, orig_wav, muxed_mp4, mode="replace")
            else:
                plan = {"segments": [], "seconds": prep_meta["processed_duration"]}
                cut_encoder = "copy"
                cut_base_saved = prep_mp4
                muxed_mp4 = prep_mp4
                mux_info = {
                    "mode": "original", "fit": "exact", "duration": prep_meta["processed_duration"],
                    "source_seconds": prep_meta["source_duration"], "voice_seconds": prep_meta["processed_duration"],
                }

            anchors, anchor_mode, whisper_meta = anchors_from_audio(
                orig_wav, "", whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
            )
            display_script = cfg.script_override.strip() or whisper_meta.get("asr_text", "")
            tts_script = display_script
            tts_receipt: dict[str, Any] = {"provider": "original_audio", "tts_used": False, "audio_cleanup": prep_meta}
            voice_wav = cfg.output_dir / f"{stem}_voice.wav"
            shutil.copyfile(orig_wav, voice_wav)
            opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)
            raw_callouts = list(cfg.callouts_override)
            cover_lines = _resolve_cover_lines(cfg, display_script, vision_data)
            final_duration = float(mux_info["duration"])
            asr_observed = whisper_meta.get("asr_text", "")

        # Branch B: AutoClip Voice-File Mode (`--voice-file`)
        elif cfg.voice_file and Path(cfg.voice_file).is_file():
            print(f"[{out_idx}/{n_outputs}] AutoClip voice-file mode: mastering audio + Whisper alignment...", file=sys.stderr, flush=True)
            voice_wav = cfg.output_dir / f"{stem}_voice.wav"
            vf_dur = media_duration(Path(cfg.voice_file))
            bgm_resolved = _resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, vf_dur, cache_dir)
            dsp_meta = process_voice_audio(
                Path(cfg.voice_file), voice_wav,
                speed=cfg.voice_speed, pitch=cfg.voice_pitch, gain_db=cfg.voice_gain_db,
                tail_pad_sec=0.30, bgm_path=bgm_resolved, bgm_volume=cfg.bgm_volume, bgm_ducking=cfg.bgm_ducking,
                master_preset=cfg.audio_master,
            )
            anchors, anchor_mode, whisper_meta = anchors_from_audio(
                voice_wav, cfg.script_override, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
            )
            asr_observed = whisper_meta.get("asr_text", "")
            display_script = cfg.script_override.strip() or asr_observed
            tts_script = display_script
            tts_receipt = {"provider": "voice_file", "tts_used": False, "source_audio": str(cfg.voice_file), "dsp": dsp_meta}

            frames = extract_frames(input_videos[0], cache_dir / "frames", count=6)
            rcx, rcy, rstrat = compute_smart_reframe_center(frames, [])
            reframe_meta = {"fit_mode": cfg.fit_mode, "cx": rcx, "cy": rcy, "strategy": rstrat}
            plan = plan_beat_synced_cuts(
                sources[0]["seconds"], dsp_meta["duration_seconds"], anchors,
                usable_start=shot_quality.get("usable_start", 0.0) if cfg.auto_trim_junk else 0.0,
                usable_end=shot_quality.get("usable_end") if cfg.auto_trim_junk else None,
                best_hook_window=shot_quality.get("best_hook") if cfg.hook_best_shot else None,
            )
            cut_mp4 = cache_dir / "cut_base.mp4"
            cut_encoder = render_cut(
                paths_by_idx, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                fit_mode=cfg.fit_mode, reframe_cx=rcx, reframe_cy=rcy,
                motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
            )
            cut_base_saved = cut_mp4
            muxed_mp4 = cache_dir / "muxed.mp4"
            mux_info = mux_video_and_audio(cut_mp4, voice_wav, muxed_mp4, mode=cfg.mix_mode, original_volume=cfg.original_volume)
            final_duration = float(mux_info["duration"] or dsp_meta["duration_seconds"])
            opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)
            raw_callouts = list(cfg.callouts_override)
            hooks = choose_spoken_hooks(display_script, max_lines=3)
            cover_lines = clean_cover_lines(
                cfg.cover_lines_override or ((hooks.get("selected_hook") or {}).get("lines") or []), 3
            ) if cfg.enable_cover else []

        # Branch C: AI Dubbing Mode
        else:
            audio_first = (cut_mode == "beat")
            if not audio_first:
                plan = pre_plans[out_idx - 1] if pre_plans is not None else (
                    plan_smart_beats(sources[0]["seconds"]) if cut_mode == "smart" else {"segments": [], "seconds": sources[0]["seconds"]}
                )
                if cut_mode in {"smart", "autocute", "abroll"} and plan.get("segments"):
                    print(f"[{out_idx}/{n_outputs}] Cutting video ({cut_mode})...", file=sys.stderr, flush=True)
                    pre_frames = extract_frames(input_videos[0], cache_dir / "reframe_frames", count=4)
                    rcx, rcy, rstrat = compute_smart_reframe_center(pre_frames, [])
                    reframe_meta = {"fit_mode": cfg.fit_mode, "cx": rcx, "cy": rcy, "strategy": rstrat}
                    cut_mp4 = cache_dir / "cut_base.mp4"
                    cut_encoder = render_cut(
                        paths_by_idx, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                        fit_mode=cfg.fit_mode, reframe_cx=rcx, reframe_cy=rcy,
                        motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec, extra_vf=rescue_vf,
                    )
                    cut_base_saved = cut_mp4
                    analysis_video = cut_mp4
                else:
                    cut_encoder = "copy"
                    cut_base_saved = input_videos[0]
                    analysis_video = input_videos[0]
            else:
                plan = {}
                cut_encoder = "pending"
                analysis_video = input_videos[0]

            analysis_info = probe_video(analysis_video)
            print(f"[{out_idx}/{n_outputs}] Extracting frames for Vision & ROI analysis...", file=sys.stderr, flush=True)
            frames = extract_frames(analysis_video, cache_dir / "frames", count=8)

            if shared_vision is not None:
                vision_data = shared_vision
            elif draft_data:
                vision_data = {
                    "product_name": draft_data.get("product_name", ""),
                    "script": draft_data.get("raw_script") or draft_data.get("display_script", ""),
                    "cover_lines": draft_data.get("cover_lines") or [],
                    "visual_callouts": draft_data.get("visual_callouts") or [],
                    "product_boxes": draft_data.get("product_boxes") or [],
                    "social_pack": draft_data.get("social_pack") or {},
                }
            else:
                need_vision = (
                    not cfg.script_override.strip()
                    or (cfg.enable_cover and cfg.cover_source == "vision" and not cfg.cover_lines_override)
                    or (cfg.enable_callouts and not cfg.callouts_override)
                    or audio_first
                )
                if need_vision:
                    print(f"[{out_idx}/{n_outputs}] Analyzing visuals & writing script...", file=sys.stderr, flush=True)
                    vision_data = analyze_frames_and_write_script(
                        frames, analysis_info["duration"], tone=cfg.tone, note=cfg.note, length_scale=cfg.length_scale,
                        cover_line_count=3, callout_count=cfg.callout_count if cfg.enable_callouts else 0,
                        dialogue=cfg.dialogue or bool(cfg.voice_b),
                        hook_framework=cfg.hook_framework, loop_ending=cfg.loop_ending, key_ring=key_ring,
                    )

            if timeline_data:
                tl_script = (timeline_data.get("script") or {}).get("display") or ""
                tl_cover = (timeline_data.get("cover") or {}).get("lines") or []
                tl_callouts = timeline_data.get("visual_callouts") or []
                tl_end = ((timeline_data.get("branding") or {}).get("end_card") or {}).get("cta_text") or ""
                vision_data = {
                    "product_name": vision_data.get("product_name", ""),
                    "script": tl_script or vision_data.get("script", ""),
                    "cover_lines": tl_cover or vision_data.get("cover_lines") or [],
                    "visual_callouts": tl_callouts or vision_data.get("visual_callouts") or [],
                    "product_boxes": vision_data.get("product_boxes") or [],
                    "social_pack": vision_data.get("social_pack") or {},
                }
                if tl_end and not eff_end_card:
                    eff_end_card = tl_end

            raw_script = cfg.script_override.strip() or (v_spec["script"] if v_spec else vision_data.get("script", ""))
            raw_callouts = cfg.callouts_override or (v_spec["visual_callouts"] if v_spec else (vision_data.get("visual_callouts") or []))
            cover_lines = _resolve_cover_lines(cfg, strip_dialogue_markers(raw_script), vision_data, variant_cover=(v_spec["cover_lines"] if v_spec else None))

            # v5 Pre-TTS E-Commerce Compliance Guard (TikTok Shop / Shopee / Thai FDA)
            if cfg.compliance and cfg.compliance != "none":
                if cfg.auto_safe_rewrite:
                    print(f"[{out_idx}/{n_outputs}] Running compliance guard & auto-safe rewrite ({cfg.compliance})...", file=sys.stderr, flush=True)
                    cw = auto_rewrite_compliant(
                        script=raw_script, cover_lines=cover_lines, callouts=raw_callouts,
                        end_card=eff_end_card, profile=cfg.compliance, key_ring=key_ring,
                    )
                    raw_script = cw["script"]
                    cover_lines = cw["cover_lines"]
                    raw_callouts = cw["callouts"]
                    eff_end_card = cw["end_card"]
                    compliance_meta = {**cw["audit"], "rewritten": cw["rewritten"]}
                else:
                    compliance_meta = audit_compliance(
                        {"script": raw_script, "cover_lines": cover_lines, "callouts": raw_callouts, "end_card": eff_end_card},
                        profile=cfg.compliance,
                    )

            display_script = strip_dialogue_markers(raw_script)
            norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file) if cfg.target_lang == "th" else None
            tts_script = norm.tts_text if norm else raw_script
            norm_rules = norm.rules_applied if norm else []
            product_boxes = vision_data.get("product_boxes") or []
            social_pack = vision_data.get("social_pack") or {}

            rcx, rcy, rstrat = compute_smart_reframe_center(frames, product_boxes)
            reframe_meta = {"fit_mode": cfg.fit_mode, "cx": rcx, "cy": rcy, "strategy": rstrat}

            raw_wav = cache_dir / "voice_raw.wav"
            voice_wav = cfg.output_dir / f"{stem}_voice.wav"
            tts_attempts = 2 if cfg.self_retry_tts else 1
            anchors: list[tuple[float, float, str]] = []
            anchor_mode = "none"
            whisper_meta: dict[str, Any] = {}
            asr_observed = ""
            tts_receipt: dict[str, Any] = {}
            dsp_meta: dict[str, Any] = {}

            for attempt_no in range(1, tts_attempts + 1):
                label = f" (retry {attempt_no})" if attempt_no > 1 else ""
                print(f"[{out_idx}/{n_outputs}] Synthesizing Google TTS 3.8 ({voice_id}, lang={cfg.target_lang}){label}...", file=sys.stderr, flush=True)
                tts_receipt = _synthesize_single_or_dialogue(
                    tts_script,
                    voice_a=voice_id, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
                    tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
                    key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
                )

                raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
                pacing_meta = compute_autofit_pacing(
                    analysis_info["duration"], raw_dur, cfg.voice_speed, enabled=(cfg.fit_pace == "auto" and audio_first),
                )
                if pacing_meta.get("needs_script_tighten") and attempt_no == 1 and not cfg.script_override.strip() and not (cfg.dialogue or cfg.voice_b) and cfg.target_lang == "th":
                    target_chars = max(55, int(analysis_info["duration"] * CHARS_PER_SEC * 0.86))
                    print(f"[{out_idx}/{n_outputs}] Voice ({raw_dur:.1f}s) overflows video ({analysis_info['duration']:.1f}s) — tightening script...", file=sys.stderr, flush=True)
                    raw_script = tighten_script_to_fit(raw_script, target_chars, key_ring=key_ring)
                    display_script = strip_dialogue_markers(raw_script)
                    norm = normalize_for_tts(raw_script, pronunciation_file=cfg.pronunciation_file)
                    tts_script = norm.tts_text
                    norm_rules = norm.rules_applied
                    tts_receipt = _synthesize_single_or_dialogue(
                        tts_script,
                        voice_a=voice_id, voice_b=cfg.voice_b, dialogue=cfg.dialogue,
                        tone_profile=cfg.tone_profile, delivery_style=cfg.delivery_style, target_lang=cfg.target_lang,
                        key_ring=key_ring, raw_wav=raw_wav, cache_dir=cache_dir,
                    )
                    raw_dur = float(tts_receipt.get("duration_seconds") or media_duration(raw_wav))
                    pacing_meta = compute_autofit_pacing(
                        analysis_info["duration"], raw_dur, cfg.voice_speed, enabled=(cfg.fit_pace == "auto" and audio_first)
                    )

                eff_voice_speed = float(pacing_meta["effective_voice_speed"])
                bgm_resolved = _resolve_bgm_path(cfg.bgm_path, cfg.bgm_mood, raw_dur / max(0.5, eff_voice_speed), cache_dir)
                dsp_meta = process_voice_audio(
                    raw_wav, voice_wav,
                    speed=eff_voice_speed, pitch=cfg.voice_pitch, gain_db=cfg.voice_gain_db,
                    tail_pad_sec=0.35, bgm_path=bgm_resolved, bgm_volume=cfg.bgm_volume, bgm_ducking=cfg.bgm_ducking,
                    master_preset=cfg.audio_master,
                )
                align_wav = raw_wav if (abs(eff_voice_speed - 1.0) < 1e-4 and abs(cfg.voice_pitch) < 1e-4 and not bgm_resolved) else voice_wav
                print(f"[{out_idx}/{n_outputs}] Aligning words with Whisper ({whisper_lang})...", file=sys.stderr, flush=True)
                anchors, anchor_mode, whisper_meta = anchors_from_audio(
                    align_wav, display_script, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device, language=whisper_lang,
                )
                asr_observed = whisper_meta.get("asr_text", "")
                spoken_ref = strip_dialogue_markers(tts_script)
                sim = text_similarity(spoken_ref, asr_observed) if asr_observed else 1.0
                tts_receipt["pronunciation_similarity"] = sim
                tts_receipt["attempt"] = attempt_no
                if sim >= 0.62 or attempt_no == tts_attempts:
                    break
                print(f"[{out_idx}/{n_outputs}] Low TTS/ASR match ({sim:.2f}), retrying Google TTS 3.8...", file=sys.stderr, flush=True)

            tts_receipt["dsp"] = dsp_meta
            tts_receipt["normalization_rules"] = norm_rules

            video_tempo = float(pacing_meta.get("video_tempo") or 1.0)
            if audio_first:
                print(f"[{out_idx}/{n_outputs}] Cutting video beat-synced (motion={cfg.motion}, tr={cfg.transition}, tempo={video_tempo:.2f}x)...", file=sys.stderr, flush=True)
                if timeline_data and timeline_data.get("video_track"):
                    plan = {"segments": list(timeline_data["video_track"]), "seconds": sum(float(s.get("len", 0)) for s in timeline_data["video_track"])}
                else:
                    scaled_anchors = [(s * video_tempo, e * video_tempo, txt) for s, e, txt in anchors] if abs(video_tempo - 1.0) > 1e-3 else anchors
                    plan = plan_beat_synced_cuts(
                        sources[0]["seconds"],
                        dsp_meta["duration_seconds"] * video_tempo,
                        scaled_anchors,
                        product_boxes=product_boxes,
                        min_shot=(1.8 if (cfg.motion == "dynamic" or cfg.punch_zoom) else 2.3),
                        max_shot=(3.0 if (cfg.motion == "dynamic" or cfg.punch_zoom) else 4.2),
                        usable_start=shot_quality.get("usable_start", 0.0) if cfg.auto_trim_junk else 0.0,
                        usable_end=shot_quality.get("usable_end") if cfg.auto_trim_junk else None,
                        best_hook_window=shot_quality.get("best_hook") if cfg.hook_best_shot else None,
                    )
                cut_mp4 = cache_dir / "cut_base.mp4"
                cut_encoder = render_cut(
                    paths_by_idx, plan, cut_mp4, width, height, fps=30, color_grade=cfg.color_grade,
                    look=cfg.look, fit_mode=cfg.fit_mode, reframe_cx=rcx, reframe_cy=rcy,
                    motion=cfg.motion, punch_zoom=cfg.punch_zoom, transition=cfg.transition, transition_sec=cfg.transition_sec,
                    video_tempo=video_tempo, extra_vf=rescue_vf,
                )
                cut_base_saved = cut_mp4
                base_video = cut_mp4
            else:
                base_video = analysis_video

            if cfg.sfx:
                sfx_events: list[tuple[float, str]] = []
                if timeline_data and timeline_data.get("sfx_track"):
                    sfx_events = [(float(e["time"]), str(e["kind"])) for e in timeline_data["sfx_track"]]
                else:
                    eff_cov_d = resolve_cover_duration(dsp_meta["duration_seconds"], cfg.cover_duration_mode, cfg.cover_duration)
                    if cfg.enable_cover and cover_lines:
                        sfx_events.append((0.04, "impact_sub"))
                        if cfg.cover_duration_mode != "full" and eff_cov_d >= 1.2:
                            sfx_events.append((max(0.5, eff_cov_d - 0.44), "whoosh_out"))
                    for seg_i, seg in enumerate(plan.get("segments") or []):
                        if seg_i >= 1:
                            t_seg = float(seg["start"]) / max(0.5, video_tempo)
                            sfx_events.append((t_seg, "impact_sub" if seg_i == 1 else "whoosh"))
                    for c in raw_callouts:
                        st = float(c.get("start", 0))
                        if st >= 2.5:
                            sfx_events.append((st, "pop"))
                    # Riser + sparkle ding right when the floating yellow basket CTA appears!
                    if cfg.basket_cta.strip() and dsp_meta["duration_seconds"] >= 4.0:
                        t_bask = max(1.6, dsp_meta["duration_seconds"] - 3.2)
                        sfx_events.append((max(0.8, t_bask - 0.46), "riser"))
                        sfx_events.append((t_bask, "ding_cta"))
                sfx_events_applied = list(sfx_events)
                sfx_meta = mix_sfx_into_wav(voice_wav, sfx_events, voice_wav, sfx_volume=cfg.sfx_volume)

            print(f"[{out_idx}/{n_outputs}] Muxing edited video + mastered voice ({dsp_meta['duration_seconds']}s)...", file=sys.stderr, flush=True)
            muxed_mp4 = cache_dir / "muxed.mp4"
            mux_info = mux_video_and_audio(
                base_video, voice_wav, muxed_mp4, mode=cfg.mix_mode, original_volume=cfg.original_volume
            )
            final_duration = float(mux_info["duration"] or dsp_meta["duration_seconds"])
            opening_frames = extract_frames(muxed_mp4, cache_dir / "opening_frames", count=4, opening_seconds=3.0)

        script_path = cfg.output_dir / f"{stem}_script.txt"
        script_path.write_text(display_script + "\n", encoding="utf-8")
        social_files = (
            write_social_pack(cfg.output_dir, stem, social_pack, product_name=vision_data.get("product_name", ""))
            if (cfg.export_social and social_pack) else None
        )

        print(f"[{out_idx}/{n_outputs}] Burning adaptive overlays (platform={cfg.platform})...", file=sys.stderr, flush=True)
        ass_path = cfg.output_dir / f"{stem}_subtitles.ass"
        srt_path = cfg.output_dir / f"{stem}_subtitles.srt"
        final_mp4 = cfg.output_dir / f"{stem}_edited.mp4"
        thumb_path = (cfg.output_dir / f"{stem}_thumbnail.jpg") if cfg.export_thumbnail else None

        burn_encoder, sub_meta, cover_receipt, callouts_applied, rendered_cues, thumb_out, brand_meta = _render_overlays_and_burn(
            muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
            width=width, height=height, final_duration=final_duration,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
            anchors=anchors, opening_frames=opening_frames, product_boxes=product_boxes,
            cover_lines=cover_lines, raw_callouts=raw_callouts,
            enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=eff_sub_pos,
            font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
            highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
            enable_cover=cfg.enable_cover, cover_style=eff_cover_style, cover_position=cfg.cover_position,
            cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
            cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
            watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
            end_card=eff_end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
            platform=cfg.platform, animate_overlays=cfg.animate_overlays,
            text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
            progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
            font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
        )
        final_info = probe_video(final_mp4)

        timeline_path = export_timeline_json(
            cfg.output_dir / f"{stem}_timeline.json",
            stem=stem, source_video=str(input_videos[0]), width=width, height=height,
            duration=final_duration, platform=cfg.platform, aspect=cfg.aspect,
            display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
            cut_segments=plan.get("segments", []), cover=cover_receipt,
            visual_callouts=callouts_applied, cues=rendered_cues, sfx_events=sfx_events_applied,
            audio={"voice": voice_id, "master_preset": cfg.audio_master, "bgm_mood": cfg.bgm_mood, "sfx": cfg.sfx},
            branding=brand_meta,
        )

        # Persist complete cache state supporting 3-tier incremental `patch` + instant `restyle`
        cache_state = {
            "stem": stem,
            "width": width,
            "height": height,
            "final_duration": final_duration,
            "cut_base_mp4": str(cut_base_saved) if cut_base_saved else str(muxed_mp4),
            "muxed_mp4": str(muxed_mp4),
            "opening_frames": [str(p) for p in opening_frames],
            "display_script": display_script,
            "tts_script": strip_dialogue_markers(tts_script),
            "asr_observed": asr_observed,
            "anchors": anchors,
            "anchor_mode": anchor_mode,
            "product_boxes": product_boxes,
            "cover_lines": cover_lines,
            "cover_style": eff_cover_style,
            "cover_position": cfg.cover_position,
            "cover_duration": cfg.cover_duration,
            "cover_duration_mode": cfg.cover_duration_mode,
            "cover_custom": sanitize_cover_custom(cfg.cover_custom),
            "visual_callouts": raw_callouts,
            "callout_bg": cfg.callout_bg,
            "sub_style": cfg.sub_style,
            "sub_position": eff_sub_pos,
            "font_size": cfg.font_size,
            "wordsub": cfg.wordsub,
            "bilingual_sub": cfg.bilingual_sub,
            "highlight_keywords": cfg.highlight_keywords,
            "audio_master": cfg.audio_master,
            "target_lang": cfg.target_lang,
            "voice": voice_id,
            "voice_speed": cfg.voice_speed,
            "voice_pitch": cfg.voice_pitch,
            "voice_gain_db": cfg.voice_gain_db,
            "tone_profile": cfg.tone_profile,
            "delivery_style": cfg.delivery_style,
            "sfx": cfg.sfx,
            "sfx_volume": cfg.sfx_volume,
            "bgm_mood": cfg.bgm_mood,
            "bgm_volume": cfg.bgm_volume,
            "mix_mode": cfg.mix_mode,
            "original_volume": cfg.original_volume,
            "platform": cfg.platform,
            "animate_overlays": cfg.animate_overlays,
            "text_anim": cfg.text_anim,
            "sub_anim": cfg.sub_anim,
            "anim_speed": cfg.anim_speed,
            "progress_bar": cfg.progress_bar,
            "basket_cta": cfg.basket_cta,
            "reaction_icons": cfg.reaction_icons,
            "look": cfg.look,
            "watermark": cfg.watermark,
            "logo_path": str(cfg.logo_path) if cfg.logo_path else "",
            "logo_pos": cfg.logo_pos,
            "logo_scale": cfg.logo_scale,
            "end_card": cfg.end_card,
            "end_card_sub": cfg.end_card_sub,
            "end_card_sec": cfg.end_card_sec,
            "note": cfg.note,
            "product_name": vision_data.get("product_name", ""),
        }
        dump_cache_state(cache_state, cache_dir / "state.json")

        qa_report: dict[str, Any] = {"skipped": True}
        if cfg.run_verify:
            print(f"[{out_idx}/{n_outputs}] Running automated QA Gate & Contact Sheet...", file=sys.stderr, flush=True)
            qa_report = run_qa_audit(
                final_mp4=final_mp4, clean_mp4=muxed_mp4, srt_path=srt_path if cfg.enable_subtitles else None,
                display_script=display_script, tts_script=strip_dialogue_markers(tts_script), asr_observed_text=asr_observed,
                cover_receipt=cover_receipt, allowed_context=f"{cfg.note} {vision_data.get('product_name', '')}",
                qa_sheet_path=cfg.output_dir / f"{stem}_qa_sheet.jpg", platform=cfg.platform,
            )

        if not cfg.keep_cache and not cfg.export_matrix:
            shutil.rmtree(cache_dir, ignore_errors=True)

        outputs_summary.append({
            "index": out_idx,
            "variant_label": v_spec["label"] if v_spec else None,
            "variant_angle": v_spec["angle"] if v_spec else None,
            "sku": cfg.sku or None,
            "final_mp4": str(final_mp4),
            "final_sha256": _sha256_file(final_mp4),
            "final_probe": final_info,
            "thumbnail_jpg": thumb_out,
            "timeline_json": timeline_path,
            "voice_wav": str(voice_wav),
            "script_txt": str(script_path),
            "subtitles_srt": str(srt_path) if cfg.enable_subtitles else None,
            "subtitles_ass": str(ass_path),
            "cache_dir": str(cache_dir) if cfg.keep_cache else None,
            "product_name": vision_data.get("product_name", ""),
            "display_script": display_script,
            "tts_script": strip_dialogue_markers(tts_script),
            "script": display_script,
            "social_pack": social_pack,
            "social_files": social_files,
            "compliance": compliance_meta if cfg.compliance != "none" else None,
            "audio_mode": "voice_file" if cfg.voice_file else cfg.audio_mode,
            "audio_master": cfg.audio_master,
            "target_lang": cfg.target_lang,
            "bilingual_sub": cfg.bilingual_sub or None,
            "cut_mode": cut_mode,
            "cut_segments": plan.get("segments", []),
            "cut_encoder": cut_encoder,
            "burn_encoder": burn_encoder,
            "platform": cfg.platform,
            "aspect": cfg.aspect,
            "reframe": reframe_meta,
            "shot_quality": shot_quality if shot_quality.get("available") else None,
            "branding": brand_meta,
            "motion": cfg.motion,
            "transition": cfg.transition,
            "pacing": pacing_meta,
            "sfx": sfx_meta,
            "chroma": chroma_info,
            "tts": tts_receipt,
            "mux": mux_info,
            "cover": cover_receipt,
            "visual_callouts": callouts_applied,
            "product_boxes": product_boxes,
            "subtitles": {
                "enabled": cfg.enable_subtitles, "wordsub": cfg.wordsub, "anchor_mode": anchor_mode,
                "whisper": {k: v for k, v in whisper_meta.items() if k != "asr_text"}, **sub_meta,
            },
            "qa": qa_report,
            "elapsed_seconds": round(time.time() - clip_started, 2),
        })

        # v5 One-Shot Multi-Platform Export Matrix (0 extra Vision / 0 extra TTS / 0 extra Whisper!)
        for m_target in cfg.export_matrix:
            tp, ta, tsuf = m_target["platform"], m_target["aspect"], m_target["suffix"]
            tw, th = resolve_aspect_dimensions(int(first_info["width"]), int(first_info["height"]), ta)
            if tp == cfg.platform and (tw, th) == (width, height):
                continue
            print(f"[matrix] Exporting {stem}_{tsuf}.mp4 (platform={tp}, aspect={ta} {tw}x{th}, 0 extra TTS)...", file=sys.stderr, flush=True)
            if (tw, th) == (width, height):
                m_res = run_restyle(
                    cache_dir, cfg.output_dir,
                    platform=tp, output_suffix=tsuf, run_verify=cfg.run_verify,
                    bilingual_sub=cfg.bilingual_sub, end_card=eff_end_card, end_card_sub=cfg.end_card_sub,
                    api_keys_raw=cfg.api_keys_raw,
                )
                outputs_summary.append({
                    "index": len(outputs_summary) + 1,
                    "matrix_source": stem,
                    "final_mp4": m_res["final_mp4"],
                    "final_sha256": m_res["final_sha256"],
                    "final_probe": m_res["final_probe"],
                    "thumbnail_jpg": m_res.get("thumbnail_jpg"),
                    "voice_wav": str(voice_wav),
                    "audio_master": cfg.audio_master,
                    "product_name": vision_data.get("product_name", ""),
                    "display_script": display_script,
                    "tts_script": strip_dialogue_markers(tts_script),
                    "social_pack": social_pack,
                    "social_files": social_files,
                    "cut_mode": f"matrix_{cut_mode}",
                    "cut_segments": plan.get("segments", []),
                    "platform": tp,
                    "aspect": ta,
                    "tts": {"voice": voice_id, "reused": True},
                    "cover": m_res["cover"],
                    "visual_callouts": m_res["visual_callouts"],
                    "subtitles": m_res["subtitles"],
                    "qa": m_res["qa"],
                    "elapsed_seconds": m_res["elapsed_seconds"],
                })
            else:
                m_start = time.time()
                m_stem = f"{stem}_{tsuf}"
                m_cut = cache_dir / f"cut_{tsuf}.mp4"
                m_mux = cache_dir / f"mux_{tsuf}.mp4"
                m_plan = plan if plan.get("segments") else {"segments": [{"src": 0, "start": 0.0, "len": sources[0]["seconds"]}]}
                render_cut(
                    paths_by_idx, m_plan, m_cut, tw, th, fps=30, color_grade=cfg.color_grade,
                    fit_mode=cfg.fit_mode, reframe_cx=float(reframe_meta["cx"]), reframe_cy=float(reframe_meta["cy"]),
                    motion=cfg.motion, transition=cfg.transition, transition_sec=cfg.transition_sec,
                    video_tempo=float(pacing_meta.get("video_tempo") or 1.0), extra_vf=rescue_vf,
                )
                m_mux_info = mux_video_and_audio(m_cut, voice_wav, m_mux, mode=cfg.mix_mode, original_volume=cfg.original_volume)
                m_open = extract_frames(m_mux, cache_dir / f"open_{tsuf}", count=3, opening_seconds=3.0)
                m_mp4 = cfg.output_dir / f"{m_stem}.mp4"
                m_ass = cfg.output_dir / f"{m_stem}.ass"
                m_srt = cfg.output_dir / f"{m_stem}.srt"
                m_sub_pos = resolve_subtitle_position(cfg.sub_position, tp, explicit=False)
                _, m_sub_meta, m_cov, m_cal, _, m_thumb, m_brand = _render_overlays_and_burn(
                    muxed_mp4=m_mux, final_mp4=m_mp4, ass_path=m_ass, srt_path=m_srt,
                    width=tw, height=th, final_duration=float(m_mux_info["duration"] or final_duration),
                    display_script=display_script, tts_script=strip_dialogue_markers(tts_script),
                    anchors=anchors, opening_frames=m_open, product_boxes=product_boxes,
                    cover_lines=cover_lines, raw_callouts=raw_callouts,
                    enable_subtitles=cfg.enable_subtitles, sub_style=cfg.sub_style, sub_position=m_sub_pos,
                    font_size=cfg.font_size, wordsub=cfg.wordsub, bilingual_sub=cfg.bilingual_sub,
                    highlight_keywords=cfg.highlight_keywords, key_ring=key_ring,
                    enable_cover=cfg.enable_cover, cover_style=eff_cover_style, cover_position=cfg.cover_position,
                    cover_duration=cfg.cover_duration, cover_duration_mode=cfg.cover_duration_mode,
                    cover_custom=cfg.cover_custom or None, enable_callouts=cfg.enable_callouts, callout_bg=cfg.callout_bg,
                    watermark=cfg.watermark, logo_path=cfg.logo_path, logo_pos=cfg.logo_pos, logo_scale=cfg.logo_scale,
                    end_card=eff_end_card, end_card_sub=cfg.end_card_sub, end_card_sec=cfg.end_card_sec,
                    platform=tp, animate_overlays=cfg.animate_overlays,
                    text_anim=cfg.text_anim, sub_anim=cfg.sub_anim, anim_speed=cfg.anim_speed,
                    progress_bar=cfg.progress_bar, basket_cta=cfg.basket_cta, reaction_icons=cfg.reaction_icons,
                    font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf,
                    thumbnail_path=cfg.output_dir / f"{m_stem}_thumbnail.jpg",
                )
                m_qa = run_qa_audit(
                    final_mp4=m_mp4, clean_mp4=m_mux, srt_path=m_srt if cfg.enable_subtitles else None,
                    display_script=display_script, tts_script=strip_dialogue_markers(tts_script), asr_observed_text=asr_observed,
                    cover_receipt=m_cov, allowed_context=f"{cfg.note} {vision_data.get('product_name', '')}",
                    qa_sheet_path=cfg.output_dir / f"{m_stem}_qa_sheet.jpg", platform=tp,
                ) if cfg.run_verify else {"skipped": True}
                outputs_summary.append({
                    "index": len(outputs_summary) + 1,
                    "matrix_source": stem,
                    "final_mp4": str(m_mp4),
                    "final_sha256": _sha256_file(m_mp4),
                    "final_probe": probe_video(m_mp4),
                    "thumbnail_jpg": m_thumb,
                    "voice_wav": str(voice_wav),
                    "audio_master": cfg.audio_master,
                    "product_name": vision_data.get("product_name", ""),
                    "display_script": display_script,
                    "tts_script": strip_dialogue_markers(tts_script),
                    "social_pack": social_pack,
                    "social_files": social_files,
                    "cut_mode": f"matrix_{cut_mode}",
                    "cut_segments": m_plan.get("segments", []),
                    "platform": tp,
                    "aspect": ta,
                    "branding": m_brand,
                    "tts": {"voice": voice_id, "reused": True},
                    "cover": m_cov,
                    "visual_callouts": m_cal,
                    "subtitles": m_sub_meta,
                    "qa": m_qa,
                    "elapsed_seconds": round(time.time() - m_start, 2),
                })

        if not cfg.keep_cache and cfg.export_matrix:
            shutil.rmtree(cache_dir, ignore_errors=True)

        append_usage_log(cfg.output_dir, {
            "cmd": "render",
            "stem": stem,
            "voice": voice_id,
            "target_lang": cfg.target_lang,
            "api_key_slot": tts_receipt.get("api_key_slot"),
            "lufs": (qa_report.get("audio") or {}).get("integrated_lufs"),
            "qa_passed": qa_report.get("passed"),
            "elapsed_seconds": round(time.time() - clip_started, 2),
            "tts_chars": len(strip_dialogue_markers(tts_script or "")),
            "tts_calls": 1 if tts_receipt.get("provider", "").startswith("gemini") else 0,
            "vision_calls": 1 if vision_data.get("script") else 0,
            "whisper_sec": float((whisper_meta or {}).get("elapsed_seconds") or 0.0),
            "warnings": list((qa_report.get("warnings") or [])[:12]),
        })

    manifest = {
        "ok": True,
        "inputs": sources,
        "b_roll": b_sources,
        "cut_stats": cut_stats,
        "font": {"family": font_family, "dir": str(fonts_dir)},
        "outputs": outputs_summary,
        "total_elapsed_seconds": round(time.time() - started, 2),
    }
    manifest_path = cfg.output_dir / "manifest.json"
    manifest["manifest_path"] = str(manifest_path)

    if cfg.export_html:
        manifest["html_report"] = generate_html_qa_gallery(manifest, cfg.output_dir / "report.html")

    manifest = stamp_manifest(manifest)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if cfg.export_zip:
        manifest["zip_export"] = export_deliverable_zip(manifest, cfg.output_dir / f"{raw_inputs[0].stem}_deliverables.zip")
        manifest = stamp_manifest(manifest)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return manifest


# ---------------------------------------------------------------------------
# Stage 3 Command: `restyle` (Tier-0 Instant Re-Burn from Cache, 0 API/Whisper)
# ---------------------------------------------------------------------------

def run_restyle(
    cache_dir: Path,
    output_dir: Path,
    *,
    cover_style: str | None = None,
    cover_position: str | None = None,
    cover_duration: float | None = None,
    cover_duration_mode: str | None = None,
    cover_custom: list[dict[str, Any]] | None = None,
    cover_lines: list[str] | None = None,
    enable_cover: bool = True,
    callouts: list[dict[str, Any]] | None = None,
    callout_bg: str | None = None,
    enable_callouts: bool = True,
    sub_style: str | None = None,
    sub_position: int | None = None,
    font_size: int | None = None,
    wordsub: bool | None = None,
    bilingual_sub: str | None = None,
    enable_subtitles: bool = True,
    platform: str | None = None,
    animate_overlays: bool | None = None,
    text_anim: str | None = None,
    sub_anim: str | None = None,
    anim_speed: str | None = None,
    progress_bar: bool | None = None,
    basket_cta: str | None = None,
    reaction_icons: bool | None = None,
    watermark: str | None = None,
    logo_path: Path | None = None,
    logo_pos: str | None = None,
    end_card: str | None = None,
    end_card_sub: str | None = None,
    end_card_sec: float | None = None,
    font_name: str = "",
    output_suffix: str = "restyled",
    run_verify: bool = True,
    api_keys_raw: str = "",
) -> dict[str, Any]:
    """Re-render overlays onto cached muxed video in ~4s (0 Vision/TTS/Whisper calls unless bilingual translation requested)."""
    started = time.time()
    state_path = Path(cache_dir) / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"ไม่พบแคช state.json ใน {cache_dir} — รัน render ก่อนจึงจะใช้ restyle ได้")

    state = load_cache_state(state_path)
    muxed_mp4 = Path(state["muxed_mp4"])
    if not muxed_mp4.is_file():
        raise FileNotFoundError(f"ไม่พบไฟล์แคช {muxed_mp4}")

    opening_frames = [Path(p) for p in state.get("opening_frames", []) if Path(p).is_file()]
    anchors = [(float(a[0]), float(a[1]), str(a[2])) for a in state.get("anchors", [])]
    font_family, fonts_dir, font_ttf = detect_thai_font(font_name)

    stem = state["stem"]
    out_stem = f"{stem}_{output_suffix}" if output_suffix else f"{stem}_edited"
    output_dir.mkdir(parents=True, exist_ok=True)
    ass_path = output_dir / f"{out_stem}.ass"
    srt_path = output_dir / f"{out_stem}.srt"
    final_mp4 = output_dir / f"{out_stem}.mp4"
    thumb_path = output_dir / f"{out_stem}_thumbnail.jpg"

    eff_platform = platform or state.get("platform", "clean")
    eff_cover_style = cover_style or state.get("cover_style", "quality_red_ticket")
    eff_cover_pos = cover_position or state.get("cover_position", "auto")
    eff_cover_dur = float(cover_duration if cover_duration is not None else state.get("cover_duration", 3.0))
    eff_cover_dur_mode = cover_duration_mode or state.get("cover_duration_mode", "intro_3s")
    eff_cover_custom = cover_custom if cover_custom is not None else (state.get("cover_custom") or None)
    eff_cover_lines = cover_lines if cover_lines is not None else list(state.get("cover_lines") or [])
    eff_callouts = callouts if callouts is not None else list(state.get("visual_callouts") or [])
    eff_callout_bg = callout_bg or state.get("callout_bg", "#C81D25")
    eff_sub_style = sub_style or state.get("sub_style", "karaoke")
    eff_sub_pos = resolve_subtitle_position(
        int(sub_position if sub_position is not None else state.get("sub_position", 84)),
        eff_platform,
        explicit=(sub_position is not None),
    )
    eff_font_size = int(font_size if font_size is not None else state.get("font_size", 0))
    eff_wordsub = bool(wordsub if wordsub is not None else state.get("wordsub", True))
    eff_bilingual = bilingual_sub if bilingual_sub is not None else state.get("bilingual_sub", "")
    eff_animate = bool(animate_overlays if animate_overlays is not None else state.get("animate_overlays", True))
    eff_text_anim = text_anim if text_anim is not None else str(state.get("text_anim", "slide_alt"))
    eff_sub_anim = sub_anim if sub_anim is not None else str(state.get("sub_anim", ""))
    eff_anim_speed = anim_speed if anim_speed is not None else str(state.get("anim_speed", "normal"))
    eff_progress_bar = bool(progress_bar if progress_bar is not None else state.get("progress_bar", False))
    eff_basket_cta = basket_cta if basket_cta is not None else str(state.get("basket_cta", ""))
    eff_reaction_icons = bool(reaction_icons if reaction_icons is not None else state.get("reaction_icons", False))
    eff_watermark = watermark if watermark is not None else state.get("watermark", "")
    eff_logo = logo_path if logo_path is not None else (Path(state["logo_path"]) if state.get("logo_path") else None)
    eff_logo_pos = logo_pos or state.get("logo_pos", "top_right")
    eff_end_card = end_card if end_card is not None else state.get("end_card", "")
    eff_end_sub = end_card_sub if end_card_sub is not None else state.get("end_card_sub", "")
    eff_end_sec = float(end_card_sec if end_card_sec is not None else state.get("end_card_sec", 1.8))

    key_ring = _make_key_ring(api_keys_raw) if eff_bilingual else None
    print(f"[restyle] Re-burning {out_stem}.mp4 from cache (0 TTS / 0 Whisper calls)...", file=sys.stderr, flush=True)
    burn_encoder, sub_meta, cover_receipt, callouts_applied, _, thumb_out, brand_meta = _render_overlays_and_burn(
        muxed_mp4=muxed_mp4, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=int(state["width"]), height=int(state["height"]), final_duration=float(state["final_duration"]),
        display_script=state["display_script"], tts_script=state.get("tts_script", state["display_script"]),
        anchors=anchors, opening_frames=opening_frames, product_boxes=state.get("product_boxes") or [],
        cover_lines=eff_cover_lines, raw_callouts=eff_callouts,
        enable_subtitles=enable_subtitles, sub_style=eff_sub_style, sub_position=eff_sub_pos,
        font_size=eff_font_size, wordsub=eff_wordsub, bilingual_sub=eff_bilingual,
        highlight_keywords=str(state.get("highlight_keywords", "auto")), key_ring=key_ring,
        enable_cover=enable_cover, cover_style=eff_cover_style, cover_position=eff_cover_pos,
        cover_duration=eff_cover_dur, cover_duration_mode=eff_cover_dur_mode, cover_custom=eff_cover_custom,
        enable_callouts=enable_callouts, callout_bg=eff_callout_bg, watermark=eff_watermark,
        logo_path=eff_logo, logo_pos=eff_logo_pos, logo_scale=float(state.get("logo_scale", 0.14)),
        end_card=eff_end_card, end_card_sub=eff_end_sub, end_card_sec=eff_end_sec,
        platform=eff_platform, animate_overlays=eff_animate,
        text_anim=eff_text_anim, sub_anim=eff_sub_anim, anim_speed=eff_anim_speed,
        progress_bar=eff_progress_bar, basket_cta=eff_basket_cta, reaction_icons=eff_reaction_icons,
        font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf, thumbnail_path=thumb_path,
    )

    qa_report: dict[str, Any] = {"skipped": True}
    if run_verify:
        qa_report = run_qa_audit(
            final_mp4=final_mp4, clean_mp4=muxed_mp4, srt_path=srt_path if enable_subtitles else None,
            display_script=state["display_script"], tts_script=state.get("tts_script", state["display_script"]),
            asr_observed_text=state.get("asr_observed", ""), cover_receipt=cover_receipt,
            allowed_context=f"{state.get('note', '')} {state.get('product_name', '')}",
            qa_sheet_path=output_dir / f"{out_stem}_qa_sheet.jpg", platform=eff_platform,
        )

    append_usage_log(output_dir, {
        "cmd": "restyle",
        "stem": out_stem,
        "elapsed_seconds": round(time.time() - started, 2),
        "qa_passed": qa_report.get("passed"),
        "vision_calls": 0,
        "tts_chars": 0,
        "tts_calls": 0,
        "text_calls": 1 if eff_bilingual else 0,
        "warnings": list((qa_report.get("warnings") or [])[:12]),
    })
    return stamp_manifest({
        "ok": True,
        "mode": "restyle",
        "tier": 0,
        "stages_skipped": ["vision", "video_cut", "tts", "whisper"],
        "reused_cache": str(cache_dir),
        "api_calls_spent": 1 if eff_bilingual else 0,
        "platform": eff_platform,
        "final_mp4": str(final_mp4),
        "final_sha256": _sha256_file(final_mp4),
        "final_probe": probe_video(final_mp4),
        "thumbnail_jpg": thumb_out,
        "branding": brand_meta,
        "burn_encoder": burn_encoder,
        "cover": cover_receipt,
        "visual_callouts": callouts_applied,
        "subtitles": sub_meta,
        "qa": qa_report,
        "elapsed_seconds": round(time.time() - started, 2),
    })


# ---------------------------------------------------------------------------
# Stage 4 Command: `patch` (Smart 3-Tier Incremental Cache Edit for AI Agents!)
# ---------------------------------------------------------------------------

def run_patch(
    cache_dir: Path,
    output_dir: Path,
    *,
    # Tier-1 audio/script overrides (reuses cut_base.mp4 + Vision ROIs -> 0 Vision, 0 video cut!)
    voice: str | None = None,
    voice_speed: float | None = None,
    voice_pitch: float | None = None,
    voice_gain_db: float | None = None,
    tone_profile: str | None = None,
    delivery_style: str | None = None,
    script: str | None = None,
    sfx: bool | None = None,
    bgm_mood: str | None = None,
    bgm_path: Path | None = None,
    target_lang: str | None = None,
    # Tier-0 overlay overrides
    cover_style: str | None = None,
    cover_position: str | None = None,
    cover_duration: float | None = None,
    cover_duration_mode: str | None = None,
    cover_custom: list[dict[str, Any]] | None = None,
    cover_lines: list[str] | None = None,
    callouts: list[dict[str, Any]] | None = None,
    callout_bg: str | None = None,
    sub_style: str | None = None,
    sub_position: int | None = None,
    bilingual_sub: str | None = None,
    platform: str | None = None,
    text_anim: str | None = None,
    sub_anim: str | None = None,
    anim_speed: str | None = None,
    progress_bar: bool | None = None,
    basket_cta: str | None = None,
    reaction_icons: bool | None = None,
    watermark: str | None = None,
    logo_path: Path | None = None,
    logo_pos: str | None = None,
    end_card: str | None = None,
    end_card_sub: str | None = None,
    output_suffix: str = "patched",
    run_verify: bool = True,
    api_keys_raw: str = "",
) -> dict[str, Any]:
    """Smart incremental patch: Tier 0 (overlay-only -> instant restyle) or Tier 1 (voice/script -> reuse cut_base + Vision!)."""
    started = time.time()
    state_path = Path(cache_dir) / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"ไม่พบแคช state.json ใน {cache_dir}")
    state = load_cache_state(state_path)

    audio_changed = any(
        x is not None for x in (voice, voice_speed, voice_pitch, voice_gain_db, tone_profile, delivery_style, script, sfx, bgm_mood, bgm_path, target_lang)
    )
    if not audio_changed:
        # Tier 0: Pure overlay patch -> delegate straight to instant restyle (0 TTS / 0 Vision / 0 Cut!)
        res = run_restyle(
            cache_dir, output_dir,
            cover_style=cover_style, cover_position=cover_position, cover_duration=cover_duration,
            cover_duration_mode=cover_duration_mode, cover_custom=cover_custom, cover_lines=cover_lines,
            callouts=callouts, callout_bg=callout_bg, sub_style=sub_style, sub_position=sub_position,
            bilingual_sub=bilingual_sub, platform=platform,
            text_anim=text_anim, sub_anim=sub_anim, anim_speed=anim_speed,
            progress_bar=progress_bar, basket_cta=basket_cta, reaction_icons=reaction_icons, watermark=watermark,
            logo_path=logo_path, logo_pos=logo_pos, end_card=end_card, end_card_sub=end_card_sub,
            output_suffix=output_suffix, run_verify=run_verify, api_keys_raw=api_keys_raw,
        )
        res["mode"] = "patch"
        return res

    # Tier 1: Re-synthesize ONLY audio + Whisper + mux + burn while REUSING cached `cut_base.mp4` and Vision ROIs!
    cut_base = Path(state.get("cut_base_mp4") or state["muxed_mp4"])
    if not cut_base.is_file():
        raise FileNotFoundError(f"ไม่พบไฟล์วิดีโอแคช {cut_base}")

    key_ring = _make_key_ring(api_keys_raw)
    eff_lang = target_lang or state.get("target_lang", "th")
    eff_voice = voice or state.get("voice", "Zephyr")
    eff_speed = float(voice_speed if voice_speed is not None else state.get("voice_speed", 1.0))
    eff_pitch = float(voice_pitch if voice_pitch is not None else state.get("voice_pitch", 0.0))
    eff_gain = float(voice_gain_db if voice_gain_db is not None else state.get("voice_gain_db", 0.0))
    eff_tone = tone_profile or state.get("tone_profile", "tiktok")
    eff_delivery = delivery_style if delivery_style is not None else state.get("delivery_style", "")
    eff_sfx = bool(sfx if sfx is not None else state.get("sfx", False))
    eff_bgm_mood = bgm_mood if bgm_mood is not None else state.get("bgm_mood", "")

    display_script = (script or state["display_script"]).strip()
    norm = normalize_for_tts(display_script) if eff_lang == "th" else None
    tts_script = norm.tts_text if norm else display_script

    stem = state["stem"]
    out_stem = f"{stem}_{output_suffix}" if output_suffix else f"{stem}_patched"
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_wav = Path(cache_dir) / f"{out_stem}_raw.wav"
    voice_wav = output_dir / f"{out_stem}_voice.wav"

    print(f"[patch Tier-1] Re-voicing ({eff_voice}, lang={eff_lang}) while reusing cut_base.mp4 & Vision ROIs...", file=sys.stderr, flush=True)
    _, tts_receipt = synthesize_tts_38(
        tts_script, voice=eff_voice, tone_profile=eff_tone, delivery_style=eff_delivery,
        target_lang=eff_lang, key_ring=key_ring, output_wav=raw_wav,
    )
    raw_dur = float(tts_receipt["duration_seconds"])
    bgm_resolved = _resolve_bgm_path(bgm_path, eff_bgm_mood, raw_dur / max(0.5, eff_speed), Path(cache_dir))
    dsp_meta = process_voice_audio(
        raw_wav, voice_wav, speed=eff_speed, pitch=eff_pitch, gain_db=eff_gain,
        tail_pad_sec=0.35, bgm_path=bgm_resolved, bgm_volume=float(state.get("bgm_volume", 0.16)), bgm_ducking=True,
        master_preset=str(state.get("audio_master", "tiktok_punch")),
    )
    whisper_lang = get_language_profile(eff_lang)["whisper_code"]
    anchors, anchor_mode, whisper_meta = anchors_from_audio(
        raw_wav if (abs(eff_speed - 1.0) < 1e-4 and abs(eff_pitch) < 1e-4 and not bgm_resolved) else voice_wav,
        display_script, language=whisper_lang,
    )
    if eff_sfx:
        mix_sfx_into_wav(voice_wav, [(0.08, "pop")], voice_wav, sfx_volume=float(state.get("sfx_volume", 0.20)))

    patched_muxed = Path(cache_dir) / f"{out_stem}_muxed.mp4"
    mux_info = mux_video_and_audio(
        cut_base, voice_wav, patched_muxed,
        mode=state.get("mix_mode", "replace"), original_volume=float(state.get("original_volume", 0.15)),
    )
    final_dur = float(mux_info["duration"] or dsp_meta["duration_seconds"])
    opening_frames = [Path(p) for p in state.get("opening_frames", []) if Path(p).is_file()]
    font_family, fonts_dir, font_ttf = detect_thai_font("")

    eff_platform = platform or state.get("platform", "clean")
    eff_sub_pos = resolve_subtitle_position(
        int(sub_position if sub_position is not None else state.get("sub_position", 84)),
        eff_platform, explicit=(sub_position is not None),
    )
    ass_path = output_dir / f"{out_stem}.ass"
    srt_path = output_dir / f"{out_stem}.srt"
    final_mp4 = output_dir / f"{out_stem}.mp4"
    burn_enc, sub_meta, cover_rec, callouts_app, _, thumb_out, brand_meta = _render_overlays_and_burn(
        muxed_mp4=patched_muxed, final_mp4=final_mp4, ass_path=ass_path, srt_path=srt_path,
        width=int(state["width"]), height=int(state["height"]), final_duration=final_dur,
        display_script=display_script, tts_script=tts_script, anchors=anchors,
        opening_frames=opening_frames, product_boxes=state.get("product_boxes") or [],
        cover_lines=cover_lines if cover_lines is not None else list(state.get("cover_lines") or []),
        raw_callouts=callouts if callouts is not None else list(state.get("visual_callouts") or []),
        enable_subtitles=True, sub_style=sub_style or state.get("sub_style", "karaoke"),
        sub_position=eff_sub_pos, font_size=int(state.get("font_size", 0)), wordsub=bool(state.get("wordsub", True)),
        bilingual_sub=bilingual_sub if bilingual_sub is not None else state.get("bilingual_sub", ""), key_ring=key_ring,
        enable_cover=True, cover_style=cover_style or state.get("cover_style", "quality_red_ticket"),
        cover_position=cover_position or state.get("cover_position", "auto"),
        cover_duration=float(cover_duration if cover_duration is not None else state.get("cover_duration", 3.0)),
        cover_duration_mode=cover_duration_mode or state.get("cover_duration_mode", "intro_3s"),
        cover_custom=cover_custom if cover_custom is not None else (state.get("cover_custom") or None),
        enable_callouts=True, callout_bg=callout_bg or state.get("callout_bg", "#C81D25"),
        watermark=watermark if watermark is not None else state.get("watermark", ""),
        logo_path=logo_path if logo_path is not None else (Path(state["logo_path"]) if state.get("logo_path") else None),
        logo_pos=logo_pos or state.get("logo_pos", "top_right"), logo_scale=float(state.get("logo_scale", 0.14)),
        end_card=end_card if end_card is not None else state.get("end_card", ""),
        end_card_sub=end_card_sub if end_card_sub is not None else state.get("end_card_sub", ""),
        end_card_sec=float(state.get("end_card_sec", 1.8)),
        platform=eff_platform, animate_overlays=bool(state.get("animate_overlays", True)),
        text_anim=(text_anim if text_anim is not None else str(state.get("text_anim", "slide_alt"))),
        sub_anim=(sub_anim if sub_anim is not None else str(state.get("sub_anim", ""))),
        anim_speed=(anim_speed if anim_speed is not None else str(state.get("anim_speed", "normal"))),
        progress_bar=bool(progress_bar if progress_bar is not None else state.get("progress_bar", False)),
        basket_cta=(basket_cta if basket_cta is not None else str(state.get("basket_cta", ""))),
        reaction_icons=bool(reaction_icons if reaction_icons is not None else state.get("reaction_icons", False)),
        font_family=font_family, fonts_dir=fonts_dir, font_ttf=font_ttf,
        thumbnail_path=output_dir / f"{out_stem}_thumbnail.jpg",
    )
    qa_report = run_qa_audit(
        final_mp4=final_mp4, clean_mp4=patched_muxed, srt_path=srt_path,
        display_script=display_script, tts_script=tts_script, asr_observed_text=whisper_meta.get("asr_text", ""),
        cover_receipt=cover_rec, allowed_context=f"{state.get('note', '')} {state.get('product_name', '')}",
        qa_sheet_path=output_dir / f"{out_stem}_qa_sheet.jpg", platform=eff_platform,
    ) if run_verify else {"skipped": True}

    append_usage_log(output_dir, {
        "cmd": "patch_tier1",
        "stem": out_stem,
        "voice": eff_voice,
        "elapsed_seconds": round(time.time() - started, 2),
        "qa_passed": qa_report.get("passed"),
        "vision_calls": 0,
        "tts_chars": len(tts_script or ""),
        "tts_calls": 1,
        "api_key_slot": tts_receipt.get("api_key_slot"),
        "whisper_sec": float((whisper_meta or {}).get("elapsed_seconds") or 0.0),
        "warnings": list((qa_report.get("warnings") or [])[:12]),
    })
    return stamp_manifest({
        "ok": True,
        "mode": "patch",
        "tier": 1,
        "stages_skipped": ["vision", "video_cut"],
        "reused_cache": str(cache_dir),
        "final_mp4": str(final_mp4),
        "final_sha256": _sha256_file(final_mp4),
        "thumbnail_jpg": thumb_out,
        "voice_wav": str(voice_wav),
        "tts": tts_receipt,
        "cover": cover_rec,
        "subtitles": sub_meta,
        "branding": brand_meta,
        "qa": qa_report,
        "elapsed_seconds": round(time.time() - started, 2),
    })


# ---------------------------------------------------------------------------
# Stage 5 Command: `translate` (Cross-Language Video Auto-Dubbing)
# ---------------------------------------------------------------------------

def run_translate(cfg: AutoCuteConfig, *, source_lang: str = "") -> dict[str, Any]:
    """Transcribe source video speech (any language), localize into `--target-lang`, and dub with Google TTS 3.8."""
    videos = discover_input_videos(cfg.input_path)
    primary = videos[0]
    info = probe_video(primary)
    key_ring = _make_key_ring(cfg.api_keys_raw)

    print(f"[translate] Transcribing source speech from {primary.name} (source_lang={source_lang or 'auto'})...", file=sys.stderr, flush=True)
    asr = transcribe_source_speech(primary, source_lang=source_lang, whisper_model=cfg.whisper_model, whisper_device=cfg.whisper_device)
    src_text = asr.get("text", "").strip()
    if not src_text:
        # Fallback to visual description when the foreign video has only music/no spoken dialogue
        print("[translate] No speech detected; using Gemini Vision OCR instead...", file=sys.stderr, flush=True)
        frames = extract_frames(primary, cfg.output_dir / ".cache" / primary.stem / "tr_frames", count=6)
        vis = analyze_frames_and_write_script(frames, info["duration"], tone=cfg.tone, note=cfg.note, key_ring=key_ring)
        src_text = vis["script"]

    print(f"[translate] Localizing ({asr.get('detected_language')} -> {cfg.target_lang})...", file=sys.stderr, flush=True)
    loc = translate_and_adapt_script(
        src_text, target_lang=cfg.target_lang, duration=info["duration"],
        tone=cfg.tone, note=cfg.note, key_ring=key_ring,
    )
    run_cfg = deepcopy(cfg)
    run_cfg.script_override = loc["script"]
    if loc.get("cover_lines") and not run_cfg.cover_lines_override:
        run_cfg.cover_lines_override = loc["cover_lines"]
    manifest = run_autocute(run_cfg)
    manifest["translation"] = {
        "source_language": asr.get("detected_language"),
        "target_language": cfg.target_lang,
        "source_transcript": src_text,
        "localized_script": loc["script"],
    }
    append_usage_log(cfg.output_dir, {
        "cmd": "translate",
        "stem": primary.stem,
        "source_lang": asr.get("detected_language"),
        "target_lang": cfg.target_lang,
        "vision_calls": 0 if asr.get("text", "").strip() else 1,
        "text_calls": 1,
        "tts_chars": len(loc.get("script") or ""),
        "tts_calls": 1,
        "elapsed_seconds": manifest.get("total_elapsed_seconds"),
        "qa_passed": all(bool((o.get("qa") or {}).get("passed", True)) for o in manifest.get("outputs") or []),
    })
    return manifest


# ---------------------------------------------------------------------------
# Stage 6 Command: `batch` & `watch` Automation
# ---------------------------------------------------------------------------

def _job_fingerprint(job_input: Path, job_row: dict[str, Any], base_cfg: AutoCuteConfig) -> str:
    videos, images = discover_input_media(job_input)
    files = videos or images
    payload = {
        "files": [f"{v.name}:{v.stat().st_size}:{int(v.stat().st_mtime)}" for v in files],
        "row": {k: v for k, v in sorted(job_row.items())},
        "voice": job_row.get("voice") or base_cfg.voice,
        "platform": job_row.get("platform") or base_cfg.platform,
        "aspect": job_row.get("aspect") or base_cfg.aspect,
        "cover_style": job_row.get("cover_style") or base_cfg.cover_style,
        "variants": int(job_row.get("variants") or base_cfg.variants),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def run_batch(
    base_cfg: AutoCuteConfig,
    batch_source: Path,
    *,
    resume: bool = True,
    export_zip: bool = False,
) -> dict[str, Any]:
    """Run independent product jobs from a folder or CSV/JSON manifest with SHA256 checkpoint resume & unified QA gallery."""
    started = time.time()
    jobs = discover_batch_jobs(batch_source)
    if os.environ.get("AUTOCUTE_SKIP_WHISPER_WARM", "").strip().lower() not in {"1", "true", "yes"}:
        warm = warmup_whisper(base_cfg.whisper_model, base_cfg.whisper_device)
        print(
            f"[batch] Whisper warm: model={warm.get('model')} device={warm.get('device')} "
            f"cached={warm.get('cached')} ({warm.get('elapsed_seconds')}s)",
            file=sys.stderr,
            flush=True,
        )
    base_cfg.output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = base_cfg.output_dir / ".batch_checkpoint.json"
    checkpoints: dict[str, Any] = {}
    if resume and checkpoint_path.is_file():
        try:
            checkpoints = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except Exception:
            checkpoints = {}

    all_outputs: list[dict[str, Any]] = []
    job_reports: list[dict[str, Any]] = []
    skipped_count = 0
    failed_count = 0

    for idx, row in enumerate(jobs, 1):
        in_path = Path(row["input"])
        if not in_path.is_absolute() and not in_path.exists() and batch_source.is_file():
            rel_candidate = batch_source.parent / in_path
            if rel_candidate.exists():
                in_path = rel_candidate
        job_name = sanitize_job_dirname(str(row.get("name") or in_path.stem), fallback=f"job{idx:02d}")
        fp = _job_fingerprint(in_path, row, base_cfg)

        prev = checkpoints.get(fp)
        if resume and prev and prev.get("ok") and all(Path(o["final_mp4"]).is_file() for o in prev.get("outputs", [])):
            print(f"[batch {idx}/{len(jobs)}] SKIP (cached/resumed): {job_name}", file=sys.stderr, flush=True)
            all_outputs.extend(prev["outputs"])
            job_reports.append({"job": job_name, "status": "resumed", "fingerprint": fp, "outputs": len(prev["outputs"])})
            skipped_count += 1
            continue

        job_cfg = deepcopy(base_cfg)
        job_cfg.input_path = in_path
        job_cfg.output_dir = (
            resolve_under_directory(base_cfg.output_dir, job_name)
            if len(jobs) > 1
            else Path(base_cfg.output_dir).expanduser().resolve()
        )
        job_cfg.export_html = False
        job_cfg.export_zip = False
        if row.get("preset"):
            apply_preset_file(job_cfg, Path(row["preset"]))
        for str_key in ("note", "voice", "voice_b", "platform", "aspect", "cover_style", "sub_style", "watermark", "motion", "transition", "sku", "bgm_mood", "end_card", "bilingual_sub"):
            if row.get(str_key):
                setattr(job_cfg, str_key, str(row[str_key]))
        if row.get("variants"):
            job_cfg.variants = max(1, min(3, int(row["variants"])))
        if row.get("voice_file"):
            job_cfg.voice_file = Path(row["voice_file"])

        print(f"[batch {idx}/{len(jobs)}] Processing {job_name} ({in_path})...", file=sys.stderr, flush=True)
        try:
            sub_manifest = run_autocute(job_cfg)
            all_outputs.extend(sub_manifest["outputs"])
            checkpoints[fp] = {"ok": True, "job": job_name, "outputs": sub_manifest["outputs"]}
            checkpoint_path.write_text(json.dumps(checkpoints, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            job_reports.append({"job": job_name, "status": "completed", "fingerprint": fp, "outputs": len(sub_manifest["outputs"])})
        except Exception as exc:
            failed_count += 1
            job_reports.append({"job": job_name, "status": "failed", "fingerprint": fp, "error": str(exc)})
            _log.warning("batch job failed name=%s error=%s", job_name, exc)
            print(f"[batch {idx}/{len(jobs)}] FAILED {job_name}: {exc}", file=sys.stderr, flush=True)

    batch_manifest: dict[str, Any] = {
        "ok": failed_count == 0,
        "mode": "batch",
        "batch_source": str(batch_source),
        "jobs_total": len(jobs),
        "jobs_resumed": skipped_count,
        "jobs_failed": failed_count,
        "jobs": job_reports,
        "outputs": all_outputs,
        "total_elapsed_seconds": round(time.time() - started, 2),
    }
    manifest_path = base_cfg.output_dir / "batch_manifest.json"
    batch_manifest["manifest_path"] = str(manifest_path)

    if base_cfg.export_html:
        batch_manifest["html_report"] = generate_html_qa_gallery(batch_manifest, base_cfg.output_dir / "report.html")

    batch_manifest = stamp_manifest(batch_manifest)
    manifest_path.write_text(json.dumps(batch_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if export_zip or base_cfg.export_zip:
        batch_manifest["zip_export"] = export_deliverable_zip(batch_manifest, base_cfg.output_dir / "batch_deliverables.zip")
        batch_manifest = stamp_manifest(batch_manifest)
        manifest_path.write_text(json.dumps(batch_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    append_usage_log(base_cfg.output_dir, {
        "cmd": "batch",
        "jobs_total": len(jobs),
        "jobs_resumed": skipped_count,
        "jobs_failed": failed_count,
        "jobs_completed": len(jobs) - skipped_count - failed_count,
        "elapsed_seconds": batch_manifest["total_elapsed_seconds"],
        "qa_passed": failed_count == 0,
        "warnings": [j["error"] for j in job_reports if j.get("status") == "failed"][:12],
    })
    return batch_manifest


def run_watch(
    base_cfg: AutoCuteConfig,
    inbox: Path,
    outbox: Path,
    *,
    interval: float = 3.0,
    once: bool = False,
) -> dict[str, Any]:
    """Watch an inbox directory and automatically process newly dropped videos or photo folders."""
    inbox = Path(inbox)
    outbox = Path(outbox)
    inbox.mkdir(parents=True, exist_ok=True)
    outbox.mkdir(parents=True, exist_ok=True)
    if os.environ.get("AUTOCUTE_SKIP_WHISPER_WARM", "").strip().lower() not in {"1", "true", "yes"}:
        warm = warmup_whisper(base_cfg.whisper_model, base_cfg.whisper_device)
        print(
            f"[watch] Whisper warm: model={warm.get('model')} device={warm.get('device')} "
            f"cached={warm.get('cached')} ({warm.get('elapsed_seconds')}s)",
            file=sys.stderr,
            flush=True,
        )
    state_file = outbox / ".watch_state.json"
    processed: dict[str, Any] = json.loads(state_file.read_text(encoding="utf-8")) if state_file.is_file() else {}
    completed_now: list[dict[str, Any]] = []

    def _scan_once() -> int:
        new_count = 0
        candidates: list[Path] = []
        for child in sorted(inbox.iterdir()):
            if child.name.startswith("."):
                continue
            if child.is_file() and child.suffix.lower() in VIDEO_SUFFIXES:
                candidates.append(child)
            elif child.is_dir():
                media = [c for c in child.iterdir() if c.is_file() and c.suffix.lower() in (VIDEO_SUFFIXES | IMAGE_SUFFIXES)]
                if media:
                    candidates.append(child)
        for item in candidates:
            sig = f"{item.name}:{item.stat().st_size}:{int(item.stat().st_mtime)}" if item.is_file() else f"dir:{item.name}:{len(list(item.iterdir()))}"
            if processed.get(str(item)) == sig:
                continue
            job_cfg = deepcopy(base_cfg)
            job_cfg.input_path = item
            drop_name = sanitize_job_dirname(item.stem, fallback="drop")
            job_cfg.output_dir = resolve_under_directory(outbox, drop_name)
            print(f"[watch] New drop detected: {item.name} -> {job_cfg.output_dir}", file=sys.stderr, flush=True)
            drop_started = time.time()
            manifest = run_autocute(job_cfg)
            processed[str(item)] = sig
            state_file.write_text(json.dumps(processed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            completed_now.append({"item": item.name, "outputs": len(manifest["outputs"]), "manifest": manifest["manifest_path"]})
            append_usage_log(outbox, {
                "cmd": "watch",
                "stem": drop_name,
                "item": item.name,
                "elapsed_seconds": round(time.time() - drop_started, 2),
                "qa_passed": all(bool((o.get("qa") or {}).get("passed", True)) for o in manifest.get("outputs") or []),
            })
            new_count += 1
        return new_count

    if once:
        _scan_once()
        return {"ok": True, "mode": "watch", "once": True, "processed_now": completed_now, "total_tracked": len(processed)}

    print(f"[watch] Watching {inbox} -> {outbox} every {interval}s (Ctrl+C to stop)...", file=sys.stderr, flush=True)
    try:
        while True:
            _scan_once()
            time.sleep(max(1.0, float(interval)))
    except KeyboardInterrupt:
        pass
    return {"ok": True, "mode": "watch", "once": False, "processed_now": completed_now, "total_tracked": len(processed)}
