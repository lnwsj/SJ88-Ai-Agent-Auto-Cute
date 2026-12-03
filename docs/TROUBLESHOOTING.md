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

### 2.2 Google API แจ้ง `429 Too Many Requests`, `503` หรือ `403`
- **เพดานโควต้าที่วัดจริง (Free Tier, 2026-11-27)**: `gemini-3.8-flash-tts` ได้ **10 requests/วัน/คีย์** (ข้อความ 429: `limit: 10 requests per day on Free Tier`) และ `gemini-3.8-flash` (text/vision) ได้ 20 requests/วัน/คีย์ — โมเดล text/vision ยังล้นด้วย HTTP 503 ในช่วงโหลดสูง
- **ทางแก้ถาวร — ใช้ TTS-only Workflow** ([WORKFLOW_TTS_ONLY.md](WORKFLOW_TTS_ONLY.md)): คีย์ใช้เพื่อเจนเสียงเท่านั้น 1 request/คลิป ไม่พึ่ง Gemini Vision/Text เลย และตรวจบทให้พอดีก่อนเจนเสียงเพื่อไม่เผาโควต้า
- **วิธีแก้เมื่อเจอ 429**:
  1. ลิสต์/ทดสอบสล็อตคีย์ด้วย `py -3.11 .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py --ping` (1 TTS request/คีย์ — ทำครั้งเดียว; **ไม่ใช้** `doctor --ping-api` เพราะเป็น request ที่ไม่ใช่ TTS ด้วยคีย์)
  2. ใส่คีย์หลายตัวคั่นด้วยจุลภาคใน `.env`:
     ```env
     GOOGLE_TTS_API_KEYS=KEY_1,KEY_2,KEY_3
     ```
     ตัว `ApiKeyRing` จะสลับไปใช้คีย์ถัดไปและข้ามสล็อตที่ตอบ 429 ให้โดยอัตโนมัติ
  3. ถ้าต้องเรนเดอร์ซ้ำโดยบทพากย์ไม่เปลี่ยน ใช้ `tts_only_render.py --reuse-voice --force` (0 API)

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

### 2.11 TTS-only Workflow (Gemini = เจนเสียงเท่านั้น): อาการและวิธีแก้
ใช้ script ใน `.agents/skills/sj88-auto-cute/scripts/` (`tts_only_keys` → `tts_only_frames` → `tts_only_check` → `tts_only_render` → `tts_only_verify`) ·
ขั้นตอนเต็ม: [WORKFLOW_TTS_ONLY.md](WORKFLOW_TTS_ONLY.md) / README (หัวข้อ 🧭 Workflow มาตรฐาน)

| อาการ | สาเหตุ | วิธีแก้ |
| :--- | :--- | :--- |
| `content file problems: …` | JSON ผิด schema | แก้ตามข้อความ เทียบกับ `references/tts_only_example.content.json` |
| `HARD: … cue(s) split a phrase` | วลีไม่เข้ากฎ WordSub (2–3 คำ, วลี 2 คำ ≥ 7 ตัวอักษร, วลี 3 คำ ≤ 15, ห้ามจบด้วยตัวเชื่อน) | แก้วลีแล้วรัน `tts_only_check.py` ใหม่ (0 API) |
| `warn: script N chars outside natural-fit window` | บทยาว/สั้นกว่าคลิป | เพิ่ม/ลดวลีให้อยู่ในช่วง (TTS อ่านบทสไตล์นี้ได้ 10.2–11.3 ตัวอักษร/วินาที) |
| `[tts] … HTTP 429 … limit: 10 requests per day` | คีย์สล็อตนั้นโควต้า TTS หมด | ปกติ — `ApiKeyRing` ข้ามไปสล็อตถัดไปเอง ถ้าหมดทุกสล็อตให้เพิ่มคีย์ใน `.env` |
| `warn: voice sped up to x1.1x` | บทยาวกว่าคลิปเล็กน้อย | ยอมรับได้ หรือตัดวลีแล้ว render ใหม่ (ใช้ 1 TTS) |
| similarity ต่ำ / transcript ไม่ครบ / `rushed take (> 12.5 chars/s)` | take เอื้อนหรือเร่งเกิน | ใส่ `tts_style` (อังกฤษ: ช้าลง ออกเสียงชื่อสินค้าชัด) แล้ว `tts_only_render.py --force` เฉพาะคลิปนั้น (1 TTS) |
| `GeminiTextBlocked: …` | มี path ในโค้ดพยายามเรียก Gemini text/vision | ดีแล้ว — บล็อกสำเร็จ ตรวจว่า content ไม่มีคำผิดกฎ compliance (จะทำให้ต้อง rewrite ด้วย Gemini) |
| `error: argument --extra: expected one argument` | ธงที่ขึ้นต้นด้วย `--` ถูก argparse กิน | ใช้ `--extra=--transition --extra=whip` |
| ทรานซิชัน `zoom` มีเฟรมสีเรียบ 1–2 เฟรมต่อจุดตัด | xfade `zoomin` ของ FFmpeg เป็นแบบนี้ตามดีไซน์ | เปลี่ยนเป็น `whip`: `tts_only_render.py --reuse-voice --force --extra=--transition --extra=whip <STEM>` (0 API) |
| `warn: … shortest cue 0.1xs` ที่ยังเหลือหลังรอบ 2026-11-29 / ซับกะพริบหายระหว่างวลี | cue ของคลิปเก่าที่ render ก่อนจะมีกฎค้างท้ายคำ + `MIN_WORD_CUE` | re-render ด้วย `--reuse-voice --force` (คลิป TTS) หรือ `--force` (คลิปพูด) — 0 API ทั้งคู่ |
| verify พิมพ์ `denoise afftdn (FFmpeg)` หรือ check บอกว่า `DeepFilterNet3 is not installed` | แพ็กเกจ DeepFilterNet ยังไม่อยู่ใน environment ของเครื่องนี้ | `py -3.11 -m pip install --no-deps deepfilternet==0.5.6 deepfilterlib==0.5.6` แล้ว re-render ด้วย `--force` (0 API) — ห้ามติดตั้งแบบพร้อม dependency: มันล็อก `numpy < 2` จะดึง numpy ลงและทำ Whisper พัง |
| `DeepFilterNet3 failed, afftdn was used: …` | โปรเซสลูกของ DeepFilterNet3 ล้ม (ไม่มี torch / ไฟล์โมเดลใน `audio_dsp/models` หาย) | render ยังเดินต่อด้วย `afftdn` — อ่านเหตุผลในวงเล็บ แก้แล้ว `--force` |
| `speech track noisier than the source` | คลิปพูด render ด้วย `--speech-denoise off` หรือ `--no-denoise` | เอา flag ออกแล้ว re-render (0 API) |
| ป้าย callout ไม่ตรงกับเสียง (คลิป TTS) | เวลาป้ายวางไว้ตามแผนก่อนมีเสียงจริง (เลื่อน 1.5–1.9 วิ), หรือป้ายใบแรกเริ่มก่อนปกปิด | จับเวลาป้ายใหม่จาก `<STEM>_reels.srt` (วลีที่ป้ายพูดถึง − 0.15 วิ), ป้ายแรกเริ่ม ≥ 3.2 วิ แล้ว `--reuse-voice --force` (0 API) |
| verify: `darker than its exposure target: output luma …` ทั้งที่ภาพดูสว่างปกติ | เวอร์ชันก่อน 2026-11-29 (เย็น) วัด luma ของผลลัพธ์รวมเอนด์การ์ด (ภาพเบลอมืด) จึงต่ำกว่าเป้า 15–20 ระดับบนคลิปที่พื้นหลังท้ายมืด | อัพเดทสคริปต์แล้ว verify ใหม่ (ไม่ต้อง render): ตอนนี้วัดเฉพาะช่วงภายในความยาว − เอนด์การ์ด |
| verify ของคลิป TTS บอก `final-mix sync: compared 4 cues` ทั้งที่ซับ 15 ป้าย | ASR ของ mix ที่มี BGM จับคู่ข้อความได้เฉพาะบางป้าย — ไม่ใช่ข้อผิดพลาดของซับ | ดู `_sub_sync.jpg`; ซับคลิป TTS จับเวลาจากเสียงจริงอยู่แล้ว |
| `HARD: cue(s) split a phrase` เริ่มเพี้ยนตั้งแต่วลีที่มีตัวเลข (เช่น "ตั้งแต่ปี 1993") | ตัวตัดวลีแยกตัวเลขออกจากวลี | ไม่ใส่ตัวเลขในวลีที่พูด (ใส่ในปก/ป้ายได้) หรือใช้ pronunciation map กับตัวเลขลอยเดี่ยว |
| `--reuse-voice` กลับเจนเสียงใหม่ | บทพากย์หรือ `tts_style` ใน content ต่างจากที่อยู่ในแคช (ดูเหตุผลใน log) | ตั้งใจให้เป็นเช่นนั้น หรือคืนบทเดิมถ้าไม่ต้องการใช้โควต้า |
| ตัวอักษรไทยในคอนโซลเป็นกล่อง | คอนโซลไม่ใช่ UTF-8 | รันด้วย `PYTHONUTF8=1` หรือดูไฟล์ log (script ตั้งค่า stdout เป็น UTF-8 ให้อยู่แล้ว) |
| โมเดล `openai/whisper-large-v3-turbo` ยังไม่อยู่ในแคช | ครั้งแรกของเครื่อง | driver ดาวน์โหลดให้เองครั้งเดียว (ราว 1.6 GB) — ต้องต่อเน็ตเฉพาะครั้งนั้น |
| render ล้มหลังเจนเสียง (`ดึงเฟรมท้ายสำหรับ CTA End-Card ไม่สำเร็จ`) | ดู §2.12 — **แก้โค้ดแล้ว** | รัน `tts_only_render.py --reuse-voice` ต่อจากเสียงเดิม (0 API) |
| `low_tts_asr_similarity_0.4x` ทั้งที่ transcript ครบทุกวลี | ดู §2.13 — **แก้โค้ดแล้ว** (เกจวัดความคล้ายเพี้ยนกับข้อความไทยยาว) | `tts_only_render.py --reuse-voice --force` แล้ว verify ซ้ำ (0 API) |
| `sfx kinds not in the engine: [...]` จาก `tts_only_check.py` | ใส่ชนิดเสียงที่ไม่มีจริงในบล็อก `sfx` ของ content | ใช้ชนิดที่มี: `pop whoosh whoosh_out impact_sub riser ding_cta swish boing zip boom ding` (แก้ได้ 0 API) |
| เอฟเฟกต์ (`fx`) ตกนอกตัวสินค้า / ลอยอยู่กลางจอ | กรอบ `box` อ่านจากคลิปต้นฉบับหรือภาพย่อ ไม่ใช่เฟรมของไฟล์สุดท้ายที่ตัด/ซูมแล้ว | ดู `output/_frames/verify/<STEM>_fx.jpg`, แก้ `box` และใส่ `box_end` ให้ตามวัตถุ แล้ว `--reuse-voice --force` (0 API) |
| `fx[i]: unknown kind` / `'at' phrase … is not in the voice-over script` | ชนิดหรือวลีในบล็อก `fx` ผิด | ชนิดที่มี `sparkle shine flame`; `at` ต้องเป็นวลีในบทพากย์ |
| สติ๊กเกอร์เซนเซอร์ (QR) ลอยเยื้องไปครึ่งตัว หน้ายิ้มไม่ตรงตัวสติ๊กเกอร์ | libass ยึด `\p1` drawing ด้วย bounding box ของ drawing เองเมื่อใช้ `\an5` — **แก้โค้ดแล้ว 2026-11-28** (ทุกเลเยอร์ยึด `\an7`) | render ซ้ำ `tts_only_render.py --reuse-voice --force` (0 API); ตรวจ `output/_frames/verify/<STEM>_censor.jpg` |
| สติ๊กเกอร์ไปตามนิ้ว/โต๊ะ หรือ QR โผล่ในบางช่วง | กรอบ seed อ่านคลาดจากภาพย่อ (0.05–0.08 ของจอ) / ป้ายถูกบัง-เบลอนาน ๆ แล้ว tracker ยึดของอื่น | วาดกรอบ seed ลงเฟรมซูมเพื่อตรวจ ใช้กรอบป้ายทั้งป้าย · ช่วงที่ป้ายหายใช้ seed ที่สอง + `since`/`until` · ดู `censor Ns` เทียบความยาวคลิป |
| render ค้างที่ `Aligning words with Whisper` นานผิดปกติ | การเรียก GPU ค้าง (พบครั้งเดียว รอบ 2026-11-28 — replay ปกติ) | **แก้โค้ดแล้ว**: `transcribe()` มีเดดไลน์ 240 วิ คลิปนั้นล้มแล้ว batch เดินต่อ → `tts_only_render.py --reuse-voice --force <STEM>` (0 API) |
| ปกเปิดทับชื่อสินค้าบนซอง / ทับหน้าคน | คลิปที่มีพรีเซนเตอร์: layout `auto` วางปกกลางจอ; close-up ปกเต็มขนาดยังบังชื่อที่อยู่กลางจอ | `--cover-position bottom`; ชื่อสินค้ากลางจอ → เพิ่ม `--cover-scale 0.72–0.78` แล้วดูช่อง t=0.3/1.2 ใน `_moments.jpg` |
| สติ๊กเกอร์เซนเซอร์ชิดขอบเฟรมแล้วเผย QR | ป้ายแกว่งไปริมเฟรม ตำแหน่งที่ map ได้เลยขอบออกไป | **แก้โค้ดแล้ว** (จุดกึ่งกลางสติ๊กเกอร์อยู่ในเฟรมอย่างน้อย 80% ของครึ่งขนาด) · ตรวจด้วย `tts_only_qr_audit.py` + `_censor.jpg` |
| คลิปพูดเอง (`"audio": "speech"`): ซับเหลื่อม / หาย (`cues N/M`) | ถอดเสียงรอบเดียวบนแทร็กที่ตัดแล้ว — ช่วงที่ Whisper ฟังพลาดทำให้จับคู่คำผิดตำแหน่ง | **แก้โค้ดแล้ว**: ถอด 4 หน้าต่าง × 2 แทร็ก (`tts_only_asr.transcribe_chunks(passes=4)`) แล้วจับคู่คำด้วย DP (`subtitles/word_align.py`) → render ซ้ำ (0 API) |
| render ล้มด้วย `Segmentation fault` หลัง `Aligning words with Whisper` | OpenCV Haar (หาหน้า) ในโปรเซสที่เพิ่งรัน PyTorch ทับกัน | **แก้โค้ดแล้ว**: หาหน้าในโปรเซสลูก (`python -m sj88_autocute.cover.detection`) + Whisper โหลด/ถูกเรียกบนเธรดเดียว (`tts_only_asr._on_inference_thread`) |
| คลิปกลางคืน/โพลย์มืดยังมืดแม้ใส่ `--exposure auto` | เป้าเดิมดันขึ้น 132 เสมอ และนับพิกเซลหลอดไฟ (≥235) เป็นไฮไลต์แตก จึงลด gamma | **แก้แล้ว**: `final_target` = min(132, mean × 1.5) และ `choose_exposure` นับพิกเซลที่แตกใหม่เฉพาะต่ำกว่า `NEAR_WHITE` 235 |
| `darker than its exposure target` จาก `tts_only_verify.py` | output มืดกว่าเป้าหมายของ `--exposure auto` (ไม่ได้ใส่ธง / โทนสีกินความสว่าง) | ใส่ `--exposure auto` ใน `args` ของคลิปแล้ว render ซ้ำ `--reuse-voice --force` (0 API) · อ่าน `branding.exposure` ใน manifest |
| `fx N/M` (event ที่ใส่ `seed_at` ถูกตก) | วลี `at` ไม่อยู่ใน cue หรือช่วงเวลาของ event ไม่มีวัตถุในภาพ | ดู `output/_frames/verify/<STEM>_fx.jpg` แก้วลี/เวลา แล้ว render ซ้ำ (0 API) |
| เพิ่ม drawing ลง style ซับแล้วเป็นกล่องสี่เหลี่ยม | style `Default` ใช้ `BorderStyle 3` (opaque box) ซึ่งวาดกล่องทับ drawing ด้วย | ใช้ style `BorderStyle 1` เช่น `SJ88FX` ที่ Product FX เพิ่มให้อัตโนมัติ |
| คลิปมืดกว่าต้นฉบับ | `vignette` ในโทนสีลดความสว่างเฉลี่ยบนจอแนวตั้ง: `film_moody` ≈ −25%, `appetizing_warm` ≈ −10%, `viral_vivid` ≈ −12% (วัดบนเฟรมเทากลาง 1080x1920; สองโทนหลังลด vignette เป็น PI/8 เมื่อ 2026-11-28 — ก่อนลดจะ −17% / −15%; `standard`/`tech_punch` ≈ 0, `clean_beauty` +13%, `teal_orange` ≈ +1–3%) — `teal_orange` รุ่นแรก (vignette PI/5.5) มืดลง 23% จนผู้ใช้ขอเพิ่มความสว่าง · **ปรับแล้ว 2026-11-27** และมี test กันไว้ | เปลี่ยน `--look` หรือปรับตัวเลขใน `COLOR_LOOK_PRESETS` แล้ว render ซ้ำ `--reuse-voice --force` (0 API) · ตั้งแต่ 2026-11-28 ใส่ `--exposure auto` ทุกคลิป จึงชดเชยความมืดของโทนสีให้อัตโนมัติ |

### 2.12 `RuntimeError: ดึงเฟรมท้ายสำหรับ CTA End-Card ไม่สำเร็จ` (แก้แล้วตั้งแต่ 2026-11-27)
- **สาเหตุ (เดิม):** ขั้นต่อ CTA End-Card หาเฟรมสุดท้ายที่เวลา `ความยาวรวมของไฟล์ − 0.12 วิ` แต่ความยาวรวมเป็นของ stream เสียง — เมื่อ**เสียงยาวกว่าภาพ**แม้เพียง ~0.1 วิ (เช่น เสียง 19.685 วิ ภาพ 19.567 วิ) จะหาเฟรมไม่เจอแล้ว render ล้มหลังเสียง TTS ถูกเจนไปแล้ว
- **ทางแก้ (อยู่ในโค้ดแล้ว):** `append_cta_end_card` ถามความยาวของ stream วิดีโอจาก ffprobe (`_video_stream_duration`) แล้วหาเฟรมท้ายจากค่านั้น — ทดสอบโดย `tests/test_end_card_tail_frame.py`
- **ถ้า render ล้มหลังเจนเสียงด้วยเหตุอื่น:** ใน TTS-only Workflow ให้รัน `tts_only_render.py --content … --out … --reuse-voice <STEM>` — เสียงที่เจนไว้ถูกบันทึกเป็น `tts_take.json` ทันทีหลังเรียก TTS จึงไม่เสียโควต้าเพิ่ม

### 2.13 `low_tts_asr_similarity_0.4x` ทั้งที่เสียงอ่านครบทุกวลี (แก้แล้วตั้งแต่ 2026-11-27)
- **สาเหตุ (เดิม):** `text_similarity` ใน `qa_verify.py` เรียก `difflib.SequenceMatcher` แบบ `autojunk=True` — สำหรับข้อความยาวกว่า 200 ตัวอักษร difflib จะถือว่าสระ/วรรณยุกต์ไทยที่ซ้ำบ่อยเป็น "junk" ทำให้คะแนนตกลงมาก (take จริงคล้าย 0.90 ถูกรายงานว่า 0.435) และอาจไปกระตุ้นการเจนเสียงซ้ำ (self-retry) โดยไม่จำเป็น
- **ทางแก้ (อยู่ในโค้ดแล้ว):** ใช้ `autojunk=False` — ค่าที่ได้ตรงกับความคล้ายจริง (0.90 สำหรับ take เดิม) · ทดสอบใน `tests/test_tts_only_workflow.py`
- **ถ้าเจอค่าต่ำบน render ที่ทำก่อนแก้โค้ด:** ไม่ต้องเจนเสียงใหม่ — รัน `tts_only_render.py --reuse-voice --force` (0 API) แล้วตรวจ `tts_only_verify.py --asr` ซ้ำ
- ถ้าค่ายังต่ำบนโค้ดใหม่ ให้เทียบ transcript ใน `state.json` (`asr_observed`) กับบทก่อนเจนเสียงซ้ำ — ตัวสะกดพ้องเสียง (ซอง→สอง, รส→รถ) ถือว่าปกติ
