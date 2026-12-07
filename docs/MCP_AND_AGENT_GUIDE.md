# 🤖 MCP Server & AI Agent Integration Guide — SJ88 AutoCute v6

`scripts/mcp_server.py` คือ **Native Local MCP Server** ที่พัฒนาด้วย Python Standard Library 100% (ไม่ต้องลงไลบรารี `mcp`/`fastmcp` เพิ่ม) สื่อสารผ่าน **JSON-RPC 2.0 over stdio** (`protocolVersion: 2024-11-05`) ทำให้ AI Agent ทุกค่ายเรียกใช้ SJ88 AutoCute ด้วยพารามิเตอร์ JSON ที่มี Schema ชัดเจน ปราศจากปัญหา PowerShell escaping/quoting

**หลัง Reliability Wave**: ตอน `initialize` จะ warm Faster-Whisper ในพื้นหลัง (ยกเว้น `AUTOCUTE_SKIP_WHISPER_WARM=1`); tool error คืน `isError: true` + JSON `{ok:false,error:...}`; preset ผิด enum ล้มทันที; `autocute_patch` อ่าน `state.json` ผ่าน schema `sj88.autocute.cache_state.v1`  
รายละเอียดเต็ม: [RELIABILITY_AND_PLATFORM_UPGRADES.md](RELIABILITY_AND_PLATFORM_UPGRADES.md)

---

## 1. การติดตั้งและเชื่อมต่อกับ AI Agent Clients

### 1.1 Antigravity / Claude Desktop / Cursor / Windsurf (`mcp_config.json`)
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

### 1.2 ทดสอบรันและยิง JSON-RPC จาก PowerShell โดยตรง
```powershell
$msgs = @(
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}',
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}',
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"autocute_doctor","arguments":{"ping_api":false}}}',
  '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"autocute_compliance_check","arguments":{"script":"ขาวถาวรใน 3 วัน แอดไลน์เลย","profile":"tiktok_shop"}}}'
)
($msgs -join "`n") | py -3.11 scripts/mcp_server.py
```

---

## 2. รายละเอียดครบทั้ง 9 MCP Tools

### Tool 1: `autocute_doctor`
ตรวจความพร้อมเครื่อง (Python packages, FFmpeg/NVENC, CUDA/Whisper cache, ฟอนต์ไทย, พื้นที่ดิสก์, จำนวนคีย์ API แบบปิดบัง)
```json
{
  "name": "autocute_doctor",
  "arguments": { "output_dir": "output", "ping_api": false }
}
```

### Tool 2: `autocute_list_catalog`
คืนแคตตาล็อกทั้งหมด: 30 เสียงพากย์, 11 โทนเสียง, 55 ปก, 8 ซับ, 9 อนิเมชั่นตัวหนังสือ, 4 Audio Master, 4 BGM Moods, 4 แพลตฟอร์ม, 7 ภาษา, 5 Compliance Profiles
```json
{
  "name": "autocute_list_catalog",
  "arguments": {}
}
```

### Tool 3: `autocute_compliance_check`
ตรวจสคริปต์/ปก/CTA ตามกฎ TikTok Shop / Shopee Video / อย. ไทย (พร้อมโหมด `auto_rewrite: true` แก้ข้อความให้ผ่านอัตโนมัติ)
```json
{
  "name": "autocute_compliance_check",
  "arguments": {
    "script": "เซรั่มนี้ขาวถาวรใน 3 วัน หายขาด 100% แอดไลน์สั่งได้เลย",
    "cover_lines": ["ขาวถาวร 3 วัน", "เห็นผล 100%"],
    "end_card": "แอดไลน์สั่งซื้อ",
    "profile": "tiktok_shop",
    "auto_rewrite": true
  }
}
```

### Tool 4: `autocute_audition`
สังเคราะห์ประโยคตัวอย่าง 2–6 เสียงพร้อมกันและสร้าง `audition.html` ให้ผู้ใช้กดฟังเทียบ
```json
{
  "name": "autocute_audition",
  "arguments": {
    "text": "ซอสเคลือบไก่เผ็ด x2 แค่คลุกก็หอมฉ่ำ!",
    "voices": ["Zephyr", "Laomedeia", "Puck", "Fenrir"],
    "tone_profile": "tiktok",
    "delivery_style": "ผู้หญิงวัยรุ่น สดใส กระฉับกระเฉง",
    "target_lang": "th",
    "output_dir": "output"
  }
}
```

### Tool 5: `autocute_draft`
วิเคราะห์ภาพด้วย Gemini Vision สร้างสคริปต์, ปก, Callouts, Social Pack และภาพพรีวิวปกจริง `*_cover_preview.jpg` โดย **ไม่เสียโควต้า TTS**
```json
{
  "name": "autocute_draft",
  "arguments": {
    "input_path": "input",
    "output_dir": "output",
    "preset": "presets/spicy_review.json",
    "platform": "tiktok",
    "variants": 1,
    "note": "ซอสเคลือบไก่ เพียวฟู้ดส์ สูตรเผ็ด X2"
  }
}
```

### Tool 6: `autocute_render`
เรนเดอร์คลิปเต็มรูปแบบ (วิดีโอ หรือ Photo-to-Reel) รองรับอนิเมชั่นตัวหนังสือ, Vocal Mastering, Compliance Guard, Export Matrix, Timeline JSON, Bilingual Sub, CTA End-Card และ ZIP
```json
{
  "name": "autocute_render",
  "arguments": {
    "input_path": "input",
    "output_dir": "output",
    "preset": "presets/spicy_review.json",
    "from_draft": "output/VID_20261126_213148_draft.json",
    "voice": "Zephyr",
    "audio_master": "tiktok_punch",
    "platform": "tiktok",
    "export_matrix": "tiktok,reels,clean:1:1",
    "bgm_mood": "cooking",
    "sfx": true,
    "bilingual_sub": "en",
    "text_anim": "slide_alt",
    "sub_anim": "",
    "anim_speed": "normal",
    "compliance": "tiktok_shop",
    "auto_safe_rewrite": true,
    "end_card": "กดตะกร้าเลย!",
    "watermark": "@SJ88Review",
    "export_zip": true
  }
}
```

### Tool 7: `autocute_patch`
แก้ไขงานเฉพาะจุดจากแคชเดิม:
- หากเปลี่ยนเฉพาะ `cover_style`, `cover_lines`, `sub_style`, `bilingual_sub`, `text_anim`, `sub_anim`, `anim_speed`, `platform`, `end_card` → ทำงานเป็น **Tier 0 (~4–13 วิ, 0 API/TTS)**
- หากเปลี่ยน `voice`, `delivery_style`, `script` → ทำงานเป็น **Tier 1 (~12 วิ, ใช้ `cut_base.mp4` + Vision ROIs เดิม)**
```json
{
  "name": "autocute_patch",
  "arguments": {
    "cache_dir": "output/.cache/VID_20261126_213148",
    "output_dir": "output",
    "text_anim": "whip_pan",
    "sub_anim": "slide_up",
    "anim_speed": "fast",
    "suffix": "whip_up"
  }
}
```

### Tool 8: `autocute_translate`
ถอดเสียงคลิปต่างประเทศ → แปลปรับจังหวะ → พากย์และใส่ซับในภาษาปลายทาง
```json
{
  "name": "autocute_translate",
  "arguments": {
    "input_path": "input/douyin_demo.mp4",
    "output_dir": "output",
    "source_lang": "",
    "target_lang": "th",
    "bilingual_sub": "en",
    "voice": "Zephyr",
    "platform": "tiktok"
  }
}
```

### Tool 9: `autocute_clip_highlights`
ตัดคลิปรีวิวยาวหรือไลฟ์สดเป็นคลิปสั้นไวรัล N ช่วงพร้อมปก ซับ และ HTML Gallery
```json
{
  "name": "autocute_clip_highlights",
  "arguments": {
    "input_path": "input/long_live.mp4",
    "output_dir": "output/shorts",
    "count": 3,
    "min_sec": 15,
    "max_sec": 40,
    "audio_mode": "original",
    "platform": "tiktok"
  }
}
```

---

## 3. แนวทางตัดสินใจสำหรับ AI Agent (Recommended Execution Playbook)

```mermaid
flowchart TD
    S["รับคำสั่งจากผู้ใช้"] --> D["1. เรียก autocute_doctor (ครั้งแรกของ session)"]
    D --> Q{"ผู้ใช้ยังไม่แน่ใจเสียง\nหรือสคริปต์?"}
    Q -- "เลือกเสียงก่อน" --> AUD["autocute_audition → ส่ง audition.html"]
    Q -- "ตรวจปก/สคริปต์ก่อน" --> DR["autocute_draft (0 TTS) → ส่ง cover_preview.jpg"]
    Q -- "พร้อมผลิตเลย" --> R["autocute_render (เปิด compliance + export_matrix ตามงาน)"]
    DR --> R
    R --> V["ตรวจ manifest.json (qa.passed==true) + เปิดดู *_qa_sheet.jpg"]
    V --> E{"ผู้ใช้ขอแก้เพิ่ม?"}
    E -- "แก้ปก/อนิเมชั่น/ซับ/แพลตฟอร์ม" --> P0["autocute_patch Tier 0 (~4-13s, 0 TTS)"]
    E -- "แก้เสียง/อารมณ์/สคริปต์" --> P1["autocute_patch Tier 1 (~12s, 0 Video Cut)"]
    E -- "แก้ช่วงตัด/SFX ละเอียด" --> TL["แก้ *_timeline.json → autocute_render (from_timeline)"]
```

### กฎประหยัดโควต้าและความปลอดภัยสำหรับ AI Agent
1. **ห้ามส่งคีย์ API ลงในอาร์กิวเมนต์หรือ log**: MCP Server อ่านคีย์จาก `.env` ภายในเครื่องโดยอัตโนมัติ และ `autocute_doctor` จะแสดงเฉพาะท้ายคีย์ 4 ตัว (`***j7hc`) เท่านั้น
2. **ใช้ `autocute_patch` เสมอเมื่อผู้ใช้ขอปรับแก้งานเดิม**: หลีกเลี่ยงการสั่ง `autocute_render` เต็มรอบซ้ำโดยไม่จำเป็น
3. **ใช้ `export_matrix` แทนการเรนเดอร์แยกทีละแพลตฟอร์ม**: ได้ทั้ง TikTok, Reels, Shorts, 1:1 และ 4:5 โดยเสีย TTS แค่ 1 ครั้ง
4. **ตรวจภาพ QA Sheet ทุกครั้งก่อนส่งงาน**: อ่านไฟล์ `output/<stem>_qa_sheet.jpg` เพื่อยืนยันด้วยตาว่าฟอนต์ไทยคมชัด ปกไม่บังสินค้า/หน้า และซับไม่ชนปุ่ม UI
5. **ตรวจ schema ใน manifest/cache**: `sj88.autocute.manifest.v1` และ `sj88.autocute.cache_state.v1` ต้องมีก่อน restyle/patch
6. **Edge cases ที่เทสแล้ว**: unknown tool / missing `cache_dir` / patch ไม่มี `state.json` → `isError: true` (ดู `tests/integration/test_mcp_edge_cases.py`)

---

## 4. Whisper Warm & Local Test Hygiene

```powershell
# Production MCP (warm on initialize — good for batch of tool calls)
py -3.11 scripts/mcp_server.py

# Unit/integration tests (skip warm to avoid false hangs)
$env:AUTOCUTE_SKIP_WHISPER_WARM = "1"
py -3.11 -m pytest tests/integration/test_mcp_edge_cases.py tests/test_autocute_upgrades.py::test_mcp_server_jsonrpc_and_highlight_fallback -q
```

`autocute_clip_highlights` / `select_viral_highlights` with an **empty** `ApiKeyRing` now returns deterministic windows immediately (no Gemini wait).
