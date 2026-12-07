# รายงานสร้างป้ายข้อความด้านบนวิดีโอ

- Project ID / Name: SJ88-Ai-Agent-Auto-Cute
- Repo: D:\codex\SJ88-Ai-Agent-Auto-Cute
- Run: cover_art_refresh_20261207_160908
- สถานะ: **BLOCKED / Acceptance FAIL**

## ขอบเขตและผลที่ทำ

ผู้ใช้ระบุให้ภาพปกเป็นป้ายข้อความขนาดเล็กด้านบน ไม่เต็มเฟรม และไม่ใส่สินค้า งานสุดท้ายใช้ PNG โปร่งใสคนละใบต่อคลิป แสดง 3 วินาทีแรก วางกึ่งกลางด้านบนที่ขอบบน 3.5% โดยจำกัดไม่เกิน 82% ของความกว้างและ 22% ของความสูงวิดีโอแนวตั้ง

ประมวลผลวิดีโอต้นฉบับ 6 ไฟล์ใน C:\Users\sj88888888\Videos\000000 ผ่านคำสั่ง MCP จากแชท ผล MP4 ทั้ง 6 อยู่ในโฟลเดอร์ output/; ต้นฉบับมี SHA256 ก่อน/หลังตรงกันทั้งหมด

## หลักฐานและเกณฑ์

- API request/response/timing ผูก ID และข้อมูลป้ายตรงกัน: **6/6 PASS**
- ตรวจสื่อจริง (output, portrait 1080×1920, duration delta ≤0.1s, AAC, source hash, QA): **6/6 PASS**
- คู่ UI+API ผ่าน: **0/6**; แต่ละคู่เป็น **FAIL** เพราะไม่มี Browser UI screenshots
- Pair completeness: **0%**; pair consistency แบบ UI+API: **0%** (API ภายในสอดคล้อง 100%)
- Checks ตามตัวตรวจ evidence bundle: **45/93 ผ่าน**; ขาดภาพ UI 30/30 รายการ
- Evidence validator: **FAIL**, critical_errors **48** (30 ภาพ UI ขาด, 12 request ID/mode-hash binding checks, 6 pair verdicts); critical media errors: **0**; required artifacts ครบ: **ไม่ครบ**

ภาพเฟรมที่ดึงจากวิดีโอและ contact sheet เป็นหลักฐานผล render เท่านั้น ไม่นับแทนภาพหน้าจอ Browser UI

## RCA และข้อจำกัด

จัดประเภทสาเหตุ: external_browser_tool_policy. Browser runtime ของ node_repl ตอบ Transport closed สองครั้ง จากนั้น CUA ปฏิเสธการเปิดไฟล์ report ผ่าน file:// เพราะอนุญาตเฉพาะ http:/https: และกำชับห้ามใช้ workaround, indirect execution, raw CDP/browser commands, alternate browser surfaces หรือหลบเลี่ยง policy จึงหยุดการลองเปิดเบราว์เซอร์และไม่สร้างภาพแทน

## Corrective plan

ให้ผู้ใช้แนบภาพหน้าจอจริง 5 ขั้นต่อคลิป (รวม 30 ภาพ) จาก Browser UI ที่ได้รับอนุญาต จากนั้นผูกภาพเข้ากับ pair_id เดิม ตรวจ request ID/mode/text hash ระหว่าง UI/API แล้วรัน gate ซ้ำ โดยไม่ใช้ภาพเฟรมวิดีโอแทน UI

## ข้อสังเกตเสียง

ทุก output มี AAC และคง audio stream ไว้ แต่ QA ให้ warning audio_too_quiet; ยังไม่มีการอ้างว่าได้ฟังรับรองโดยมนุษย์

## ประวัติการทดลอง

- Attempt 1 — **FAIL**: Initial MCP patch rejected because fixture display_script was empty; retained in per-clip api/attempt_01 evidence.
- Attempt 2 — **FAIL**: Landscape full-frame title art rendered but was visibly clipped on portrait output; superseded and retained under attempt_01_landscape.
- Attempt 3 — **SUPERSEDED**: Portrait full-frame title art rendered, then the user clarified the artwork must be a small top badge with no product; retained under attempt_02_portrait_full_frame.
- Attempt 4 — **MEDIA_PASS_UI_BLOCKED**: Six unique transparent text badges rendered as top overlays; API and media checks passed, but paired Browser UI screenshots could not be captured because of the browser policy blocker.

## ไฟล์หลักฐาน

- summary.json, test_matrix.json, pairs/*__binding.json
- api/<testcase>/{request,response,timing}.json
- covers/contact_sheet.png, output/rendered_overlay_contact_sheet.jpg
- logs/browser_evidence_blocker.log, logs/attempt_history.log, logs/evidence_bundle_validation_cli.json, media_validation.json
- Browser UI screenshots: ไม่มี; โฟลเดอร์ screenshots/ คงว่างตามจริง

- Attempt 5 — **REPORT_SCHEMA_FAIL_CORRECTED**: เพิ่ม API alias ที่ผูกกับ pair_id และฟิลด์ test matrix ตาม validator
- Attempt 6 — **FAIL_BLOCKED**: validator 45/93; ขาดภาพ UI/คู่ UI/API จึงยังไม่ผ่าน
