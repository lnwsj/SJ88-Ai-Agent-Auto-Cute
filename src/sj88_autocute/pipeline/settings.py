"""Pipeline configuration: `AutoCuteConfig`, preset fields and Brand Preset load / save."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..media import LEGACY_ZOOM_MAX, SCRIPT_LENGTH_SCALE


PRESET_FIELDS = (
    "voice", "voice_b", "dialogue", "tone", "tone_profile", "delivery_style", "target_lang", "bilingual_sub",
    "voice_speed", "voice_pitch", "voice_gain_db", "audio_master",
    "bgm_path", "bgm_mood", "bgm_volume", "bgm_ducking", "sfx", "sfx_volume",
    "cover_style", "cover_position", "cover_scale", "cover_duration", "cover_duration_mode", "cover_custom",
    "cover_source", "callout_bg", "callout_count", "animate_overlays", "text_anim", "sub_anim", "anim_speed",
    "sub_style", "sub_position", "font_size", "wordsub", "font_name", "highlight_keywords",
    "cut_mode", "color_grade", "look", "zoom_max", "exposure", "motion", "punch_zoom", "transition", "transition_sec",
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
    zoom_max: float = LEGACY_ZOOM_MAX  # 1.26 = legacy; 1.8-2.0 when the source has 4K pixels for a 1080p output
    exposure: str = "off"           # off | auto (measured light adjustment in front of the look)
    progress_bar: bool = False
    basket_cta: str = ""
    reaction_icons: bool = False

    fx_events: list[dict[str, Any]] = field(default_factory=list)  # Product FX on a region: sparkle | shine | flame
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
    speech_denoise: str = "auto"  # auto = DeepFilterNet3 when installed, else afftdn; df | fftdn | off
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
    cover_scale: float = 1.0  # with an explicit position: 1.0 = full block, 0.72 = compact (close-ups)
    cover_duration: float = 3.0
    cover_duration_mode: str = "intro_3s"
    cover_custom: list[dict[str, Any]] = field(default_factory=list)
    cover_source: str = "vision"
    cover_lines_override: list[str] = field(default_factory=list)

    censor: list[dict[str, Any]] = field(default_factory=list)  # censor seeds {at, box}: stickers hide e.g. a QR code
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


def apply_preset_file(cfg: AutoCuteConfig, preset_path: Path, explicit_cli_keys: set[str] | None = None) -> AutoCuteConfig:
    """Load Brand Preset JSON into cfg without clobbering explicitly supplied CLI flags."""
    data = json.loads(Path(preset_path).read_text(encoding="utf-8"))
    explicit = explicit_cli_keys or set()
    for key in PRESET_FIELDS:
        if key in data and key not in explicit and data[key] is not None:
            val = data[key]
            if key in ("bgm_path", "logo_path") and val:
                val = Path(val)
            setattr(cfg, key, val)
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
