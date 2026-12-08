"""Typed contracts for Vision payloads, subtitle cues, cache state, manifests, and timelines.

These TypedDicts document the runtime JSON shapes that restyle/patch/MCP depend on.
Helpers validate/migrate on load so missing fields fail early with clear messages.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NotRequired, Required, TypedDict


CACHE_STATE_SCHEMA = "sj88.autocute.cache_state.v1"
TIMELINE_SCHEMA = "sj88.autocute.timeline.v1"
MANIFEST_SCHEMA = "sj88.autocute.manifest.v1"


class VisualCallout(TypedDict):
    start: float
    end: float
    text: str
    art_path: NotRequired[str]
    mode: NotRequired[str]
    art_sha256: NotRequired[str]
    text_sha256: NotRequired[str]
    max_width_percent: NotRequired[float]
    max_height_percent: NotRequired[float]
    top_percent: NotRequired[float]


class ProductBox(TypedDict):
    kind: str
    label: str
    box: list[float]  # normalized [x1, y1, x2, y2]


class SocialPack(TypedDict):
    tiktok_caption: str
    reels_caption: str
    youtube_title: str
    hashtags: list[str]
    pinned_comment_cta: str


class VisionVariant(TypedDict):
    label: str
    angle: str
    script: str
    cover_lines: list[str]
    visual_callouts: list[VisualCallout]


class VisionResult(TypedDict):
    product_name: str
    script: str
    cover_lines: list[str]
    visual_callouts: list[VisualCallout]
    product_boxes: list[ProductBox]
    social_pack: SocialPack
    variants: list[VisionVariant]
    chars: int
    estimated_seconds: float
    model: str
    api_key_slot: int
    frames_used: int


class CueWord(TypedDict):
    text: str
    start: float
    end: float
    phrase: NotRequired[str]


class SubtitleCue(TypedDict):
    text: str
    start: float
    end: float
    words: NotRequired[list[CueWord]]
    secondary_text: NotRequired[str]


class QaReport(TypedDict, total=False):
    skipped: bool
    passed: bool
    errors: list[str]
    warnings: list[str]
    score: float
    sheet_path: str


class ManifestOutput(TypedDict, total=False):
    index: int
    final_mp4: str
    final_sha256: str
    product_name: str
    display_script: str
    tts_script: str
    qa: QaReport
    elapsed_seconds: float
    cache_dir: str | None
    platform: str
    cover: dict[str, Any]
    subtitles: dict[str, Any]
    social_pack: SocialPack


class Manifest(TypedDict, total=False):
    schema: str
    ok: bool
    inputs: list[dict[str, Any]]
    outputs: list[ManifestOutput]
    total_elapsed_seconds: float
    errors: list[str]
    photo_mode: bool
    font: dict[str, Any]


class TimelineCanvas(TypedDict):
    width: int
    height: int
    duration: float
    platform: str
    aspect: str


class TimelineScript(TypedDict):
    display: str
    tts: str


class TimelineCover(TypedDict, total=False):
    style: str
    duration_mode: str
    duration_seconds: float
    lines: list[str]
    custom: Any


class TimelineDocument(TypedDict, total=False):
    schema: Required[str]
    stem: str
    source_video: str
    canvas: TimelineCanvas
    script: TimelineScript
    video_track: list[dict[str, Any]]
    cover: TimelineCover
    visual_callouts: list[VisualCallout]
    subtitle_track: list[dict[str, Any]]
    sfx_track: list[dict[str, Any]]
    audio: dict[str, Any]
    branding: dict[str, Any]


class CacheStateV1(TypedDict, total=False):
    schema: Required[str]
    stem: Required[str]
    width: Required[int]
    height: Required[int]
    final_duration: Required[float]
    muxed_mp4: Required[str]
    cut_base_mp4: str
    opening_frames: list[str]
    display_script: Required[str]
    tts_script: str
    asr_observed: str
    anchors: list[list[Any]]
    anchor_mode: str
    product_boxes: list[ProductBox]
    cover_lines: list[str]
    cover_art_path: str
    cover_text_hash: str
    cover_style: str
    cover_position: str
    cover_duration: float
    cover_duration_mode: str
    cover_custom: list[dict[str, Any]]
    visual_callouts: list[VisualCallout]
    callout_bg: str
    sub_style: str
    sub_position: int
    font_size: int
    wordsub: bool
    bilingual_sub: str
    highlight_keywords: str
    audio_master: str
    target_lang: str
    voice: str
    voice_speed: float
    voice_pitch: float
    voice_gain_db: float
    tone_profile: str
    delivery_style: str
    tts_tagged_text: str
    sfx: bool
    sfx_volume: float
    bgm_mood: str
    bgm_volume: float
    mix_mode: str
    original_volume: float
    platform: str
    animate_overlays: bool
    text_anim: str
    sub_anim: str
    anim_speed: str
    progress_bar: bool
    basket_cta: str
    reaction_icons: bool
    look: str
    watermark: str
    logo_path: str
    logo_pos: str
    logo_scale: float
    end_card: str
    end_card_sub: str
    end_card_sec: float
    note: str
    product_name: str


_CACHE_REQUIRED = ("stem", "width", "height", "final_duration", "muxed_mp4", "display_script")


def empty_social_pack(product_name: str = "", cover_lines: list[str] | None = None) -> SocialPack:
    title = " ".join((cover_lines or [])[:2]).strip() or product_name or "รีวิวสินค้าเด็ด"
    return {
        "tiktok_caption": title[:220],
        "reels_caption": title[:260],
        "youtube_title": title[:90],
        "hashtags": ["#รีวิวสินค้า", "#ป้ายยา", "#ของดีบอกต่อ", "#TikTokป้ายยา"],
        "pinned_comment_cta": "ใครลองแล้วชอบรสไหน คอมเมนต์บอกกันหน่อยน้า!",
    }


def empty_vision_result(*, script: str = "", product_name: str = "") -> VisionResult:
    return {
        "product_name": product_name,
        "script": script,
        "cover_lines": [],
        "visual_callouts": [],
        "product_boxes": [],
        "social_pack": empty_social_pack(product_name),
        "variants": [],
        "chars": len(script),
        "estimated_seconds": 0.0,
        "model": "",
        "api_key_slot": -1,
        "frames_used": 0,
    }


def coerce_vision_result(data: dict[str, Any] | None) -> VisionResult:
    """Normalize a loosely-typed vision dict into VisionResult (fills missing keys)."""
    raw = data if isinstance(data, dict) else {}
    script = str(raw.get("script") or "").strip()
    product_name = str(raw.get("product_name") or "").strip()
    cover_lines = [str(x).strip() for x in (raw.get("cover_lines") or []) if str(x).strip()]
    callouts: list[VisualCallout] = []
    for item in raw.get("visual_callouts") or []:
        if not isinstance(item, dict):
            continue
        try:
            callouts.append({
                "start": float(item["start"]),
                "end": float(item["end"]),
                "text": str(item.get("text") or "").strip(),
            })
        except (KeyError, TypeError, ValueError):
            continue
    boxes: list[ProductBox] = []
    for item in raw.get("product_boxes") or []:
        if not isinstance(item, dict) or not isinstance(item.get("box"), list) or len(item["box"]) != 4:
            continue
        try:
            box = [float(v) for v in item["box"]]
        except (TypeError, ValueError):
            continue
        boxes.append({
            "kind": str(item.get("kind") or "product"),
            "label": str(item.get("label") or "product")[:40],
            "box": box,
        })
    sp_raw = raw.get("social_pack") if isinstance(raw.get("social_pack"), dict) else {}
    base_sp = empty_social_pack(product_name, cover_lines)
    social: SocialPack = {
        "tiktok_caption": str(sp_raw.get("tiktok_caption") or base_sp["tiktok_caption"])[:220],
        "reels_caption": str(sp_raw.get("reels_caption") or base_sp["reels_caption"])[:260],
        "youtube_title": str(sp_raw.get("youtube_title") or base_sp["youtube_title"])[:90],
        "hashtags": [str(h) for h in (sp_raw.get("hashtags") or base_sp["hashtags"]) if str(h).strip()][:8],
        "pinned_comment_cta": str(sp_raw.get("pinned_comment_cta") or base_sp["pinned_comment_cta"])[:180],
    }
    variants: list[VisionVariant] = []
    for item in raw.get("variants") or []:
        if not isinstance(item, dict):
            continue
        v_script = str(item.get("script") or "").strip()
        if not v_script:
            continue
        variants.append({
            "label": str(item.get("label") or "A"),
            "angle": str(item.get("angle") or "Hook")[:48],
            "script": v_script,
            "cover_lines": [str(x).strip() for x in (item.get("cover_lines") or cover_lines) if str(x).strip()],
            "visual_callouts": callouts if not item.get("visual_callouts") else [
                {"start": float(c["start"]), "end": float(c["end"]), "text": str(c.get("text") or "")}
                for c in item["visual_callouts"] if isinstance(c, dict) and "start" in c and "end" in c
            ],
        })
    return {
        "product_name": product_name,
        "script": script,
        "cover_lines": cover_lines,
        "visual_callouts": callouts,
        "product_boxes": boxes,
        "social_pack": social,
        "variants": variants,
        "chars": int(raw.get("chars") or len(script)),
        "estimated_seconds": float(raw.get("estimated_seconds") or 0.0),
        "model": str(raw.get("model") or ""),
        "api_key_slot": int(raw.get("api_key_slot") if raw.get("api_key_slot") is not None else -1),
        "frames_used": int(raw.get("frames_used") or 0),
    }


def coerce_subtitle_cue(item: dict[str, Any]) -> SubtitleCue:
    cue: SubtitleCue = {
        "text": str(item.get("text") or ""),
        "start": float(item["start"]),
        "end": float(item["end"]),
    }
    if isinstance(item.get("words"), list):
        words: list[CueWord] = []
        for w in item["words"]:
            if not isinstance(w, dict):
                continue
            word: CueWord = {
                "text": str(w.get("text") or ""),
                "start": float(w["start"]),
                "end": float(w["end"]),
            }
            if "phrase" in w:
                word["phrase"] = str(w.get("phrase") or "")
            words.append(word)
        cue["words"] = words
    if item.get("secondary_text"):
        cue["secondary_text"] = str(item["secondary_text"])
    return cue


def validate_cache_state(data: dict[str, Any], *, source: str = "state.json") -> CacheStateV1:
    """Ensure cache state has required keys for restyle/patch; migrate legacy payloads."""
    if not isinstance(data, dict):
        raise ValueError(f"Invalid {source}: expected JSON object")
    missing = [k for k in _CACHE_REQUIRED if k not in data or data[k] in (None, "")]
    if missing:
        raise ValueError(f"Invalid {source}: missing required fields {missing}")
    try:
        width = int(data["width"])
        height = int(data["height"])
        final_duration = float(data["final_duration"])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {source}: width/height/final_duration must be numeric ({exc})") from exc
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid {source}: canvas dimensions must be positive")
    if final_duration <= 0:
        raise ValueError(f"Invalid {source}: final_duration must be > 0")

    out: dict[str, Any] = dict(data)
    schema = str(out.get("schema") or "").strip()
    if schema and schema != CACHE_STATE_SCHEMA:
        # Future schemas can branch here; for now only v1 is supported.
        if not schema.startswith("sj88.autocute.cache_state."):
            raise ValueError(f"Invalid {source}: unsupported schema {schema!r}")
    out["schema"] = CACHE_STATE_SCHEMA
    out["stem"] = str(out["stem"])
    out["width"] = width
    out["height"] = height
    out["final_duration"] = final_duration
    out["muxed_mp4"] = str(out["muxed_mp4"])
    out["display_script"] = str(out["display_script"])
    out.setdefault("tts_script", out["display_script"])
    out.setdefault("opening_frames", [])
    out.setdefault("anchors", [])
    out.setdefault("cover_lines", [])
    out.setdefault("visual_callouts", [])
    out.setdefault("product_boxes", [])
    out.setdefault("platform", "clean")
    return out  # type: ignore[return-value]


def load_cache_state(path: Path) -> CacheStateV1:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_cache_state(raw, source=str(Path(path).name))


def dump_cache_state(state: dict[str, Any], path: Path) -> CacheStateV1:
    """Stamp schema version, validate, and write cache state.json."""
    payload = dict(state)
    payload["schema"] = CACHE_STATE_SCHEMA
    validated = validate_cache_state(payload, source=Path(path).name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(validated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return validated


def validate_timeline(data: dict[str, Any], *, source: str = "timeline.json") -> TimelineDocument:
    if not isinstance(data, dict):
        raise ValueError(f"Invalid {source}: expected JSON object")
    schema = str(data.get("schema") or "").strip()
    if schema and schema != TIMELINE_SCHEMA:
        if not schema.startswith("sj88.autocute.timeline."):
            raise ValueError(f"Invalid {source}: unsupported schema {schema!r}")
    out = dict(data)
    out["schema"] = TIMELINE_SCHEMA
    if "canvas" in out and not isinstance(out["canvas"], dict):
        raise ValueError(f"Invalid {source}: canvas must be an object")
    if "script" in out and not isinstance(out["script"], dict):
        raise ValueError(f"Invalid {source}: script must be an object")
    return out  # type: ignore[return-value]


def stamp_manifest(manifest: dict[str, Any]) -> Manifest:
    out = dict(manifest)
    out.setdefault("schema", MANIFEST_SCHEMA)
    out.setdefault("errors", [])
    return out  # type: ignore[return-value]
