# 🎬 Workflow มาตรฐาน: Gemini = เจนเสียงเท่านั้น (TTS-only Workflow)

> **กติกาข้อเดียวที่ห้ามลืม — Google Gemini API key ใช้เฉพาะเจนเสียงด้วย `gemini-3.8-flash-tts` เท่านั้น**
>
> ห้ามเรียก Gemini Vision หรือโมเดลข้อความของ Gemini ไม่ว่ากรณีใด (อ่านฉลาก เขียนบทพากย์ ปก ป้าย แปลซับ rewrite compliance ฯลฯ)
> งานเหล่านั้น **AI Agent ทำเอง**: ดูเฟรมด้วยตัวเอง → เขียนไฟล์ content → render ผ่าน driver ที่บล็อก Gemini text ทุกจุด

เอกสารนี้คือขั้นตอนมาตรฐานสำหรับคำสั่งแบบ *"มีคลิปใหม่ N คลิป ทำให้หน่อย"* ตั้งแต่รับไฟล์ใน `input/` จนได้ Reels ใน `output/Real/`
ใช้ผลิตจริงครั้งแรก **2026-11-27** (4 คลิปซองเพียวฟู้ดส์ — บันทึกทั้งรอบอยู่ที่ §12)

> ขั้นตอนเดียวกันนี้เขียนไว้ใน [README.md](../README.md) แล้ว (หัวข้อ **🧭 Workflow มาตรฐาน**) และกระจายอยู่ในเอกสารที่เกี่ยวข้อง:
> `.agents/skills/sj88-auto-cute/SKILL.md` (กฎการเขียน content สำหรับ Agent) · [CLI_REFERENCE.md](CLI_REFERENCE.md) (schema ของ content/draft + ธงของ script §3.6–§4) ·
> [ARCHITECTURE.md](ARCHITECTURE.md) (กลไก in-process ของ driver §3.6–§3.7) · [MCP_AND_AGENT_GUIDE.md](MCP_AND_AGENT_GUIDE.md) (ผังการตัดสินใจ §3.1) ·
> [TROUBLESHOOTING.md](TROUBLESHOOTING.md) (อาการและวิธีแก้ §2.2, §2.11) — ไฟล์นี้เพิ่มภาคผนวกเชิงเทคนิค (§15) และบันทึกเหตุการณ์ของรอบจริงแบบละเอียด (§12)

---

## สารบัญ

| § | หัวข้อ | ใช้ API ไหม |
| :--- | :--- | :--- |
| 0 | **Master Checklist & Decision Tree (เช็กลิสต์คุมงานตั้งแต่ต้นจนจบ)** | — |
| 1 | ทำไมต้องเป็นแบบนี้ + ตัวเลขที่ต้องรู้ (โควต้า) | — |
| 2 | ภาพรวม: งานแต่ละชิ้นใครทำ (ก่อน vs หลัง) | — |
| 3 | เครื่องมือ (script ทั้งหมดใน skill) | — |
| 4 | ขั้นที่ 0 — เตรียมคีย์, ตรวจพื้นที่ดิสก์ (`D:\autocute_tmp`), และกฎ PowerShell 5.1 | เฉพาะ `--ping` (1 ครั้ง/คีย์) |
| 5 | ขั้นที่ 1 — รับคลิป, สกัด 24 เฟรม, แยกคลิปพูด/ไม่พูด (VAD+ASR), และจับพิกัด QR | ไม่ |
| 6 | ขั้นที่ 2 — ออกแบบชุดอนิเมชัน, เสียง, ปก 3 บรรทัด, และโปรไฟล์แสงซองสีเข้ม | ไม่ |
| 7 | ขั้นที่ 3 — เขียนไฟล์ `content.json` (บทพากย์ + ปก + ป้าย + FX + Censor + Social Pack) | ไม่ |
| 8 | ขั้นที่ 4 — ตรวจออฟไลน์ (`tts_only_check.py`) + **Pre-Render QR Audit (`tts_only_qr_audit.py`)** | ไม่ |
| 9 | ขั้นที่ 5 — Dry run (ซ้อม render 0 API) | ไม่ |
| 10 | ขั้นที่ 6 — Render จริง (`tts_only_render.py`) | **ใช่ — 1 TTS ต่อคลิป** |
| 11 | ขั้นที่ 7 — ตรวจผล (`tts_only_verify.py --asr` + `tts_only_qr_audit.py` + ตรวจภาพ QA ด้วยตา) | ไม่ |
| 12 | ขั้นที่ 8 — ส่งมอบ (SHA-256) + บันทึกจริงของทุกรอบ (`2026-11-27` ถึง `2026-12-02`) | — |
| 13 | แก้ไขโดยไม่ใช้ TTS (`--reuse-voice --force` / เปลี่ยนอนิเมชัน / แก้แสง / แก้ QR) | ไม่ |
| 14 | Troubleshooting ครบทุกอาการ (รวมเคส Dark-Pouch, Frame-0 Luma, Frosted-Tape QR) | — |
| 15 | ภาคผนวก: schema, กลไกของ driver, กฎ WordSub, คลิปพูดเอง + DeepFilterNet3 | — |

---

## 0. Master Checklist & Decision Tree (เช็กลิสต์คุมงานครบทุกขั้น)

ใช้ตารางนี้เป็นเช็กลิสต์หลักทุกครั้งที่เริ่มแบตช์ใหม่ — **ห้ามข้ามขั้น และห้ามยิง TTS ก่อนผ่านขั้น 4**:

```mermaid
flowchart TD
    S0["ขั้น 0: ตรวจคีย์ .env + เช็กพื้นที่ดิสก์ C:/D:<br/>ตั้ง TEMP/TMP = D:\autocute_tmp"] --> S1["ขั้น 1: สกัด 24 เฟรม/คลิป (--count 24 --cols 5)<br/>+ รัน Silero VAD & Whisper ASR (tts_only_speech.py)"]
    S1 --> D1{"มีเสียงคนพูดขายสินค้าจริง?"}
    D1 -- "ใช่ (พูดจริง)" --> M1["โหมด audio: speech (0 TTS)<br/>ล้าง transcript + DeepFilterNet3"]
    D1 -- "ไม่ (เงียบ / เสียงแทรกนอกบท / หลอน)" --> M2["โหมด Google TTS 3.8 (1 TTS/คลิป)<br/>คัดเสียงผู้หญิงไม่ซ้ำกันในแบตช์"]
    M1 --> D2{"พบ QR Code / Line ID / เบอร์โทร?"}
    M2 --> D2
    D2 -- "พบ" --> Q1["อ่านพิกัดจากกริด 0.02 (tts_only_seed.py)<br/>วาดกรอบตรวจด้วยตาทุก seed"]
    D2 -- "ไม่พบ" --> S3["ขั้น 2–3: ออกแบบปก/อนิเมชัน + เขียน content.json"]
    Q1 --> S3
    S3 --> S4A["ขั้น 4A: tts_only_check.py<br/>ต้องได้ hard problems=0 warnings=0"]
    S4A --> S4B["ขั้น 4B (ถ้ามี QR): tts_only_qr_audit.py ก่อนเรนเดอร์!<br/>ต้องได้ UNCOVERED: 0 (RESULT: PASS)"]
    S4B --> S6["ขั้น 6: tts_only_render.py<br/>(1 TTS/คลิป · บล็อก Gemini text 100%)"]
    S6 --> S7A["ขั้น 7A: tts_only_verify.py --asr<br/>ต้องได้ RESULT: PASS (sync, แสง, QA)"]
    S7A --> S7B["ขั้น 7B: tts_only_qr_audit.py + เปิดดูภาพด้วยตา<br/>(_qa_sheet / _moments / _censor / _sub_sync)"]
    S7B -- "ติดแสง/QR/ปก" --> FIX["แก้ 0 API ด้วย --force --reuse-voice<br/>แล้วกลับไปขั้น 7A"]
    S7B -- "ผ่านครบ 100%" --> S8["ขั้น 8: ตรวจ manifest.json ทุก export<br/>คัดลอก *_reels.mp4 + เช็ก SHA-256 + ลบ temp"]
```

**เช็กลิสต์ก่อนส่งมอบทุกแบตช์ (ต้องติ๊กครบทุกข้อ):**
- [ ] **0 Gemini Text/Vision**: `gemini_text_attempts == 0` ใน log และ `_tts_only_stats.json` (ห้ามพิมพ์ค่า API key ลงแชต/log)
- [ ] **24 เฟรม + VAD/ASR**: ดู `sheet_1/2/3.jpg` ครบทุกคลิป แยกชัดระหว่างเสียงพูดจริง vs เสียงแทรกนอกบท vs Whisper หลอนจากความเงียบ
- [ ] **QR / Line ID / เบอร์โทร**: ถ้าเห็นแม้เพียงบางช่วง (รวมถึงแบบมีเทปขุ่นปิดแต่ยังอ่านได้) ต้องมี `censor` ที่ตรวจด้วย `tts_only_seed.py` และผ่าน `tts_only_qr_audit.py` (`UNCOVERED: 0`, `RESULT: PASS`) + เปิดตรวจ `*_censor.jpg` ด้วยตา
- [ ] **4K & แสง**: คลิป 4K ใส่ `--zoom-max 1.9 --exposure auto` ทุกคลิป และ `tts_only_verify.py` ต้องไม่ติด `darker than its exposure target`
- [ ] **ปกพรีเซนเตอร์**: คลิปที่มีคนถือซองใช้ `--cover-position bottom --cover-scale 0.72–0.78` และตรวจช่อง `t=0.3s/1.2s` ใน `*_moments.jpg` ว่าไม่บังหน้าและไม่บังชื่อสินค้า (หลีกเลี่ยง `market` / `comic` ที่ตัดเหลือ 2 บรรทัด)
- [ ] **Verify & Manifest**: `tts_only_verify.py --asr` = `RESULT: PASS`, ทุก `manifest.json` มี `outputs[i].qa.passed == true` และ `errors == []`
- [ ] **ส่งมอบ & Hash**: คัดลอก `*_reels.mp4` ไปที่ `output/Real/<NNNNN>/` (หรือโฟลเดอร์ปลายทางที่ผู้ใช้ระบุ เช่น `C:\Users\...\Videos\For bot\<สินค้า>\`) พร้อมตรวจ **SHA-256 ตรงกัน 100%** + ลบ `D:\autocute_tmp` และแจ้งรายการคำเฉพาะให้ผู้ใช้ช่วยฟังยืนยันเสียงเอง

---

## 1. ทำไมต้องเป็นแบบนี้ + ตัวเลขที่ต้องรู้

**สาเหตุ:** คีย์ของผู้ใช้เป็น Google **Free Tier** วันที่ 2026-11-27 โมเดล `gemini-3.8-flash` (text/vision) ล้น (HTTP 503)
และบางคีย์โควต้าหมด (HTTP 429) ทำให้ render ค้างที่ขั้น Vision ผู้ใช้จึงสั่งว่า *"Gemini ให้ใช้แค่ตอนเจนเสียง ตอนดูรูป Agent ดูเอง"*
ผลลัพธ์คือ workflow นี้: เร็วกว่า ไม่พึ่งโมเดลที่ล้น และควบคุมบท/ป้าย/คำแปลได้ 100%

**โควต้าที่วัดจริง (Free Tier, 2026-11-27):**

| โมเดล | เพดานต่อวันต่อคีย์ | ใช้ใน workflow นี้ไหม |
| :--- | :--- | :--- |
| `gemini-3.8-flash-tts` (Interactions API — เจนเสียง) | **10 requests** (ข้อความ 429: `limit: 10 requests per day on Free Tier`) | ✅ ใช้ — **1 ครั้งต่อคลิปต่อ take** |
| `gemini-3.8-flash` (text / vision) | 20 requests | ❌ ห้ามใช้ |

**งบ API ต่อ batch:** N คลิป → **N TTS requests** (+1 ทุกครั้งที่ต้องเจนเสียงใหม่) และ `tts_only_keys.py --ping` อีก 1 ครั้ง/คีย์ (ทำครั้งเดียวก่อนเริ่ม batch)
ทุกอย่างอื่น (อ่านภาพ เขียนบท แปลซับ จับเวลาซับ ตรวจ transcript) ไม่ใช้ API เลย — แปลซับและจับเวลาทำในเครื่องด้วย `openai/whisper-large-v3-turbo`

**ตัวเลขที่ใช้ตั้งความยาวบท:** TTS 3.8 (เสียง Zephyr) อ่านบทสไตล์ "วลีสั้น" ของ workflow นี้ได้ **10.2–11.3 ตัวอักษร/วินาที**
(นับทุกตัวอักษรรวมสระและวรรณยุกต์ ไม่นับช่องว่าง) ช้ากว่าบทประโยคยาวแบบเดิม (12–13.4) เพราะหายใจระหว่างวลีมากกว่า → ใช้ค่า 11.3 เป็นฐาน

---

## 2. ภาพรวม: ก่อน vs หลัง

| งาน | วิธีเดิม (Gemini) | **วิธีนี้** | API |
| :--- | :--- | :--- | :--- |
| อ่านภาพ / ฉลากสินค้า | Gemini Vision ดู 8 เฟรม | **Agent ดูเอง** ผ่าน contact sheet 12 เฟรม + ภาพฉลากคมชัด (§5) | 0 |
| เขียนบทพากย์ | Gemini เขียนจาก prompt | **Agent เขียนเอง** เป็นวลี 2–3 คำ พร้อมคำแปล EN (§7) | 0 |
| ปก / ป้ายจุดเด่น / กรอบสินค้า / แคปชัน | Gemini คืน JSON | **Agent เขียนเอง** ในไฟล์ content (§7) | 0 |
| แปลซับอังกฤษ | Gemini 3 ครั้ง/คลิป (main, reels, 1:1) | **แปลจาก glossary ในเครื่อง** — ตรงคำตรงวลีทุก output | 0 |
| Compliance rewrite | Gemini (เมื่อเจอคำผิดกฎ) | **เขียนให้ผ่านตั้งแต่ต้น** + driver บล็อกการเรียก Gemini | 0 |
| ย่อบทเมื่อเสียงยาวเกิน | Gemini | ไม่ต้อง — บทถูกวัดความยาวล่วงหน้า (driver ไม่ย่อบท) | 0 |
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

---

## 3. เครื่องมือ

ทุก script อยู่ใน `.agents/skills/sj88-auto-cute/scripts/` (รันจาก root ของ repo ด้วย `py -3.11`)
**ไม่มีการแก้ไฟล์ใน `src/`** — driver แทนที่จุดทำงานบางส่วนของ pipeline แบบ in-process ขณะ render เท่านั้น

| Script | ทำอะไร | API |
| :--- | :--- | :--- |
| `tts_only_keys.py [--ping]` | ลิสต์คีย์ใน `.env` เป็นสล็อต (ไม่พิมพ์คีย์) / `--ping` ทดสอบ TTS ทีละสล็อต | `--ping` = 1 ครั้ง/คีย์ |
| `tts_only_frames.py` | สกัด contact sheet 12 เฟรม, เฟรมเปิด 4 เฟรม, ภาพเต็ม, crop ฉลากคมชัด — ให้ Agent ดูด้วย Read tool · `--grid --width 1080` = เฟรมเต็มพร้อมกริดอ่านพิกัด | 0 |
| `tts_only_check.py` | ตรวจไฟล์ content ก่อนใช้โควต้า: การตัดซับ, ความยาวบท, compliance, ข้อความ TTS | 0 |
| `tts_only_render.py` | render ผ่าน CLI จริง (`render --from-draft`) + บล็อก Gemini text ทุกจุด + แปลซับในเครื่อง + whisper-large | 1 TTS/คลิป |
| `tts_only_verify.py` | ตรวจผลหลัง render: QA, ซับครบ/ตรง, ปก/ป้าย, จังหวะเสียง, contact sheet ตรวจซิงค์, transcript, sync | 0 |
| `tts_only_seed.py` | วาดกรอบ seed (`censor` / `fx`) กลับลงเฟรมซูมพร้อมกริดละเอียด 0.02 (เขียว = กรอบ, ฟ้าอ่อน = ขอบเขตสติ๊กเกอร์) — ตรวจก่อนใช้พิกัดที่อ่านจากภาพย่อ | 0 |
| `tts_only_qr_audit.py` | ตรวจอิสระว่าสติ๊กเกอร์เซนเซอร์ครอบเป้าหมายทุกเฟรม (หา seed patch ทั้งเฟรมทุกเฟรม ไม่เชื่อการตัดสินของ tracker) → `RESULT: PASS` | 0 |
| `tts_only_speech.py` | คลิปที่พูดเอง: แผนตัดเดดแอร์ (ตารางเวลาต้นฉบับ ↔ เวลาผลลัพธ์ + จุดตัดทุกจุด) และถอดเสียงเป็นคำพร้อมเวลาบนไทม์ไลน์ผลลัพธ์ (`--asr --json`) ไว้เขียน transcript | 0 (`--asr` = GPU ในเครื่อง) |

ไฟล์ประกอบ:
- `references/tts_only_example.content.json` — ไฟล์ content จริงของรอบ 2026-11-27 (ใช้เป็นแม่แบบ)
- `tests/test_tts_only_workflow.py` — unit test ของ script เหล่านี้ (รันด้วย `py -3.11 -m pytest tests`)

---

## 4. ขั้นที่ 0 — เตรียมคีย์และตรวจคีย์

**ถ้าผู้ใช้วางคีย์ใหม่ในแชต** (หรือสั่งให้เพิ่มคีย์): เขียนลง `.env` เท่านั้น (ไฟล์ถูก gitignore แล้ว)

1. สำรอง `.env` เดิมเป็น `.env.<ชื่อรอบ>.local` (pattern `.env.*.local` ถูก gitignore เช่นกัน)
2. เขียนคีย์ใหม่**ไว้หน้าสุด**ของบรรทัด `GOOGLE_TTS_API_KEYS=k1,k2,...` แล้วต่อคีย์เดิมต่อท้ายเป็น backup (คีย์ซ้ำตัดทิ้ง)
3. **ห้ามพิมพ์ค่าคีย์ทุกกรณี** — รายงานเป็น "สล็อตที่ N / HTTP อะไร / ใช้ได้ไหม" เท่านั้น
4. ตรวจว่า git ไม่เห็นไฟล์: `git check-ignore -v .env .env.<ชื่อรอบ>.local` และ `git status --short` ต้องไม่มี `.env`

```powershell
# ลิสต์จำนวนสล็อต (0 API)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py

# ทดสอบทุกสล็อตด้วย TTS สั้น ๆ (ใช้โควต้า 1 ครั้ง/คีย์ → ทำครั้งเดียวก่อนเริ่ม batch)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py --ping
```

เกณฑ์: ต้องมีสล็อตที่ใช้ได้มากกว่าหรือเท่ากับจำนวนคลิปที่จะ render (สล็อตที่ตอบ 429 จะถูก `ApiKeyRing` ข้ามอัตโนมัติตอน render)

> คีย์ที่วางในแชต = ข้อมูลลับ ห้ามใส่ในโค้ด, commit, รายงาน, ไฟล์ content, และไฟล์ใน `output/`

### 4.2 เช็กพื้นที่ดิสก์, ย้ายไฟล์ชั่วคราวไป `D:\autocute_tmp` และกฎ PowerShell 5.1

การเรนเดอร์คลิป 4K หลายคลิปต่อเนื่องสร้างไฟล์ชั่วคราวของ FFmpeg/Whisper/Pillow จำนวนมาก — ทำตามนี้ทุกครั้งก่อนเริ่มแบตช์:

```powershell
# 1) เช็กพื้นที่ว่างของไดรฟ์ C: และ D:
Get-PSDrive C, D | Select-Object Name, @{n='FreeGB';e={[math]::Round($_.Free/1GB,2)}}

# 2) ตั้ง TEMP/TMP ไปที่ D:\autocute_tmp เสมอก่อนรัน render (ไม่กินพื้นที่ C:)
New-Item -ItemType Directory -Force -Path D:\autocute_tmp | Out-Null
$env:TEMP = 'D:\autocute_tmp'; $env:TMP = 'D:\autocute_tmp'

# 3) กฎ PowerShell 5.1: ห้ามเชื่อมคำสั่งด้วย && ให้ใช้ ; if ($LASTEXITCODE -eq 0) { ... } เสมอ
```

หลังส่งมอบเสร็จให้ลบโฟลเดอร์ชั่วคราวทิ้งด้วย `Remove-Item -Recurse -Force D:\autocute_tmp -ErrorAction SilentlyContinue`

---

## 5. ขั้นที่ 1 — รับคลิป และ สำรวจด้วยตา

**ห้าม** ใช้คำสั่ง `draft` หรือ `render` ของ CLI ตรง ๆ (ทั้งสองเรียก Gemini Vision) และห้ามชี้ `--input input` เป็นโฟลเดอร์เมื่อมีหลายไฟล์
(จะกลายเป็นโหมด autocute รวมคลิป) — ทำ**ทีละไฟล์**

**5.1 โปรไฟล์ไฟล์** — สิ่งที่ต้องรู้: ความยาว (วินาที) และขนาดเฟรมจอ (ไฟล์มือถือมักเป็น 1920x1080 + rotation −90 = แสดงผลแนวตั้ง 1080x1920)

```powershell
ffprobe -v error -show_entries format=duration:stream=codec_type,width,height:stream_side_data=rotation -of default=nw=1 input/<STEM>.mp4
```

**5.2 สกัดเฟรมแบบละเอียด (24 เฟรม/คลิป) + สำรวจเสียงพูดพร้อมกัน (0 API)**

แนะนำใช้ **`--count 24 --cols 5`** แทนค่าเริ่มต้น 12 เฟรม เพื่อไม่พลาดจังหวะมือขยับไวหรือ QR Code / Line ID ที่โผล่แค่เสี้ยววินาที และรัน `tts_only_speech.py --asr` คู่กันเพื่อแยกคลิปพูดจริงออกจากคลิปเงียบ/เสียงแทรกทันที:

```powershell
# 24 เฟรมเท่า ๆ กัน (sheet_1.jpg, sheet_2.jpg, sheet_3.jpg) + 4 เฟรมเปิด → output/_frames/<STEM>/
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4 --count 24 --cols 5

# ตรวจจับเสียงพูด (Silero VAD) + ถอดเสียง (Whisper large บน GPU ในเครื่อง, 0 API)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_speech.py --input input/<STEM>.mp4 --asr --json output/_frames/speech/<STEM>.json

# ภาพเต็มจอ ณ เวลาหนึ่ง (ย่อเหลือกว้าง 720px; `--width 1080` สำหรับคลิป 4K)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4 --at 2.79 --name full_2s

# ภาพเต็มจอพร้อมกริดพิกัด 0–1 (เส้นทุก 0.05 มีป้ายทุก 0.1) — ใช้อ่านพิกัดกล่องสินค้า/seed ของ QR
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4 --at 9.5 --width 1080 --grid --name grid_9s

# crop ฉลากคมชัด (พิกัด full-res ของเฟรมจอ เช่น 1080x1920 สำหรับคลิปแนวตั้ง)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_frames.py --input input/<STEM>.mp4 --at 2.79 --crop 420 540 1080 800 --name title
```

**เกณฑ์แยกคลิปพูดจริง vs คลิปพากย์ TTS (จากผล `tts_only_speech.py --asr`):**
- **พูดจริง (`"audio": "speech"`, 0 TTS)**: พรีเซนเตอร์พูดรีวิวสินค้าต่อเนื่องเป็นเรื่องราว → เก็บเสียงเดิม ตัดเดดแอร์ ลดนอยส์ด้วย DeepFilterNet3
- **เสียงคุยแทรกนอกบท → ใช้ TTS**: เช่น Silero VAD เจอเสียงพูด 1–4 วินาที แต่ Whisper ถอดออกมาเป็นคำคุยข้างกล้อง (`"ถึงว่า ไฟไม่ติด ดึง..."`, `"มันกลับมาก"`) ไม่ใช่บทขายสินค้า → พากย์ทับด้วย Google TTS 3.8
- **เงียบ / Whisper หลอน → ใช้ TTS**: VAD = `0.0s` แต่ Whisper สร้างคำซ้ำ ๆ เช่น `"ที่สุดที่สุด..."` หรือ `"ที่สุดท้าย..."` จากเสียงลม/บรรยากาศ → พากย์ทับด้วย Google TTS 3.8

**5.3 Agent เปิดดูด้วย Read tool (image)**: เปิดดู **`sheet_1.jpg`, `sheet_2.jpg`, `sheet_3.jpg` ครบทุกแผ่นทุกคลิป** → เข้าใจลำดับภาพ ฉาก มุมกล้อง ช่วงที่ฉลากชัด และตรวจหา QR Code / Line ID / เบอร์โทร / โลโก้คู่แข่งทุกมุมซอง
แล้ว crop ซ้ำจน**อ่านข้อความบนฉลากได้ครบ**: ชื่อสินค้า แบรนด์ สูตร จุดเด่นที่พิมพ์ไว้ วิธีใช้ คำเตือน — เฟรมที่เบลอให้หาเวลาอื่นที่คมกว่า
(ใน contact sheet แต่ละภาพมีป้าย `t=…s` กำกับ ให้ใช้เวลานั้นสั่ง crop)

**5.3b คลิปที่มี QR Code / Line ID (`@Purefoods`) / เบอร์โทร / โลโก้ที่ต้องเซนเซอร์**:
- ตรวจทั้ง **ป้ายแดง-ขาว `"Scan QR Code เพื่อดูไอเดียเมนู"`** (มักอยู่มุมขวาล่างของซอง) และ **ข้อความ `"ติดต่อเรา Line : @Purefoods"` + QR ขาว-ดำ** (มักอยู่มุมซ้ายล่างของซอง — **แม้มีเทปขุ่นปิดทับบนซองจริง แต่ถ้ายังพอมองเห็นชื่อ `@Purefoods` หรือลาย QR ลาง ๆ ก็ต้องปิดด้วยสติ๊กเกอร์**)
- หาเฟรมที่ป้ายนั้น**ชัดและไม่ถูกนิ้ว/ตะเกียบ/ชิ้นเนื้อบัง** → สั่ง `tts_only_seed.py --centre X Y --half H` เพื่อเปิดเฟรมซูมกริดละเอียด `0.02` → อ่านกรอบ `[x1, y1, x2, y2]` 0–1 → **วาดกรอบกลับลงเฟรมซูมด้วย `--box` แล้วเปิดดูด้วยตาทุก seed ก่อนใช้**
- **เทคนิคเลือกกรอบ seed ให้ tracker ไม่หลง (บทเรียนจริงรอบ 2026-12-02):**
  - หลีกเลี่ยงขอบชามสีขาวสว่าง, ตะเกียบเฉียง, หรือหูหม้อสีเข้มภายในกรอบสีเขียว (เพราะ template matching จะไปจับขอบชาม/ขอบซองแทน)
  - ถ้ามีเทปขุ่นปิด QR จนคอนทราสต์ต่ำ ให้ขยายกรอบสีเขียวครอบ**ทั้งแผ่นเทป + ข้อความ `Line : @Purefoods` + ลาย QR** ในเฟรม close-up ที่ใหญ่และชัด (1 seed ที่รายละเอียดสูงจะไม่เกิด false positive บนโต๊ะกระจกหรือน้ำจิ้ม)
  - ถ้าป้ายหายออกนอกเฟรมหรือถูกนิ้วบังเป็นช่วง ๆ ให้แบ่งหลาย seed ด้วย `since` / `until` ที่ไม่ซ้อนทับกัน (ป้องกันสติ๊กเกอร์ขึ้นซ้อน 2 อันพร้อมกัน)

```powershell
# ขั้น A: เปิดเฟรมซูมกริด 0.02 รอบจุดที่เห็น QR (ไม่ต้องระบุ --box)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_seed.py --input input/<STEM>.mp4 --at 9.5 `
  --centre 0.78 0.52 --half 0.22 --out output/_frames/seed/<STEM>_grid.jpg

# ขั้น B: วาดกรอบ seed กลับลงเฟรมซูม (เขียว = กรอบ, ฟ้าอ่อน = ขอบเขตสติ๊กเกอร์, แดง = จุดกึ่งกลาง) — ต้องครอบป้ายทั้งป้าย
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_seed.py --input input/<STEM>.mp4 --at 9.5 `
  --box 0.783 0.461 0.895 0.535 --out output/_frames/seed/<STEM>_check.jpg
```
 · ตัวตรวจ QR อัตโนมัติ (OpenCV, zxing) **ใช้ไม่ได้**กับ QR ละเอียด/เบลอ/เอียง/ติดเทปขุ่น จึงต้องให้ seed ด้วยตาและตรวจซ้ำด้วย `tts_only_qr_audit.py` เสมอ (§8.2)

**5.3c คลิปที่พูดเอง (พรีเซนเตอร์พูด — ให้เก็บเสียงเดิม + ซับ + ตัดเดดแอร์)**: ใส่ `"audio": "speech"` ในคลิป → ไม่ใช้ TTS เลย เครื่องทำเอง (กลไก §15.5):
- **ตัดเดดแอร์**: Silero VAD หาช่วงที่พูดจริง (เสียงรถ/เสียงชักสายดังแต่ไม่ใช่คำพูดไม่นับ) → ช่วงเงียบเกิน 0.6 วิ ถูกย่อเหลือ 0.35 วิ · หัว/ท้ายคลิปที่ไม่พูดถูกตัด (เก็บ 0.2 / 0.45 วิ)
  · ช่วงพูดสั้นกว่า 1.4 วิ ที่อยู่ระหว่างสองจุดตัดจะได้เวลาเงียบคืนบางส่วน (ไม่กระพริบเป็นช็อตเล็ก ๆ) · ภาพตัดตามช่วงที่เก็บ (จุดตัดมีทรานซิชัน)
  และช่วงยาวถูกซอยเป็นช็อต `--seg-min`..`--seg-max` (ค่าเริ่มต้นของคลิปพูด 2.4–4.2 วิ) ที่จุดเงียบสุดใกล้กึ่งกลางช่วง → ปากกับเสียงตรงกันทุกจุด
- **เสียง**: ตัดด้วยช่วงเดียวกัน + ลดนอยส์ → มาสเตอร์ + BGM (ดั๊กอัตโนมัติตอนมีคำพูด) + SFX ตามปกติ
- **ซับ**: `phrases` = transcript ที่ล้างแล้ว (ตัดเสียงพูด "อ่า/เนี่ย", คืนคำที่ถูก เช่น ลอด→หลอด, ติดครั้ง→ติดค้าง) ตามกฎ 2–3 คำต่อวลีเหมือนเดิม
  เวลาของซับมาจาก Whisper large ที่ถอดเสียง**ต้นฉบับ** 4 รอบ (ตัดหน้าต่างต่างกัน) + **แทร็กที่ตัดแล้ว** อีก 4 รอบ แล้วจับคู่คำต่อคำด้วย DP (§15.5) —
  คำที่ฟังไม่ได้ถูกกางเวลาระหว่างคำข้าง ๆ ไม่กองรวมจุดเดียว และคำซ้ำในบทถูกจับคู่ตามลำดับ
- **ปก/ป้าย/fx/SFX**: เหมือนคลิปพากย์ แต่ทุกอย่างที่เป็นเวลา (`callouts`, `fx` ที่ใช้ `start`, `sfx.extra`) อ้าง**ไทม์ไลน์ผลลัพธ์** (หลังตัด) —
  `fx.seed_at` / `censor.at` ยังเป็นเวลาต้นฉบับเหมือนเดิม

```powershell
# 1) แผนตัด + ถอดเสียงเป็นคำพร้อมเวลาบนไทม์ไลน์ผลลัพธ์ (Whisper large ในเครื่อง ~30 วิ/คลิป, 0 API)
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_speech.py --input input/<STEM>.mp4 --asr --json output/_frames/<STEM>_asr.json
# 2) เขียน phrases จาก transcript (ล้างเสียงพูด) + callouts ตามเวลาที่พิมพ์ออกมา -> content.json ของคลิป ("audio": "speech")
# 3) check -> render -> verify ตามปกติ (render ไม่ใช้ TTS)
```

Agent ฟังไม่ได้เหมือนเดิม: transcript ของ Whisper บนเสียงพูดจริงมีคำพ้องเสียงเยอะ (ลอด/หลอด, ปัก/ปลัก/ปาก, ตะกร้า/ตักก้า) — คำไหนที่ไม่แน่ใจให้จดไว้แจ้งผู้ใช้ฟังยืนยันตอนส่งงาน


**5.4 จด "ข้อเท็จจริงที่ยืนยันได้" ของแต่ละคลิป** (ใช้เขียนบทใน §7) — แยกให้ชัดว่าอะไร**อ่านได้จากฉลาก**กับอะไร**เป็นการบรรยาย/สมมติ**
เช่น "หอมเตะจมูก", "รสเข้มกำลังดี" = คำบรรยายของผู้เขียนบท ไม่ได้อยู่บนฉลาก → ต้องแจ้งผู้ใช้ให้ช่วยช็อตตอนส่งงาน

**ตัวอย่างของรอบ 2026-11-27:**

| คลิป (STEM) | ยาว | อ่านได้จากฉลาก | ฉากในคลิป |
| :--- | :--- | :--- | :--- |
| `VID_20261127_084203` | 24.66 s | น้ำจิ้มหมึกสุดซอสต์, PURE FOODS (ซอสเพียวฟู้ดส์), แถบแดง "สูตรนุ่ม", กล่องขาว "ซีฟู้ด… ใช้สำหรับยำและสุกี้", ท้ายซอง "Flavoured Dipping Sauce for Shabu and BBQ", ไอคอน "please shake before use", หัวสเกลบีบ | มือถือซองขาว-ทอง ถ่ายในห้อง แล้วเดินออกสวน/ทางเดินไม้ |
| `VID_20261127_084329` | 22.30 s | น้ำซอสหมักเนื้อ รสหมักเนื้อ, 中式, แถบแดง "สูตรข้น", ป้ายแดง "สำหรับอบ ยำ ย่าง แซ่บ", ภาพเนื้อหมักงา/มะนาว/พริก | ซองแดง-ทอง กลางสวน ลานกรวด |
| `VID_20261127_084428` | 25.83 s | ซุปภาเจี้ยบบีน since 1993, "สูตรนุ่ม", ท้ายซอง "สูตรดั้งเดิม … CONCENTRATED SHABU SOUP ORIGINAL FORMULA", ภาพหม้อชาบู/เนื้อ/ผัก | ซองดำ-ทอง ถ่ายกลางต้นไม้ มีไม้ซุงและอิฐบนพื้น |
| `VID_20261127_084519` | 21.92 s | ซอสสลัดวาซะบิ แซ่บซ่า, "สไตล์เกาหลี" + ดาวแดง 한국 스타일, ภาพยำซีฟู้ด/สลัด | ซองดำ ถ่ายในร่ม พื้นไม้ มีต้นไม้และอุปกรณ์ |

---

## 6. ขั้นที่ 2 — ออกแบบชุดอนิเมชันต่อคลิป

เลือกตามสี/อารมณ์ของซองสินค้า และ**ให้ต่างกันระหว่างคลิป**ใน batch เดียวกัน (แคตตาล็อกเต็ม: `references/catalog.md`)

| ธง | ตัวเลือกที่ใช้บ่อย | หมายเหตุ |
| :--- | :--- | :--- |
| `--cover-style` | `gold_editorial`, `quality_red_ticket`, `quality_noir_marquee`, `quality_lime_meter`, … (รวม 55 แบบ) | ปกเปิด 3 วินาทีแรก |
| `--text-anim` | `zoom_pop`, `whip_pan`, `drop_in`, `slide_rl` / `slide_lr`, `slide_up`, `slide_alt`, `pop`, **`blur_zoom` (เบลอโฟกัส)**, **`bounce_drop` (ตกลงมาเด้งดึ๋ง)**, **`flip_in` (พลิก 3D)** | การวิ่งเข้า-ออกของปกและป้าย |
| `--sub-anim` | `slide_up`, `pop` | การวิ่งของซับ |
| `--sub-style` | `hormozi_pill`, `word_bounce` (รวม 8 แบบ) | สไตล์ซับ |
| `--transition` | `whip` (สมูท), `zoom` (ซูมทะลุ — มี 1–2 เฟรมสีเรียบต่อจุดตัดตามดีไซน์ของ xfade `zoomin`), `fade`, `cut` | ทรานซิชันระหว่างช็อต |
| `--look` | `appetizing_warm`, `viral_vivid`, `clean_beauty`, `film_moody`, `tech_punch`, **`teal_orange` (ซีนีม่าเทล-ออเรนจ์ vignette เบา ไม่ทำภาพมืดลง)**, `standard` | โทนสี |
| `--zoom-max` | `1.26` (ค่าเริ่มต้น), ซอส 4K → 1080p ใช้ `1.9` เช่น `--zoom-max 1.9 --exposure auto` | ซูมเข้าสูงสุดของ Ken Burns/Punch-Zoom: ถ้าต้นฉบับมีพิกเซลมากกว่า output ช็อตจะถูก crop จากเฟรมทำงานความละเอียดสูง (scale ตามสัดส่วน) แล้วค่อย zoompan ลงมา จึงซูมเข้า-ออกได้เต็มที่โดยไม่ต้องเอาภาพ 1080p ไปขยาย (คมทุกช็อต; `1.26` = พฤติกรรมเดิมทุกอย่าง) |
| `--exposure` | `off` (ค่าเริ่มต้น), **`auto`** | ปรับแสงด้วยการวัดจริง (ไม่เดา): คลิปมืด → ยกค่าเฉลี่ย luma ขึ้น 132, คลิปที่สว่างพอดี → คงระดับเดิมผ่านโทนสี (โทนที่มี `vignette` จะคืนภาพมืดกว่าเดิมไม่ได้), ภาพซีด/สว่างล้น → กดลง, ขาวล้นเยอะ → ม้วนไฮไลท์อย่างเดียว — ตัดสินใจเป็น `eq=gamma` ที่หมุนรอบสีขาว (ไฮไลท์ไม่แตก) ผลอยู่ใน `manifest.json` → `outputs[].branding.exposure` |
| `--cover-position` + `--cover-scale` | `bottom` + `1.0` (ซองอยู่ช่วงล่าง), `bottom` + `0.78` (close-up กลุ่ม B: 6893, 6894), `bottom` + `0.72` (ซอง Cheesy Dip กลางจอ: 6895–6900) | ปกเปิดสำหรับคลิปที่มีคนพูด: `auto` เลือกกลางจอแล้วทับชื่อสินค้าบนซอง (เห็นจากจริงรอบ 2026-11-28) → วางเหนือซับ และย่อขนาดเมื่อชื่อสินค้าอยู่กลางจอ |
| preset `spicy_review.json` | motion dynamic + punch-zoom, reaction icons, progress bar, ปุ่ม "กดตะกร้าเหลือง!", SFX, เสียง Zephyr | ใช้เป็นฐานของทุกคลิป |

ชุดที่ใช้จริงรอบ 2026-11-27:
- 084203 = `gold_editorial` + `zoom_pop` + `word_bounce` + transition `zoom` + look `appetizing_warm`
- 084329 = `quality_red_ticket` + `whip_pan` + `hormozi_pill` + transition `whip` + look `viral_vivid`
- 084428 = `quality_noir_marquee` + `drop_in` + `hormozi_pill` + transition `zoom` + look `appetizing_warm`
- 084519 = `quality_lime_meter` + `slide_rl` + `word_bounce` + transition `whip` + look `viral_vivid`

> hook ของ preset นี้ตั้งเป็น `challenge` ("สายแซ่บ…") ซึ่งเหมาะกับของเผ็ด — แต่ใน workflow นี้ hook มาจากวลีแรก ๆ ที่ Agent เขียนเอง จึงไม่มีผล

### 6.2 กฎออกแบบสำคัญที่ผ่านงานผลิตจริง (2026-12-01 / 2026-12-02)

1. **สลับเสียงผู้หญิงไม่ซ้ำกันในแบตช์**: ช่องนี้เน้นเสียงผู้หญิงสดใส-ชัดถ้อยชัดคำ เลือกหมุนเวียนจาก `Zephyr`, `Kore`, `Despina`, `Aoede`, `Leda`, `Sulafat`, `Callirrhoe`, `Laomedeia`, `Autonoe`, `Erinome`, `Achernar`, `Gacrux`, `Pulcherrima`, `Vindemiatrix` (พร้อมสลับสไตล์ปก, `--text-anim`, `--sub-style` ให้ต่างกันทุกคลิป)
2. **ห้ามใช้ปก 2 บรรทัดรุ่นเก่ากับหัวข้อ 3 บรรทัด**: หลีกเลี่ยง `--cover-style market` และ `comic` เพราะเรนเดอร์ตัวอักษรเล็กใน 2 แถบและตัดบรรทัดที่ 3 ทิ้ง — ใช้ชุดปก 3 บรรทัดตัวหนาที่ผ่านการยืนยันแล้ว เช่น `quality_red_ticket`, `quality_noir_marquee`, `quality_caramel_wrap`, `quality_plum_stage`, `quality_cloud_postcard`, `gold_editorial`, `amber_cream`, `quality_sunrise_sweep`, `quality_coral_pop`
3. **โปรไฟล์แสงสำหรับซองสีเข้มกลางแจ้ง (Dark-Pouch Outdoor Profile)**: คลิปซองสีดำ/น้ำตาลเข้มถ่ายกลางแจ้งย้อนท้องฟ้าสว่าง ให้ใช้ `--look teal_orange --motion kenburns --zoom-max 1.9 --exposure auto` (ไม่ใส่ `--punch-zoom`) + `product_boxes` กว้าง `[0.04, 0.04, 0.86, 0.70]` เพื่อไม่ให้ `clean_beauty` โดน `exposure auto` สั่ง `tone_down eq=gamma=0.82–0.83` จนภาพมืดกว่าเป้า
4. **วิธีแก้ 0 API เมื่อเฟรมแรก `t=0.0s` มืดจน verify ติด `darker than its exposure target`**:
   - **ทางแก้ A (ปกสว่างขึ้นทันทีตั้งแต่เฟรม 0)**: ใช้ `--cover-style quality_cloud_postcard --cover-scale 0.72–0.78 --text-anim none` + `--force --reuse-voice` (0 API) — ช่วยดันความสว่างเฟรมเปิดและผ่านเป้าได้ทันทีโดยไม่ติด `cover_face_overlap` (ยืนยันแล้วบน `MVI_6947` `124→128` และ `VID_20261129_140750` `113→124`)
   - **ทางแก้ B (เปลี่ยนโหมดตัดเป็น `smart`)**: หากคีย์เฟรม `beat` ไปลงบนช็อตซูมซองสีเข้ม ใช้ `--cut-mode smart --seg-min 4.5 --seg-max 6.0 --transition cut` + `--force --reuse-voice` (0 API · **ห้ามใช้ `--cut-mode keep`** เพราะ `keep` จะไม่เขียนรายงาน `exposure` ทำให้ verify ล้ม)

---

## 7. ขั้นที่ 3 — เขียนไฟล์ content

ไฟล์เดียวต่อ batch: `output/<batch>/content.json` (คัดลอก `references/tts_only_example.content.json` มาแก้) — schema เต็มอยู่ที่ §15.1

### 7.1 บทพากย์ = รายการวลี `["ไทย", "English"]`

ภาษาไทยของทุกวลีถูกต่อด้วยช่องว่างเป็นบทพากย์ และ**แต่ละวลีจะกลายเป็น 1 ซับ** โดยมีคำแปล EN ของวลีนั้นกำกับ (ไม่ต้องเรียก Gemini แปล)
**กฎที่ทำให้ "1 วลี = 1 ซับ" เป็นจริง** (ยืนยันด้วย chunker จริงของโปรเจกต์):

1. แต่ละวลีมี **2–3 คำ** (ตามตัวตัดคำไทย) — วลี 2 คำต้องยาว **ตั้งแต่ 7 ตัวอักษรขึ้นไป**, วลี 3 คำยาว **ไม่เกิน 15 ตัวอักษร**
   (นับสระและวรรณยุกต์ด้วย และ `ๆ` ที่มีช่องว่างนำหน้าก็นับด้วย)
2. **ห้ามจบวลีด้วยตัวเชื่อน** เช่น `ก็ กับ จาก ที่ ใน ของ เพื่อ และ แต่ ว่า เป็น จะ ต้อง ไม่ ให้ คือ`
   (chunker จะดึงคำนั้นไปเปิดซับถัดไป ทำให้ซับเพี้ยน)
3. คำเสริมท้าย `เลย มาก จริง เต็ม นะ สุด` ถูกดูดเข้าซับเดิมได้ (ไม่นับเป็นคำใหม่) — ปิดท้ายด้วย "…เลย!" ได้สบาย
4. คำต่างประเทศเขียนเป็น**สะกดไทย** (เพียวฟู้ดส์ ชาบู บีบีคิว วาซะบิ) — ตัวอักษรอังกฤษ/ตัวเลขที่เหลือในบทให้ใส่คำอ่านที่ `pronunciation`
5. เพิ่มคำศัพท์สินค้าลง `extra_tokens` เพื่อไม่ให้ตัวตัดคำหัดคำ (เช่น `ซีฟู้ด` ถ้าไม่ใส่จะถูกตัดเป็น `ซี|ฟู้ด`, `เขยะ` เป็น `เข|ยะ`)
6. วลีที่ไม่ผ่านกฎให้**เขียนใหม่** อย่าปล่อยผ่าน — ซับที่ถูกหัดกลางคำอ่านไม่ออก และคำแปล EN จะถูกเย็บปะต่อกัน

**ความยาวบท:** จำนวนตัวอักษร (ไม่นับช่องว่าง) ต้องอยู่ใน **natural-fit window** ที่ `tts_only_check.py` คำนวณให้ (ที่ 11.3 ตัวอักษร/วินาที):

| ความยาวคลิป | จำนวนตัวอักษรของบท |
| :--- | :--- |
| ~22 วินาที | 239–259 |
| ~25 วินาที | 272–296 |
| ~26 วินาที | 283–308 |

ยาวเกิน → pipeline จะเร่งเสียงเป็นประมาณ 1.12 เท่า (ยังฟังได้แต่เร็วไป) · สั้นเกิน → pipeline เร่งภาพแทน (สูงสุด 1.12 เท่า)

**โครงบท (รีวิวสายขายของ 20–26 วินาที):** hook 3 วินาทีแรก (คุยกับคนดู ไม่เปิดด้วยชื่อแบรนด์แบบโฆษณา) → ชื่อสินค้า + แบรนด์ → จุดเด่นจากฉลาก →
วิธีใช้/เมนู → รสชาติ (เฉพาะที่ผู้ใช้ยืนยัน) → ปิด CTA ("กดตะกร้าเหลืองเลย!") · ใช้เฉพาะข้อเท็จจริงบนฉลาก/ในคลิป ห้ามเดาราคา/โปรโมชัน

**คำที่ต้องเลี่ยง (กฎ TikTok Shop + อย.):**
- ห้ามเด็ดขาด: `หายขาด รักษาโรค ขาวถาวร ผอมทันที เห็นผลทันที การันตีผล 100% ปลอดภัย 100% ดีที่สุดในโลก อันดับ 1 ของโลก` ·
  `แอดไลน์ ทักแชท อินบ็อกซ์ โอนเงิน ช้อปปี้ เฟซบุ๊ก lazada`
- เตือน: `100% รับประกันผล ดีที่สุด ถูกที่สุด` · `จำนวนจำกัดวันนี้วันเดียว หมดแล้วหมดเลยวันนี้`

**ตัวอย่างวลี (คลิป 084203 — 24 วลี = 24 ซับ):**

```json
["ชาบูที่บ้าน", "Shabu at home"], ["จิ้มอะไรดี?", "what to dip in?"], ["ซองนี้เลย", "this pouch here"],
["น้ำจิ้มหมึกสุดซอสต์", "Sood Sauce suki dip"], ["จากเพียวฟู้ดส์", "from Pure Foods"],
["ซองขาวแถบทอง", "white pouch, gold band"], ["เป็นสูตรนุ่ม", "it's the Soft Recipe"], …
["ติดครัวไว้เลย", "keep it in your kitchen"], ["กดตะกร้าเหลืองเลย!", "hit the yellow cart now!"]
```

### 7.2 ส่วนอื่นของแต่ละคลิป

| คีย์ | เนื้อหา | กติกา |
| :--- | :--- | :--- |
| `product`, `end_card_sub` | ชื่อสินค้า (ใช้ในรายงานและบรรทัดรองของ end card) | ตามฉลาก |
| `cover_lines` | 3 บรรทัดปกเปิด | บรรทัดละไม่เกิน 22 ตัวอักษร (1 = จุดเด่น/ชื่อ, 2 = แบรนด์/สูตร, 3 = วิธีใช้/จุดขาย) |
| `callouts` | ป้ายจุดเด่น 3–4 ป้าย `{start, end, text}` (วินาทีของวิดีโอผลลัพธ์) | เริ่มตั้งแต่ 3.3 ขึ้นไป (หลังปก 3 วินาที), เว้นช่องกันอย่างน้อย 0.3, จบก่อนคลิปอย่างน้อย 0.25, ไม่เกิน 24 ตัวอักษร, ตรงกับที่พูด/ที่เห็นช่วงนั้น |
| `product_boxes` | กรอบสินค้า `[x1, y1, x2, y2]` พิกัด 0–1 ของเฟรมจอ | 1–2 กรอบ: "ทั้งซอง" + "ภาพอาหารหลัก" วัดจาก `opening/f00–f03.jpg` ทั้ง 4 เฟรม (ยูเนียน) — ปกจะเลี่ยงกรอบเหล่านี้ และจุดกึ่งกลางใช้ crop 1:1 |
| `social_pack` | `tiktok_caption`, `reels_caption`, `youtube_title`, `hashtags`, `pinned_comment_cta` | ห้ามมีชื่อแพลตฟอร์มคู่แข่ง (เฟซบุ๊ก ช้อปปี้) |
| `args` | ธง CLI ประจำคลิป (cover / text-anim / sub-style / transition / look จาก §6) | ตามแคตตาล็อก |
| `tts_style` | (ไม่บังคับ) ข้อความสั่งสไตล์พากย์เป็นอังกฤษ → `--delivery-style` | ใช้เมื่อ take แรกพากย์เร่งเกินหรือเอื้อนชื่อสินค้า (§13) |
| `sfx` | (ไม่บังคับ) `{"remap": {"pop": "zip"}, "on_phrase": {"สูตรเผ็ด X2": "boom"}, "extra": [[0.16, "swish"]]}` | แผนเสียงเอฟเฟกต์ของ `tts_only_render.py`: สลับชนิด SFX ของ pipeline, ยิงเสียงเมื่อถึง cue ที่มีคำนั้น, เพิ่มเหตุการณ์ตามเวลา — ชนิดใหม่ `swish boing zip boom ding` |
| `censor` | (เมื่อคลิปมีสิ่งที่ต้องปิด) list ของ `{at, box, since?, until?, label}` เช่น `[{"at": 9.5, "box": [0.783, 0.461, 0.895, 0.535], "label": "qr"}]` | สติ๊กเกอร์ยิ้มเหลืองปิดสิ่งที่บอก: `at` = วินาทีของต้นฉบับที่ป้ายชัด, `box` = กรอบของป้ายทั้งป้าย (0–1 ของเฟรมต้นฉบับ อ่านจากเฟรมกริด §5.3b) → tracker ตามป้ายทั้งคลิป (ป้าย QR = ตามด้วย template + หากรอบแดง/พื้นขาวตามสี) แล้ววาดสติ๊กเกอร์ทุกช็อต · seed หลายอัน = ป้ายเดียวกันใน 2 ฉาก (ตามไปจนถึง seed ถัดไป) · `since`/`until` = จำกัดช่วงเวลาที่ seed รับผิดชอบเมื่อป้ายหาย/เบลอ/ถูกนิ้วบังนาน ๆ (ช่วงนั้นไม่มีสติ๊กเกอร์) |
| `fx` | (ไม่บังคับ) list ของ `{kind, at \| start, offset, dur, count, size, box, box_end, seed_at}` | เอฟเฟกต์บนภาพ: `sparkle` ประกายทอง / `shine` แสงเงาวาบ / `flame` เปลวไฟ — `at` = วลีในบทพากย์ (จับเวลาจาก cue ของเสียงจริง) หรือ `start` เป็นวินาที; `box` = `[x1, y1, x2, y2]` 0..1 ของเฟรมหลัก, `box_end` = กรอบปลายทางให้ตามวัตถุที่ขยับ; **`seed_at`** = วินาทีของต้นฉบับที่ `box` ตรงกับวัตถุ → tracker ตามวัตถุให้เอง (ไม่ต้องใส่ `box_end`) แล้วแปลงเป็น event ของเฉพาะช็อตที่เห็นวัตถุ |
| `audio` | (เมื่อคลิปพูดเอง) `"speech"` | เก็บเสียงเดิม + ตัดเดดแอร์ + ซับจาก transcript (§5.3c) ไม่ใช้ TTS: `phrases` คือสิ่งที่พูดจริง (ไม่มี window ความยาว และ `tts_style`/`pronunciation` ไม่มีผล) · เวลาของ callouts / `fx.start` / `sfx.extra` เป็นวินาทีของคลิปผลลัพธ์หลังตัด |
| `pronunciation` (ระดับ batch) | เช่น `{"1993": "หนึ่งเก้าเก้าสาม"}` | ตัวเลข/อังกฤษในบท |
| `extra_tokens` (ระดับ batch) | คำศัพท์สินค้าให้ตัวตัดคำ | §7.1 ข้อ 5 |

---

## 8. ขั้นที่ 4 — ตรวจออฟไลน์ก่อนใช้โควต้า

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_check.py --content output/<batch>/content.json --all
```

ได้รายงานต่อคลิป: ความยาวบทเทียบ window, การตัดคำของทุกวลี, **รายการซับที่จะเกิดจริง (ไทย + EN)**, compliance audit, ข้อความ TTS และตัวอังกฤษ/เลขที่เหลือ
**ผ่านเมื่อ** บรรทัดสุดท้ายเป็น `SUMMARY: N clip(s)  hard problems=0  warnings=W` พร้อม exit code 0 — ยังไม่ผ่านห้าม render

| ข้อความในรายงาน | วิธีแก้ |
| :--- | :--- |
| `MIXED` + `HARD: … cue(s) split a phrase` | เขียนวลีที่ถูก flag ใหม่ตามกฎ §7.1 (2–3 คำ ไม่จบด้วยตัวเชื่อน) |
| `tokens N: … <-- 4 tokens` หรือ `chars > 15` | ตัดวลีให้สั้นลง |
| `HARD: compliance …` | ตัดคำต้องห้ามออกจากบท/ปก/ป้าย |
| `warn: script N chars outside natural-fit window` | เพิ่ม/ลดวลีให้อยู่ในช่วง |
| `content file problems: …` | แก้โครงสร้าง JSON ตามข้อความ |

### 8.2 Pre-Render QR Audit Gate (บังคับสำหรับคลิปที่มี `censor` — 0 API)

`tts_only_qr_audit.py` ทำงานบน**ไฟล์ต้นฉบับ**โดยตรง จึงรันได้**ทันทีหลังเขียน `censor` ลง `content.json` โดยยังไม่ต้อง render** (ประหยัดเวลา + 0 API):

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_qr_audit.py `
  --content output/<batch>/content.json --out output/<batch>
```

**เกณฑ์ผ่าน:** ต้องจบด้วย `RESULT: PASS` และทุกคลิปที่มี `censor` ต้องได้ `UNCOVERED: 0`

- ถ้าขึ้น `UNCOVERED > 0` ให้ดู timestamp ที่หลุด → ตัดเฟรมต้นฉบับตรงเวลานั้นด้วย `tts_only_seed.py` → เพิ่ม seed หรือขยาย `since`/`until` แล้วรัน `tts_only_qr_audit.py` ซ้ำจนเป็น `0` ก่อน render จริง
- **กฎสำคัญสำหรับ QR ใต้เทปขุ่น (frosted tape):** ถ้าเห็น `UNCOVERED` บนชาม/ตะเกียบ/ซอส/ขอบหม้อ ให้ลดจำนวน seed ลงเหลือ 1 seed ใหญ่ที่ครอบทั้งแผ่นเทปขุ่น + `@Purefoods` + กรอบ QR (หลีกเลี่ยงขอบจานขาวและด้ามตะเกียบ) เพื่อไม่ให้ template คอนทราสต์ต่ำไปจับวัตถุอื่นในฉาก
- หลัง render จริงเสร็จแล้ว ให้รัน `tts_only_qr_audit.py` ซ้ำอีกครั้งพร้อมเปิดตรวจ `output/_frames/verify/<STEM>_censor.jpg` ด้วยตาเสมอ

---

## 9. ขั้นที่ 5 — Dry run

ซ้อมทั้ง pipeline ด้วยไฟล์เสียงที่มีอยู่แล้ว (เช่น take ของคลิปก่อน) — ได้ไฟล์จริงมาดูว่าปก/ป้าย/ทรานซิชัน/end card ถูกใจไหม **โดยไม่ใช้ API**

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json `
  --out output/_dry_<batch> --dry-voice output/<batch เดิม>/<STEM>/.cache/<STEM>/voice_raw.wav <STEM>
```

ดู `output/_dry_<batch>/<STEM>/<STEM>_qa_sheet.jpg` — **ซับใน dry run ไม่ตรงเสียง** (เสียงเป็นของยืม) จึงดูเฉพาะงานภาพ
เสร็จแล้วลบ `output/_dry_<batch>` อย่าทิ้งไว้ให้ปนกับงานจริง

---

## 10. ขั้นที่ 6 — Render จริง

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json --out output/<batch> <STEM1> <STEM2> …
```

**ลำดับที่แนะนำ: render คลิปแรกคนเดียวก่อน** → ตรวจตาม §11 → ถ้าดีค่อย render ที่เหลือ (จะได้ไม่เผาโควต้าถ้า content มีปัญหาแฝง)

สิ่งที่ driver ทำเอง (รายละเอียด §15.2): เขียน `<STEM>_draft.json` + `pronunciation.json` ลงโฟลเดอร์ของคลิป → เรียก CLI `render --from-draft` ตัวจริง
→ บล็อก Gemini text/vision ทุกจุด (ทั้งระดับฟังก์ชันและระดับ httpx — เหลือไว้แค่ endpoint ของ TTS) → แปลซับจาก glossary → จับเวลาด้วย whisper-large

บรรทัดที่ต้องเห็นใน log: `[tts] <STEM>: TTS 3.8 call #1 slot#N http=200 audio=XX.XXs` (**1 บรรทัดต่อคลิป**) และท้ายงาน
`ALL DONE … failures=0 stats={"gemini_text_attempts": 0, "tts_calls": N, …}` — ถ้า `gemini_text_attempts` ไม่ใช่ 0 แปลว่ามีอะไรพยายามเรียก Gemini
(driver บล็อกไว้และ exit code จะเป็น 1)

คลิปที่มี `manifest.json` ผ่าน QA แล้วจะถูกข้าม (ถ้าจะทำซ้ำใช้ `--force`) · สถิติรวมอยู่ที่ `output/<batch>/_tts_only_stats.json`

---

## 11. ขั้นที่ 7 — ตรวจผล

```powershell
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_verify.py --content output/<batch>/content.json `
  --out output/<batch> --frames output/_frames/verify --asr
```

**ต้องได้ `RESULT: PASS`** (exit code 0) แล้วตรวจต่อด้วยตา:

| ตรวจอะไร | ยังไง | เกณฑ์ |
| :--- | :--- | :--- |
| QA ของทุก output (tiktok / reels / 1:1) | บรรทัด `QA passed=True warn=[]`, `LUFS` ช่วง −16.5 ถึง −13 | ผ่านทั้ง 3 |
| ซับครบและตรงบท | `cues 24/24 exact 24` (จำนวน = จำนวนวลี, ไทย + EN ตรงทุก cue) | ตรง 100% |
| ปก / ป้าย / ปุ่ม / end card | เปิด `output/_frames/verify/<STEM>_moments.jpg` (ช่อง t=0.3/1.2/2.7 = ตอนปกยังอยู่) | ปกไม่บังชื่อสินค้าและไม่บังหน้าคน ป้ายไม่ตกขอบ ปุ่มตะกร้าและ end card ขึ้นครบ — คลิปที่มีคนพูดใช้ `--cover-position bottom` (+ `--cover-scale` เมื่อชื่อสินค้าอยู่กลางจอ) |
| ซิงค์ซับ | เปิด `<STEM>_sub_sync.jpg` (คู่เฟรม ±0.12 วินาทีรอบขอบ cue มี `expect:` กำกับ) | ซับสลับตาม expect ทุกคู่ |
| เสียงพากย์ | `raw take: … chars/s … similarity` + `transcript:` | 10–12 ตัวอักษร/วินาที, similarity ตั้งแต่ 0.6 ขึ้นไป, อ่าน transcript ว่าครบทุกวลีและชื่อสินค้าไม่เพี้ยน |
| ซิงค์บนเสียงรวม | `final-mix sync: … max off` | max ไม่เกิน 0.5 วินาที |
| เอฟเฟกต์บนภาพ (`fx`) | เปิด `output/_frames/verify/<STEM>_fx.jpg` (ช่วงต้น/กลางของทุก event) และ `fx N/N` ในสรุปแต่ละ output | เอฟเฟกต์อยู่บนตัวสินค้า/อาหาร ไม่ลอยนอกวัตถุ ไม่ทับชื่อสินค้าบนซอง |
| จังหวะเสียง | `voice x1.04 tempo 1.0` = พอดีคลิป | `warn: voice sped up` = บทยาวกว่าคลิปเล็กน้อย (ยังใช้ได้) |
| ความสว่าง | เปิด `light out 149 src 154 brighten eq=gamma=1.31` ในสรุปแต่ละ output (verify วัด luma ของไฟล์เทียบเป้าหมายของ `--exposure auto` เอง) | ไม่ต่ำกว่าเป้าหมาย (verify ฟ้อง `darker than its exposure target` = ต้องแก้ก่อนส่ง) |
| คลิปที่พูดเอง: การตัด | บรรทัด `speech clip (own voice): source …s -> output …s, N dead-air cut(s)` + แผ่น `output/_frames/verify/<STEM>_cuts.jpg` (ก่อน/หลังทุกจุดตัด) | จุดตัดดูตั้งใจ (มีทรานซิชัน ภาพไม่กระตุก) และไม่มีคำพูดถูกตัดขาด |
| ซิงค์ซับคลิปพูดเอง | `speech-track sync: compared N of M … max off …` (จุดเริ่มของ cue เทียบกับคำที่ Whisper ฟังได้จากแทร็กเสียงที่ตัดแล้ว) + แผ่น `<STEM>_sub_sync.jpg` | max ไม่เกิน 0.6 วิ · similarity 0.5 ขึ้นไป (0.5–0.8 เป็นปกติ เพราะซับตัดเสียงพูดออก) |
| สติ๊กเกอร์เซนเซอร์ | `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_qr_audit.py --content output/<batch>/content.json` (ต้อง `RESULT: PASS`) + เปิด `output/_frames/verify/<STEM>_censor.jpg` (24 ช่องทั่วคลิป) + `censor 23.7s` ในสรุป | สติ๊กเกอร์ครอบป้าย/QR ทุกช่องที่ป้ายโผล่ ไม่ไปครอบชื่อสินค้า; ถ้าป้ายอยู่ในภาพแต่ไม่มีสติ๊กเกอร์ = แก้ seed/`since`/`until` |

ตรวจเพิ่มด้วยตัวเอง: `output/<batch>/<STEM>/<STEM>_qa_sheet.jpg` (ตาม checklist ของ `SKILL.md`) และเฟรมเต็มอีก 10–12 เฟรมถ้าอยากดูอนิเมชันละเอียด

> **Agent ฟังเสียงไม่ได้** — การ "ตรวจเสียง" ทำได้ด้วยการถอดเสียงด้วย whisper-large ในเครื่องเท่านั้น
> (ตัวสะกดใน transcript อาจต่างจากบทแบบพ้องเสียง เช่น ซอง→สอง รส→รถ ถือว่าปกติ)
> จึงต้องแจ้งผู้ใช้เสมอว่า**ขอให้ฟังยืนยันชื่อสินค้าและคำอ่านเองสักครั้ง**

---

## 12. ขั้นที่ 8 — ส่งมอบ และ บันทึกจริงของรอบ 2026-11-27 ถึง 2026-12-02 (ทำอะไรบ้าง)

### 12.1 ส่งมอบ

1. **ทุกครั้งหลังทำเสร็จ (กฎถาวร 2026-12-02):** คัดลอก `output/<batch>/<STEM>/<STEM>_reels.mp4` ของทุกคลิปไปที่ **`C:\Users\sj88888888\Videos\For bot\<ชื่อโฟลเดอร์สินค้า>\`** โดยอัตโนมัติ (เว้นแต่ผู้ใช้จะระบุปลายทางอื่น เช่น `output/Real/<NNNNN>/`)
2. ตรวจ `manifest.json` (`outputs[i].qa.passed == true`, `errors == []`) และตรวจ **SHA-256** ของสำเนากับต้นฉบับให้ตรงกัน 100% ทุกไฟล์:
   ```powershell
   # ตัวอย่าง: คัดลอก Reels พร้อมยืนยัน SHA-256 ครบทุกคลิป
   $srcDir = "output/<batch>"
   $dstDir = "C:\Users\sj88888888\Videos\For bot\<name>"
   New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
   Get-ChildItem "$srcDir\*\*_reels.mp4" | ForEach-Object {
     $dst = Join-Path $dstDir $_.Name
     Copy-Item $_.FullName $dst -Force
     $h1 = (Get-FileHash $_.FullName -Algorithm SHA256).Hash
     $h2 = (Get-FileHash $dst -Algorithm SHA256).Hash
     if ($h1 -ne $h2) { throw "SHA-256 mismatch: $($_.Name)" }
     Write-Host "OK $($_.Name)  $($h2.Substring(0,12))..."
   }
   ```
3. ลบโฟลเดอร์ชั่วคราว (`output/_dry_*`, `output/_frames/`, และ `D:\autocute_tmp`) · take ที่ถูกแทนเก็บไว้ใต้ `output/<batch>/_take*/` (ผู้ใช้ลบเองได้)
4. รายงานผู้ใช้เป็นภาษาไทย: ตารางต่อคลิป (สินค้า / ปก / อนิเมชัน / ซับ / QA), สิ่งที่ตรวจแล้ว (`verify --asr`, `qr_audit`, `qa_sheet`, `moments`, `sub_sync`, `censor`),
   ข้อที่ผู้ใช้ต้องยืนยันเอง (รสชาติ / วิธีใช้ที่สมมติ / ชื่อสินค้าที่อ่านจากฉลากเบลอ / ให้ฟังเสียง),
   โควต้าที่ใช้, คีย์ (รายงานเฉพาะจำนวนสล็อต — ห้ามพิมพ์ค่าคีย์) และทางเลือกแก้ไขแบบไม่ใช้ TTS (§13)

### 12.2 ลำดับเหตุการณ์ของรอบ 2026-11-27 (เวลาท้องถิ่น)

| เวลา | เกิดอะไร |
| :--- | :--- |
| 09:35–10:00 | render แบบเดิม (Gemini Vision) ค้าง: `gemini-3.8-flash` ตอบ 503 / timeout และคีย์ 2 ตัวโควต้า 20/วันหมด → ลองซ้ำ 7 รอบไม่สำเร็จ |
| 10:04 | ผู้ใช้สั่ง "Gemini ใช้แค่ตอนเจนเสียง" + วางคีย์ใหม่ 5 ตัว → เขียนลง `.env` (รวมได้ 7 คีย์ไม่ซ้ำ เพราะคีย์เดิม 2 ตัวซ้ำกับคีย์ใหม่) สำรองของเดิมเป็น `.env.before_epic.local` |
| 10:10 | `--ping` ทดสอบ TTS: ใช้ได้ 6/7 สล็อต (สล็อต 3 โควต้าหมด) — พบว่า TTS แบบฟรีได้ 10 ครั้ง/วัน/คีย์ |
| 10:07–10:25 | สกัดเฟรม 4 คลิป (12 เฟรม + 4 เฟรมเปิด + crop ฉลาก) อ่านฉลากทีละซอง |
| 10:27–10:45 | เขียนบทรอบ 1 (ประโยคยาว) → ทดสอบกับ chunker จริง **46 ซับเพี้ยน** (หัดกลางคำ) → เขียนใหม่เป็นวลี 2–3 คำ + เพิ่มคำศัพท์ให้ตัวตัดคำ → **0 เพี้ยน** |
| 10:46 | Dry run (ยืมเสียงเก่า) ผ่านทั้ง pipeline, Gemini text 0 ครั้ง |
| 10:49 | คลิป 1 take 1: เสียงยาว 28.51 วินาที (322 ตัวอักษร = 11.3 ตัวอักษร/วินาที) ยาวกว่าที่คาด → pipeline เร่งเสียง 1.12 เท่า → ตัดบททั้ง 4 เรื่องสั้นลงราว 12% |
| 10:54 | คลิป 1 take 2: 26.92 วินาที (283 ตัวอักษร) similarity 0.806 → ใช้ |
| 10:58–11:00 | คลิป 2, 3, 4: 24.33 วินาที (0.803) · 21.55 วินาที (**0.205 — พากย์เร่ง 13.5 ตัวอักษร/วินาที ชื่อสินค้าเอื้อน**) · 24.49 วินาที (0.692) |
| 11:03 | คลิป 3 take 2 พร้อม `tts_style` แบบ "unhurried, clear product name": 26.24 วินาที (11 ตัวอักษร/วินาที) similarity 0.821 จังหวะพอดีคลิป → ใช้ |
| 11:05–11:08 | ตรวจผล: ซับ 24/22/24/21 ครบทั้ง 3 output, เฟรมรอบขอบ cue ตรง SRT, transcript ครบทุกวลี, sync ไม่เกิน 0.24 วินาที |
| 11:10 | Reels 4 ไฟล์ → `output/Real/00002/` |
| 14:56 | รอบ **vip** (คลิปเดียว `VID_20261126_212857` 19.6 วิ — คำสั่ง "เทพสุด ๆ เทพกว่าเดิม"): เลือกดีไซน์จาก dry-run 3 แบบ (0 API) → เจนเสียง 1 ครั้ง (20.11 วิ, 11.2 ตัวอักษร/วินาที) → render ล้มหลังเจนเสียง (`ดึงเฟรมท้ายสำหรับ CTA End-Card ไม่สำเร็จ`: เสียงยาวกว่าภาพ 0.12 วิ) → แก้ end card ให้ถามความยาว stream วิดีโอ + driver บันทึก `tts_take.json` ทันทีหลัง TTS → render ซ้ำด้วย `--reuse-voice` (0 API) → Reels → `output/Real/00003/` |
| 15:50 | รอบ **vip2** (คลิปเดียว `VID_20261126_213122` 23.2 วิ — คำสั่ง "ต่างจากเดิมเยอะ ๆ: ปรับสี + เสียงเอฟเฟกต์ + ตัวหนังสือเข้า-ออกต่างจากเดิม"): เพิ่ม motion kit ให้เครื่อง (อนิเมชัน `blur_zoom`/`bounce_drop`/`flip_in`, SFX `swish`/`boing`/`zip`/`boom`/`ding`, โทน `teal_orange`, บล็อก `sfx` ใน content) → เลือกดีไซน์จาก dry-run 3 แบบ (0 API) → เจนเสียง 1 ครั้ง (23.64 วิ, 11.7 ตัวอักษร/วินาที) → QA ฟ้อง similarity 0.435 ทั้งที่ transcript ครบ (เกจวัดเพี้ยน — §2.13 ของ TROUBLESHOOTING) → แก้เกจ → render ซ้ำ `--reuse-voice --force` (0 API) → Reels → `output/Real/00004/` |
| หลังส่งมอบ | ผู้ใช้ขอ "เพิ่มความสว่างหน่อย" → วัดพบไฟล์ที่ส่งมืดกว่าต้นฉบับ 23% (luma เฉลี่ย 92 เทียบ 120) ต้นเหตุคือ `vignette=PI/5.5` บนจอแนวตั้ง (−19%) บวก contrast 1.10 ที่กดเงาและทับไฮไลท์ → ลอง 3 ระดับบนเฟรมจริงแล้วเลือกระดับ ที่สว่างกว่าต้นฉบับเล็กน้อย → ปรับ `teal_orange` (contrast 1.05, gamma 1.08, vignette PI/8) + test กันไม่ให้โทนนี้ทำภาพมืดลง → render ซ้ำ `--reuse-voice --force` (0 API) · ไฟล์รอบแรกเก็บไว้ที่ `output/vip2/_before_brightness/` |
| หลังส่งมอบ (รอบ 3) | ผู้ใช้ขอ "เอฟเฟกต์ที่ไก่ด้วย" → เพิ่มระบบ Product FX (โมดูล `cover/product_fx.py`, ธง `--fx-json`, บล็อก `fx` ใน content, แผ่น `<STEM>_fx.jpg` ใน verify) → ออกแบบ 11 event จากเฟรมของไฟล์สุดท้าย → render ซ้ำด้วย `--reuse-voice` (0 API) 3 รอบ: รอบแรก 4 event ตกนอกตัวไก่ (อ่านพิกัดจากภาพย่อผิด) → วาดกรอบที่เสนอลงบนเฟรมเต็มขนาดเพื่อตรวจ แล้วแก้ `box`/`box_end` |

**TTS ที่ใช้ทั้งวัน: 14 requests** = รอบ 4 คลิป 12 (เจนเสียงจริง 6 — เสียเปล่า 2: บทยาวเกิน 1 + พากย์เร่งเกิน 1 · ping ทดสอบคีย์ 6) + รอบ vip 1 + รอบ vip2 1
(ทั้งสองรอบหลังเจนเสียงครั้งเดียวแล้ว render ซ้ำด้วยเสียงเดิมทั้งหมด)

### 12.3 ผลลัพธ์

| คลิป | สินค้า | ปก / การวิ่ง / ซับ | ทรานซิชัน / โทนสี | ซับไทย+EN | ความยาว | ความเร็วเสียง | similarity | QA |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 084203 | น้ำจิ้มหมึกสุดซอสต์ | gold_editorial / zoom_pop / word_bounce | zoom / appetizing_warm | 24/24 | 26.4 s | ×1.118 | 0.806 | ผ่าน 0 warn |
| 084329 | น้ำซอสหมักเนื้อ รสหมักเนื้อ 中式 | quality_red_ticket / whip_pan / hormozi_pill | whip / viral_vivid | 22/22 | 24.1 s | ×1.118 | 0.803 | ผ่าน 0 warn |
| 084428 | ซุปภาเจี้ยบบีน since 1993 | quality_noir_marquee / drop_in / hormozi_pill | zoom / appetizing_warm | 24/24 | 27.5 s | ×1.04 (พอดีคลิป) | 0.821 | ผ่าน 0 warn |
| 084519 | ซอสสลัดวาซะบิ แซ่บซ่า สไตล์เกาหลี | quality_lime_meter / slide_rl / word_bounce | whip / viral_vivid | 21/21 | 24.2 s | ×1.12 | 0.692 | ผ่าน 0 warn |
| 212857 | ซอสเคลือบไก่ทอดสูตรเผ็ด X2 เพียวฟู้ดส์ | quality_mango_burst + แถบสี 3 แถบตามซอง / zoom_pop / hormozi_pill (`--sub-anim pop`) | zoom / viral_vivid · BGM upbeat | 18/18 | 19.7 s (+ end card 2.4 s) | ×1.04 (พอดีคลิป) | 0.77 | ผ่าน 0 warn |
| 213122 | ซอสเคลือบไก่ทอดสูตรเผ็ด X2 เพียวฟู้ดส์ (คลิปทำกินกับบะหมี่) | quality_film_clap (ป้าย clap หนัง) / flip_in / box (`--sub-anim blur_zoom`) | fade 0.4 s + `--anim-speed smooth` / **teal_orange** (รอบแรกมืดเกิน → ปรับสว่างขึ้น) · BGM lofi · แผน `sfx` 20 เหตุการณ์ (vol 0.28) | 22/22 | 23.2 s (+ end card 2.2 s) | ×1.04 (พอดีคลิป) | 0.903 | ผ่าน · warn ปกทับกรอบสินค้า 0.67/0.65/0.39 (ป้าย clap วางบนสุดบังกรอบชื่อบนซอง 3 วิแรก — ตั้งใจ) |

จุดที่แจ้งผู้ใช้ให้ยืนยันในรอบนี้: คำบรรยายรสชาติในบท ("หอมเตะจมูก", "รสเข้มกำลังดี") ไม่ได้อยู่บนฉลาก ·
"เติมน้ำต้ม" ของซุปภาเจี้ยบบีนเป็นการสมมติจากคำว่า Concentrated ·
ชื่อ "สุดซอสต์" และ "สำหรับอบ ยำ ย่าง" อ่านจากฉลากที่เบลอเล็กน้อย · ผู้ใช้ควรฟังชื่อสินค้าเองสักครั้ง

### 12.4 บทเรียนที่กลายเป็นกฎ/เครื่องมือของ workflow นี้

| เจออะไร | ได้อะไรมา |
| :--- | :--- |
| บทประโยคยาวถูกตัดซับหัดกลางคำ 46 จุด | กฎ "วลี 2–3 คำ = 1 ซับ" (§7.1) + `tts_only_check.py` บังคับตรวจก่อนใช้โควต้า |
| คิดความเร็วพากย์ผิด (13 → จริง 10.2–11.3) เสีย TTS ไป 1 take | ใช้ 11.3 ตัวอักษร/วินาที + natural-fit window ใน check |
| take หนึ่งพากย์เร่งจนชื่อสินค้าเอื้อน | สัญญาณเตือน "rushed take" ที่ 12.5 ตัวอักษร/วินาทีใน `--asr` + ทางแก้ `tts_style` (§13) |
| log นับ TTS เกินจริง (wrapper ถูกซ้อนทุกคลิป — ไม่ได้เรียก API เกิน) | driver ติดตั้ง wrapper ครั้งเดียว + `_tts_only_stats.json` นับจริง |
| checker รุ่นก่อนฟ้อง cue "MISSING" หลอก ๆ | `tts_only_verify.py` เทียบ SRT กับวลีโดยตรง (ครบ = จำนวน cue เท่ากับจำนวนวลี) |
| ฟอนต์ที่วาดป้ายใน contact sheet ไม่มีสระไทย | ใช้ `detect_thai_font()` ของโปรเจกต์ |
| (vip) render ล้มหลังจ่าย TTS ไปแล้ว เพราะเสียงยาวกว่าภาพ 0.12 วิ | แก้ `append_cta_end_card` ให้ถามความยาว stream วิดีโอ + driver บันทึก `tts_take.json` ทันทีหลัง TTS (render ซ้ำได้ 0 API แม้ล้มกลางทาง) |
| (vip) "ให้เทพกว่าเดิม" ไม่รู้จะวัดอะไร | เลือกดีไซน์จาก **dry-run หลายแบบ** (0 API) เทียบกันบน contact sheet ก่อนใช้โควต้า — เก็บแผ่นเทียบไว้ใน `output/<batch>/_design_variants/` |
| (vip2) QA ฟ้อง similarity 0.435 ทั้งที่ transcript ครบทุกวลี | เกจวัดความคล้ายเพี้ยนกับข้อความไทยยาว (`difflib autojunk`) → แก้เป็น `autojunk=False` ก่อนเชื่อคะแนนใด ๆ ให้เทียบ transcript กับบทก่อน |
| (vip2) "ต่างจากเดิมเยอะ ๆ" (สี + เสียง + การเข้า-ออกของตัวหนังสือ) | motion kit: อนิเมชัน `blur_zoom`/`bounce_drop`/`flip_in`, SFX `swish`/`boing`/`zip`/`boom`/`ding`, โทน `teal_orange`, และบล็อก `sfx` ใน content สำหรับยิงเสียงให้ตรงคำ (§7.2) |
| (vip2) เอฟเฟกต์ภาพวาดไม่ขึ้น / กลายเป็นสี่เหลี่ยมขาว | style ซับใช้ `BorderStyle 3` (opaque box) ซึ่งวาดกล่องทับ drawing — Product FX จึงใช้ style ของตัวเอง (`SJ88FX`, BorderStyle 1) และแทรกแถวไว้ใต้ซับ/ป้าย |
| (vip2) ผูกจังหวะ `at` กับ anchor ของ Whisper ไม่เจอ | anchor เป็นคำที่ Whisper ได้ยิน (พ้องเสียง: แซ็ปเบิบ, สุดเผ็ด) — จึงจับคู่กับ cue ที่เป็นบทเขียนแทน |
| (vip2) อ่านพิกัดวัตถุจากภาพย่อผิดซ้ำ ๆ | ใช้เฟรมเต็มขนาดพร้อมเส้นกริดทุก 0.1 + วาดกรอบที่เสนอลงไปดูก่อน render แล้วตรวจซ้ำจาก `<STEM>_fx.jpg` หลัง render |
| (vip2) โทนสีใหม่ออกมามืดกว่าต้นฉบับ 23% ผู้ใช้ขอเพิ่มความสว่าง | เพิ่มแถว "ความสว่าง" ในการตรวจผล (§11) + test กันไม่ให้ `teal_orange` ทำภาพมืดลง — โทนสีอื่นที่มี `vignette` ก็มืดลง 15–24% เหมือนกัน → **แก้แล้วรอบ 2026-11-28**: `--exposure auto` วัดแสงจริงแล้วชดเชยก่อนเข้าโทนสี + ลด vignette ของ `appetizing_warm`/`viral_vivid` (§12.5) |

### 12.5 บันทึกจริงของรอบ 2026-11-28 — batch `sjza88` (คลิป 4K × 17, เซนเซอร์ QR, ปรับแสง, ซูมเต็มที่)

**งานที่ได้รับ:** "ช่างมันทำในนี้แหละไม่ต้องทำเว็บ ต่อไปมีคลิปให้ทำ และถ้าคลิปไหนมี QR Code ให้หาสติ๊กเกอร์ไปเซนเซอร์ด้วย / ปรับแสงให้ดี และซูมเข้าออกได้เต็มที่ เพราะถ่ายมา 4k แต่ output 1080p พอ"

**วัตถุดิบ:** `input/sjza88/MVI_6888..MVI_6904.MP4` — Canon 3840x2160 (rotation −90 → 2160x3840), 29.97 fps, 20.7–37.5 วิ, พรีเซนเตอร์ถือซอง เพียวฟู้ดส์ 1 ซองต่อคลิป พื้นหลังสตูดิโอขาว 4 กลุ่ม:
A 6888–6891 ซอสหมักสเต็ก (มีป้ายแดง "Scan QR Code" มุมขวาล่างของซอง), B 6892–6894 ซอสโกเกียวซอสไก่ สูตรเผ็ด X2,
C 6895–6900 Cheesy Dip, D 6901–6904 ซุปภาเจี้ยบเนื้อ since 1993 · ทุกคลิป `--zoom-max 1.9 --exposure auto --cover-position bottom --end-card-sec 2.2`

**ของใหม่ในเครื่อง (ทำในรอบนี้ ทั้งหมดมี test — ชุด test 53 → 67):** `--zoom-max` (เฟรมทำงานความละเอียดสูง) · `--exposure auto` (`media/exposure.py`) · tracker + สติ๊กเกอร์ (`cover/tracker.py`, `cover/censor.py`, บล็อก `censor` + `since`/`until`) ·
fx ที่ตามวัตถุด้วย `seed_at` · `--cover-scale` · `tts_only_frames.py --grid --width` · `tts_only_seed.py` (วาดกรอบ seed ลงเฟรมซูมเพื่อตรวจ) · `tts_only_qr_audit.py` (ตรวจอิสระว่าสติ๊กเกอร์ครอบ QR ทุกเฟรม) ·
verify: บรรทัด `light`, แผ่น `_censor.jpg`, เตือนเมื่อสติ๊กเกอร์ครอบไม่ครบ

**ค่าใช้จ่าย:** TTS 19 ครั้ง (17 คลิป + เจนใหม่ 2: 6888 take แรก 14.0 ตัวอักษร/วิ, 6901 take แรก 12.8 → ขอ `tts_style` ช้าลง; take แรกเก็บที่ `output/sjza88/_take1_rushed/`) · Gemini text 0 · render ซ้ำทั้งหมด 0 API

**ผล (Reels 1080x1920 ที่ `output/Real/00005/` — verify ผ่านทั้ง 17: ซับตรงบท 100%, QA passed ทั้ง 3 export, sync ≤ 0.37 วิ, `tts_only_qr_audit.py` PASS 391 เฟรม):**

| STEM | สินค้า | ปก / อนิเมชัน / ซับ | ทรานซิชัน / โทน | ปก | ซับ | ยาว | เสียง | fx | QR | แสง out/src |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| MVI_6888 | ซอสหมักสเต็ก เพียวฟู้ดส์ | `premium` / `bounce_drop` / `word_bounce` | fade / `appetizing_warm` | ปก ล่าง ×1.0 | 19/19 | 24.1 s | 23.97 s ×1.12 · sim 0.949 | 4/3 | สติ๊กเกอร์ 23.9 s | 154.5/154.2 brighten |
| MVI_6889 | ซอสหมักสเต็ก เพียวฟู้ดส์ | `amber_cream` / `bounce_drop` / `word_bounce` | fade / `appetizing_warm` | ปก ล่าง ×1.0 | 21/21 | 24.6 s | 22.83 s ×1.04 · sim 0.92 | 3/2 | สติ๊กเกอร์ 24.4 s | 164.9/166.1 brighten |
| MVI_6890 | ซอสหมักสเต็ก เพียวฟู้ดส์ | `quality_ink_strip` / `bounce_drop` / `word_bounce` | fade / `appetizing_warm` | ปก ล่าง ×1.0 | 20/20 | 23.4 s | 21.6 s ×1.04 · sim 0.935 | 5/3 | สติ๊กเกอร์ 19.4 s | 170.1/172.8 brighten |
| MVI_6891 | ซอสหมักสเต็ก เพียวฟู้ดส์ | `charcoal_mono` / `bounce_drop` / `word_bounce` | fade / `appetizing_warm` | ปก ล่าง ×1.0 | 23/23 | 25.6 s | 23.96 s ×1.04 · sim 0.929 | 4/3 | สติ๊กเกอร์ 25.76 s | 153.2/152.9 brighten |
| MVI_6892 | ซอสโกเกียวซอสไก่ สูตรเผ็ด X2 เพียวฟู้ดส์ | `pop_burst` / `whip_pan` / `hormozi_pill` | whip / `viral_vivid` | ปก ล่าง ×1.0 | 22/22 | 26.1 s | 24.51 s ×1.04 · sim 0.931 | 2/3 | — | 151.1/151.9 brighten |
| MVI_6893 | ซอสโกเกียวซอสไก่ สูตรเผ็ด X2 เพียวฟู้ดส์ | `quality_coral_pop ×0.78` / `whip_pan` / `hormozi_pill` | whip / `viral_vivid` | ปก ล่าง ×0.78 | 34/34 | 39.8 s | 38.75 s ×1.04 · sim 0.919 | 3/3 | — | 142.6/151.8 brighten |
| MVI_6894 | ซอสโกเกียวซอสไก่ สูตรเผ็ด X2 เพียวฟู้ดส์ | `multicolor_strawberry ×0.78` / `whip_pan` / `hormozi_pill` | whip / `viral_vivid` | ปก ล่าง ×0.78 | 31/31 | 34.6 s | 33.12 s ×1.04 · sim 0.902 | 4/3 | — | 148.4/148.3 brighten |
| MVI_6895 | ซอสจิ้มชีส Cheesy Dip (by Pure Foods) | `quality_sunrise_sweep ×0.72` / `zoom_pop` / `yellow_pop` | zoom / `viral_vivid` | ปก ล่าง ×0.72 | 25/25 | 27.2 s | 25.66 s ×1.04 · sim 0.95 | 2/3 | — | 147.2/146.9 brighten |
| MVI_6896 | ซอสจิ้มชีส Cheesy Dip (by Pure Foods) | `yellow_flash ×0.72` / `zoom_pop` / `yellow_pop` | zoom / `viral_vivid` | ปก ล่าง ×0.72 | 22/22 | 24.9 s | 23.06 s ×1.04 · sim 0.925 | 3/3 | — | 156.5/167.8 brighten |
| MVI_6897 | ซอสจิ้มชีส Cheesy Dip (by Pure Foods) | `multicolor_bakery ×0.72` / `zoom_pop` / `yellow_pop` | zoom / `viral_vivid` | ปก ล่าง ×0.72 | 29/29 | 31.1 s | 29.49 s ×1.04 · sim 0.909 | 3/3 | — | 162.3/162.2 brighten |
| MVI_6898 | ซอสจิ้มชีส Cheesy Dip (by Pure Foods) | `multicolor_sunrise ×0.72` / `zoom_pop` / `yellow_pop` | zoom / `viral_vivid` | ปก ล่าง ×0.72 | 26/26 | 27.5 s | 25.91 s ×1.04 · sim 0.909 | 3/3 | — | 169.6/176.0 brighten |
| MVI_6899 | ซอสจิ้มชีส Cheesy Dip (by Pure Foods) | `quality_peach_tags ×0.72` / `zoom_pop` / `yellow_pop` | zoom / `viral_vivid` | ปก ล่าง ×0.72 | 21/21 | 23.3 s | 21.43 s ×1.04 · sim 0.886 | 2/3 | — | 173.9/189.4 brighten |
| MVI_6900 | ซอสจิ้มชีส Cheesy Dip (by Pure Foods) | `multicolor_macaron ×0.72` / `zoom_pop` / `yellow_pop` | zoom / `viral_vivid` | ปก ล่าง ×0.72 | 25/25 | 27.6 s | 25.93 s ×1.04 · sim 0.911 | 2/3 | — | 137.2/137.0 brighten |
| MVI_6901 | ซุปภาเจี้ยบเนื้อ เพียวฟู้ดส์ (since 1993) | `quality_olive_card` / `slide_up` / `box` | fade / `teal_orange` | ปก ล่าง ×1.0 | 22/22 | 27.4 s | 27.52 s ×1.12 · sim 0.888 | 3/3 | — | —/126.7 off |
| MVI_6902 | ซุปภาเจี้ยบเนื้อ เพียวฟู้ดส์ (since 1993) | `quality_plum_stage` / `slide_up` / `box` | fade / `teal_orange` | ปก ล่าง ×1.0 | 24/24 | 27.6 s | 27.79 s ×1.1169 · sim 0.88 | 2/3 | — | —/166.5 off |
| MVI_6903 | ซุปภาเจี้ยบเนื้อ เพียวฟู้ดส์ (since 1993) | `multicolor_garden` / `slide_up` / `box` | fade / `teal_orange` | ปก ล่าง ×1.0 | 33/33 | 37.8 s | 36.42 s ×1.04 · sim 0.895 | 3/3 | — | —/156.4 off |
| MVI_6904 | ซุปภาเจี้ยบเนื้อ เพียวฟู้ดส์ (since 1993) | `quality_cherry_check` / `slide_up` / `box` | fade / `teal_orange` | ปก ล่าง ×1.0 | 27/27 | 30.3 s | 30.2 s ×1.0974 · sim 0.85 | 2/3 | — | —/175.4 highlight_rolloff |
<!-- clips with a TTS 3.8 take: 17 -->

อ่านตาราง: **ปก** = ตำแหน่งปกเปิด (ล่าง = เหนือซับ) และ `--cover-scale` · **ซับ** = ซับที่ได้ / วลีในบท (ตรงบท 100% ทุกคลิป) ·
**เสียง** = ความยาว take × ความเร็วที่ pipeline ใช้จริง · **fx** = ชุดเอฟเฟกต์ที่วาดจริง / event ที่วางไว้ (event หนึ่งที่ติดตามได้ 2 วัตถุถูกนับเป็น 2 ชุด; `2/3` = 1 event ตก เพราะช่วงเวลานั้นวัตถุอยู่ในภาพไม่ถึง 3 ตัวอย่าง) ·
**QR** = ระยะเวลาที่สติ๊กเกอร์ขึ้น · **แสง** = luma เฉลี่ย หลัง/ก่อน และโหมด (`off` = ต้นฉบับอยู่ในเกณฑ์เป้าแล้วหลังผ่านโทนสี จึงไม่ต้องแตะ; `highlight_rolloff` = พื้นขาวมาก จึงม้วนเฉพาะไฮไลต์)

**ลำดับเหตุการณ์ / บทเรียน (ทุกข้อกลายเป็นโค้ดหรือกฎ):**

| เหตุการณ์ | สิ่งที่พบ | สิ่งที่ทำ |
| :--- | :--- | :--- |
| dry-run 1 | คลิปที่มี QR ล้มตอน burn (`TypeError`) — `map_to_output()` คืน "หลาย run" แต่ burn ส่งผลซ้อนกันอีกชั้น | flatten ด้วย `censor_runs()` + test |
| dry-run 2 | สติ๊กเกอร์ลอยขึ้นซ้ายครึ่งตัว หน้ายิ้มไม่ตรงตัวสติ๊กเกอร์ | libass ยึด `\p1` drawing ด้วย bounding box ของตัวเองเมื่อใช้ `\an5` → ทุกเลเยอร์ยึด `\an7` + test วาดผ่าน libass จริง (วัดตำแหน่งจากพิกเซล) |
| audit สติ๊กเกอร์ | tracker "ตามได้" แต่ไปตามนิ้วโป้งแทนป้าย: seed ที่อ่านจากภาพกริดคลาด 0.05–0.08 ของจอ | เครื่องมือ `tts_only_seed.py` วาดกรอบ seed กลับลงเฟรมซูมแล้วดูก่อนใช้, ใช้กรอบ "ป้ายทั้งป้าย"; 6890 ต้องใช้ 2 seed (ป้ายถูกนิ้วบัง/ซองออกนอกเฟรมช่วง 8.2–11.8 วิ → `since`/`until`) |
| audit ต่อ | tracker ที่ใช้ template อย่างเดียวลอย: หดตัวใต้นิ้ว, ไปติดโต๊ะ, ไปติดขอบเฟรม (พื้นหลังขาว "ตรง" กับป้ายเพราะหน้าต่างค้นหาเติมด้วยพิกเซลขอบซ้ำ ๆ) | ลำดับใหม่: template รอบจุดที่คาด (≥ 0.50 + ยืนยันกับ seed ≥ 0.50) → ป้ายตามสี → ป้ายชัดที่อื่น → หา seed/ทั้งเฟรม → ยึดก้อนสีที่ยังไม่รู้จัก · template ไม่เคยล้นขอบเฟรม + กันหน้าต่างแบน ๆ · สติ๊กเกอร์ถูกดึงกลับเข้าเฟรมเสมอ · **ตรวจอิสระ** ด้วย `tts_only_qr_audit.py` |
| render จริง คลิปที่ 6 | ขั้นจัดเวลาซับ (Whisper large บน GPU) ค้าง 30 นาที (replay ในโปรเซสใหม่ใช้ 6 วิ) | `transcribe()` รันในเธรดมีเดดไลน์ 240 วิ → คลิปนั้นล้มแล้วข้าม (batch เดินต่อ) แล้ว `--reuse-voice` ต่อจากเสียงที่บันทึกไว้ |
| render จริง | ปกเปิดทับชื่อสินค้าบนซอง (layout `auto` เลือกกลางจอเพราะหน้าคนอยู่บน) และใน close-up ปกเต็มขนาดยังบังชื่อที่อยู่กลางจอ | `--cover-position bottom` ทุกคลิป + ธงใหม่ `--cover-scale` (0.78 กลุ่ม B close-up, 0.72 กลุ่ม C) |
| verify | 1:1 export "FX ไม่ถูกวาดเลย" / "มืดกว่าเป้า" (crop อื่นแสดงคนละส่วนของภาพ) และ sync หลุด 3.06 วิ ที่ cue สุดท้าย (Whisper สร้างคำจากเพลง end card) | กติกา FX/แสง ใช้กับ export หลักเท่านั้น; sync เทียบเฉพาะ anchor ก่อนจบเสียงพากย์ |

### 12.6 บันทึกจริงของรอบ 2026-11-29 — batch `solar` (คลิปผสม: พูดเอง 3 + ไม่พูด 3 · ไฟสตริงหลอดเอดิสันโซลาร์เซลล์)

**งานที่ได้รับ:** "ต่อไป input/solar คลิปที่พูดเองให้ ทำซับ ตัดเสียงเงียบ เดดแอร์ / ส่วนคลิปที่ไม่พูด ให้พากษ์เสียง / และตกแต่งทำเอฟเฟคให้สวยงาม"

**วัตถุดิบ:** `input/solar/MVI_6907..MVI_6912.MP4` — 1080x1920 (ไม่ใช่ 4K → ไม่ใช้ `--zoom-max`), 29.97 fps, 33–48 วิ, ถ่ายกลางคืนในสวน สินค้าเดียวทั้งชุด
(ไฟสตริงหลอดเอดิสัน สายหุ้มเชือกป่าน + แผงโซลาร์ที่มีปุ่มปรับโหมด; จากการสำรวจเฟรมไม่พบ QR/เบอร์โทร จึงไม่มีสติ๊กเกอร์เซนเซอร์) · **พูดเอง 3 คลิป** (6907 48.4 วิ / 6908 41.7 วิ / 6909 35.3 วิ —
พรีเซนเตอร์พูดจริง 43.8 / 38.1 / 27.0 วิ) → `"audio": "speech"` (0 TTS) · **ไม่พูด 3 คลิป** (6910 38.3 วิ / 6911 33.1 วิ / 6912 33.5 วิ b-roll) → TTS 3.8 ·
ทุกคลิป `--exposure auto --cover-position bottom --end-card-sec 2.2 --sfx-volume 0.26`

**ของใหม่ในเครื่อง (ทำในรอบนี้ ทั้งหมดมี test — ชุด test 67 → 92):** โหมดคลิปพูดทั้งชุด (`audio_dsp/speech.py`, `subtitles/word_align.py`, กิ่ง A ของ
`pipeline/branches.py` — §15.5) · `tts_only_speech.py` (สำรวจคลิป: วินาทีพูด / จุดตัด / คำที่ได้ยิน) · `tts_only_check.py` / `tts_only_render.py` / `tts_only_verify.py`
รองรับ `audio: speech` (verify: `speech-track sync`, แผ่น `_cuts.jpg`) · `media/ffmpeg_tools.filter_complex_args` (FFmpeg 9) · หาหน้าในโปรเซสลูก
(`cover/detection.py`) · Whisper บนเธรดเดียว + ไฟล์ 16 kHz ชื่อไม่ซ้ำ · กฎแสงกลางคืน (`NIGHT_GAIN`) · ซับ: ท้ายคำค้าง (`HOLD_GAP` 1.0 / `HOLD_AFTER` 0.25)
และ cue ไม่สั้นกว่า `MIN_WORD_CUE` 0.50 วิ · ตัดเสียงรบกวนด้วย DeepFilterNet3 (`audio_dsp/denoise.py` — รอบสอง หลังผู้ใช้ขอ "เพิ่มตัดเสียงรบกวนด้วย")

**ค่าใช้จ่าย:** TTS 4 ครั้ง (6910 และ 6912 ผ่านในครั้งเดียว; 6911 เจน 2 ครั้ง — take แรก 12.5 ตัวอักษร/วิ ติด `rushed take` เก็บที่ `output/solar/_take1_rushed/`)
· Gemini text 0 · คลิปพูด 0 TTS · render ซ้ำทั้งหมด 0 API (`--reuse-voice --force` และ `--force`)

**ผล (Reels 1080x1920 ที่ `output/Real/00006/` — verify ผ่านทั้ง 6: ซับตรงบท 100% ทั้ง 18 export, ทุก cue ≥ 0.50 วิ, QA passed ทุก export,
`speech-track sync` เฉลี่ย 0.12–0.16 วิ (สูงสุด 0.86 วิ ภายในเกณฑ์ 1.0 วิ), `final-mix sync` ≤ 0.30 วิ):**

| STEM | สินค้า | ปก / อนิเมชัน / ซับ | ทรานซิชัน / โทน | ปก | ซับ | ยาว | เสียง | fx | แสง out/src |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| MVI_6907 | ไฟสตริงหลอดเอดิสันโซลาร์เซลล์ | `pop_burst ×0.8` / `whip_pan` / `hormozi_pill` | whip / `teal_orange` | ปก ล่าง ×0.8 | 35/35 | 48.8 s | เสียงต้นฉบับ 48.4→46.5 s · ตัดเดดแอร์ 3 จุด · sim 0.802 | 4/3 | 119.3/79.5 brighten |
| MVI_6908 | ไฟสตริงหลอดเอดิสันโซลาร์เซลล์ | `amber_cream ×0.8` / `zoom_pop` / `word_bounce` | fade / `appetizing_warm` | ปก ล่าง ×0.8 | 30/30 | 41.7 s | เสียงต้นฉบับ 41.7→39.5 s · ตัดเดดแอร์ 2 จุด · sim 0.814 | 3/3 | 131.9/98.3 brighten |
| MVI_6909 | ไฟสตริงหลอดเอดิสันโซลาร์เซลล์ | `quality_sunrise_sweep ×0.8` / `bounce_drop` / `hormozi_pill` | zoom / `viral_vivid` | ปก ล่าง ×0.8 | 24/24 | 32.6 s | เสียงต้นฉบับ 35.3→30.4 s · ตัดเดดแอร์ 4 จุด · sim 0.637 | 3/2 | 132.1/115.8 brighten |
| MVI_6910 | ไฟสตริงหลอดเอดิสันโซลาร์เซลล์ | `multicolor_sunrise ×0.72` / `blur_zoom` / `neon` | fade / `teal_orange` | ปก ล่าง ×0.72 | 39/39 | 40.6 s | 39.60 s ×1.04 · sim 0.904 | 4/4 | 132.0/111.6 brighten |
| MVI_6911 | ไฟสตริงหลอดเอดิสันโซลาร์เซลล์ | `quality_coral_pop ×0.72` / `whip_pan` / `hormozi_pill` | whip / `viral_vivid` | ปก ล่าง ×0.72 | 29/29 | 36.8 s | 38.06 s ×1.12 · sim 0.900 · วิดีโอ 0.94× | 3/3 | 153.0/152.8 brighten |
| MVI_6912 | ไฟสตริงหลอดเอดิสันโซลาร์เซลล์ | `pop_burst ×0.72` / `zoom_pop` / `yellow_pop` | zoom / `appetizing_warm` | ปก ล่าง ×0.72 | 34/34 | 35.5 s | 35.42 s ×1.08 · sim 0.893 | 3/3 | 131.9/101.7 brighten |
<!-- clips with a TTS 3.8 take: 3 · speech clips (own voice): 3 -->

อ่านตาราง: **ปก** = ตำแหน่งปกเปิด (ล่าง = เหนือซับ) และ `--cover-scale` · **ซับ** = ซับที่ได้ / วลีในบท (คลิปพูด = ทรานสคริปต์ที่ตัดคำขยายและเสียงของผู้พูดออกแล้ว) ·
**เสียง** = คลิปพูด: ความยาวต้นฉบับ → ผลลัพธ์ และจำนวนจุดตัดเดดแอร์ (sim = ความคล้ายของทรานสคริปต์ที่ผู้ช่วยเขียนกับ ASR ของเสียงจริง — ต่ำเพราะ ASR สะกดคำต่างออกเสียงเดียวกันไม่เหมือนกัน)
คลิปไม่พูด: ความยาว take × ความเร็วเสียงที่ pipeline ใช้จริง (6911 วิดีโอถูกขยายเวลา 0.94× ให้เสียงพอดี) · **fx** = ชุดเอฟเฟกต์ที่วาดจริง / event ที่วางไว้ ·
**แสง** = luma เฉลี่ย หลัง/ก่อน และโหมด (`brighten` = ยกด้วย gamma อย่างเดียวในงบพิกเซลที่แตก)

**ต้องให้ผู้ใช้ฟังยืนยันเอง (ผู้ช่วยฟังเสียงไม่ได้):**

- คลิปพูด — คำในซับที่ ASR ไม่แน่ใจ: "ติดค้าง" (ASR: ติดครั้ง), "ปักตะกร้า" (ASR: ปลักตักก้า), "พิบ ๆ" (ASR: พิปปิป), "โซลาร์เซลล์" (ASR: โซลาเซล),
  6908 "ดูได้กัน" (ASR: ดูได้กลับ) · 6907 "ราคาไม่แพงเลย" เป็นคำพูดของพรีเซนเตอร์เอง ไม่ใช่ของผู้ช่วย · จุดตัดเดดแอร์ 9 จุด (6907: 23.0 / 28.7 / 36.4 ·
  6908: 10.2 / 22.4 · 6909: 14.2 / 24.7 / 26.1 / 27.5 วิ บนไทม์ไลน์ผลลัพธ์) ให้ฟังว่าไม่ตัดท้ายคำหรือลมหายใจ
- คลิปไม่พูด — คำที่ต้องออกเสียงถูก: เอดิสัน, โซลาร์เซลล์, วอร์มไวท์, เรโทร, วินเทจ, เชือกป่าน, แอลอีดี, กระพริบ · ข้อความที่ผู้ช่วยเขียนโดยไม่ได้อ่านจากฉลาก:
  "แต่เป็นแอลอีดี", "ไส้ทองแดงเกลียว", "เชือกป่าน", "ชาร์จด้วยแดด พอตกเย็นไฟก็สว่าง", โหมดติดค้าง/กระพริบ · 6911 เสียงถูกบีบ ×1.12 (take ช้าลง 38.1 วิ ในคลิป 33.1 วิ)
  — ถ้าฟังแล้วชอบ take แรก (เร็วกว่า แต่ความเร็วธรรมชาติ) อยู่ที่ `output/solar/_take1_rushed/` · 6912 เสียง ×1.08
- 6911 เสียงพูดถึง "แผงโซลาร์ + ปุ่มปรับโหมด" ช่วง 19–24 วิ แต่ภาพช่วงนั้นเป็นหลอดไฟสว่าง (ลำดับ b-roll ของต้นฉบับ: หลอด → แผง → หลอดสว่าง)

**ตามคำขอ "เพิ่มตัดเสียงรบกวนด้วยได้ไหม" (รอบสอง หลังส่งมอบรอบแรก):** วัดช่วงที่พรีเซนเตอร์หยุดพูดพบเสียงพื้นหลัง (ลม/เสียงกลางคืนแบบกว้าง) — ระดับเฉลี่ยในช่วงเงียบ
ต่ำกว่าเสียงพูดเพียง 11.9–24.9 dB และบางช่วง (ลมกระโชก/เสียงจับกล้อง) ถึง −19 ถึง −21 dBFS ขณะที่ `afftdn` ค่าเดิมลดพื้นเสียงได้แค่ 5–8 dB (ค่าแรงบิดเสียงพูดชัด:
log-spectral distance 8–10 dB บน 6907/6908) · ทดลอง **DeepFilterNet3** แล้วพื้นเสียงลดลงอีก 17–34 dB โดยสเปกตรัมเสียงพูดขยับ 1–2 dB (6909 ขยับ 5 dB เพราะเสียงรบกวนใต้เสียงพูดหายไปด้วย)
· **ข้ออ้างอิงของ verify ชัดขึ้นตามเสียงที่สะอาดขึ้น** แล้วเผยของเดิม 2 จุด: 6908 พูด "หลอดใหญ่" 3 ครั้ง (22.3 / 23.4 / 24.6 วิ) แต่บทมี 2 วลี ซับจึงช้ากว่าเสียง ~1.1 วิ ในช่วง 22.3–25.8 วิ
→ เพิ่มวลี (29 → 30) · และซับคลิปพูดซ้อนกันเป็นสองบรรทัด 4 จุด (6907: 3 คู่, 6908: 1 คู่, 0.01–0.63 วิ) เพราะ anchor ของคำ "เนี่ย" ที่พูดยาวทับกับคำซ้ำจากอีก pass ของ ASR
→ `word_times` ตัดท้ายคำที่ได้ยินไม่ให้ทับคำถัดไป, `_readable_word_cues` ไม่ให้ cue ซ้อนกัน, และ verify ล้มเมื่อพบ cue ซ้อน · หลังแก้: ซับไม่ซ้อนทุก export
และผลลัพธ์ตรงตำแหน่ง sample กับต้นฉบับ (0.00 ms; `afftdn` ของ FFmpeg 9 จริง ๆ ส่งเสียงออกช้า 25 ms — รอบนี้ชดเชยในทางเดินสำรองด้วย) → ใส่เป็นค่าเริ่มต้นของคลิปพูด (`--speech-denoise auto`) แล้ว render ซ้ำ 3 คลิปพูด
(0 API): พื้นเสียง `6907 -57 → -74 dBFS (-17 dB) · 6908 -55 → -72 dBFS (-17 dB) · 6909 -47 → -81 dBFS (-34 dB)` · ยังไม่มี expander/gate เพิ่ม — DeepFilterNet3 จัดการช่วงเงียบได้พอแล้ว (เหลือเสียงสั้น 50 ms 2–3 จุดต่อคลิป)

**ลำดับเหตุการณ์ / บทเรียน (ทุกข้อกลายเป็นโค้ดหรือกฎ):**

| เหตุการณ์ | สิ่งที่พบ | สิ่งที่ทำ |
| :--- | :--- | :--- |
| smoke test คลิปพูด | FFmpeg 9.0.1 ไม่รับ `-filter_complex_script` ทุกครั้งที่ตัดเงียบจริง (รอบก่อนไม่เคยตัดจึงไม่เห็น) | `filter_complex_args()` (กราฟสั้นส่ง inline, ยาวใช้ `-/filter_complex`) + test |
| render จริงรอบ 1–2 | access violation ใน Haar cascade ของ OpenCV หลัง PyTorch ปิดโปรแกรมเงียบ ๆ — ย้าย VAD ไปโปรเซสลูกอย่างเดียวไม่หาย | หาหน้าในโปรเซสลูก (`cover/detection.py --faces`); VAD อยู่ในโปรเซสลูกเช่นกัน (onnxruntime ไม่ปนกับ PyTorch) |
| ตัดเดดแอร์ | วิดีโอถูกลูปซ้ำ (mux เห็นเสียงยาวกว่าภาพ 0.3 วิ เพราะ tail pad) | `tail_pad_sec=0` — ช่วงท้ายมี `TAIL` 0.45 อยู่แล้ว |
| ซับรอบ 1–3 | เวลาซับเพี้ยนเมื่อมีคำซ้ำในบท และ ASR ของแทร็กที่ตัดแล้วไม่รู้จักคำที่ถูกตัด | ASR บน**ต้นฉบับ** 4 ชุดหน้าต่าง + 4 ชุดจากแทร็กที่ตัดแล้ว, จับคู่คำต่อคำด้วย DP monotonic (`word_align.py`), `_TimeMap.set_tokens` |
| ASR ใน driver | `-v banner` ทำให้ ffmpeg ไม่สร้างไฟล์ 16 kHz แต่ pipeline อ่านไฟล์ชั่วคราวเก่าที่ชื่อเดิม (ปิดบังความผิดพลาด) | `mkstemp` ชื่อไม่ซ้ำ + `-hide_banner` + ตรวจ rc; โมเดล Whisper โหลดและถูกเรียกบนเธรดเดียว |
| verify คลิปพูด FAIL หลอก ๆ | ASR ของ mix ที่มี BGM ไม่น่าเชื่อ, ข้อความซับที่ซ้ำกันถูกจับคู่ผิดใบ, เวลาท้าย cue เป็นดุลยพินิจ | อ้างอิง = ASR ของแทร็กเสียงพูดที่ตัดแล้ว, เทียบจุด**เริ่ม**ของ cue ที่ได้ยินครบทุกคำ, จับคู่แบบลิสต์, tolerance 1.0 วิ (กรณีที่เหลือ > 0.6 วิ คือ ASR อ้างอิงผิดเอง — ตรวจกับทรานสคริปต์ของหน้าต่างเจาะจงแล้ว) |
| ภาพกลางคืน | luma 83 ต่ำกว่าเป้า 132 เพราะดันแล้วพิกเซลแตกเกินงบ | `final_target = min(132, mean × 1.5)` และนับพิกเซลที่แตกใหม่เฉพาะที่ต่ำกว่า 235 (หลอดไฟ/ไฮไลต์ไม่ใช่รายละเอียด) → คลิปที่มืดได้ 119–132 |
| ซับ | ซับหายช่วงหยุดหายใจ 0.3–0.9 วิ และ cue สั้น 0.34–0.41 วิ; รอบถัดมา cue ของคลิป TTS สั้น 0.16–0.18 วิ ("สวย ๆ เนี่ย" ถูกพูดใน 0.24 วิ) | ท้ายคำค้างถึงคำถัดไป (ห่าง ≤ 1 วิ) หรือค้าง 0.25 วิ; `MIN_WORD_CUE` 0.50 วิ — ยืดเข้าช่วงเงียบข้าง ๆ แล้วยืมจาก cue ข้าง ๆ ที่ยาวพอ |
| dry-run b-roll | ปกถูกต้อง (ปกล่าง ×0.72 ไม่บังหลอด), fx ขึ้นครบ, ภาพสว่างขึ้นจากต้นฉบับ | `--dry-voice` กับเสียงของ batch ก่อน (38.75 / 33.12 วิ) — ซับใน dry-run ไม่ตรงบทเป็นปกติ เพราะเสียงไม่ใช่ของคลิปนี้ |
| render จริง b-roll | ป้าย callout เลื่อนไป 1.5–1.9 วิ จากเสียงจริง (วางแผนที่ 10.8 ตัวอักษร/วิ), ป้ายใบแรกโดนปกบัง | จับเวลาป้ายใหม่จาก SRT จริง (ยึดวลีที่ป้ายพูดถึง − 0.15 วิ), ป้ายแรกเริ่ม ≥ 3.2 วิ → `--reuse-voice --force` (0 API) |
| 6911 take แรก | 12.5 ตัวอักษร/วิ (style เดิมสั่ง "Speak briskly") ผ่านเกณฑ์แต่ติด `rushed take` | ตัดบท 381 → 346 ตัวอักษร + `tts_style` ช้าลง → take ใหม่ 9.1 ตัวอักษร/วิ 38.1 วิ → pipeline `voice_plus_video_fit` ×1.12 / วิดีโอ 0.94× (แบบเดียวกับ 6888/6901 รอบก่อน) |
| verify รอบสอง (หลังตัดเสียง) | ข้ออ้างอิงคือ ASR ของแทร็กที่ตัดเสียงแล้ว — ชัดขึ้นจนเห็นว่า 6908 พูด "หลอดใหญ่" 3 ครั้งแต่บทมี 2 วลี จึง FAIL ที่ 1.14 วิ | เพิ่มวลีให้ครบ (29 → 30) แล้ว render ซ้ำ (0 API) |
| ตรวจ SRT ทุก export | ซับคลิปพูดซ้อนกัน 4 จุด (สองบรรทัดบนจอพร้อมกัน 0.01–0.63 วิ): anchor ของคำที่พูดยาวทับกับคำซ้ำจากอีก pass | `word_times` ตัดท้ายคำที่ได้ยินไม่ให้ทับคำถัดไป · `_readable_word_cues` ไม่ให้ cue ซ้อน · verify ล้มเมื่อ cue ซ้อน + test |

**กฎที่เพิ่มจากรอบนี้:** §5.3c (แยกคลิปพูด/ไม่พูดก่อนเขียน content) · คีย์ `audio` ใน schema (§7.2 / §15.1) · ป้ายของคลิป TTS จับเวลาใหม่จาก SRT จริงเสมอก่อนส่งมอบ
· ทุก cue ≥ 0.50 วิ · ทรานซิชัน `zoom` บนคลิปที่มีไฟสว่างให้เฟรมแฟลช 1 เฟรมต่อจุดตัด (by design — ถ้าไม่ชอบใช้ `--reuse-voice --force --extra=--transition --extra=fade`)

### 12.7 บันทึกจริงของรอบ 2026-11-29 (เย็น) — batch `sabu` (คลิปเดียว 4K 15.7 วิ · น้ำจิ้มข้นสุกี้ยกี้ เพียวฟู้ดส์ · เซนเซอร์ QR)

**งานที่ได้รับ:** "ต่อไปทำอันนี้ input\sjza88\sabu" (ชื่อโฟลเดอร์ไม่ใช่ชื่อสินค้า — อ่านฉลากจากครอปเต็มความละเอียด: ซองหน้าคือ
"น้ำจิ้มข้น สุกี้ยกี้" แถบล่าง "ซอสจิ้มงาหอม สูตรปรุงแต่งรสชาติกลมกล่อม / Sesame flavoured Dipping Sauce", ซองหลังคือ "น้ำซุปข้น สุกี้ยกี้")

**วัตถุดิบ:** `input/sjza88/sabu/VID_20261129_140730.mp4` — HEVC 3840x2160 (rotation −90), 25 fps, 15.74 วิ: b-roll ในครัว ตักเนื้อด้วยตะเกียบจิ้มในชามซอสงา
ไม่มีเสียงพูด (Silero VAD 0.0 วิ; Whisper สร้างคำหลอน "ที่สุด" ซ้ำ ๆ จากเสียง ambient) → TTS · ฉากหลังเป็นของเพียวฟู้ดส์ด้วยกัน (ซองแดง中式) กับขวดที่ไม่มีโลโก้
· **QR code** "ติดต่อเรา @Purefoods" ที่มุมล่างซ้ายของซองหน้า โผล่ 3 ช่วงของต้นฉบับ (1.9–4.8, 10.9–13.8, 14.0–15.74 วิ) ส่วนใหญ่หลบขอบเฟรมซ้าย

**content:** `output/sabu/content.json` — 14 วลี 181 ตัวอักษร (หน้าต่าง 170–185), `quality_noir_marquee` / `flip_in` / `hormozi_pill`, whip, `appetizing_warm`,
ปกล่าง ×0.78 (ชื่อสินค้าทั้งสองซองอยู่หนึ่งในห้าบนของเฟรม), ป้าย 4 ใบจับเวลาจาก SRT จริง, fx 3 event ตามวัตถุ (`seed_at` บนต้นฉบับ), `--zoom-max 1.9 --exposure auto`

**ค่าใช้จ่าย:** TTS 1 ครั้ง (take เดียว: 14.52 วิ 12.5 ตัวอักษร/วิ similarity 0.884) · Gemini text 0 · render ซ้ำ 2 ครั้ง 0 API

**ผล (Reel 1080x1920 16.5 วิ ที่ `output/Real/00007/` — verify PASS, `tts_only_qr_audit.py` PASS 35 เฟรมที่เห็น QR ชัด 0 เฟรมที่ไม่ถูกปิด, fx 3/3, ซับ 14/14, sync ≤ 0.33 วิ):**

| STEM | สินค้า | ปก / อนิเมชัน / ซับ | ทรานซิชัน / โทน | ปก | ซับ | ยาว | เสียง | fx | แสง out/src |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| VID_20261129_140730 | น้ำจิ้มข้นสุกี้ยกี้ เพียวฟู้ดส์ | `quality_noir_marquee ×0.78` / `flip_in` / `hormozi_pill` | whip / `appetizing_warm` | ปก ล่าง ×0.78 | 14/14 | 16.5 s | 14.52 s ×1.04 · sim 0.880 · วิดีโอ 1.10× | 3/3 | 132.3/129.5 brighten |

**ต้องให้ผู้ใช้ฟังยืนยันเอง:** คำออกเสียง "น้ำจิ้มข้นสุกี้ยกี้", "เพียวฟู้ดส์", "กลมกล่อม" (ASR อ่านเป็น นำจิ้มคน / เพียวฟูด / กร่มกร่อม) · บทพูดเร็ว (12.5 ตัวอักษร/วิ)
เพราะคลิปสั้น · ข้อความที่ไม่ได้อ่านจากฉลาก: "หอมงา", "ปรุงรสแต่งแล้ว" (ฉลากบอก "สูตรปรุงแต่งรสชาติกลมกล่อม"), "เนื้อสุกพอดี" · วิดีโอถูกเร่ง 1.10× ให้พอดีเสียง

**บทเรียน (ทุกข้อกลายเป็นกฎ/เครื่องมือ):**

| เหตุการณ์ | สิ่งที่พบ | สิ่งที่ทำ |
| :--- | :--- | :--- |
| หาตำแหน่ง QR | OpenCV `QRCodeDetector` ไม่เจอเลยบนคลิปจริง (ช่องเชิงมุม + โดนขอบตัด) ให้กล่องหลอก | อ่านจากเฟรมซูมพร้อมกริด (`zoom_grid.py` ใน %TEMP%) และแผ่น strip ริมซ้ายตามเวลา (`strip_sheet.py`) |
| seed รอบแรก | อ่านกล่องจากเฟรม **ผลลัพธ์** โดยไม่รู้ตัว — seed ของ `censor` ใช้**เวลาและพิกัดของต้นฉบับ** (tracker + audit ทำงานบน source แล้ว map ผ่านตารางช็อต) | เริ่ม audit ก่อนแล้วพบ; อ่านใหม่บน source (2160x3840) ด้วย `tts_only_seed.py --input <ต้นฉบับ>` |
| audit รอบ 1 | 4 seed ครอบ 2 ช่วงกว้าง แต่ audit พบช่วงที่ 3 (ต้นฉบับ 11.3–11.8 วิ QR โผล่ริมซ้าย ~ครึ่ง) + false positive บนเนื้อซอส (score 0.56–0.60) | เพิ่ม seed ที่ 11.5 → false positive หายไปเอง (template ของ seed ที่ใกล้กว่าเฉพาะเจาะจงกว่า) → PASS โดยไม่ต้อง render |
| ช่วงท้ายของช่วงที่ 3 | QR หลบขอบช้า ๆ ถึง 13.8 วิ (เหลือเศษเล็ก ๆ ที่มุม) | ขยาย `until` 12.6 → 13.8: track ยาว 18 → 30 sample, สติ๊กเกอร์ตามไปจนหมด (สติ๊กเกอร์รวม 7.1 วิ) |
| คลิปสั้น 15.7 วิ | บทต้องอยู่ 170–185 ตัวอักษร → ตัดจาก 194 เหลือ 181 (วลี 4 token "จิ้มได้เลยทันที" และ "หอมมันทุกคำ" ไม่เข้ากฎ) | `tts_only_check.py` วน 3 รอบจน hard=0; take 12.5 ตัวอักษร/วิ ผ่านเกณฑ์ (similarity 0.88) วิดีโอเร่ง 1.10× |

**รอบสองของโฟลเดอร์เดียวกัน (คลิปถูกแทนที่ด้วยไฟล์ใหม่ → batch `sabu2`, Reel ที่ `output/Real/00008/`):** `VID_20261129_135700.mp4` — 4K 16.9 วิ b-roll
ถือซอง **ซุปภาเจียบเนื้อ since 1993** (ป้ายแดง "ซอสสุกี้ยกี้", แถบล่าง "ซอสเสบชาบูข้นข้นสูตรเดิม สูตรดั้งเดิม") โชว์หน้าหม้อสุกี้ยกี้บนโต๊ะ ไม่มีเสียงพูด ไม่พบ QR/เบอร์โทร
(ฉากหลังเป็นซองเพียวฟู้ดส์ด้วยกัน ขวดน้ำปลา และถุงผ้าแดงไม่มีโลโก้ที่อ่านได้) · content: 15 วลี 188 ตัวอักษร, `charcoal_mono` / `slide_up` / `word_bounce`,
fade, `clean_beauty`, ปก**บน** ×0.78 (หม้ออยู่กลางภาพตอนเปิด), ป้าย 4 ใบ, fx 3 event ตามวัตถุ · **TTS 1 ครั้ง** (take เดียว 15.14 วิ 12.4 ตัวอักษร/วิ
similarity 0.902, วิดีโอเร่ง 1.12×) · verify PASS (ซับ 15/15, sync ≤ 0.02 วิ)

| STEM | สินค้า | ปก / อนิเมชัน / ซับ | ทรานซิชัน / โทน | ปก | ซับ | ยาว | เสียง | fx | แสง out/src |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| VID_20261129_135700 | ซุปภาเจียบเนื้อ since 1993 เพียวฟู้ดส์ | `charcoal_mono ×0.78` / `slide_up` / `word_bounce` | fade / `clean_beauty` | ปก บน ×0.78 | 15/15 | 17.2 s | 15.14 s ×1.04 · sim 0.918 · วิดีโอ 1.12× | 4/3 | 132.3/124.9 tone_down |

**ต้องให้ผู้ใช้ฟังยืนยันเอง:** "ซุปภาเจียบเนื้อ" (ASR: ซุปผ่าเจียบเนื้อ), "เพียวฟู้ดส์" · ข้อความที่ไม่ได้อ่านจากฉลาก: "หอมหวานกลมกล่อม", "อร่อยเหมือนร้าน",
"เนื้อสดบาง ๆ" (เป็นเนื้อที่วางบนโต๊ะ) · ปี 1993 อยู่ในปกและป้ายเท่านั้น ไม่ได้พูด

| เหตุการณ์ | สิ่งที่พบ | สิ่งที่ทำ |
| :--- | :--- | :--- |
| check | "ตั้งแต่ปี 1993" ทำให้ตัวตัดวลีแยกตัวเลขออกเป็นวลีของตัวเอง แล้ว cue เพี้ยนตั้งแต่ตรงนั้น (MIXED 7 cue) | ไม่ใส่ตัวเลขในวลีที่พูด — ปีอยู่ในปก/ป้ายพอ → "ตำรับเดิมมายาวนาน" |
| verify FAIL หลอก ๆ | `darker than its exposure target: 112 vs 132` ทั้งที่ภาพจริงสว่างพอ (128 เฉลี่ย 14 วิแรก): การวัด luma ของผลลัพธ์สุ่ม 16 เฟรมทั้งไฟล์ **รวมเอนด์การ์ด** (ภาพเบลอมืด ~78) ไปด้วย — คลิปก่อนหน้าไม่พบเพราะพื้นหลังเอนด์การ์ดสว่าง | `source_luma(..., until=)` + verify วัดเฉพาะช่วงภาพยาว = ความยาว − `end_card.duration_seconds` |
| ระหว่างตามหาสาเหตุ | ด้วยความสงสัยว่าโทนสี `clean_beauty` คิดผิด: ตัวคูณของโทนสีเคยวัดจากเฟรมเทากลางแบน ๆ (1.125) ไม่ใช่จากคลิปจริง | `auto_exposure_filter` วัดตัวคูณจากเฟรมของคลิปเองผ่านชุดฟิลเตอร์โทนสี (`measured_look_factor`, รายงาน `look_factor_from: clip`) และไม่ใช้แคชเก่า — บนคลิปนี้ได้ 1.144 ใกล้เคียงกัน แต่ถูกหลักการกว่า + test |

**กฎที่เน้นจากรอบนี้:** seed ของ censor/FX อ่านจากเฟรมต้นฉบับเสมอ · `tts_only_qr_audit.py` รันได้ทันทีหลังเขียน seed (ไม่ต้อง render) จึงวน seed → audit ให้ PASS ก่อน แล้วค่อย render ครั้งเดียว

### 12.8 บันทึกรอบ 2026-12-01 / 2026-12-02 (`nntv`: `dip` × 9, `gai` × 12, `stek` × 6, `nga` × 5)

ชุดงานผลิตจริง 32 คลิป (4K b-roll สินค้าเพียวฟู้ดส์ 4 กลุ่ม) ที่ยกระดับมาตรฐานของ workflow ทั้งหมดในเอกสารนี้:

| Batch | โฟลเดอร์ต้นฉบับ | จำนวนคลิป | สินค้าหลัก | TTS ที่ใช้ | ผล QA / QR Audit | ปลายทางส่งมอบ (SHA-256 ตรง 100%) |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- |
| `nntv_dip` | `input/nntv/dip` | 9 | ชีสโตะดิป (ออริจินัล / พิซซ่า / ข้าวโพด / ออริจินัลชีส) | 9 (0 Gemini text) | `verify --asr` PASS · QR audit PASS | `C:\Users\sj88888888\Videos\For bot\dip` |
| `nntv_gai` | `input/nntv/gai` | 12 | ซอสเคลือบไก่ (กระเทียม / เผ็ด / เผ็ดคูณสอง / ฮอตแอนด์สไปซี่ / กิมจิ / บาร์บีคิว) | 12 (0 Gemini text) | `verify --asr` PASS · QR audit PASS | `C:\Users\sj88888888\Videos\For bot\gai` |
| `nntv_stek` | `input/nntv/stek` | 6 | ซอสหมักเนื้อนุ่ม / ซอสสเต๊กพริกไทยดำ / ซอสพริกไทยดำ (MVI_6943–6949) | 7 (ซ่อม 1 คลิป rushed take, 0 Gemini text) | `verify --asr` PASS 6/6 · QR audit PASS 6/6 (`UNCOVERED: 0`) | `C:\Users\sj88888888\Videos\For bot\stek` |
| `nntv_nga` | `input/nntv/nga` | 5 | น้ำจิ้มสุกี้ชาบูงาคั่ว เพียวฟู้ดส์ (VID_20261129_134937–142018 + MVI_6942) | 5 (0 Gemini text) | `verify --asr` PASS 5/5 · QR audit PASS 4/4 (`UNCOVERED: 0`) | `output/Real/00053`–`00057` |

**บทเรียนสำคัญที่กลายเป็นกฎถาวรของเอกสารนี้ (2026-12-02):**

1. **Dark Frame-0 Exposure Fix (0 API):** คลิป `MVI_6946` (ซองสีดำ close-up เฟรม 0 มืดมาก) เคยฟ้อง `darker than its exposure target` เพราะ `source_luma` ใช้ `-skip_frame nokey` ทำให้เฟรม 0 ถูกถ่วงน้ำหนักมากเมื่อมี `--transition fade` — แก้ได้ 2 วิธีแบบ 0 API: (ก) เปลี่ยนปกเป็น `quality_cloud_postcard` + `--cover-scale 0.72` + `--text-anim none` (ไม่หักคะแนนจาก fade เปิด), หรือ (ข) ใช้ `--cut-mode smart --seg-min 4.5 --seg-max 6.0 --transition cut` (**ห้าม**ใช้ `--cut-mode keep` เพราะมี keyframe น้อยกว่า)
2. **QR ใต้เทปขุ่น (Frosted Matte Tape) + Line `@Purefoods`:** ใน `nntv/nga` ป้าย QR และ Line `@Purefoods` บนซองถูกแปะเทปขุ่นทับไว้ ทำให้บางเฟรมมีคอนทราสต์ต่ำและ template ขนาดเล็กไปจับขอบชาม/ตะเกียบ — แก้ด้วยการใช้ **1 seed ใหญ่ใกล้ซอง** ครอบทั้งแผ่นเทปขุ่น + `@Purefoods` + กรอบ QR โดยเว้นขอบชามขาว/ตะเกียบ/หูหม้อ แล้วรัน `tts_only_qr_audit.py` ล่วงหน้าจน `UNCOVERED: 0` ก่อน render
3. **VAD + Whisper Triage พร้อมกันตั้งแต่ต้น:** แยกให้ออกระหว่างเสียงพรีเซนเตอร์จริง vs เสียงคนคุยรอบฉาก (เช่น ใน `nntv/nga` มีเสียงคุยหลังกล้อง + อาการหลอนของ Whisper `"ที่สุดที่สุด..."` บนเสียงหม้อเดือด) → คลิปเหล่านั้นเป็น **b-roll ใช้ TTS** ไม่ใช่ `"audio": "speech"`
4. **พื้นที่ดิสก์ C: และ PowerShell 5.1:** คลิป 4K หลายคลิปใช้ไฟล์ชั่วคราวใน `%TEMP%` หลาย GB → ตั้ง `$env:TEMP = 'D:\autocute_tmp'; $env:TMP = 'D:\autocute_tmp'` เสมอก่อนรัน และใช้ `; if ($LASTEXITCODE -eq 0) { ... }` แทน `&&` ใน PowerShell 5.1

---

## 13. แก้ไขโดยไม่ใช้ TTS

เมื่อไรก็ตามที่ **บทพากย์ไม่เปลี่ยน** ห้ามเจนเสียงใหม่ — ใช้ take ที่แคชไว้:

```powershell
# เปลี่ยนทรานซิชัน / ปก / สไตล์ซับ / โลก ฯลฯ (ธงท้ายสุดชนะ เหมือน CLI) — 0 API
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json `
  --out output/<batch> --reuse-voice --force --extra=--transition --extra=whip <STEM>

# แก้ปก / ป้าย / กรอบสินค้า / คำแปล EN ใน content.json โดยบทพากย์เดิม — 0 API
py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_render.py --content output/<batch>/content.json `
  --out output/<batch> --reuse-voice --force <STEM>
```

`--reuse-voice` จะใช้ `output/<batch>/<STEM>/.cache/<STEM>/voice_raw.wav` เฉพาะเมื่อบทพากย์และ `tts_style` เดิมกับที่อยู่ในแคช
(หลังเจนเสียงสำเร็จ driver บันทึก `tts_take.json` ไว้ข้าง `voice_raw.wav` ทันที จึง reuse เสียงได้แม้ render ล้มกลางทางก่อนมี `state.json`; render ที่เก่ากว่าใช้ `state.json` แทน)
**ถ้าบทเปลี่ยนแม้แต่คำเดียว driver จะเจนเสียงใหม่เอง (ใช้ 1 TTS)** พร้อมพิมพ์เหตุผลใน log
หมายเหตุ: ธงที่ขึ้นต้นด้วย `--` ต้องส่งผ่าน `--extra=--ชื่อธง` (ใช้เครื่องหมาย `=`) ไม่งั้น argparse จะ error

> กรณีที่ต้องเจนใหม่: แก้คำในบท → render ปกติ (ไม่ใส่ `--reuse-voice`) · take เดิมพากย์เร่ง/เอื้อน → ใส่ `tts_style` แล้ว `--force` เฉพาะคลิปนั้น
> overlay อย่างเดียว (ปก/ป้าย/ซับ) ยังใช้ `restyle` / `patch` Tier 0 ของ CLI ได้ตามเดิม (0 API) — ดู `SKILL.md`

---

## 14. Troubleshooting

| อาการ | สาเหตุ | วิธีแก้ |
| :--- | :--- | :--- |
| `content file problems: …` | JSON ผิด schema | แก้ตามข้อความ เทียบกับ `references/tts_only_example.content.json` |
| `HARD: … cue(s) split a phrase` | วลีไม่เข้ากฎ chunker | แก้วลีตาม §7.1 แล้วรัน check ใหม่ (0 API) |
| `[tts] … HTTP 429 … limit: 10 requests per day` | คีย์สล็อตนั้นโควต้าหมด | ปกติ — `ApiKeyRing` ข้ามไปสล็อตถัดไปเอง ถ้าหมดทุกสล็อตให้ผู้ใช้เพิ่มคีย์ใน `.env` |
| `warn: voice sped up to x1.1x` | บทยาวกว่าคลิป | ยอมรับได้ (เสียงเร็วขึ้นนิด) หรือตัดวลีแล้ว render ใหม่ (1 TTS) |
| similarity ต่ำ / transcript ไม่ครบ / `rushed take (> 12.5 chars/s)` | take เอื้อนหรือเร่งเกิน | ใส่ `tts_style` (อังกฤษ: ช้าลง ออกเสียงชื่อสินค้าชัด) แล้ว `--force` เฉพาะคลิปนั้น (1 TTS) |
| similarity ต่ำมาก (~0.4) แต่ transcript มีครบทุกวลี (render ที่ทำก่อนแก้โค้ด) | เกจวัดเพี้ยนกับข้อความไทยยาว (`difflib autojunk`) — **แก้แล้ว 2026-11-27** | ไม่ต้องเจนเสียงใหม่: `--reuse-voice --force` แล้ว verify ซ้ำ (0 API) — รายละเอียด §2.13 ของ `docs/TROUBLESHOOTING.md` |
| `sfx kinds not in the engine: […]` จาก check | ใส่ชนิดเสียงที่ไม่มีจริงในบล็อก `sfx` | ใช้ชนิดที่มี: `pop whoosh whoosh_out impact_sub riser ding_cta swish boing zip boom ding` |
| เสียงเอฟเฟกต์ดัง/เบาไป หรืออยากยิงเสียงตรงคำอื่น | รสนิยม | แก้ `--sfx-volume` หรือบล็อก `sfx` ใน content แล้ว `--reuse-voice --force` (0 API) |
| คลิปมืดกว่าต้นฉบับ | `vignette` ในโทนสี (`film_moody` ≈ −25%, `appetizing_warm` ≈ −10%, `viral_vivid` ≈ −12% (วัดบนเฟรมเทากลาง 1080x1920; สองโทนหลังลด vignette เป็น PI/8 เมื่อ 2026-11-28 — ก่อนลดจะ −17% / −15%; `standard`/`tech_punch` ≈ 0, `clean_beauty` +13%, `teal_orange` ≈ +1–3%)) | เปลี่ยน `--look` หรือปรับตัวเลขใน `COLOR_LOOK_PRESETS` แล้ว `--reuse-voice --force` (0 API) — ตั้งแต่ 2026-11-28 ใส่ `--exposure auto` ทุกคลิป จึงชดเชยความมืดของโทนสีให้อัตโนมัติ |
| เอฟเฟกต์ (`fx`) ตกนอกตัวสินค้า | กรอบ `box` ไม่ตรงตำแหน่งวัตถุในคลิปที่ตัด/ซูมแล้ว หรือวัตถุขยับระหว่างจังหวะ | ดู `output/_frames/verify/<STEM>_fx.jpg` แก้ `box` และใส่ `box_end` ให้ตามวัตถุ แล้ว render ซ้ำ `--reuse-voice --force` (0 API) |
| สติ๊กเกอร์เซนเซอร์เยื้องไปครึ่งตัว / หน้ายิ้มไม่ตรงตัวสติ๊กเกอร์ | drawing `\p1` ของ libass ยึด bounding box ของตัวเองเมื่อใช้ `\an5` — **แก้แล้ว 2026-11-28** (ทุกเลเยอร์ยึด `\an7`) | render ซ้ำด้วยโค้ดใหม่ `--reuse-voice --force` (0 API) แล้วดู `<STEM>_censor.jpg` |
| สติ๊กเกอร์ไปตามนิ้ว/โต๊ะ หรือ QR โผล่ | กรอบ seed อ่านคลาดจากภาพย่อ (0.05–0.08 ขอบจอ) · template ไปตรงพื้นหลังขาวริมขอบเฟรม (**แก้แล้ว**: ห้ามล้นขอบ + กันหน้าต่างแบน ๆ) · ป้ายถูกนิ้วบัง/เบลอนาน | วาดกรอบ seed ลงเฟรมซูมเพื่อตรวจ (§5.3b) ใช้กรอบป้ายทั้งป้าย · ช่วงที่ป้ายหายให้ seed ที่สอง + `since`/`until` · ตรวจ `censor Ns` เทียบความยาวคลิป |
| render ค้างที่ `Aligning words with Whisper` นานผิดปกติ | การเรียก GPU ค้าง (พบครั้งเดียว รอบ 2026-11-28 — replay ปกติ) | **แก้โค้ดแล้ว**: `transcribe()` มีเดดไลน์ 240 วิ คลิปนั้นล้มแล้ว batch เดินต่อ → `tts_only_render.py --reuse-voice --force <STEM>` (0 API) |
| ปกเปิดทับชื่อสินค้าบนซอง / ทับหน้าคน | คลิปที่มีพรีเซนเตอร์: หน้าอยู่บน ชื่อสินค้ากลางซอง → layout `auto` วางกลางจอ; close-up ปกเต็มขนาด (23% ของความสูง) ยังบังชื่อที่อยู่กลางจอ | `--cover-position bottom`; ถ้าชื่อสินค้าอยู่กลางจอเพิ่ม `--cover-scale 0.72–0.78` แล้วดูช่อง t=0.3/1.2 ใน `_moments.jpg` |
| สติ๊กเกอร์เซนเซอร์ชิดขอบเฟรมแล้วเผย QR | ป้ายแกว่งไปริมเฟรม ตำแหน่งที่ map ได้เลยขอบออกไป | **แก้โค้ดแล้ว** (จุดกึ่งกลางสติ๊กเกอร์อยู่ในเฟรมอย่างน้อย 80% ของครึ่งขนาด) · ตรวจด้วย `tts_only_qr_audit.py` + `_censor.jpg` |
| `subtitle off by 3s` ที่ cue สุดท้าย | Whisper สร้างคำจากเพลงของ end card แล้วถูกต่อท้าย cue — **แก้โค้ดแล้ว** (เทียบเฉพาะ anchor ก่อนจบเสียงพากย์) | verify ซ้ำด้วยสคริปต์ใหม่ |
| คลิปพูดเอง: ซับเหลื่อม / กองรวมจุดเดียว / หาย (`cues N/M`) | ถอดเสียงรอบเดียวบนแทร็กที่ตัดแล้ว: ช่วงที่ Whisper ฟังพลาดทำให้จับคู่คำผิดตำแหน่ง (ซ้ำคำในบท ถูกจับคู่กับคำซ้ำอีกตัว) | **แก้โค้ดแล้ว**: ถอด 4 หน้าต่าง × 2 แทร็ก แล้วจับคู่คำด้วย DP (§15.5) → render ซ้ำ (0 API) |
| render ล้มด้วย `Segmentation fault` หลัง `Aligning words with Whisper` | OpenCV Haar (หาหน้า) ในโปรเซสที่เพิ่งรัน PyTorch ทับกัน | **แก้โค้ดแล้ว**: หาหน้าในโปรเซสลูก + Whisper รันบนเธรดเดียว |
| คลิปกลางคืน/โพลย์มืดยังมืดแม้ใส่ `--exposure auto` | เป้าเดิมดันขึ้น 132 เสมอ และนับพิกเซลหลอดไฟ (≥235) เป็นไฮไลต์แตก จึงลด gamma | **แก้แล้ว**: ยกตามสัดส่วน ×1.5 (ไม่เกิน 132) และไม่นับ plateau ใกล้ขาวเป็นรายละเอียดที่หาย |
| `darker than its exposure target` จาก verify / ภาพมืดกว่าต้นฉบับ | ไม่ได้ใส่ `--exposure auto` หรือ render ด้วยโค้ดก่อนแก้ | ใส่ `--exposure auto` ใน `args` แล้ว render ซ้ำ `--reuse-voice --force` (0 API) · ดู `branding.exposure` ใน manifest |
| `fx N/M` น้อยกว่าที่ใส่ (event ที่มี `seed_at`) | วลีของ `at` ไม่อยู่ใน cue หรือช่วงเวลา event ไม่มีวัตถุอยู่ในภาพ ≥ 3 ตัวอย่าง | ดู `<STEM>_fx.jpg`; แก้วลี/เวลา แล้ว render ซ้ำ (0 API) |
| `fx[i]: unknown kind` / `'at' phrase … is not in the voice-over script` จาก check | ชนิดหรือวลีในบล็อก `fx` ไม่ตรง | ชนิดที่มี: `sparkle shine flame`; `at` ต้องเป็นวลีที่อยู่ในบทพากย์ (หรือใช้ `start` เป็นวินาที) |
| render ล้มหลังเจนเสียง เช่น `ดึงเฟรมท้ายสำหรับ CTA End-Card ไม่สำเร็จ` | บั๊กเดิมของ end card: หาเฟรมท้ายโดยอิงความยาวรวมของไฟล์ ทั้งที่เสียงยาวกว่าภาพ — **แก้แล้ว 2026-11-27** (หาจากความยาว stream วิดีโอ) | รันใหม่ด้วย `tts_only_render.py --reuse-voice` (เสียงเดิมอยู่ใน `tts_take.json`, 0 API) |
| `GeminiTextBlocked: …` | มี path ในโค้ดพยายามเรียก Gemini text/vision | ดีแล้ว — บล็อกสำเร็จ ตรวจว่า content ไม่ได้สั่งอะไรที่ต้องใช้ Gemini (เช่น มีคำผิดกฎ compliance ทำให้ต้อง rewrite) |
| คลิปถูกข้ามตอน render (`already rendered with qa.passed`) | มี `manifest.json` ผ่านอยู่แล้ว | ตั้งใจให้เป็นเช่นนั้น หรือใส่ `--force` |
| `--extra --transition` ขึ้น `error: argument --extra: expected one argument` | ธงที่ขึ้นต้นด้วย `--` ถูก argparse กิน | ใช้ `--extra=--transition --extra=whip` |
| ทรานซิชัน `zoom` มีเฟรมสีเรียบ 1–2 เฟรมต่อจุดตัด | xfade `zoomin` ของ FFmpeg เป็นแบบนี้ | เปลี่ยนเป็น `whip` ด้วย `--reuse-voice --extra=--transition --extra=whip` (0 API) |
| ตัวอักษรไทยในคอนโซลเป็นกล่อง/ยึกยัก | คอนโซลไม่ใช่ UTF-8 | รันด้วย `PYTHONUTF8=1` หรือดูไฟล์ log (script ตั้งค่า stdout เป็น UTF-8 ให้อยู่แล้ว) |
| ไม่มีไฟล์ `sheet_*.jpg` | ยังไม่ได้รัน `tts_only_frames.py` หรือระบุ `--input` ผิด | รันตาม §5.2 ใหม่ |
| โมเดล whisper-large ยังไม่อยู่ในแคช | ครั้งแรกของเครื่อง | driver จะดาวน์โหลดให้เองครั้งเดียว (ราว 1.6 GB) — ต้องต่อเน็ตเฉพาะครั้งนั้น |
| `darker than its exposure target` บนคลิปซองสีเข้ม / เฟรม 0 มืดมาก ทั้งที่ใส่ `--exposure auto` แล้ว | `source_luma` อ่านด้วย `-skip_frame nokey` จึงให้น้ำหนักเฟรม 0 สูงเมื่อเปิดด้วย `--transition fade` | แก้แบบ **0 API** (`--reuse-voice --force`): (1) ใช้ปก `quality_cloud_postcard` + `--cover-scale 0.72–0.78` + `--text-anim none`, หรือ (2) เปลี่ยนเป็น `--cut-mode smart --seg-min 4.5 --seg-max 6.0 --transition cut` (**ห้าม**ใช้ `--cut-mode keep`) |
| `tts_only_qr_audit.py` ฟ้อง `UNCOVERED` บนชาม/ตะเกียบ/ซอส (false positive) กับ QR ใต้เทปขุ่น | seed ขนาดเล็กบนเทปขุ่นมีคอนทราสต์ต่ำ ทำให้ template ไปจับวัตถุสีขาว/เทาอื่นในฉาก | รวมเป็น **1 seed ใหญ่ใกล้ซอง** ครอบทั้งแผ่นเทปขุ่น + `@Purefoods` + กรอบ QR โดยหลีกเลี่ยงขอบชามขาว/ตะเกียบ/หูหม้อ แล้วรัน `tts_only_qr_audit.py` ซ้ำจน `UNCOVERED: 0` (0 API) |
| สั่ง `--reuse-voice` แล้วคลิปถูกข้ามไม่ยอม render ใหม่ | คลิปมี `manifest.json` ที่ `qa.passed == true` อยู่แล้ว | ต้องใส่ **`--force --reuse-voice`** คู่กันเสมอเมื่อแก้ภาพ/ปก/censor ของคลิปที่เคยผ่านแล้ว (ยังใช้ 0 API) |
| `invalid choice: 'none'` จากธง `--transition` | ค่า `--transition` ที่รองรับคือ `cut`, `fade`, `whip`, `zoom` เท่านั้น (ไม่มี `none`) | ใช้ `--transition cut` แทน (ถ้าต้องการปิดอนิเมชันปกให้ใช้ `--text-anim none`) |
| PowerShell ฟ้อง `The token '&&' is not a valid statement separator` | Windows PowerShell 5.1 ไม่รองรับ `&&` | ใช้ `; if ($LASTEXITCODE -eq 0) { ... }` แทน |
| ไดรฟ์ `C:` เต็มระหว่าง render คลิป 4K | FFmpeg / Whisper / exposure cache เขียนไฟล์ชั่วคราวลง `%TEMP%` บน `C:` | ตั้ง `$env:TEMP = 'D:\autocute_tmp'; $env:TMP = 'D:\autocute_tmp'` ก่อนรัน และลบทิ้งหลังส่งมอบ |

---

## 15. ภาคผนวก

### 15.1 Schema ของไฟล์ content

```jsonc
{
  "_about": "คำอธิบาย batch",
  "batch": "ชื่อ batch",
  "chars_per_sec": 11.3,                                  // ใช้คำนวณ natural-fit window
  "extra_tokens": ["ซีฟู้ด", "เขยะ"],                     // คำศัพท์สินค้าให้ตัวตัดคำ
  "pronunciation": {"1993": "หนึ่งเก้าเก้าสาม"},          // ตัวเลข/อังกฤษในบท → คำอ่าน
  "common_args": ["--preset", "presets/spicy_review.json"], // (ไม่บังคับ) แทนธงร่วมเริ่มต้นของ driver ทั้งชุด
  "clips": {
    "VID_20261127_084203": {
      "input": "input/VID_20261127_084203.mp4",           // ค่าเริ่มต้น input/<STEM>.mp4
      "duration": 24.659,                                  // (ไม่บังคับ) ถ้าไม่ใส่จะ probe เอง
      "product": "น้ำจิ้มหมึกสุดซอสต์ เพียวฟู้ดส์",
      "end_card_sub": "น้ำจิ้มหมึกสุดซอสต์ เพียวฟู้ดส์",
      "phrases": [["ชาบูที่บ้าน", "Shabu at home"], ["จิ้มอะไรดี?", "what to dip in?"]],
      "cover_lines": ["น้ำจิ้มหมึกสุดซอสต์", "เพียวฟู้ดส์ สูตรนุ่ม", "จิ้มชาบู ปิ้งย่าง"],
      "callouts": [{"start": 3.3, "end": 7.3, "text": "สูตรนุ่ม รสซีฟู้ด"}],
      "product_boxes": [{"kind": "product", "label": "ซอง (ทั้งซอง)", "box": [0.03, 0.0, 0.97, 0.85]}],
      "censor": [{"at": 9.5, "box": [0.78, 0.46, 0.90, 0.54], "label": "qr"}],   // (เมื่อมี QR/เบอร์ที่ต้องปิด) กรอบป้ายทั้งป้าย ณ เวลา at + since/until ได้
      "social_pack": {
        "tiktok_caption": "…", "reels_caption": "…", "youtube_title": "…",
        "hashtags": ["#รีวิวซอส"], "pinned_comment_cta": "…"
      },
      "tts_style": "(ไม่บังคับ) ข้อความสั่งสไตล์พากย์เป็นอังกฤษ",
      "sfx": {"remap": {"pop": "zip"}, "on_phrase": {"สูตรเผ็ด X2": "boom"}, "extra": [[0.16, "swish"]]},   // (ไม่บังคับ) แผนเสียงเอฟเฟกต์
      "fx": [{"kind": "sparkle", "at": "ยกด้วยตะเกียบ", "dur": 1.3, "count": 8,
             "box": [0.30, 0.54, 0.70, 0.74], "box_end": [0.46, 0.58, 0.78, 0.76]}],   // (ไม่บังคับ) เอฟเฟกต์บนภาพ (seed_at = ตามวัตถุอัตโนมัติ)
      "args": ["--cover-style", "gold_editorial", "--text-anim", "zoom_pop", "--sub-anim", "slide_up",
               "--sub-style", "word_bounce", "--transition", "zoom", "--look", "appetizing_warm",
               "--zoom-max", "1.9", "--exposure", "auto"]                         // คลิป 4K: ซูมเต็มที่ + ปรับแสงอัตโนมัติ
    }
  }
}
```

ช่องที่ต้องมีทุกคลิป: `product`, `end_card_sub`, `phrases`, `cover_lines`, `callouts`, `product_boxes`, `social_pack` —
ขาดช่องใด script จะแจ้ง `content file problems` ทันที

### 15.2 กลไกของ driver (`tts_only_render.py`)

| จุดใน pipeline | ค่าเดิม | สิ่งที่ driver ทำ |
| :--- | :--- | :--- |
| ข้อมูลจาก Vision | Gemini ดูเฟรม → JSON | ข้าม: ใช้ `render --from-draft <STEM>_draft.json` ที่สร้างจาก content |
| `_call_gemini_generate` (5 โมดูล: `gemini_client`, `script_writer`, `compliance`, `translator`, `highlights`) | เรียก Gemini text | แทนด้วยฟังก์ชันที่ raise `GeminiTextBlocked` ทันที |
| `httpx.Client.post/get` | — | ปฏิเสธทุก URL `generativelanguage.googleapis.com/…` ที่ไม่ใช่ endpoint ของ TTS (Interactions API) |
| แปลซับ (`translate_cues_bilingual`) | Gemini 1 ครั้งต่อ output | `GlossTranslator`: หาตำแหน่ง cue ในบท → ใช้คำแปลของวลีที่ cue ครอบคลุม (วลีที่โดนตัดได้สัดส่วนคำตามสัดส่วนตัวอักษร) |
| ย่อบท (`tighten_script_to_fit`) | Gemini | คงบทเดิม (pipeline จะ fit ด้วยความเร็วเสียง/ภาพเอง) |
| จับเวลา (`anchors_from_audio`) | faster-whisper `small` | `openai/whisper-large-v3-turbo` ในเครื่องผ่าน transformers: timestamp ระดับวลี → แบ่งเป็นคำตามสัดส่วนตัวอักษร |
| เจนเสียง (`synthesize_tts_38`) | TTS 3.8 | คงเดิม + แคชในหน่วยความจำ (ข้อความเดิมซ้ำไม่เรียกซ้ำ) + รองรับ `--dry-voice` / `--reuse-voice` |
| ตัวตัดคำไทย (`lexicon._TOKENIZER`) | พจนานุกรมมาตรฐาน | สร้างใหม่โดยรวม `extra_tokens` ของ batch |

ธง CLI ที่ driver ส่งให้ `render` (ค่าเริ่มต้น):
`--preset presets/spicy_review.json --platform tiktok --audio-master tiktok_punch --bgm-mood cooking --sfx --compliance tiktok_shop --auto-safe-rewrite
--highlight-keywords auto --bilingual-sub en --export-matrix tiktok,reels,clean:1:1 --end-card "กดตะกร้าเลย!" --zip --anim-speed fast
--no-self-retry --pronunciation-file <โฟลเดอร์คลิป>/pronunciation.json` ตามด้วย `--end-card-sub`, `args` ของคลิป, (`--delivery-style` ถ้ามี `tts_style`) และ `--extra`

> `--auto-safe-rewrite` ยังส่งให้ CLI เพื่อคงพฤติกรรมเดิม แต่ driver บล็อกการเรียก Gemini — ถ้าบทมีคำผิดกฎ การ rewrite จะ fail ดัง ๆ
> (ไม่เผาโควต้า TTS เพราะเกิดก่อนขั้นเจนเสียง) นี่คือเหตุผลที่ต้องรัน `tts_only_check.py` ให้ compliance ผ่านก่อนเสมอ

### 15.3 กลไก: ซูม 4K, ปรับแสง และสติ๊กเกอร์เซนเซอร์

- **ซูม 4K → 1080p**: `media/render.py` ปรับขนาดช็อตเป็นเฟรมทำงานกว้าง `output × k` (`k` = min(`--zoom-max`, สัดส่วนพิกเซลต้นฉบับ/output)) แล้ว `zoompan` ลงมาที่ขนาด output → การซูมเข้าจึงใช้พิกเซลจริงของต้นฉบับ `media/ken_burns.py` คำนวณเส้นทางซูมของแต่ละช็อต (`ken_burns`) ให้ scale ตาม `zoom_max` (ค่า 1.26 = สูตรเดิม) และจดตารางช็อต (`RENDER_SHOTS`: เวลาเริ่ม, tempo, จำนวนเฟรม, จุดกึ่งกลาง, เส้นทางซูม) ไว้ให้ tracker แปลงพิกัด
- **ปรับแสง (`--exposure auto`, `media/exposure.py`)**: วัด luma จากเฟรม key frame ของต้นฉบับ (กว้าง 160px) + วัดว่าโทนสีที่เลือกทำเฟรมเทากลางเปลี่ยนไปเท่าไร (FFmpeg เอง) → เทียบกับเส้นเป้าหมาย `final_target(mean)` (มืด → 132, ปกติ → คงระดับต้นฉบับ, สว่างล้น → คง 30% ของส่วนเกิน) → หา `eq=gamma` ที่ทำให้ถึงเป้าโดยไม่เพิ่มพิกเซลขาวเกินงบ (ทดสอบด้วย LUT จริงของ FFmpeg) → ใส่นำหน้าโทนสี · ขาวล้น ≥ 10% ของภาพ = ม้วนไฮไลท์อย่างเดียว · ผลถูกจดใน `manifest.json` และแคชไว้ใน `%TEMP%/sj88_autocute_exposure.json` (restyle/verify อ่านได้ข้ามโปรเซส)
- **Tracker (`cover/tracker.py`)**: ถอดเฟรม 10 fps กว้าง 720px (เทา + mask สีแดง/ขาว) → จาก seed ตามทั้งสองทิศทาง ทีละเฟรมตามลำดับความน่าเชื่อถือ: (1) template ที่ปรับตามภาพ รอบตำแหน่งที่คาด (คะแนน ≥ 0.50 และยังต้องเหมือน seed patch ≥ 0.50) → (2) badge finder: ก้อนสีแดงที่มีสีขาวข้างใน = ป้าย "Scan QR" ให้จุดสนใจ (ตรวจด้วย seed patch ทุกขนาด เพราะก้อนมักติดกับมะเขือเทศ/ป้ายอื่น) ป้ายที่รู้จักใกล้จุดที่คาด → (3) ป้ายที่รู้จักที่อื่นชัด ๆ (≥ 0.60) = กระโดดตาม → (4) เมื่อหลุด: หา seed patch ใกล้ ๆ แล้วทั้งเฟรม → (5) ก้อนสีที่ยังไม่รู้จักใกล้จุดที่คาด (เบลอ/ถูกนิ้วบัง) = ยึดกรอบตรงนั้นแล้ววาดใหญ่ขึ้น 20% · **template ไม่เคยล้นขอบเฟรม** (พิกเซลขอบที่ถูกทำซ้ำทำให้พื้นหลังขาว ๆ "ตรง" กับป้าย QR แล้วสติ๊กเกอร์ไปติดขอบ) · หน้าต่างค้นหา = `2×รัศมี + template` · หลุดติดกันเกิน 2.5 วิ = ไม่วาดจนกว่าจะเจออีก · หลาย seed = แบ่งเวลากันที่ seed ถัดไป · `since`/`until` จำกัดช่วง · **ตรวจจริงด้วยการตรวจอิสระ** (`qr_audit.py`: หา seed patch ทั้งเฟรมทุกเฟรมแบบไร้สถานะ ≥ 0.55 แล้วดูว่ากรอบที่ตามครอบไหม — รอบ 2026-11-28 ผ่าน 391 เฟรม/4 คลิป)
- **สติ๊กเกอร์ (`cover/censor.py`)**: แปลง track เป็นพิกัด output ผ่านตารางช็อต (`map_to_output`: ซูม/จุดกึ่งกลาง/ช็อตที่โชว์ต้นฉบับ) → แถว ASS 7 เลเยอร์ (ขอบขาวตายตัว + หน้ายิ้มเหลือง) ชั้น 8 ขนาด = กรอบ × 1.42 + ขอบ 2.2% · ทุกเลเยอร์ยึด `\an7` ของ libass (จุดกำเนิดของ drawing ตรง anchor; `\an` อื่นถอยตำแหน่งด้วย bounding box ทำให้เลเยอร์ไม่ตรงกัน)

### 15.4 กฎ WordSub ที่ใช้ตรวจ (จาก `src/sj88_autocute/subtitles/chunker.py`)

- หนึ่ง cue มีได้สูงสุด 3 คำ; คำเสริมท้าย (`เลย`, `มาก`, …) ถูกดูดเข้า cue เดิมถ้า cue ยังไม่เกิน 3 คำ และความยาวรวมไม่เกิน 19 ตัวอักษร
- ขึ้นวลีใหม่เมื่อ cue เดิมมีตั้งแต่ 2 ควำ **และ** ตั้งแต่ 7 ตัวอักษร → วลี 2 คำจึงต้องยาวตั้งแต่ 7 และห้ามมีวลี 4 คำขึ้นไป (จะถูกหัดเหลือเศษ)
- cue ที่กำลังสร้างยาวเกิน 15 ตัวอักษรและมีตั้งแต่ 2 คำ → ถูกตัด → วลี 3 คำจึงต้องไม่เกิน 15
- ถ้าคำสุดท้ายของ cue เดิมเป็นตัวเชื่อน (`ก็`, `กับ`, `จาก`, …) chunker จะดึงคำนั้นไปขึ้นต้น cue ใหม่ → จึงห้ามจบวลีด้วยตัวเชื่อน
- `ๆ` และเครื่องหมายวรรคตอนถูกเชื่อมเข้าคำก่อนหน้า (`ๆ` ที่มีช่องว่างนำหน้าจะเชื่อมพร้อมช่องว่าง → นับ 1 ตัวอักษร)

---

*เอกสารนี้ตรงกับโค้ดจริงของ skill scripts ใน `.agents/skills/sj88-auto-cute/scripts/` — ถ้าแก้ workflow ให้แก้ที่เอกสารนี้ + `SKILL.md` + `AGENTS.md` พร้อมกัน*


### 15.5 กลไก: คลิปที่พูดเอง (`audio_dsp/speech.py`, `subtitles/word_align.py`, `pipeline/branches.py` กิ่ง A)

- **`plan_speech(source, seg_min, seg_max, trim)`** = คำตอบเดียวของคลิปพูด ทั้ง render / check / verify ใช้ร่วมกัน: ถอดเสียง 16 kHz →
  `vad_segments` (Silero VAD ของ faster-whisper รันใน**โปรเซสลูก** `python -m sj88_autocute.audio_dsp.speech --vad` — onnxruntime ต้องไม่อยู่ในโปรเซส render;
  ถ้าโมเดลไม่มีใช้พลังงานเสียงแทน) → `speech_sections`: ช่วงพูดที่ห่างกัน ≤ `MIN_GAP` 0.60 ถือเป็นช่วงเดียว, ช่วงห่างกว่านั้นเหลือ `KEEP_GAP` 0.35
  (`KEEP_AFTER` 0.15 หลังคำสุดท้าย), หัวคลิป `LEAD_IN` 0.20, ท้ายคลิป `TAIL` 0.45, ช่วงที่สั้นกว่า `MIN_SHOT` 1.40 ขอเวลาเงียบข้าง ๆ คืน →
  `cuts` (จุดตัดบนไทม์ไลน์ผลลัพธ์ + ช่วงต้นฉบับที่หายไป) · `shot_plan` ซอยแต่ละช่วงเป็นช็อตในหน้าต่างยาว โดยเลือกจุดเงียบสุด (envelope 10 ms) ใกล้ตำแหน่งที่ควรตัด
  · `to_output_time` / `to_source_time` แปลงเวลาสองทาง
- **render**: `render_cut` ตัด**ต้นฉบับ**ตามแผนช็อต (ตาราง `RENDER_SHOTS` จึงเป็นเวลาต้นฉบับ → สติ๊กเกอร์เซนเซอร์และ fx ที่ตามวัตถุใช้ได้เหมือนเดิม) ·
  `trim_speech_audio` ตัดเสียงด้วยช่วงที่เก็บ (`atrim` ตัวอย่างต่อตัวอย่าง + `concat` + `afftdn`) · `process_voice_audio` มาสเตอร์ + BGM (ไม่มี tail pad — ท้ายช่วงมี `TAIL` แล้ว)
  · SFX มาตรฐานของ `helpers.stock_sfx_events` (ปก/ช็อต/ป้าย/ปุ่มตะกร้า) · ผู้ใช้ `--audio-mode original` โดยไม่มี `--from-draft` จะได้ซับจาก ASR ตรง ๆ
- **จับเวลาซับ** (`subtitles/word_align.py`): `_TimeMap` เลือกเส้นทางคำต่อคำเมื่อบทออกเสียงตรงตัว (ไม่มี `tts_script` ต่างจากบท) —
  DP แบบ monotonic บนลำดับคำ: คะแนนคู่ = `MATCH_GAIN` 1.6 × ความคล้ายข้อความ − `MATCH_COST` 0.7 − `PRIOR` 0.8 × ระยะจากตำแหน่งที่คาด (ถ้าอ่านบทอย่างสม่ำเสมอ) ·
  ข้ามคำของบท −0.22 · ข้ามคำของ ASR (เสียงพูด/คำซ้ำจากอีก pass/อาการหลอน) −0.01 · คู่กับคำที่สั้นเกินไปสำหรับข้อความ (≤ 0.3 × ตัวอักษร/12 วินาที = คำที่ถูกบีบจากอาการหลอน) จ่าย `SQUEEZE_COST` 0.8 ·
  คำที่ไม่ได้ยินถูกกางเวลาระหว่างคำที่ได้ยินข้าง ๆ (ไม่สั้นกว่า 0.05 วิ ไม่ทับคำที่ได้ยิน) · ทุกคำใน cue มี `heard` ให้ verify ใช้ตัดสินว่า cue ไหนเชื่อได้ ·
  **ท้ายคำค้างไว้** (`HOLD_GAP` 1.00 / `HOLD_AFTER` 0.25): คำที่ต่อจากคำถัดไปภายใน 1 วิ ถูกยืดจนถึงจุดเริ่มของคำถัดไป, ช่วงเงียบยาวกว่านั้นค้าง 0.25 วิ —
  cue จึงไม่กะพริบหายในช่วงหยุดหายใจสั้น ๆ (ใน batch `solar` ซับค้าง 88–97% ของความยาวคลิป; ช่องว่างที่เหลือคือจุดที่พรีเซนเตอร์เงียบจริง) ·
  **อ่านทัน** (`chunker.MIN_WORD_CUE` 0.50 วิ): cue ที่สั้นกว่า (วลีที่ถูกพูดในพริบตา) ถูกยืดเข้าช่วงเงียบถัดไป แล้วจึงยืมเวลาจาก cue ข้าง ๆ ที่ยังอ่านทัน — ใช้กับคลิปพูดและคลิป TTS
- **รอบถอดเสียง**: `tts_only_asr.transcribe_chunks(passes=4)` = 4 ชุดหน้าต่าง (ช่องว่าง VAD / ช่วงเงียบพลังงาน แบบตัดที่จุดเริ่มเงียบ และชุดเดียวกันเลื่อนไป 1/3 หน้าต่าง) รวมคำทุกชุดเข้า pool;
  driver เพิ่มอีก 4 ชุดจากแทร็กที่ตัดแล้ว (แปลงกลับเป็นเวลาต้นฉบับก่อนส่งคืนให้ engine แปลงซ้ำ) · โมเดลโหลดและถูกเรียกบนเธรดเดียว (`_on_inference_thread`)
- **`--exposure auto` กับกลางคืน**: `final_target` = `min(132, mean × NIGHT_GAIN 1.5)` เมื่อค่าเฉลี่ยต่ำกว่า 132 (เดิมดัน 132 เสมอ) และ
  `choose_exposure` นับพิกเซลที่แตกใหม่เฉพาะที่ต่ำกว่า `NEAR_WHITE` 235 (หลอดไฟ/ไฮไลต์กระจกใส่ไม่ใช่รายละเอียด)
- **หาหน้า**: `cover/detection.detect_faces_3dir` รันในโปรเซสลูก (`python -m sj88_autocute.cover.detection --faces …`) คืน JSON — Haar ในโปรเซสที่มี PyTorch
  ล้มด้วย access violation (4 จาก 7 ครั้ง) ส่วนในโปรเซสใหม่ไม่เคยล้ม
- **ตัดเสียงรบกวน** (`audio_dsp/denoise.py`, `--speech-denoise auto|df|fftdn|off`): หลังตัดช่วงเดดแอร์ แทร็กเสียงพูดผ่าน **DeepFilterNet3** — neural denoiser
  สำหรับเสียงพูด 48 kHz (โมเดลอยู่ใน `audio_dsp/models/DeepFilterNet3`; รันในโปรเซสลูก `python -m sj88_autocute.audio_dsp.denoise IN OUT`; pad เงียบ 100 ms
  สองด้านให้ network อุ่นเครื่อง) → ผลลัพธ์ตรงตำแหน่ง sample กับภาพ · ถ้าแพ็กเกจไม่อยู่หรือล้ม → `afftdn` ของ FFmpeg (ชดเชย latency 25 ms ที่ตัวฟิลเตอร์สร้างเอง) ·
  `noise_floor()` = เปอร์เซ็นไทล์ 10 ของระดับเฟรม 50 ms ในช่วงที่ VAD ว่าเงียบ → verify พิมพ์ `noise floor A -> B dBFS` · ติดตั้ง: `py -3.11 -m pip install --no-deps deepfilternet==0.5.6 deepfilterlib==0.5.6` (ห้ามมี dependency)
