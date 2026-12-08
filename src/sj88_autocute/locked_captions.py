"""Word-wrapped bilingual captions for a finished, picture-locked voice track."""

from __future__ import annotations

from itertools import combinations
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import subprocess
import unicodedata

from .platform_safe import get_platform_profile
from .subtitles import CaptionWidthFitter, _ass_escape, _ass_time, detect_thai_font, write_ass as base_ass


@lru_cache(maxsize=8)
def _rendered_scales(family, font_path):
    """Calibrate nominal TTF widths against the same libass font resolver used for burning."""
    from PIL import Image

    samples = ("แสงสีทองอยู่ในพวงใกล้ต้นไม้", "กลางแจ้งเห็นเม็ดกลมชัด", "Bright golden lights", "Tap the basket below")
    measure = CaptionWidthFitter(2048, 192, font_path, 70, outline=0, shadow=0)
    with TemporaryDirectory() as scratch:
        path = Path(scratch) / "calibration.ass"
        base_ass(
            [],
            path,
            width=2048,
            height=192,
            font_family=family,
            font_ttf=font_path,
            font_size=70,
            animate=False,
        )
        with path.open("a", encoding="utf8") as file:
            for i, sample in enumerate(samples):
                tags = r"{\an7\pos(12,6)\fs70\bord0\shad0\b1\1c&HFFFFFF&}"
                file.write(f"Dialogue: 0,{_ass_time(i)},{_ass_time(i + 1)},Default,,0,0,0,,{tags}{sample}\n")
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=s=2048x192:r=1",
                "-vf",
                "ass=calibration.ass",
                "-frames:v",
                str(len(samples)),
                "-threads",
                "1",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "-",
            ],
            cwd=scratch,
        )
    pixels = 2048 * 192
    factors = []
    for i, sample in enumerate(samples):
        mask = Image.frombytes("L", (2048, 192), data[i * pixels : (i + 1) * pixels]).point(
            lambda p: 255 if p > 96 else 0
        )
        box = mask.getbbox()
        if not box:
            raise ValueError(f"libass did not render calibration sample for {family}")
        factors.append((box[2] - box[0]) / measure._measure(sample, 70))
    return tuple(max(group) * 1.12 for group in (factors[:2], factors[2:]))


class _RenderedFitter(CaptionWidthFitter):
    def __init__(self, *args, scale, **options):
        super().__init__(*args, **options)
        self.measured_scale = scale

    def _measure(self, text, size):
        return self.measured_scale * super()._measure(text, size)


def _boundaries(text, thai):
    boundaries = {match.end() for match in re.finditer(r"\s+", text)}
    if thai:
        try:
            from pythainlp.tokenize import word_tokenize
        except ImportError:
            pass
        else:
            cursor = 0
            for token in word_tokenize(text, engine="newmm", keep_whitespace=True):
                cursor += len(token)
                boundaries.add(cursor)
    return sorted(
        i
        for i in boundaries
        if 0 < i < len(text)
        and text[:i].strip()
        and text[i:].strip()
        and not (
            unicodedata.category(text[i]).startswith(("M", "P")) or text[i:].lstrip().startswith(("ๆ", "ฯ"))
        )
    )


def _layout(text, fitter, thai):
    """Choose balanced linguistic line breaks before scaling the requested font."""
    size = fitter.base_size
    text = text.strip()
    measured = {}

    def width(line):
        if line not in measured:
            measured[line] = fitter._measure(line, size)
        return measured[line]

    raw = width(text)

    def fitted(peak):
        return max(18, min(size, int(size * fitter.usable / max(peak, 1))))

    best = [text]
    single_size = fitted(raw)
    if single_size < 0.76 * size:
        boundaries = _boundaries(text, thai)
        # Short subtitles need at most two lines. Reserve a third for unusually long prose.
        for count in (2, 3):
            score = float("inf")
            best_at_count = []
            for cuts in combinations(boundaries, count - 1):
                marks = (0, *cuts, len(text))
                lines = [text[a:b].strip() for a, b in zip(marks, marks[1:])]
                lengths = [width(line) for line in lines]
                if not all(lines):
                    continue
                phrase_bonus = sum(
                    size * 0.16 for i in cuts if text[i - 1 : i].isspace() or text[i : i + 1].isspace()
                )
                penalty = max(lengths) + (max(lengths) - min(lengths)) * 0.15 - phrase_bonus
                if penalty < score:
                    score = penalty
                    best_at_count = lines
            if best_at_count:
                best = best_at_count
            if fitted(max(map(width, best))) >= 0.60 * size or not best_at_count:
                break
    widest = max(best, key=width)
    _, _, tags = fitter.fit(widest, fitter.height // 2)
    fs = int(re.search(r"\\fs(\d+)", tags)[1])
    return best, fs, tags


def write_ass(
    cues,
    path: Path,
    *,
    width,
    height,
    style_id="yellow_pop",
    position_percent=75,
    font_size=140,
    font_family="",
    font_ttf=None,
    platform="tiktok",
    animate=False,
):
    """Keep cue times and characters intact, including the two CTA subtitle cues."""
    if animate:
        raise ValueError("The picture-locked caption layout requires static timed cues")
    if not font_family:
        font_family, _, detected = detect_thai_font()
        font_ttf = font_ttf or detected
    profile = get_platform_profile(platform)
    size = max(18, min(180, int(font_size)))
    sec_size = max(24, round(size * 0.5))
    common = dict(
        left_margin_ratio=profile["sub_left_margin_ratio"],
        right_margin_ratio=profile["sub_right_margin_ratio"],
    )
    thai_scale, english_scale = _rendered_scales(font_family, font_ttf)
    main = _RenderedFitter(
        width,
        height,
        font_ttf,
        size,
        outline=max(5, round(size * 0.058)),
        shadow=3,
        scale=thai_scale,
        **common,
    )
    second = _RenderedFitter(
        width, height, font_ttf, sec_size, outline=3, shadow=1, scale=english_scale, **common
    )
    safe_end = min([y0 for _, _, y0, _, y1 in profile["hud_boxes"] if y1 >= 1] or [0.96])
    bottom = round(height * min(position_percent / 100 + 0.045, safe_end - 0.012))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as scratch:
        tmp = Path(scratch) / "layout.ass"
        meta = base_ass(
            [],
            tmp,
            width=width,
            height=height,
            style_id=style_id,
            position_percent=position_percent,
            font_size=size,
            font_family=font_family,
            font_ttf=font_ttf,
            animate=False,
            platform=platform,
        )
        rows = tmp.read_text(encoding="utf-8").splitlines()
        measurements = []
        for cue in cues:
            thai, fs, tags = _layout(cue["text"], main, True)
            english, es, etags = _layout(cue["secondary_text"], second, False)
            # ASS bottom anchoring reserves a full line box for every English line,
            # independent of which English characters happen to have descenders.
            thai_y = bottom - round(len(english) * es * 1.13 + height * 0.009)
            t0, t1 = _ass_time(cue["start"]), _ass_time(cue["end"])
            layers = [
                (0, thai, main.center_x, thai_y, tags),
                (1, english, second.center_x, bottom, etags + r"\b1\bord3.2\shad1\1c&HFFFFFF&\3c&H101010&"),
            ]
            for layer, lines, x, y, style in layers:
                display = r"\N".join(_ass_escape(line) for line in lines)
                rows.append(
                    f"Dialogue: {layer},{t0},{t1},Default,,0,0,0,,"
                    + rf"{{\an2\pos({x},{y}){style}}}"
                    + display
                )
            measurements.append(
                dict(
                    thai_lines=thai,
                    english_lines=english,
                    thai_fs=fs,
                    english_fs=es,
                    thai_bottom=thai_y,
                    english_bottom=bottom,
                )
            )
        tmp.write_text("\n".join(rows) + "\n", encoding="utf-8")
        tmp.replace(path)
    return {
        **meta,
        "bilingual": True,
        "cues": len(cues),
        "layout": "picture-locked-balanced-lines-v1",
        "measurements": measurements,
    }
