# 🎬 SJ88 AI Agent Auto Cute (v6 Viral Edition + Kinetic Motion)

คู่มือทำคลิปผ่านแชท · [เติมข้อความ Shopee ในกรอบ 3:4](docs/SHOPEE_TEXT_WORKFLOW.md) · [Workflow คลิปเดี่ยว ซูมและพากย์ Google](docs/SINGLE_TAKE_WORKFLOW.md) · [AutoCute Workflow Program: start/status/resume และกู้ run เดิม](docs/AUTOCUTE_WORKFLOW_PROGRAM.md) · [workflow ปก ซับ และเสียง](docs/CHAT_REELS_WORKFLOW.md) · [คู่มือ CTA เสียงและซับ](docs/CTA_AUDIO_SUBTITLE_PLAYBOOK.md) · [AutoCute ตัดภาพก่อน วางเสียงตามภาพ ตรวจชิ้นส่วนก่อนส่ง และทำตารางทุกครั้ง](docs/NONREPEAT_WORKFLOW.md)

**เอนจินและสกิลตัดต่อวิดีโอสั้นเชิงพาณิชย์ระดับสตูดิโอ (TikTok / Instagram Reels / YouTube Shorts / 1:1 / 4:5)** สำหรับทั้งผู้ใช้งานทั่วไปและ **AI Agent**
ต่อยอดจากเวิร์กโฟลว์จริงของ **Voice8 (`voice8.cutdee.com`)** ผสานพลัง **Gemini 3.8 Vision/Script (`gemini-3.8-flash`)**, **Google TTS 3.8 (`gemini-3.8-flash-tts`)**, **Hormozi Active-Word Pop Pill**, **Viral Hook Frameworks**, **Faster-Whisper CUDA**, **FFmpeg NVENC** และ **Native Local MCP Server (JSON-RPC 2.0)** ในตัวเดียว

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#ความต้องการระบบและการติดตั้ง)
[![Google TTS 3.8](https://img.shields.io/badge/Google%20TTS-3.8%20(30%20Voices)-4285F4?logo=google&logoColor=white)](.agents/skills/sj88-auto-cute/references/catalog.md)
[![MCP Server](https://img.shields.io/badge/MCP%20Server-9%20Typed%20Tools-10B981)](docs/MCP_AND_AGENT_GUIDE.md)
[![Tests](https://img.shields.io/badge/Tests-Unit%20%2B%20Integration-22C55E)](#การทดสอบระบบ-unit-tests--qa)

---

## 🖼️ ตัวอย่างผลงานจริง (Visual Showcase)

### 0. v6 Viral Edition ครบชุด (Frame-0 ปกนิ่งแล้ววิ่งออก + ซับกล่องเด้ง Hormozi + ไอคอนไฟ/ดาว + ป้ายชี้ตะกร้าเหลือง + Progress Bar + โทนอาหารฉ่ำ `appetizing_warm`)
![v6 Viral Edition Showcase Strip](docs/assets/v6_viral_strip.jpg)

### 1. ตัวหนังสืออนิเมชั่นวิ่งเข้า-ออกเฟรมต่อเฟรม (`--text-anim slide_alt`)
ปก 3 บรรทัดพร้อมป้ายริบบิ้น/ตั๋ว (บรรทัด 1 ซ้าย → บรรทัด 2 ขวา → บรรทัด 3 ซ้าย ไล่จังหวะ 70ms) + ซับคาราโอเกะ 2 ภาษา วิ่งเข้า-หยุด-วิ่งออกเป๊ะระดับพิกเซล:

![Kinetic Text Enter Hold Exit Strip](docs/assets/anim_motion_strip.jpg)

### 2. ป้าย Callout ตามภาพ + ซับไฮไลท์คำขาย + CTA End-Card ท้ายคลิป
ป้าย Callout แดงวิ่งเข้าซ้าย → หยุดเหนือซองสินค้า → วิ่งออกขวา + ไฮไลท์คำขาย (`ทำง่าย`, `ความฉ่ำ`, `ต้องลอง!`) + การ์ดปิดการขาย `กดตะกร้าเลย!`:

![Callout Subtitle and CTA Motion Strip](docs/assets/anim_callout_cta_strip.jpg)

### 3. QA Contact Sheet พร้อมเส้นโซนปลอดภัย TikTok UI HUD & Export Matrix 1:1 ในคำสั่งเดียว
| TikTok 9:16 Safe-Zone (`-14.3 LUFS`, `QA Passed`) | Clean 1:1 Square Export Matrix (`0 Extra TTS!`) |
| :---: | :---: |
| ![TikTok QA Contact Sheet](docs/assets/qa_sheet_tiktok.jpg) | ![Clean 1:1 QA Contact Sheet](docs/assets/qa_sheet_1x1.jpg) |

---

## 📚 สารบัญเอกสารทั้งหมด (Documentation Index)

| เอกสาร | รายละเอียด |
| :--- | :--- |
| **[README.md](README.md)** *(หน้านี้)* | ภาพรวมทั้งระบบ, การติดตั้ง, 12 คำสั่งหลัก, สูตรใช้งานจริง 10 รูปแบบ และผังโปรเจกต์ |
| **[docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md)** | คู่มือคำสั่งและแฟล็กครบทุกตัว (100+ Flags) + โครงสร้างไฟล์ JSON/CSV ทั้งหมด |
| **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** | สถาปัตยกรรมภายในเชิงลึกครบ **29 โมดูล**, อัลกอริทึมเสียง/ภาพ/ซับ/อนิเมชั่น และ Smart 3-Tier Cache |
| **[docs/SHOPEE_TEXT_WORKFLOW.md](docs/SHOPEE_TEXT_WORKFLOW.md)** | รับโฟลเดอร์ เติมข้อความในกรอบกลาง 3:4 คงเวลาเฟรมและเสียงเดิม พร้อมตรวจและส่งออก MP4 |
| **[docs/SINGLE_TAKE_WORKFLOW.md](docs/SINGLE_TAKE_WORKFLOW.md)** | คลิปเดี่ยวคงเวลาและจำนวนเฟรม ตั้งจังหวะซูม เขียนบทขายจากสินค้าจริง Google TTS 3.8 ซับไทย–อังกฤษ CTA และส่ง MP4 |
| **[docs/CTA_TWO_SETS_WORKFLOW.md](docs/CTA_TWO_SETS_WORKFLOW.md)** | รับโฟลเดอร์ MP4 ที่พากย์แล้ว ทำชุดมี CTA กับชุดตัดเสียงและซับ CTA พร้อมเปิดตรวจทั้งสองชุด |
| **[docs/AUTOCUTE_WORKFLOW_PROGRAM.md](docs/AUTOCUTE_WORKFLOW_PROGRAM.md)** | โปรแกรม `start/status/resume/adopt`, checkpoint, lock, source hash, gates, recovery, รายงานคู่ UI/API และวิธีทดสอบ |
| **[docs/REBUILD_FROM_FOOTAGE.md](docs/REBUILD_FROM_FOOTAGE.md)** | ขั้นตัดภาพก่อน เขียนบท/เจนปกทีหลัง พากย์ ซับสองภาษา ตรวจและส่งออก |
| **[docs/RELIABILITY_AND_PLATFORM_UPGRADES.md](docs/RELIABILITY_AND_PLATFORM_UPGRADES.md)** | **อัปเกรดแพลตฟอร์ม 10 ข้อแบบละเอียด**: path sanitize, ApiKeyRing, frames, Whisper warm, parallel TTS, usage ledger, preset validate, TypedDict, integration tests, pipeline split |
| **[docs/MCP_AND_AGENT_GUIDE.md](docs/MCP_AND_AGENT_GUIDE.md)** | คู่มือเชื่อมต่อ MCP Server (9 Tools) สำหรับ Antigravity, Claude Desktop, Cursor, Codex และสคริปต์ |
| **[docs/PRODUCTION_PLAYBOOK.md](docs/PRODUCTION_PLAYBOOK.md)** | คู่มือโปรดักชัน v6 Viral ฉบับจริง: สูตร AutoCute Max ตามหมวดสินค้า, Multi-Key Pool, EXTRA_WORDS, QA & Benchmark |
| **[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)** | ตารางค่ามาตรฐาน QA Gate + วิธีแก้ปัญหาที่พบบ่อย (FFmpeg, CUDA, 429/`Retry-After`, Whisper warm, preset enum, cache schema, Compliance) |
| **[.agents/skills/sj88-auto-cute/SKILL.md](.agents/skills/sj88-auto-cute/SKILL.md)** | ไฟล์สกิลหลักสำหรับ AI Agent เรียกใช้งานอัตโนมัติ |
| **[.agents/skills/sj88-auto-cute/references/catalog.md](.agents/skills/sj88-auto-cute/references/catalog.md)** | แคตตาล็อกเต็ม: 30 เสียงพากย์, 55 ปก, 8 ซับ, 9 อนิเมชั่น, 4 Audio Master, 4 BGM, 7 ภาษา, 5 กฎ Compliance |

---

## 🏗️ ผังการทำงานภาพรวม (End-to-End Pipeline Architecture)

```mermaid
flowchart TD
    IN["Input: Video(s) / Product Photos / Long Live / CSV Batch"] --> PRE["Pre-Flight: Media Discovery + CV Shot Scorer + Green Screen"]
    PRE --> VIS["Gemini 3.8 Vision: OCR + Product ROI Boxes + Script + Callouts + Social Pack"]
    VIS --> COMP{"Compliance Guard\n(TikTok Shop / Shopee / อย. ไทย)"}
    COMP -- "--auto-safe-rewrite" --> NORM["Dual-Track Thai Normalizer\n(Display Text vs Spoken TTS Text)"]
    COMP -- "Pass / Off" --> NORM
    NORM --> TTS["Google TTS 3.8 (gemini-3.8-flash-tts)\n30 Voices · Key-Ring Auto-Failover · 2-Speaker Dialogue"]
    TTS --> DSP["Commercial Vocal Mastering + Mood BGM + Procedural SFX\n(normalize=0 + Sidechain Ducking + Post-Mix Loudnorm -14.5 LUFS)"]
    DSP --> ASR["Faster-Whisper CUDA Alignment\n+ Zero-Drift Dual-Track Sequence Mapper + Auto-Fit Pacing"]
    ASR --> CUT["Beat-Synced / AutoCute Max / A-B-Roll / Photo-to-Reel\nSmart Auto-Reframe + Ken Burns + xfade"]
    CUT --> ASS["Kinetic ASS Engine (text_anim.py)\nAdaptive 3-Dir Face/Product Cover (55 Templates)\nClause-Aware Thai WordSub + Keyword Pop + Bilingual EN"]
    ASS --> BURN["NVENC / x264 Burn + PNG Logo + Animated CTA End-Card"]
    BURN --> MAT["One-Shot Multi-Platform Export Matrix\n(TikTok / Reels / Shorts / 1:1 / 4:5 — 0 Extra TTS!)"]
    MAT --> QA["Automated QA Gate + 5-Panel Contact Sheet\n+ Editable *_timeline.json + report.html + Verified ZIP"]
```

---

## ✨ ความสามารถครบทั้ง 21 ด้าน (v1 → v5 + Kinetic Motion)

### 🎞️ การตัดต่อ, ภาพ และการรีเฟรม (Video Editing & Computer Vision)
1. **Beat-Synced Cutting & AutoCute Max Planner**: ตัดสลับมุมกล้องตรงจังหวะหยุดหายใจจาก Whisper Word Timestamps + โหมด `--outputs max` คำนวณจำนวนคลิปสูงสุดที่ไม่ซ้ำฟุตเทจ
2. **Photo-to-Reel (`photo_reel.py`)**: โยนโฟลเดอร์รูปสินค้า 1–12 รูป สร้างคลิปขายของ 9:16 พร้อม Ken Burns, `xfade`, พากย์, ซับ และ CTA อัตโนมัติ
3. **CV Shot Quality Scorer (`shot_scorer.py`)**: วัดความคม (Laplacian), แสง/สี และจุดเปลี่ยนฉาก — ตัดหัวท้ายเบลอ/มืด (`--auto-trim-junk`), ดึงช็อตสวยที่สุดเปิดหัว 2 วิแรก (`--hook-best-shot`) และแก้แสงมืดอัตโนมัติ (`--auto-rescue`)
4. **Long-Video Viral Highlight Clipper (`clip-highlights`)**: โยนคลิปรีวิวยาว/ไลฟ์สด/พอดแคสต์ → Whisper ถอดเสียงพร้อมเวลา → Gemini ให้คะแนนไวรัลคัด N ช่วงพีค → ตัดเป็นคลิปสั้น 9:16 พร้อมปก ซับ และ HTML Gallery
5. **Smart Auto-Reframe & Platform Safe-Zones**: แปลง `9:16`, `4:5`, `1:1`, `16:9` (`smart_crop` / `blur_pad`) พร้อมล็อกโซนปลอดภัยหลบปุ่ม UI ของ **TikTok / Reels / Shorts**
6. **A/B-Roll, Green Screen & Ken Burns/xfade**: สลับฟุตเทจ B-Roll (`--b-roll`), ตัดฉากเขียว (`--chroma-bg` + despill), ซูมแพน Ken Burns และทรานซิชัน `fade|whip|zoom`

### ✍️ ตัวหนังสือ, ปก, ซับไตเติล และอนิเมชั่น (Typography & Kinetic Motion)
7. **Kinetic Text Enter/Exit Engine (`text_anim.py`) — 9 รูปแบบ**: ปก 3 บรรทัดพร้อมป้ายริบบิ้น, Callout, ซับไทย/2 ภาษา และ CTA End-Card วิ่งเข้า-หยุด-วิ่งออกพร้อมกันเป๊ะระดับพิกเซล (`slide_alt`, `slide_lr`, `slide_rl`, `whip_pan`, `slide_up`, `drop_in`, `zoom_pop`, `pop`, `none`) + แยกอนิเมชั่นซับ (`--sub-anim`) + ปรับสปีด (`--anim-speed`)
8. **คลังปก Voice8 55 แบบ + Custom Cover รายบรรทัด + Adaptive หลบหน้า 3 ทิศ**: ตรวจจับใบหน้า (หน้าตรง + หันซ้าย/ขวา ยืนยันข้ามเฟรม) และกรอบสินค้าจาก Gemini Vision เพื่อจัดวางปกและ Callout ไม่ทับหน้า/โลโก้ พร้อมโหมดระยะเวลา `intro_3s|intro_5s|full|custom`
9. **Clause-Aware Thai WordSub + Keyword Pop-Highlight**: ตัดคำไทยแบบเข้าใจวลี ไม่ตัดคำประสมขาด (`เผ็ดจี๊ด`, `จัดเต็ม`, `กลมกล่อม`) และไม่ทิ้งคำเชื่อม/คำนำหน้าลอยท้ายบรรทัด (`แค่`, `หรือ`, `ความ`, `การ`) พร้อมเน้นสีแดง/ทองอัตโนมัติที่คำขาย (`--highlight-keywords auto`)
10. **Dual-Track Alignment & Bilingual Dual-Line Subtitles**: แยกข้อความแสดงบนจอ (`PURE FOODS สูตรเผ็ด x2 500 ml`) ออกจากข้อความอ่านออกเสียง (`เพียวฟู้ดส์ สูตรเผ็ด คูณสอง ห้าร้อย มิลลิลิตร`) ซิงก์ตรงทุกคำไม่เพี้ยน + ซับแปลบรรทัดที่ 2 (`--bilingual-sub en|zh|ja|ko|vi|id|th`)

### 🎙️ เสียงพากย์, มาสเตอร์ริ่ง, ดนตรี และหลายภาษา (Voice, Mastering & Localization)
11. **Google TTS 3.8 (`gemini-3.8-flash-tts`) 30 เสียง + Key-Ring Failover**: สลับ API key อัตโนมัติเมื่อติด 429/5xx พร้อมโหมด 2 เสียงถาม-ตอบ (`--dialogue --voice-b`), เสียงต้นฉบับ (`--audio-mode original`) และเสียงอัดเอง (`--voice-file`)
12. **Commercial Vocal Mastering (`--audio-master`) + แก้บั๊ก `amix -6 dB`**: 4 พรีเซ็ต (`tiktok_punch`, `broadcast`, `podcast_warm`, `asmr_soft`) ใช้ `amix:normalize=0` + Sidechain Ducking + Post-Mix `loudnorm` ให้เสียงดังคมชัด `-14.5 LUFS` แม้ผสม BGM และ SFX
13. **Voice Audition Lab (`audition`) + Thai Delivery Translator + Mood BGM & SFX**: ลองฟังเทียบ 3–6 เสียงใน 5 วิผ่าน `audition.html`, พิมพ์สั่งอารมณ์พากย์เป็นภาษาไทยได้ตรงๆ (`--delivery-style "ผู้หญิงวัยรุ่น สดใส ตื่นเต้นตอนท้าย"`), สร้าง BGM ปลอดลิขสิทธิ์ในตัว (`upbeat|lofi|cooking|luxury`) และ SFX `pop/whoosh/chime`
14. **Cross-Language Auto-Dubbing (`translate`)**: ถอดเสียงคลิปต่างประเทศ → แปลและปรับจังหวะให้พอดีความยาววิดีโอ → พากย์ทับใน 7 ภาษา (`th`, `en`, `zh`, `ja`, `ko`, `vi`, `id`)
15. **Auto-Fit Pacing Controller**: ปรับสปีดเสียง/เทมโปวิดีโอหรือกระชับสคริปต์อัตโนมัติให้จบลงตัวพอดีคลิป ไม่มีภาพวนลูป

### 🛡️ คอมเมิร์ซ, การตลาด และระบบปฏิบัติการสำหรับ AI Agent (Commerce & Agent Ops)
16. **Thai E-Commerce Ad Compliance Guard (`compliance`)**: ตรวจคำต้องห้าม **TikTok Shop / Shopee Video / อย. ไทย** ก่อนยิง TTS + รีไรท์ให้ปลอดภัยอัตโนมัติ (`--auto-safe-rewrite`)
17. **One-Shot Multi-Platform Export Matrix (`--export-matrix`)**: ส่งออกหลายแพลตฟอร์ม/สัดส่วนพร้อมกัน (เช่น `tiktok,reels,shorts,clean:1:1`) โดย **0 Extra Vision / 0 Extra TTS / 0 Extra Whisper**
18. **Editable Storyboard Timeline JSON (`*_timeline.json` / `--from-timeline`)**: ส่งออกไฟล์ไทม์ไลน์มาตรฐานแก้ไขสคริปต์/ช็อต/Callout/SFX แล้วเรนเดอร์ซ้ำได้ทันที
19. **Native Local MCP Server (`scripts/mcp_server.py`)**: JSON-RPC 2.0 ผ่าน stdio ไม่ต้องลงแพ็กเกจเพิ่ม เปิด 9 ทูลให้ AI Agent เรียกตรงๆ
20. **Smart 3-Tier `patch` & `restyle` + Brand Presets + Hook A/B/C + Social Pack + PNG Logo + CTA End-Card**: แก้ปก/ซับ/อนิเมชั่นใน ~4–13 วิ (`Tier 0`, 0 API) หรือเปลี่ยนเสียง/สคริปต์ใน ~12 วิ (`Tier 1`, ใช้ `cut_base.mp4` เดิม) + แตก 3 เวอร์ชัน Hook A/B/C ใน 1 Vision call
21. **Production Factory & Automated QA Gate**: `doctor` ตรวจเครื่อง, Atomic SQLite `--sku` naming, Resumable `batch --resume` (CSV/JSON/Folder), `watch` daemon, `.usage_log.jsonl`, QA Gate + 5-Panel Contact Sheet, `report.html` และ Verified ZIP (`SHA256SUMS.txt`)

---

## ⚙️ ความต้องการระบบและการติดตั้ง (Installation & Setup)

### ความต้องการขั้นต่ำ
- **OS**: Windows 10/11 (รองรับ Linux/macOS ด้วยเช่นกัน)
- **Python**: `3.11+` (`py -3.11`)
- **FFmpeg & FFprobe**: มีใน `PATH` หรือติดตั้งไว้ในระบบ (ระบบตรวจจับ `h264_nvenc` บน GPU NVIDIA อัตโนมัติ และสลับเป็น `libx264` หากไม่มี GPU)
- **GPU (แนะนำ)**: NVIDIA CUDA สำหรับ Faster-Whisper และ NVENC (รันบน CPU ได้อัตโนมัติหากไม่มี CUDA)
- **ฟอนต์ภาษาไทย**: ระบบตรวจหา `Bai Jamjuree`, `Kanit`, `Prompt`, `Sarabun`, `Noto Sans Thai`, `Tahoma` จาก Windows Fonts อัตโนมัติ (หรือระบุเองด้วย `--font`)

### ขั้นตอนติดตั้ง (3 นาทีพร้อมใช้งาน)

```powershell
# 1) Clone repo และเข้าโฟลเดอร์
git clone https://github.com/lnwsj/SJ88-Ai-Agent-Auto-Cute.git
cd SJ88-Ai-Agent-Auto-Cute

# 2) ติดตั้ง Python dependencies
py -3.11 -m pip install -r requirements.txt

# 3) ตั้งค่าคีย์ Google API (ห้าม commit ไฟล์ .env — ถูกกันไว้ใน .gitignore แล้ว)
Copy-Item .env.example .env
# เปิด .env แล้วใส่คีย์ของคุณ:
# GOOGLE_TTS_API_KEYS=KEY_1,KEY_2,KEY_3

# 4) ตรวจความพร้อมเครื่อง + ทดสอบคีย์ API จริง
py -3.11 scripts/autocute.py doctor --ping-api
```

> [!CAUTION]
> **ความปลอดภัยคีย์ API**: เก็บคีย์ Google API ไว้เฉพาะในไฟล์ `.env` ภายในเครื่องเท่านั้น (ไฟล์ `.env` ถูกกันไว้ใน `.gitignore`) ห้ามวางคีย์ลงในโค้ด, Preset JSON หรือคอมมิตขึ้น Git เด็ดขาด

---

## 🚀 12 คำสั่งหลัก (Subcommands Quick Reference)

เรียกใช้งานผ่าน `py -3.11 scripts/autocute.py <command> [flags]` (หากไม่ระบุ `<command>` จะถือเป็น `render` โดยอัตโนมัติ)

| คำสั่ง | หน้าที่ | การใช้ API / ความเร็ว |
| :--- | :--- | :--- |
| **`doctor`** | ตรวจ FFmpeg/NVENC, CUDA/Whisper, ฟอนต์ไทย, พื้นที่ดิสก์ และเช็กคีย์แบบปิดบัง (`--ping-api`) | 0–1 วิ · 0 TTS |
| **`compliance`** | ตรวจคำต้องห้าม TikTok Shop / Shopee / อย. ไทย (`--auto-safe-rewrite` แก้อัตโนมัติ) | 0 API (หรือ 1 text call) |
| **`audition`** | พากย์ประโยคตัวอย่าง 2–6 เสียงขนานกัน + สร้างหน้าเว็บฟังเทียบ `audition.html` | ~4 วิ · สั้นมาก |
| **`draft`** | วิเคราะห์ภาพด้วย Vision + เขียนสคริปต์/Social Pack + ภาพพรีวิวปกจริง `*_cover_preview.jpg` | Vision เท่านั้น (0 TTS) |
| **`render`** | เรนเดอร์เต็มระบบ (วิดีโอ หรือ Photo-to-Reel) + Export Matrix + Timeline + QA + ZIP | Vision + TTS + Whisper |
| **`restyle`** | **Tier 0** เปลี่ยนปก/อนิเมชั่น/ซับ/แพลตฟอร์ม/โลโก้/CTA จากแคชเดิมทันที | **~4–13 วิ · 0 API / 0 TTS** |
| **`patch`** | แก้เฉพาะจุดอัจฉริยะ: **Tier 0** (ทับข้อความ) หรือ **Tier 1** (เปลี่ยนเสียง/สคริปต์ใช้ `cut_base.mp4` เดิม) | ~4 วิ (T0) / ~12 วิ (T1) |
| **`translate`** | ถอดเสียงคลิปต่างประเทศ (`--source-lang`) → แปลและพากย์ลง `--target-lang` พร้อมซับ | Whisper + Gemini + TTS |
| **`clip-highlights`** | ตัดคลิปรีวิวยาว/ไลฟ์สดเป็นคลิปสั้นไวรัล N ช่วงพร้อมปก ซับ และ HTML Gallery | Whisper + 1 rank call |
| **`batch`** | ผลิตคลิปจำนวนมากจากโฟลเดอร์ หรือไฟล์ CSV/JSON พร้อม `--resume` ข้ามงานเดิมด้วย SHA256 | ข้ามงานเสร็จแล้วอัตโนมัติ |
| **`watch`** | เฝ้าโฟลเดอร์ `--inbox` เมื่อโยนไฟล์ใหม่เข้ามาจะตัดต่อส่งไป `--output` อัตโนมัติ (`--once` ได้) | ทำงานอัตโนมัติเมื่อมีไฟล์ |
| **`verify`** | ตรวจสอบคุณภาพ MP4/SRT เดี่ยวๆ (LUFS, True Peak, คำตกหล่น, QA Contact Sheet) | 0 API |

---

## 🧪 10 สูตรคำสั่งใช้งานจริง (Copy-Paste Production Recipes)

### สูตร 1: เรนเดอร์โปรดักชันครบชุด + ตัวหนังสือวิ่งเข้า-ออก + Export Matrix 3 แพลตฟอร์ม (0 TTS ซ้ำ!)
```powershell
py -3.11 scripts/autocute.py render --input input --output output `
  --preset presets/spicy_review.json --platform tiktok `
  --text-anim slide_alt --anim-speed normal `
  --audio-master tiktok_punch --bgm-mood cooking --sfx `
  --compliance tiktok_shop --auto-safe-rewrite `
  --highlight-keywords auto --bilingual-sub en `
  --export-matrix tiktok,reels,clean:1:1 `
  --end-card "กดตะกร้าเลย!" --end-card-sub "ซอสเคลือบไก่ เพียวฟู้ดส์ X2" --zip
```

### สูตร 2: ลองสลับอนิเมชั่นตัวหนังสือจากแคชเดิมใน ~13 วิ (0 TTS / 0 API!)
```powershell
# สลับเป็นวิปสปีดทั้งคลิป
py -3.11 scripts/autocute.py restyle --cache output/.cache/VID_20261126_213148 --output output --text-anim whip_pan --suffix anim_whip

# หรือแยกอนิเมชั่น: ปก/Callout วิปสปีด + ซับลอยขึ้นนุ่มนวล
py -3.11 scripts/autocute.py restyle --cache output/.cache/VID_20261126_213148 --output output --text-anim whip_pan --sub-anim slide_up --anim-speed fast --suffix whip_up
```

### สูตร 3: ตรวจและแก้คำต้องห้าม TikTok Shop / อย. ไทย ก่อนพากย์จริง
```powershell
py -3.11 scripts/autocute.py compliance --compliance tiktok_shop --auto-safe-rewrite `
  --text "ครีมนี้ขาวถาวรใน 3 วัน หายขาด 100% แอดไลน์สั่งซื้อหรือไปซื้อในช้อปปี้ได้เลย"
```

### สูตร 4: ลองฟังเทียบเสียงพากย์ 4 เสียงพร้อมสั่งอารมณ์ภาษาไทย
```powershell
py -3.11 scripts/autocute.py audition --output output `
  --text "ซอสเคลือบไก่เผ็ด x2 แค่คลุกก็หอมฉ่ำ!" `
  --voices Zephyr,Laomedeia,Puck,Fenrir `
  --delivery-style "ผู้หญิงวัยรุ่น สดใส กระฉับกระเฉง ตื่นเต้นตอนท้าย"
```

### สูตร 5: แก้เสียงพากย์/สคริปต์เฉพาะจุดด้วย Smart Patch (Tier 1 ไม่ต้องตัดภาพใหม่!)
```powershell
py -3.11 scripts/autocute.py patch --cache output/.cache/VID_20261126_213148 --output output `
  --voice Puck --delivery-style "ผู้ชายวัยรุ่น สนุกสนาน" --bgm-mood upbeat --suffix patch_puck
```

### สูตร 6: แปลงโฟลเดอร์รูปสินค้า 3–10 รูปเป็นคลิปขายของ 9:16 (Photo-to-Reel)
```powershell
py -3.11 scripts/autocute.py render --input product_photos_dir --output output `
  --platform tiktok --text-anim slide_alt --bgm-mood upbeat --sfx `
  --logo assets/logo.png --end-card "ช้อปเลย!" --end-card-sub "ส่งไว ของแท้"
```

### สูตร 7: ตัดคลิปรีวิวยาว / ไลฟ์สด เป็นคลิปสั้นไวรัล 3 ช่วงอัตโนมัติ
```powershell
py -3.11 scripts/autocute.py clip-highlights --input long_live.mp4 --output output/shorts `
  --highlights 3 --hl-min 15 --hl-max 40 --audio-mode original --platform tiktok --text-anim slide_alt
```

### สูตร 8: แปลและพากย์คลิปต่างประเทศเป็นไทย + ซับอังกฤษ (หรือส่งออกไทย → อังกฤษ/ญี่ปุ่น)
```powershell
# จีน/อังกฤษ → พากย์ไทย + ซับ 2 ภาษา
py -3.11 scripts/autocute.py translate --input douyin_clip.mp4 --output output --target-lang th --bilingual-sub en --platform tiktok

# ไทย → ส่งออกภาษาอังกฤษบน YouTube Shorts
py -3.11 scripts/autocute.py translate --input input/VID_20261126_213148.mp4 --output output --target-lang en --voice Kore --platform shorts
```

### สูตร 9: แตก Hook A/B/C 3 เวอร์ชัน · 2 เสียงถาม-ตอบ · เรนเดอร์จาก Timeline ที่แก้แล้ว
```powershell
# Hook A/B/C 3 คลิปใน 1 Vision call
py -3.11 scripts/autocute.py render --input input --output output --variants 3 --platform tiktok --sfx

# บทสนทนา 2 เสียง (A/B)
py -3.11 scripts/autocute.py render --input input --output output --dialogue --voice Zephyr --voice-b Puck

# แก้ไฟล์ output/*_timeline.json แล้วเรนเดอร์ซ้ำตรงๆ
py -3.11 scripts/autocute.py render --input input --output output --from-timeline output/VID_20261126_213148_timeline.json
```

### สูตร 10: โรงงานผลิต Batch + Watch Daemon + Atomic SKU
```powershell
py -3.11 scripts/autocute.py batch --input jobs.csv --output output --resume --zip
py -3.11 scripts/autocute.py watch --inbox inbox --output outbox --preset presets/spicy_review.json
```

---

## 🤖 เชื่อมต่อ Native Local MCP Server (สำหรับ AI Agent)

รัน `py -3.11 scripts/mcp_server.py` (JSON-RPC 2.0 ผ่าน stdio ไม่ต้องติดตั้งไลบรารีเพิ่ม) หรือเพิ่มในไฟล์ตั้งค่า MCP ของ Antigravity / Claude Desktop / Cursor / Codex:

```json
{
  "mcpServers": {
    "sj88-auto-cute": {
      "command": "py",
      "args": ["-3.11", "scripts/mcp_server.py"],
      "cwd": "/path/to/SJ88-Ai-Agent-Auto-Cute"
    }
  }
}
```

รายละเอียดเต็มทั้ง 9 Tools และตัวอย่าง Payload อ่านที่ **[docs/MCP_AND_AGENT_GUIDE.md](docs/MCP_AND_AGENT_GUIDE.md)**

---

## 📁 โครงสร้างโปรเจกต์ (Repository Layout)

```text
SJ88-Ai-Agent-Auto-Cute/
├── .agents/skills/sj88-auto-cute/
│   ├── SKILL.md                  # คู่มือสกิลหลักสำหรับ AI Agent
│   └── references/catalog.md     # แคตตาล็อกเต็ม 30 เสียง, 55 ปก, 8 ซับ, 9 อนิเมชั่น, ฯลฯ
├── docs/
│   ├── ARCHITECTURE.md                        # สถาปัตยกรรมเชิงลึก 29 โมดูล
│   ├── RELIABILITY_AND_PLATFORM_UPGRADES.md   # อัปเกรดแพลตฟอร์ม 10 ข้อแบบละเอียด
│   ├── CLI_REFERENCE.md                       # 12 Subcommands + 100+ Flags + JSON/CSV Schemas
│   ├── MCP_AND_AGENT_GUIDE.md                 # MCP Server 9 Tools & Agent Playbook
│   ├── PRODUCTION_PLAYBOOK.md                 # โปรดักชัน v6 Viral, Multi-Key, QA & Benchmark
│   ├── TROUBLESHOOTING.md                     # QA Gate + cookbook แก้ปัญหา
│   └── assets/                                # QA Contact Sheet & Motion Strip ตัวอย่างจริง
├── presets/
│   └── spicy_review.json         # Brand Preset ตัวอย่างพร้อมใช้งาน
├── scripts/
│   ├── autocute.py               # CLI หลัก (12 Subcommands)
│   └── mcp_server.py             # Native Local MCP Server (JSON-RPC 2.0 stdio, 9 Tools)
├── src/sj88_autocute/            # เอนจินหลัก 29 โมดูล runtime
│   ├── agent_ops.py              # doctor, SKU, usage.v1 ledger, path sanitize
│   ├── audio_dsp.py              # Vocal Mastering, ducking, SFX, dialogue concat
│   ├── batch_report.py           # Social Pack, HTML Gallery, Verified ZIP, batch discovery
│   ├── compliance.py             # TikTok Shop / Shopee / Thai FDA + auto rewrite
│   ├── config.py                 # .env + ApiKeyRing (cooldown / Retry-After / sticky)
│   ├── config_model.py           # AutoCuteConfig + preset enum validation
│   ├── contracts.py              # TypedDict Vision/Cue/CacheState/Manifest/Timeline
│   ├── cover.py                  # 55 covers, Custom Cover, 3-Dir Face + ROI layout
│   ├── factory.py                # batch + watch (path-safe job dirs)
│   ├── google_tts_38.py          # Gemini Interactions TTS 3.8 client
│   ├── highlights.py             # Viral highlight clipper (empty-ring → fallback)
│   ├── iterate.py                # restyle (T0) + patch (T0/T1)
│   ├── logging_util.py           # Structured logging
│   ├── media.py                  # extract_frames (single-pass+parallel), cut, mux, NVENC
│   ├── overlay_burn.py           # Shared ASS compose + burn
│   ├── photo_reel.py             # Photo-to-Reel, logo, CTA end-card
│   ├── pipeline.py               # Facade: draft / render / translate (+ re-exports)
│   ├── pipeline_ops.py           # Parallel dialogue TTS + cover/BGM helpers
│   ├── platform_safe.py          # Safe-zones + smart reframe
│   ├── qa_verify.py              # QA Gate + contact sheet
│   ├── shot_scorer.py            # CV scorer + auto-trim + hero hook
│   ├── spoken_hook.py            # Spoken hook extractor
│   ├── subtitles.py              # WordSub + Whisper warm/cache + bilingual ASS
│   ├── text_anim.py              # Kinetic 2-phase motion (9 presets)
│   ├── thai_normalizer.py        # Dual-track Thai TTS normalizer
│   ├── timeline.py               # Export matrix + timeline.v1 I/O
│   ├── translator.py             # 7-language dub + bilingual cues
│   ├── vision_script.py          # Gemini Vision OCR/ROI/script/variants
│   └── voice_lab.py              # Audition lab + mood BGM
├── tests/
│   ├── test_autocute_upgrades.py # Unit / upgrade suite
│   └── integration/              # TTS mock, NVENC→x264, MCP edges, stub render
├── .env.example                  # เทมเพลตตั้งค่าคีย์ (คัดลอกเป็น .env)
├── AGENTS.md                     # กฎและคำสั่งด่วนสำหรับ AI Agent ประจำ Repo
└── requirements.txt              # Python dependencies
```

---

## ✅ การทดสอบระบบ (Unit Tests & QA)

```powershell
# แนะนำ: ข้าม Whisper warm ในเทสท้องถิ่น/CI
$env:AUTOCUTE_SKIP_WHISPER_WARM = "1"

# Unit + Integration ทั้งชุด
py -3.11 -m pytest tests/test_autocute_upgrades.py tests/integration -q

# เฉพาะ integration (TTS mock / NVENC fallback / MCP edges / stub render)
py -3.11 -m pytest tests/integration -v

# ตรวจเครื่อง + ทดสอบคีย์ API จริง
py -3.11 scripts/autocute.py doctor --ping-api
```
