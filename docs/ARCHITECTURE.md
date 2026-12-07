# 🏛️ Architecture & Engineering Internals — SJ88 AutoCute v6 (+ Reliability Wave)

เอกสารอธิบายสถาปัตยกรรมภายในเชิงลึกครบทุกโมดูล (`29` โมดูล runtime ใน `src/sj88_autocute/` + `2` entry points ใน `scripts/`) พร้อมกลไกอัลกอริทึมสำคัญสำหรับการพัฒนาต่อและดีบัก

> อัปเกรดความทนทาน / ประสิทธิภาพ / typed contracts ฉบับละเอียด: **[RELIABILITY_AND_PLATFORM_UPGRADES.md](RELIABILITY_AND_PLATFORM_UPGRADES.md)**

---

## 1. แผนผังโมดูลทั้งหมด (29 Core Modules + 2 Scripts)

| หมวด | ไฟล์ | หน้าที่และความรับผิดชอบหลัก |
| :--- | :--- | :--- |
| **Entry Points** | `scripts/autocute.py` | CLI Parser 12 Subcommands, 100+ Flags, Explicit-Flag Precedence, Summary Formatter |
| | `scripts/mcp_server.py` | Zero-Dependency JSON-RPC 2.0 Stdio MCP Server (9 Typed Tools) + Whisper warm on `initialize` |
| **Orchestration** | `pipeline.py` | Facade: `run_draft` / `run_autocute` / `run_translate` + re-export API สาธารณะ (CLI/MCP เข้าทางนี้) |
| | `config_model.py` | `AutoCuteConfig`, `PRESET_FIELDS`, `validate_config_enums`, apply/save preset, variant rotations |
| | `pipeline_ops.py` | Key ring helper, cover-line resolve, **parallel dialogue TTS**, BGM mood resolve, SHA256 |
| | `overlay_burn.py` | `render_overlays_and_burn` — ASS + bilingual + keyword pop + logo + CTA + NVENC/x264 burn |
| | `iterate.py` | Smart 3-Tier: `run_restyle` (T0) + `run_patch` (T0/T1) อ่าน `state.json` ผ่าน contracts |
| | `factory.py` | `run_batch` (SHA256 resume + path sanitize) + `run_watch` inbox daemon |
| | `config.py` | โหลด `.env` (UTF-8), **`ApiKeyRing` cooldown / Retry-After / sticky success**, ค้นหา `ffmpeg`/`ffprobe` และฟอนต์ไทย |
| | `contracts.py` | TypedDict: Vision / Cue / CacheState v1 / Manifest v1 / Timeline v1 + load/dump/migrate |
| | `logging_util.py` | Structured `logging` (`get_logger`) สำหรับ pipeline/factory/ops |
| | `timeline.py` | `parse_export_matrix`, `export_timeline_json`, `load_timeline_json` (`sj88.autocute.timeline.v1` + validate) |
| **AI Vision & Copy** | `vision_script.py` | Gemini 3.8 Vision: วิเคราะห์เฟรม, OCR ชื่อสินค้า, หา `product_boxes` (ROI), เขียนสคริปต์, Callouts, Social Pack, Hook A/B/C Variants, Dialogue (`A:`/`B:`), `tighten_script_to_fit` |
| | `compliance.py` | กฎ Regex ตรวจโฆษณาไทย (`_FDA_RULES`, `_TIKTOK_SHOP_RULES`, `_SHOPEE_RULES`) + `auto_rewrite_compliant` |
| | `spoken_hook.py` | ดึงประโยคเปิด (Hook) 1–3 บรรทัดจากบทพูดเมื่อไม่ใช้ Vision cover |
| | `translator.py` | 7 โปรไฟล์ภาษา (`th/en/zh/ja/ko/vi/id`), Whisper transcribe, Gemini localized script adaptation, `translate_cues_bilingual` |
| **Voice & Audio** | `google_tts_38.py` | Gemini Interactions API (`gemini-3.8-flash-tts`), 30 เสียง, 11 Tone Profiles, multi-lang style prompt, PCM→WAV |
| | `thai_normalizer.py` | Dual-Track Normalizer: แปลงแบรนด์อังกฤษ, หน่วย (`ml/kg/cm`), เปอร์เซ็นต์, `x2`, IP68, วันที่ไทย, เงินบาท `฿` สำหรับ TTS โดยคงข้อความแสดงผลเดิม |
| | `audio_dsp.py` | 4 Vocal Master Presets (`tiktok_punch/broadcast/podcast_warm/asmr_soft`), FFmpeg `amix:normalize=0` + Sidechain Ducking + Post-Mix `loudnorm`, Silence Trim + Denoise, Procedural SFX (`pop/whoosh/chime`), Dialogue WAV Concat |
| | `voice_lab.py` | Parallel Voice Audition Lab + `audition.html`, Thai Delivery Style Translator (`ผู้หญิงวัยรุ่น สดใส` → English style directives), Procedural Mood BGM Synthesizer (`upbeat/lofi/cooking/luxury`) |
| **Video & CV** | `media.py` | `probe_video`, **`extract_frames` (single-pass + parallel seek fallback)**, `plan_beat_synced_cuts`, `plan_autocute_*`, `plan_abroll_segments`, `compute_autofit_pacing`, `render_cut` (NVENC→libx264 fallback), `composite_green`, `mux_video_and_audio` |
| | `shot_scorer.py` | OpenCV Laplacian sharpness + brightness/contrast + HSV histogram scene diff: หา `usable_start..usable_end`, `best_hook` 2 วิ, และ `rescue_filter` |
| | `photo_reel.py` | `discover_input_media`, `render_photo_reel` (Ken Burns + `xfade`), `overlay_brand_logo` (PNG/WebP), `append_cta_end_card` (Blurred hold + Animated CTA) |
| | `highlights.py` | `transcribe_timestamped_segments`, `select_viral_highlights` (Gemini ranker; **empty `ApiKeyRing` → instant fallback**), `extract_subclip`, `run_clip_highlights` |
| **Overlays & Motion** | `cover.py` | คลังปก Voice8 55 แบบ + Custom Cover, 3-Dir OpenCV Face Detector (multi-frame confirmation) + Product ROI Adaptive Placement, Visual Callout Pills, Watermark, Cover Preview JPG |
| | `subtitles.py` | PyThaiNLP `newmm` + EXTRA_WORDS, Clause-Aware WordSub, Keyword Pop, Dual-Track Alignment, Bilingual ASS/SRT, burn, **`warmup_whisper` / process cache** |
| | `text_anim.py` | 9 Kinetic Enter/Hold/Exit Motion Presets (`slide_alt`, `slide_lr`, `slide_rl`, `whip_pan`, `slide_up`, `drop_in`, `zoom_pop`, `pop`, `none`), 2-Phase Centisecond Handoff, `\fax` Motion Shear |
| | `platform_safe.py` | โปรไฟล์ Safe-Zone + UI HUD Rects สำหรับ `tiktok`, `reels`, `shorts`, `clean` + Aspect Resolver (`9:16/4:5/1:1/16:9`) + `compute_smart_reframe_center` |
| **QA, Ops & Reports** | `qa_verify.py` | Automated QA Gate (`audit_audio_levels` ebur128/volumedetect, SRT/Copy/Price Guard, ASR similarity, Early/Late Pixel Diff Cover Check, Aspect-Preserving 5-Panel QA Contact Sheet + Platform HUD) |
| | `batch_report.py` | Social Pack Writer (deduplicated hashtags), Interactive `report.html` QA Gallery, Atomic Verified ZIP (`SHA256SUMS.txt`), CSV/JSON/Folder Batch Discovery |
| | `agent_ops.py` | `run_doctor`, Atomic SQLite `allocate_sku_stem`, **`append_usage_log` (`sj88.autocute.usage.v1` + `estimated_usd`)**, **`sanitize_job_dirname` / `resolve_under_directory`**, usage summarize |

---

## 2. Smart 3-Tier Cache Architecture (`restyle` / `patch` / `render`)

ทุกครั้งที่รัน `render` (หากไม่ใส่ `--no-cache`) ระบบจะบันทึกแคชลง `output/.cache/<stem>/` ประกอบด้วย **`state.json` (schema `sj88.autocute.cache_state.v1`)**, `cut_base.mp4`, `muxed.mp4` และ `opening_frames/` ทำให้แก้ไขงานแบบแบ่งชั้นได้โดยไม่ต้องเริ่มใหม่ตั้งแต่ต้น:

```mermaid
flowchart LR
    T0["Tier 0: restyle / patch (Overlay Only)\nเปลี่ยนปก, อนิเมชั่น, ซับ, แพลตฟอร์ม, โลโก้, CTA\nใช้ muxed.mp4 + anchors เดิม\n~4-13s · 0 Vision · 0 TTS · 0 Whisper"]
    T1["Tier 1: patch (Audio/Script Change)\nเปลี่ยนเสียงพากย์, อารมณ์, สคริปต์, BGM, SFX\nใช้ cut_base.mp4 + Vision ROIs เดิม\n~12s · 0 Vision · 0 Video Cut"]
    T2["Tier 2: render (Full Pipeline)\nวิเคราะห์ Vision ใหม่ + ตัดภาพ + พากย์ + เบิร์น\nใช้ --from-draft หรือ --from-timeline ลดต้นทุนได้"]
    T0 -. "หากเปลี่ยนเสียง/สคริปต์" .-> T1
    T1 -. "หากเปลี่ยนฟุตเทจ/โหมดตัด" .-> T2
```

---

## 3. อัลกอริทึมหลักเชิงลึก (Deep-Dive Technical Algorithms)

### 3.1 Commercial Vocal Mastering & การแก้บั๊ก `amix -6 dB` (`audio_dsp.py`)
ใน FFmpeg ฟิลเตอร์ `amix` มีค่าเริ่มต้น `normalize=1` ซึ่งจะหารความดังแต่ละแทร็กด้วยจำนวนอินพุต (`1/2 = -6.02 dB`) ทำให้เมื่อผสม BGM เสียงพากย์จะตกลงจาก `-15 LUFS` เหลือ `-21.3 LUFS`
- **วิธีแก้ถาวรใน v5**:
  1. ปรับ EQ + Compression + Loudnorm บนเสียงพูดตามพรีเซ็ต (`tiktok_punch` = `-14.5 LUFS`, `broadcast` = `-14.0 LUFS`, `podcast_warm` = `-16.0 LUFS`, `asmr_soft` = `-16.5 LUFS`)
  2. กดเสียง BGM ด้วย `sidechaincompress=threshold=0.02:ratio=6:attack=35:release=260` โดยใช้เสียงพูดเป็น sidechain key
  3. ผสมเสียงด้วย **`amix=inputs=2:duration=first:dropout_transition=0:normalize=0`** แล้วผ่าน **`loudnorm=I={target_lufs}:TP=-1.5:LRA=8`** + **`alimiter=limit=0.98`** อีกชั้น
  - ผลลัพธ์จริง: เสียงพากย์ผสม BGM + SFX คงที่ระดับ **`-14.3 .. -14.5 LUFS`** และ True Peak `-3.8 .. -4.1 dBFS` (Zero Clipping)

### 3.2 Dual-Track Thai Normalizer & Zero-Drift Alignment (`thai_normalizer.py` + `subtitles.py`)
- ปัญหาคลาสสิกของซับไทย: สคริปต์บนจอเขียน `ซอส PURE FOODS สูตรเผ็ด X2 500 ml` (33 ตัวอักษร) แต่ TTS อ่านว่า `ซอส เพียวฟู้ดส์ สูตรเผ็ด คูณสอง ห้าร้อย มิลลิลิตร` (50 ตัวอักษร) หากเทียบอักขระตรงๆ ซับคำหลังๆ จะเพี้ยนเวลา (drift)
- **กลไกแก้ใน SJ88**:
  1. `normalize_for_tts()` สร้างข้อความ 2 แทร็กพร้อมกัน: `display_text` (โชว์บนจอ) และ `tts_text` (ส่งให้ Google TTS 3.8)
  2. `build_cues()` จับคู่ลำดับคำจาก Whisper anchors เข้ากับ `tts_text` ก่อนผ่าน `difflib.SequenceMatcher` แล้ว map ตำแหน่งสัดส่วนกลับไปยัง `display_text` ที่จุดยึดคำที่ตรงกัน ทำให้คำหลังสัญลักษณ์ (`X2`, `500 ml`) ล็อกเวลาเป๊ะ `±0.05s`

### 3.3 Clause-Aware Thai WordSub & Keyword Pop-Highlight (`subtitles.py`)
- ใช้ `pythainlp` (`newmm`) เสริมด้วยคลังคำประสม `EXTRA_WORDS` (`ซอสเคลือบไก่`, `เพียวฟู้ดส์`, `เผ็ดจี๊ด`, `จัดเต็ม`, `กลมกล่อม`, `ทำง่าย`, `แค่คลุก`, `หอมฉ่ำ`, `ต้องลอง`)
- **กฎตัดวลี (Clause-Aware Chunker)**:
  - หากคำสุดท้ายของคิวอยู่ใน `_DANGLING_TAIL_WORDS` (`แค่`, `หรือ`, `ก็`, `กับ`, `ของ`, `ที่`, `ความ`, `การ`, `ผู้`, `นัก`, ...) จะ **ดึงคำนั้นไปขึ้นต้นคิวถัดไป** แทนการปล่อยลอย
  - หากคำแรกของคิวถัดไปเป็นคำสร้อย/ขยายสั้นใน `_ATTACH_PREV_WORDS` (`จี๊ด`, `เต็ม`, `เลย`, `นะ`, `ค่ะ`, `มาก`, `สุดๆ`) จะ **ดึงกลับมาติดคิวก่อนหน้า**
- **Keyword Pop-Highlight**: ตรวจจับคำขายใน `_POWER_KEYWORDS`, ตัวคูณ (`X2`), เปอร์เซ็นต์ (`100%`), ปริมาณ (`500 ml`) หรือรายการคำที่ผู้ใช้ระบุ แล้วแทรก `\1c&H004D4DFF&` (แดงสดบนธีมเหลือง/คาราโอเกะ) หรือ `\1c&H004DE8FF&` (ทองสดบนธีมขาว/กล่องดำ) โดยไม่ทำลายแท็ก `\kf`

### 3.4 Kinetic 2-Phase Centisecond ASS Motion Engine (`text_anim.py`)
- เนื่องจากข้อกำหนด ASS v4+ อนุญาตให้มี `\move(...)` ได้เพียง **1 ครั้งต่อ 1 `Dialogue:` event** การทำอนิเมชั่น **วิ่งเข้า + หยุดอ่าน + วิ่งออก** ต้องแยก 2 เฟสที่รอยต่อระดับ `centisecond (0.01s)` เดียวกันพอดี (`p1_end == p2_start`):
  1. **Phase 1 (Enter + Hold)**: `[eff_start_cs, exit_cs]` ใช้ `\move(x+dx_in, y+dy_in, x, y, 0, in_ms)` + `\fad(fade_in, 0)` + (optional `\fax` สำหรับ `whip_pan` หรือ `\fscx/\fscy` สปริงสำหรับ `zoom_pop`) — หลังจาก `in_ms` ตัว `libass` จะล็อกข้อความไว้ที่ `(x, y)` นิ่งสนิทจนถึง `exit_cs`
  2. **Phase 2 (Exit)**: `[exit_cs, end_cs]` ใช้ `\move(x, y, x+dx_out, y+dy_out, 0, out_ms)` + `\fad(0, fade_out)` โดยสำหรับซับคาราโอเกะจะใช้ `exit_text` ที่ไม่มี `\kf` (คงสีคำไฮไลท์ไว้ครบ) จึงไม่เกิดอาการสีคาราโอเกะกะพริบย้อนกลับ
  3. **Shape-Text Lockstep**: กรอบป้าย `\p1` (`\an7`) และข้อความ (`\an5`) ใช้ `(dx_in, dy_in)` / `(dx_out, dy_out)` / `stagger_cs` ชุดเดียวกัน 100% ทำให้กรอบ ริบบิ้น เงา ขอบนอก และตัวหนังสือเคลื่อนที่ติดกันเป็นชิ้นเดียวทุกเฟรม

### 3.5 Adaptive 3-Dir Face + Product ROI Layout (`cover.py`)
1. รัน OpenCV `haarcascade_frontalface_alt2` + `haarcascade_profileface` (ปกติ + กลับด้านซ้าย/ขวา) บนเฟรมเปิดคลิป 6 เฟรม กรองเฉพาะใบหน้าที่ยืนยันข้ามเฟรม (`confirmed`) เพื่อกันจับผิด (เช่น จานอาหาร/โคมไฟ)
2. รวมกับ `product_boxes` จาก Gemini Vision และแถบซับไตเติล + โซน UI HUD ของแพลตฟอร์ม (`platform_safe.py`)
3. ค้นหาตำแหน่งวางปก 3 ขั้นตอน: **Stage 1 (Standard)** → **Stage 2 (Shifted)** → **Stage 3 (Scaled 0.88/0.78/0.72)** พร้อมข้อบังคับห้ามดึงปกลงไปทับจานอาหาร/สินค้าเต็มเฟรมกลางจอ

### 3.6 Auto-Fit Pacing Controller (`media.py`)
คำนวณอัตราส่วน `ratio = (raw_voice_dur + tail_pad_sec) / source_video_dur`:
- `0.90 <= ratio <= 1.03`: `natural_fit` (ความเร็วเดิม 1.0x)
- `1.03 < ratio <= 1.15`: `voice_speed_fit` (เร่งเสียงพูดนุ่มนวล 1.04x–1.14x)
- `1.15 < ratio <= 1.24`: `voice_plus_video_fit` (เร่งเสียง + ชะลอวิดีโอเล็กน้อย `video_tempo >= 0.88x` กันวนลูป)
- `ratio > 1.24`: ตั้งธง `needs_script_tighten=True` ให้ Gemini กระชับสคริปต์แล้วพากย์ใหม่ 1 รอบ
- `ratio < 0.90`: `video_tempo_preserve_ending` (เร่งวิดีโอสูงสุด `1.12x` เพื่อรักษาซีนจบสำคัญของคลิปไว้ครบ)

### 3.7 ApiKeyRing Cooldown & Sticky Success (`config.py`)
- แต่ละสล็อตมีสถานะ: available / cooldown (จาก `Retry-After` หรือ transient) / invalid (401/400/404)
- `mark_success` ทำให้รอบถัดไป sticky ไปที่คีย์ที่เพิ่งสำเร็จ
- TTS (`google_tts_38`) และ Vision (`vision_script`) ใช้ schedule 2 รอบบนคีย์ที่ยังใช้ได้

### 3.8 Frame Extraction Strategy (`media.extract_frames`)
1. พยายาม **single-pass** FFmpeg (fps/select บนช่วงเวลา)
2. หากไม่ครบ → **parallel seek** ทีละ timestamp (thread pool)
3. ใช้ทั้ง Vision (6–8 เฟรม), reframe preview, และ opening cover frames

### 3.9 Typed Cache / Manifest Contracts (`contracts.py`)
- `dump_cache_state` / `load_cache_state` บังคับฟิลด์จำเป็น (`stem`, `width`, `height`, `final_duration`, `muxed_mp4`, `display_script`) และ stamp `sj88.autocute.cache_state.v1`
- Legacy `state.json` ที่ไม่มี schema ยังโหลดได้ (migrate in-memory)
- `stamp_manifest` → `sj88.autocute.manifest.v1`
- ดูรายละเอียดเต็มใน [RELIABILITY_AND_PLATFORM_UPGRADES.md](RELIABILITY_AND_PLATFORM_UPGRADES.md) หมวด #8 และ #10
