# 🛠️ QA Gate Reference & Troubleshooting Guide — SJ88 AutoCute v5

คู่มือตีความรายงาน QA Gate (`output/manifest.json`) และวิธีแก้ไขปัญหาที่พบบ่อยในการผลิตจริง

---

## 1. เกณฑ์มาตรฐาน Automated QA Gate (`qa_verify.py`)

ทุกครั้งที่เรนเดอร์ (ยกเว้นใส่ `--no-verify`) ระบบจะรันตัวตรวจ 5 มิติและบันทึกลง `manifest.json → outputs[i].qa`:

| มิติการตรวจ | ฟิลด์ใน `manifest.json` | ค่ามาตรฐาน (Pass) | สาเหตุและวิธีแก้หากไม่ผ่าน |
| :--- | :--- | :--- | :--- |
| **ความดังเสียงรวม** | `qa.audio.integrated_lufs` | `-16.5` ถึง `-13.0 LUFS` (`too_quiet: false`) | ใช้ `--audio-master tiktok_punch` (default); หากเสียงต้นฉบับเบามากในโหมด `original` ให้เช็กไมค์ต้นทางหรือใช้ `--voice-gain-db 3` |
| **พีคเสียง / เสียงแตก** | `qa.audio.true_peak_dbfs` & `clipping_risk` | `<= -0.5 dBFS` (`clipping_risk: false`) | ระบบใส่ `alimiter=0.98` ป้องกันไว้อยู่แล้ว หากยังเตือนให้ลด `--voice-gain-db` หรือ `--sfx-volume` |
| **ความตรงของเสียงพากย์** | `qa.pronunciation_similarity` | `>= 0.72` | ตรวจคำทับศัพท์อังกฤษในสคริปต์แล้วเพิ่มลง `--pronunciation-file` เพื่อให้ Dual-Track Normalizer แปลงคำอ่านถูกต้อง |
| **คุณภาพข้อความซับ** | `qa.copy.dangling_punctuation_cues` & `ungrounded_price_promo_tokens` | `[]` (ว่างทั้งคู่) | หากเตือนราคา/โปรที่ไม่มีในบรีฟ ให้ระบุข้อมูลจริงลง `--note` (เช่น `--note "ราคา 99 บาท ส่งฟรี"`) |
| **การปรากฏ/หายของปก** | `qa.visual_cover_diff.cover_visible_early` & `cover_cleared_after_intro` | `true` ทั้งคู่ | หาก `cover_visible_early` เป็น `false` แสดงว่าปกถูกปิดหรือฟอนต์พัง ให้เช็ก `doctor` |
| **ภาพรวมสายตา** | `qa.qa_sheet` (`*_qa_sheet.jpg`) | 5 เฟรมคมชัด ไม่บังหน้า/UI | เปิดตรวจภาพทุกครั้ง (Panel 1 โชว์กรอบ Face/Product ROI, Panel 2 โชว์แถบ UI HUD ของแพลตฟอร์ม) |

---

## 2. ปัญหาที่พบบ่อยและวิธีแก้ทันที (Troubleshooting Cookbook)

### 2.1 PowerShell 5.1 แจ้ง error เมื่อใช้ `&&`
- **สาเหตุ**: Windows PowerShell 5.1 (ค่าเริ่มต้นบน Windows 10/11) ไม่รองรับตัวเชื่อม `&&` แบบ Bash/PowerShell 7
- **วิธีแก้**: ใช้ `; if ($LASTEXITCODE -eq 0) { ... }` หรือแยกบรรทัดคำสั่ง

### 2.2 Google API แจ้ง `429 Too Many Requests` หรือ `403`
- **วิธีแก้**:
  1. รัน `py -3.11 scripts/autocute.py doctor --ping-api` เพื่อดูว่าคีย์สล็อตไหนตอบ HTTP 200 / 429 / 403
  2. ใส่คีย์หลายตัวคั่นด้วยจุลภาคใน `.env`:
     ```env
     GOOGLE_TTS_API_KEYS=KEY_1,KEY_2,KEY_3
     ```
     ตัว `ApiKeyRing` จะ:
     - อ่าน **`Retry-After`** แล้วใส่ per-key cooldown
     - mark คีย์ `401/400/404` เป็น invalid ในโปรเซสนี้
     - **sticky success** — รอบถัดไปเริ่มจากสล็อตที่เพิ่งสำเร็จ
  3. ดูรายละเอียดใน [RELIABILITY_AND_PLATFORM_UPGRADES.md](RELIABILITY_AND_PLATFORM_UPGRADES.md) ข้อ 2

### 2.3 ตัวอักษรภาษาไทยขึ้นเป็นสี่เหลี่ยม (`□□□`) หรือสระลอย
- **สาเหตุ**: เครื่องไม่มีฟอนต์ไทยตระกูล modern หรือ `fontsdir` หาไฟล์ `.ttf` ไม่เจอ
- **วิธีแก้**:
  1. ติดตั้งฟอนต์ **Bai Jamjuree** (แนะนำ), **Kanit** หรือ **Prompt** ลงใน Windows Fonts (`%LOCALAPPDATA%\Microsoft\Windows\Fonts` หรือ `C:\Windows\Fonts`)
  2. รัน `py -3.11 scripts/autocute.py doctor` เพื่อยืนยันว่า `thai_font.ttf_found == true`
  3. หรือระบุชื่อฟอนต์ชัดเจนด้วย `--font "Bai Jamjuree"`

### 2.4 ไม่พบ `ffmpeg` / `ffprobe` หรือ `h264_nvenc` ไม่ทำงาน
- **วิธีแก้**:
  - เพิ่มโฟลเดอร์ที่มี `ffmpeg.exe` และ `ffprobe.exe` ลงใน `PATH` ของ Windows แล้วเปิด Terminal ใหม่
  - หากไม่มี GPU NVIDIA หรือไดรเวอร์เก่า ระบบจะ fallback ไปใช้ `libx264` ให้อัตโนมัติ (คุณภาพเท่ากัน แค่ใช้เวลามากขึ้นเล็กน้อย)

### 2.5 Faster-Whisper โหลดช้าหรือรันบน CPU ทั้งที่มี GPU
- **วิธีแก้**:
  - ตรวจด้วย `doctor` ว่า `compute.cuda_available == true`
  - หากเพิ่งรันครั้งแรก Faster-Whisper จะดาวน์โหลดโมเดล `small` (~480 MB) มาเก็บไว้ใน HuggingFace cache เพียงครั้งเดียว ครั้งต่อไปจะโหลดจากเครื่องทันที
  - `batch` / `watch` / MCP `initialize` จะ **warm Whisper ในโปรเซส** อัตโนมัติ (`warmup_whisper`)
  - เทส/CI: ตั้ง `$env:AUTOCUTE_SKIP_WHISPER_WARM='1'` เพื่อไม่ให้ดูเหมือน hang
  - หากต้องการบังคับอุปกรณ์/โมเดล ใช้ `--whisper-device cuda --whisper-model small` (หรือตั้งใน `.env` ผ่าน `AUTOCUTE_WHISPER_MODEL` / `AUTOCUTE_WHISPER_DEVICE`)

### 2.6 เสียงพากย์ยาวกว่าวิดีโอต้นฉบับ
- **วิธีแก้**:
  - ค่าเริ่มต้น `--fit-pace auto` จะเร่งเสียงพูดนุ่มนวล (สูงสุด `1.14x`) + ชะลอวิดีโอเล็กน้อย และหากยังยาวเกิน 1.24 เท่า ระบบจะให้ Gemini กระชับสคริปต์แล้วพากย์ใหม่โดยอัตโนมัติ
  - หรือปรับ `--length-scale 0.78` เพื่อให้เขียนสคริปต์สั้นกระชับขึ้นตั้งแต่ต้น

### 2.7 ข้อความติดกฎ TikTok Shop / Shopee / อย. ไทย
- **วิธีแก้**:
  - เพิ่ม `--compliance tiktok_shop --auto-safe-rewrite` (หรือ `shopee` / `fda_th` / `all`) ในคำสั่ง `render` ระบบจะรีไรท์คำเสี่ยง เช่น `หายขาด`, `ขาวถาวรใน 3 วัน`, `แอดไลน์`, `ช้อปปี้` ให้ปลอดภัย **ก่อนส่งพากย์ TTS**
  - หรือทดสอบเฉพาะข้อความก่อนด้วย `py -3.11 scripts/autocute.py compliance --compliance tiktok_shop --auto-safe-rewrite --text "..."`

### 2.8 ตัวหนังสืออนิเมชั่นวิ่งเร็ว/ช้าไป หรืออยากแยกอนิเมชั่นปกกับซับ
- **วิธีแก้**:
  - ปรับความเร็วด้วย `--anim-speed fast` (ฉับไว 0.72x) หรือ `--anim-speed smooth` (นุ่มนวล 1.35x)
  - แยกอนิเมชั่นซับต่างหากด้วย `--text-anim whip_pan --sub-anim slide_up` (ปก/Callout วิปสปีด แต่ซับลอยขึ้นอ่านง่าย)
  - ลองสลับแบบได้ทันทีจากแคชเดิมใน ~13 วิโดยไม่เสียโควต้า TTS:
    ```powershell
    py -3.11 scripts/autocute.py restyle --cache output/.cache/<stem> --output output --text-anim slide_lr --suffix test_lr
    ```

### 2.9 ตัดฉากเขียว (Green Screen) แล้วมีขอบเขียวติดตัวแบบ
- **วิธีแก้**: ปรับ `--chroma-similarity 0.34 --chroma-blend 0.06 --chroma-despill 0.45` และให้แสงส่องฉากเขียวสม่ำเสมอ

### 2.10 งาน `batch` หยุดกลางคันเพราะเน็ตหลุดหรือไฟดับ
- **วิธีแก้**: รันคำสั่ง `batch` เดิมซ้ำพร้อมแฟล็ก **`--resume`** ระบบจะตรวจสอบ SHA256 checkpoint แล้วข้ามงานที่ทำเสร็จแล้วทันที ทำต่อเฉพาะงานที่ค้างอยู่

### 2.11 ติดตั้ง `pythainlp` ผ่าน `pip` แล้วค้างหน้า `Downloading ...` (Windows IPv6 Stall)
- **สาเหตุ**: บางเครือข่ายบน Windows เชื่อมต่อไปยัง `files.pythonhosted.org` ผ่าน IPv6 ช้ามากหรือค้าง
- **วิธีแก้**: ดึงไฟล์ `.whl` ผ่าน `curl.exe -4` (บังคับ IPv4) แล้วติดตั้งจากไฟล์ในเครื่อง:
  ```powershell
  $u = (Invoke-RestMethod https://pypi.org/pypi/pythainlp/json).urls | Where-Object { $_.packagetype -eq 'bdist_wheel' } | Select-Object -First 1
  curl.exe -4 -L -f -o "$env:TEMP\$($u.filename)" $u.url
  py -3.11 -m pip install --no-deps "$env:TEMP\$($u.filename)"
  ```

### 2.12 ผสมคีย์ Google API หลายแบบ (`AIzaSy...` + `AQ.Ab8RN6...`) แล้วเจอ HTTP 400/404 บางสล็อต
- **สาเหตุ**: คีย์ต่างรูปแบบรองรับพารามิเตอร์หรือโมเดล fallback ต่างกัน และโมเดลรุ่นเก่าอย่าง `gemini-2.5-flash-lite` ถูกปลดระวางแล้ว
- **วิธีแก้**: อัปเดตเป็นเวอร์ชันล่าสุดใน `src/sj88_autocute/vision_script.py` ซึ่ง:
  - ใช้ลำดับ Fallback `gemini-3.8-flash` → `gemini-3.5-flash-lite` → `gemini-2.5-flash` (timeout ต่อคำขอประมาณ `30s`, connect `8s`)
  - ข้ามคีย์ที่ตอบ `400/401/404` (`mark_invalid`) แล้วลองคีย์ถัดไปใน Key-Ring โดยไม่หยุดงานกลางคัน

### 2.15 Preset แจ้ง `Invalid preset ... not in [...]`
- **สาเหตุ**: ค่าใน JSON preset อยู่นอกแคตตาล็อก (`voice`, `cover_style`, `look`, `text_anim`, …) หรือตัวเลขหลุดช่วง (`voice_speed`, …)
- **วิธีแก้**: แก้ preset ให้ตรงกับ `.agents/skills/sj88-auto-cute/references/catalog.md` หรือรัน `autocute_list_catalog` ผ่าน MCP — ระบบ **fail-fast ตอนโหลด** เพื่อไม่เสียรอบ Vision/TTS

### 2.16 `restyle` / `patch` หา `state.json` ไม่เจอ หรือ schema ไม่ผ่าน
- **วิธีแก้**:
  1. รัน `render` ด้วย cache เปิดไว้ (`keep_cache` ค่าเริ่มต้นเป็น true)
  2. ตรวจว่า `output/.cache/<stem>/state.json` มี `"schema": "sj88.autocute.cache_state.v1"`
  3. Legacy state ที่ไม่มี schema ยังโหลดได้ถ้ามีฟิลด์จำเป็นครบ (`stem`, `width`, `height`, `final_duration`, `muxed_mp4`, `display_script`)

### 2.17 MCP / highlights เทสค้างหลังพิมพ์ `calling` / ไม่มี output
- **สาเหตุเก่า**: `select_viral_highlights(..., key_ring=ApiKeyRing([]))` ยังเรียก Gemini แล้วรอ timeout
- **สถานะปัจจุบัน**: empty ring → **deterministic fallback ทันที** (ไม่ยิงเน็ต)
- เทส MCP ควรตั้ง `AUTOCUTE_SKIP_WHISPER_WARM=1` ด้วย

### 2.18 โฟลเดอร์ batch/watch ชื่อแปลก / หนี path
- ชื่อจาก CSV `name` หรือไฟล์ inbox ถูก sanitize แล้ว — `../`, separator, และ Windows reserved names ถูกตัดออกอัตโนมัติ

### 2.13 ซับไทยตัดชื่อแบรนด์หรือชื่อเมนูขาดกลางคำ (เช่น `ชีสดิ` + `ป`)
- **วิธีแก้**:
  1. ตรวจสอบว่าติดตั้ง `pythainlp` แล้ว (`py -3.11 scripts/autocute.py doctor` ต้องขึ้น `'pythainlp': True`)
  2. เพิ่มชื่อแบรนด์หรือคำเฉพาะลงในชุด `EXTRA_WORDS` ใน `src/sj88_autocute/subtitles.py`
  3. หากเรนเดอร์ไปแล้ว ใช้คำสั่ง `restyle` (Tier 0, ~4–13 วิ, 0 TTS) เพื่อเบิร์นซับใหม่จากแคชเดิมได้ทันที

### 2.14 Faster-Whisper พยายามดาวน์โหลดโมเดล `small` ใหม่ทั้งที่มี `medium` แคชไว้แล้ว
- **วิธีแก้**: ระบุ `--whisper-model medium` ในคำสั่ง หรือตั้ง `AUTOCUTE_WHISPER_MODEL=medium` ใน `.env` เพื่อโหลดจากแคชที่มีอยู่ในเครื่องทันที
