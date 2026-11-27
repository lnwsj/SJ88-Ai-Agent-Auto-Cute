"""Bilingual / karaoke / Hormozi kinetic ASS subtitle writer with keyword pop-highlighting."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..config import detect_thai_font

from .ass_common import (
    _ass_color, _ass_escape, _ass_time, _is_highlight_word, CaptionWidthFitter,
)
from .styles import (
    _detect_cue_icon, _rounded_rect_ass_path, _vector_icon_rows, SUBTITLE_STYLES,
)


def write_ass(
    cues: list[dict[str, Any]],
    path: Path,
    *,
    width: int,
    height: int,
    style_id: str = "karaoke",
    position_percent: int = 82,
    font_size: int = 0,
    font_family: str = "",
    font_ttf: Path | None = None,
    platform: str = "clean",
    animate: bool = True,
    text_anim: str = "slide_alt",
    anim_speed: str = "normal",
    highlight_keywords: str | list[str] | None = "auto",
    reaction_icons: bool = False,
) -> dict[str, Any]:
    from ..platform_safe import get_platform_profile
    from ..text_anim import build_animated_dialogues, normalize_text_anim

    eff_anim = "none" if not animate else normalize_text_anim(text_anim, fallback="slide_alt")

    st = SUBTITLE_STYLES.get(style_id, SUBTITLE_STYLES["yellow_pop"])
    prof = get_platform_profile(platform)
    if font_size > 0:
        resolved_size = max(18, min(180, int(font_size)))
    else:
        base_size = int(round(min(width, height) * 0.095))
        resolved_size = max(24, min(180, base_size + int(st.get("size", 0))))

    if not font_family:
        font_family, _, detected_ttf = detect_thai_font()
        font_ttf = font_ttf or detected_ttf

    scaled_ol = max(int(st["ol"]), round(resolved_size * 0.058))
    scaled_sh = max(int(st["sh"]), round(resolved_size * 0.022)) if st["sh"] > 0 else 0

    y = int(round(height * max(5, min(95, position_percent)) / 100))
    fitter = CaptionWidthFitter(
        width, height, font_ttf, resolved_size,
        outline=scaled_ol, shadow=scaled_sh,
        left_margin_ratio=float(prof["sub_left_margin_ratio"]),
        right_margin_ratio=float(prof["sub_right_margin_ratio"]),
    )

    # Keyword pop-highlight setup (`off` disables; `auto` or list enables vibrant accent emphasis)
    hl_enabled = bool(highlight_keywords) and str(highlight_keywords).strip().lower() not in {"off", "none", "false"}
    extra_kw: set[str] = set()
    if isinstance(highlight_keywords, list):
        extra_kw = {str(k).strip().lower() for k in highlight_keywords if str(k).strip()}
    elif isinstance(highlight_keywords, str) and highlight_keywords.strip().lower() not in {"auto", "on", "true", "off", "none", "false"}:
        extra_kw = {k.strip().lower() for k in highlight_keywords.split(",") if k.strip()}
    hl_hex = "#FF4D4D" if style_id in {"karaoke", "yellow_pop", "orange_sale"} else "#FFE84D"
    hl_ass = _ass_color(hl_hex)
    base_ass = _ass_color(st["text"])

    rows = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: Default,"
        f"{font_family},{resolved_size},{_ass_color(st['text'])},{_ass_color(st.get('second', st['text']))},"
        f"{_ass_color(st['outline'])},{_ass_color(st['back'], st['back_a'])},"
        f"{st.get('bold', 1)},0,0,0,100,100,0,0,{3 if st.get('box') else 1},{scaled_ol},{scaled_sh},5,20,20,0,1",
        "",
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]

    has_bilingual = any(bool(c.get("secondary_text")) for c in cues)
    sec_size = max(24, round(resolved_size * 0.50))
    sec_fitter = CaptionWidthFitter(
        width, height, font_ttf, sec_size,
        outline=3, shadow=1,
        left_margin_ratio=float(prof["sub_left_margin_ratio"]),
        right_margin_ratio=float(prof["sub_right_margin_ratio"]),
    ) if has_bilingual else None
    primary_y = (y - round(sec_size * 0.56)) if has_bilingual else y
    highlighted_words_count = 0
    is_active_pill = bool(st.get("active_pill"))
    is_word_bounce = bool(st.get("word_bounce"))
    icons_drawn = 0

    for cue_idx, cue in enumerate(cues):
        words_list = cue.get("words") or []
        line_x, line_y, fit_tags = fitter.fit(cue["text"], primary_y)
        fitted_fs_m = re.search(r"\\fs(\d+)", fit_tags)
        fitted_fs = int(fitted_fs_m.group(1)) if fitted_fs_m else resolved_size
        cue_start = float(cue["start"])
        cue_end = float(cue["end"])

        # Hormozi Active-Word Pop Pill / CapCut Word-Bounce mode (word-by-word kinetic spotlight!)
        if (is_active_pill or is_word_bounce) and words_list:
            tokens_render = [(((" " if (i and w.get("phrase")) else "") + w["text"]), w) for i, w in enumerate(words_list)]
            full_str = "".join(t for t, _ in tokens_render)
            total_w = max(1.0, fitter._measure(full_str, fitted_fs))
            left_edge = line_x - total_w / 2.0
            prefix_acc = ""
            # Count highlighted keywords once per cue
            for _, w in tokens_render:
                if hl_enabled and _is_highlight_word(w["text"], extra_kw):
                    highlighted_words_count += 1

            for wi, (tok_str, w) in enumerate(tokens_render):
                w_start = cue_start if wi == 0 else max(cue_start, float(w["start"]))
                w_end = cue_end if wi == len(tokens_render) - 1 else min(cue_end, max(w_start + 0.04, float(words_list[wi + 1]["start"])))
                t0_w, t1_w = _ass_time(w_start), _ass_time(w_end)

                is_kw = hl_enabled and _is_highlight_word(w["text"], extra_kw)
                # Measure width with slight calibration to match libass Bai Jamjuree rendering tightly
                cal = 0.88
                lead_space = " " if tok_str.startswith(" ") else ""
                pre_w = (fitter._measure(prefix_acc + lead_space, fitted_fs) * cal) if (prefix_acc or lead_space) else 0.0
                word_w = max(24.0, (fitter._measure(prefix_acc + tok_str, fitted_fs) * cal) - pre_w)
                eff_left = line_x - (total_w * cal) / 2.0
                prefix_acc += tok_str

                if is_active_pill:
                    pad_x = max(12, round(fitted_fs * 0.14))
                    pad_y = max(6, round(fitted_fs * 0.09))
                    pill_w = max(44, int(round(word_w + 2 * pad_x)))
                    pill_h = max(38, int(round(fitted_fs * 1.04 + 2 * pad_y)))
                    px = int(round(eff_left + pre_w - pad_x))
                    py = int(round(line_y - pill_h / 2.0))
                    pill_color = "#E11D48" if is_kw else "#FF5E1A"
                    pill_path = _rounded_rect_ass_path(pill_w, pill_h, min(26, pill_h // 3))
                    rows.append(
                        f"Dialogue: 0,{t0_w},{t1_w},Default,,0,0,0,,"
                        rf"{{\an7\pos({px},{py})\bord3\shad2\1c{_ass_color(pill_color)}\3c&H111111&"
                        rf"\fscx92\fscy92\t(0,80,\fscx100\fscy100)\p1}}{pill_path}"
                    )

                # Build full line with ONLY active word popping to 116% scale & accent color!
                pieces_w: list[str] = []
                for j, (t_j, w_j) in enumerate(tokens_render):
                    esc_j = _ass_escape(t_j)
                    if j == wi:
                        act_col = _ass_color("#FFE84D") if (is_active_pill and not is_kw) else (
                            _ass_color("#FFFFFF") if is_active_pill else (_ass_color("#FF4D4D") if is_kw else _ass_color("#FFE84D"))
                        )
                        pieces_w.append(
                            rf"{{\1c{act_col}\fscx116\fscy116\t(0,95,\fscx100\fscy100)}}{esc_j}{{\1c{base_ass}\fscx100\fscy100}}"
                        )
                    else:
                        if hl_enabled and _is_highlight_word(w_j["text"], extra_kw):
                            pieces_w.append(rf"{{\1c{_ass_color('#FFE84D')}}}{esc_j}{{\1c{base_ass}}}")
                        else:
                            pieces_w.append(esc_j)

                # Clean anchored phrase with subtle pop on cue entry so eyes stay locked comfortably
                cue_pop = r"\fscy92\t(0,75,\fscy100)" if (animate and wi == 0) else ""
                rows.append(
                    f"Dialogue: 1,{t0_w},{t1_w},Default,,0,0,0,,"
                    rf"{{\an5\pos({line_x},{line_y}){fit_tags}{cue_pop}}}{''.join(pieces_w)}"
                )
        else:
            static_pieces: list[str] = []
            if hl_enabled and words_list:
                for i, w in enumerate(words_list):
                    if i and w.get("phrase"):
                        static_pieces.append(" ")
                    esc = _ass_escape(w["text"])
                    if _is_highlight_word(w["text"], extra_kw):
                        static_pieces.append(rf"{{\1c{hl_ass}}}{esc}{{\1c{base_ass}}}")
                    else:
                        static_pieces.append(esc)
                exit_text = "".join(static_pieces)
            else:
                exit_text = _ass_escape(cue["text"])

            if st.get("kf") and words_list:
                pieces: list[str] = []
                for i, w in enumerate(words_list):
                    cs = max(1, int(round((w["end"] - w["start"]) * 100)))
                    if i and w.get("phrase"):
                        pieces.append(" ")
                    esc = _ass_escape(w["text"])
                    if hl_enabled and _is_highlight_word(w["text"], extra_kw):
                        highlighted_words_count += 1
                        pieces.append(rf"{{\kf{cs}\1c{hl_ass}}}{esc}{{\1c{base_ass}}}")
                    else:
                        pieces.append(rf"{{\kf{cs}}}{esc}")
                enter_text = "".join(pieces)
            elif hl_enabled and words_list:
                for w in words_list:
                    if _is_highlight_word(w["text"], extra_kw):
                        highlighted_words_count += 1
                enter_text = exit_text
            else:
                enter_text = exit_text

            rows.extend(build_animated_dialogues(
                layer=0,
                start=cue_start,
                end=cue_end,
                x=line_x,
                y=line_y,
                align=5,
                width=width,
                height=height,
                base_tags=fit_tags,
                enter_text=enter_text,
                exit_text=exit_text,
                preset=eff_anim,
                role="subtitle",
                item_index=cue_idx,
                speed=anim_speed,
                is_shape=False,
            ))

        # Optional vector reaction badge floating cleanly beside keyword cues
        if reaction_icons or is_active_pill or is_word_bounce:
            icon_hit = _detect_cue_icon(cue["text"])
            if icon_hit is not None:
                i_kind, ic1, ic2 = icon_hit
                line_w = fitter._measure(cue["text"], fitted_fs)
                ix = min(width - 96, int(round(line_x + line_w / 2.0 + 36)))
                iy = max(120, line_y - round(fitted_fs * 0.52))
                rows.extend(_vector_icon_rows(i_kind, ic1, ic2, ix, iy, cue_start, cue_end, scale=fitted_fs / 85.0))
                icons_drawn += 1

        sec_text = str(cue.get("secondary_text") or "").strip()
        if sec_text and sec_fitter is not None:
            sx, sy, s_fit = sec_fitter.fit(sec_text, line_y + round(resolved_size * 0.80))
            sec_esc = _ass_escape(sec_text)
            sec_anim = "slide_up" if (is_active_pill or is_word_bounce) else eff_anim
            rows.extend(build_animated_dialogues(
                layer=1,
                start=cue_start,
                end=cue_end,
                x=sx,
                y=sy,
                align=5,
                width=width,
                height=height,
                base_tags=rf"{s_fit}\b1\bord3.2\shad1\1c&HFFFFFF&\3c&H101010&",
                enter_text=sec_esc,
                exit_text=sec_esc,
                preset=sec_anim,
                role="subtitle",
                item_index=cue_idx,
                speed=anim_speed,
                is_shape=False,
            ))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return {
        "font": font_family,
        "font_size": resolved_size,
        "style": style_id,
        "platform": platform,
        "position_percent": position_percent,
        "bilingual": has_bilingual,
        "highlighted_keywords": highlighted_words_count,
        "reaction_icons": icons_drawn,
        "text_anim": eff_anim,
        "anim_speed": anim_speed,
        "cues": len(cues),
    }
