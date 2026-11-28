"""Kinetic ASS text & shape enter/exit animation engine for SJ88 AutoCute.

Supports pixel-locked enter + hold + exit trajectories for opening covers (including
multi-line staggered entrance with synchronized background ribbons/tickets), visual
callout pills, WordSub/bilingual subtitles, and CTA end-cards.

Because libass allows only one `\\move(...)` tag per `Dialogue:` event, every moving
element is emitted cleanly as two abutting events sharing the exact same centisecond
boundary (`exit_start`):
  1. Phase 1 (`start` -> `exit_start`): enters from `(x + dx_in, y + dy_in)` -> `(x, y)`
     and holds rock-solid at `(x, y)` until `exit_start`.
  2. Phase 2 (`exit_start` -> `end`): glides smoothly from `(x, y)` -> `(x + dx_out, y + dy_out)`
     with matching fade/shear/scale exit tags — zero frame gap and zero double-draw!
"""
from __future__ import annotations

from typing import Any

TEXT_ANIM_PRESETS: dict[str, dict[str, Any]] = {
    "slide_alt": {
        "name": "วิ่งสลับซ้าย-ขวา (Stagger)",
        "description": "บรรทัดสลับวิ่งเข้าจากซ้ายและขวาไล่จังหวะ แล้ววิ่งแยกออกนุ่มนวล",
    },
    "slide_lr": {
        "name": "วิ่งเข้าซ้าย-ออกขวา",
        "description": "ตัวหนังสือและป้ายวิ่งเข้าจากขอบซ้าย หยุดอ่านชัด แล้วพุ่งออกขอบขวา",
    },
    "slide_rl": {
        "name": "วิ่งเข้าขวา-ออกซ้าย",
        "description": "ตัวหนังสือและป้ายวิ่งเข้าจากขอบขวา หยุดอ่านชัด แล้วพุ่งออกขอบซ้าย",
    },
    "whip_pan": {
        "name": "วิปสปีด (เฉียงเร็วสะใจ)",
        "description": "พุ่งเข้า-ออกเร็วพร้อมเอียงสปีด (\\fax) สไตล์ CapCut / TikTok ขายของ",
    },
    "slide_up": {
        "name": "ลอยขึ้นเข้า-ออก",
        "description": "สไลด์ลอยขึ้นจากด้านล่างพร้อมเฟด แล้วลอยออกด้านบนนุ่มนวล",
    },
    "drop_in": {
        "name": "ร่วงลงจากบน-ดีดกลับ",
        "description": "ร่วงลงมาจากด้านบน หยุดชัด แล้วพุ่งดีดกลับขึ้นด้านบน",
    },
    "zoom_pop": {
        "name": "เด้งสปริงเข้า-หดออก",
        "description": "เด้งสปริง 55% -> 108% -> 100% ตอนเข้า และหดพุ่งออกตอนจบ",
    },
    "pop": {
        "name": "เด้งนุ่ม (คลาสสิก)",
        "description": "ขยายเล็กน้อย 88% -> 100% พร้อมเฟดเข้าออกโดยไม่เลื่อนตำแหน่ง",
    },
    "blur_zoom": {
        "name": "เบลอโฟกัสเข้า-เบลอหดออก (Focus Pull)",
        "description": "เข้าแบบเบลอคูณ 124% แล้วโฟกัสชัด 100% ออกแบบเบลอหด 64% สไตล์ซีนีม่า",
    },
    "bounce_drop": {
        "name": "ตกลงมาเด้งดึ๋ง-เด้งออก (Squash & Stretch)",
        "description": "ร่วงลงจากบนแล้วยืบ-ยืดเด้งตอนแตะพื้น ออกด้วยการยืดตัวเด้งขึ้น สไตล์การ์ตูน",
    },
    "flip_in": {
        "name": "พลิกเข้า-พลิกออก (3D Flip)",
        "description": "พลิกเข้าแบบ 3 มิติจากด้านข้าง แล้วพลิกออกอีกด้าน",
    },
    "none": {
        "name": "นิ่งสนิท",
        "description": "แสดงนิ่งไม่มีอนิเมชั่น (เหมาะกับภาพนิ่งหรือพรีวิวปก)",
    },
}

ANIM_SPEED_SCALES: dict[str, float] = {
    "fast": 0.72,
    "normal": 1.0,
    "smooth": 1.35,
}


def normalize_text_anim(value: str | None, *, fallback: str = "slide_alt") -> str:
    key = str(value or "").strip().lower()
    if not key:
        return fallback
    if key in TEXT_ANIM_PRESETS:
        return key
    return fallback


def _speed_mult(speed: str | None) -> float:
    return ANIM_SPEED_SCALES.get(str(speed or "normal").strip().lower(), 1.0)


def _ass_time_from_cs(cs: int) -> str:
    ticks = max(0, int(cs))
    hours, rem = divmod(ticks, 360_000)
    minutes, rem = divmod(rem, 6_000)
    secs, centiseconds = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"


def build_animated_dialogues(
    *,
    layer: int,
    start: float,
    end: float,
    x: int,
    y: int,
    align: int,
    width: int,
    height: int,
    base_tags: str,
    enter_text: str,
    exit_text: str | None = None,
    preset: str = "slide_alt",
    role: str = "cover",
    item_index: int = 0,
    speed: str = "normal",
    is_shape: bool = False,
    allow_enter: bool = True,
    allow_exit: bool = True,
) -> list[str]:
    """Return 1 or 2 ASS `Dialogue:` lines implementing enter + hold + exit motion.

    Parameters
    ----------
    role:
        ``"cover"``, ``"callout"``, ``"subtitle"``, or ``"cta"``. Controls travel
        distance, stagger delay, and snappy duration budgets.
    item_index:
        0-based line/item index used by ``slide_alt`` for alternating left/right
        entrance and staggered timing on multi-line covers.
    is_shape:
        True for ``\\p1`` vector shape drawings (omits font shear/scale overshoot
        that can distort ``\\an7`` vector polygons while preserving exact ``\\move``
        translation lockstep with text!).
    """
    start_cs = max(0, int(round(float(start) * 100)))
    end_cs = max(start_cs + 2, int(round(float(end) * 100)))
    dur_cs = end_cs - start_cs

    mode = normalize_text_anim(preset, fallback="slide_alt")
    sm = _speed_mult(speed)
    out_body = enter_text if exit_text is None else exit_text

    # Role-tuned timing & travel budgets (in centiseconds & pixels)
    if role == "subtitle":
        base_in_cs = round(16 * sm)
        base_out_cs = round(13 * sm)
        stagger_cs = 0
        exit_stagger_cs = 0
        hx = max(120, int(round(width * 0.36)))
        vy = max(36, int(round(height * 0.055)))
    elif role == "callout":
        base_in_cs = round(28 * sm)
        base_out_cs = round(34 * sm)
        stagger_cs = 0
        exit_stagger_cs = 0
        hx = max(280, int(round(width * 1.10)))
        vy = max(70, int(round(height * 0.16)))
    elif role == "cta":
        base_in_cs = round(30 * sm)
        base_out_cs = round(34 * sm)
        stagger_cs = round(8 * sm) * max(0, item_index)
        exit_stagger_cs = 0
        hx = max(280, int(round(width * 1.10)))
        vy = max(70, int(round(height * 0.16)))
    else:  # cover — bold, unmistakable fly-in AND staggered fly-all-the-way-out!
        base_in_cs = round(30 * sm)
        base_out_cs = round(42 * sm)
        is_staggered = mode in {"slide_alt", "whip_pan", "slide_lr", "slide_rl", "drop_in", "blur_zoom", "bounce_drop", "flip_in"}
        stagger_cs = round(7 * sm) * max(0, item_index) if is_staggered else 0
        exit_stagger_cs = round(6 * sm) * max(0, item_index) if is_staggered else 0
        hx = max(300, int(round(width * 1.18)))
        vy = max(110, int(round(height * 0.28)))

    if mode == "whip_pan":
        base_in_cs = max(10, round(base_in_cs * 0.78))
        base_out_cs = max(10, round(base_out_cs * 0.78))

    # Static / legacy pop modes emit a single Dialogue line
    if mode == "none":
        t0, t1 = _ass_time_from_cs(start_cs), _ass_time_from_cs(end_cs)
        return [f"Dialogue: {layer},{t0},{t1},Default,,0,0,0,,{{\\an{align}\\pos({x},{y}){base_tags}}}{enter_text}"]

    if mode == "pop":
        t0, t1 = _ass_time_from_cs(start_cs), _ass_time_from_cs(end_cs)
        fad_in = 140 if allow_enter else 0
        fad_out = 220 if allow_exit else 0
        if role == "subtitle":
            extra = r"\fscy90\t(0,85,\fscy100)" if allow_enter else ""
        elif is_shape or not allow_enter:
            extra = rf"\fad({fad_in},{fad_out})" if (fad_in or fad_out) else ""
        else:
            extra = rf"\fad({fad_in},{fad_out})\fscx88\fscy88\t(0,170,\fscx100\fscy100)"
        return [f"Dialogue: {layer},{t0},{t1},Default,,0,0,0,,{{\\an{align}\\pos({x},{y}){base_tags}{extra}}}{enter_text}"]

    # Staggered start & staggered exit clamped safely so short clips still have ample hold time
    eff_start_cs = (min(end_cs - 10, start_cs + stagger_cs) if (allow_enter and dur_cs > 45) else start_cs)
    eff_end_cs = max(eff_start_cs + 12, end_cs - exit_stagger_cs) if (allow_exit and dur_cs > 90) else end_cs
    eff_dur_cs = max(4, eff_end_cs - eff_start_cs)
    in_cs = max(6, min(base_in_cs, int(eff_dur_cs * 0.30))) if allow_enter else 0
    out_cs = max(6, min(base_out_cs, int(eff_dur_cs * 0.28))) if allow_exit else 0
    if allow_exit and eff_dur_cs < 24:
        # Very brief cue: shorten enter/exit proportionally so >= 45% stays rock-solid
        if allow_enter:
            in_cs = max(4, int(eff_dur_cs * 0.28))
        out_cs = max(4, int(eff_dur_cs * 0.24))

    exit_cs = (eff_end_cs - out_cs) if (allow_exit and out_cs > 0 and eff_end_cs - out_cs > eff_start_cs + in_cs) else eff_end_cs
    in_ms = in_cs * 10
    out_ms = out_cs * 10
    # Keep cover/callout/CTA crisp & opaque while physically flying off-screen (only subtle tail fade!)
    if role == "subtitle":
        fade_in_ms = min(in_ms, 85) if allow_enter else 0
        fade_out_ms = min(out_ms, 95)
    elif mode in {"zoom_pop", "blur_zoom"}:
        fade_in_ms = min(in_ms, 130) if allow_enter else 0
        fade_out_ms = min(out_ms, 150)
    elif mode == "flip_in":
        fade_in_ms = min(in_ms, 170) if allow_enter else 0
        fade_out_ms = min(out_ms, 170)
    else:
        fade_in_ms = min(in_ms, 60) if allow_enter else 0
        fade_out_ms = min(out_ms, 55)

    # Resolve direction vector (dx_in, dy_in, dx_out, dy_out) + shear/zoom tags
    dx_in = dy_in = dx_out = dy_out = 0
    enter_fx = ""
    exit_fx = ""

    if mode == "slide_lr":
        dx_in, dx_out = -hx, hx
    elif mode == "slide_rl":
        dx_in, dx_out = hx, -hx
    elif mode == "slide_alt":
        if item_index % 2 == 0:
            dx_in, dx_out = -hx, hx
        else:
            dx_in, dx_out = hx, -hx
    elif mode == "whip_pan":
        sign = -1 if (item_index % 2 == 0) else 1
        dx_in, dx_out = sign * hx, -sign * hx
        if not is_shape:
            lean_in = f"{-0.22 * sign:.2f}"
            lean_out = f"{0.22 * sign:.2f}"
            enter_fx = rf"\fax{lean_in}\t(0,{in_ms},\fax0)"
            exit_fx = rf"\fax0\t(0,{out_ms},\fax{lean_out})"
    elif mode == "slide_up":
        dy_in = vy
        dy_out = -max(24, int(round(vy * 0.85)))
    elif mode == "drop_in":
        dy_in = -vy
        dy_out = -vy
    elif mode == "zoom_pop":
        if not is_shape:
            t_mid = max(40, int(in_ms * 0.65))
            enter_fx = rf"\fscx55\fscy55\t(0,{t_mid},\fscx108\fscy108)\t({t_mid},{in_ms},\fscx100\fscy100)"
            exit_fx = rf"\fscx100\fscy100\t(0,{out_ms},\fscx58\fscy58)"
        else:
            # Shapes stay clean with vertical settle + fade matching text pop
            dy_in = max(24, int(round(vy * 0.35)))
            dy_out = -max(24, int(round(vy * 0.35)))
    elif mode == "blur_zoom":
        # Focus pull: text (and its shape) soften into focus, then blur away while shrinking
        if not is_shape:
            enter_fx = rf"\fscx124\fscy124\blur16\t(0,{in_ms},\fscx100\fscy100\blur0)"
            exit_fx = rf"\blur0\t(0,{out_ms},\blur14\fscx64\fscy64)"
        else:
            enter_fx = rf"\blur10\t(0,{in_ms},\blur0)"
            exit_fx = rf"\blur0\t(0,{out_ms},\blur10)"
    elif mode == "bounce_drop":
        # Cartoon drop: shape + text fall together; the text squashes on landing and stretches as it leaps out
        dy_in = -vy
        dy_out = -vy
        if not is_shape:
            land = in_ms
            enter_fx = (
                rf"\t({land},{land + 80},\fscx124\fscy76)"
                rf"\t({land + 80},{land + 190},\fscx92\fscy112)"
                rf"\t({land + 190},{land + 260},\fscx100\fscy100)"
            )
            exit_fx = rf"\t(0,{min(out_ms, 120)},\fscx86\fscy120)"
    elif mode == "flip_in":
        # 3D flip around the vertical axis; shapes keep their place so text lands back on them
        if not is_shape:
            enter_fx = rf"\fry-92\t(0,{in_ms},\fry0)"
            exit_fx = rf"\fry0\t(0,{out_ms},\fry92)"

    has_move = any(v != 0 for v in (dx_in, dy_in, dx_out, dy_out))

    # Strip horizontal \clip(...) during horizontal sliding so text visibly glides from/to screen edge
    eff_base_tags = base_tags
    if dx_in != 0 or dx_out != 0:
        import re
        eff_base_tags = re.sub(r"\\clip\([^)]*\)", "", eff_base_tags)

    t_start = _ass_time_from_cs(eff_start_cs)
    t_exit = _ass_time_from_cs(exit_cs)
    t_end = _ass_time_from_cs(eff_end_cs)

    if has_move:
        p1_pos = rf"\move({x + dx_in},{y + dy_in},{x},{y},0,{in_ms})" if allow_enter else rf"\pos({x},{y})"
        p2_pos = rf"\move({x},{y},{x + dx_out},{y + dy_out},0,{out_ms})"
    else:
        p1_pos = rf"\pos({x},{y})"
        p2_pos = rf"\pos({x},{y})"

    eff_enter_fx = enter_fx if allow_enter else ""

    # Phase 1: Instant Frame-0 Hold (if allow_enter=False) OR Enter + Hold
    if exit_cs < eff_end_cs:
        p1_fad = rf"\fad({fade_in_ms},0)" if fade_in_ms > 0 else ""
        p2_fad = rf"\fad(0,{fade_out_ms})" if fade_out_ms > 0 else ""
        phase1 = (
            f"Dialogue: {layer},{t_start},{t_exit},Default,,0,0,0,,"
            f"{{\\an{align}{p1_pos}{eff_base_tags}{p1_fad}{eff_enter_fx}}}{enter_text}"
        )
        phase2 = (
            f"Dialogue: {layer},{t_exit},{t_end},Default,,0,0,0,,"
            f"{{\\an{align}{p2_pos}{eff_base_tags}{p2_fad}{exit_fx}}}{out_body}"
        )
        return [phase1, phase2]

    # Single-phase enter+hold (when allow_exit=False or clip is too tiny to split)
    p1_fad = rf"\fad({fade_in_ms},{fade_out_ms if allow_exit else 0})" if (fade_in_ms > 0 or (allow_exit and fade_out_ms > 0)) else ""
    phase1 = (
        f"Dialogue: {layer},{t_start},{t_end},Default,,0,0,0,,"
        f"{{\\an{align}{p1_pos}{eff_base_tags}{p1_fad}{eff_enter_fx}}}{enter_text}"
    )
    return [phase1]
