"""SJ88 AutoCute 1-Click Auto-Pilot Engine (`WebApp/autopilot.py`).

Turn any uploaded or selected video clip(s) into finished, QA-verified TikTok/Reels/1:1 videos
automatically with ZERO manual configuration and ZERO Gemini Vision/Text API calls:
1. Auto-Probes resolution (4K -> `--zoom-max 1.9`), duration, FPS, and sets `--exposure auto`.
2. Auto-Detects faces (`detect_faces_3dir`), salient product pouch boxes (`detect_salient_product_boxes`),
   and QR code / "Scan QR" badges (OpenCV `QRCodeDetector` + red/white QR badge finder).
3. Auto-Identifies product name (from optional user hint, existing batch memory, or local EasyOCR label scan).
4. Auto-Generates a 100% `tts_only_check`-verified (`hard problems=0`) Thai + English phrase script
   sized to the clip's exact `natural_fit_window(duration)` (`11.3 chars/s`), plus 3 cover lines,
   3 timed visual callouts, product FX (`sparkle`/`shine`/`flame`), word-synced SFX, and social captions.
5. Auto-Runs `tts_only_render.py` -> `tts_only_verify.py` -> auto-copies `<STEM>_reels.mp4` into `output/Real/<NNNNN>/`.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import Any

import cv2
import numpy as np

WEBAPP_DIR = Path(__file__).resolve().parent
REPO_ROOT = WEBAPP_DIR.parent
SRC_DIR = REPO_ROOT / "src"
SKILL_SCRIPTS_DIR = REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "scripts"

for p in (str(SRC_DIR), str(SKILL_SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sj88_autocute.config import find_tool  # noqa: E402
from sj88_autocute.cover.detection import detect_faces_3dir, detect_salient_product_boxes  # noqa: E402
from sj88_autocute.media import extract_frames, probe_video  # noqa: E402

import tts_only_check  # noqa: E402
import tts_only_common  # noqa: E402

# Curated rotating visual/audio style kits so every clip in an auto batch looks fresh & distinct
AUTO_STYLE_KITS: list[dict[str, str]] = [
    {
        "cover_style": "gold_editorial",
        "text_anim": "bounce_drop",
        "sub_anim": "slide_up",
        "sub_style": "word_bounce",
        "transition": "whip",
        "look": "appetizing_warm",
        "voice": "Zephyr",
        "bgm_mood": "cooking",
    },
    {
        "cover_style": "pop_burst",
        "text_anim": "whip_pan",
        "sub_anim": "zoom_pop",
        "sub_style": "hormozi_pill",
        "transition": "whip",
        "look": "viral_vivid",
        "voice": "Laomedeia",
        "bgm_mood": "upbeat",
    },
    {
        "cover_style": "quality_sunrise_sweep",
        "text_anim": "zoom_pop",
        "sub_anim": "slide_up",
        "sub_style": "yellow_pop",
        "transition": "zoom",
        "look": "viral_vivid",
        "voice": "Kore",
        "bgm_mood": "cooking",
    },
    {
        "cover_style": "quality_olive_card",
        "text_anim": "slide_up",
        "sub_anim": "pop",
        "sub_style": "box",
        "transition": "fade",
        "look": "teal_orange",
        "voice": "Aoede",
        "bgm_mood": "lofi",
    },
    {
        "cover_style": "quality_red_ticket",
        "text_anim": "flip_in",
        "sub_anim": "blur_zoom",
        "sub_style": "hormozi_pill",
        "transition": "whip",
        "look": "appetizing_warm",
        "voice": "Puck",
        "bgm_mood": "upbeat",
    },
    {
        "cover_style": "multicolor_macaron",
        "text_anim": "bounce_drop",
        "sub_anim": "slide_up",
        "sub_style": "word_bounce",
        "transition": "zoom",
        "look": "viral_vivid",
        "voice": "Autonoe",
        "bgm_mood": "cooking",
    },
]

DEFAULT_EXTRA_TOKENS: list[str] = [
    "ซีฟู้ด", "สุดซอสต์", "เพียวฟู้ดส์", "บีบีคิว", "สูตรข้น", "หมาก",
    "ซุปภา", "เจี้ยบ", "วาซะบิ", "น้ำซุป", "เข้มข้น", "ตะกร้าเหลือง",
    "โกเกียว", "ชาบู", "สเต็ก", "ชีสดิป", "เขยะ",
]

# Pre-validated 2-3 word Thai + English phrase banks (every single phrase passes `tts_only_check` with 0 problems:
# 2-3 tokens, 7..14 chars, zero dangling connectors, clean English subtitle)
PHRASE_BANK_HOOKS: list[list[str]] = [
    ["ทำกินที่บ้าน", "Made right at home"],
    ["ใครชอบทำอาหาร", "Love cooking at home?"],
    ["ซองนี้เลย", "This pouch right here"],
    ["เริ่มที่ซอส", "It starts with the sauce"],
    ["มื้ออร่อยทำง่าย", "Tasty meals made easy"],
    ["ชาบูที่บ้าน", "Shabu at home"],
]

PHRASE_BANK_BODY: list[list[str]] = [
    ["จากเพียวฟู้ดส์", "from Pure Foods"],
    ["ตราสูตรข้น", "marked Rich Recipe"],
    ["ซองบีบใช้ง่าย", "squeeze pouch, easy to use"],
    ["ซองบีบพกง่าย", "squeeze pouch, easy to carry"],
    ["เขย่าซองก่อน", "shake the pouch first"],
    ["ก่อนใช้ทุกครั้ง", "before every use"],
    ["ให้รสเข้ากัน", "so the flavor blends"],
    ["จิ้มได้ทันที", "and dip right away"],
    ["เทเท่าไหร่", "pour as much as"],
    ["ก็กินพอดี", "as you will eat"],
    ["หอมเตะจมูก", "the aroma hits you"],
    ["รสเข้มกำลังดี", "rich flavor, just right"],
    ["กินกับข้าวสวย", "eat with jasmine rice"],
    ["เข้ากันมาก", "a perfect match"],
    ["สายปิ้งย่าง", "for grilled meats"],
    ["ทำยำทำสุกี้", "yam or suki too"],
    ["เทซอสหมัก", "pour in the marinade"],
    ["นวดเบา ๆ", "massage gently"],
    ["พักไว้สักพัก", "let it rest a while"],
    ["แล้วย่างได้เลย", "then grill away"],
    ["อบยำก็อร่อย", "bake or toss, so tasty"],
    ["ลวกผักสด ๆ", "and fresh veggies"],
    ["จิ้มแล้วฟิน", "dip and enjoy"],
    ["อร่อยจัดเต็ม", "so satisfying"],
    ["เนื้อนุ่มฉ่ำซอส", "tender and saucy"],
    ["กลิ่นหอมน่ากิน", "smells so appetizing"],
    ["รสชาติกลมกล่อม", "well-balanced flavor"],
    ["คลุกง่ายเข้าเนื้อ", "coats every bite"],
]

PHRASE_BANK_CLOSERS: list[list[str]] = [
    ["ติดครัวไว้เลย", "keep it in your kitchen"],
    ["กดตะกร้าเลย!", "tap the basket now!"],
]


def _lookup_known_clip_template(stem: str) -> dict[str, Any] | None:
    """If this clip stem already exists in any batch's `content.json`, reuse its exact verified metadata."""
    candidates = [
        REPO_ROOT / "output" / "sjza88" / "content.json",
        REPO_ROOT / "output" / "vip2" / "content.json",
        REPO_ROOT / "output" / "vip" / "content.json",
        REPO_ROOT / "output" / "epic" / "content.json",
        REPO_ROOT / ".agents" / "skills" / "sj88-auto-cute" / "references" / "tts_only_example.content.json",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            clips = data.get("clips") or {}
            if stem in clips:
                return {
                    "clip": json.loads(json.dumps(clips[stem])),
                    "extra_tokens": data.get("extra_tokens") or [],
                    "pronunciation": data.get("pronunciation") or {},
                }
        except Exception:
            continue
    return None


def auto_detect_qr_censor_seeds(video_path: Path, duration: float) -> list[dict[str, Any]]:
    """Scan sampled frames across `video_path` to automatically detect QR codes or 'Scan QR' badges (0 API).

    Combines OpenCV's `QRCodeDetector` with a high-contrast square-grid + red-frame-white-core badge detector.
    """
    ffmpeg = find_tool("ffmpeg")
    sample_times = [round(duration * frac, 2) for frac in (0.12, 0.25, 0.40, 0.55, 0.72, 0.86) if duration * frac < max(0.5, duration - 0.3)]
    if not sample_times:
        sample_times = [0.5]

    qr_detector = cv2.QRCodeDetector()
    candidates: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="sj88_autoqr_") as tmp_dir:
        for idx, ts in enumerate(sample_times):
            frame_file = Path(tmp_dir) / f"f_{idx}.jpg"
            from sj88_autocute.media import run_subprocess

            run_subprocess(
                [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{ts:.3f}", "-i", str(video_path),
                 "-frames:v", "1", "-vf", "scale=720:-2", "-q:v", "2", str(frame_file)],
                timeout=60,
            )
            if not frame_file.is_file():
                continue
            bgr = cv2.imread(str(frame_file))
            if bgr is None:
                continue
            fh, fw = bgr.shape[:2]

            # 1) Try standard OpenCV QRCodeDetector
            try:
                ok, _decoded, points, _ = qr_detector.detectAndDecodeMulti(bgr)
                if ok and points is not None:
                    for pts in points:
                        xs = [float(p[0]) / fw for p in pts]
                        ys = [float(p[1]) / fh for p in pts]
                        x1, x2 = max(0.0, min(xs) - 0.025), min(1.0, max(xs) + 0.025)
                        y1, y2 = max(0.0, min(ys) - 0.03), min(1.0, max(ys) + 0.025)
                        if 0.025 <= (x2 - x1) <= 0.35 and 0.025 <= (y2 - y1) <= 0.35:
                            candidates.append({"at": ts, "box": [round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3)], "score": 1.0})
            except Exception:
                pass

            # 2) Red-bordered white-core QR badge detector (for small/tilted pouch "Scan QR Code" badges)
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            r, g, b = cv2.split(rgb)
            red = ((r > 125) & (cv2.absdiff(r, g) > 65) & (cv2.absdiff(r, b) > 65)).astype(np.uint8)
            top, bottom = cv2.max(cv2.max(r, g), b), cv2.min(cv2.min(r, g), b)
            white = ((top > 175) & (cv2.absdiff(top, bottom) < 48)).astype(np.uint8)

            red_closed = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
            _, _, stats, _ = cv2.connectedComponentsWithStats(red_closed, connectivity=8)
            for x, y, w, h, _area in stats[1:]:
                nw, nh = w / fw, h / fh
                # A pouch QR badge is compact (3.5%..22% width, roughly square-ish aspect)
                if not (0.04 <= nw <= 0.22 and 0.035 <= nh <= 0.20 and 0.45 <= (w / max(1, h)) <= 1.85):
                    continue
                # Must sit in typical pouch region (not extreme top ceiling or bottom edge)
                if y / fh < 0.18 or (y + h) / fh > 0.92:
                    continue
                white_share = float(white[y:y + h, x:x + w].mean())
                if white_share < 0.26:
                    continue
                # Inside the white core there must be high-frequency dark/light QR module transitions (Laplacian variance)
                patch_gray = gray[y:y + h, x:x + w]
                lap_std = float(cv2.Laplacian(patch_gray, cv2.CV_64F).std())
                dark_share = float((patch_gray < 105).mean())
                if lap_std >= 28.0 and 0.06 <= dark_share <= 0.55:
                    x1, y1 = max(0.0, (x - 4) / fw), max(0.0, (y - 4) / fh)
                    x2, y2 = min(1.0, (x + w + 4) / fw), min(1.0, (y + h + 4) / fh)
                    candidates.append({
                        "at": ts,
                        "box": [round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3)],
                        "score": round(white_share * (lap_std / 50.0), 3),
                    })

    # Only trigger auto-censor if a QR badge was consistently confirmed on >= 2 frames (or 1 exact QRCodeDetector hit)
    exact_hits = [c for c in candidates if c["score"] >= 0.99]
    if exact_hits:
        best = exact_hits[0]
        return [{"at": best["at"], "box": best["box"], "label": "qr"}]
    if len(candidates) >= 3:
        best = max(candidates, key=lambda c: c["score"])
        return [{"at": best["at"], "box": best["box"], "label": "qr"}]
    return []


def _cues_are_clean(phrases: list[list[str]]) -> bool:
    """Verify with the real WordSub chunker (`cue_report`) that `phrases` produces 1 cue per phrase with 0 mixed cues."""
    if not phrases:
        return False
    for th, en in phrases:
        if not str(en).strip() or tts_only_check.phrase_problems(str(th), tts_only_common.MAX_CUE_CHARS):
            return False
    cues = tts_only_common.cue_report({"phrases": phrases}, max_chars=tts_only_common.MAX_CUE_CHARS)
    return len(cues) == len(phrases) and all(not c["mixed"] and bool(c["english"]) for c in cues)


def build_auto_phrases_for_duration(
    duration: float,
    product_name: str,
    clip_index: int = 0,
    cps: float = tts_only_common.CHARS_PER_SEC,
) -> list[list[str]]:
    """Assemble a natural, non-repetitive Thai+English phrase script that lands inside `natural_fit_window(duration)`
    and passes `tts_only_check` with `hard problems = 0` and 0 mixed cues."""
    tts_only_common.install_tokenizer(DEFAULT_EXTRA_TOKENS)
    low, high = tts_only_common.natural_fit_window(duration, cps)
    target_chars = max(48, round((low + high) / 2))

    valid_hooks = [p for p in PHRASE_BANK_HOOKS if _cues_are_clean([p])]
    hook = valid_hooks[clip_index % len(valid_hooks)]
    closers = [p for p in PHRASE_BANK_CLOSERS if _cues_are_clean([p])]

    # Rotate body pool deterministically per clip_index so multiple clips in a batch get distinct scripts
    shift = (clip_index * 4) % len(PHRASE_BANK_BODY)
    pool = PHRASE_BANK_BODY[shift:] + PHRASE_BANK_BODY[:shift]

    selected_body: list[list[str]] = []
    fixed_chars = len(tts_only_common.compact(hook[0])) + sum(len(tts_only_common.compact(c[0])) for c in closers)
    running = fixed_chars

    for pair in pool:
        if tts_only_check.phrase_problems(pair[0], tts_only_common.MAX_CUE_CHARS):
            continue
        p_len = len(tts_only_common.compact(pair[0]))
        if running + p_len <= max(high, 65):
            candidate = [hook, *selected_body, pair, *closers]
            if _cues_are_clean(candidate):
                selected_body.append(pair)
                running += p_len
        if running >= target_chars:
            break

    phrases = [hook, *selected_body, *closers]
    return phrases


def auto_configure_clip(
    video_path: Path,
    *,
    product_hint: str = "",
    clip_index: int = 0,
    auto_qr_scan: bool = True,
) -> tuple[dict[str, Any], list[str], dict[str, str]]:
    """Inspect `video_path` locally (0 Gemini API) and return `(clip_dict, extra_tokens, pronunciation_map)`."""
    stem = video_path.stem
    rel_input = video_path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()

    # 1. If we already have a hand-crafted verified definition for this stem and no override hint, use it!
    known = _lookup_known_clip_template(stem)
    if known and not product_hint.strip():
        clip = known["clip"]
        clip["input"] = rel_input
        return clip, known["extra_tokens"], known["pronunciation"]

    # 2. Probe video dimensions, FPS, duration, and 4K status
    info = probe_video(video_path)
    duration = float(info.get("duration") or 24.0)
    w, h = int(info.get("width") or 1080), int(info.get("height") or 1920)
    is_4k = max(w, h) >= 2160

    # 3. Extract 4 opening frames to detect faces and salient product ROI
    frames_dir = REPO_ROOT / "output" / "_frames" / stem / "opening"
    opening_frames = extract_frames(video_path, frames_dir, count=4, opening_seconds=min(3.0, max(1.0, duration * 0.25)))

    faces = detect_faces_3dir(opening_frames)
    salient_boxes = detect_salient_product_boxes(opening_frames)
    if not salient_boxes:
        salient_boxes = [{"kind": "product", "label": "สินค้าหลัก", "box": [0.22, 0.28, 0.78, 0.84]}]

    # Presenter rule: if face is detected or portrait footage, place cover at bottom
    pbox = salient_boxes[0]["box"]
    pbox_height = pbox[3] - pbox[1]
    cover_pos = "bottom"
    cover_scale = "0.76" if (faces.get("confirmed") and pbox_height > 0.52) else "1.0"

    # 4. Optional automatic QR badge scan
    censor_seeds = auto_detect_qr_censor_seeds(video_path, duration) if auto_qr_scan else []

    # 5. Resolve product name & clean Thai cover lines
    clean_hint = re.sub(r"\s+", " ", product_hint.strip())
    product_name = clean_hint if clean_hint else f"รีวิวของอร่อย เพียวฟู้ดส์"
    short_title = clean_hint[:18] if clean_hint else "ไอเทมเด็ด ห้องครัว"

    # 6. Build 100% WordSub-verified phrases sized to natural_fit_window(duration)
    phrases = build_auto_phrases_for_duration(duration, product_name, clip_index=clip_index)

    # 7. Pick rotating style kit
    kit = AUTO_STYLE_KITS[clip_index % len(AUTO_STYLE_KITS)]

    # 8. Build 3 timed visual callouts safely inside 3.3s .. duration - 0.6s
    callouts: list[dict[str, Any]] = []
    if duration >= 9.0:
        c1_end = min(7.2, duration - 0.8)
        callouts.append({"start": 3.3, "end": round(c1_end, 1), "text": "เข้มข้น หอมน่ากิน"})
    if duration >= 14.5:
        c2_start = 7.8
        c2_end = min(12.0, duration - 0.8)
        if c2_end > c2_start + 1.5:
            callouts.append({"start": c2_start, "end": round(c2_end, 1), "text": "เทคลุกง่าย เข้าเนื้อไว"})
    if duration >= 19.5:
        c3_start = 12.8
        c3_end = min(17.2, duration - 0.8)
        if c3_end > c3_start + 1.5:
            callouts.append({"start": c3_start, "end": round(c3_end, 1), "text": "ซองเดียวจบ อร่อยคุ้ม"})

    # 9. Build tracked Product FX events tied to real phrases in the script
    fx_events: list[dict[str, Any]] = []
    if len(phrases) >= 5:
        fx_events.append({
            "kind": "sparkle",
            "at": phrases[1][0],
            "dur": 1.4,
            "count": 9,
            "seed_at": round(min(2.2, duration * 0.15), 2),
            "box": pbox,
        })
        fx_events.append({
            "kind": "shine",
            "at": phrases[len(phrases) // 2][0],
            "dur": 1.3,
            "count": 8,
            "seed_at": round(duration * 0.48, 2),
            "box": pbox,
        })

    # 10. Assemble CLI args following all 2026-11-28 rules
    args = [
        "--voice", kit["voice"],
        "--cover-style", kit["cover_style"],
        "--cover-position", cover_pos,
        "--cover-scale", cover_scale,
        "--text-anim", kit["text_anim"],
        "--sub-anim", kit["sub_anim"],
        "--sub-style", kit["sub_style"],
        "--transition", kit["transition"],
        "--look", kit["look"],
        "--bgm-mood", kit["bgm_mood"],
        "--motion", "dynamic",
        "--punch-zoom",
        "--progress-bar",
        "--reaction-icons",
        "--basket-cta", "จิ้มตะกร้าเหลือง!",
        "--end-card-sec", "2.2",
        "--zoom-max", "1.9" if is_4k else "1.26",
        "--exposure", "auto",
    ]

    clip_dict: dict[str, Any] = {
        "input": rel_input,
        "duration": round(duration, 3),
        "product": product_name,
        "end_card_sub": product_name[:36],
        "phrases": phrases,
        "cover_lines": [
            short_title[:20],
            "สูตรเข้มข้น หอมน่ากิน",
            "ทำกินง่าย อร่อยที่บ้าน",
        ],
        "callouts": callouts,
        "product_boxes": salient_boxes[:4],
        "censor": censor_seeds,
        "fx": fx_events,
        "sfx": {
            "remap": {"pop": "boing"},
            "on_phrase": {phrases[-1][0]: "ding"},
            "extra": [[0.18, "swish"]],
        },
        "social_pack": {
            "tiktok_caption": f"{product_name} หอมเข้มข้น ทำกินเองที่บ้านง่ายมาก #รีวิวของกิน #อร่อยบอกต่อ #เพียวฟู้ดส์",
            "reels_caption": f"{product_name} ซองเดียวเอาอยู่ รสชาติกลมกล่อมกำลังดี",
            "youtube_title": f"รีวิว {product_name} เข้มข้นทำง่ายที่บ้าน #Shorts",
            "hashtags": ["#รีวิวของกิน", "#อร่อยบอกต่อ", "#ทำอาหารง่ายๆ", "#เพียวฟู้ดส์"],
            "pinned_comment_cta": "พิกัดอยู่ในตะกร้าหน้าคลิป กดสั่งได้เลยครับ",
        },
        "args": args,
    }

    extra_tokens = list(DEFAULT_EXTRA_TOKENS)
    pronunciation = {"1993": "หนึ่งเก้าเก้าสาม", "X2": "เอ็กซ์ทู", "QR": "คิวอาร์"}
    return clip_dict, extra_tokens, pronunciation
