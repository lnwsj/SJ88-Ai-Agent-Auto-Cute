# เลือกไฟล์ครั้งเดียวจนได้คลิปพากย์

**PASS** · รุ่น app2-20261201_183013-r8 · 2/2 คู่ UI/API

## r8_recheck_short

PASS · HTTP 422

[คู่หลักฐาน](pairs/r8_recheck_short__binding.json) · [คำขอ](api/r8_recheck_short/request.json) · [ผลตอบกลับ](api/r8_recheck_short/response.json) · [เวลา](api/r8_recheck_short/timing.json)

เลือกคลิปตั้งแต่ 6 วินาทีเพื่อทำรีวิวพร้อมเสียงพากย์

[เปิดหน้าเว็บและอ่านสถานะความพร้อม](screenshots/r8_recheck_short__01_open_page.png)

[ปุ่มเลือกคลิปก่อนส่งข้อมูล](screenshots/r8_recheck_short__02_input_ready.png)

[เลือกคลิปครั้งเดียว เว็บเริ่มงานอัตโนมัติ](screenshots/r8_recheck_short__03_click_generate.png)

[เว็บแจ้งว่าไฟล์สั้นเกินกำหนด](screenshots/r8_recheck_short__04_result_state.png)

[แสดงข้อผิดพลาดและไม่มีไฟล์ดาวน์โหลด](screenshots/r8_recheck_short__05_audio_ready_or_error.png)

## r8_recheck_mala

PASS · HTTP 202

[คู่หลักฐาน](pairs/r8_recheck_mala__binding.json) · [คำขอ](api/r8_recheck_mala/request.json) · [ผลตอบกลับ](api/r8_recheck_mala/response.json) · [เวลา](api/r8_recheck_mala/timing.json)

คลิปพร้อมแล้ว

ก่อนรีเฟรช queued หลังรีเฟรช queued งาน f5d28a9de32e4a7d92ee577259d70c1b

[MP4 ที่ดาวน์โหลดจากหน้าเว็บ](../../../output/app2_one_upload_20261201_183013/r8_recheck/VID_20261129_140916_auto_review.mp4) · [SRT ที่ดึงจาก API ของงานเดียวกัน](../../../output/app2_one_upload_20261201_183013/r8_recheck/VID_20261129_140916_auto_review.srt)

![ภาพเทียบคัตและซูมจากคลิปจริง](screenshots/r8_recheck_mala__physical_frames.jpg)

![ภาพเทียบตำแหน่งสติกเกอร์ปิด QR](screenshots/r8_recheck_mala__qr_physical.png)

[เปิดหน้าเว็บและอ่านสถานะความพร้อม](screenshots/r8_recheck_mala__01_open_page.png)

[ปุ่มเลือกคลิปก่อนส่งข้อมูล](screenshots/r8_recheck_mala__02_input_ready.png)

[เลือกคลิปครั้งเดียว เว็บเริ่มงานอัตโนมัติ](screenshots/r8_recheck_mala__03_click_generate.png)

[งานเดิมอยู่ระหว่างประมวลผล](screenshots/r8_recheck_mala__03_before_reload.png)

[รีเฟรชแล้วเว็บติดตามงานเดิมต่อ](screenshots/r8_recheck_mala__03_after_reload.png)

[สถานะสุดท้ายของงานเดิมหลังรีเฟรช](screenshots/r8_recheck_mala__04_result_state.png)

[คลิปเล่นในหน้าและพร้อมดาวน์โหลด](screenshots/r8_recheck_mala__05_audio_ready_or_error.png)
