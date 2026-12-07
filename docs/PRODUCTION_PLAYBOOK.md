# 🎬 Production Playbook & v6 Viral Field Guide — SJ88 AutoCute

คู่มือปฏิบัติการผลิตคลิปสั้นเชิงพาณิชย์ฉบับละเอียด (**v6 Viral Edition + Kinetic Motion**) รวบรวมขั้นตอนการทำงานจริง, สูตรตั้งค่าตามหมวดสินค้า, การบริหาร API Key Pool ขนาดใหญ่, การปรับคลังตัดคำไทย, กลยุทธ์เร่งความเร็ว Whisper/NVENC, การตรวจ QA และการส่งมอบงานแบบมืออาชีพ

---

## 1. ผังขั้นตอนการผลิตจริง (End-to-End Production Workflow)

```mermaid
flowchart TD
    A["1. เตรียมเครื่อง & คีย์\ndoctor --ping-api + pythainlp"] --> B["2. สำรวจฟุตเทจขาเข้า\nProbe 4K/FPS + ดูเฟรมตัวอย่าง"]
    B --> C["3. เลือกสูตร v6 Viral ตามหมวดสินค้า\nPreset + Look + BGM + Voices + EXTRA_WORDS"]
    C --> D["4. เรนเดอร์แบบ AutoCute Max\n(--outputs max + Compliance + Whisper Cache)"]
    D --> E["5. ตรวจ QA Gate & Contact Sheet\nLUFS -16.5..-13.0 · 0 Blockers · ตรวจตาทุกเฟรม"]
    E --> F{"ต้องปรับแต่งเพิ่ม?"}
    F -- "แก้ปก/ซับ/อนิเมชั่น" --> G["restyle (Tier 0 · ~4-13 วิ · 0 TTS)"]
    F -- "แก้เสียง/สคริปต์/BGM" --> H["patch (Tier 1 · ~12 วิ · ใช้ cut_base เดิม)"]
    F -- "ผ่าน 100%" --> I["6. ส่งมอบงาน\nแยก MP4 ลงโฟลเดอร์ปลายทาง + HTML QA Gallery"]
```

---

## 2. การเตรียมสภาพแวดล้อมโปรดักชัน (Pre-Flight Checklist)

### 2.1 ตั้งค่า API Key Pool (`.env`)
เก็บคีย์ Google API ทั้งหมดไว้เฉพาะในไฟล์ `.env` ภายในเครื่องเท่านั้น (ถูกกันไว้ใน `.gitignore` แล้ว — **ห้ามคอมมิตเด็ดขาด**):

```env
GOOGLE_TTS_API_KEYS=KEY_1,KEY_2,KEY_3,...,KEY_24
GEMINI_VISION_MODEL=gemini-3.8-flash
GEMINI_TTS_MODEL=gemini-3.8-flash-tts
AUTOCUTE_WHISPER_MODEL=medium
AUTOCUTE_WHISPER_DEVICE=auto
```

- **รองรับคีย์หลายรูปแบบพร้อมกัน**: สามารถผสมคีย์จาก AI Studio (`AIzaSy_...`) และคีย์รูปแบบใหม่ (`AQ.Ab8RN6_...`) ใน `GOOGLE_TTS_API_KEYS` ได้เลย
- **กลไก Failover (`ApiKeyRing` + `vision_script` / `google_tts_38`)**:
  - Per-key **cooldown** จาก header **`Retry-After`** (429) + sticky success หลัง HTTP 200
  - คีย์ที่ตอบ **`HTTP 400 / 401 / 404`** ถูก `mark_invalid` ในโปรเซสนี้ แล้วลองสล็อตถัดไปทันที
  - Vision timeout ต่อคำขอประมาณ **`30s`** (connect `8s`); ลำดับ fallback โมเดล: `gemini-3.8-flash` → `gemini-3.5-flash-lite` → `gemini-2.5-flash`
  - ดูรายละเอียดเต็ม: [RELIABILITY_AND_PLATFORM_UPGRADES.md](RELIABILITY_AND_PLATFORM_UPGRADES.md)
- **ตรวจสอบคีย์จริงก่อนผลิตเสมอ**:
  ```powershell
  py -3.11 scripts/autocute.py doctor --ping-api
  ```

### 2.2 ติดตั้ง `pythainlp` เพื่อการตัดคำซับไทยที่แม่นยำ 100%
หากไม่มี `pythainlp` ระบบจะ fallback ไปหั่นข้อความทีละ 6 ตัวอักษรซึ่งอาจทำให้ซับไทยขาดกลางคำได้:
- วิธีปกติ: `py -3.11 -m pip install pythainlp`
- **กรณีเน็ต Windows ติด IPv6 ช้า/ค้างบน PyPI**: ดาวน์โหลด wheel ผ่าน IPv4 แล้วติดตั้งตรง (เร็วเต็มสปีดใน ~1–2 วินาที):
  ```powershell
  $u = (Invoke-RestMethod https://pypi.org/pypi/pythainlp/json).urls | Where-Object { $_.packagetype -eq 'bdist_wheel' } | Select-Object -First 1
  curl.exe -4 -L -f -o "$env:TEMP\$($u.filename)" $u.url
  py -3.11 -m pip install --no-deps "$env:TEMP\$($u.filename)"
  py -3.11 -m pytest tests/test_autocute_upgrades.py -q
  ```
  *(ผลลัพธ์มาตรฐานต้องผ่าน **23/23 tests**)*

### 2.3 การใช้โมเดล Faster-Whisper จากแคชในเครื่อง
ตรวจดูโมเดลที่มีอยู่ในเครื่องจาก `doctor` (`whisper_cache=[...]`) เช่น `faster-whisper-medium` หรือ `faster-whisper-large-v3-turbo` แล้วระบุ `--whisper-model medium` (หรือตั้งใน `.env`) เพื่อโหลดจากแคชในเครื่องทันทีโดยไม่ต้องเสียเวลาดาวน์โหลดโมเดลใหม่

---

## 3. สูตรตั้งค่า v6 Viral ตามหมวดสินค้า (Category Presets Matrix)

| หมวดสินค้า | Preset / Look | Hook Framework | Sub Style | BGM Mood | เสียงพากย์แนะนำ (`--voices`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **อาหาร / ซอส / ชีสดิป / ชาบู** | `presets/spicy_review.json` · `appetizing_warm` | `challenge` หรือ `pain_to_payoff` | `hormozi_pill` + `--reaction-icons` | `cooking` | `Zephyr,Laomedeia,Puck,Fenrir,Kore,Charon` |
| **สกินแคร์ / บิวตี้ / เซรั่ม** | `clean_beauty` | `secret_hack` หรือ `pov_story` | `word_bounce` หรือ `karaoke` | `lofi` หรือ `luxury` | `Aoede,Sulafat,Vindemiatrix,Leda` |
| **แก็ดเจ็ต / ไอที / ของใช้บ้าน** | `tech_punch` | `curiosity_gap` หรือ `pain_to_payoff` | `hormozi_pill` | `upbeat` | `Charon,Kore,Orus,Puck` |
| **แฟชั่น / ป้ายยาทั่วไป** | `viral_vivid` | `pov_story` หรือ `auto` | `hormozi_pill` | `upbeat` | `Zephyr,Laomedeia,Leda,Sadachbia` |

### คำสั่งมาตรฐานสำหรับผลิตชุดใหญ่ไม่ซ้ำฟุตเทจ (`AutoCute Max` + `v6 Viral`)
```powershell
py -3.11 scripts/autocute.py render `
  --input input/<product_folder> `
  --output output/<product_folder> `
  --outputs max `
  --preset presets/spicy_review.json `
  --voices Zephyr,Laomedeia,Puck,Fenrir,Kore,Charon `
  --bgm-mood cooking `
  --audio-master tiktok_punch `
  --compliance tiktok_shop --auto-safe-rewrite `
  --end-card "กดตะกร้าเลย!" `
  --whisper-model medium
```

---

## 4. การปรับแต่งคลังคำประสมภาษาไทย (`EXTRA_WORDS`)

เมื่อต้องผลิตงานสินค้าเฉพาะทางที่มีชื่อแบรนด์หรือคำเฉพาะ (เช่น `ชีสดิป`, `ชีสโตะจัง`, `ซุปชาบู`, `ชาบูน้ำดำ`, `เฟรนช์ฟรายส์`) ควรเพิ่มคำเหล่านั้นลงใน `EXTRA_WORDS` ใน [src/sj88_autocute/subtitles.py](../src/sj88_autocute/subtitles.py) ก่อนเริ่มเรนเดอร์:
- ป้องกันไม่ให้ PyThaiNLP ตัดคำแบรนด์/เมนูขาดกลางคำ (เช่น `ชีสดิ` + `ป`)
- ทำให้กล่องเด้ง Hormozi Pill จับทั้งคำได้อย่างสวยงามและไฮไลท์สีแดง/ไอคอนไฟ/ดาวได้แม่นยำ
- หากเรนเดอร์ไปแล้วและอยากแก้การตัดคำทีหลัง สามารถเพิ่มคำลง `EXTRA_WORDS` แล้วสั่ง `restyle` (**Tier 0**, ~4–13 วินาที/คลิป, 0 TTS) จาก `output/<folder>/.cache/<stem>` ได้ทันที

---

## 5. เกณฑ์ตรวจรับคุณภาพ (Production QA Checklist)

ก่อนส่งมอบคลิปทุกครั้ง ต้องตรวจครบทั้ง 4 ข้อ:
1. **ความดังเสียง (Loudness)**: `integrated_lufs` อยู่ในช่วง **`-16.5` ถึง `-13.0 LUFS`** และ `clipping_risk == false`
2. **กฎโฆษณา (Compliance)**: `compliance.passed == true` และ `blockers == 0` (TikTok Shop / Shopee / อย. ไทย)
3. **ตรวจภาพด้วยตาผ่าน Contact Sheet (`*_qa_sheet.jpg`)**:
   - Panel 1 (`COVER`): ปก 3 บรรทัดคมชัดตั้งแต่เฟรมแรก ไม่บังใบหน้าหรือโลโก้หลักของสินค้า
   - Panel 2 (`UI SAFE`): ป้าย Callout ด้านบนหลบ `TikTok Top`, ซับ Hormozi Pill อยู่ที่ 74% หลบ `TikTok Caption` และ `TikTok Actions` ด้านขวา
   - Panel 4–5: ป้ายชี้ตะกร้าเหลือง (`กดตะกร้าเหลือง!`) อยู่มุมซ้ายล่างชัดเจน และ End-Card (`กดตะกร้าเลย!`) ปิดท้ายนุ่มนวล
4. **ตรวจซับ SRT (`*_subtitles.srt`)**: ไม่มีเครื่องหมายวรรคตอนลอยต้นบรรทัด (`dangling_punctuation_cues == []`) และชื่อสินค้าสะกดถูกต้องตรงฉลาก

---

## 6. การจัดโครงสร้างโฟลเดอร์ส่งมอบ (Deliverable Handoff)

รูปแบบมาตรฐานสำหรับส่งทีมโพสต์ TikTok/Reels/Shorts:
- **โฟลเดอร์ MP4 พร้อมโพสต์** (เช่น `D:\final\mp4\`): เก็บเฉพาะไฟล์ `*_edited.mp4` สำหรับโยนเข้าตารางโพสต์ทันที
- **โฟลเดอร์ไฟล์ประกอบ** (เช่น `D:\final\`): เก็บ `*_qa_sheet.jpg`, `*_thumbnail.jpg`, `*_subtitles.srt/.ass`, `*_script.txt`, `*_social.txt/.json`, `*_timeline.json`, `report_<batch>.html` และ `manifest_<batch>.json`
- **โฟลเดอร์แคชในโปรเจกต์** (`output/<batch>/.cache/`): เก็บไว้ในเครื่อง (gitignored) เผื่อสั่ง `restyle` หรือ `patch` ปรับแก้เฉพาะจุดในไม่กี่วินาทีโดยไม่ต้องเรนเดอร์ใหม่

---

## 7. บันทึกผลการผลิตจริง (Verified Production Benchmark)

ผลลัพธ์จากการทดสอบผลิตจริงบนเครื่อง Windows 11 · Python 3.11.9 · FFmpeg 8.1.1 (`h264_nvenc`) · Whisper `medium` · 24 API Key Slots:

| ชุดงาน (Batch) | ฟุตเทจขาเข้า (4K 9:16) | คลิปที่ผลิตได้ (`--outputs max`) | ผล QA Gate | ระดับเสียง (LUFS) | Compliance (TikTok Shop) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **ชุดที่ 1: ชีสโตะจัง ชีสดิป (`dip`)** | 8 คลิป (198.1s) | **6 คลิป** | 6/6 Passed | `-14.3 .. -14.7` | 0 Blockers |
| **ชุดที่ 2: ชีสโตะจัง ชีสดิป (`dip2`)** | 15 คลิป (308.8s) | **10 คลิป** | 10/10 Passed | `-14.4 .. -15.0` | 0 Blockers |
| **ชุดที่ 3: ซุปชาบูเข้มข้น PURE FOODS (`sabu`)** | 10 คลิป (184.1s) | **6 คลิป** | 6/6 Passed | `-14.5 .. -14.7` | 0 Blockers |
| **รวมทั้งหมด** | **33 คลิป (691.0s)** | **22 คลิปพร้อมโพสต์** | **22/22 Passed (100%)** | **`-14.3 .. -15.0 LUFS`** | **100% Compliant** |
