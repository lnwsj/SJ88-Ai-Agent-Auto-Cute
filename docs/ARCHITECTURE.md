# 🏛️ Architecture & Engineering Internals — SJ88 AutoCute v5

เอกสารอธิบายสถาปัตยกรรมภายในเชิงลึกครบทุกโมดูล (`22` กลุ่มความรับผิดชอบใน `src/sj88_autocute/`: 16 โมดูลเดี่ยว + 6 package ย่อย และอีก 2 package ของ entry points + `2` launcher scripts) พร้อมกลไกอัลกอริทึมสำคัญสำหรับการพัฒนาต่อและดีบัก

---

## 1. แผนผังโมดูลทั้งหมด (22 Core Modules + 2 Scripts)

> **กฎโครงสร้างไฟล์:** ทุกไฟล์ `.py` ใน `src/`, `scripts/`, `tests/` ต้องไม่เกิน **400 บรรทัด** (บังคับโดย `tests/test_file_size_budget.py`) โมดูลที่ใหญ่เกินถูกแยกเป็น package ย่อยตามตารางในหัวข้อ 1.1 โดย `__init__.py` ของแต่ละ package re-export ชื่อเดิมทั้งหมด — โค้ดที่ import จาก path เดิม (เช่น `from sj88_autocute.pipeline import run_autocute`) จึงทำงานเหมือนเดิมโดยไม่ต้องแก้

| หมวด | ไฟล์ | หน้าที่และความรับผิดชอบหลัก |
| :--- | :--- | :--- |
| **Entry Points** | `scripts/autocute.py` → `cli/` | Thin launcher ของ CLI; โค้ดอยู่ใน `sj88_autocute/cli/` (`parser`, `config_builder`, `handlers`, `handlers_cache`, `handlers_jobs`, `main`): CLI Parser 12 Subcommands, 100+ Flags, Explicit-Flag Precedence, Summary Formatter |
| | `scripts/mcp_server.py` → `mcp/` | Thin launcher ของ MCP Server; โค้ดอยู่ใน `sj88_autocute/mcp/` (`tools`, `dispatch`, `server`): Zero-Dependency JSON-RPC 2.0 Stdio MCP Server (9 Typed Tools) |
| | `.agents/skills/sj88-auto-cute/scripts/` | **TTS-only Workflow** ([WORKFLOW_TTS_ONLY.md](WORKFLOW_TTS_ONLY.md) — คีย์ Gemini ใช้เจนเสียงเท่านั้น): `tts_only_frames` (สกัดเฟรมให้ Agent อ่านเองแทน Gemini Vision), `tts_only_check` (ตรวจ content ออฟไลน์ก่อนใช้โควต้า), `tts_only_render` (driver เรียก CLI จริงผ่าน `render --from-draft` พร้อมบล็อก Gemini text ทุกจุด, แปลซับจาก glossary ในเครื่อง, จับเวลาซับด้วย Whisper large-v3-turbo ในเครื่อง), `tts_only_verify` (ตรวจผลหลัง render), `tts_only_keys` (สล็อตคีย์) + ตัวช่วย `tts_only_common`, `tts_only_asr` — เป็น in-process substitute ระหว่าง render เท่านั้น ไม่แก้ `src/` |
| **Orchestration** | `pipeline/` | `AutoCuteConfig`, `PRESET_FIELDS`, `run_autocute` (Video & Photo-to-Reel), `run_draft`, `run_restyle` (T0), `run_patch` (T0/T1), `run_translate`, `run_batch`, `run_watch`, Matrix Export Loop — แยกเป็น `settings`, `helpers`, `burn`, `draft`, `state`, `video_job`, `photo`, `render`, `branches`, `branch_dub`, `finalize`, `matrix`, `restyle`, `patch`, `translate`, `automation` |
| | `config.py` | โหลด `.env` (UTF-8), `ApiKeyRing` สลับคีย์อัตโนมัติพร้อมจำสล็อตที่ใช้ได้, ค้นหา `ffmpeg`/`ffprobe` และฟอนต์ไทย |
| | `timeline.py` | `parse_export_matrix`, `export_timeline_json`, `load_timeline_json` (`sj88.autocute.timeline.v1`) |
| **AI Vision & Copy** | `vision_script/` | Gemini 3.8 Vision: วิเคราะห์เฟรม, OCR ชื่อสินค้า, หา `product_boxes` (ROI), เขียนสคริปต์, Callouts, Social Pack, Hook A/B/C Variants, Dialogue (`A:`/`B:`), `tighten_script_to_fit` (`prompts`, `gemini_client`, `script_writer`) |
| | `compliance.py` | กฎ Regex ตรวจโฆษณาไทย (`_FDA_RULES`, `_TIKTOK_SHOP_RULES`, `_SHOPEE_RULES`) + `auto_rewrite_compliant` |
| | `spoken_hook.py` | ดึงประโยคเปิด (Hook) 1–3 บรรทัดจากบทพูดเมื่อไม่ใช้ Vision cover |
| | `translator.py` | 7 โปรไฟล์ภาษา (`th/en/zh/ja/ko/vi/id`), Whisper transcribe, Gemini localized script adaptation, `translate_cues_bilingual` |
| **Voice & Audio** | `google_tts_38.py` | Gemini Interactions API (`gemini-3.8-flash-tts`), 30 เสียง, 11 Tone Profiles, multi-lang style prompt, PCM→WAV |
| | `thai_normalizer.py` | Dual-Track Normalizer: แปลงแบรนด์อังกฤษ, หน่วย (`ml/kg/cm`), เปอร์เซ็นต์, `x2`, IP68, วันที่ไทย, เงินบาท `฿` สำหรับ TTS โดยคงข้อความแสดงผลเดิม |
| | `audio_dsp/` | 4 Vocal Master Presets (`tiktok_punch/broadcast/podcast_warm/asmr_soft`), FFmpeg `amix:normalize=0` + Sidechain Ducking + Post-Mix `loudnorm`, Silence Trim + Denoise, Procedural SFX (11 kinds: `pop`, `whoosh`, `whoosh_out`, `impact_sub`, `riser`, `ding_cta`, `swish`, `boing`, `zip`, `boom`, `ding` + `assets/sfx/<kind>.wav` drop-in), Dialogue WAV Concat (`mastering`, `original_audio`, `sfx`) + **speech planning** (`speech.py`: Silero VAD sections in a helper process, dead-air cuts, shot plan at the quietest points, `to_output_time` / `to_source_time`, `trim_speech_audio`) + **neural noise removal** (`denoise.py`: DeepFilterNet3 in a helper process, `afftdn` fallback, `noise_floor`) |
| | `voice_lab.py` | Parallel Voice Audition Lab + `audition.html`, Thai Delivery Style Translator (`ผู้หญิงวัยรุ่น สดใส` → English style directives), Procedural Mood BGM Synthesizer (`upbeat/lofi/cooking/luxury`) |
| **Video & CV** | `media/` | `probe_video`, `extract_frames`, `plan_beat_synced_cuts`, `plan_autocute_outputs`, `plan_autocute_maximum`, `plan_abroll_segments`, `compute_autofit_pacing`, `render_cut` (Smart Crop/Blur Pad/Ken Burns/`xfade`/NVENC), `composite_green`, `mux_video_and_audio` (`ffmpeg_tools`, `planners`, `render`, `mux`) |
| | `shot_scorer.py` | OpenCV Laplacian sharpness + brightness/contrast + HSV histogram scene diff: หา `usable_start..usable_end`, `best_hook` 2 วิ, และ `rescue_filter` |
| | `media/ken_burns.py` | เส้นทางซูม Ken Burns/Punch-Zoom ต่อช็อต (`ken_burns`, `zoom_at`, `ken_burns_expr` สำหรับ zoompan) ที่ scale ตาม `zoom_max` (1.26 = สูตรเดิม) + `RENDER_SHOTS` ตารางช็อต (เริ่ม/tempo/เฟรม/จุดกึ่งกลาง/ซูม) ให้ tracker ใช้แปลงพิกัด |
| | `media/exposure.py` | ปรับแสงอัตโนมัติ: `source_luma` (key frames), `look_factor` (ผลของโทนสีบนเฟรมเทา), `eq_lut` (LUT จริงของ FFmpeg `eq`), `final_target`/`target_for` (เส้นเป้าหมาย), `choose_exposure` (หา gamma ในงบพิกเซลขาว), `auto_exposure_filter` (แคชข้ามโปรเซส) |
| | `photo_reel.py` | `discover_input_media`, `render_photo_reel` (Ken Burns + `xfade`), `overlay_brand_logo` (PNG/WebP), `append_cta_end_card` (Blurred hold + Animated CTA) |
| | `highlights.py` | `transcribe_timestamped_segments`, `select_viral_highlights` (Gemini ranker + deterministic fallback), `extract_subclip`, `run_clip_highlights` |
| **Overlays & Motion** | `cover/` | คลังปก Voice8 + Custom Cover, 3-Dir OpenCV Face Detector (multi-frame confirmation) + Product ROI Adaptive Placement, Visual Callout Pills, Watermark, Cover Preview JPG (`templates_classic`, `shapes`, `templates_v5`, `templates_signature`, `registry`, `geometry`, `detection`, `layout`, `ass_common`, `cover_ass`, `overlays`) |
| | `cover/product_fx.py` | Product FX บนบริเวณของภาพ: `normalize_fx_events` (ชนิด `sparkle`/`shine`/`flame`, `at` จับคู่กับ cue ของซับ), `append_product_fx_ass` (แถว ASS vector ใน style `SJ88FX` แทรกใต้ซับ; `box` → `box_end` ตามวัตถุที่ขยับ), `fx_view_for_output` (แปลงพิกัดให้ output สัดส่วนอื่น) |
| | `cover/tracker.py` | Tracker: `_frames` (ถอดเฟรม 10 fps กว้าง 720px เป็นเทา + mask แดง/ขาว แบบ packbits), `_badges` (badge finder ตามสี), `_match`/`_ncc` (template matching มีค่าปรับให้ไม่หด), `_run` (ตามจาก seed สองทิศทาง: badge → template → ทั้งเฟรม, ยึดกรอบเมื่อเบลอ), `_smooth`, `track_seeds` (แบ่งเวลาตาม seed, `since`/`until`, แคช), `map_to_output` (แปลงเป็นพิกัด output ผ่าน `RENDER_SHOTS`) |
| | `cover/censor.py` | สติ๊กเกอร์เซนเซอร์: `censor_runs`, `sticker_layers` (ขอบขาว + หน้ายิ้ม 7 เลเยอร์), `append_censor_ass` (แถว ASS ชั้น 8 ยึด `\an7`, ขนาด = กรอบ × `COVER_PAD`) |
| | `subtitles/` | PyThaiNLP `newmm` + Custom Compound Dict, Clause-Aware Thai WordSub Chunker, Keyword Pop-Highlight (`\1c`), Zero-Drift Dual-Track Sequence Alignment, `CaptionWidthFitter`, Bilingual ASS/SRT, NVENC/x264 Burn (`lexicon`, `styles`, `alignment`, `chunker`, `ass_common`, `writer`, `export`) + **word-level DP alignment** (`word_align.py`: pairs every display word with a recognised word by text similarity minus its distance from the expected time; fillers, hallucination loops and repeated words handled) |
| | `text_anim.py` | 12 Kinetic Enter/Hold/Exit Motion Presets (`slide_alt`, `slide_lr`, `slide_rl`, `whip_pan`, `slide_up`, `drop_in`, `zoom_pop`, `pop`, `blur_zoom`, `bounce_drop`, `flip_in`, `none`), 2-Phase Centisecond Handoff, `\fax` Motion Shear, `\blur` Focus Pull, `\fry` 3D Flip |
| | `platform_safe.py` | โปรไฟล์ Safe-Zone + UI HUD Rects สำหรับ `tiktok`, `reels`, `shorts`, `clean` + Aspect Resolver (`9:16/4:5/1:1/16:9`) + `compute_smart_reframe_center` |
| **QA, Ops & Reports** | `qa_verify.py` | Automated QA Gate (`audit_audio_levels` ebur128/volumedetect, SRT/Copy/Price Guard, ASR similarity, Early/Late Pixel Diff Cover Check, Aspect-Preserving 5-Panel QA Contact Sheet + Platform HUD) |
| | `batch_report.py` | Social Pack Writer (deduplicated hashtags), Interactive `report.html` QA Gallery, Atomic Verified ZIP (`SHA256SUMS.txt`), CSV/JSON/Folder Batch Discovery |
| | `agent_ops.py` | `run_doctor` (redacted keys + optional API ping), Atomic SQLite `allocate_sku_stem`, `append_usage_log` (`.usage_log.jsonl`), `run_watch` daemon |

### 1.1 Package ย่อย (โมดูลเดิม → ไฟล์ย่อย)

| โมดูลเดิม | ไฟล์ใน package | เนื้อหา |
| :--- | :--- | :--- |
| `pipeline.py` (2,252 บรรทัด) | `pipeline/settings.py` | `AutoCuteConfig`, `PRESET_FIELDS`, Brand Preset load / save |
| | `pipeline/helpers.py`, `burn.py`, `draft.py` | ตัวช่วย TTS/BGM/cover lines, `_render_overlays_and_burn` (ASS + cover + callouts + logo + CTA + burn), `run_draft` |
| | `pipeline/state.py`, `video_job.py` | `_OutputState` (state ต่อ 1 output), `_VideoJob` + `_prepare_video_job` (ส่วนเตรียมงานก่อน loop ของ `run_autocute`) |
| | `pipeline/photo.py`, `render.py` | `_render_photo_reel` (โหมด Photo-to-Reel), `run_autocute` + `_render_output` (preamble + เลือก branch เสียง) |
| | `pipeline/branches.py`, `branch_dub.py` | Branch A เสียงต้นฉบับ, Branch B voice-file, Branch C AI dubbing (Vision → compliance → TTS → Whisper → cut → SFX → mux) |
| | `pipeline/finalize.py`, `matrix.py` | ส่วนท้ายต่อ output (burn, timeline, cache state, QA, summary), Export Matrix หลายแพลตฟอร์ม |
| | `pipeline/restyle.py`, `patch.py`, `translate.py`, `automation.py` | `run_restyle`, `run_patch`, `run_translate`, `run_batch` + `run_watch` |
| `cover.py` (1,495) | `templates_classic.py`, `shapes.py`, `templates_v5.py`, `templates_signature.py`, `registry.py` | ข้อมูลปกทั้ง 3 ตระกูล, ตัวสร้างรูปทรง ASS, รีจิสทรี `ALL_COVER_STYLES` |
| | `geometry.py`, `detection.py`, `layout.py`, `ass_common.py`, `cover_ass.py`, `overlays.py` | rect/IoU, ตรวจหน้า + salient ROI, adaptive layout, primitive ของ ASS, ตัวเรนเดอร์ปก + preview, watermark/callout/progress bar/basket CTA |
| `media.py` (913) | `ffmpeg_tools.py`, `planners.py`, `render.py`, `mux.py` | probe/frames/subprocess, cut planners, `render_cut` + green screen, pacing + mux |
| `subtitles.py` (889) | `lexicon.py`, `styles.py`, `alignment.py`, `chunker.py`, `ass_common.py`, `writer.py`, `export.py` | คลังคำ + tokenizer, style + ไอคอน, Whisper + `_TimeMap`, WordSub chunker, primitive ASS, `write_ass`, SRT + burn |
| `audio_dsp.py` (514) | `mastering.py`, `original_audio.py`, `sfx.py` | vocal mastering + dialogue concat, เตรียมเสียงต้นฉบับ, procedural SFX |
| `vision_script.py` (456) | `prompts.py`, `gemini_client.py`, `script_writer.py` | prompt + hook frameworks, client Gemini + JSON repair, ตัววิเคราะห์ภาพ/เขียนสคริปต์ |
| `scripts/autocute.py` (671) | `cli/parser.py`, `config_builder.py`, `handlers.py`, `handlers_cache.py`, `handlers_jobs.py`, `main.py` | parser + flag map, สร้าง `AutoCuteConfig`, คำสั่งง่าย, restyle/patch, คำสั่งที่รัน pipeline, `main()` dispatch |
| `scripts/mcp_server.py` (422) | `mcp/tools.py`, `dispatch.py`, `server.py` | schema ของ 9 tools, router, JSON-RPC 2.0 stdio |
| `tests/test_autocute_upgrades.py` (723) | `tests/test_v2_upgrades.py` … `test_v6_viral.py` | unit tests เดิมทั้ง 23 ตัว แยกตามเวอร์ชัน (+ `test_file_size_budget.py`) |

---

## 2. Smart 3-Tier Cache Architecture (`restyle` / `patch` / `render`)

ทุกครั้งที่รัน `render` (หากไม่ใส่ `--no-cache`) ระบบจะบันทึกแคชลง `output/.cache/<stem>/` ประกอบด้วย `state.json`, `cut_base.mp4`, `muxed.mp4` และ `opening_frames/` ทำให้แก้ไขงานแบบแบ่งชั้นได้โดยไม่ต้องเริ่มใหม่ตั้งแต่ต้น:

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
คำนวณอัตราส่วน `ratio = (raw_voice_dur / voice_speed + tail_pad 0.35s) / source_video_dur` แล้วเลือกกลยุทธ์ให้เสียงจบพร้อมวิดีโอโดยไม่ต้องวนลูป:
- `0.94 <= ratio <= 1.02`: `natural_fit` (ความเร็วเดิม 1.0x)
- `ratio > 1.02`: เร่งเสียงพูดนุ่มนวล (`speed_boost` สูงสุดราว 1.12–1.14x) — ถ้าเสียงพอดีคลิปแล้วเป็น `voice_speed_fit` (tempo 1.0x) ถ้ายังยาวกว่าคลิปจะชะลอวิดีโอลงเป็น `voice_plus_video_fit` (`video_tempo >= 0.86x`) และตั้งธง `needs_script_tighten=True` (กลยุทธ์ `tighten_recommended`) เมื่อ `raw_voice_dur / source_dur > 1.22`
- `ratio < 0.94`: `video_tempo_preserve_ending` (เร่งวิดีโอสูงสุด `1.12x` เพื่อรักษาซีนจบสำคัญของคลิปไว้ครบ)
- เมื่อ `needs_script_tighten` เป็นจริง เส้นทางเดิมเรียก `tighten_script_to_fit` (Gemini) เพื่อย่อบทแล้วพากย์ใหม่ 1 รอบ — ใน TTS-only Workflow (§3.7) driver คงบทเดิมไว้ จึงต้องวัดความยาวบทล่วงหน้าด้วย `tts_only_check.py`

### 3.7 TTS-only Workflow: In-process Substitutes ของ `tts_only_render.py`
Workflow ผลิตปัจจุบัน ([WORKFLOW_TTS_ONLY.md](WORKFLOW_TTS_ONLY.md)) ใช้คีย์ Google Gemini เฉพาะเจนเสียง `gemini-3.8-flash-tts`
driver `.agents/skills/sj88-auto-cute/scripts/tts_only_render.py` **ไม่แก้ไฟล์ใน `src/`** แต่รัน CLI entry point จริง (`sj88_autocute.cli.main.main()`) ในโปรเซสเดียวกัน
พร้อมแทนที่จุดทำงานต่อไปนี้ด้วย monkeypatch เฉพาะช่วง render:

| จุดใน pipeline | ค่าเดิม | สิ่งที่ driver ทำ |
| :--- | :--- | :--- |
| ข้อมูลจาก Vision (`_render_ai_dub`) | Gemini ดูเฟรม → JSON | ข้าม: `render --from-draft <STEM>_draft.json` ที่สร้างจาก `content.json` (`product_name`, `raw_script`, `cover_lines`, `visual_callouts`, `product_boxes`, `social_pack`) |
| `_call_gemini_generate` (5 โมดูล: `gemini_client`, `script_writer`, `compliance`, `translator`, `highlights`) | เรียก Gemini text | แทนด้วยฟังก์ชันที่ raise `GeminiTextBlocked` ทันที |
| `httpx.Client.post/get` | — | ปฏิเสธทุก URL `generativelanguage.googleapis.com/…` ที่ไม่ใช่ `INTERACTIONS_ENDPOINT` (defence in depth — ไม่ว่าจะเรียกผ่าน path ใด) |
| แปลซับ `translate_cues_bilingual` | Gemini 1 ครั้งต่อ output | `GlossTranslator`: หาตำแหน่ง cue ในบท → ใช้คำแปลของวลีที่ cue ครอบคลุม (วลีที่โดนตัดได้สัดส่วนคำตามสัดส่วนตัวอักษร) — ทั้ง 3 output ใช้ glossary เดียวกัน จึงได้คำแปลเหมือนกันทุกแพลตฟอร์ม |
| ย่อบท `tighten_script_to_fit` | Gemini | คงบทเดิม (pipeline จัดการด้วย §3.6) |
| จับเวลาซับ `anchors_from_audio` | faster-whisper `small` | `openai/whisper-large-v3-turbo` (transformers, GPU, เก็บใน HF cache): timestamp ระดับวลี → แบ่งเป็นคำด้วย `_tokenize` ตามสัดส่วนตัวอักษร แล้วคืน `anchor_mode="whisper_words"` + `asr_text` ให้ `_TimeMap` (§3.2) ต่อ |
| เจนเสียง `synthesize_tts_38` | TTS 3.8 | คงเดิม + แคชในหน่วยความจำตามข้อความ (ข้อความซ้ำไม่เรียกซ้ำ) + โหมด `--dry-voice` / `--reuse-voice` (ใช้เสียงเดิมจาก `.cache/<STEM>/voice_raw.wav` เมื่อบทไม่เปลี่ยน) |
| ตัวตัดคำ `subtitles.lexicon._TOKENIZER` | พจนานุกรมมาตรฐาน | สร้างใหม่ด้วย `Tokenizer(custom_dict=thai_words() \| EXTRA_WORDS \| extra_tokens, engine="newmm")` เพื่อไม่หัดคำสินค้า |

ข้อกำหนดที่เกิดจากกลไกนี้: บทพากย์ต้องเขียนเป็นวลี 2–3 คำ (1 วลี = 1 cue) เพื่อให้ WordSub chunker (§3.3) ไม่หัดคำ และความยาวบทต้องอยู่ใน natural-fit window
เพราะไม่มีการย่อบทด้วย Gemini — ตรวจทั้งสองอย่างออฟไลน์ด้วย `tts_only_check.py` ก่อนเจนเสียง (โควต้า Free Tier: 10 TTS requests/วัน/คีย์)
ผลตรวจหลัง render อยู่ที่ `tts_only_verify.py` (QA ทุก output, จำนวน cue = จำนวนวลี, transcript ของ take ด้วย whisper-large, ซิงค์บนเสียงรวม)


### 3.8 Talking Clips: Dead-Air Cut + Word Alignment (`audio_dsp/speech.py`, `subtitles/word_align.py`)

`--audio-mode original` with a draft (`"audio": "speech"` in the TTS-only content file) keeps the presenter's voice. `plan_speech()` is the single
source of truth: voice activity (Silero VAD, run as `python -m sj88_autocute.audio_dsp.speech --vad FILE` so onnxruntime never shares a render
process with PyTorch) → kept sections (pauses over 0.6 s shortened to 0.35 s, lead-in 0.2 s, tail 0.45 s, passages under 1.4 s borrow pause time
back) → a shot plan that tiles the sections with `--seg-min`..`--seg-max` shots cut at their quietest point. The video is cut on the **source**
(`RENDER_SHOTS` stays in source time, so censor stickers and tracked FX map as before), the speech track is trimmed by the same sections, and
`process_voice_audio` masters it with BGM. Subtitle timing: Whisper large transcribes the source (4 windowings) and the cut track (4 more) in the
driver; `subtitles.word_align.heard_pairs` then pairs display words with recognised words by a monotonic dynamic program
(`MATCH_GAIN * similarity - MATCH_COST - PRIOR * distance from the expected time`, `-SQUEEZE_COST` for a word too short for its text), unheard
words are interpolated, and `_TimeMap` exposes `t()` / `heard()` per token. Each word's end is held until the next word starts when they are
less than `HOLD_GAP` (1.0 s) apart and lingers `HOLD_AFTER` (0.25 s) after a longer pause, so a cue does not blink off between two phrases; `chunker._readable_word_cues` then grows every cue shorter than `MIN_WORD_CUE` (0.5 s) into the following pause or out of a longer neighbour, and two cues never overlap (a heard word never runs into the next heard one either).
Noise removal (`audio_dsp/denoise.py`, `--speech-denoise`): the cut speech track goes through DeepFilterNet3 (bundled in
`audio_dsp/models/DeepFilterNet3`, run as `python -m sj88_autocute.audio_dsp.denoise IN OUT` with 100 ms of silence to warm up on),
sample-aligned with the picture; FFmpeg's `afftdn` — whose own 25 ms output latency is compensated — is the fallback when the
package is missing or fails, and `noise_floor()` (10th-percentile level of the pause frames) is what the verify report prints.
Face detection runs in a helper process (see `cover/detection.py`).

**Auto exposure (`media/exposure.py`)** measures the key frames of the source at 160 px, the colour look's own effect on those frames (`measured_look_factor`: the same frames pushed through the look filters; a flat mid-grey frame is only the fallback), and returns the gamma that lands the final picture on `final_target` without blowing detail (`NEAR_WHITE` and above may clip). Decisions are cached per source and look.
