#!/usr/bin/env python3
"""SJ88 AI Agent Auto Cute v5 — CLI for render, draft, restyle, patch, audition, translate, clip-highlights, compliance, batch, watch, doctor, verify.

Quick examples:
    py -3.11 scripts/autocute.py doctor
    py -3.11 scripts/autocute.py --input input --output output --preset presets/spicy_review.json
    py -3.11 scripts/autocute.py audition --text "ซอสเคลือบไก่เผ็ด x2 อร่อยฉ่ำ!" --voices Zephyr,Laomedeia,Puck
    py -3.11 scripts/autocute.py patch --cache output/.cache/VID_... --voice Puck --bilingual-sub en
    py -3.11 scripts/autocute.py translate --input foreign.mp4 --target-lang th --bilingual-sub en
    py -3.11 scripts/autocute.py watch --inbox inbox --output outbox --once
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sj88_autocute.agent_ops import run_doctor  # noqa: E402
from sj88_autocute.audio_dsp import AUDIO_MASTER_PRESETS  # noqa: E402
from sj88_autocute.compliance import COMPLIANCE_PROFILES, audit_compliance, auto_rewrite_compliant  # noqa: E402
from sj88_autocute.cover import list_cover_styles, sanitize_cover_custom  # noqa: E402
from sj88_autocute.google_tts_38 import VIP_VOICES, VOICE_TONE_PROFILES  # noqa: E402
from sj88_autocute.highlights import run_clip_highlights  # noqa: E402
from sj88_autocute.media import COLOR_LOOK_PRESETS  # noqa: E402
from sj88_autocute.pipeline import (  # noqa: E402
    AutoCuteConfig,
    apply_preset_file,
    run_autocute,
    run_batch,
    run_draft,
    run_patch,
    run_restyle,
    run_translate,
    run_watch,
    save_preset_file,
)
from sj88_autocute.platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES  # noqa: E402
from sj88_autocute.qa_verify import run_qa_audit  # noqa: E402
from sj88_autocute.subtitles import SUBTITLE_STYLES  # noqa: E402
from sj88_autocute.text_anim import ANIM_SPEED_SCALES, TEXT_ANIM_PRESETS  # noqa: E402
from sj88_autocute.timeline import parse_export_matrix  # noqa: E402
from sj88_autocute.translator import LANGUAGE_PROFILES  # noqa: E402
from sj88_autocute.vision_script import HOOK_FRAMEWORKS  # noqa: E402
from sj88_autocute.voice_lab import BGM_MOODS, run_voice_audition  # noqa: E402

COMMANDS = {
    "render", "draft", "restyle", "patch", "audition", "translate",
    "clip-highlights", "compliance", "batch", "watch", "doctor", "verify",
}


def _parse_callouts(pipe_raw: str, json_raw: str) -> list[dict]:
    if pipe_raw:
        out = []
        for item in pipe_raw.split("|"):
            item = item.strip()
            if ":" not in item or "-" not in item.split(":", 1)[0]:
                continue
            span, text = item.split(":", 1)
            s_str, e_str = span.split("-", 1)
            out.append({"start": float(s_str.strip()), "end": float(e_str.strip()), "text": text.strip()})
        return out
    if json_raw:
        p = Path(json_raw)
        raw = p.read_text(encoding="utf-8") if p.is_file() else json_raw
        return json.loads(raw)
    return []


def _parse_cover_custom(raw: str) -> list[dict]:
    if not raw.strip():
        return []
    p = Path(raw)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw
    return sanitize_cover_custom(json.loads(text))


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="autocute",
        description="SJ88 AutoCute v5: Kinetic Text Enter/Exit + Vocal Mastering + Clause-Aware WordSub + Compliance Guard + Highlight Clipper + Export Matrix + Timeline JSON + MCP Server",
    )
    p.add_argument("command", nargs="?", default="render", choices=sorted(COMMANDS),
                   help="คำสั่ง: render, draft, restyle, patch, audition, translate, clip-highlights, compliance, batch, watch, doctor, verify")

    # Core I/O, Presets, Variants, Batch, SKU, Watch, Doctor, Timeline, Export Matrix
    p.add_argument("--input", default="input", help="ไฟล์วิดีโอ/รูปภาพ โฟลเดอร์ หรือไฟล์ CSV/JSON สำหรับ batch")
    p.add_argument("--output", default="output", help="โฟลเดอร์ปลายทาง")
    p.add_argument("--outputs", default="1", help="จำนวนคลิปผลลัพธ์ (ตัวเลข หรือ `max`)")
    p.add_argument("--variants", type=int, default=1, help="จำนวนเวอร์ชัน Hook A/B/C จากคลิปเดียวกัน (1–3)")
    p.add_argument("--sku", default="", help="รหัส SKU ตั้งชื่อไฟล์อัตโนมัติแบบ {sku}_{YYYYMMDDHHMM}_v{n} กันทับกัน")
    p.add_argument("--preset", default="", help="โหลด Brand Preset JSON")
    p.add_argument("--save-preset", default="", help="บันทึกการตั้งค่าปัจจุบันเป็น Brand Preset JSON")
    p.add_argument("--from-draft", default="", help="ใช้ไฟล์ *_draft.json สำหรับขั้น render")
    p.add_argument("--from-timeline", default="", help="ใช้ไฟล์ *_timeline.json ที่แก้ไขแล้วสำหรับขั้น render")
    p.add_argument("--export-matrix", default="", help="แตกหลายแพลตฟอร์ม/อัตราส่วนในรอบเดียว เช่น tiktok,reels,shorts หรือ tiktok:9:16,reels:4:5,clean:1:1")
    p.add_argument("--highlights", type=int, default=3, help="จำนวนคลิปไฮไลท์สำหรับคำสั่ง clip-highlights (1–6)")
    p.add_argument("--hl-min", type=float, default=12.0, help="ความยาวต่ำสุดต่อคลิปไฮไลท์ (วินาที)")
    p.add_argument("--hl-max", type=float, default=45.0, help="ความยาวสูงสุดต่อคลิปไฮไลท์ (วินาที)")
    p.add_argument("--compliance", choices=list(COMPLIANCE_PROFILES), default="none", help="ตรวจกฎโฆษณา: none, tiktok_shop, shopee, fda_th, all")
    p.add_argument("--auto-safe-rewrite", action="store_true", help="แก้ข้อความต้องห้ามให้ผ่านกฎโฆษณาอัตโนมัติก่อนพากย์")
    p.add_argument("--audio-master", choices=sorted(AUDIO_MASTER_PRESETS.keys()), default="tiktok_punch", help="พรีเซ็ตมาสเตอร์เสียงพูด: tiktok_punch, broadcast, podcast_warm, asmr_soft")
    p.add_argument("--highlight-keywords", default="auto", help="ไฮไลท์คำสำคัญบนซับ: auto, off, หรือรายการคำคั่นจุลภาค")
    p.add_argument("--cache", default="", help="โฟลเดอร์แคชสำหรับคำสั่ง restyle / patch")
    p.add_argument("--suffix", default="", help="คำต่อท้ายชื่อไฟล์ผลลัพธ์ของ restyle / patch")
    p.add_argument("--no-cache", action="store_true", help="ลบแคช .cache หลังเรนเดอร์เสร็จ")
    p.add_argument("--resume", action="store_true", help="ข้ามงานที่เสร็จแล้วใน batch ด้วย SHA256 checkpoint")
    p.add_argument("--zip", action="store_true", help="แพ็กไฟล์ส่งมอบพร้อม SHA256SUMS เป็น ZIP")
    p.add_argument("--no-html", action="store_true", help="ปิดการสร้างหน้า HTML QA Gallery")
    p.add_argument("--ping-api", action="store_true", help="ทดสอบยิงเช็กสถานะคีย์ API จริงในคำสั่ง doctor")
    p.add_argument("--inbox", default="input", help="โฟลเดอร์เฝ้าดูไฟล์เข้าสำหรับคำสั่ง watch")
    p.add_argument("--interval", type=float, default=3.0, help="ช่วงเวลาเช็กไฟล์ใหม่ของ watch (วินาที)")
    p.add_argument("--once", action="store_true", help="รัน watch รอบเดียวแล้วจบ (สำหรับสคริปต์/CI)")

    # Platform Safe-Zone, Aspect, Reframe, Motion, Transitions, CV Shot Scorer
    p.add_argument("--platform", choices=sorted(PLATFORM_PROFILES.keys()), default="clean", help="โปรไฟล์ Safe-Zone: clean, tiktok, reels, shorts")
    p.add_argument("--aspect", choices=["source", *ASPECT_PRESETS.keys()], default="source", help="อัตราส่วนปลายทาง: source, 9:16, 4:5, 1:1, 16:9")
    p.add_argument("--fit", choices=["smart_crop", "blur_pad", "center"], default="smart_crop", help="การจัดกรอบภาพเมื่อแปลงอัตราส่วน")
    p.add_argument("--motion", choices=["none", "kenburns", "dynamic"], default="none", help="การขยับกล้อง: none, kenburns, หรือ dynamic (Ken Burns + Impact Punch-Zoom + ตัดไวขึ้น)")
    p.add_argument("--punch-zoom", action="store_true", help="เปิด Impact Punch-Zoom กระแทกจังหวะตอนสลับช็อต")
    p.add_argument("--look", choices=sorted(COLOR_LOOK_PRESETS.keys()), default="standard", help="โทนสีเกรดภาพ: standard, appetizing_warm, viral_vivid, clean_beauty, tech_punch, film_moody")
    p.add_argument("--hook-framework", choices=sorted(HOOK_FRAMEWORKS.keys()), default="auto", help="สูตรเปิดคลิปหยุดนิ้ว: auto, pain_to_payoff, curiosity_gap, challenge, secret_hack, pov_story")
    p.add_argument("--loop-ending", action="store_true", help="เขียนบทท้ายคลิปเชื่อมวนกลับประโยคเปิดแบบ Infinite Loop")
    p.add_argument("--progress-bar", action="store_true", help="เพิ่มแถบ Progress Bar วิ่ง 0->100%% ดึงคนดูจนจบคลิป")
    p.add_argument("--basket-cta", default="", help="ป้ายชี้ตะกร้าเหลืองมุมซ้ายล่างพร้อมลูกศรเด้งช่วง 3 วิท้าย (เช่น กดตะกร้าเหลือง!)")
    p.add_argument("--reaction-icons", action="store_true", help="เพิ่มไอคอนเวกเตอร์ (ไฟ/ดาว/สายฟ้า) เด้งข้างคำขายบนซับ")
    p.add_argument("--transition", choices=["cut", "fade", "whip", "zoom"], default="cut", help="ทรานซิชันระหว่างช็อต")
    p.add_argument("--transition-sec", type=float, default=0.22, help="ความยาวทรานซิชัน (0.12–0.45 วิ)")
    p.add_argument("--fit-pace", choices=["auto", "off"], default="auto", help="ปรับจังหวะเสียง/ภาพอัตโนมัติไม่ให้วนลูป")
    p.add_argument("--auto-trim-junk", action="store_true", help="ตัดช่วงหัว/ท้ายที่เบลอหรือมืดสนิทอัตโนมัติด้วย CV")
    p.add_argument("--hook-best-shot", action="store_true", help="ดึงช็อตที่คมชัด/สีสวยที่สุดมาเปิดหัวคลิป 2 วินาทีแรก")
    p.add_argument("--auto-rescue", action="store_true", help="ตรวจคลิปมืด/คอนทราสต์ต่ำและปรับแสงอัตโนมัติ")

    # Branding: Logo PNG & CTA End-Card
    p.add_argument("--logo", default="", help="ไฟล์โลโก้แบรนด์ PNG/WebP พื้นใสสำหรับซ้อนมุมปลอดภัย")
    p.add_argument("--logo-pos", choices=["top_right", "top_left", "bottom_right", "bottom_left"], default="top_right", help="ตำแหน่งโลโก้แบรนด์")
    p.add_argument("--logo-scale", type=float, default=0.14, help="ขนาดโลโก้เทียบความกว้างเฟรม (0.06–0.28)")
    p.add_argument("--end-card", default="", help="ข้อความ CTA End-Card ปิดท้ายคลิป (เช่น กดตะกร้าเลย!)")
    p.add_argument("--end-card-sub", default="", help="ข้อความบรรทัดรองใต้ปุ่ม CTA End-Card")
    p.add_argument("--end-card-sec", type=float, default=1.8, help="ความยาว CTA End-Card ท้ายคลิป (0.8–4.0 วิ)")

    # Cutting, A/B-Roll, Green Screen
    p.add_argument("--cut-mode", choices=["auto", "beat", "smart", "autocute", "abroll", "keep"], default="auto")
    p.add_argument("--b-roll", default="", help="ไฟล์หรือโฟลเดอร์ฟุตเทจ B-Roll")
    p.add_argument("--ab-a-sec", type=float, default=3.0)
    p.add_argument("--ab-b-sec", type=float, default=2.8)
    p.add_argument("--chroma-bg", default="", help="พื้นหลังสำหรับตัดฉากเขียว")
    p.add_argument("--chroma-key", default="#00FF00")
    p.add_argument("--chroma-similarity", type=float, default=0.29)
    p.add_argument("--chroma-blend", type=float, default=0.04)
    p.add_argument("--chroma-despill", type=float, default=0.32)
    p.add_argument("--target-sec", type=float, default=0.0)
    p.add_argument("--seg-min", type=float, default=1.2)
    p.add_argument("--seg-max", type=float, default=1.8)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--no-color-grade", action="store_true")

    # Audio, Audition, Translation, Bilingual, Mood BGM, SFX
    p.add_argument("--audio-mode", choices=["ai", "original"], default="ai")
    p.add_argument("--voice-file", default="", help="ไฟล์เสียงพากย์ที่เตรียมมาเอง (โหมด AutoClip 0 TTS)")
    p.add_argument("--dialogue", action="store_true", help="โหมดบทสนทนาถาม-ตอบ 2 เสียง (A/B)")
    p.add_argument("--voice-b", default="", help="เสียง Google TTS 3.8 สำหรับผู้พูดคนที่ 2")
    p.add_argument("--source-lang", default="", help="ภาษาต้นฉบับสำหรับคำสั่ง translate (ว่าง=ตรวจจับอัตโนมัติ)")
    p.add_argument("--target-lang", choices=sorted(LANGUAGE_PROFILES.keys()), default="th", help="ภาษาพากย์ปลายทาง (th, en, zh, ja, ko, vi, id)")
    p.add_argument("--bilingual-sub", choices=["", *sorted(LANGUAGE_PROFILES.keys())], default="", help="เพิ่มซับแปลบรรทัดที่ 2 (เช่น en, zh, th)")
    p.add_argument("--text", default="", help="ประโยคตัวอย่างสำหรับคำสั่ง audition")
    p.add_argument("--no-trim-silence", action="store_true")
    p.add_argument("--no-denoise", action="store_true")
    p.add_argument("--voice", default="Zephyr", help="รหัสเสียง Google TTS 3.8 (30 เสียง)")
    p.add_argument("--voices", default="", help="รายการเสียงคั่นด้วยจุลภาค (สำหรับหลายคลิปหรือ audition)")
    p.add_argument("--tone", default="รีวิวสายกิน/ขายของ สดใส เป็นกันเอง น่าลอง")
    p.add_argument("--tone-profile", default="tiktok", choices=sorted(VOICE_TONE_PROFILES.keys()))
    p.add_argument("--tts-tagged-text", default="", help="บทเสียงตามคำอ่านจริงพร้อมแท็ก เช่น <short pause> ใช้คู่กับบทปกติ")
    p.add_argument("--delivery-style", default="", help="คำสั่งสไตล์การพากย์ (พิมพ์ไทยหรืออังกฤษก็ได้ แปลอัตโนมัติ)")
    p.add_argument("--note", default="")
    p.add_argument("--length-scale", type=float, default=0.88)
    p.add_argument("--pronunciation-file", default="")
    p.add_argument("--voice-speed", type=float, default=1.0)
    p.add_argument("--voice-pitch", type=float, default=0.0)
    p.add_argument("--voice-gain-db", type=float, default=0.0)
    p.add_argument("--bgm", default="", help="ไฟล์เพลงประกอบ MP3/WAV")
    p.add_argument("--bgm-mood", choices=["", *sorted(BGM_MOODS.keys())], default="", help="สร้าง BGM สังเคราะห์ปลอดลิขสิทธิ์ตามอารมณ์ (upbeat, lofi, cooking, luxury)")
    p.add_argument("--bgm-volume", type=float, default=0.16)
    p.add_argument("--no-bgm-ducking", action="store_true")
    p.add_argument("--sfx", action="store_true", help="เปิดเสียง SFX pop/whoosh")
    p.add_argument("--sfx-volume", type=float, default=0.20)
    p.add_argument("--mix", choices=["replace", "mix"], default="replace")
    p.add_argument("--original-volume", type=float, default=0.15)

    # Cover, Custom Cover, Callouts, Watermark
    p.add_argument("--no-cover", action="store_true")
    p.add_argument("--cover-style", default="quality_red_ticket")
    p.add_argument("--cover-position", choices=["auto", "top", "center", "bottom"], default="auto")
    p.add_argument("--cover-duration", type=float, default=3.0)
    p.add_argument("--cover-duration-mode", choices=["intro_3s", "intro_5s", "full", "custom"], default="intro_3s")
    p.add_argument("--cover-custom", default="")
    p.add_argument("--cover-source", choices=["vision", "spoken_hook", "manual"], default="vision")
    p.add_argument("--cover-lines", default="")
    p.add_argument("--no-callouts", action="store_true")
    p.add_argument("--callout-count", type=int, default=3)
    p.add_argument("--callout-bg", default="#C81D25")
    p.add_argument("--callouts", default="")
    p.add_argument("--callouts-json", default="")
    p.add_argument("--no-animate", action="store_true")
    p.add_argument("--text-anim", choices=sorted(TEXT_ANIM_PRESETS.keys()), default="slide_alt", help="อนิเมชั่นตัวหนังสือวิ่งเข้าออก (slide_alt, slide_lr, slide_rl, whip_pan, slide_up, drop_in, zoom_pop, pop, none)")
    p.add_argument("--sub-anim", choices=["", *sorted(TEXT_ANIM_PRESETS.keys())], default="", help="อนิเมชั่นแยกเฉพาะซับไตเติล (ว่าง=ใช้ตาม --text-anim)")
    p.add_argument("--anim-speed", choices=sorted(ANIM_SPEED_SCALES.keys()), default="normal", help="ความเร็วอนิเมชั่นตัวหนังสือ (fast, normal, smooth)")
    p.add_argument("--watermark", default="")

    # Subtitles, QA, Utilities
    p.add_argument("--no-subtitles", action="store_true")
    p.add_argument("--sub-style", default="karaoke", choices=sorted(SUBTITLE_STYLES.keys()))
    p.add_argument("--sub-position", type=int, default=84)
    p.add_argument("--font-size", type=int, default=140)
    p.add_argument("--phrase-sub", action="store_true")
    p.add_argument("--font", default="")
    p.add_argument("--no-verify", action="store_true")
    p.add_argument("--no-self-retry", action="store_true")
    p.add_argument("--video", default="")
    p.add_argument("--srt", default="")
    p.add_argument("--script", default="")
    p.add_argument("--script-file", default="")
    p.add_argument("--whisper-model", default="")
    p.add_argument("--whisper-device", default="")
    p.add_argument("--api-keys", default="")

    p.add_argument("--list-voices", action="store_true")
    p.add_argument("--list-covers", action="store_true")
    p.add_argument("--list-styles", action="store_true")
    p.add_argument("--json", action="store_true")
    return p


def _explicit_flags(argv: list[str]) -> set[str]:
    flag_map = {
        "--voice": "voice", "--voice-b": "voice_b", "--dialogue": "dialogue",
        "--tone": "tone", "--tone-profile": "tone_profile", "--delivery-style": "delivery_style", "--tts-tagged-text": "tts_tagged_text",
        "--target-lang": "target_lang", "--bilingual-sub": "bilingual_sub",
        "--voice-speed": "voice_speed", "--voice-pitch": "voice_pitch", "--voice-gain-db": "voice_gain_db",
        "--bgm": "bgm_path", "--bgm-mood": "bgm_mood", "--bgm-volume": "bgm_volume", "--no-bgm-ducking": "bgm_ducking",
        "--sfx": "sfx", "--sfx-volume": "sfx_volume",
        "--cover-style": "cover_style", "--cover-position": "cover_position",
        "--cover-duration": "cover_duration", "--cover-duration-mode": "cover_duration_mode",
        "--cover-custom": "cover_custom", "--cover-source": "cover_source",
        "--callout-bg": "callout_bg", "--callout-count": "callout_count", "--no-animate": "animate_overlays",
        "--text-anim": "text_anim", "--sub-anim": "sub_anim", "--anim-speed": "anim_speed",
        "--sub-style": "sub_style", "--sub-position": "sub_position",
        "--font-size": "font_size", "--phrase-sub": "wordsub", "--font": "font_name",
        "--cut-mode": "cut_mode", "--no-color-grade": "color_grade",
        "--auto-trim-junk": "auto_trim_junk", "--hook-best-shot": "hook_best_shot", "--auto-rescue": "auto_rescue",
        "--logo": "logo_path", "--logo-pos": "logo_pos", "--logo-scale": "logo_scale",
        "--end-card": "end_card", "--end-card-sub": "end_card_sub", "--end-card-sec": "end_card_sec",
        "--platform": "platform", "--aspect": "aspect", "--fit": "fit_mode",
        "--motion": "motion", "--punch-zoom": "punch_zoom", "--look": "look",
        "--hook-framework": "hook_framework", "--loop-ending": "loop_ending",
        "--progress-bar": "progress_bar", "--basket-cta": "basket_cta", "--reaction-icons": "reaction_icons",
        "--transition": "transition", "--transition-sec": "transition_sec",
        "--fit-pace": "fit_pace", "--watermark": "watermark", "--script": "script", "--script-file": "script",
        "--audio-master": "audio_master", "--highlight-keywords": "highlight_keywords",
        "--compliance": "compliance", "--auto-safe-rewrite": "auto_safe_rewrite",
    }
    found: set[str] = set()
    for token in argv:
        key = token.split("=", 1)[0]
        if key in flag_map:
            found.add(flag_map[key])
    return found


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    argv = sys.argv[1:]
    if argv and argv[0] not in COMMANDS and argv[0].startswith("-"):
        argv = ["render", *argv]
    elif not argv:
        argv = ["render"]

    args = _build_parser().parse_args(argv)
    explicit = _explicit_flags(argv)

    if args.list_voices:
        print(json.dumps(VIP_VOICES, ensure_ascii=False, indent=2) if args.json else
              "\n".join(f"{vid:16s}  {label}" for vid, label in VIP_VOICES.items()))
        return 0
    if args.list_covers:
        styles = list_cover_styles()
        print(json.dumps(styles, ensure_ascii=False, indent=2) if args.json else
              "\n".join(f"{item['id']:24s} [{item['category']:17s}] {item['name']}" for item in styles))
        return 0
    if args.list_styles:
        print(json.dumps({
            "subtitle_styles": {k: v["name"] for k, v in SUBTITLE_STYLES.items()},
            "text_animations": {k: v["name"] for k, v in TEXT_ANIM_PRESETS.items()},
            "anim_speeds": list(ANIM_SPEED_SCALES.keys()),
            "hook_frameworks": {k: v["name"] for k, v in HOOK_FRAMEWORKS.items()},
            "color_looks": {k: v["name"] for k, v in COLOR_LOOK_PRESETS.items()},
            "tone_profiles": list(VOICE_TONE_PROFILES.keys()),
            "audio_master_presets": {k: v["name"] for k, v in AUDIO_MASTER_PRESETS.items()},
            "platforms": {k: v["name"] for k, v in PLATFORM_PROFILES.items()},
            "aspects": ["source", *ASPECT_PRESETS.keys()],
            "bgm_moods": {k: v["name"] for k, v in BGM_MOODS.items()},
            "languages": {k: v["name"] for k, v in LANGUAGE_PROFILES.items()},
            "compliance_profiles": list(COMPLIANCE_PROFILES),
        }, ensure_ascii=False, indent=2))
        return 0

    # --- Standalone Compliance Check / Rewrite ---
    if args.command == "compliance":
        script_txt = args.text.strip() or args.script.strip() or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")
        cover_ov = [l.strip() for l in args.cover_lines.split("|") if l.strip()] if args.cover_lines else []
        prof = args.compliance if args.compliance != "none" else "tiktok_shop"
        if args.auto_safe_rewrite:
            res = auto_rewrite_compliant(
                script=script_txt, cover_lines=cover_ov, callouts=[], end_card=args.end_card, profile=prof,
            )
        else:
            res = audit_compliance({"script": script_txt, "cover_lines": cover_ov, "end_card": args.end_card}, profile=prof)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        passed = res["audit"]["passed"] if "audit" in res else res["passed"]
        return 0 if passed else 1

    # --- Doctor pre-flight diagnostics ---
    if args.command == "doctor":
        rep = run_doctor(Path(args.output), ping_api=args.ping_api)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            c = rep["checks"]
            print(f"SJ88 AutoCute v4 Doctor — ready={rep['ready_for_render']} issues={rep['issues']}")
            print(f"  Python:   {c['python']['version']}  packages={c['python']['packages']}")
            print(f"  FFmpeg:   nvenc={c['ffmpeg']['h264_nvenc']}  path={c['ffmpeg']['ffmpeg']}")
            print(f"  Compute:  cuda={c['compute']['cuda_available']} ({c['compute']['gpu_name']})  whisper_cache={c['compute']['whisper_cached_models']}")
            print(f"  Font:     {c['thai_font']['family']} (ttf={c['thai_font']['ttf_found']})")
            print(f"  API Keys: {c['api_keys']['count']} slots {[s['hint'] for s in c['api_keys']['slots']]}  ping={c['api_keys']['ping']}")
            print(f"  Storage:  {c['storage']['free_gb']} GB free  logged_runs={c['storage']['usage_log_entries']}")
        return 0 if rep["ok"] else 1

    # --- Voice Audition Lab ---
    if args.command == "audition":
        sample_text = args.text.strip() or args.script.strip() or "ทุกคนนน! วันนี้พามาลองซอสเคลือบไก่สูตรเผ็ด x2 แค่คลุกก็หอมฉ่ำน่ากินสุด ๆ!"
        v_list = [v.strip() for v in args.voices.split(",") if v.strip()] if args.voices else ["Zephyr", "Laomedeia", "Puck", "Fenrir"]
        res = run_voice_audition(
            sample_text, v_list, Path(args.output),
            tone_profile=args.tone_profile, delivery_style=args.delivery_style, target_lang=args.target_lang,
            tts_tagged_text=args.tts_tagged_text,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"OK [audition] — สร้างตัวอย่าง {len(res['voices'])} เสียงใน {res['elapsed_seconds']}s")
            for item in res["voices"]:
                print(f"  {item['voice']:12s} ({item['duration_seconds']}s) -> {item['wav']}")
            print(f"  HTML Player: {res['html_player']}")
        return 0

    # --- Verify ---
    if args.command == "verify":
        video_p = Path(args.video or args.input)
        srt_p = Path(args.srt) if args.srt else None
        script_txt = args.script or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")
        qa = run_qa_audit(
            final_mp4=video_p, clean_mp4=None, srt_path=srt_p,
            display_script=script_txt, tts_script=script_txt, asr_observed_text="",
            cover_receipt={"status": "unknown"}, allowed_context=args.note,
            qa_sheet_path=Path(args.output) / f"{video_p.stem}_qa_sheet.jpg", platform=args.platform,
        )
        print(json.dumps(qa, ensure_ascii=False, indent=2))
        return 0 if qa["passed"] else 1

    # --- Restyle (Tier 0) or Patch (Smart Tier 0 / Tier 1) ---
    if args.command in ("restyle", "patch"):
        if not args.cache:
            raise SystemExit(f"คำสั่ง {args.command} ต้องระบุ --cache (เช่น --cache output/.cache/VID_...)")
        cover_ov = [l.strip() for l in args.cover_lines.split("|") if l.strip()] if args.cover_lines else None
        callouts_ov = _parse_callouts(args.callouts, args.callouts_json) if (args.callouts or args.callouts_json) else None
        custom_ov = _parse_cover_custom(args.cover_custom) if args.cover_custom else None
        script_ov = (args.script or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")) if "script" in explicit else None

        if args.command == "patch":
            res = run_patch(
                Path(args.cache), Path(args.output),
                voice=args.voice if "voice" in explicit else None,
                voice_speed=args.voice_speed if "voice_speed" in explicit else None,
                voice_pitch=args.voice_pitch if "voice_pitch" in explicit else None,
                voice_gain_db=args.voice_gain_db if "voice_gain_db" in explicit else None,
                tone_profile=args.tone_profile if "tone_profile" in explicit else None,
                delivery_style=args.delivery_style if "delivery_style" in explicit else None,
                tts_tagged_text=args.tts_tagged_text if "tts_tagged_text" in explicit else None,
                script=script_ov,
                sfx=args.sfx if "sfx" in explicit else None,
                bgm_mood=args.bgm_mood if "bgm_mood" in explicit else None,
                bgm_path=Path(args.bgm) if ("bgm_path" in explicit and args.bgm) else None,
                target_lang=args.target_lang if "target_lang" in explicit else None,
                cover_style=args.cover_style if "cover_style" in explicit else None,
                cover_position=args.cover_position if "cover_position" in explicit else None,
                cover_duration=args.cover_duration if "cover_duration" in explicit else None,
                cover_duration_mode=args.cover_duration_mode if "cover_duration_mode" in explicit else None,
                cover_custom=custom_ov, cover_lines=cover_ov, callouts=callouts_ov,
                callout_bg=args.callout_bg if "callout_bg" in explicit else None,
                sub_style=args.sub_style if "sub_style" in explicit else None,
                sub_position=args.sub_position if "sub_position" in explicit else None,
                bilingual_sub=args.bilingual_sub if "bilingual_sub" in explicit else None,
                platform=args.platform if "platform" in explicit else None,
                text_anim=args.text_anim if "text_anim" in explicit else None,
                sub_anim=args.sub_anim if "sub_anim" in explicit else None,
                anim_speed=args.anim_speed if "anim_speed" in explicit else None,
                progress_bar=args.progress_bar if "progress_bar" in explicit else None,
                basket_cta=args.basket_cta if "basket_cta" in explicit else None,
                reaction_icons=args.reaction_icons if "reaction_icons" in explicit else None,
                watermark=args.watermark if "watermark" in explicit else None,
                logo_path=Path(args.logo) if ("logo_path" in explicit and args.logo) else None,
                logo_pos=args.logo_pos if "logo_pos" in explicit else None,
                end_card=args.end_card if "end_card" in explicit else None,
                end_card_sub=args.end_card_sub if "end_card_sub" in explicit else None,
                output_suffix=args.suffix or "patched",
                run_verify=not args.no_verify,
                api_keys_raw=args.api_keys,
            )
        else:
            res = run_restyle(
                Path(args.cache), Path(args.output),
                cover_style=args.cover_style if "cover_style" in explicit else None,
                cover_position=args.cover_position if "cover_position" in explicit else None,
                cover_duration=args.cover_duration if "cover_duration" in explicit else None,
                cover_duration_mode=args.cover_duration_mode if "cover_duration_mode" in explicit else None,
                cover_custom=custom_ov, cover_lines=cover_ov,
                enable_cover=not args.no_cover, callouts=callouts_ov,
                callout_bg=args.callout_bg if "callout_bg" in explicit else None,
                enable_callouts=not args.no_callouts,
                sub_style=args.sub_style if "sub_style" in explicit else None,
                sub_position=args.sub_position if "sub_position" in explicit else None,
                font_size=args.font_size if "font_size" in explicit else None,
                wordsub=(not args.phrase_sub) if "wordsub" in explicit else None,
                bilingual_sub=args.bilingual_sub if "bilingual_sub" in explicit else None,
                enable_subtitles=not args.no_subtitles,
                platform=args.platform if "platform" in explicit else None,
                animate_overlays=(not args.no_animate) if "animate_overlays" in explicit else None,
                text_anim=args.text_anim if "text_anim" in explicit else None,
                sub_anim=args.sub_anim if "sub_anim" in explicit else None,
                anim_speed=args.anim_speed if "anim_speed" in explicit else None,
                progress_bar=args.progress_bar if "progress_bar" in explicit else None,
                basket_cta=args.basket_cta if "basket_cta" in explicit else None,
                reaction_icons=args.reaction_icons if "reaction_icons" in explicit else None,
                watermark=args.watermark if "watermark" in explicit else None,
                logo_path=Path(args.logo) if ("logo_path" in explicit and args.logo) else None,
                logo_pos=args.logo_pos if "logo_pos" in explicit else None,
                end_card=args.end_card if "end_card" in explicit else None,
                end_card_sub=args.end_card_sub if "end_card_sub" in explicit else None,
                end_card_sec=args.end_card_sec if "end_card_sec" in explicit else None,
                font_name=args.font, output_suffix=args.suffix or "restyled",
                run_verify=not args.no_verify, api_keys_raw=args.api_keys,
            )

        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"OK [{res['mode']} Tier-{res.get('tier', 0)}] — เสร็จใน {res['elapsed_seconds']}s (skipped={res.get('stages_skipped')})")
            print(f"  MP4: {res['final_mp4']}")
            if res.get("qa", {}).get("qa_sheet"):
                print(f"  QA:  passed={res['qa']['passed']} warnings={res['qa']['warnings']} sheet={res['qa']['qa_sheet']}")
        return 0

    # --- Shared AutoCuteConfig for render, draft, translate, batch, watch ---
    outputs_raw = str(args.outputs).strip().lower()
    outputs_max = outputs_raw == "max"
    outputs_int = 1 if outputs_max else max(1, int(outputs_raw))
    script_override = args.script or (Path(args.script_file).read_text(encoding="utf-8").strip() if args.script_file else "")

    cfg = AutoCuteConfig(
        input_path=Path(args.input),
        output_dir=Path(args.output),
        outputs=outputs_int,
        outputs_max=outputs_max,
        variants=max(1, min(3, args.variants)),
        cut_mode=args.cut_mode,
        target_sec=args.target_sec,
        seg_min=args.seg_min,
        seg_max=args.seg_max,
        seed=args.seed,
        color_grade=not args.no_color_grade,
        platform=args.platform,
        aspect=args.aspect,
        fit_mode=args.fit,
        motion=args.motion,
        punch_zoom=args.punch_zoom,
        look=args.look,
        hook_framework=args.hook_framework,
        loop_ending=args.loop_ending,
        progress_bar=args.progress_bar,
        basket_cta=args.basket_cta,
        reaction_icons=args.reaction_icons,
        transition=args.transition,
        transition_sec=args.transition_sec,
        fit_pace=args.fit_pace,
        auto_trim_junk=args.auto_trim_junk,
        hook_best_shot=args.hook_best_shot,
        auto_rescue=args.auto_rescue,
        logo_path=Path(args.logo) if args.logo else None,
        logo_pos=args.logo_pos,
        logo_scale=args.logo_scale,
        end_card=args.end_card,
        end_card_sub=args.end_card_sub,
        end_card_sec=args.end_card_sec,
        target_lang=args.target_lang,
        bilingual_sub=args.bilingual_sub,
        sku=args.sku,
        audio_master=args.audio_master,
        highlight_keywords=args.highlight_keywords,
        compliance=args.compliance,
        auto_safe_rewrite=args.auto_safe_rewrite,
        export_matrix=parse_export_matrix(args.export_matrix),
        from_timeline=Path(args.from_timeline) if args.from_timeline else None,
        b_roll_path=Path(args.b_roll) if args.b_roll else None,
        ab_a_sec=args.ab_a_sec,
        ab_b_sec=args.ab_b_sec,
        chroma_bg=Path(args.chroma_bg) if args.chroma_bg else None,
        chroma_key=args.chroma_key,
        chroma_similarity=args.chroma_similarity,
        chroma_blend=args.chroma_blend,
        chroma_despill=args.chroma_despill,
        audio_mode=args.audio_mode,
        voice_file=Path(args.voice_file) if args.voice_file else None,
        dialogue=args.dialogue,
        voice_b=args.voice_b,
        trim_silence=not args.no_trim_silence,
        reduce_noise=not args.no_denoise,
        voice=args.voice,
        voices=[v.strip() for v in args.voices.split(",") if v.strip()] if args.voices else [],
        tone=args.tone,
        tone_profile=args.tone_profile,
        delivery_style=args.delivery_style,
        note=args.note,
        length_scale=args.length_scale,
        pronunciation_file=Path(args.pronunciation_file) if args.pronunciation_file else None,
        voice_speed=args.voice_speed,
        voice_pitch=args.voice_pitch,
        voice_gain_db=args.voice_gain_db,
        bgm_path=Path(args.bgm) if args.bgm else None,
        bgm_mood=args.bgm_mood,
        bgm_volume=args.bgm_volume,
        bgm_ducking=not args.no_bgm_ducking,
        sfx=args.sfx,
        sfx_volume=args.sfx_volume,
        mix_mode=args.mix,
        original_volume=args.original_volume,
        enable_cover=not args.no_cover,
        cover_style=args.cover_style,
        cover_position=args.cover_position,
        cover_duration=args.cover_duration,
        cover_duration_mode=args.cover_duration_mode,
        cover_custom=_parse_cover_custom(args.cover_custom),
        cover_source=args.cover_source,
        cover_lines_override=[l.strip() for l in args.cover_lines.split("|") if l.strip()] if args.cover_lines else [],
        enable_callouts=not args.no_callouts,
        callout_count=args.callout_count,
        callout_bg=args.callout_bg,
        callouts_override=_parse_callouts(args.callouts, args.callouts_json),
        animate_overlays=not args.no_animate,
        text_anim=args.text_anim,
        sub_anim=args.sub_anim,
        anim_speed=args.anim_speed,
        watermark=args.watermark,
        enable_subtitles=not args.no_subtitles,
        sub_style=args.sub_style,
        sub_position=args.sub_position,
        sub_position_explicit=("sub_position" in explicit),
        font_size=args.font_size,
        wordsub=not args.phrase_sub,
        font_name=args.font,
        script_override=script_override,
        tts_tagged_text=args.tts_tagged_text,
        from_draft=Path(args.from_draft) if args.from_draft else None,
        keep_cache=not args.no_cache,
        run_verify=not args.no_verify,
        self_retry_tts=not args.no_self_retry,
        export_html=not args.no_html,
        export_zip=args.zip,
        whisper_model=args.whisper_model,
        whisper_device=args.whisper_device,
        api_keys_raw=args.api_keys,
    )
    if args.preset:
        apply_preset_file(cfg, Path(args.preset), explicit)
    if args.save_preset:
        save_preset_file(cfg, Path(args.save_preset))

    if args.command == "clip-highlights":
        res = run_clip_highlights(
            cfg, count=args.highlights, min_sec=args.hl_min, max_sec=args.hl_max, source_lang=args.source_lang,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"OK [clip-highlights] — ตัดได้ {len(res['outputs'])} ไฮไลท์ใน {res['total_elapsed_seconds']}s")
            for o in res["outputs"]:
                hl = o.get("highlight") or {}
                print(f"  MP4: {o['final_mp4']}  (score={hl.get('viral_score')}, {hl.get('start')}..{hl.get('end')}s, {hl.get('title')})")
            if res.get("html_report"):
                print(f"  Gallery: {res['html_report']}")
            print(f"  Manifest: {res['manifest_path']}")
        return 0

    if args.command == "watch":
        res = run_watch(cfg, Path(args.inbox), Path(args.output), interval=args.interval, once=args.once)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else
              f"OK [watch] — processed_now={len(res['processed_now'])} total_tracked={res['total_tracked']}")
        return 0

    if args.command == "batch":
        res = run_batch(cfg, Path(args.input), resume=args.resume, export_zip=args.zip)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"OK [batch] — {res['jobs_total']} jobs (resumed={res['jobs_resumed']}, failed={res['jobs_failed']}, outputs={len(res['outputs'])}) ใน {res['total_elapsed_seconds']}s")
            if res.get("html_report"):
                print(f"  Gallery:  {res['html_report']}")
            if res.get("zip_export"):
                print(f"  ZIP:      {res['zip_export']['zip_path']}")
            print(f"  Manifest: {res['manifest_path']}")
        return 0 if res["ok"] else 1

    if args.command == "draft":
        draft = run_draft(cfg)
        if args.json:
            print(json.dumps(draft, ensure_ascii=False, indent=2))
        else:
            print(f"OK [draft] — เสร็จใน {draft['elapsed_seconds']}s (0 TTS, photo_mode={draft['photo_mode']}, platform={draft['platform']})")
            print(f"  Draft:   {draft['draft_path']}")
            print(f"  Preview: {draft['cover_preview_jpg']}")
            print(f"  Display: {draft['display_script']}")
            print(f"  Cover:   [{' / '.join(draft['cover_lines'])}]")
        return 0

    manifest = run_translate(cfg, source_lang=args.source_lang) if args.command == "translate" else run_autocute(cfg)
    if args.json:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        tag = "translate" if args.command == "translate" else "render"
        print(f"OK [{tag}] — เสร็จใน {manifest['total_elapsed_seconds']}s ({len(manifest['outputs'])} คลิป)")
        for out in manifest["outputs"]:
            print(f"  MP4:     {out['final_mp4']} ({out.get('cut_mode', '-')}, {len(out.get('cut_segments') or [])} shots, platform={out.get('platform')}, aspect={out.get('aspect', '9:16')})")
            if out.get("voice_wav"):
                pacing_s = (out.get("pacing") or {}).get("strategy", "reused")
                sfx_u = (out.get("sfx") or {}).get("sfx_used", False)
                print(f"  Audio:   {out['voice_wav']} ({(out.get('tts') or {}).get('voice', '-')}, master={out.get('audio_master', '-')}, pacing={pacing_s}, sfx={sfx_u})")
            if out.get("compliance"):
                comp = out["compliance"]
                print(f"  Comply:  profile={comp.get('profile')} passed={comp.get('passed')} blockers={comp.get('blocker_count', 0)} warnings={comp.get('warning_count', 0)}")
            if out.get("timeline_json"):
                print(f"  Timeline:{out['timeline_json']}")
            if out.get("branding", {}).get("end_card", {}).get("applied"):
                print(f"  CTA:     {out['branding']['end_card']['cta_text']} ({out['branding']['end_card']['duration_seconds']}s)")
            qa = out.get("qa") or {}
            if not qa.get("skipped"):
                print(f"  QA:      passed={qa.get('passed')} sim={qa.get('pronunciation_similarity')} LUFS={qa.get('audio', {}).get('integrated_lufs')} warnings={qa.get('warnings')} sheet={qa.get('qa_sheet')}")
        if manifest.get("html_report"):
            print(f"  Gallery: {manifest['html_report']}")
        if manifest.get("zip_export"):
            print(f"  ZIP:     {manifest['zip_export']['zip_path']}")
        print(f"  Manifest: {manifest['manifest_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
