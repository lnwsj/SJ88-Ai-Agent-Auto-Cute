# เลือกไฟล์ครั้งเดียวจนได้คลิปพากย์

**PASS** · รุ่น app2-20261201_183013-r9 · 2/2 คู่ UI/API

## r9_short

PASS · HTTP 422

[คู่หลักฐาน](pairs/r9_short__binding.json) · [คำขอ](api/r9_short/request.json) · [ผลตอบกลับ](api/r9_short/response.json) · [เวลา](api/r9_short/timing.json)

เลือกคลิปตั้งแต่ 6 วินาทีเพื่อทำรีวิวพร้อมเสียงพากย์

[เปิดหน้าเว็บและอ่านสถานะความพร้อม](screenshots/r9_short__01_open_page.png)

[ปุ่มเลือกคลิปก่อนส่งข้อมูล](screenshots/r9_short__02_input_ready.png)

[เลือกคลิปครั้งเดียว เว็บเริ่มงานอัตโนมัติ](screenshots/r9_short__03_click_generate.png)

[เว็บแจ้งว่าไฟล์สั้นเกินกำหนด](screenshots/r9_short__04_result_state.png)

[แสดงข้อผิดพลาดและไม่มีไฟล์ดาวน์โหลด](screenshots/r9_short__05_audio_ready_or_error.png)

## r9_mala

PASS · HTTP 202

[คู่หลักฐาน](pairs/r9_mala__binding.json) · [คำขอ](api/r9_mala/request.json) · [ผลตอบกลับ](api/r9_mala/response.json) · [เวลา](api/r9_mala/timing.json)

คลิปพร้อมแล้ว

ก่อนรีเฟรช queued หลังรีเฟรช reading_review งาน 56b59521bffa4ad6b170e7632ccc9835

[MP4 ที่ดาวน์โหลดจากหน้าเว็บ](../../../output/app2_one_upload_20261201_183013/r9/VID_20261129_140916_auto_review.mp4) · [SRT ที่ดึงจาก API ของงานเดียวกัน](../../../output/app2_one_upload_20261201_183013/r9/VID_20261129_140916_auto_review.srt)

![ภาพเทียบคัตและซูมจากคลิปจริง](screenshots/r9_mala__physical_frames.jpg)

![ภาพเทียบตำแหน่งสติกเกอร์ปิด QR](screenshots/r9_mala__qr_physical.png)

[เปิดหน้าเว็บและอ่านสถานะความพร้อม](screenshots/r9_mala__01_open_page.png)

[ปุ่มเลือกคลิปก่อนส่งข้อมูล](screenshots/r9_mala__02_input_ready.png)

[เลือกคลิปครั้งเดียว เว็บเริ่มงานอัตโนมัติ](screenshots/r9_mala__03_click_generate.png)

[งานเดิมอยู่ระหว่างประมวลผล](screenshots/r9_mala__03_before_reload.png)

[รีเฟรชแล้วเว็บติดตามงานเดิมต่อ](screenshots/r9_mala__03_after_reload.png)

[สถานะสุดท้ายของงานเดิมหลังรีเฟรช](screenshots/r9_mala__04_result_state.png)

[คลิปเล่นในหน้าและพร้อมดาวน์โหลด](screenshots/r9_mala__05_audio_ready_or_error.png)

## ประวัติการทดสอบ

รอบแรก **FAIL** เพราะ Chrome ล้างสำเนาผลตอบกลับ XHR ก่อนเก็บ JSON จึงหยุดรอบแรกระหว่างอัปโหลดคลิปจริงและก่อนรับใบงาน เซิร์ฟเวอร์ตรวจพบการจองเสียงใหม่ 0 ครั้ง ชุดทดสอบรอบถัดไปเก็บข้อมูลจริงจาก XHR ในหน้า และใช้หลักฐานของรอบนั้นกับผลล่าสุด

[รายงานรอบแรกและคำอธิบายต้นเหตุ](attempts/r8_capture_initial/report.html)

รอบ R8 ผ่านการทำงานตั้งแต่เลือกไฟล์ถึงดาวน์โหลด แต่เฟรมสุดท้ายยังเห็นลาย QR ผ่านสติกเกอร์ที่จางลง รอบนี้จึงตรวจเฟรมปลายคลิปซ้ำหลังแก้การปิด QR และตรวจว่าได้ใช้ไฟล์เสียงพากย์เดิมตามใบรับงาน

[ผล R8 ก่อนแก้ QR](before_r9_report.html) · [ภาพเฟรมสุดท้ายของ R8](screenshots/independent_qr_last_frame_roi.png)

## รุ่นที่ติดตั้งและการตรวจต้นฉบับ

[ผลทดสอบซอร์สชุด deploy R9](logs/exact_staged_r9_tests.log) · [เทียบ SHA ของรุ่น R9](logs/app_release_parity_r9.json) · [บันทึกการ deploy รุ่น R9](logs/deploy_release_r9.log) · [HTTPS และสถานะปลายทาง R9](logs/public_tls_health_r9.json) · [ตรวจซอร์สการใช้เสียงเดิม](logs/r9_voice_reuse_tests.log) · [ตรวจการใช้เสียงเดิมบนเครื่องจริง](logs/production_reuse_probe.log) · [ตรวจตำแหน่ง QR จากต้นฉบับ](logs/source_qr_audit_v3.log)

## ผลจากไฟล์ที่ดาวน์โหลดจริง

[คลิปพร้อมส่งในโฟลเดอร์ 00033](../../../output/Real/00033/VID_20261129_140916_reels.mp4) · [หลักฐานการบันทึกและตรวจ SHA-256](logs/saved_reel_r9.json)

วิดีโอ 1080 × 1920 ยาว 12.53 วินาที ระดับเสียง -14.82 LUFS และระดับพีก -4.42 dBTP

ตรวจจากเฟรมจริงพบคัต 5 จุด ซูมเปลี่ยนใน 6 ช็อต และเอฟเฟกต์ภาพ 3 ครั้ง ซับ 14 ช่วง

ใช้ TTS 0 ครั้ง ผลถอดเสียงด้วย Whisper ในเครื่องตรงกับบท 91.49% ในระดับอักขระ ยังรอฟังทวนการออกเสียง

เสียงจากไฟล์ MP4 ก่อนและหลังแก้ QR มี SHA-256 ของ PCM ที่ถอดด้วย FFmpeg ตรงกัน [ผลเทียบเสียงจากทั้งสองไฟล์](logs/r9_mala_download_audio_comparison.json)

ตรวจ QR จากไฟล์ผลลัพธ์ 50 เฟรมที่ 4 เฟรมต่อวินาที พบโค้ดที่ถอดได้ 0 ตำแหน่ง [ผลตรวจ QR](logs/r9_mala__qr_physical.json)

## การปิด QR ที่เฟรมสุดท้าย

ตรวจเทียบ 26 คู่เฟรมจากต้นฉบับและ MP4 เดียวกับที่ดาวน์โหลด สติกเกอร์ปิดทึบถึงเฟรมสุดท้ายที่ 12.500 วินาที [ผลตรวจที่ผูกกับ SHA-256](logs/independent_qr_verdict_r9.json)

[ภาพเฟรมสุดท้าย](screenshots/r9_independent_qr_last_frame_roi.png) · [ภาพเทียบตำแหน่ง QR หลายช่วง](screenshots/r9_independent_qr_anchor_roi.jpg)

[ภาพซับฝังในไฟล์ที่ดาวน์โหลดจริง](screenshots/r9_mala__caption_frames.png)
