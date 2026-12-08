# รายงาน: AutoCute Resumable Workflow Program

**Project:** SJ88-Ai-Agent-Auto-Cute<br>
**ผล:** PASS หลังแก้ root cause และรันทดสอบซ้ำ<br>
**วันทดสอบ:** 8 ธันวาคม 2026 (เวลา Asia/Bangkok)<br>
**โปรแกรม:** scripts/autocute_workflow.py<br>
**หลักฐานคู่ UI/API:** AUTO_INPUT_E539A33FA842_3S15S-001-L1<br>
**ขอบเขตสื่อ:** คลิปทดสอบชั่วคราว 15 วินาทีที่ตัดจาก D:\footage 90003\GX015124.MP4; ต้นฉบับและคลิปส่งมอบเดิมไม่ได้ถูกแก้

## ผลที่ตรวจได้จริง

| Gate | ผล | หลักฐาน |
|---|---:|---|
| start สร้าง checkpoint และหยุดรอขั้นบรรณาธิการ | PASS | workflow_state.json, workflow_events.jsonl, log ใน logs/ |
| ตัดภาพก่อนเสียง 15 วินาทีเป็น 5 ช็อต ช็อตละ 3 วินาที | PASS | picture manifest; ช่วงต้นฉบับ 0–450 เฟรมไม่ทับกันและ picture gate เป็น PASS |
| รอให้เขียนบทหลังเห็นภาพ | PASS | CLI state WAITING_FOR_SCRIPTS |
| บทไทย/อังกฤษผูก picture hash และ CTA ถูกต้อง | PASS | scripts/clip_001.json ใน work, editorial gate |
| รอปก PNG ใหม่ก่อนเริ่มพากย์ | PASS | CLI state WAITING_FOR_COVER_ART |
| ปกมีตัวหนังสือไทย โปร่งใส และไม่ซ้ำกับงานเดิมที่ค้นพบ | PASS | cover registration receipt; regression ทดสอบการปฏิเสธ hash ปกซ้ำข้าม run |
| OmniVoice ผ่าน Browser UI และ API คู่ | PASS | [pair binding](pairs/AUTO_INPUT_E539A33FA842_3S15S-001-L1__binding.json) |
| ตรวจเสียง/การเล่นและรายงาน | PASS | [summary](summary.json), [test matrix](test_matrix.json), 16/16 provider checks |
| ส่งออก ZIP และตรวจ CRC/hash | PASS | SHA-256 2d5cb23dd3ffff454f58eba41aaf01f5d02f0997c4d96cc9a91e11c4998f1c78 |
| resume ซ้ำหลังเสร็จ | PASS | ยังเลือก pair เดิมและ voice stage ไม่เพิ่มจาก 2 attempts |
| automated regression | PASS | [pytest output](logs/regression_tests.log), [JUnit XML](logs/regression_tests.junit.xml), 72 passed / 0 failed |

**เกณฑ์รวม:** 100/100 checks ผ่าน, pair completeness 100%, pair consistency 100%, playback 1/1, critical errors 0.

## RCA และการแก้ไข

### ความล้มเหลวที่เจอระหว่างรอบแรก

1. Help ภาษาไทยล้มเมื่อ Windows console ใช้ cp1252.
2. โฟลเดอร์ใหม่ถูกปฏิเสธ เพราะโปรแกรมสร้าง .workflow.lock ก่อนตรวจว่าโฟลเดอร์ว่าง.
3. stage command prepare เขียนสถานะคนละชื่อกับ stage picture.
4. event writer ได้พาธ work เป็น string แล้วต่อ path ไม่ได้.
5. voice QA ปฏิเสธ pair prefix ที่มีตัวพิมพ์เล็กและขีด; attempt นี้หยุดก่อนส่ง TTS/API.

รายละเอียด root cause: [regression findings](logs/regression_initial_findings.log), [voice stage failure log](logs/workflow_004_voice_20261207T235414_460731Z.log).

### Preflight เมื่อกลับมาใช้และเครื่องมือไม่พร้อม

พบจาก code review ว่าถ้า runtime หายระหว่างกลับมาทำงาน checkpoint อาจดูเหมือนยัง running ทั้งที่ preflight หยุดแล้ว เพิ่มการเก็บสถานะ blocked แยกจาก stage ที่กำลังทำ และรายงาน preflight ใหม่ตาม timestamp โดยไม่ทับ report หลัก สำหรับ start ใหม่จะไม่สร้าง work ที่ค้างครึ่งทาง; สำหรับ resume จะบันทึก blocker ลง checkpoint และเรียก resume path เดิมได้หลังแก้ environment ทดสอบแล้วด้วยกรณี start และ resume แยกกันใน regression suite ชุดท้ายยังตรวจแท็กส่ง TTS, การรวม style direction, hash บทที่พูดจริง และ arguments ของ MCP ที่ใช้สั่งผ่านแชท

### การตั้งค่า test suite สำหรับ source layout

ตอนเพิ่มชุดทดสอบ voice plan และ captions เข้ามาทดสอบแยกครั้งแรก pytest หาแพ็กเกจ sj88_autocute ไม่เจอ เพราะ repository วางแพ็กเกจไว้ใต้ src/ แต่ยังไม่มี pytest path config เพิ่ม pytest.ini (pythonpath = src) แล้วรัน regression 4 ไฟล์ได้ 18 ผ่าน 0 ล้มเหลว จากนั้นเพิ่มกรณี preflight, TTS tag/style และ MCP; ชุด regression สุดท้าย 7 ไฟล์ได้ 72 ผ่าน 0 ล้มเหลว รายละเอียดการลองครั้งแรกและ root cause: [regression collection note](logs/regression_collection_attempt.log), [final pytest output](logs/regression_tests.log).

### การแก้ไขและการยืนยันซ้ำ

- บังคับ stdout/stderr ของ CLI เป็น UTF-8 และบล็อก checkpoint ที่ JSON shape ไม่ถูกต้องด้วยข้อผิดพลาดที่อ่านได้.
- ยอมรับ .workflow.lock เพียงไฟล์เดียวใน work directory ใหม่.
- map prepare ไปยัง checkpoint stage picture; event writer แปลงพาธเป็น Path.
- เก็บ subprocess PID, หยุด process tree เมื่อขัดจังหวะ และบล็อก resume ขณะ child เดิมยังทำงาน.
- บังคับ pair prefix/attempt เป็นตัวพิมพ์ใหญ่และขีดล่างตาม Browser QA contract; ซ่อม prefix ใน checkpoint ที่ยังไม่มีเสียงสำเร็จได้โดยเก็บประวัติ attempt เดิม.
- ปฏิเสธ PNG ปกที่มี SHA-256 ซ้ำกับงานก่อนหน้าที่ค้นพบใน output/work parent.
- รันต่อจาก checkpoint ที่ล้มเหลว ผลสุดท้าย complete; resume ซ้ำหลัง complete ไม่สร้างเสียงซ้ำ.

## บันทึกปิดงานใน AI Full Dev

PATCH สถานะเสร็จของ activity 20884, activity 20885 และ plan 2955 ผ่าน HTTP 200 โดยใช้สถานะ `done` ซึ่งเป็นค่าที่ API ของระบบนี้อนุญาต พร้อมแนบหลักฐาน commit, remote SHA, regression และ report ไว้ใน evidence ของแต่ละรายการ คำขอ/คำตอบ/เวลาเก็บไว้ใต้ `api/activity_20884_done/`, `api/activity_20885_done/` และ `api/plan_2955_done/`.

ระหว่างอัปเดตพบข้อผิดพลาดของตัวอัปเดต: attempt แรกประกอบ path activities ผิดเป็น `/api/activitys/...` จึงได้ 404; attempt ถัดไปใช้ path ถูกแต่ส่ง `status=complete` ซึ่ง API ปฏิเสธด้วย 400 และแจ้ง enum ที่ใช้ได้ จากนั้นแก้เป็น plural path แบบระบุชัด (`activities`, `plans`) และ `status=done`; ส่งซ้ำทั้งสามรายการได้ HTTP 200 สำเร็จ ความผิดพลาดนี้อยู่ในงานบันทึกสถานะ ไม่กระทบ workflow/media testcase หลัก RCA และประวัติทุก attempt: [AI Full Dev status update RCA](logs/ai_full_dev_status_update_rca.md).

## หลักฐาน UI + API

Browser screenshots 5 สถานะและ API request/response/timing ผูกกับ pair ID เดียวกัน:

- [ภาพ 01_open_page](screenshots/AUTO_INPUT_E539A33FA842_3S15S-001-L1__01_open_page.png)
- [ภาพ 02_input_ready](screenshots/AUTO_INPUT_E539A33FA842_3S15S-001-L1__02_input_ready.png)
- [ภาพ 03_click_generate](screenshots/AUTO_INPUT_E539A33FA842_3S15S-001-L1__03_click_generate.png)
- [ภาพ 04_result_state](screenshots/AUTO_INPUT_E539A33FA842_3S15S-001-L1__04_result_state.png)
- [ภาพ 05_audio_ready_or_error](screenshots/AUTO_INPUT_E539A33FA842_3S15S-001-L1__05_audio_ready_or_error.png)
- [คำขอ API](api/AUTO_INPUT_E539A33FA842_3S15S-001-L1/request.json)
- [คำตอบ API](api/AUTO_INPUT_E539A33FA842_3S15S-001-L1/response.json)
- [เวลา API](api/AUTO_INPUT_E539A33FA842_3S15S-001-L1/timing.json)
- [Pair binding](pairs/AUTO_INPUT_E539A33FA842_3S15S-001-L1__binding.json)

## ข้อจำกัดการรับรอง

ทดสอบ workflow กับคลิปทดลองหนึ่งคลิปและ OmniVoice บนเครื่องนี้ ไม่ใช่การรับรองว่าโมเดล, GPU, browser หรือ provider ภายนอกทุกเครื่องพร้อมใช้งานเสมอ runbook ระบุเงื่อนไขและวิธี recovery สำหรับงานชุดจริงไว้ที่ [AUTOCUTE_WORKFLOW_PROGRAM.md](../../AUTOCUTE_WORKFLOW_PROGRAM.md).
