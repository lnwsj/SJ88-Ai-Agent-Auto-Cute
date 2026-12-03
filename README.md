# 🎬 SJ88 AI Agent Auto Cute (v6 Viral Edition + Kinetic Motion)

**เอนจินและสกิลตัดต่อวิดีโอสั้นเชิงพาณิชย์ระดับสตูดิโอ (TikTok / Instagram Reels / YouTube Shorts / 1:1 / 4:5)** สำหรับทั้งผู้ใช้งานทั่วไปและ **AI Agent**
ต่อยอดจากเวิร์กโฟลว์จริงของ **Voice8 (`voice8.cutdee.com`)** ผสานพลัง **Gemini 3.8 Vision/Script (`gemini-3.8-flash`)**, **Google TTS 3.8 (`gemini-3.8-flash-tts`)**, **Hormozi Active-Word Pop Pill**, **Viral Hook Frameworks**, **Faster-Whisper CUDA**, **FFmpeg NVENC** และ **Native Local MCP Server (JSON-RPC 2.0)** ในตัวเดียว

> [!IMPORTANT]
> **เวิร์กโฟลว์ผลิตปัจจุบัน = TTS-only Workflow — คีย์ Google Gemini ใช้สำหรับเจนเสียง `gemini-3.8-flash-tts` เท่านั้น**
> AI Agent อ่านเฟรม/ฉลาก เขียนบทพากย์ ปก ป้าย และคำแปลซับเอง (ไม่เรียก Gemini Vision/Text เลย) แล้วเรนเดอร์ผ่าน `.agents/skills/sj88-auto-cute/scripts/tts_only_render.py` โดยใช้ TTS เพียง **1 ครั้ง/คลิป**
> ขั้นตอนละเอียด: [docs/WORKFLOW_TTS_ONLY.md](docs/WORKFLOW_TTS_ONLY.md) · คำสั่ง `draft`, `render` (ที่ไม่มี `--from-draft`), `translate`, `clip-highlights`, `batch`, `watch` ใช้ Gemini Vision/Text จึง**ปิดไว้ตามค่าเริ่มต้น** (เปิดได้เมื่อผู้ใช้สั่งชัดเจน)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#ความต้องการระบบและการติดตั้ง)
[![Google TTS 3.8](https://img.shields.io/badge/Google%20TTS-3.8%20(30%20Voices)-4285F4?logo=google&logoColor=white)](.agents/skills/sj88-auto-cute/references/catalog.md)
[![MCP Server](https://img.shields.io/badge/MCP%20Server-9%20Typed%20Tools-10B981)](docs/MCP_AND_AGENT_GUIDE.md)
[![Tests](https://img.shields.io/badge/Unit%20Tests-100%2F100%20Passing-22C55E)](#การทดสอบระบบ-unit-tests--qa)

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
| **[README.md](README.md)** *(หน้านี้)* | ภาพรวมทั้งระบบ, **Workflow มาตรฐานแบบละเอียด (Gemini = เจนเสียงเท่านั้น)**, การติดตั้ง, 12 คำสั่งหลัก, สูตรใช้งานจริง 10 รูปแบบ และผังโปรเจกต์ |
| **[docs/WORKFLOW_TTS_ONLY.md](docs/WORKFLOW_TTS_ONLY.md)** | ⭐ **คู่มือ Production Playbook ฉบับสมบูรณ์ (Gemini = เจนเสียงเท่านั้น):** Master Checklist + Decision Tree, ขั้นตอนทีละสเต็ป (0–8), จัดการพื้นที่ C:/D: & PowerShell 5.1, โควต้า TTS, กฎบทพากย์ 1 วลี = 1 ซับ, Pre-Render QR Audit Gate (รวม QR ใต้เทปขุ่น/Line `@Purefoods`), Dark-Pouch/Frame-0 Playbook, การตรวจผล, SHA-256 Delivery และบันทึกจริง 2026-11-27 ถึง 2026-12-02 |
| **[docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md)** | คู่มือคำสั่งและแฟล็กครบทุกตัว (100+ Flags) + โครงสร้างไฟล์ JSON/CSV ทั้งหมด |
| **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** | สถาปัตยกรรมภายในเชิงลึกครบทั้ง 22 โมดูล, อัลกอริทึมเสียง/ภาพ/ซับ/อนิเมชั่น และ Smart 3-Tier Cache |
| **[docs/MCP_AND_AGENT_GUIDE.md](docs/MCP_AND_AGENT_GUIDE.md)** | คู่มือเชื่อมต่อ MCP Server (9 Tools) สำหรับ Antigravity, Claude Desktop, Cursor, Codex และสคริปต์ |
| **[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)** | ตารางค่ามาตรฐาน QA Gate + วิธีแก้ปัญหาที่พบบ่อย (FFmpeg, CUDA, 429, ฟอนต์ไทย, Compliance) |
| **[.agents/skills/sj88-auto-cute/SKILL.md](.agents/skills/sj88-auto-cute/SKILL.md)** | ไฟล์สกิลหลักสำหรับ AI Agent เรียกใช้งานอัตโนมัติ (เริ่มจาก TTS-only Workflow) |
| **[.agents/skills/sj88-auto-cute/references/catalog.md](.agents/skills/sj88-auto-cute/references/catalog.md)** | แคตตาล็อกเต็ม: 30 เสียงพากย์, 55 ปก, 8 ซับ, 12 อนิเมชั่น, 7 โทนสี, 11 SFX, 3 Product FX, 4 Audio Master, 4 BGM, 7 ภาษา, 5 กฎ Compliance |
| **[.agents/skills/sj88-auto-cute/scripts/](.agents/skills/sj88-auto-cute/scripts/)** + **[tts_only_example.content.json](.agents/skills/sj88-auto-cute/references/tts_only_example.content.json)** | Script ของ TTS-only Workflow (`tts_only_frames / speech / seed / qr_audit / check / render / verify / keys`) และไฟล์ content จริงที่ใช้เป็นแม่แบบ |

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

> [!NOTE]
> ผังด้านบนคือเส้นทางเดิมที่ใช้ **Gemini Vision** เขียนสคริปต์ — ปัจจุบันขั้น `Gemini 3.8 Vision` นี้**ถูกแทนด้วยเนื้อหาที่ AI Agent เขียนเอง** (ไฟล์ `content.json` → `render --from-draft`) และขั้นจับเวลาซับใช้ Whisper large ในเครื่อง
> ส่วนคีย์ Gemini ใช้เพียงขั้น `Google TTS 3.8` เท่านั้น — รายละเอียดอยู่ในหัวข้อถัดไป

---

## 🧭 Workflow มาตรฐาน: Gemini = เจนเสียงเท่านั้น (TTS-only Workflow)

> **กติกา:** คีย์ Google Gemini ใช้**เฉพาะเจนเสียง**ด้วย `gemini-3.8-flash-tts` เท่านั้น — ห้ามเรียก Gemini Vision หรือโมเดลข้อความไม่ว่ากรณีใด
> งานอ่านภาพ เขียนบทพากย์ ปก ป้ายจุดเด่น แปลซับ และ compliance ทำโดย **AI Agent (หรือผู้ใช้) ด้วยตัวเอง** ผ่าน script ใน `.agents/skills/sj88-auto-cute/scripts/`
> ฉบับเต็มพร้อมภาคผนวกเชิงเทคนิคและบันทึกเหตุการณ์ของรอบจริงแบบละเอียด: [docs/WORKFLOW_TTS_ONLY.md](docs/WORKFLOW_TTS_ONLY.md)

ใช้กับคำสั่งแบบ *"มีคลิปใหม่ N คลิป ทำให้หน่อย"* ตั้งแต่รับไฟล์ใน `input/` จนได้ Reels ใน `output/Real/` · ใช้ผลิตจริงครั้งแรก 2026-11-27

### ทำไมต้องเป็นแบบนี้ + ตัวเลขที่ต้องรู้

คีย์ของผู้ใช้เป็น Google **Free Tier** วันที่ 2026-11-27 โมเดล `gemini-3.8-flash` (text/vision) ล้น (HTTP 503) และบางคีย์โควต้าหมด (HTTP 429) จน render ค้างที่ขั้น Vision
ผลลัพธ์คือ workflow นี้: เร็วกว่า ไม่พึ่งโมเดลที่ล้น และควบคุมบท/ป้าย/คำแปลได้ 100%

| โมเดล | เพดานต่อวันต่อคีย์ (วัดจริง) | ใช้ใน workflow นี้ไหม |
| :--- | :--- | :--- |
| `gemini-3.8-flash-tts` (Interactions API — เจนเสียง) | **10 requests** (429: `limit: 10 requests per day on Free Tier`) | ✅ ใช้ — **1 ครั้งต่อคลิปต่อ take** |
| `gemini-3.8-flash` (text / vision) | 20 requests | ❌ ห้ามใช้ |

- **งบ API ต่อ batch:** N คลิป → **N TTS requests** (+1 ทุกครั้งที่ต้องเจนเสียงใหม่) และ `tts_only_keys.py --ping` อีก 1 ครั้ง/คีย์ (ทำครั้งเดียวก่อนเริ่ม batch) ทุกอย่างอื่นไม่ใช้ API
- **ความเร็วพากย์:** TTS 3.8 (เสียง Zephyr) อ่านบทสไตล์ "วลีสั้น" ได้ **10.2–11.3 ตัวอักษร/วินาที** (นับสระและวรรณยุกต์ด้วย ไม่นับช่องว่าง) — ช้ากว่าบทประโยคยาวเดิม (12–13.4) เพราะหายใจระหว่างวลีมากกว่า → ใช้ 11.3 เป็นฐานคำนวณความยาวบท

### ใครทำอะไร (ก่อน vs หลัง)

| งาน | วิธีเดิม (Gemini) | **วิธีนี้** | API |
| :--- | :--- | :--- | :--- |
| อ่านภาพ / ฉลากสินค้า | Gemini Vision ดู 8 เฟรม | **Agent ดูเอง** ผ่าน contact sheet 12 เฟรม + ภาพฉลากคมชัด | 0 |
| เขียนบทพากย์ | Gemini เขียนจาก prompt | **Agent เขียนเอง** เป็นวลี 2–3 คำ พร้อมคำแปล EN | 0 |
| ปก / ป้ายจุดเด่น / กรอบสินค้า / แคปชัน | Gemini คืน JSON | **Agent เขียนเอง** ในไฟล์ `content.json` | 0 |
| แปลซับอังกฤษ | Gemini 3 ครั้ง/คลิป (main, reels, 1:1) | **แปลจาก glossary ในเครื่อง** — ตรงคำตรงวลีทุก output | 0 |
| Compliance rewrite | Gemini (เมื่อเจอคำผิดกฎ) | **เขียนให้ผ่านตั้งแต่ต้น** + driver บล็อกการเรียก Gemini | 0 |
| ย่อบทเมื่อเสียงยาวเกิน | Gemini | ไม่ต้อง — บทถูกวัดความยาวล่วงหน้า | 0 |
| จับเวลาซับ | faster-whisper `small` (เพี้ยนเมื่อเจอคำต่างประเทศ) | **`openai/whisper-large-v3-turbo` ในเครื่อง** (GPU) | 0 |
| **เจนเสียง** | TTS 3.8 | **TTS 3.8** — จุดเดียวที่ใช้คีย์ | **1/คลิป** |

```mermaid
flowchart LR
    A["input/*.mp4"] --> B["Agent ดูเฟรม + ฉลาก<br/>(tts_only_frames.py)"]
    B --> C["Agent เขียน content.json<br/>บทพากย์ ปก ป้าย กรอบ แคปชัน คำแปล EN"]
    C --> D["ตรวจออฟไลน์<br/>tts_only_check.py"]
    D --> E["Dry run 0 API<br/>tts_only_render.py --dry-voice"]
    E --> F["Render จริง<br/>tts_only_render.py"]
    G["TTS 3.8 เจนเสียง<br/>= คีย์ Gemini จุดเดียว"] --> F
    H["whisper-large ในเครื่อง<br/>จับเวลาซับ"] --> F
    I["แปลซับจาก glossary<br/>0 API"] --> F
    F --> J["output/batch/STEM/<br/>tiktok + reels + 1:1"]
    J --> K["ตรวจผล<br/>tts_only_verify.py"]
    K --> L["Reels → output/Real/0000N/"]
```

### เครื่องมือ (script ทั้งหมดใน `.agents/skills/sj88-auto-cute/scripts/`)

รันจาก root ของ repo ด้วย `py -3.11` · **ไม่มีการแก้ไฟล์ใน `src/`** — driver แทนที่จุดทำงานบางส่วนของ pipeline แบบ in-process ขณะ render เท่านั้น

| Script | ทำอะไร | API |
| :--- | :--- | :--- |
| `tts_only_keys.py [--ping]` | ลิสต์คีย์ใน `.env` เป็นสล็อต (ไม่พิมพ์คีย์) / `--ping` ทดสอบ TTS ทีละสล็อต | `--ping` = 1 ครั้ง/คีย์ |
| `tts_only_frames.py` | สกัด contact sheet 12 เฟรม, เฟรมเปิด 4 เฟรม, ภาพเต็ม, crop ฉลากคมชัด · `--grid --width 1080` = เฟรมเต็มพร้อมกริดอ่านพิกัด | 0 |
| `tts_only_check.py` | ตรวจไฟล์ content ก่อนใช้โควต้า: การตัดซับ, ความยาวบท, compliance, ข้อความ TTS | 0 |
| `tts_only_render.py` | render ผ่าน CLI จริง (`render --from-draft`) + บล็อก Gemini text ทุกจุด + แปลซับในเครื่อง + whisper-large จับเวลาซับ | **1 TTS/คลิป** |
| `tts_only_verify.py` | ตรวจผลหลัง render: QA, ซับครบ/ตรง, ปก/ป้าย, จังหวะเสียง, contact sheet ตรวจซิงค์, transcript | 0 |
| `tts_only_seed.py` | วาดกรอบ seed (`censor` / `fx`) กลับลงเฟรมซูมพร้อมกริดละเอียด 0.02 — ตรวจก่อนใช้พิกัดที่อ่านจากภาพย่อ | 0 |
| `tts_only_qr_audit.py` | ตรวจอิสระว่าสติ๊กเกอร์เซนเซอร์ครอบเป้าหมายทุกเฟรม (ไม่เชื่อการตัดสินของ tracker) → `RESULT: PASS` | 0 |
| `tts_only_speech.py` | คลิปที่พูดเอง: แผนตัดเดดแอร์ (ตารางเวลาต้นฉบับ ↔ เวลาผลลัพธ์ + จุดตัดทุกจุด) และถอดเสียงเป็นคำพร้อมเวลาบนไทม์ไลน์ผลลัพธ์ (`--asr --json`) ไว้เขียน transcript | 0 (`--asr` = GPU ในเครื่อง) |

### ขั้นที่ 0 — เตรียมคีย์, พื้นที่ดิสก์ และ Shell

1. **จัดการคีย์:** เขียนคีย์ลง **`.env` เท่านั้น** (ไฟล์ถูก gitignore แล้ว): สำรองของเดิมเป็น `.env.<ชื่อรอบ>.local` แล้ววางคีย์ใหม่ไว้หน้าสุดของ `GOOGLE_TTS_API_KEYS=k1,k2,...` ต่อด้วยคีย์เดิมเป็น backup · **ห้ามพิมพ์ค่าคีย์ทุกกรณี** — รายงานเป็น "สล็อตที่ N / HTTP อะไร / ใช้ได้ไหม" เท่านั้น และตรวจด้วย `git status --short`
2. **พื้นที่ดิสก์ & `%TEMP%`:** คลิป 4K ใช้พื้นที่ชั่วคราวหลาย GB — ตรวจพื้นที่ว่างด้วย `Get-PSDrive C, D` และย้าย temp ไปไดรฟ์ `D:` ก่อน render เสมอ (แล้วลบทิ้งหลังส่งมอบ)
3. **Windows PowerShell 5.1:** **ห้ามใช้ `&&`** เชื่อมคำสั่ง — ให้ใช้ `; if ($LASTEXITCODE -eq 0) { ... }` แทน

```powershell
# ตรวจพื้นที่ดิสก์และย้าย TEMP ไป D: (กัน C: เต็มระหว่าง render 4K)
Get-PSDrive C, D
New-Item -ItemType Directory -Force -Path D:\autocute_tmp | Out-Null
$env:TEMP = "D:\autocute_tmp"; $env:TMP = "D:\autocute_tmp"

py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py          # ลิสต์จำนวนสล็อต (0 API)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py --ping   # ทดสอบทุกสล็อต (ใช้โควต้า 1 ครั้ง/คีย์ → ทำครั้งเดียวก่อนเริ่ม batch)
```

### ขั้นที่ 1 — รับคลิป, สำรวจด้วยตา, แยกโหมดเสียง (VAD+ASR) และตรวจ QR

**ห้าม** ใช้ `draft` หรือ `render` ของ CLI ตรง ๆ (ทั้งสองเรียก Gemini Vision) และห้ามชี้ `--input input` เป็นโฟลเดอร์เมื่อมีหลายไฟล์ (จะกลายเป็นโหมด autocute รวมคลิป) — ทำ**ทีละไฟล์**

```powershell
ffprobe -v error -show_entries format=duration:stream=codec_type,width,height:stream_side_data=rotation -of default=nw=1 input/<STEM>.mp4

# 24 เฟรมตลอดคลิป (เห็นทุกจังหวะที่ QR/ป้ายโผล่) + 4 เฟรมเปิด → output/_frames/<STEM>/
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4 --count 24 --cols 5

# ตรวจว่ามีเสียงพรีเซนเตอร์พูดจริงไหม (Silero VAD + Whisper large ในเครื่อง, 0 API)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_speech.py --input input/<STEM>.mp4 --asr --json output/_frames/<STEM>/speech.json

# ภาพเต็มจอ ณ เวลาหนึ่ง และ crop ฉลากคมชัด (พิกัด full-res ของเฟรมจอ)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4 --at 2.79 --name full_2s
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4 --at 2.79 --crop 420 540 1080 800 --name title
```

1. **เปิดดู `sheet_1.jpg`..`sheet_N.jpg`** ด้วย Read tool → เข้าใจลำดับภาพ ฉาก มุมกล้อง และช่วงเวลาที่ฉลากชัด (crop ซ้ำจนอ่านชื่อสินค้า/แบรนด์/สูตรได้ครบ และจดแยกข้อเท็จจริงบนฉลาก vs คำบรรยายที่สมมติ)
2. **แยกโหมดเสียง (`speech` vs `TTS`):** ใช้ผล `tts_only_speech.py --asr` แยกให้ชัดระหว่าง**พรีเซนเตอร์พูดขายของจริง** (`"audio": "speech"`, 0 TTS + DeepFilterNet3) กับ**เสียงคุยรอบฉาก/เสียงหม้อเดือดที่ Whisper หลอนคำซ้ำ** (เช่น `"ที่สุดที่สุด..."`) ซึ่งต้องทำเป็น b-roll ใช้ TTS
3. **ตรวจ QR / Line `@Purefoods` / เบอร์โทร / โลโก้คู่แข่ง:** ถ้าพบต้องทำ `censor` ด้วย `tts_only_seed.py` บน**เฟรมต้นฉบับ** (`--centre X Y --half H` → `--box x1 y1 x2 y2`) ให้ครอบทั้งแผ่นป้าย/เทปขุ่น + `@Purefoods` + กรอบ QR โดยเว้นขอบชามขาว/ตะเกียบ/หูหม้อ (ดูรายละเอียดใน [docs/WORKFLOW_TTS_ONLY.md §5.3b](docs/WORKFLOW_TTS_ONLY.md))

### ขั้นที่ 2 — ออกแบบชุดอนิเมชันต่อคลิป

เลือกตามสี/อารมณ์ของซองสินค้า และ**ให้ต่างกันระหว่างคลิป**ใน batch เดียวกัน (แคตตาล็อกเต็ม: [catalog.md](.agents/skills/sj88-auto-cute/references/catalog.md))

- **กฎออกแบบจากการผลิตจริง (2026-12-02):**
  - สลับเสียงหญิงใน batch (`Zephyr`, `Kore`, `Aoede`, `Leda`, `Despina`, `Vindemiatrix`, `Callirrhoe`, `Autonoe`) ไม่ซ้ำเสียงเดิมทุกคลิป
  - **หลีกเลี่ยงปกแบบเก่า 2 บรรทัด (`market`, `comic`)** — ใช้ปก 3 บรรทัดสมัยใหม่ (`gold_editorial`, `quality_red_ticket`, `quality_noir_marquee`, `quality_lime_meter`, `quality_cloud_postcard`, `charcoal_mono`, …)
  - **ซองสีเข้ม/ถ่ายกลางแจ้ง (Dark-Pouch Outdoor Profile):** ใช้ `--look teal_orange --motion kenburns --zoom-max 1.9 --exposure auto` + ใส่ `product_boxes` กว้างครอบซองและอาหาร
  - **คลิปที่เฟรม 0 มืดมากจนฟ้อง `darker than its exposure target`:** แก้แบบ 0 API ด้วย `quality_cloud_postcard --cover-scale 0.72–0.78 --text-anim none` หรือ `--cut-mode smart --seg-min 4.5 --seg-max 6.0 --transition cut` (**ห้าม**ใช้ `--cut-mode keep`)

| ธง | ตัวเลือกที่ใช้บ่อย | หมายเหตุ |
| :--- | :--- | :--- |
| `--cover-style` | `gold_editorial`, `quality_red_ticket`, `quality_noir_marquee`, `quality_lime_meter`, … (55 แบบ) | ปกเปิด 3 วินาทีแรก |
| `--text-anim` | `zoom_pop`, `whip_pan`, `drop_in`, `slide_rl` / `slide_lr`, `slide_up`, `slide_alt`, `pop`, **`blur_zoom` (เบลอโฟกัสเข้า-เบลอออก)**, **`bounce_drop` (ตกลงมาเด้งดึ๋ง)**, **`flip_in` (พลิก 3D)** | การวิ่งเข้า-ออกของปกและป้าย |
| `--sub-anim` | `slide_up`, `pop` | การวิ่งของซับ |
| `--sub-style` | `hormozi_pill`, `word_bounce` (8 แบบ) | สไตล์ซับ |
| `--transition` | `whip` (สมูท), `zoom` (ซูมทะลุ — มี 1–2 เฟรมสีเรียบต่อจุดตัดตามดีไซน์ของ xfade `zoomin`), `fade`, `cut` | ทรานซิชันระหว่างช็อต |
| `--look` | `appetizing_warm`, `viral_vivid`, `clean_beauty`, `film_moody`, `tech_punch`, **`teal_orange` (ซีนีม่าเทล-ออเรนจ์ vignette เบา ไม่ทำภาพมืดลง)**, `standard` | โทนสี |
| `--zoom-max` | `1.26` (ค่าเริ่มต้น), ซอส 4K → 1080p ใช้ `1.9` | ซูมเข้าสูงสุดของ Ken Burns/Punch-Zoom: ถ้าต้นฉบับมีพิกเซลมากกว่า output ช็อตจะถูก crop จากเฟรมทำงานความละเอียดสูง (scale ตามสัดส่วน) แล้วค่อย zoompan ลงมา จึงซูมเข้า-ออกได้เต็มที่โดยไม่ต้องเอาภาพ 1080p ไปขยาย (คมทุกช็อต; `1.26` = พฤติกรรมเดิมทุกอย่าง) |
| `--exposure` | `off` (ค่าเริ่มต้น), **`auto`** | ปรับแสงด้วยการวัดจริง (ไม่เดา): คลิปมืด → ยกค่าเฉลี่ย luma ขึ้น 132, คลิปที่สว่างพอดี → คงระดับเดิมผ่านโทนสี (โทนที่มี `vignette` จะคืนภาพมืดกว่าเดิมไม่ได้), ภาพซีด/สว่างล้น → กดลง, ขาวล้นเยอะ → ม้วนไฮไลท์อย่างเดียว — ตัดสินใจเป็น `eq=gamma` ที่หมุนรอบสีขาว (ไฮไลท์ไม่แตก) ผลอยู่ใน `manifest.json` → `outputs[].branding.exposure` |
| `--cover-position bottom` + `--cover-scale 0.72–1.0` | `auto` (ค่าเริ่มต้น), **คลิปที่มีคนพูดหน้ากล้อง: `bottom`** | ตำแหน่ง/ขนาดปกเปิด: คลิปที่พรีเซนเตอร์อยู่ช่วงบนของจอ `auto` อาจวางปกกลางจอแล้วทับชื่อสินค้าบนซอง → วางเหนือซับ (`bottom`) และถ้าซองเต็มจอ/ชื่อสินค้าอยู่กลางจอให้ย่อปกด้วย `--cover-scale 0.72` (บี/ซี) หรือ `0.78` |
| `--fx-json` | JSON หรือพาธไฟล์ `[ {"kind": "sparkle", "at": "…", "box": [x1, y1, x2, y2]} ]` | เอฟเฟกต์บนตัวสินค้า/อาหารในภาพ: `sparkle` ประกาย, `shine` แสงเงาวาบ, `flame` เปลวไฟ (ระบุเวลาด้วย `at` หรือ `start`) |
| `--censor-json` | JSON หรือพาธไฟล์ `[{"at": 9.5, "box": [x1, y1, x2, y2], "since": 0, "until": 20.6}]` (หรือบล็อก `censor` ของ content) | สติ๊กเกอร์เซนเซอร์ (ยิ้มเหลือง) ปิดสิ่งที่ระบุ เช่น **QR Code บนซอง**: Agent ให้จุด seed = เวลา + กรอบของสิ่งนั้นบนเฟรมต้นฉบับ → tracker ตามมันทั้งคลิป (ปกติ + ตามสีกรอบแดงของป้าย QR) → สติ๊กเกอร์ตามไปทุกช็อตทุก export ชั้นบนสุด (เหนือซับ/ป้าย); `since`/`until` จำกัดช่วงเวลาของ seed (วินาทีของต้นฉบับ) |
| บล็อก `fx` + `seed_at` | `{"kind": "shine", "at": "วลี", "seed_at": 9.5, "box": [x1, y1, x2, y2]}` | เอฟเฟกต์ที่**ตามวัตถุ**: `box` เป็นพิกัดบนเฟรมต้นฉบับ ณ เวลา `seed_at` → tracker ตามวัตถุแล้วแปลงเป็น event เฉพาะช็อตที่เห็นวัตถุ (ไม่ต้องอ่านพิกัดใหม่ทุกช็อต) |
| preset `spicy_review.json` | motion dynamic + punch-zoom, reaction icons, progress bar, ปุ่ม "กดตะกร้าเหลือง!", SFX, เสียง Zephyr | ใช้เป็นฐานของทุกคลิป |
| `--sub-style` อื่น ๆ | `box` (ขาวบนกล่องดำโปร่ง ฟีลซีนีม่า), `neon` (ฟ้าเรืองแสง), `comic_burst` (ขาวขอบส้มแดงหนา), `yellow_pop`, `orange_sale`, `karaoke` | สไตล์ซับเมื่ออยากต่างจาก `hormozi_pill` / `word_bounce` |
| `--transition` + `--anim-speed` | `fade` + `smooth` = ดิสโซล์ฟนุ่ม ๆ แบบซีนีม่า / `zoom` + `fast` = พันช์เร็ว | คู่ที่เข้ากับโทนของคลิป |
| บล็อก `sfx` ใน content | `{"remap": {"pop": "zip"}, "on_phrase": {"สูตรเผ็ด X2": "boom"}, "extra": [[0.16, "swish"]]}` — สลับชนิดเสียงที่ pipeline ใช้ปกติ, ยิงเสียงตอนถึงคำที่กำหนด, และเพิ่มเหตุการณ์เอง | ชนิด: `pop whoosh whoosh_out impact_sub riser ding_cta` + ใหม่ `swish boing zip boom ding` (ใช้ผ่าน `tts_only_render.py` เท่านั้น) |
| บล็อก `fx` ใน content | `[{"kind": "sparkle", "at": "ยกด้วยตะเกียบ", "dur": 1.3, "count": 8, "box": [0.30, 0.54, 0.70, 0.74], "box_end": [0.46, 0.58, 0.78, 0.76]}]` — ประกาย/แสงเงา/เปลวไฟบนตัวสินค้าหรืออาหาร ยิงตรงวลีในบทภายในกรอบที่กำหนด และตามวัตถุที่ขยับได้ | อ่านพิกัดจากเฟรมของไฟล์สุดท้าย (ไม่ใช่ต้นฉบับ) แล้วตรวจใน `output/_frames/verify/<STEM>_fx.jpg` |

> hook ของ preset นี้ตั้งเป็น `challenge` ("สายแซ่บ…") แต่ใน workflow นี้ hook มาจากวลีแรก ๆ ที่ Agent เขียนเอง จึงไม่มีผล

### ขั้นที่ 3 — เขียนไฟล์ content

ไฟล์เดียวต่อ batch: `output/<batch>/content.json` (คัดลอก [tts_only_example.content.json](.agents/skills/sj88-auto-cute/references/tts_only_example.content.json) มาแก้)

```jsonc
{
  "batch": "epic_20261127",
  "chars_per_sec": 11.3,                                  // ความเร็วพากย์ → ใช้คำนวณช่วงความยาวบท
  "extra_tokens": ["ซีฟู้ด", "เขยะ"],                     // คำศัพท์สินค้าให้ตัวตัดคำไทย
  "pronunciation": {"1993": "หนึ่งเก้าเก้าสาม"},          // ตัวเลข/อังกฤษในบท → คำอ่าน
  "common_args": ["--preset", "presets/spicy_review.json"], // (ไม่บังคับ) แทนธงร่วมเริ่มต้นของ driver
  "clips": {
    "VID_20261127_084203": {
      "input": "input/VID_20261127_084203.mp4",           // ค่าเริ่มต้น input/<STEM>.mp4
      "duration": 24.659,                                  // (ไม่บังคับ) ถ้าไม่ใส่จะ probe เอง
      "product": "น้ำจิ้มหมึกสุดซอสต์ เพียวฟู้ดส์",
      "end_card_sub": "น้ำจิ้มหมึกสุดซอสต์ เพียวฟู้ดส์",
      "phrases": [["ชาบูที่บ้าน", "Shabu at home"], ["จิ้มอะไรดี?", "what to dip in?"], ["ซองนี้เลย", "this pouch here"]],
      "cover_lines": ["น้ำจิ้มหมึกสุดซอสต์", "เพียวฟู้ดส์ สูตรนุ่ม", "จิ้มชาบู ปิ้งย่าง"],
      "callouts": [{"start": 3.3, "end": 7.3, "text": "สูตรนุ่ม รสซีฟู้ด"}],
      "product_boxes": [{"kind": "product", "label": "ซอง (ทั้งซอง)", "box": [0.03, 0.0, 0.97, 0.85]}],
      "social_pack": {"tiktok_caption": "…", "reels_caption": "…", "youtube_title": "…", "hashtags": ["#รีวิวซอส"], "pinned_comment_cta": "…"},
      "tts_style": "(ไม่บังคับ) ข้อความสั่งสไตล์พากย์เป็นอังกฤษ → --delivery-style",
      "args": ["--cover-style", "gold_editorial", "--text-anim", "zoom_pop", "--sub-anim", "slide_up",
               "--sub-style", "word_bounce", "--transition", "zoom", "--look", "appetizing_warm"]
    }
  }
}
```

**บทพากย์** = รายการวลี `["ไทย", "English"]` — ภาษาไทยของทุกวลีต่อกันเป็นบทพากย์ และ**แต่ละวลีกลายเป็น 1 ซับ** พร้อมคำแปล EN ของวลีนั้น กฎที่ทำให้ "1 วลี = 1 ซับ" เป็นจริง (ยืนยันด้วย chunker จริงของโปรเจกต์):

1. แต่ละวลีมี **2–3 คำ** — วลี 2 คำยาว **ตั้งแต่ 7 ตัวอักษร** วลี 3 คำยาว **ไม่เกิน 15 ตัวอักษร** (นับสระ/วรรณยุกต์ด้วย และ `ๆ` ที่มีช่องว่างนำหน้าก็นับ)
2. **ห้ามจบวลีด้วยตัวเชื่อน** (`ก็ กับ จาก ที่ ใน ของ เพื่อ และ แต่ ว่า เป็น จะ ต้อง ไม่ ให้ คือ`) — chunker จะดึงคำนั้นไปเปิดซับถัดไป
3. คำเสริมท้าย `เลย มาก จริง เต็ม นะ สุด` ถูกดูดเข้าซับเดิมได้ — ปิดท้ายด้วย "…เลย!" ได้สบาย
4. คำต่างประเทศเขียนเป็น**สะกดไทย** (เพียวฟู้ดส์ ชาบู บีบีคิว วาซะบิ) และเพิ่มคำศัพท์สินค้าลง `extra_tokens` เพื่อไม่ให้ตัวตัดคำหัดคำ (เช่น `ซีฟู้ด` → `ซี|ฟู้ด`)
5. วลีที่ไม่ผ่านกฎให้**เขียนใหม่** อย่าปล่อยผ่าน — ซับที่ถูกหัดกลางคำอ่านไม่ออก และคำแปล EN จะถูกเย็บปะต่อกัน

| ความยาวคลิป | จำนวนตัวอักษรของบท (natural-fit window ที่ 11.3 ตัวอักษร/วินาที) |
| :--- | :--- |
| ~22 วินาที | 239–259 |
| ~25 วินาที | 272–296 |
| ~26 วินาที | 283–308 |

ยาวเกิน → pipeline เร่งเสียงเป็นประมาณ 1.12 เท่า (ยังฟังได้แต่เร็วไป) · สั้นเกิน → pipeline เร่งภาพแทน (สูงสุด 1.12 เท่า) — `tts_only_check.py` คำนวณช่วงที่ถูกต้องให้อัตโนมัติตามความยาวคลิปจริง

**โครงบท (รีวิวสายขายของ 20–26 วินาที):** hook 3 วินาทีแรก (คุยกับคนดู ไม่เปิดด้วยชื่อแบรนด์แบบโฆษณา) → ชื่อสินค้า + แบรนด์ → จุดเด่นจากฉลาก → วิธีใช้/เมนู → รสชาติ (เฉพาะที่ผู้ใช้ยืนยัน) → ปิด CTA ("กดตะกร้าเหลืองเลย!") · ใช้เฉพาะข้อเท็จจริงบนฉลาก/ในคลิป ห้ามเดาราคา/โปรโมชัน

**คำที่ต้องเลี่ยง (กฎ TikTok Shop + อย.):** ห้ามเด็ดขาด `หายขาด รักษาโรค ขาวถาวร ผอมทันที เห็นผลทันที การันตีผล 100% ปลอดภัย 100% ดีที่สุดในโลก อันดับ 1 ของโลก` และ `แอดไลน์ ทักแชท อินบ็อกซ์ โอนเงิน ช้อปปี้ เฟซบุ๊ก lazada` · เตือน `รับประกันผล ดีที่สุด ถูกที่สุด จำนวนจำกัดวันนี้วันเดียว`

**ส่วนอื่นของแต่ละคลิป:**

| คีย์ | เนื้อหา | กติกา |
| :--- | :--- | :--- |
| `product`, `end_card_sub` | ชื่อสินค้า (ใช้ในรายงานและบรรทัดรองของ end card) | ตามฉลาก |
| `cover_lines` | 3 บรรทัดปกเปิด | บรรทัดละไม่เกิน 22 ตัวอักษร (1 = จุดเด่น/ชื่อ, 2 = แบรนด์/สูตร, 3 = วิธีใช้/จุดขาย) |
| `callouts` | ป้ายจุดเด่น 3–4 ป้าย `{start, end, text}` (วินาทีของวิดีโอผลลัพธ์) | เริ่มตั้งแต่ 3.3 ขึ้นไป (หลังปก 3 วินาที), เว้นช่อง ≥ 0.3, จบก่อนคลิป ≥ 0.25, ไม่เกิน 24 ตัวอักษร, ตรงกับที่พูด/ที่เห็นช่วงนั้น |
| `product_boxes` | กรอบสินค้า `[x1, y1, x2, y2]` พิกัด 0–1 ของเฟรมจอ | 1–2 กรอบ: "ทั้งซอง" + "ภาพอาหารหลัก" วัดจาก `opening/f00–f03.jpg` ทั้ง 4 เฟรม — ปกจะเลี่ยงกรอบเหล่านี้ และจุดกึ่งกลางใช้ crop 1:1 |
| `social_pack` | `tiktok_caption`, `reels_caption`, `youtube_title`, `hashtags`, `pinned_comment_cta` | ห้ามมีชื่อแพลตฟอร์มคู่แข่ง (เฟซบุ๊ก ช้อปปี้) |
| `args` | ธง CLI ประจำคลิปจากขั้นที่ 2 | ตามแคตตาล็อก |
| `tts_style` | (ไม่บังคับ) ข้อความสั่งสไตล์พากย์เป็นอังกฤษ | ใช้เมื่อ take แรกพากย์เร่งเกินหรือเอื้อนชื่อสินค้า |
| `sfx` | (ไม่บังคับ) `remap` (สลับชนิด SFX ของ pipeline), `on_phrase` (ยิงเสียงเมื่อถึง cue ที่มีคำนั้น), `extra` (เหตุการณ์ตามเวลา), `on_phrase_offset` | `tts_only_check.py` ตรวจว่าชนิดมีจริงและคำที่ผูกมีอยู่ในบท |
| `fx` | (ไม่บังคับ) list ของ `{kind, at \| start, offset, dur, count, size, box, box_end}` | เอฟเฟกต์บนภาพ: `sparkle` ประกายทอง / `shine` แสงเงาวาบ / `flame` เปลวไฟ — `at` = วลีในบทพากย์ (จับเวลาจาก cue ของเสียงจริง) หรือ `start` เป็นวินาที; `box` = `[x1, y1, x2, y2]` 0..1 ของเฟรมหลัก, `box_end` = กรอบปลายทางให้ตามวัตถุที่ขยับ |

### ขั้นที่ 4 — ตรวจออฟไลน์ + Pre-Render QR Audit Gate (0 API)

```powershell
# 1) ตรวจบทพากย์ ซับ คำแปล compliance และ schema — ต้องได้ hard problems=0
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_check.py --content output/<batch>/content.json --all

# 2) คลิปที่มี censor: ตรวจ QR บนต้นฉบับก่อน render — ต้องได้ RESULT: PASS และ UNCOVERED: 0 ทุกคลิป
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_qr_audit.py --content output/<batch>/content.json --out output/<batch>
```

รายงานต่อคลิป: ความยาวบทเทียบ window, การตัดคำของทุกวลี, **รายการซับที่จะเกิดจริง (ไทย + EN)**, compliance audit, ข้อความ TTS — **ผ่านเมื่อ** ท้ายงานเป็น `SUMMARY: N clip(s)  hard problems=0` (exit code 0)

| ข้อความในรายงาน | วิธีแก้ |
| :--- | :--- |
| `MIXED` + `HARD: … cue(s) split a phrase` | เขียนวลีที่ถูก flag ใหม่ตามกฎขั้นที่ 3 (2–3 คำ ไม่จบด้วยตัวเชื่อน) |
| `tokens N: … <-- 4 tokens` หรือ `chars > 15` | ตัดวลีให้สั้นลง |
| `HARD: compliance …` | ตัดคำต้องห้ามออกจากบท/ปก/ป้าย |
| `warn: script N chars outside natural-fit window` | เพิ่ม/ลดวลีให้อยู่ในช่วง |
| `content file problems: …` | แก้โครงสร้าง JSON ตามข้อความ |

### ขั้นที่ 5 — Dry run (0 API)

ซ้อมทั้ง pipeline ด้วยไฟล์เสียงที่มีอยู่แล้ว เพื่อดูปก/ป้าย/ทรานซิชัน/end card โดยไม่ใช้โควต้า (**ซับใน dry run ไม่ตรงเสียง** เพราะเสียงเป็นของยืม)

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json `
  --out output/_dry_<batch> --dry-voice output/<batch เดิม>/<STEM>/.cache/<STEM>/voice_raw.wav <STEM>
```

ดู `output/_dry_<batch>/<STEM>/<STEM>_qa_sheet.jpg` เสร็จแล้วลบ `output/_dry_<batch>` ทิ้ง

### ขั้นที่ 6 — Render จริง (1 TTS request ต่อคลิป)

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json --out output/<batch> <STEM1> <STEM2> …
```

**แนะนำ render คลิปแรกคนเดียวก่อน** แล้วตรวจตามขั้นที่ 7 → ถ้าดีค่อย render ที่เหลือ (ไม่เผาโควต้าถ้า content มีปัญหาแฝง)

driver ทำเอง: เขียน `<STEM>_draft.json` + `pronunciation.json` ลงโฟลเดอร์ของคลิป → เรียก CLI `render --from-draft` ตัวจริง → **บล็อก Gemini text/vision ทุกจุด** (ทั้งระดับฟังก์ชันและระดับ httpx เหลือไว้แค่ endpoint ของ TTS) → แปลซับจาก glossary → จับเวลาด้วย whisper-large
บรรทัดที่ต้องเห็นใน log: `[tts] <STEM>: TTS 3.8 call #1 slot#N http=200 audio=XX.XXs` (**1 บรรทัดต่อคลิป**) และท้ายงาน `ALL DONE … failures=0 stats={"gemini_text_attempts": 0, "tts_calls": N, …}`
ถ้า `gemini_text_attempts` ไม่ใช่ 0 แปลว่ามีอะไรพยายามเรียก Gemini (driver บล็อกไว้และ exit code เป็น 1) · คลิปที่ผ่าน QA แล้วจะถูกข้าม (ทำซ้ำใช้ `--force`) · สถิติอยู่ที่ `output/<batch>/_tts_only_stats.json`

### ขั้นที่ 7 — ตรวจผล

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_verify.py --content output/<batch>/content.json `
  --out output/<batch> --frames output/_frames/verify --asr
```

**ต้องได้ `RESULT: PASS`** (exit code 0) แล้วตรวจต่อด้วยตา:

| ตรวจอะไร | ยังไง | เกณฑ์ |
| :--- | :--- | :--- |
| QA ของทุก output (tiktok / reels / 1:1) | บรรทัด `QA passed=True warn=[]`, `LUFS` ช่วง −16.5 ถึง −13 | ผ่านทั้ง 3 |
| ซับครบและตรงบท | `cues 24/24 exact 24` (จำนวน = จำนวนวลี, ไทย + EN ตรงทุก cue) | ตรง 100% |
| ปก / ป้าย / ปุ่ม / end card | เปิด `output/_frames/verify/<STEM>_moments.jpg` | ปกไม่บังชื่อสินค้า ป้ายไม่ตกขอบ ปุ่มตะกร้าและ end card ขึ้นครบ |
| ซิงค์ซับ | เปิด `<STEM>_sub_sync.jpg` (คู่เฟรม ±0.12 วินาทีรอบขอบ cue มี `expect:` กำกับ) | ซับสลับตาม expect ทุกคู่ |
| เสียงพากย์ | `raw take: … chars/s … similarity` + `transcript:` | 10–12 ตัวอักษร/วินาที, similarity ≥ 0.6, transcript ครบทุกวลีและชื่อสินค้าไม่เพี้ยน |
| ซิงค์บนเสียงรวม | `final-mix sync: … max off` | max ไม่เกิน 0.5 วินาที |
| จังหวะเสียง | `voice x1.04 tempo 1.0` = พอดีคลิป | `warn: voice sped up` = บทยาวกว่าคลิปเล็กน้อย (ยังใช้ได้) |

> [!WARNING]
> **Agent ฟังเสียงไม่ได้** — การ "ตรวจเสียง" ทำได้ด้วยการถอดเสียงด้วย whisper-large ในเครื่องเท่านั้น (ตัวสะกดใน transcript อาจต่างจากบทแบบพ้องเสียง เช่น ซอง→สอง รส→รถ ถือว่าปกติ)
> จึงต้องแจ้งผู้ใช้เสมอว่า**ขอให้ฟังยืนยันชื่อสินค้าและคำอ่านเองสักครั้ง**

### ขั้นที่ 8 — ส่งมอบ (ตรวจ manifest + SHA-256)

1. ตรวจ `manifest.json` ทุกคลิป (`outputs[i].qa.passed == true`, `errors == []`) แล้วคัดลอก `output/<batch>/<STEM>/<STEM>_reels.mp4` ไปยัง **`C:\Users\sj88888888\Videos\For bot\<ชื่อโฟลเดอร์สินค้า>\`** ทุกครั้งหลังทำเสร็จ (กฎถาวร 2026-12-02 — เว้นแต่ผู้ใช้ระบุปลายทางอื่น) พร้อมยืนยัน **SHA-256** ให้ตรงกัน 100% ทุกไฟล์ (ดูสคริปต์ PowerShell ใน [docs/WORKFLOW_TTS_ONLY.md §12.1](docs/WORKFLOW_TTS_ONLY.md))
2. ลบโฟลเดอร์ชั่วคราว (`output/_dry_*`, `output/_frames/`, `D:\autocute_tmp`) · take ที่ถูกแทนเก็บไว้ใต้ `output/<batch>/_take*/`
3. รายงานผู้ใช้เป็นภาษาไทย: ตารางต่อคลิป (สินค้า / ปก / อนิเมชัน / ซับ / QA / QR audit), สิ่งที่ตรวจแล้ว, ข้อที่ผู้ใช้ต้องยืนยันเอง (รสชาติ / วิธีใช้ที่สมมติ / ชื่อสินค้าที่อ่านจากฉลากเบลอ / ให้ฟังเสียง), โควต้าที่ใช้, คีย์ (รายงานเฉพาะจำนวนสล็อต) และทางเลือกแก้ไขแบบไม่ใช้ TTS

### แก้ไขโดยไม่ใช้ TTS (0 API)

เมื่อ**บทพากย์ไม่เปลี่ยน** ห้ามเจนเสียงใหม่ — `--reuse-voice` จะใช้ `output/<batch>/<STEM>/.cache/<STEM>/voice_raw.wav` เดิม (ถ้าบทเปลี่ยนแม้แต่คำเดียว driver จะเจนเสียงใหม่เอง และพิมพ์เหตุผลใน log) · หลังเจนเสียงสำเร็จ driver บันทึก `tts_take.json` ไว้ข้าง `voice_raw.wav` ทันที จึง reuse เสียงได้แม้ render ล้มกลางทางก่อนมี `state.json`

```powershell
# เปลี่ยนทรานซิชัน / ปก / สไตล์ซับ / โลก ฯลฯ (ธงท้ายสุดชนะ เหมือน CLI)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json `
  --out output/<batch> --reuse-voice --force --extra=--transition --extra=whip <STEM>

# แก้ปก / ป้าย / กรอบสินค้า / คำแปล EN ใน content.json โดยบทพากย์เดิม
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json `
  --out output/<batch> --reuse-voice --force <STEM>
```

ธงที่ขึ้นต้นด้วย `--` ต้องส่งผ่าน `--extra=--ชื่อธง` (ใช้เครื่องหมาย `=`) · take เดิมพากย์เร่ง/เอื้อน → ใส่ `tts_style` แล้ว `--force` เฉพาะคลิปนั้น (ใช้ 1 TTS) · overlay อย่างเดียวยังใช้ `restyle` / `patch` Tier 0 ได้ตามเดิม (0 API)

### Troubleshooting ของ workflow นี้

| อาการ | สาเหตุ | วิธีแก้ |
| :--- | :--- | :--- |
| `content file problems: …` | JSON ผิด schema | แก้ตามข้อความ เทียบกับ [tts_only_example.content.json](.agents/skills/sj88-auto-cute/references/tts_only_example.content.json) |
| `HARD: … cue(s) split a phrase` | วลีไม่เข้ากฎ chunker | แก้วลีตามกฎขั้นที่ 3 แล้วรัน check ใหม่ (0 API) |
| `[tts] … HTTP 429 … limit: 10 requests per day` | คีย์สล็อตนั้นโควต้าหมด | ปกติ — `ApiKeyRing` ข้ามไปสล็อตถัดไปเอง ถ้าหมดทุกสล็อตให้เพิ่มคีย์ใน `.env` |
| `warn: voice sped up to x1.1x` | บทยาวกว่าคลิป | ยอมรับได้ หรือตัดวลีแล้ว render ใหม่ (1 TTS) |
| `sfx kinds not in the engine: [...]` | ใส่ชนิดเสียงที่ไม่มีในบล็อก `sfx` | ใช้ชนิดที่มี: `pop whoosh whoosh_out impact_sub riser ding_cta swish boing zip boom ding` (0 API แก้ได้) |
| เอฟเฟกต์ (`fx`) ตกนอกตัวสินค้า | กรอบ `box` ไม่ตรงตำแหน่งวัตถุในคลิปที่ตัด/ซูมแล้ว หรือวัตถุขยับระหว่างจังหวะ | ดู `output/_frames/verify/<STEM>_fx.jpg` แก้ `box` และใส่ `box_end` ให้ตามวัตถุ แล้ว render ซ้ำ `--reuse-voice --force` (0 API) |
| คลิปมืดกว่าต้นฉบับ | โทนสีที่มี `vignette` ลดความสว่างเฉลี่ยบนจอแนวตั้ง: `film_moody` ≈ −25%, `appetizing_warm` ≈ −10%, `viral_vivid` ≈ −12% (วัดบนเฟรมเทากลาง 1080x1920; สองโทนหลังลด vignette เป็น PI/8 เมื่อ 2026-11-28 — ก่อนลดจะ −17% / −15%; `standard`/`tech_punch` ≈ 0, `clean_beauty` +13%, `teal_orange` ≈ +1–3%) | ใส่ `--exposure auto` (วัดแสงจริงแล้วชดเชยให้ — กฎของ workflow ตั้งแต่ 2026-11-28) หรือเปลี่ยน `--look` / ปรับ `COLOR_LOOK_PRESETS` แล้ว `--reuse-voice --force` (0 API) |
| similarity ต่ำ / `rushed take (> 12.5 chars/s)` | take เอื้อนหรือเร่งเกิน | ใส่ `tts_style` (อังกฤษ: ช้าลง ออกเสียงชื่อสินค้าชัด) แล้ว `--force` เฉพาะคลิปนั้น (1 TTS) |
| `GeminiTextBlocked: …` | มี path ในโค้ดพยายามเรียก Gemini text/vision | ดีแล้ว — บล็อกสำเร็จ ตรวจว่า content ไม่มีคำผิดกฎ compliance (จะทำให้ต้อง rewrite) |
| render ล้มหลังเจนเสียง (เช่น `ดึงเฟรมท้ายสำหรับ CTA End-Card ไม่สำเร็จ`) | บั๊กเดิมของ end card เมื่อเสียงยาวกว่าภาพ — **แก้แล้ว** (2026-11-27) | แก้สาเหตุแล้วรัน `tts_only_render.py --reuse-voice` — เสียงเดิมถูกบันทึกใน `tts_take.json` จึงไม่เสีย TTS เพิ่ม |
| `error: argument --extra: expected one argument` | ธงที่ขึ้นต้นด้วย `--` ถูก argparse กิน | ใช้ `--extra=--transition --extra=whip` |
| สติ๊กเกอร์เซนเซอร์ลอยเยื้องจาก QR / หน้ายิ้มไม่ตรงตัวสติ๊กเกอร์ | drawing `\p1` ของ libass ถูกถอยตำแหน่งด้วย bounding box ของตัวเองเมื่อใช้ `\an5` — **แก้แล้ว** (ทุกเลเยอร์ยึด `\an7` = จุดกำเนิดของ drawing ตรง anchor; มี test วาดผ่าน libass จริง) | render ซ้ำด้วยโค้ดใหม่ `--reuse-voice --force` (0 API); ตรวจ `output/_frames/verify/<STEM>_censor.jpg` |
| สติ๊กเกอร์ไปตามของอื่น / QR โผล่ | กรอบ seed อ่านผิดจากภาพย่อ หรือป้ายถูกนิ้ว/เบลอ/ซ่อนนาน ๆ | วาดกรอบ seed ลงบนเฟรมซูมแล้วดูก่อน (กล่องครอบป้ายทั้งป้าย) · คลิปที่ป้ายหายไปช่วงหนึ่งให้ใส่ seed ที่สอง + `since`/`until` · ตรวจ `censor Ns` กับความยาวคลิปในสรุป verify |
| `darker than its exposure target` จาก verify | render ไม่ได้ใส่ `--exposure auto` หรือโทนสีกินความสว่าง | ใส่ `--exposure auto` ใน `args` ของคลิปแล้ว render ซ้ำ; ดู `branding.exposure` ใน manifest ว่าตัดสินใจอะไร |
| ทรานซิชัน `zoom` มีเฟรมสีเรียบ 1–2 เฟรมต่อจุดตัด | xfade `zoomin` ของ FFmpeg เป็นแบบนี้ | เปลี่ยนเป็น `whip` ด้วย `--reuse-voice --extra=--transition --extra=whip` (0 API) |
| ตัวอักษรไทยในคอนโซลเป็นกล่อง | คอนโซลไม่ใช่ UTF-8 | รันด้วย `PYTHONUTF8=1` หรือดูไฟล์ log |
| โมเดล whisper-large ยังไม่อยู่ในแคช | ครั้งแรกของเครื่อง | driver ดาวน์โหลดให้เองครั้งเดียว (ราว 1.6 GB) |
| `darker than its exposure target` บนคลิปซองสีเข้ม / เฟรม 0 มืดมาก ทั้งที่ใส่ `--exposure auto` | `source_luma` ใช้ `-skip_frame nokey` ถ่วงเฟรม 0 สูงเมื่อเปิดด้วย `--transition fade` | แก้ **0 API** (`--reuse-voice --force`): (1) `quality_cloud_postcard --cover-scale 0.72–0.78 --text-anim none` หรือ (2) `--cut-mode smart --seg-min 4.5 --seg-max 6.0 --transition cut` (**ห้าม**ใช้ `--cut-mode keep`) |
| `tts_only_qr_audit.py` ฟ้อง `UNCOVERED` บนชาม/ตะเกียบ กับ QR ใต้เทปขุ่น | seed เล็กบนเทปขุ่นคอนทราสต์ต่ำ ทำให้ template จับวัตถุอื่น | ใช้ **1 seed ใหญ่ใกล้ซอง** ครอบทั้งแผ่นเทปขุ่น + `@Purefoods` + กรอบ QR โดยเว้นขอบชามขาว/ตะเกียบ/หูหม้อ แล้ว audit ซ้ำจน `UNCOVERED: 0` (0 API) |
| `--reuse-voice` ข้ามคลิปไม่ยอม render ใหม่ | คลิปมี `manifest.json` ผ่านอยู่แล้ว | ใส่ **`--force --reuse-voice`** คู่กันเสมอ (0 API) |
| `invalid choice: 'none'` จาก `--transition` | ค่าที่รองรับคือ `cut`, `fade`, `whip`, `zoom` | ใช้ `--transition cut` (ปิดอนิเมชันปกใช้ `--text-anim none`) |
| PowerShell 5.1 error `The token '&&'` / ไดรฟ์ `C:` เต็ม | PS 5.1 ไม่รองรับ `&&` / `%TEMP%` อยู่บน `C:` | ใช้ `; if ($LASTEXITCODE -eq 0) { ... }` และตั้ง `$env:TEMP = 'D:\autocute_tmp'; $env:TMP = 'D:\autocute_tmp'` |

### บันทึกการใช้งานจริงรอบแรก (2026-11-27) — ทำอะไรบ้าง

4 คลิปซองเพียวฟู้ดส์ (Pure Foods) ความยาว 21.9–25.8 วินาที ขอแบบ "เทพ ๆ มีอนิเมชันสวย" · บันทึกเหตุการณ์แบบละเอียดทุกขั้นอยู่ใน [docs/WORKFLOW_TTS_ONLY.md §12](docs/WORKFLOW_TTS_ONLY.md)

| คลิป | สินค้า | ปก / การวิ่ง / ซับ | ทรานซิชัน / โทนสี | ซับไทย+EN | ความยาว | ความเร็วเสียง | similarity | QA |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 084203 | น้ำจิ้มหมึกสุดซอสต์ | gold_editorial / zoom_pop / word_bounce | zoom / appetizing_warm | 24/24 | 26.4 s | ×1.118 | 0.806 | ผ่าน 0 warn |
| 084329 | น้ำซอสหมักเนื้อ รสหมักเนื้อ 中式 | quality_red_ticket / whip_pan / hormozi_pill | whip / viral_vivid | 22/22 | 24.1 s | ×1.118 | 0.803 | ผ่าน 0 warn |
| 084428 | ซุปภาเจี้ยบบีน since 1993 | quality_noir_marquee / drop_in / hormozi_pill | zoom / appetizing_warm | 24/24 | 27.5 s | ×1.04 (พอดีคลิป) | 0.821 | ผ่าน 0 warn |
| 084519 | ซอสสลัดวาซะบิ แซ่บซ่า สไตล์เกาหลี | quality_lime_meter / slide_rl / word_bounce | whip / viral_vivid | 21/21 | 24.2 s | ×1.12 | 0.692 | ผ่าน 0 warn |

- **Gemini text/vision: 0 ครั้ง** · **TTS ใช้ 12 requests** = เจนเสียงจริง 6 (เสียเปล่า 2: บทยาวเกิน 1 + พากย์เร่งเกิน 1) + ping ทดสอบคีย์ 6 · ซับครบ 100% ทั้ง 12 output · Reels อยู่ที่ `output/Real/00002/`
- **บทเรียนที่กลายเป็นกฎของ workflow:** บทประโยคยาวถูกตัดซับหัดกลางคำ 46 จุด → กฎ "วลี 2–3 คำ = 1 ซับ" + `tts_only_check.py` · คิดความเร็วพากย์ผิด (13 → จริง 10.2–11.3) → natural-fit window ·
  take หนึ่งพากย์เร่งจนชื่อสินค้าเอื้อน → สัญญาณเตือน `rushed take` + ทางแก้ `tts_style` · log นับ TTS เกินจริง → `_tts_only_stats.json` นับจริง

### บันทึกรอบ 2026-11-28 (`sjza88`) — คลิป 4K × 17, เซนเซอร์ QR, ปรับแสง, ซูมเต็มที่

17 คลิป Canon 4K ของ เพียวฟู้ดส์ (ซอสหมักสเต็ก 4 · ซอสโกเกียวซอสไก่ สูตรเผ็ด X2 3 · Cheesy Dip 6 · ซุปภาเจี้ยบเนื้อ 4) ทำตามกฎเดียวกันทุกคลิป: `--zoom-max 1.9 --exposure auto --cover-position bottom`
(+ `--cover-scale 0.72–0.78` สำหรับ close-up เพื่อไม่บังชื่อสินค้า) · ป้าย "Scan QR Code" บนซอง 4 คลิปถูกปิดด้วยสติ๊กเกอร์ยิ้มที่ตามป้ายด้วย tracker และผ่านการตรวจอิสระ 391 เฟรม (`tts_only_qr_audit.py`) ·
**TTS 19 requests** (17 + เจนใหม่ 2 เพราะ take แรกพากย์เร่ง) · Gemini text 0 · ซับตรงบท 100% ทั้ง 51 export · Reels อยู่ที่ `output/Real/00005/` · ตารางต่อคลิปและบทเรียนอยู่ใน [docs/WORKFLOW_TTS_ONLY.md §12.5](docs/WORKFLOW_TTS_ONLY.md)

### บันทึกรอบ 2026-11-29 (`solar`) — คลิปผสม: พูดเอง 3 + ไม่พูด 3

6 คลิปกลางคืนของไฟสตริงหลอดเอดิสันโซลาร์เซลล์ (1080p) ทำตามกฎ "คลิปที่พูดเองเก็บเสียงต้นฉบับ": 3 คลิปที่พรีเซนเตอร์พูดใช้ `"audio": "speech"` (0 TTS) — Silero VAD ตัดเดดแอร์ 9 จุด,
ซับ = ทรานสคริปต์ที่ทำความสะอาดแล้ว จับเวลาด้วย Whisper large + ตัวจับคู่คำแบบ DP (`subtitles/word_align.py`, sync เฉลี่ย 0.07–0.18 วิ) · 3 คลิป b-roll พากย์ TTS 3.8
(take 9.1–10.9 ตัวอักษร/วิ, similarity 0.87–0.91, sync ≤ 0.30 วิ) · ปกล่าง ×0.72–0.8 · ป้าย 5–7 ใบต่อคลิป · sparkle/shine 3–4 จุด · `--exposure auto` (กฎกลางคืนใหม่) ·
**TTS 4 requests** (6911 เจนใหม่ 1 เพราะ take แรกพากย์เร่ง) · Gemini text 0 · ซับตรงบท 100% ทั้ง 18 export · Reels อยู่ที่ `output/Real/00006/` · ตารางต่อคลิปและบทเรียนอยู่ใน [docs/WORKFLOW_TTS_ONLY.md §12.6](docs/WORKFLOW_TTS_ONLY.md)

### บันทึกรอบ 2026-11-29 เย็น (`sabu`) — คลิปเดียว 15.7 วิ 4K b-roll · น้ำจิ้มข้นสุกี้ยกี้ เพียวฟู้ดส์

b-roll จิ้มเนื้อในชามซอสงา (ไม่มีเสียงพูด → TTS 3.8, take เดียว 14.5 วิ, similarity 0.88, sync ≤ 0.33 วิ) · ปก `quality_noir_marquee` ล่าง ×0.78 · ป้าย 4 ใบ · fx 3 event ·
**QR "ติดต่อเรา @Purefoods" บนซองหน้า** ถูกปิดด้วยสติ๊กเกอร์ยิ้มที่ตามด้วย 5 seed บน 3 ช่วงของต้นฉบับ (`tts_only_qr_audit.py` PASS 35 เฟรมชัด 0 เฟรมไม่ครอบ) ·
**TTS 1 request** · Gemini text 0 · Reels อยู่ที่ `output/Real/00007/` · **คลิปที่สองของโฟลเดอร์เดียวกัน** (`VID_20261129_135700`, ซุปภาเจียบเนื้อ since 1993 หน้าหม้อสุกี้: b-roll 16.9 วิ ไม่มี QR, `charcoal_mono` / `slide_up` / `word_bounce`, TTS 1 request, take 12.4 ตัวอักษร/วิ similarity 0.90) → `output/Real/00008/` · รอบนี้พบว่า verify เคยวัดความสว่าง**รวมเอนด์การ์ด** (ภาพเบลอมืด) จึง FAIL หลอดบนคลิปที่พื้นหลังท้ายมืด และตัวคูณของโทนสีเคยวัดจากเฟรมเทาแบน ๆ → แก้ทั้งสองอย่าง (วัดเฉพาะช่วงภาพ / วัดโทนสีบนเฟรมของคลิปเอง) · บันทึกและบทเรียนอยู่ใน [docs/WORKFLOW_TTS_ONLY.md §12.7](docs/WORKFLOW_TTS_ONLY.md)

### บันทึกรอบ 2026-12-01 / 2026-12-02 (`nntv`: `dip` × 9, `gai` × 12, `stek` × 6, `nga` × 5)

32 คลิป 4K b-roll เพียวฟู้ดส์ 4 กลุ่ม (`nntv/dip` 9 คลิป → `Videos\For bot\dip`, `nntv/gai` 12 คลิป → `Videos\For bot\gai`, `nntv/stek` 6 คลิป → `Videos\For bot\stek`, `nntv/nga` 5 คลิป → `output/Real/00053`–`00057`) — **Gemini text 0 ครั้ง**, **TTS รวม 33 requests** (ซ่อม rushed take 1 คลิปใน `stek`), ผ่าน `tts_only_verify.py --asr` และ `tts_only_qr_audit.py` (`UNCOVERED: 0`) ทุกคลิป และยืนยัน SHA-256 ครบทุกไฟล์ส่งมอบ · บทเรียนหลักที่อัปเกรดเข้าคู่มือ: Dark Frame-0 Exposure Fix (0 API), QR ใต้เทปขุ่น + Line `@Purefoods` (1 seed ใหญ่ใกล้ซอง), Pre-Render QR Audit Gate, VAD+ASR triage กันเสียงคุยรอบฉาก/Whisper หลอน, และย้าย `%TEMP%` ไป `D:\autocute_tmp` · รายละเอียดครบใน [docs/WORKFLOW_TTS_ONLY.md §12.8](docs/WORKFLOW_TTS_ONLY.md)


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
7. **Kinetic Text Enter/Exit Engine (`text_anim.py`) — 12 รูปแบบ**: ปก 3 บรรทัดพร้อมป้ายริบบิ้น, Callout, ซับไทย/2 ภาษา และ CTA End-Card วิ่งเข้า-หยุด-วิ่งออกพร้อมกันเป๊ะระดับพิกเซล (`slide_alt`, `slide_lr`, `slide_rl`, `whip_pan`, `slide_up`, `drop_in`, `zoom_pop`, `pop`, `blur_zoom` เบลอโฟกัส, `bounce_drop` ตกลงมาเด้งดึ๋ง, `flip_in` พลิก 3D, `none`) + แยกอนิเมชั่นซับ (`--sub-anim`) + ปรับสปีด (`--anim-speed`)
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
22. **Product FX — เอฟเฟกต์บนตัวสินค้า/อาหารในภาพ (`cover/product_fx.py`)**: `sparkle` ประกายทอง, `shine` แสงเงาวาบ, `flame` เปลวไฟ วาดเป็น ASS vector ใต้ซับ/ป้ายทุกชนิด จับจังหวะเริ่มกับวลีในบทพากย์ (`at`) และตามวัตถุที่ขยับได้ด้วย `box` → `box_end` ใช้ผ่านบล็อก `fx` ของ content file หรือ `--fx-json` (0 API)
20. **Smart 3-Tier `patch` & `restyle` + Brand Presets + Hook A/B/C + Social Pack + PNG Logo + CTA End-Card**: แก้ปก/ซับ/อนิเมชั่นใน ~4–13 วิ (`Tier 0`, 0 API) หรือเปลี่ยนเสียง/สคริปต์ใน ~12 วิ (`Tier 1`, ใช้ `cut_base.mp4` เดิม) + แตก 3 เวอร์ชัน Hook A/B/C ใน 1 Vision call
21. **Production Factory & Automated QA Gate**: `doctor` ตรวจเครื่อง, Atomic SQLite `--sku` naming, Resumable `batch --resume` (CSV/JSON/Folder), `watch` daemon, `.usage_log.jsonl`, QA Gate + 5-Panel Contact Sheet, `report.html` และ Verified ZIP (`SHA256SUMS.txt`)
23. **4K zoom + Auto exposure (`media/ken_burns.py`, `media/exposure.py`, `--zoom-max`, `--exposure auto`)**: ต้นฉบับ 4K ถูก crop จากเฟรมทำงานความละเอียดสูงก่อน zoompan จึงซูมเข้า-ออกได้ถึง `--zoom-max 1.9` แบบคมทุกช็อต (ค่าเดิม 1.26 ยังให้ผลเหมือนเดิมทุกฟังก์ชัน) · ปรับแสงด้วยการวัด luma ของเฟรมจริง + ผลของโทนสีที่วัดจาก FFmpeg เอง → `eq=gamma` นำหน้าโทนสี (ภาพตัดสินคาด 23% มืดกว่าต้นฉบับไม่ได้อีก) · `vignette` ของ `appetizing_warm`/`viral_vivid` บางลงเป็น PI/8
24. **Censor stickers + Tracker (`cover/tracker.py`, `cover/censor.py`, `--censor-json`)**: ปิด QR Code/เบอร์โทร/โลโก้คู่แข่งที่ขยับไปมาในคลิปด้วยสติ๊กเกอร์ยิ้ม — Agent ให้ seed (เวลา + กรอบ) ระบบตามด้วย template matching + badge finder ตามสี แล้ววาดสติ๊กเกอร์ทุกเลเยอร์ด้วยจุดยึด `\an7` ของ libass (0 API) · verify มีแผ่น `<STEM>_censor.jpg` และตรวจความครอบ
25. **Talking clips — own voice kept (`"audio": "speech"`, `audio_dsp/speech.py`, `subtitles/word_align.py`)**: คลิปที่พรีเซนเตอร์พูดเองไม่ต้องพากย์ทับ — Silero VAD หาช่วงพูดจริงแล้วตัดเดดแอร์ (ช่วงเงียบ > 0.6 วิ → 0.35 วิ, ช็อต 2.4–4.2 วิ ที่จุดเงียบสุด, ปากตรงเสียงทุกจุดตัด), เสียงเดิมถูกลดนอยส์/มาสเตอร์/ใส่ BGM และ SFX, ซับคือ transcript ที่ล้างแล้ว (`phrases`) จับเวลาด้วย Whisper large 4 หน้าต่าง × 2 แทร็ก แล้วจับคู่คำต่อคำด้วย DP (คำซ้ำตามลำดับ คำที่ฟังไม่ได้ถูกกางเวลา) — render ไม่ใช้ TTS; สำรวจคลิปด้วย `tts_only_speech.py --input … --asr --json …` · รอบเดียวกัน: `--exposure auto` กับคลิปกลางคืนยกตามสัดส่วน ×1.5 (ไม่เกิน 132) และไม่นับหลอดไฟเป็นไฮไลต์แตก · เสียงพูดผ่าน **DeepFilterNet3** (`audio_dsp/denoise.py`, `--speech-denoise auto`) — พื้นเสียงระหว่างวลีลดลงอีก 17–34 dB โดยเสียงพูดแทบไม่เปลี่ยน (ตัวเดิม `afftdn` ลดได้ 3–5 dB)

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

# 2b) ทางเลือก — ตัดเสียงรบกวนของคลิปที่พูดเองด้วย DeepFilterNet3 (ติดตั้งแบบไม่มี dependency เท่านั้น: แพ็กเกจล็อก numpy < 2)
py -3.11 -m pip install --no-deps deepfilternet==0.5.6 deepfilterlib==0.5.6

# 3) ตั้งค่าคีย์ Google API (ห้าม commit ไฟล์ .env — ถูกกันไว้ใน .gitignore แล้ว)
Copy-Item .env.example .env
# เปิด .env แล้วใส่คีย์ของคุณ:
# GOOGLE_TTS_API_KEYS=KEY_1,KEY_2,KEY_3

# 4) ตรวจความพร้อมเครื่อง (0 API) + ลิสต์สล็อตคีย์ใน .env (ไม่พิมพ์คีย์)
py -3.11 scripts/autocute.py doctor
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py
#    ทดสอบ TTS ทุกสล็อตแบบจริง (ใช้โควต้า 1 ครั้ง/คีย์ — ทำครั้งเดียวก่อนเริ่ม batch):  เพิ่ม --ping
#    หมายเหตุ: คีย์ Google Gemini ใช้เพื่อเจนเสียง gemini-3.8-flash-tts เท่านั้น (ดู docs/WORKFLOW_TTS_ONLY.md) — ไม่ต้องใช้ doctor --ping-api
```

> [!CAUTION]
> **ความปลอดภัยคีย์ API**: เก็บคีย์ Google API ไว้เฉพาะในไฟล์ `.env` ภายในเครื่องเท่านั้น (ไฟล์ `.env` ถูกกันไว้ใน `.gitignore`) ห้ามวางคีย์ลงในโค้ด, Preset JSON หรือคอมมิตขึ้น Git เด็ดขาด

---

## 🚀 12 คำสั่งหลัก (Subcommands Quick Reference)

เรียกใช้งานผ่าน `py -3.11 scripts/autocute.py <command> [flags]` (หากไม่ระบุ `<command>` จะถือเป็น `render` โดยอัตโนมัติ)

> [!NOTE]
> คำสั่งที่เรียก **Gemini Vision/Text** (`draft`, `render` ที่ไม่มี `--from-draft`, `translate`, `clip-highlights`, `batch`, `watch`) **ปิดไว้ตามค่าเริ่มต้น** — คีย์ Google Gemini ถูกใช้เพื่อเจนเสียงเท่านั้น
> งานผลิตใช้ [TTS-only Workflow](docs/WORKFLOW_TTS_ONLY.md) แทน (`render --from-draft` ผ่าน `tts_only_render.py` ซึ่งบล็อก Gemini text ทุกจุด)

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

> [!IMPORTANT]
> สูตรที่สั่ง `render` / `draft` / `clip-highlights` โดยตรง **เรียก Gemini Vision/Text** (เขียนสคริปต์ ปก ป้าย แปลซับ) — เก็บไว้สำหรับผู้ใช้ที่เลือกเปิดใช้เอง
> งานผลิตจริงให้ใช้ **[TTS-only Workflow](docs/WORKFLOW_TTS_ONLY.md)** ซึ่งได้ผลลัพธ์แบบเดียวกัน (preset, motion kit, export matrix) โดยไม่เรียก Gemini ข้อความเลย และใช้ TTS 1 ครั้ง/คลิป

### สูตร 0: TTS-only Workflow — คีย์ Gemini ใช้เจนเสียงเท่านั้น (Agent อ่านภาพและเขียนบทเอง)
```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4                                          # 1) เฟรมให้ Agent อ่าน (0 API)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_check.py --content output/<batch>/content.json --all                      # 2) ตรวจก่อนใช้โควต้า → hard problems=0
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json --out output/<batch> <STEM>  # 3) เรนเดอร์ (1 TTS/คลิป)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_verify.py --content output/<batch>/content.json --out output/<batch> --frames output/_frames/verify --asr  # 4) ตรวจผล → RESULT: PASS
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_qr_audit.py --content output/<batch>/content.json   # 5) คลิปที่มีสติ๊กเกอร์ QR: ตรวจอิสระว่าครอบทุกเฟรม → RESULT: PASS
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_speech.py --input input/<STEM>.mp4 --asr --json output/_frames/<STEM>_asr.json   # (คลิปที่พูดเอง: แผนตัดเดดแอร์ + transcript พร้อมเวลา — render 0 TTS)
```
คลิปที่มี QR Code / เบอร์โทร / โลโก้คู่แข่ง: อ่านกรอบจาก `tts_only_frames.py --input … --grid --width 1600` (เฟรมเต็มพร้อมกริด) → ตรวจกรอบด้วย `tts_only_seed.py --input input/<STEM>.mp4 --at 9.5 --box 0.78 0.46 0.90 0.54 --out output/_frames/seed/qr.jpg` → ใส่บล็อก `censor` → หลัง render รัน `tts_only_qr_audit.py` (บรรทัด 5) และเปิด `output/_frames/verify/<STEM>_censor.jpg`
`output/<batch>/content.json` = บทพากย์ (วลี 2–3 คำ + คำแปล EN), ปก, ป้าย, กรอบสินค้า, แคปชัน และชุดอนิเมชันของทุกคลิปใน batch — คัดลอกแม่แบบจริงได้จาก [tts_only_example.content.json](.agents/skills/sj88-auto-cute/references/tts_only_example.content.json)
อธิบายทีละขั้น พร้อมกฎการเขียนบทพากย์ การตรวจผล และ Troubleshooting: หัวข้อ **🧭 Workflow มาตรฐาน** ด้านบน และ [docs/WORKFLOW_TTS_ONLY.md](docs/WORKFLOW_TTS_ONLY.md)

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
│   ├── SKILL.md                  # คู่มือสกิลหลักสำหรับ AI Agent (เริ่มจาก TTS-only Workflow)
│   ├── scripts/                  # TTS-only Workflow: tts_only_frames / check / render / verify / keys / seed / qr_audit / speech (+ common, asr)
│   └── references/
│       ├── catalog.md            # แคตตาล็อกเต็ม 30 เสียง, 55 ปก, 8 ซับ, 12 อนิเมชั่น, 7 โทนสี, 11 SFX, 3 Product FX, ฯลฯ
│       └── tts_only_example.content.json  # ไฟล์ content จริงของรอบ 2026-11-27 (แม่แบบของ TTS-only Workflow)
├── docs/
│   ├── WORKFLOW_TTS_ONLY.md      # ⭐ เวิร์กโฟลว์ผลิตปัจจุบัน: Gemini = เจนเสียงเท่านั้น (ทีละขั้น + บันทึก batch จริง)
│   ├── ARCHITECTURE.md           # สถาปัตยกรรมเชิงลึกครบทั้ง 22 โมดูล
│   ├── CLI_REFERENCE.md          # คู่มือคำสั่ง 12 Subcommands + 100+ Flags + JSON/CSV Schemas
│   ├── MCP_AND_AGENT_GUIDE.md    # คู่มือ MCP Server 9 Tools & Playbook สำหรับ AI Agent
│   ├── TROUBLESHOOTING.md        # เกณฑ์ QA Gate และคู่มือแก้ปัญหา
│   └── assets/                   # ภาพ QA Contact Sheet & Motion Strip ตัวอย่างจริง
├── presets/
│   └── spicy_review.json         # Brand Preset ตัวอย่างพร้อมใช้งาน
├── scripts/
│   ├── autocute.py               # Launcher ของ CLI (12 Subcommands) → src/sj88_autocute/cli/
│   └── mcp_server.py             # Launcher ของ MCP Server (JSON-RPC 2.0 stdio, 9 Tools) → src/sj88_autocute/mcp/
├── src/sj88_autocute/            # เอนจินหลัก — ทุกไฟล์ไม่เกิน 400 บรรทัด
│   ├── agent_ops.py              # doctor, Atomic SQLite SKU, .usage_log.jsonl, watch
│   ├── audio_dsp/                # Vocal Mastering (4 presets), amix normalize=0, ducking, SFX, original-audio prep
│   ├── batch_report.py           # Social Pack, HTML QA Gallery, Verified ZIP, CSV/JSON Batch
│   ├── cli/                      # CLI: parser, config builder, command handlers, main
│   ├── compliance.py             # TikTok Shop / Shopee / Thai FDA Guard + Auto-Safe Rewrite
│   ├── config.py                 # .env loader, ApiKeyRing failover, tool & Thai font finder
│   ├── cover/                    # Voice8 cover presets + Custom Cover + 3-Dir Face/ROI Adaptive Layout + Overlays + Product FX (sparkle/shine/flame) + Tracker (tracker.py) + Censor stickers (censor.py)
│   ├── google_tts_38.py          # Google TTS 3.8 client (30 voices, 11 tones, multi-lang)
│   ├── highlights.py             # Long-Video Whisper ASR + Gemini Viral Highlight Clipper
│   ├── media/                    # FFmpeg tools, Cut planners, Green Screen/Ken Burns/Auto-Fit render (4K working frame), mux + exposure.py (auto exposure) + ken_burns.py (zoom trajectories)
│   ├── mcp/                      # MCP: tool schemas, dispatch, JSON-RPC 2.0 server
│   ├── photo_reel.py             # Photo-to-Reel, PNG Brand Logo Overlay, Animated CTA End-Card
│   ├── pipeline/                 # Orchestrator (render, draft, restyle, patch, translate, batch, watch)
│   ├── platform_safe.py          # TikTok/Reels/Shorts UI Safe-Zone + Smart Auto-Reframe
│   ├── qa_verify.py              # Automated QA Gate (LUFS/Peak/ASR/Copy/Cover Diff) + Contact Sheet
│   ├── shot_scorer.py            # CV Sharpness/Exposure/Scene Scorer + Auto-Trim + Hero Hook
│   ├── spoken_hook.py            # Spoken Hook headline extractor
│   ├── subtitles/                # Clause-Aware Thai WordSub, Whisper Alignment, Keyword Highlight, ASS/SRT
│   ├── text_anim.py              # Kinetic 2-Phase Enter/Hold/Exit Motion Engine (12 presets)
│   ├── thai_normalizer.py        # Dual-Track Thai TTS Normalizer (brands, units, dates, ฿, x2)
│   ├── timeline.py               # Export Matrix Parser + Editable *_timeline.json I/O
│   ├── translator.py             # 7-Language Transcribe, Translate, Dub & Bilingual Cues
│   ├── vision_script/            # Gemini 3.8 Vision: prompts, client, OCR + ROI Boxes + Script + Variants
│   └── voice_lab.py              # Parallel Voice Audition Lab + Thai Delivery Translator + Mood BGM
├── tests/
│   ├── test_v2_upgrades.py       # Unit Tests แยกตามเวอร์ชัน (v2 … v6)
│   ├── … test_v6_viral.py
│   ├── test_tts_only_workflow.py # TTS-only Workflow: ตรวจ content, แปลซับในเครื่อง, กฎการตัดซับ, การบล็อก Gemini text
│   ├── test_end_card_tail_frame.py # End-Card ต้องหาเฟรมท้ายได้แม้เสียงยาวกว่าภาพ
│   ├── test_v7_motion_kit.py     # v7 Motion Kit: อนิเมชั่นตัวหนังสือใหม่, SFX ใหม่, โทน teal_orange, แผนเสียง `sfx`
│   ├── test_product_fx.py       # Product FX: ตรวจ event, ผูกวลีกับ cue, แถว ASS และการเผาจริงด้วย libass
│   ├── test_4k_toolkit.py       # 4K toolkit: zoom trajectories + hi-res working frame, auto exposure, tracker (badge finder, since/until), sticker rows วาดผ่าน libass จริง + ดึงกลับเข้าเฟรม, --cover-scale
│   ├── test_speech_mode.py      # คลิปพูดเอง: แผนตัดเดดแอร์, shot plan, แทร็กที่ตัดแล้ว, FFmpeg 9 graph file, จับคู่คำแบบ DP, SFX ของกิ่งเสียงต้นฉบับ
│   └── test_file_size_budget.py  # กันทุกไฟล์ .py ไม่ให้เกิน 400 บรรทัด + ตรวจ import path เดิม
├── .env.example                  # เทมเพลตตั้งค่าคีย์ (คัดลอกเป็น .env)
├── AGENTS.md                     # กฎและคำสั่งด่วนสำหรับ AI Agent ประจำ Repo
└── requirements.txt              # Python dependencies
```

> **กฎ 400 บรรทัดต่อไฟล์:** โมดูลขนาดใหญ่ (`pipeline`, `cover`, `media`, `subtitles`, `audio_dsp`, `vision_script`) ถูกแยกเป็น package ย่อย โดย `__init__.py` ของแต่ละ package re-export ชื่อเดิมทั้งหมด — import path แบบเดิมยังใช้ได้เหมือนเดิม เช่น `from sj88_autocute.pipeline import run_autocute` หรือ `from sj88_autocute.cover import append_opening_cover_ass` (ดูรายละเอียดที่ [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md))

---

## ✅ การทดสอบระบบ (Unit Tests & QA)

```powershell
# รันชุดทดสอบ Unit Tests ทั้งหมด (23 tests ครอบคลุม v2–v6, FFmpeg/MCP จริง + 2 tests กฎโครงสร้างไฟล์ + 10 tests TTS-only Workflow + 3 tests End-Card/TTS take journal + 8 tests motion kit ใหม่/similarity metric + 7 tests Product FX + 15 tests 4K toolkit (zoom/exposure incl. night scenes/tracker/censor/cover scale) + 24 25 tests speech mode (dead-air plan, trimmed track, word alignment, cue hold, minimum, no overlap) + 6 tests noise removal + 1 test look factor on the clip = 100, นอกจากนี้มี tests ของ WebApp ใน `tests/test_webapp.py`)
py -3.11 -m pytest tests -v

# ตรวจเครื่อง (0 API) + ลิสต์สล็อตคีย์ใน .env (เพิ่ม --ping เพื่อทดสอบ TTS จริงทุกสล็อต: 1 ครั้ง/คีย์)
py -3.11 scripts/autocute.py doctor
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py --ping
```
