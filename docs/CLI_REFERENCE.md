# 📖 CLI & Schema Reference — SJ88 AutoCute v5

เอกสารอ้างอิงฉบับสมบูรณ์ของ **12 Subcommands**, **ทุก CLI Flag (100+ แฟล็ก)** และ **โครงสร้างไฟล์ JSON/CSV ทั้งหมด** ที่รองรับใน `scripts/autocute.py`

```powershell
py -3.11 scripts/autocute.py [command] [flags...]
# หากละเว้น [command] ระบบจะใช้ `render` โดยอัตโนมัติ
```

---

## 1. สรุปทั้ง 12 Subcommands

| Subcommand | หน้าที่หลัก | แฟล็กสำคัญที่ใช้งานร่วม |
| :--- | :--- | :--- |
| `render` *(default)* | เรนเดอร์เต็มระบบจากวิดีโอหรือโฟลเดอร์รูปภาพ (Photo-to-Reel) | `--input`, `--output`, `--preset`, `--platform`, `--text-anim`, `--audio-master`, `--bgm-mood`, `--sfx`, `--compliance`, `--export-matrix`, `--bilingual-sub`, `--end-card`, `--zip` |
| `draft` | วิเคราะห์ภาพด้วย Gemini Vision + สร้างสคริปต์/Social Pack + ภาพพรีวิวปกจริง `*_cover_preview.jpg` (0 TTS) | `--input`, `--output`, `--preset`, `--platform`, `--variants`, `--note` |
| `restyle` | **Tier 0** เบิร์นปก/อนิเมชั่น/ซับ/แพลตฟอร์ม/โลโก้/CTA ใหม่จากแคชเดิม (~4–13 วิ, 0 API/TTS) | `--cache`, `--output`, `--text-anim`, `--sub-anim`, `--anim-speed`, `--cover-style`, `--cover-lines`, `--cover-custom`, `--sub-style`, `--platform`, `--end-card`, `--suffix` |
| `patch` | แก้เฉพาะจุดอัจฉริยะ: **Tier 0** (ทับข้อความอย่างเดียว) หรือ **Tier 1** (เปลี่ยนเสียง/สคริปต์/BGM ใช้ `cut_base.mp4` เดิม) | `--cache`, `--output`, `--voice`, `--delivery-style`, `--script`, `--bgm-mood`, `--sfx`, `--text-anim`, `--cover-style`, `--platform`, `--suffix` |
| `audition` | สังเคราะห์เสียงตัวอย่าง 2–6 เสียงขนานกัน + สร้างหน้าเว็บฟังเทียบ `audition.html` | `--text`, `--voices`, `--tone-profile`, `--delivery-style`, `--target-lang`, `--output` |
| `translate` | ถอดเสียงคลิปต่างประเทศ → แปลให้พอดีความยาว → พากย์ทับในภาษาปลายทาง + ซับ 1–2 ภาษา | `--input`, `--output`, `--source-lang`, `--target-lang`, `--bilingual-sub`, `--voice`, `--platform` |
| `clip-highlights` | ตัดคลิปรีวิวยาว/ไลฟ์สด/พอดแคสต์เป็นคลิปสั้นไวรัล N ช่วงพร้อมปก ซับ และ HTML Gallery | `--input`, `--output`, `--highlights`, `--hl-min`, `--hl-max`, `--audio-mode`, `--source-lang`, `--platform`, `--text-anim` |
| `compliance` | ตรวจคำต้องห้าม TikTok Shop / Shopee Video / อย. ไทย (+ รีไรท์ปลอดภัยอัตโนมัติ) | `--text` / `--script` / `--script-file`, `--cover-lines`, `--end-card`, `--compliance`, `--auto-safe-rewrite` |
| `batch` | ผลิตคลิปจำนวนมากจากโฟลเดอร์สินค้า, ไฟล์ `.csv` หรือ `.json` พร้อมข้ามงานเดิมด้วย SHA256 | `--input`, `--output`, `--preset`, `--resume`, `--zip` |
| `watch` | เฝ้าโฟลเดอร์ `--inbox` ตัดต่อไฟล์ที่โยนเข้ามาใหม่ให้อัตโนมัติ | `--inbox`, `--output`, `--preset`, `--interval`, `--once` |
| `doctor` | ตรวจความพร้อมเครื่อง (Python packages, FFmpeg/NVENC, CUDA/Whisper, ฟอนต์ไทย, ดิสก์, คีย์ API) | `--output`, `--ping-api`, `--json` |
| `verify` | ตรวจคุณภาพไฟล์ MP4/SRT เดี่ยวๆ (LUFS, Peak, คำตกหล่น, ราคาอ้างลอย, QA Contact Sheet) | `--video` / `--input`, `--srt`, `--script`, `--platform`, `--output` |

---

## 2. ตารางแฟล็กทั้งหมดแบ่งตามหมวดหมู่

งานหลังพากย์ที่ต้องการ MP4 สองชุด ใช้ `py -3.11 scripts/cta_two_sets_workflow.py --input <โฟลเดอร์ MP4>` เพื่อส่งชุดมีคำชวนกดตะกร้าและชุดตัดคำชวนทั้งเสียงกับซับ [เงื่อนไขอินพุต ตัวเลือก และวิธีตรวจ](CTA_TWO_SETS_WORKFLOW.md)

### 2.1 Core I/O, Presets, Variants, Matrix, Timeline & SKU

| Flag | Type / Choices | Default | คำอธิบาย |
| :--- | :--- | :--- | :--- |
| `--input` | `path` | `input` | ไฟล์วิดีโอ, โฟลเดอร์วิดีโอ, โฟลเดอร์รูปภาพ (Photo-to-Reel) หรือไฟล์ `.csv`/`.json` (สำหรับ `batch`) |
| `--output` | `path` | `output` | โฟลเดอร์บันทึกผลลัพธ์ทั้งหมด |
| `--outputs` | `int \| max` | `1` | จำนวนคลิปที่สร้างต่ออินพุต หรือ `max` เพื่อคำนวณจำนวนคลิปสูงสุดไม่ซ้ำฟุตเทจ (AutoCute Max) |
| `--variants` | `1..3` | `1` | สร้าง Hook A/B/C Split-Test 1–3 เวอร์ชันจากคลิปเดียวกันใน **1 Vision Call** (สลับเสียง & ปกอัตโนมัติ) |
| `--sku` | `str` | `""` | ตั้งชื่อไฟล์อัตโนมัติแบบ Atomic SQLite `{sku}_{YYYYMMDDHHMM}_v{n}` กันไฟล์ทับกัน |
| `--preset` | `path` | `""` | โหลด Brand Preset JSON (แฟล็กที่พิมพ์ระบุเองบน CLI จะชนะค่าใน Preset เสมอ) |
| `--save-preset` | `path` | `""` | บันทึกการตั้งค่าปัจจุบันเป็นไฟล์ Brand Preset JSON |
| `--from-draft` | `path` | `""` | ใช้ไฟล์ `*_draft.json` เพื่อข้ามการเรียก Gemini Vision ซ้ำ |
| `--from-timeline` | `path` | `""` | ใช้ไฟล์ `*_timeline.json` ที่แก้ไขสคริปต์/ช็อต/Callout/SFX แล้วมาเรนเดอร์ซ้ำ |
| `--export-matrix` | `csv` | `""` | แตกหลายแพลตฟอร์ม/สัดส่วนในคำสั่งเดียว (0 Extra TTS!) เช่น `tiktok,reels,shorts` หรือ `tiktok:9:16,reels:4:5,clean:1:1` |
| `--cache` | `path` | `""` | โฟลเดอร์แคช `output/.cache/<stem>` สำหรับคำสั่ง `restyle` และ `patch` |
| `--suffix` | `str` | `""` | คำต่อท้ายชื่อไฟล์ผลลัพธ์ของ `restyle` (default `restyled`) / `patch` (default `patched`) |
| `--no-cache` | `flag` | `False` | ลบโฟลเดอร์ `.cache/<stem>` ทิ้งหลังเรนเดอร์เสร็จ (ประหยัดพื้นที่แต่จะ `restyle`/`patch` ไม่ได้) |
| `--resume` | `flag` | `False` | ใช้กับ `batch` เพื่อข้ามงานที่เรนเดอร์สำเร็จแล้วโดยเช็กจาก SHA256 checkpoint |
| `--zip` | `flag` | `False` | แพ็กไฟล์ส่งมอบ (MP4, Thumbnail, Timeline, SRT, Script, Social Pack, QA Sheet, HTML Gallery, `SHA256SUMS.txt`) เป็น ZIP |
| `--no-html` | `flag` | `False` | ปิดการสร้างหน้า HTML QA Gallery (`output/report.html`) |
| `--ping-api` | `flag` | `False` | ใช้กับ `doctor` เพื่อยิงทดสอบคีย์ Google API จริงทุกสล็อต |
| `--inbox` | `path` | `input` | โฟลเดอร์รับไฟล์ขาเข้าสำหรับคำสั่ง `watch` |
| `--interval` | `float` | `3.0` | ช่วงเวลาตรวจไฟล์ใหม่ของ `watch` (วินาที) |
| `--once` | `flag` | `False` | รัน `watch` เพียง 1 รอบแล้วจบ (เหมาะกับ Cron/CI) |

### 2.2 Platform Safe-Zone, Aspect Reframe, Motion, Transitions & CV Shot Scorer

| Flag | Type / Choices | Default | คำอธิบาย |
| :--- | :--- | :--- | :--- |
| `--platform` | `clean \| tiktok \| reels \| shorts` | `clean` | ปรับโซนปลอดภัยของปก, Callout, ซับ, ลายน้ำ และโลโก้ให้หลบปุ่ม UI แอป |
| `--aspect` | `source \| 9:16 \| 4:5 \| 1:1 \| 16:9` | `source` | อัตราส่วนภาพปลายทาง (`9:16` = 1080×1920, `4:5` = 1080×1350, `1:1` = 1080×1080, `16:9` = 1920×1080) |
| `--fit` | `smart_crop \| blur_pad \| center` | `smart_crop` | โหมดจัดเฟรมเมื่อเปลี่ยนสัดส่วน (`smart_crop` ติดตามกรอบสินค้า/ใบหน้า, `blur_pad` ใส่พื้นหลังเบลอ) |
| `--motion` | `none \| kenburns \| dynamic` | `none` | การขยับกล้อง (`dynamic` = Ken Burns + Impact Punch-Zoom + จังหวะตัดไว 1.8–3.0 วิ) |
| `--punch-zoom` | `flag` | `False` | เปิด Impact Punch-Zoom กระแทกจังหวะตอนสลับช็อต |
| `--look` | `standard \| appetizing_warm \| viral_vivid \| clean_beauty \| tech_punch \| film_moody` | `standard` | เกรดสีภาพตามหมวดสินค้า |
| `--hook-framework` | `auto \| pain_to_payoff \| curiosity_gap \| challenge \| secret_hack \| pov_story` | `auto` | สูตรเปิดคลิปหยุดนิ้ว 3 วินาทีแรก |
| `--loop-ending` | `flag` | `False` | เขียนประโยคจบให้เชื่อมวนกลับต้นคลิปแบบ Infinite Loop |
| `--progress-bar` | `flag` | `False` | แถบ Retention Progress Bar วิ่ง 0→100% ด้านบนจอ |
| `--basket-cta` | `str` | `""` | ป้ายชี้ตะกร้าเหลืองมุมซ้ายล่างพร้อมลูกศรเด้งช่วง 3 วิท้าย (เช่น `"กดตะกร้าเหลือง!"`) |
| `--reaction-icons` | `flag` | `False` | เพิ่มไอคอนเวกเตอร์ ASS (ไฟ/ดาว/สายฟ้า) เด้งข้างคำขายบนซับ |
| `--transition` | `cut \| fade \| whip \| zoom` | `cut` | ทรานซิชันระหว่างช็อต (`xfade`) |
| `--transition-sec` | `float` | `0.22` | ความยาวทรานซิชันระหว่างช็อต (0.12–0.45 วินาที) |
| `--fit-pace` | `auto \| off` | `auto` | ปรับสปีดเสียง/เทมโปวิดีโอหรือกระชับสคริปต์อัตโนมัติเพื่อกันคลิปวนลูป |
| `--auto-trim-junk` | `flag` | `False` | ใช้ CV ตัดช่วงหัว/ท้ายคลิปที่เบลอหรือมืดสนิททิ้งอัตโนมัติ |
| `--hook-best-shot` | `flag` | `False` | ดึงช็อตที่คมชัด/สีสดที่สุดของคลิปมาเปิดหัว 2 วินาทีแรกเป็น Hook |
| `--auto-rescue` | `flag` | `False` | ตรวจจับคลิปมืด/คอนทราสต์ต่ำแล้วใส่ฟิลเตอร์แก้แสงอัตโนมัติ |

### 2.3 Video Cutting, A/B-Roll, Green Screen & Highlight Clipper

| Flag | Type / Choices | Default | คำอธิบาย |
| :--- | :--- | :--- | :--- |
| `--cut-mode` | `auto \| beat \| smart \| autocute \| abroll \| keep` | `auto` | กลยุทธ์ตัดต่อ (`auto` เลือก `beat` เมื่อพากย์ AI, `autocute` เมื่อมีหลายคลิป/หลายเอาต์พุต, `abroll` เมื่อมี `--b-roll`) |
| `--b-roll` | `path` | `""` | ไฟล์หรือโฟลเดอร์ฟุตเทจ B-Roll สำหรับตัดสลับกับ A-Roll |
| `--ab-a-sec` | `float` | `3.0` | ความยาวแต่ละช่วง A-Roll (วินาที) |
| `--ab-b-sec` | `float` | `2.8` | ความยาวแต่ละช่วง B-Roll (วินาที) |
| `--chroma-bg` | `path` | `""` | ภาพหรือวิดีโอพื้นหลังสำหรับตัดฉากเขียว (Green Screen) |
| `--chroma-key` | `hex` | `#00FF00` | สีฉากที่ต้องการเจาะออก |
| `--chroma-similarity` | `float` | `0.29` | ความกว้างช่วงสีของ chromakey |
| `--chroma-blend` | `float` | `0.04` | ความนุ่มขอบ chromakey |
| `--chroma-despill` | `float` | `0.32` | ระดับลบแสงสะท้อนสีเขียวรอบขอบตัวแบบ |
| `--target-sec` | `float` | `0.0` | ความยาวเป้าหมายสำหรับโหมด `autocute` (0 = คำนวณอัตโนมัติ) |
| `--seg-min` / `--seg-max` | `float` | `1.2` / `1.8` | ช่วงความยาวต่อช็อตในโหมด `autocute`; แผนปกติให้ความสำคัญกับจำนวนช็อตและการสลับแหล่งภาพภายใน output |
| `--seed` | `int` | `42` | ค่าสุ่มสำหรับจัดลำดับช็อต (ค่าเดิมได้ผลลัพธ์เดิมซ้ำได้) |
| `--no-color-grade` | `flag` | `False` | ปิดการแต่งสี/เพิ่มความคมอัตโนมัติ |
| `--highlights` | `1..6` | `3` | จำนวนคลิปไฮไลท์สำหรับคำสั่ง `clip-highlights` |
| `--hl-min` / `--hl-max` | `float` | `12.0` / `45.0` | ความยาวต่ำสุด/สูงสุดต่อคลิปไฮไลท์ (วินาที) |

### 2.4 Audio, Google TTS 3.8, Vocal Mastering, Mood BGM, SFX & Localization

| Flag | Type / Choices | Default | คำอธิบาย |
| :--- | :--- | :--- | :--- |
| `--audio-mode` | `ai \| original` | `ai` | `ai` = พากย์ใหม่ด้วย Google TTS 3.8, `original` = ใช้เสียงพูดต้นฉบับพร้อมตัดเงียบ+ลดนอยส์+ซับ |
| `--voice-file` | `path` | `""` | โหมด AutoClip ใช้ไฟล์เสียงพากย์ WAV/MP3 ที่อัดมาเอง (0 TTS) |
| `--dialogue` | `flag` | `False` | เปิดโหมดบทสนทนาถาม-ตอบ 2 เสียง (`A:` / `B:`) |
| `--voice` | `30 voices` | `Zephyr` | เสียงหลัก Google TTS 3.8 (ดูรายชื่อครบ 30 เสียงด้วย `--list-voices`) |
| `--voice-b` | `30 voices` | `""` | เสียงผู้พูดคนที่ 2 ในโหมด `--dialogue` |
| `--voices` | `csv` | `""` | รายการเสียงคั่นจุลภาคสำหรับหลายเอาต์พุต หรือ `audition` (เช่น `Zephyr,Laomedeia,Puck`) |
| `--tone` | `str` | `รีวิวสายกิน/ขายของ...` | บรีฟสไตล์การเขียนสคริปต์ให้ Gemini Vision |
| `--tone-profile` | `11 profiles` | `tiktok` | โปรไฟล์อารมณ์การพากย์ (`tiktok`, `friendly`, `confident_review`, `high_energy`, `playful`, `urgent`, `warm`, `premium`, `storytelling`, `explainer`, `documentary`) |
| `--delivery-style` | `str` | `""` | คำสั่งอารมณ์พากย์แบบอิสระ **พิมพ์ภาษาไทยหรืออังกฤษก็ได้** (ระบบแปลเป็น Style Instruction อัตโนมัติ) |
| `--audio-master` | `4 presets` | `tiktok_punch` | พรีเซ็ตมาสเตอร์เสียงพูด (`tiktok_punch` -14.5 LUFS, `broadcast` -14.0 LUFS, `podcast_warm` -16.0 LUFS, `asmr_soft` -16.5 LUFS) |
| `--voice-speed` | `float` | `1.0` | ความเร็วเสียงพากย์ (เช่น `1.04`, `1.08`) |
| `--voice-pitch` | `float` | `0.0` | ปรับคีย์เสียงสูง/ต่ำ (semitones เช่น `+1.0`, `-1.0`) |
| `--voice-gain-db` | `float` | `0.0` | ปรับเพิ่ม/ลดระดับเสียง (dB) |
| `--pronunciation-file` | `path` | `""` | ไฟล์พจนานุกรมคำอ่านภาษาไทยแบบกำหนดเอง (JSON) |
| `--length-scale` | `float` | `0.88` | สัดส่วนความยาวสคริปต์เทียบความยาววิดีโอ |
| `--bgm` | `path` | `""` | ไฟล์เพลงประกอบ MP3/WAV ของคุณเอง |
| `--bgm-mood` | `"" \| upbeat \| lofi \| cooking \| luxury` | `""` | สังเคราะห์เพลงประกอบปลอดลิขสิทธิ์ในตัวตามอารมณ์คลิป |
| `--bgm-volume` | `float` | `0.16` | ความดัง BGM ก่อนทำ Sidechain Ducking |
| `--no-bgm-ducking` | `flag` | `False` | ปิดการกดเสียง BGM อัตโนมัติตอนมีเสียงพูด |
| `--sfx` | `flag` | `False` | เปิดเสียงประกอบ SFX (`pop` ตอนเปิดปก/Callout, `whoosh` ตอนเปลี่ยนช็อต) |
| `--sfx-volume` | `float` | `0.20` | ระดับความดัง SFX |
| `--mix` | `replace \| mix` | `replace` | `replace` แทนที่เสียงต้นฉบับ, `mix` ผสมเสียงพากย์กับเสียงบรรยากาศเดิม |
| `--original-volume` | `float` | `0.15` | ระดับเสียงต้นฉบับเมื่อใช้ `--mix mix` |
| `--no-trim-silence` / `--no-denoise` | `flag` | `False` | ปิดการตัดเงียบ / ลดเสียงรบกวนในโหมด `--audio-mode original` |
| `--source-lang` | `str` | `""` | ภาษาต้นฉบับสำหรับ `translate`/`clip-highlights` (ว่าง = ตรวจจับอัตโนมัติ) |
| `--target-lang` | `th \| en \| zh \| ja \| ko \| vi \| id` | `th` | ภาษาพากย์ปลายทาง |
| `--bilingual-sub` | `"" \| th \| en \| zh \| ja \| ko \| vi \| id` | `""` | เพิ่มซับแปลบรรทัดที่ 2 ใต้ซับหลัก |

### 2.5 Opening Cover, Callouts, Kinetic Text Animations & Subtitles

| Flag | Type / Choices | Default | คำอธิบาย |
| :--- | :--- | :--- | :--- |
| `--no-cover` | `flag` | `False` | ปิดการใส่ปกหัวคลิป |
| `--cover-style` | `55 templates` | `quality_red_ticket` | แบบปกจากคลัง Voice8 55 แบบ (ดูทั้งหมดด้วย `--list-covers`) |
| `--cover-position` | `auto \| top \| center \| bottom` | `auto` | ตำแหน่งปก (`auto` ใช้ Adaptive 3-Dir Face + Product ROI หลบหน้า/สินค้าอัตโนมัติ) |
| `--cover-duration` | `float` | `3.0` | ความยาวแสดงปก (วินาที) เมื่อใช้โหมด `intro_3s` หรือ `custom` |
| `--cover-duration-mode` | `intro_3s \| intro_5s \| full \| custom` | `intro_3s` | รูปแบบช่วงเวลาการแสดงปก (`full` = แสดงตลอดคลิป) |
| `--cover-custom` | `json \| path` | `""` | กำหนดสีตัวอักษร/พื้นหลัง/ขอบ/ขนาดของปกแยกทีละบรรทัด (1–3 บรรทัด) |
| `--cover-source` | `vision \| spoken_hook \| manual` | `vision` | แหล่งข้อความปก (`vision` ให้ AI คิดจากภาพ, `spoken_hook` ดึงประโยคเปิดจากบทพูด) |
| `--cover-lines` | `pipe str` | `""` | กำหนดข้อความปกเองคั่นด้วย `\|` เช่น `"ซอสเคลือบไก่\|เผ็ด X2\|ลองยัง!"` |
| `--no-callouts` | `flag` | `False` | ปิดป้าย Callout ระหว่างคลิป |
| `--callout-count` | `int` | `3` | จำนวน Callout ที่ให้ Vision สร้าง (0–5) |
| `--callout-bg` | `hex` | `#C81D25` | สีพื้นหลังป้าย Callout และปุ่ม CTA End-Card |
| `--callouts` | `pipe str` | `""` | ระบุ Callout เอง เช่น `"3.2-6.0:เผ็ดจี๊ด!\|6.5-9.5:ทำง่ายแค่คลุก"` |
| `--callouts-json` | `json \| path` | `""` | ระบุ Callout จาก JSON string หรือไฟล์ JSON |
| **`--text-anim`** | `slide_alt \| slide_lr \| slide_rl \| whip_pan \| slide_up \| drop_in \| zoom_pop \| pop \| none` | **`slide_alt`** | **รูปแบบอนิเมชั่นตัวหนังสือวิ่งเข้า-ออก** สำหรับปก, Callout, ซับ และ CTA |
| **`--sub-anim`** | `""` หรือ 9 โหมดข้างต้น | `""` | แยกอนิเมชั่นเฉพาะซับไตเติล (ว่าง = ใช้ตาม `--text-anim`) |
| **`--anim-speed`** | `fast \| normal \| smooth` | `normal` | จังหวะความเร็วอนิเมชั่น (`fast` 0.72x, `normal` 1.0x, `smooth` 1.35x) |
| `--no-animate` | `flag` | `False` | ปิดอนิเมชั่นตัวหนังสือทั้งหมด (เท่ากับ `--text-anim none`) |
| `--no-subtitles` | `flag` | `False` | ปิดซับไตเติล |
| `--sub-style` | `8 styles` | `karaoke` | รูปแบบซับ (`karaoke`, `yellow_pop`, `orange_sale`, `default`, `box`, `neon`, `comic_burst`, `white_shadow`) |
| `--sub-position` | `int (5..95)` | `84` | ตำแหน่งแนวตั้งของซับเป็น % ของความสูงภาพ (ระบบปรับให้อัตโนมัติตาม `--platform` หากไม่ระบุเอง) |
| `--font-size` | `int` | `140` | ขนาดฟอนต์ซับเริ่มต้น 140px (ระบุ 0 เพื่อคำนวณตามความละเอียดภาพอัตโนมัติ) |
| `--phrase-sub` | `flag` | `False` | ปิด WordSub (แสดงเป็นวลียาวแทนคำสั้นกระชับ) |
| `--highlight-keywords` | `auto \| off \| csv` | `auto` | ไฮไลท์คำขาย/ตัวเลข/ตัวคูณ (`X2`, `100%`, `ต้องลอง`) เป็นสีแดง/ทองอัตโนมัติ |
| `--font` | `str` | `""` | บังคับชื่อฟอนต์ไทย (เช่น `Bai Jamjuree`, `Kanit`, `Prompt`) |

### 2.6 Branding, Compliance, Overrides, QA & Utilities

| Flag | Type / Choices | Default | คำอธิบาย |
| :--- | :--- | :--- | :--- |
| `--watermark` | `str` | `""` | ลายน้ำข้อความมุมปลอดภัย (หลบ HUD อัตโนมัติ) |
| `--logo` | `path` | `""` | ไฟล์โลโก้แบรนด์ PNG/WebP พื้นใส |
| `--logo-pos` | `top_right \| top_left \| bottom_right \| bottom_left` | `top_right` | มุมวางโลโก้แบรนด์ |
| `--logo-scale` | `float` | `0.14` | สัดส่วนขนาดโลโก้ (0.06–0.28) |
| `--end-card` | `str` | `""` | ข้อความหลักบนการ์ด CTA ปิดท้ายคลิป (เช่น `"กดตะกร้าเลย!"`) |
| `--end-card-sub` | `str` | `""` | ข้อความบรรทัดรองใต้ปุ่ม CTA |
| `--end-card-sec` | `float` | `1.8` | ระยะเวลาแสดง CTA End-Card (0.8–4.0 วินาที) |
| `--compliance` | `none \| tiktok_shop \| shopee \| fda_th \| all` | `none` | โปรไฟล์ตรวจคำต้องห้ามโฆษณาไทย |
| `--auto-safe-rewrite` | `flag` | `False` | ให้ Gemini รีไรท์สคริปต์/ปก/Callout/CTA ที่ติดกฎให้ปลอดภัยอัตโนมัติก่อนพากย์ |
| `--script` / `--script-file` | `str` / `path` | `""` | ระบุบทพากย์เองแทนให้ Vision เขียน |
| `--text` | `str` | `""` | ข้อความสั้นสำหรับคำสั่ง `audition` และ `compliance` |
| `--note` | `str` | `""` | บริบทสินค้าเพิ่มเติม (เช่น ชื่อแบรนด์ ราคาจริง โปรโมชันจริง เพื่อไม่ให้ QA เตือน) |
| `--no-verify` / `--no-self-retry` | `flag` | `False` | ปิด QA Gate / ปิดการพากย์ซ้ำอัตโนมัติเมื่อคะแนนความตรง ASR ต่ำกว่า 0.62 |
| `--whisper-model` / `--whisper-device` | `str` | `""` | บังคับโมเดล Whisper (`small`, `large-v3-turbo`, ...) และอุปกรณ์ (`cuda`, `cpu`) |
| `--api-keys` | `csv` | `""` | ส่งคีย์ชั่วคราวผ่าน CLI (แนะนำให้ใช้ `.env` แทนเสมอ) |
| `--list-voices` / `--list-covers` / `--list-styles` | `flag` | `False` | พิมพ์รายการเสียง / ปก 55 แบบ / สไตล์ทั้งหมด |
| `--json` | `flag` | `False` | ส่งออกผลลัพธ์คำสั่งเป็น JSON ล้วน (เหมาะสำหรับสคริปต์/Automation) |

---

## 3. โครงสร้างไฟล์ JSON / CSV ทั้งหมด (File Schemas)

### 3.1 Brand Preset (`presets/*.json`)
```json
{
  "name": "spicy_review",
  "voice": "Zephyr",
  "tone_profile": "tiktok",
  "audio_master": "tiktok_punch",
  "bgm_mood": "cooking",
  "sfx": true,
  "cover_style": "quality_red_ticket",
  "text_anim": "slide_alt",
  "anim_speed": "normal",
  "sub_style": "karaoke",
  "platform": "tiktok",
  "motion": "kenburns",
  "transition": "fade",
  "compliance": "tiktok_shop"
}
```

**Validation (Reliability Wave):** ตอน `--preset` / MCP apply preset ระบบเรียก `validate_config_enums`  
ถ้า `voice` / `cover_style` / `look` / `text_anim` / ฯลฯ อยู่นอกแคตตาล็อก หรือตัวเลขหลุดช่วง จะได้ `ValueError` ทันทีก่อน Vision/TTS  
รายละเอียด: [RELIABILITY_AND_PLATFORM_UPGRADES.md](RELIABILITY_AND_PLATFORM_UPGRADES.md) ข้อ 7

### 3.2 Editable Storyboard Timeline (`output/*_timeline.json`)
สร้างอัตโนมัติทุกครั้งที่รัน `render` — สามารถแก้ไขข้อความสคริปต์, ช่วงเวลาตัด `video_track`, หัวปก, `visual_callouts`, `sfx_track`, `branding.end_card` แล้วส่งกลับเข้า `--from-timeline` ได้เลย:
```json
{
  "schema": "sj88.autocute.timeline.v1",
  "stem": "VID_20261126_213148",
  "source_video": "input/VID_20261126_213148.mp4",
  "canvas": { "width": 1080, "height": 1920, "duration": 10.72, "platform": "tiktok", "aspect": "9:16" },
  "script": { "display": "ซอสเคลือบไก่เผ็ด X2...", "tts": "ซอสเคลือบไก่เผ็ด คูณสอง..." },
  "video_track": [
    { "src": 0, "start": 0.0, "len": 3.1, "zoom": 1.0, "cx": 0.5, "cy": 0.5, "shot": "wide_hook" }
  ],
  "cover": { "style": "quality_red_ticket", "duration_mode": "intro_3s", "lines": ["ซอสเคลือบไก่", "เผ็ด X2", "ลองยัง!"] },
  "visual_callouts": [
    { "start": 3.2, "end": 6.6, "text": "เผ็ดจริง เผ็ดจี๊ด!" }
  ],
  "subtitle_track": [
    { "start": 0.0, "end": 0.96, "text": "ซอสเคลือบไก่เผ็ด", "secondary_text": "Spicy chicken glaze" }
  ],
  "sfx_track": [{ "time": 0.08, "kind": "pop" }],
  "audio": { "voice": "Zephyr", "master_preset": "tiktok_punch", "bgm_mood": "cooking", "sfx": true },
  "branding": { "logo_applied": false, "end_card": { "applied": true, "cta_text": "กดตะกร้าเลย!" } }
}
```

### 3.3 Custom Per-Line Cover (`--cover-custom`)
```json
[
  { "color": "#FFFFFF", "background": "#D30916", "outline": "#111111", "size": 84, "outline_width": 5 },
  { "color": "#FFE84D", "background": "#1B1B1B", "outline": "#000000", "size": 72, "outline_width": 4 },
  { "color": "#111111", "background": "#FFE84D", "outline": "#FFFFFF", "size": 60, "outline_width": 3 }
]
```

### 3.4 Custom Pronunciation Dictionary (`--pronunciation-file`)
```json
{
  "PURE FOODS": "เพียวฟู้ดส์",
  "SJ88": "เอสเจแปดแปด",
  "X2": "คูณสอง"
}
```

### 3.5 Batch Factory Input (`jobs.csv` หรือ `jobs.json`)
```csv
input,name,sku,voice,platform,preset,note
input/product_a.mp4,sauce_x2,1130417,Zephyr,tiktok,presets/spicy_review.json,ซอสเคลือบไก่สูตรเผ็ด X2
input/photos_b,serum_b,1130418,Aoede,reels,,เซรั่มบำรุงผิวสูตรอ่อนโยน
```

คอลัมน์ `name` ถูก **sanitize** ก่อนสร้างโฟลเดอร์ภายใต้ `--output` (กัน `../` / path traversal)

### 3.6 Cache State (`output/.cache/<stem>/state.json`)
เขียนอัตโนมัติหลัง `render` สำเร็จ (schema `sj88.autocute.cache_state.v1`) — ใช้โดย `restyle` / `patch`  
ฟิลด์จำเป็น: `stem`, `width`, `height`, `final_duration`, `muxed_mp4`, `display_script` (+ anchors, cover, platform, …)

### 3.7 Usage Ledger (`output/.usage_log.jsonl`)
หนึ่งบรรทัด JSON ต่อคำสั่ง (`schema: sj88.autocute.usage.v1`) มี `cmd`, `tts_chars`, `vision_calls`, `whisper_sec`, `estimated_usd`, `qa_passed`, …  
ดูสรุปใน `doctor` / `summarize_usage_log`
