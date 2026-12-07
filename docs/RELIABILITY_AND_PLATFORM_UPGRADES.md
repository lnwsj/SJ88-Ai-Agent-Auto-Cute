# 🛡️ Reliability & Platform Upgrades — SJ88 AutoCute (Wave A–C)

เอกสารฉบับนี้บันทึก **การอัปเกรดแพลตฟอร์มเชิงลึก 10 ข้อ + 1 จุดแก้ follow-up** ที่ ship บน `main` หลัง deep review ของ `pipeline` / `ApiKeyRing` / `extract_frames` / Whisper / MCP / tests  
เป้าหมาย: ความปลอดภัย, ความทนทานต่อโควต้า API, ประสิทธิภาพ, DX ของ Agent, และความพร้อมสำหรับ refactor ใหญ่

| Wave | รายการ | Commits (หลัก) |
| :--- | :--- | :--- |
| **A** | #1 Path sanitize · #5 Dialogue parallel TTS · #7 Preset enum validate · (silent-except → logging ใน wave B) | `1f4bd88`, `d706702`, `f5afbfb` |
| **B** | #2 ApiKeyRing cooldown · #3 Frame extract · #6 Logging/usage ledger · #8 TypedDict contracts | `dcd5f3f`, `3ce68c0`, `b0b9044`, `838b1cb` |
| **C** | #4 Whisper warm · #9 Integration tests · #10 Split pipeline modules | `fbca676`, `28e1f17`, `d38df15` |
| **Hotfix** | Highlights empty-ring ต้องข้าม Gemini (กัน hang ในเทส/MCP) | (รวมใน commit เอกสารชุดนี้) |

---

## 0. สรุปผลกระทบต่อผู้ใช้ / Agent

| ก่อนอัปเกรด | หลังอัปเกรด |
| :--- | :--- |
| CSV `name` มี `../` หนีออกนอก `output/` ได้ | `sanitize_job_dirname` + `resolve_under_directory` บังคับอยู่ใต้ root |
| 429 วนคีย์เดิมซ้ำ, ไม่สนใจ `Retry-After` | Per-key cooldown, sticky success, `Retry-After` / invalid mark |
| `extract_frames` seek ทีละเฟรมแบบ serial | Single-pass FFmpeg + parallel seek fallback |
| Batch/watch/MCP โหลด Whisper ใหม่ทุกโปรเซส | Process-level warm + `AUTOCUTE_SKIP_WHISPER_WARM` สำหรับเทส |
| Dialogue A/B พากย์ทีละประโยค | `ThreadPoolExecutor` สังเคราะห์ขนานแล้ว concat |
| `print` stderr + usage ไม่ครบ/ไม่มีประมาณค่าใช้จ่าย | `logging_util` + `.usage_log.jsonl` schema `sj88.autocute.usage.v1` + `estimated_usd` |
| Preset ผิด enum พังช้าตอน TTS/ASS | `validate_config_enums` fail-fast ตอนโหลด preset |
| Vision / cue / state / manifest เป็น `dict[str, Any]` | `contracts.py` TypedDict + schema stamp + migrate loader |
| เทสขาด e2e / NVENC / TTS mock / MCP edge | `tests/integration/` 11+ เคส |
| `pipeline.py` ~2.4k LOC รวมทุกหน้าที่ | แยก `config_model` / `pipeline_ops` / `overlay_burn` / `iterate` / `factory` + facade |
| `ApiKeyRing([])` ยังเรียก Gemini ใน highlights → hang ~28–40s | `len(ring)==0` → deterministic fallback ทันที |

---

## 1. Sanitize batch / watch paths (Path Traversal) — `1f4bd88`

### ปัญหา
`run_batch` / `run_watch` เคยสร้างโฟลเดอร์จาก `row["name"]` หรือชื่อไฟล์ inbox โดยตรง  
ค่าจาก CSV/JSON ที่ไม่น่าเชื่อถือ เช่น `../../evil` หรือ `foo/bar` สามารถหนีออกนอก `output_dir` / `outbox` ได้

### วิธีแก้
โมดูล `agent_ops.py`:

- **`sanitize_job_dirname(name, fallback=..., max_len=80)`**
  - ตัด path separators / `..`
  - กรองอักขระ Windows ต้องห้าม (`<>:"|?*`)
  - กันชื่อ reserved (`CON`, `PRN`, `COM1`, …)
  - ยุบ whitespace เป็น `_`
- **`resolve_under_directory(root, name)`**
  - รวมกับ sanitize แล้ว `resolve()` ตรวจว่าผลลัพธ์ยังอยู่ใต้ root จริง

### จุดเรียกใช้
- `factory.run_batch` → `job_cfg.output_dir = resolve_under_directory(base_cfg.output_dir, job_name)`
- `factory.run_watch` → `job_cfg.output_dir = resolve_under_directory(outbox, drop_name)`

### การทดสอบที่เกี่ยวข้อง
Unit ใน `tests/test_autocute_upgrades.py` (path sanitize cases)

---

## 2. ApiKeyRing: per-key cooldown + `Retry-After` + sticky success — `dcd5f3f`

### ปัญหาเดิม
`ApiKeyRing` แค่ round-robin; TTS/Vision sleep คงที่ `1.5s/3.0s` โดยไม่ mark คีย์พัง และไม่เคารพ `Retry-After`

### พฤติกรรมใหม่ (`config.py`)
| เมธอด | ความหมาย |
| :--- | :--- |
| `mark_rate_limited(slot, response=...)` | อ่าน `Retry-After` (วินาทีหรือ HTTP-date) → cooldown |
| `mark_unavailable(slot)` | cooldown ชั่วคราวสำหรับ timeout / 5xx |
| `mark_invalid(slot)` | คีย์ 401/400/404 ไม่ใช้ต่อในโปรเซสนี้ |
| `mark_success(slot)` | sticky: รอบถัดไปเริ่มจากสล็อตนี้ก่อน |
| `is_available(slot)` | เช็ก cooldown หมดอายุหรือยัง |
| `ordered_attempts(max_wait=...)` | จัดคิวคีย์ที่ยังใช้ได้ |
| `parse_retry_after(...)` | helper แยก parse header |

### ผู้เรียกที่อัปเดต
- `google_tts_38.synthesize_tts_38` — Interactions API, 429 → `mark_rate_limited`
- `vision_script._call_gemini_generate` — แชร์รูปแบบ failover เดียวกัน

### ข้อควรรู้สำหรับเทส
`ApiKeyRing([])` เป็น **falsy** เพราะ `__len__ == 0`  
ห้ามเขียน `key_ring or ApiKeyRing()` — จะดึงคีย์จาก `.env` จริงและอาจยิงเน็ต  
ใช้ `key_ring if key_ring is not None else ApiKeyRing()` เสมอ

---

## 3. `extract_frames`: single-pass + parallel seek fallback — `3ce68c0`

### ปัญหาเดิม
หนึ่ง ffmpeg seek ต่อหนึ่งเฟรมแบบ serial → ช้าเมื่อ Vision ใช้ 6–8 เฟรม + opening frames + reframe

### กลยุทธ์ใหม่ (`media.py`)
1. **Single-pass**: ดึงช่วงเวลาด้วย fps/select filter ครั้งเดียวเมื่อทำได้
2. **Parallel seek fallback**: หาก single-pass ไม่ครบ/ล้ม → `ThreadPoolExecutor` seek จุดกลางเฟรม (สูงสุด ~8 workers)
3. คง timestamp เดิมเพื่อไม่ทำให้ Vision/ROI/opening cover เพี้ยน

### จุดเรียก (ตัวอย่าง)
Vision frames, reframe frames, opening frames หลัง mux, export-matrix openings

---

## 4. Faster-Whisper process warm (batch / watch / MCP) — `fbca676`

### ปัญหาเดิม
ทุกโปรเซสใหม่ (`autocute.py`, MCP tool call ใหม่) cold-load `faster-whisper` (`small` ~480MB) ซ้ำ

### กลไก (`subtitles.py`)
- `warmup_whisper(model, device)` — โหลดเข้า `_WHISPER_CACHE` ในโปรเซส
- `start_whisper_warmup_background()` — non-blocking สำหรับ MCP `initialize`
- `AUTOCUTE_SKIP_WHISPER_WARM=1|true|yes` — ข้าม warm ในเทส/CI

### จุดเรียก
- `factory.run_batch` / `factory.run_watch` ต้นทาง
- `scripts/mcp_server.py` → `_ensure_whisper_warmup()` ตอน `initialize`

### คำเตือนเทส
อย่ารัน MCP/Whisper tests โดยไม่ตั้ง skip-warm บนเครื่องที่ยังไม่มี CUDA model cache — จะดูเหมือน hang

---

## 5. Parallel dialogue TTS — `d706702`

### ก่อน
`_synthesize_single_or_dialogue` พากย์ turn `A:`/`B:` ทีละประโยค

### หลัง (`pipeline_ops.synthesize_single_or_dialogue`)
1. `parse_dialogue_turns` → รายการ `(speaker, text)`
2. `ThreadPoolExecutor(max_workers=min(4, n_turns))` สังเคราะห์ขนาน
3. เรียงตาม index เดิม → `concat_dialogue_wavs(..., gap_sec=0.12)`
4. Receipt มี `dialogue_parallel_workers`, `dialogue_turns[]`

รูปแบบเดียวกับ Voice Audition Lab ที่ใช้ parallel อยู่แล้ว

---

## 6. Structured logging + usage / cost ledger — `b0b9044`

### Logging
- โมดูลใหม่ `logging_util.py` → `get_logger(name)`
- ระดับจาก env (ค่าเริ่มต้น info)
- แทน silent `except: pass` ในจุดสำคัญด้วย `_log.warning(...)` + เหตุผล

### Usage ledger (`.usage_log.jsonl`)
Schema: **`sj88.autocute.usage.v1`**

ฟิลด์หลัก (optional นอกจาก `cmd`):

| ฟิลด์ | ความหมาย |
| :--- | :--- |
| `cmd` | `render`, `render_photo_reel`, `draft`, `restyle`, `patch_tier1`, `batch`, `watch`, `translate`, … |
| `stem` | ชื่อผลลัพธ์ |
| `elapsed_seconds` | เวลาจริง |
| `tts_chars` / `tts_calls` | ปริมาณพากย์ |
| `vision_calls` / `text_calls` | จำนวนเรียก Vision / text rewrite |
| `whisper_sec` | เวลา ASR |
| `api_key_slot` | สล็อตคีย์ที่ใช้ |
| `qa_passed` | ผล QA Gate |
| `warnings` | สรุปสั้น |
| `estimated_usd` | ประมาณค่าใช้จ่าย (auto ถ้าไม่ส่ง) |

Helpers: `estimate_usage_cost_usd`, `summarize_usage_log` (ใช้ใน doctor / dashboard)

คำสั่งที่บันทึกครบขึ้น: render / photo / draft / restyle / patch / batch / watch / translate (+ highlights ตามเส้นทางนั้น)

---

## 7. Preset / enum validation at load — `f5afbfb`

### ปัญหา
`apply_preset_file` `setattr` ตาม `PRESET_FIELDS` โดยไม่เช็กแคตตาล็อก → พังช้าตอน TTS/ASS

### วิธีแก้ (`config_model.validate_config_enums`)
ตรวจ enum จากแคตตาล็อกจริง เช่น:
`VIP_VOICES`, `ALL_COVER_STYLES`, `SUBTITLE_STYLES`, `TEXT_ANIM_PRESETS`, `COLOR_LOOK_PRESETS`, `HOOK_FRAMEWORKS`, `PLATFORM_PROFILES`, `COMPLIANCE_PROFILES`, `LANGUAGE_PROFILES`, `AUDIO_MASTER_PRESETS`, `BGM_MOODS`, …

พร้อมช่วงตัวเลข: `voice_speed` `[0.5..2.0]`, `voice_pitch` `[-12..12]`, `bgm_volume` `[0..1]`, …

เรียกอัตโนมัติท้าย `apply_preset_file` → `ValueError` ชัด เช่น  
`Invalid preset bad.json: voice='NotAVoice' not in [...]; cover_style=...`

---

## 8. Typed contracts (Vision / Cue / Cache / Manifest / Timeline) — `838b1cb`

### โมดูล `contracts.py`
TypedDict + helpers:

| Contract | Schema string | Helper |
| :--- | :--- | :--- |
| `VisionResult` (+ callouts, boxes, social, variants) | — | `coerce_vision_result`, `empty_vision_result` |
| `SubtitleCue` / `CueWord` | — | `coerce_subtitle_cue` |
| `CacheStateV1` | `sj88.autocute.cache_state.v1` | `validate_cache_state`, `load_cache_state`, `dump_cache_state` |
| `Manifest` | `sj88.autocute.manifest.v1` | `stamp_manifest` |
| `TimelineDocument` | `sj88.autocute.timeline.v1` | `validate_timeline` |

### พฤติกรรม runtime
- `dump_cache_state` ตอนจบ render (photo + video) → stamp schema + validate
- `run_restyle` / `run_patch` โหลดผ่าน `load_cache_state` (migrate legacy ที่ไม่มี schema)
- Manifest / restyle / patch / batch stamp schema + `errors` default
- `timeline.load_timeline_json` ผ่าน `validate_timeline`

ผล: restyle/patch พังยากลง, MCP/Agent รู้ schema ที่เสถียร, พร้อมแยกโมดูล (#10)

---

## 9. Integration / mock / edge tests — `28e1f17`

### โครงสร้าง
```
tests/
  test_autocute_upgrades.py          # unit / upgrade suite เดิม + contracts / preset
  integration/
    conftest.py                      # tiny WAV/MP4 fixtures, FakeHttpxClient
    test_tts_interactions_mock.py    # success + 429→retry
    test_nvenc_encoder_fallback.py   # h264_nvenc fail → libx264
    test_mcp_edge_cases.py           # unknown tool/method, missing args, no cache, huge manifest
    test_stubbed_render_pipeline.py  # keep-mode render stub TTS/Whisper + real ffmpeg
```

### รันแนะนำ
```powershell
$env:AUTOCUTE_SKIP_WHISPER_WARM = "1"
py -3.11 -m pytest tests/test_autocute_upgrades.py tests/integration -q
```

หมายเหตุ: monkeypatch TTS ต้องชี้ที่ **`sj88_autocute.pipeline_ops.synthesize_tts_38`** หลังแยกโมดูล (#10)

---

## 10. แยก `pipeline.py` เป็นโมดูลชัดหน้าที่ — `d38df15`

### ก่อน
ไฟล์เดียว ~2474 LOC รวม config + TTS orch + ASS burn + draft/render/translate + restyle/patch + batch/watch

### หลัง (29 runtime modules ภายใต้ `src/sj88_autocute/`)

| โมดูล | หน้าที่ |
| :--- | :--- |
| `config_model.py` | `AutoCuteConfig`, `PRESET_FIELDS`, `validate_config_enums`, apply/save preset, variant rotations |
| `pipeline_ops.py` | `sha256_file`, `make_key_ring`, `resolve_cover_lines`, `synthesize_single_or_dialogue`, `resolve_bgm_path` |
| `overlay_burn.py` | `render_overlays_and_burn` (ASS + bilingual + logo + CTA + burn) |
| `iterate.py` | `run_restyle` (Tier 0), `run_patch` (Tier 0/1) |
| `factory.py` | `run_batch`, `run_watch` (lazy-import `run_autocute` กันวงจร) |
| `pipeline.py` | Facade: `run_draft` / `run_autocute` / `run_translate` + **re-export API เดิม** สำหรับ CLI/MCP/tests |
| `contracts.py` | TypedDict contracts (#8) |
| `logging_util.py` | Structured logging (#6) |

### ความเข้ากันได้แบบย้อนหลัง
CLI (`scripts/autocute.py`) และ MCP ยัง `from sj88_autocute.pipeline import AutoCuteConfig, run_autocute, run_patch, ...` ได้เหมือนเดิม  
Alias ภายใน `_synthesize_single_or_dialogue` / `_render_overlays_and_burn` ยังมีเพื่อเทสเก่า

```mermaid
flowchart TB
  CLI["scripts/autocute.py"] --> PIPE["pipeline.py facade"]
  MCP["scripts/mcp_server.py"] --> PIPE
  PIPE --> CFG["config_model.py"]
  PIPE --> OPS["pipeline_ops.py"]
  PIPE --> BURN["overlay_burn.py"]
  PIPE --> IT["iterate.py"]
  PIPE --> FAC["factory.py"]
  IT --> BURN
  IT --> OPS
  FAC -. lazy .-> PIPE
  PIPE --> CTR["contracts.py"]
  OPS --> TTS["google_tts_38.py"]
  BURN --> SUB["subtitles.py"]
  BURN --> COV["cover.py"]
```

---

## 11. Hotfix: Highlights empty key ring must skip Gemini

### อาการ
`select_viral_highlights(..., key_ring=ApiKeyRing([]))` พิมพ์ `calling` แล้วค้าง ~28–40 วินาที  
สาเหตุ: โค้ดกันไม่ให้ empty ring ถูกแทนด้วย `.env` แล้ว แต่ยังเข้า `_call_gemini_generate` → httpx timeout

### แก้ (`highlights.py`)
```python
ring = key_ring if key_ring is not None else ApiKeyRing()
if len(ring) == 0:
    return _fallback_highlight_windows(dur, n, eff_min, eff_max)
```

ผล: MCP unit test + highlights fallback กลับทันทีโดยไม่ยิงเน็ต

---

## 12. แผนที่ไฟล์สำคัญหลังอัปเกรด

| พื้นที่ | ไฟล์ที่ต้องรู้ |
| :--- | :--- |
| Path safety | `agent_ops.sanitize_job_dirname`, `resolve_under_directory` |
| Key pool | `config.ApiKeyRing`, `google_tts_38`, `vision_script` |
| Frames | `media.extract_frames` |
| Whisper | `subtitles.warmup_whisper`, MCP `_ensure_whisper_warmup` |
| Dialogue TTS | `pipeline_ops.synthesize_single_or_dialogue` |
| Telemetry | `logging_util`, `agent_ops.append_usage_log` |
| Presets | `config_model.validate_config_enums` / `apply_preset_file` |
| Schemas | `contracts.py`, `timeline.py`, cache `state.json` |
| Tests | `tests/integration/*`, `tests/test_autocute_upgrades.py` |
| Orchestration split | `pipeline.py` + `iterate.py` + `factory.py` + `overlay_burn.py` |

---

## 13. Checklist สำหรับ Agent หลังอัปเกรด

1. คีย์อยู่แค่ใน `.env` (`GOOGLE_TTS_API_KEYS=...`) — ห้าม commit
2. ใช้ `--preset` ที่ผ่านแคตตาล็อก (ไม่เช่นนั้น fail ทันที)
3. แก้ overlay → `restyle`; แก้เสียง/สคริปต์ → `patch`; เปลี่ยนฟุตเทจ → `render`
4. ตรวจ `output/manifest.json` มี `schema: sj88.autocute.manifest.v1`, `qa.passed`, `errors: []`
5. ตรวจ `output/.cache/<stem>/state.json` มี `schema: sj88.autocute.cache_state.v1` ก่อน restyle/patch
6. ดูต้นทุนรอบวันใน `output/.usage_log.jsonl` (`estimated_usd`)
7. เทสท้องถิ่น: ตั้ง `AUTOCUTE_SKIP_WHISPER_WARM=1` เสมอเมื่อไม่ต้องการโหลด Whisper จริง
8. Import สาธารณะยังผ่าน `sj88_autocute.pipeline` ได้ — ไม่ต้องเปลี่ยน CLI/MCP client

---

## 14. อ้างอิงเอกสารอื่นที่ซิงก์กับชุดอัปเกรดนี้

- [ARCHITECTURE.md](ARCHITECTURE.md) — ตารางโมดูลหลังแยก pipeline + contracts/logging
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) — 429/`Retry-After`, Whisper warm hang, preset enum, empty-ring highlights
- [MCP_AND_AGENT_GUIDE.md](MCP_AND_AGENT_GUIDE.md) — warm on initialize, skip-warm, edge errors
- [CLI_REFERENCE.md](CLI_REFERENCE.md) — preset validation behavior
- [PRODUCTION_PLAYBOOK.md](PRODUCTION_PLAYBOOK.md) — multi-key pool + usage ledger
- [README.md](../README.md) — ผังโปรเจกต์ + คำสั่งเทส integration
