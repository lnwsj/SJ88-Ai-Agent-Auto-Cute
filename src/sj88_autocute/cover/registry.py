"""Cover style registry (all 54 presets) and catalog listing."""
from __future__ import annotations

from .templates_classic import COVER_PRESETS
from .templates_signature import _SIGNATURE_TEMPLATES
from .templates_v5 import _V5_TEMPLATES


_V5_RENDER_TEMPLATES = {**_V5_TEMPLATES, **_SIGNATURE_TEMPLATES}


ALL_COVER_STYLES = {**COVER_PRESETS, **_V5_RENDER_TEMPLATES}


def list_cover_styles() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for style_id, spec in ALL_COVER_STYLES.items():
        cat = spec.get("category") or ("classic" if style_id in COVER_PRESETS else "v5")
        out.append({"id": style_id, "name": spec["name"], "category": cat})
    return out
