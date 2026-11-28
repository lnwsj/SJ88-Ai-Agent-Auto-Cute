# 🤖 MCP Server & AI Agent Integration Guide — SJ88 AutoCute v5

`scripts/mcp_server.py` คือ **Native Local MCP Server** ที่พัฒนาด้วย Python Standard Library 100% (ไม่ต้องลงไลบรารี `mcp`/`fastmcp` เพิ่ม) สื่อสารผ่าน **JSON-RPC 2.0 over stdio** (`protocolVersion: 2024-11-05`) ทำให้ AI Agent ทุกค่ายเรียกใช้ SJ88 AutoCute ด้วยพารามิเตอร์ JSON ที่มี Schema ชัดเจน ปราศจากปัญหา PowerShell escaping/quoting

> [!IMPORTANT]
> **นโยบายปัจจุบัน: คีย์ Google Gemini ใช้เพื่อเจนเสียง `gemini-3.8-flash-tts` เท่านั้น** — Tools ที่เรียก Gemini Vision/Text ได้แก่ `autocute_draft`, `autocute_translate`, `autocute_clip_highlights` และ `autocute_render` (เมื่อไม่ได้ส่ง `from_draft` หรือเปิด `bilingual_sub`) จึง**ปิดไว้ตามค่าเริ่มต้น** และไม่มี Tool ใดบังคับบล็อกให้
> งานผลิตใช้ [TTS-only Workflow](WORKFLOW_TTS_ONLY.md): Agent อ่านเฟรมและเขียนเนื้อหาเอง แล้วเรนเดอร์ผ่าน `.agents/skills/sj88-auto-cute/scripts/tts_only_render.py` (เรียก `render --from-draft` ภายใต้การบล็อก Gemini text ทุกจุด) · `autocute_doctor` อย่าส่ง `ping_api: true` (เป็น request ที่ไม่ใช่ TTS ด้วยคีย์)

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
คืนแคตตาล็อกทั้งหมด: 30 เสียงพากย์, 11 โทนเสียง, 55 ปก, 8 ซับ, 12 อนิเมชั่นตัวหนังสือ, 7 โทนสี, 4 Audio Master, 4 BGM Moods, 4 แพลตฟอร์ม, 7 ภาษา, 5 Compliance Profiles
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

### 3.1 เส้นทางเริ่มต้น: TTS-only Workflow (Gemini = เจนเสียงเท่านั้น)

คีย์ Google Gemini ใช้เพื่อเจนเสียง `gemini-3.8-flash-tts` เท่านั้น — Agent อ่านเฟรมและเขียนเนื้อหาเอง (ไม่ใช้ `autocute_draft` / `autocute_render`) ·
ขั้นตอนละเอียด: [WORKFLOW_TTS_ONLY.md](WORKFLOW_TTS_ONLY.md) และ README (หัวข้อ 🧭 Workflow มาตรฐาน)

```mermaid
flowchart TD
    S["รับคำสั่งจากผู้ใช้"] --> F["tts_only_frames.py<br/>Agent อ่านเฟรม/ฉลากด้วยตัวเอง (0 API)"]
    F --> C["Agent เขียน output/&lt;batch&gt;/content.json<br/>บทพากย์ ปก ป้าย กรอบสินค้า แคปชัน คำแปล EN"]
    C --> K["tts_only_check.py<br/>ต้องได้ hard problems = 0"]
    K --> R["tts_only_render.py<br/>render --from-draft + บล็อก Gemini text<br/>TTS 3.8 = 1 ครั้ง/คลิป"]
    R --> V["tts_only_verify.py<br/>ต้องได้ RESULT: PASS + ดู *_moments.jpg / *_sub_sync.jpg"]
    V --> E{"ผู้ใช้ขอแก้เพิ่ม?"}
    E -- "ปก/ป้าย/อนิเมชัน<br/>(บทพากย์ไม่เปลี่ยน)" --> RV["tts_only_render.py --reuse-voice --force<br/>0 API"]
    E -- "แก้คำในบท / take เดิมเพี้ยน" --> K
```

จาก MCP Server ให้ใช้เฉพาะ `autocute_doctor` (ไม่ส่ง `ping_api`), `autocute_list_catalog`, `autocute_audition` และ `autocute_patch` Tier 0 เท่านั้น

### 3.2 (เดิม) เส้นทางที่ใช้ Gemini Vision/Text — เปิดใช้เฉพาะเมื่อผู้ใช้สั่งชัดเจน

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
5. **คีย์ Gemini ใช้เพื่อเจนเสียงเท่านั้น (TTS-only Workflow)**: ผังด้านบนใช้ได้เต็มรูปแบบเฉพาะเมื่อผู้ใช้เลือกเปิด Gemini Vision/Text เอง — งานผลิตปกติให้ใช้เฉพาะ `autocute_doctor` (ไม่ส่ง `ping_api`), `autocute_audition` และ `autocute_patch` Tier 0 จากผังนี้ ส่วนการเรนเดอร์ทำผ่าน [TTS-only Workflow](WORKFLOW_TTS_ONLY.md) (`tts_only_render.py` 1 TTS request/คลิป, Gemini text 0 ครั้ง) และตรวจผลด้วย `tts_only_verify.py` จนได้ `RESULT: PASS`
