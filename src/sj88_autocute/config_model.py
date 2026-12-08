"""AutoCuteConfig dataclass, preset field schema, and enum validation."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any

from .audio_dsp import AUDIO_MASTER_PRESETS
from .compliance import COMPLIANCE_PROFILES
from .cover import ALL_COVER_STYLES
from .google_tts_38 import VIP_VOICES, VOICE_TONE_PROFILES
from .media import COLOR_LOOK_PRESETS, SCRIPT_LENGTH_SCALE
from .platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES
from .subtitles import SUBTITLE_STYLES
from .text_anim import ANIM_SPEED_SCALES, TEXT_ANIM_PRESETS
from .translator import LANGUAGE_PROFILES
from .vision_script import HOOK_FRAMEWORKS
from .voice_lab import BGM_MOODS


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
    seg_min: float = 1.2
    seg_max: float = 1.8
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
    cover_art_path: Path | None = None
    cover_art_paths: list[Path] = field(default_factory=list)
    cover_text_hash: str = ""
    cover_source: str = "vision"
    cover_lines_override: list[str] = field(default_factory=list)

    enable_callouts: bool = True
    callout_count: int = 3
    callout_bg: str = "#C81D25"
    callouts_override: list[dict[str, Any]] = field(default_factory=list)
    callouts_by_output: list[list[dict[str, Any]]] = field(default_factory=list)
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
    font_size: int = 140
    wordsub: bool = True
    font_name: str = ""

    # Overrides, Draft, Cache, Export & QA
    script_override: str = ""
    tts_tagged_text: str = ""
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
