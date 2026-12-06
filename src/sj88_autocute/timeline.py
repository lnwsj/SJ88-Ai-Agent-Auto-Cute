"""Editable Storyboard/Timeline JSON (`*_timeline.json`) and Multi-Platform Export Matrix parser."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contracts import TIMELINE_SCHEMA, TimelineDocument, validate_timeline
from .platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES


def parse_export_matrix(raw: str | list[str] | None) -> list[dict[str, str]]:
    """Parse `--export-matrix` strings like `tiktok,reels,shorts` or `tiktok:9:16,reels:4:5,clean:1:1`."""
    if not raw:
        return []
    tokens = raw if isinstance(raw, list) else [t.strip() for t in str(raw).split(",") if t.strip()]
    targets: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for tok in tokens:
        t = tok.strip().lower()
        if not t:
            continue
        if ":" in t and t not in ASPECT_PRESETS:
            plat, _, asp = t.partition(":")
            plat = plat if plat in PLATFORM_PROFILES else "clean"
            asp = asp if (asp in ASPECT_PRESETS or asp == "source") else "9:16"
        elif t in ASPECT_PRESETS:
            plat, asp = "clean", t
        elif t in PLATFORM_PROFILES:
            plat, asp = t, "9:16"
        else:
            continue
        key = (plat, asp)
        if key not in seen:
            seen.add(key)
            tag = f"{plat}_{asp.replace(':', 'x')}" if asp != "9:16" else plat
            targets.append({"platform": plat, "aspect": asp, "suffix": tag})
    return targets


def export_timeline_json(
    path: Path,
    *,
    stem: str,
    source_video: str,
    width: int,
    height: int,
    duration: float,
    platform: str,
    aspect: str,
    display_script: str,
    tts_script: str,
    cut_segments: list[dict[str, Any]],
    cover: dict[str, Any],
    visual_callouts: list[dict[str, Any]],
    cues: list[dict[str, Any]],
    sfx_events: list[tuple[float, str]],
    audio: dict[str, Any],
    branding: dict[str, Any],
) -> str:
    """Write a clean, human- and AI-Agent-editable storyboard timeline JSON (`*_timeline.json`)."""
    payload: TimelineDocument = {
        "schema": TIMELINE_SCHEMA,
        "stem": stem,
        "source_video": source_video,
        "canvas": {"width": width, "height": height, "duration": round(float(duration), 3), "platform": platform, "aspect": aspect},
        "script": {"display": display_script, "tts": tts_script},
        "video_track": cut_segments,
        "cover": {
            "style": cover.get("style"),
            "duration_mode": cover.get("duration_mode", "intro_3s"),
            "duration_seconds": cover.get("duration_seconds", 3.0),
            "lines": cover.get("lines") or [],
            "custom": cover.get("custom"),
        },
        "visual_callouts": visual_callouts,  # type: ignore[typeddict-item]
        "subtitle_track": [
            {
                "start": round(float(c["start"]), 3),
                "end": round(float(c["end"]), 3),
                "text": c["text"],
                **({"secondary_text": c["secondary_text"]} if c.get("secondary_text") else {}),
            }
            for c in cues
        ],
        "sfx_track": [{"time": round(float(t), 3), "kind": k} for t, k in sfx_events],
        "audio": audio,
        "branding": branding,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(path)


def load_timeline_json(path: Path) -> TimelineDocument:
    """Load an edited `*_timeline.json` storyboard so `render --from-timeline` honors exact tweaks."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_timeline(data, source=Path(path).name)
