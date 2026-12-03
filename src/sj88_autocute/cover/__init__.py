"""Opening cover templates (55 Voice8 V5/Signature presets), face-aware placement, and visual callouts.

Ported from Voice8 `app/product_cover.py` and `app/cover_face_placement.py` with zero FastAPI dependencies,
plus a clean top-zone visual callout badge renderer (`add_visual_callouts`) for "เติมตัวหนังสือตามภาพ".
"""

from .templates_classic import (
    REVIEW_STYLE, COVER_PRESETS, _REVIEW_FONT_SIZES, _REVIEW_OUTLINES, _REVIEW_CENTERS,
    _REVIEW_TEXT_WIDTHS, _REVIEW_PILL_TEXT_WIDTH, _CLASSIC_GRAPHICS,
)
from .shapes import (
    _box, _spark, _soft_box, _template, _pastel, _slanted_band, _ticket_band, _pill_band,
    _multicolor, _signature_cover,
)
from .templates_v5 import _V5_TEMPLATES
from .templates_signature import _SIGNATURE_TEMPLATES
from .registry import _V5_RENDER_TEMPLATES, ALL_COVER_STYLES, list_cover_styles
from .layout import (
    clean_cover_lines, choose_adaptive_cover_layout, detect_face_safe_position,
    choose_callout_top_percent, resolve_cover_duration, sanitize_cover_custom,
)
from .ass_common import _text_width_em, _ass_color, _ass_time, _selected_cover_top
from .geometry import _rect_overlap, _rect_iou
from .detection import detect_faces_3dir, detect_salient_product_boxes
from .cover_ass import append_opening_cover_ass, render_cover_preview_jpg
from .overlays import (
    append_watermark_ass, append_visual_callouts_ass, append_progress_bar_ass,
    append_basket_cta_ass,
)
from .product_fx import PRODUCT_FX_KINDS, anchor_time, append_product_fx_ass, fx_view_for_output, normalize_fx_events
from .censor import append_censor_ass, build_loupe_png, censor_runs, overlay_censor_loupe
from .tracker import map_to_output, track_seeds

__all__ = [
    "REVIEW_STYLE",
    "COVER_PRESETS",
    "_REVIEW_FONT_SIZES",
    "_REVIEW_OUTLINES",
    "_REVIEW_CENTERS",
    "_REVIEW_TEXT_WIDTHS",
    "_REVIEW_PILL_TEXT_WIDTH",
    "_box",
    "_spark",
    "_soft_box",
    "_template",
    "_pastel",
    "_slanted_band",
    "_ticket_band",
    "_pill_band",
    "_multicolor",
    "_signature_cover",
    "_V5_TEMPLATES",
    "_SIGNATURE_TEMPLATES",
    "_V5_RENDER_TEMPLATES",
    "ALL_COVER_STYLES",
    "_CLASSIC_GRAPHICS",
    "list_cover_styles",
    "clean_cover_lines",
    "_text_width_em",
    "_ass_color",
    "_ass_time",
    "_selected_cover_top",
    "_rect_overlap",
    "_rect_iou",
    "detect_faces_3dir",
    "detect_salient_product_boxes",
    "choose_adaptive_cover_layout",
    "detect_face_safe_position",
    "choose_callout_top_percent",
    "resolve_cover_duration",
    "sanitize_cover_custom",
    "append_opening_cover_ass",
    "append_watermark_ass",
    "render_cover_preview_jpg",
    "append_visual_callouts_ass",
    "append_progress_bar_ass",
    "append_basket_cta_ass",
    "PRODUCT_FX_KINDS",
    "anchor_time",
    "append_product_fx_ass",
    "fx_view_for_output",
    "normalize_fx_events",
    "append_censor_ass",
    "build_loupe_png",
    "censor_runs",
    "overlay_censor_loupe",
    "map_to_output",
    "track_seeds",
]
