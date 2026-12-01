# เลือกไฟล์ครั้งเดียวจนได้คลิปพากย์

**FAIL** · รุ่น app2-20261201_183013-r8 · 1/2 คู่ UI/API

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

FAIL · HTTP 202

[คู่หลักฐาน](pairs/r8_recheck_mala__binding.json) · [คำขอ](api/r8_recheck_mala/request.json) · [ผลตอบกลับ](api/r8_recheck_mala/response.json) · [เวลา](api/r8_recheck_mala/timing.json)

คลิปพร้อมแล้ว

ก่อนรีเฟรช queued หลังรีเฟรช queued งาน f5d28a9de32e4a7d92ee577259d70c1b

[MP4 ที่ดาวน์โหลดจากหน้าเว็บ](../../../output/app2_one_upload_20261201_183013/r8_recheck/VID_20261129_140916_auto_review.mp4) · [SRT ที่ดึงจาก API ของงานเดียวกัน](../../../output/app2_one_upload_20261201_183013/r8_recheck/VID_20261129_140916_auto_review.srt)

![ภาพเทียบคัตและซูมจากคลิปจริง](screenshots/r8_recheck_mala__physical_frames.jpg)

![ภาพเทียบตำแหน่งสติกเกอร์ปิด QR](screenshots/r8_recheck_mala__qr_physical.png)

จุดที่ตรวจไม่ผ่าน qr_mask_opaque_through_terminal_frame

[เปิดหน้าเว็บและอ่านสถานะความพร้อม](screenshots/r8_recheck_mala__01_open_page.png)

[ปุ่มเลือกคลิปก่อนส่งข้อมูล](screenshots/r8_recheck_mala__02_input_ready.png)

[เลือกคลิปครั้งเดียว เว็บเริ่มงานอัตโนมัติ](screenshots/r8_recheck_mala__03_click_generate.png)

[งานเดิมอยู่ระหว่างประมวลผล](screenshots/r8_recheck_mala__03_before_reload.png)

[รีเฟรชแล้วเว็บติดตามงานเดิมต่อ](screenshots/r8_recheck_mala__03_after_reload.png)

[สถานะสุดท้ายของงานเดิมหลังรีเฟรช](screenshots/r8_recheck_mala__04_result_state.png)

[คลิปเล่นในหน้าและพร้อมดาวน์โหลด](screenshots/r8_recheck_mala__05_audio_ready_or_error.png)

## ประวัติการทดสอบ

รอบแรก **FAIL** เพราะ Chrome ล้างสำเนาผลตอบกลับ XHR ก่อนเก็บ JSON จึงหยุดรอบแรกระหว่างอัปโหลดคลิปจริงและก่อนรับใบงาน เซิร์ฟเวอร์ตรวจพบการจองเสียงใหม่ 0 ครั้ง ชุดทดสอบรอบถัดไปเก็บข้อมูลจริงจาก XHR ในหน้า และใช้หลักฐานของรอบนั้นกับผลล่าสุด

[รายงานรอบแรกและคำอธิบายต้นเหตุ](attempts/r8_capture_initial/report.html)

## รุ่นที่ติดตั้งและการตรวจต้นฉบับ

[ผลทดสอบซอร์สชุด deploy](logs/exact_staged_source_tests.log) · [เทียบ SHA ของรุ่นที่ deploy](logs/app_release_parity.json) · [บันทึกการ deploy รุ่น R8](logs/deploy_release_r8.log) · [HTTPS และสถานะปลายทาง](logs/public_tls_health.json) · [ตรวจตำแหน่ง QR จากต้นฉบับ](logs/source_qr_audit_v3.log)

## ผลจากไฟล์ที่ดาวน์โหลดจริง

วิดีโอ 1080 × 1920 ยาว 12.53 วินาที ระดับเสียง -14.82 LUFS และระดับพีก -4.42 dBTP

ตรวจจากเฟรมจริงพบคัต 5 จุด ซูมเปลี่ยนใน 6 ช็อต และเอฟเฟกต์ภาพ 3 ครั้ง ซับ 14 ช่วง

ใช้ TTS 1 ครั้ง ผลถอดเสียงด้วย Whisper ในเครื่องตรงกับบท 91.49% ในระดับอักขระ ยังรอฟังทวนการออกเสียง

ตรวจ QR จากไฟล์ผลลัพธ์ 50 เฟรมที่ 4 เฟรมต่อวินาที พบโค้ดที่ถอดได้ 0 ตำแหน่ง [ผลตรวจ QR](logs/r8_recheck_mala__qr_physical.json)

## การปิด QR ที่เฟรมสุดท้าย

ตรวจเฟรมสุดท้ายที่ 12.500 วินาทีแล้วพบว่าสติกเกอร์โปร่งลงจนเห็นลาย QR ด้านหลัง คลิปนี้จึง **ไม่ผ่านเกณฑ์การปิด QR** แม้ตัวอ่าน QR ถอดรหัสจากเฟรมที่สุ่มตรวจไม่ได้

[ภาพเทียบก่อนเฟรมสุดท้าย](screenshots/independent_qr_last_frame_roi.png) · [ผลตรวจและแนวทางแก้ที่ผูกกับ SHA](logs/independent_qr_verdict_r8.json)

[ภาพซับฝังในไฟล์ที่ดาวน์โหลดจริง](screenshots/r8_recheck_mala__caption_frames.png)
