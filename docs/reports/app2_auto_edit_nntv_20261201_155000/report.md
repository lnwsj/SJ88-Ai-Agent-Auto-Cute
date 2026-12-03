# AutoCute Studio · โหมดตัดต่อพร้อมพากย์ไทย

**PASS_TECHNICAL** · รุ่น app2-20261201_155000-r5 · [เปิดเว็บ](https://app2.cutdee.com/)

## ตรวจงานส่งจริงใน output

ตรวจไฟล์ `output/Real/00024–00028` ที่มาจากต้นฉบับ nntv ชุดเดียวกัน SHA-256 เทียบกับ Reels ใน manifest ตรง 5/5 และ ffprobe พบแทร็กเสียงทุกไฟล์ ต้นทางของเสียงใน manifest เป็น `audio_mode=ai` จาก Gemini 3.8 Flash TTS ทั้งห้าคลิป [ผลตรวจไฟล์และ manifest](logs/historical_output_reference.json)

| ชุดส่ง | ต้นฉบับ | เสียง AI | ช็อต | จำนวน SFX | หลักฐาน |
|---|---|---|---:|---:|---|
| 00024 | VID_20261126_213040 | Zephyr | 7 | 17 | [คลิปส่งจริง](../../../output/Real/00024/VID_20261126_213040_reels.mp4) · [manifest](../../../output/batch_20261201_nntv3/VID_20261126_213040/manifest.json) |
| 00025 | VID_20261201_125627 | Aoede | 7 | 17 | [คลิปส่งจริง](../../../output/Real/00025/VID_20261201_125627_reels.mp4) · [manifest](../../../output/batch_20261201_nntv_new/VID_20261201_125627/manifest.json) |
| 00026 | VID_20261201_125847 | Leda | 7 | 17 | [คลิปส่งจริง](../../../output/Real/00026/VID_20261201_125847_reels.mp4) · [manifest](../../../output/batch_20261201_nntv_new/VID_20261201_125847/manifest.json) |
| 00027 | VID_20261201_130102 | Kore | 6 | 16 | [คลิปส่งจริง](../../../output/Real/00027/VID_20261201_130102_reels.mp4) · [manifest](../../../output/batch_20261201_nntv_new/VID_20261201_130102/manifest.json) |
| 00028 | VID_20261201_130200 | Despina | 9 | 19 | [คลิปส่งจริง](../../../output/Real/00028/VID_20261201_130200_reels.mp4) · [manifest](../../../output/batch_20261201_nntv_new/VID_20261201_130200/manifest.json) |

งานเดิมใช้คัตตามจังหวะ ซูมสลับมุมกว้างกับช็อตระยะใกล้ และ fade เอฟเฟกต์เปลวไฟ ประกาย และแสงกวาดผูกกับคำพากย์และตำแหน่งอาหาร มีเพลงแนวทำอาหาร ซับไทย–อังกฤษ และการ์ดท้าย รุ่นเว็บในรายงานนี้ใช้เสียง Kore เอฟเฟกต์แสงสั้นกับเสียง whoosh ที่จุดเปลี่ยนช็อต ความเหมือนกับงานเดิมตรวจได้เฉพาะการสร้างเสียงใหม่ การตัดสลับ และซูมเคลื่อนไหว

![เปลวไฟ ประกาย และแสงกวาดจากคลิป 00024](screenshots/historical_VID_20261126_213040__fx.jpg)

![เอฟเฟกต์จากคลิป 00028](screenshots/historical_VID_20261201_130200__fx.jpg)

## ที่แก้

- เพิ่มโหมดตัดต่อพร้อมพากย์ไทย ผู้ใช้ใส่บทไทยจากสิ่งที่เกิดขึ้นในคลิป ระบบสร้างเสียงใหม่ผ่าน Gemini TTS จัดซับจากบท และตัดต่อให้พอดีกับเสียง งานมี SHA-256 ของเสียงที่สร้างและข้อมูลช็อต
- สลับเฟรมกว้างกับซูมเข้าใกล้และเคลื่อนกล้องจริง ตัดข้ามเวลาในต้นฉบับ และใส่เอฟเฟกต์แสงสั้นบนช็อตที่กำหนด ผสมเสียงเปลี่ยนช็อตไว้ใต้เสียงพากย์เมื่ออยู่ในช่วงเสียง
- ใช้เฉพาะบริการสร้างเสียงจาก Google ส่วนบทตัวอย่างเขียนจากเฟรมต้นฉบับ ซับจัดเวลาด้วย Whisper ในเครื่อง มีตัวเลือกคงเสียงต้นฉบับในหน้าเดียวกัน

## ทดสอบกับไฟล์จริง nntv

ผ่าน 5/5 คู่จากหน้าเว็บและ API รวม 235/235 checks ตรวจ MP4 และ SRT ที่ Chrome ดาวน์โหลดจริงเทียบกับ API พร้อมตรวจการเล่น 1080×1920 ภาพซูม จุดตัด เอฟเฟกต์ และคลื่นเสียง

| ต้นฉบับ | ผล | ช็อต / จุดตัด | ช่วงซูมตามที่เรนเดอร์ | เอฟเฟกต์ที่เห็นจากเฟรม | LUFS | หลักฐาน |
|---|---|---:|---:|---:|---:|---|
| 20261126_213040 | PASS | 4 / 3 | 1.00×–1.54× | 2 | -15.3 | [MP4](../../../output/app2_auto_edit_nntv_20261201_155000/r5_first/VID_20261126_213040/VID_20261126_213040_creative.mp4) · [SRT](../../../output/app2_auto_edit_nntv_20261201_155000/r5_first/VID_20261126_213040/VID_20261126_213040_creative.srt) · [เทียบเฟรม](screenshots/r5_first_VID_20261126_213040__physical_frames.jpg) · [คู่ UI+API](pairs/r5_first_VID_20261126_213040__binding.json) · [วิเคราะห์ไฟล์](logs/r5_first_VID_20261126_213040_media.json) |
| 20261201_125627 | PASS | 4 / 3 | 1.00×–1.54× | 2 | -14.39 | [MP4](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_125627/VID_20261201_125627_creative.mp4) · [SRT](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_125627/VID_20261201_125627_creative.srt) · [เทียบเฟรม](screenshots/r5_batch_VID_20261201_125627__physical_frames.jpg) · [คู่ UI+API](pairs/r5_batch_VID_20261201_125627__binding.json) · [วิเคราะห์ไฟล์](logs/r5_batch_VID_20261201_125627_media.json) |
| 20261201_125847 | PASS | 4 / 3 | 1.00×–1.54× | 2 | -15.3 | [MP4](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_125847/VID_20261201_125847_creative.mp4) · [SRT](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_125847/VID_20261201_125847_creative.srt) · [เทียบเฟรม](screenshots/r5_batch_VID_20261201_125847__physical_frames.jpg) · [คู่ UI+API](pairs/r5_batch_VID_20261201_125847__binding.json) · [วิเคราะห์ไฟล์](logs/r5_batch_VID_20261201_125847_media.json) · [ตรวจเอฟเฟกต์ซ้ำ](logs/r5_batch_VID_20261201_125847__effect_followup.json) |
| 20261201_130102 | PASS | 4 / 3 | 1.00×–1.54× | 2 | -14.99 | [MP4](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_130102/VID_20261201_130102_creative.mp4) · [SRT](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_130102/VID_20261201_130102_creative.srt) · [เทียบเฟรม](screenshots/r5_batch_VID_20261201_130102__physical_frames.jpg) · [คู่ UI+API](pairs/r5_batch_VID_20261201_130102__binding.json) · [วิเคราะห์ไฟล์](logs/r5_batch_VID_20261201_130102_media.json) |
| 20261201_130200 | PASS | 4 / 3 | 1.00×–1.54× | 2 | -15.22 | [MP4](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_130200/VID_20261201_130200_creative.mp4) · [SRT](../../../output/app2_auto_edit_nntv_20261201_155000/r5_batch/VID_20261201_130200/VID_20261201_130200_creative.srt) · [เทียบเฟรม](screenshots/r5_batch_VID_20261201_130200__physical_frames.jpg) · [คู่ UI+API](pairs/r5_batch_VID_20261201_130200__binding.json) · [วิเคราะห์ไฟล์](logs/r5_batch_VID_20261201_130200_media.json) |

Whisper ถอดอักขระไทยตรงกับบท 83.72%–96.00% เทียบรูปคลื่นเสียงกับต้นฉบับและตรวจ SHA-256 ของ MP4 กับ SRT ทุกไฟล์ การออกเสียงยังรอการฟังทวนด้วยคน ในคลิปแรกปกเปิดทับซับบางช่วง ส่วนไฟล์ SRT เก็บบทครบ

ตัวตรวจสีเบื้องต้นนับเอฟเฟกต์ในคลิป 125847 ได้หนึ่งช่วงเนื่องจากพื้นภาพสีอุ่น ตรวจซ้ำจากขอบแถบสีที่ขยายและหายไปใน MP4 เดิมจึงยืนยันได้ทั้งสองช่วง [ภาพจากเฟรมตรวจซ้ำ](screenshots/r5_batch_VID_20261201_125847__effect_followup.png)

## HTTPS และรุ่นที่ deploy

- ทั้งห้าคู่ตรวจ HTTPS แบบตรวจสอบใบรับรองตามปกติและอ่าน build ของ API ตรงกับรุ่น R5 [สถานะ public](logs/public_r5_health.json) · [บันทึก deploy](logs/deploy_release_r5.log) · [รายการไฟล์รุ่นที่ deploy](logs/release_manifest_r5.json)

## การทดสอบถดถอยและข้อสังเกต

- [ทดสอบซูมและเอฟเฟกต์จากพิกเซล](logs/local_creative_visual_smoke.json) · [ทดสอบโหมดคงเสียงต้นฉบับ](logs/local_original_regression_a2.log)
- [การทดสอบโหมดเดิมรอบแรก](logs/local_original_regression.log) พบตัวทดสอบใช้รูปแบบ payload รุ่นเก่ากับค่าตั้งจังหวะและภาษา รอบสองปรับตัวตรวจให้เทียบค่าที่ UI ส่งจริง
- [เมทริกซ์](test_matrix.json) · [สรุป JSON](summary.json) · [ผลตรวจหลักฐานทุกคู่ซ้ำ](logs/artifact_audit.json)
- AI Full Dev ปิดงานเลข 20408 [หลักฐาน](logs/tracker_closeout.json)

### 20261126_213040

[01_open_page](screenshots/r5_first_VID_20261126_213040__01_open_page.png) · [02_input_ready](screenshots/r5_first_VID_20261126_213040__02_input_ready.png) · [03_click_generate](screenshots/r5_first_VID_20261126_213040__03_click_generate.png) · [04_result_state](screenshots/r5_first_VID_20261126_213040__04_result_state.png) · [05_audio_ready_or_error](screenshots/r5_first_VID_20261126_213040__05_audio_ready_or_error.png)

![เฟรมต้นฉบับเทียบผลลัพธ์ของ r5_first_VID_20261126_213040](screenshots/r5_first_VID_20261126_213040__physical_frames.jpg)

### 20261201_125627

[01_open_page](screenshots/r5_batch_VID_20261201_125627__01_open_page.png) · [02_input_ready](screenshots/r5_batch_VID_20261201_125627__02_input_ready.png) · [03_click_generate](screenshots/r5_batch_VID_20261201_125627__03_click_generate.png) · [04_result_state](screenshots/r5_batch_VID_20261201_125627__04_result_state.png) · [05_audio_ready_or_error](screenshots/r5_batch_VID_20261201_125627__05_audio_ready_or_error.png)

![เฟรมต้นฉบับเทียบผลลัพธ์ของ r5_batch_VID_20261201_125627](screenshots/r5_batch_VID_20261201_125627__physical_frames.jpg)

### 20261201_125847

[01_open_page](screenshots/r5_batch_VID_20261201_125847__01_open_page.png) · [02_input_ready](screenshots/r5_batch_VID_20261201_125847__02_input_ready.png) · [03_click_generate](screenshots/r5_batch_VID_20261201_125847__03_click_generate.png) · [04_result_state](screenshots/r5_batch_VID_20261201_125847__04_result_state.png) · [05_audio_ready_or_error](screenshots/r5_batch_VID_20261201_125847__05_audio_ready_or_error.png)

![เฟรมต้นฉบับเทียบผลลัพธ์ของ r5_batch_VID_20261201_125847](screenshots/r5_batch_VID_20261201_125847__physical_frames.jpg)

### 20261201_130102

[01_open_page](screenshots/r5_batch_VID_20261201_130102__01_open_page.png) · [02_input_ready](screenshots/r5_batch_VID_20261201_130102__02_input_ready.png) · [03_click_generate](screenshots/r5_batch_VID_20261201_130102__03_click_generate.png) · [04_result_state](screenshots/r5_batch_VID_20261201_130102__04_result_state.png) · [05_audio_ready_or_error](screenshots/r5_batch_VID_20261201_130102__05_audio_ready_or_error.png)

![เฟรมต้นฉบับเทียบผลลัพธ์ของ r5_batch_VID_20261201_130102](screenshots/r5_batch_VID_20261201_130102__physical_frames.jpg)

### 20261201_130200

[01_open_page](screenshots/r5_batch_VID_20261201_130200__01_open_page.png) · [02_input_ready](screenshots/r5_batch_VID_20261201_130200__02_input_ready.png) · [03_click_generate](screenshots/r5_batch_VID_20261201_130200__03_click_generate.png) · [04_result_state](screenshots/r5_batch_VID_20261201_130200__04_result_state.png) · [05_audio_ready_or_error](screenshots/r5_batch_VID_20261201_130200__05_audio_ready_or_error.png)

![เฟรมต้นฉบับเทียบผลลัพธ์ของ r5_batch_VID_20261201_130200](screenshots/r5_batch_VID_20261201_130200__physical_frames.jpg)
