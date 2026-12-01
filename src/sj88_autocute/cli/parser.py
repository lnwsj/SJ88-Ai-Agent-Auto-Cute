"""argparse definition of all 12 subcommands and flags plus the explicit-flag map."""
from __future__ import annotations

import json
from pathlib import Path

import argparse
from sj88_autocute.audio_dsp import AUDIO_MASTER_PRESETS
from sj88_autocute.compliance import COMPLIANCE_PROFILES
from sj88_autocute.cover import sanitize_cover_custom
from sj88_autocute.google_tts_38 import VOICE_TONE_PROFILES
from sj88_autocute.media import COLOR_LOOK_PRESETS
from sj88_autocute.platform_safe import ASPECT_PRESETS, PLATFORM_PROFILES
from sj88_autocute.subtitles import SUBTITLE_STYLES
from sj88_autocute.text_anim import ANIM_SPEED_SCALES, TEXT_ANIM_PRESETS
from sj88_autocute.translator import LANGUAGE_PROFILES
from sj88_autocute.vision_script import HOOK_FRAMEWORKS
from sj88_autocute.voice_lab import BGM_MOODS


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


def _parse_fx_json(raw: str) -> list[dict]:
    """Product FX events: inline JSON or a path to a JSON file (`[{"kind": "sparkle", "box": [...], "at": "..."}]`)."""
    if not raw.strip():
        return []
    p = Path(raw)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw
    data = json.loads(text)
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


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
    p.add_argument("--zoom-max", type=float, default=1.26,
                   help="ซูมสูงสุดของ Ken Burns/Punch-Zoom (ค่าเดิม 1.26; ใช้ 1.8-2.0 เมื่อต้นฉบับ 4K แต่ output 1080p — ตัดจากภาพความละเอียดสูงก่อนย่อ จึงคม)")
    p.add_argument("--exposure", choices=["off", "auto"], default="off",
                   help="ปรับแสงอัตโนมัติก่อนเกรดสี: ภาพมืด -> ยกขึ้น, ภาพโปร่งเกิน -> กดลงเบา ๆ, ไฮไลท์ทะลุ -> ม้วนยอด (auto)")
    p.add_argument("--censor-json", default="",
                   help="จุดที่ต้องปิดด้วยสติ๊กเกอร์ (เช่น QR Code): JSON หรือพาธไฟล์ [{at: วินาที, box: [x1, y1, x2, y2] 0..1}]")
    p.add_argument("--look", choices=sorted(COLOR_LOOK_PRESETS.keys()), default="standard", help="โทนสีเกรดภาพ: standard, appetizing_warm, viral_vivid, clean_beauty, tech_punch, film_moody, teal_orange")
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
    p.add_argument("--seg-min", type=float, default=3.0)
    p.add_argument("--seg-max", type=float, default=5.0)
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
    p.add_argument("--speech-denoise", choices=("auto", "df", "fftdn", "off"), default="auto",
                   help="ตัวตัดเสียงรบกวนของคลิปที่พูดเอง (--audio-mode original): auto = DeepFilterNet3 เมื่อติดตั้งแล้ว ไม่งั้น afftdn")
    p.add_argument("--voice", default="Zephyr", help="รหัสเสียง Google TTS 3.8 (30 เสียง)")
    p.add_argument("--voices", default="", help="รายการเสียงคั่นด้วยจุลภาค (สำหรับหลายคลิปหรือ audition)")
    p.add_argument("--tone", default="รีวิวสายกิน/ขายของ สดใส เป็นกันเอง น่าลอง")
    p.add_argument("--tone-profile", default="tiktok", choices=sorted(VOICE_TONE_PROFILES.keys()))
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
    p.add_argument("--sfx", action="store_true", help="เปิดเสียง SFX (pop, whoosh, whoosh_out, impact_sub, riser, ding_cta, swish, boing, zip, boom, ding)")
    p.add_argument("--sfx-volume", type=float, default=0.20)
    p.add_argument("--mix", choices=["replace", "mix"], default="replace")
    p.add_argument("--original-volume", type=float, default=0.15)

    # Cover, Custom Cover, Callouts, Watermark
    p.add_argument("--no-cover", action="store_true")
    p.add_argument("--cover-style", default="quality_red_ticket")
    p.add_argument("--cover-position", choices=["auto", "top", "center", "bottom"], default="auto")
    p.add_argument("--cover-scale", type=float, default=1.0, help="ขนาดปกเมื่อระบุ --cover-position ชัดเจน: 1.0 = ก้อนเต็ม, 0.72 = กะทัดรัด (close-up ที่ชื่อสินค้าอยู่กลางจอ)")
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
    p.add_argument("--fx-json", default="", help="เอฟเฟกต์บนวัตถุในภาพ (sparkle ประกาย / shine แสงเงา / flame เปลวไฟ): JSON หรือพาธไฟล์ JSON [{kind, box, at|start, dur, count}]")
    p.add_argument("--no-animate", action="store_true")
    p.add_argument("--text-anim", choices=sorted(TEXT_ANIM_PRESETS.keys()), default="slide_alt", help="อนิเมชั่นตัวหนังสือวิ่งเข้าออก (slide_alt, slide_lr, slide_rl, whip_pan, slide_up, drop_in, zoom_pop, pop, blur_zoom, bounce_drop, flip_in, none)")
    p.add_argument("--sub-anim", choices=["", *sorted(TEXT_ANIM_PRESETS.keys())], default="", help="อนิเมชั่นแยกเฉพาะซับไตเติล (ว่าง=ใช้ตาม --text-anim)")
    p.add_argument("--anim-speed", choices=sorted(ANIM_SPEED_SCALES.keys()), default="normal", help="ความเร็วอนิเมชั่นตัวหนังสือ (fast, normal, smooth)")
    p.add_argument("--watermark", default="")

    # Subtitles, QA, Utilities
    p.add_argument("--no-subtitles", action="store_true")
    p.add_argument("--sub-style", default="karaoke", choices=sorted(SUBTITLE_STYLES.keys()))
    p.add_argument("--sub-position", type=int, default=84)
    p.add_argument("--font-size", type=int, default=0)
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
        "--tone": "tone", "--tone-profile": "tone_profile", "--delivery-style": "delivery_style",
        "--target-lang": "target_lang", "--bilingual-sub": "bilingual_sub",
        "--voice-speed": "voice_speed", "--voice-pitch": "voice_pitch", "--voice-gain-db": "voice_gain_db",
        "--bgm": "bgm_path", "--bgm-mood": "bgm_mood", "--bgm-volume": "bgm_volume", "--no-bgm-ducking": "bgm_ducking",
        "--sfx": "sfx", "--sfx-volume": "sfx_volume",
        "--cover-style": "cover_style", "--cover-position": "cover_position", "--cover-scale": "cover_scale",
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
        "--motion": "motion", "--punch-zoom": "punch_zoom", "--look": "look", "--zoom-max": "zoom_max", "--exposure": "exposure", "--censor-json": "censor",
        "--hook-framework": "hook_framework", "--loop-ending": "loop_ending",
        "--progress-bar": "progress_bar", "--basket-cta": "basket_cta", "--reaction-icons": "reaction_icons",
        "--transition": "transition", "--transition-sec": "transition_sec",
        "--fit-pace": "fit_pace", "--watermark": "watermark", "--script": "script", "--script-file": "script",
        "--audio-master": "audio_master", "--highlight-keywords": "highlight_keywords",
        "--compliance": "compliance", "--auto-safe-rewrite": "auto_safe_rewrite",
        "--fx-json": "fx_events",
    }
    found: set[str] = set()
    for token in argv:
        key = token.split("=", 1)[0]
        if key in flag_map:
            found.add(flag_map[key])
    return found
