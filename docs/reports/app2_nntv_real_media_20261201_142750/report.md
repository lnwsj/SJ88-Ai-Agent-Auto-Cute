# ทดสอบ AutoCute Studio ด้วยไฟล์จริง nntv

**PASS_TECHNICAL สำหรับ HTTPS, งาน UI+API และไฟล์ที่ตรวจด้วยเครื่องมือ** · รุ่น `app2-20261201_142750-r4`

## HTTPS

[app2.cutdee.com](https://app2.cutdee.com/) เปิดด้วยใบรับรอง Let’s Encrypt YE2 หมดอายุ 1 มีนาคม 2027 เวลา 13:31 น. ICT HTTP เปลี่ยนไป HTTPS ด้วย 308, API ตอบ 200 และ Certbot renewal dry-run ผ่าน [DNS](logs/dns_ssl_before.log) · [รายงานออกใบรับรอง](logs/ssl_activate_attempt1.log) · [Readback Nginx](logs/ssl_origin_readback.log) · [ทดสอบต่ออายุ](logs/ssl_renewal_dry_run.log) · [ตรวจ public r4](logs/ssl_release_r4_readback.log) · [ตรวจ chain และ fingerprint ของใบรับรองจริง](logs/ssl_certificate_live_chain.log)

รอบแรกอ่าน HTTPS ทันทีหลัง reload ได้ `unrecognized name` รอบตรวจซ้ำได้ 200 ด้วย config และใบรับรองชุดเดิม PID หลักของ Nginx คงที่ `1864` เส้นทางที่สุ่มตรวจทั้งก่อนและหลังได้ `voice5` HTTP 302 และ `vdotool` HTTP 502 เหมือนเดิม [หลักฐานก่อนและหลัง](logs/ssl_origin_readback.log)

## ปรับจากปัญหาที่พบในคลิปจริง

- **ขนาดคลิปมือถือ** · FFprobe อ่านโครงสร้างสตรีมเป็น 3840×2160 กับ rotation −90° ส่วน Chrome เปิดคลิปเป็น 2160×3840 รุ่นนี้ส่งขนาดแสดงผลตาม rotation ขณะที่เก็บขนาด encoded แยก และใช้ภาพต้นฉบับเป็น poster ก่อนกดเล่น [API ก่อนแก้](api/base_a1_VID_20261201_125627/upload_response.json) · [API หลังแก้](api/r4_a1_VID_20261201_125627/upload_response.json)
- **ปกบนฉลาก** · ลดสเกลปกช่วงเปิดเหลือ 0.74 ใช้ตำแหน่งล่างและค่าเดียวกันในตัวอย่างกับไฟล์ตัดต่อ [ปกก่อนแก้](screenshots/baseline_origin_cover-aabe40523db22a86.jpg) · [ปกหลังแก้](screenshots/r4_a1_VID_20261201_125627__preview_cover.png)
- **ช่วงภาพทำอาหาร** · โหมดอัตโนมัติรักษาลำดับภาพเต็มเมื่อการตัดช่วงเงียบจะเหลือภาพต่ำกว่า 60% ผู้ใช้ยังเลือกคงทุกช่วงภาพหรือตัดตามช่วงพูดได้ จากไฟล์ `VID_20261126_213040` เดิมออก 5.385 วินาที โหมดอัตโนมัติหลังแก้ออก 19.667 วินาที และเมื่อเลือกตัดช่วงเงียบเองได้ 5.385 วินาที [เก่า](logs/base_a2_VID_20261126_213040_media.json) · [อัตโนมัติ](logs/r4_a1_VID_20261126_213040_media.json) · [เลือกตัดช่วงเงียบ](logs/r4_trim_VID_20261126_213040_media.json)
- **ซับที่ตรวจทานได้** · เพิ่มตัวเลือกภาษาไทย ใช้ตัวจัดคำไทยและเวลาพูดของ engine เดิม และเปิดดาวน์โหลด SRT จากงานเดียวกับ MP4 หลัง Verify [SRT response](api/r4_a1_VID_20261126_213040/captions_response.json) · [Release readback](logs/deploy_release_r4.log)

- **เก็บอักขระท้ายคำ** · รุ่น r3 ตัดส่วนที่ Whisper ให้เวลาเริ่มและจบเท่ากัน ทำให้ `ก้องไม่เห็น` เหลือ `ก้องไม่เห` รุ่น r4 เก็บอักขระเหล่านี้ จัดเวลาแสดงซับให้อ่านได้ และแจ้งให้ตรวจคำก่อนเผยแพร่ ทดสอบซ้ำกับ anchors จากคลิปจริงสองไฟล์โดยเก็บข้อความจากโมเดลครบ [RCA จาก Whisper](logs/r3_raw_thai_asr_rca.jsonl) · [ผลทดสอบแก้คำขาด](logs/caption_regression_r4.json) · [หลักฐาน UI](screenshots/r4_a1_VID_20261126_213040__05_audio_ready_or_error.png)

## ผลไฟล์จริงผ่าน HTTPS

ใช้ต้นฉบับใน `input/nntv` ทั้ง 5 ไฟล์ เป็น HEVC แนวตั้งผ่าน rotation metadata สี่ไฟล์ 4K และหนึ่งไฟล์ FHD เปรียบ SHA-256 ของต้นฉบับก่อนและหลังกับ upload receipt ทุกไฟล์ ผลหลังแก้ในโหมดอัตโนมัติผ่าน 5/5 คู่ UI+API รวม 145/145 checks และทดสอบเดสก์ท็อปกับ viewport มือถือ 390×844 [ต้นฉบับ](logs/source_inventory.json) · [เมทริกซ์และ request IDs](test_matrix.json)

Chrome รอบส่งไฟล์หลังแก้กำหนด IP ตาม A record ที่ยืนยันแล้วเพื่อข้าม cache ลบที่เครื่องทดสอบพบระหว่างรอ DNS กระจาย ทุกคำขอใช้ URL HTTPS จริงและเปิดการตรวจใบรับรอง Chrome บนเครื่องนี้เห็นใบรับรองจาก Bitdefender ที่สแกน HTTPS จึงตรวจ Let's Encrypt chain ของ origin แยกด้วย OpenSSL การทดสอบ baseline รอบสองเข้าผ่าน DNS ของระบบโดยตรง [การเชื่อมต่อรุ่นแก้](logs/r4_a1_connection.json) · [การเชื่อมต่อ baseline](logs/base_a2_connection.json)

| คลิป | วินาทีต้นฉบับ → ผล | จังหวะ | ซับ | ผลตรวจและไฟล์ |
|---|---:|---|---:|---|
| VID_20261201_125627 | 17.736 → 17.706 | คงภาพ | 2 | [MP4](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_125627/VID_20261201_125627_reels.mp4) · [SRT](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_125627/VID_20261201_125627_reels.srt) · [UI+API](pairs/r4_a1_VID_20261201_125627__binding.json) · [ภาพเฟรม](screenshots/r4_a1_VID_20261201_125627_moments.jpg) |
| VID_20261201_125847 | 20.733 → 14.471 | ตัดช่วงเงียบ | 11 | [MP4](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_125847/VID_20261201_125847_reels.mp4) · [SRT](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_125847/VID_20261201_125847_reels.srt) · [UI+API](pairs/r4_a1_VID_20261201_125847__binding.json) · [ภาพเฟรม](screenshots/r4_a1_VID_20261201_125847_moments.jpg) |
| VID_20261201_130102 | 17.891 → 17.867 | คงภาพ | 3 | [MP4](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_130102/VID_20261201_130102_reels.mp4) · [SRT](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_130102/VID_20261201_130102_reels.srt) · [UI+API](pairs/r4_a1_VID_20261201_130102__binding.json) · [ภาพเฟรม](screenshots/r4_a1_VID_20261201_130102_moments.jpg) |
| VID_20261201_130200 | 24.359 → 16.504 | ตัดช่วงเงียบ | 12 | [MP4](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_130200/VID_20261201_130200_reels.mp4) · [SRT](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261201_130200/VID_20261201_130200_reels.srt) · [UI+API](pairs/r4_a1_VID_20261201_130200__binding.json) · [ภาพเฟรม](screenshots/r4_a1_VID_20261201_130200_moments.jpg) |
| VID_20261126_213040 | 19.674 → 19.667 | คงภาพ | 2 | [MP4](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261126_213040/VID_20261126_213040_reels.mp4) · [SRT](../../../output/app2_nntv_real_media_20261201_142750/r4_a1/VID_20261126_213040/VID_20261126_213040_reels.srt) · [UI+API](pairs/r4_a1_VID_20261126_213040__binding.json) · [ภาพเฟรม](screenshots/r4_a1_VID_20261126_213040_moments.jpg) |


## ตรวจ MP4 และซับหลังดาวน์โหลด

อ่านวิดีโอที่ Chrome บันทึกจริงทุกไฟล์และเทียบ SHA-256 กับ API ดาวน์โหลดและใบตรวจของ worker ตรวจขนาดและ codec ด้วย ffprobe เทียบเฟรมกับต้นฉบับตามช่วงที่ใช้ และวัดเวลาคลาดของเสียงจาก waveform หน้า App แสดงซับที่ถูกฝังและให้ไฟล์ SRT ที่ผูกกับ job เดียวกัน

| คลิป | LUFS ก่อน → หลัง | True peak หลัง | หน่วงเสียงสูงสุด | Noise floor ก่อน → หลัง | ซับสั้นสุด | ซับเทียบการถอดซ้ำ |
|---|---:|---:|---:|---:|---:|---:|
| VID_20261201_125627 | -29.20 → -26.08 | -8.99 dBTP | 0.0 ms | -50.9 → -91.1 dBFS | 1.090 วิ | 32.0% [ตรวจคำ](logs/r4_a1_VID_20261201_125627_speech_asr_review.json) |
| VID_20261201_125847 | -17.20 → -17.33 | -0.73 dBTP | 13.6 ms | -50.9 → -93.2 dBFS | 0.500 วิ | 59.5% [ตรวจคำ](logs/r4_a1_VID_20261201_125847_speech_asr_review.json) |
| VID_20261201_130102 | -33.77 → -35.58 | -19.38 dBTP | 0.0 ms | -47.9 → -89.8 dBFS | 1.020 วิ | 13.3% [ตรวจคำ](logs/r4_a1_VID_20261201_130102_speech_asr_review.json) |
| VID_20261201_130200 | -31.77 → -31.81 | -11.37 dBTP | 22.7 ms | -48.2 → -101.2 dBFS | 0.500 วิ | 24.8% [ตรวจคำ](logs/r4_a1_VID_20261201_130200_speech_asr_review.json) |
| VID_20261126_213040 | -28.20 → -25.38 | -11.28 dBTP | 583.0 ms | -59.9 → -120.0 dBFS | 0.570 วิ | 95.7% [ตรวจคำ](logs/r4_a1_VID_20261126_213040_speech_asr_review.json) |

ใช้เสียงต้นฉบับผ่าน DeepFilterNet3 โดยเรียก TTS 0 ครั้ง ตัวเลขช่องท้ายเป็นความตรงของข้อความ SRT กับโมเดล local GPU ที่ถอดซ้ำเฉพาะช่วงพูดจาก MP4 ใช้ชี้คำที่ควรฟังทวนก่อนเผยแพร่ ผลเทียบชื่อและคำพูดโดยผู้ฟังยังอยู่ระหว่างรอตรวจ

การเทียบเฟรมรอบ r3 พบคะแนนต่ำที่จุดตัดของ 130200 เพราะตัวตรวจเลือกเฟรมฝั่งก่อนตัดและเวลาของเฟรมต้นฉบับคลาดหนึ่งเฟรม ตรวจซ้ำด้วยขอบช่วงตัดแบบจำนวนเต็มและเวลาข้างเคียงหนึ่งเฟรมโดยใช้เกณฑ์ภาพเดิม [ก่อนแก้ตัวตรวจ](logs/r3_a1_VID_20261201_130200_frame_audit_first.json) · [RCA เวลาเฟรม](logs/r3_a1_VID_20261201_130200_frame_rca.json)

จากการวัดระดับเสียง คลิป 130102 และ 130200 มีระดับพูดเบากว่าคลิปอื่นในชุด ใช้ผลแยกต่อไฟล์ในตาราง ส่วนคำไทยที่ถอดต่างกัน เช่น ก้องไม่เห็น กับ กล้องไม่เห็น ต้องอาศัยผู้ฟังในการยืนยันว่าออกเสียงว่าอะไร

### ภาพผลลัพธ์จากไฟล์จริง

- **VID_20261201_125627** · [เฟรมต้นฉบับ](screenshots/source_VID_20261201_125627.jpg) · [เฟรมตัดต่อ](screenshots/r4_a1_VID_20261201_125627_moments.jpg) · [ภาพช่วงซับ](screenshots/r4_a1_VID_20261201_125627_sub_sync.jpg) · [ตัวเลขสื่อ](logs/r4_a1_VID_20261201_125627_inspection.json)
- **VID_20261201_125847** · [เฟรมต้นฉบับ](screenshots/source_VID_20261201_125847.jpg) · [เฟรมตัดต่อ](screenshots/r4_a1_VID_20261201_125847_moments.jpg) · [ภาพช่วงซับ](screenshots/r4_a1_VID_20261201_125847_sub_sync.jpg) · [ตัวเลขสื่อ](logs/r4_a1_VID_20261201_125847_inspection.json)
- **VID_20261201_130102** · [เฟรมต้นฉบับ](screenshots/source_VID_20261201_130102.jpg) · [เฟรมตัดต่อ](screenshots/r4_a1_VID_20261201_130102_moments.jpg) · [ภาพช่วงซับ](screenshots/r4_a1_VID_20261201_130102_sub_sync.jpg) · [ตัวเลขสื่อ](logs/r4_a1_VID_20261201_130102_inspection.json)
- **VID_20261201_130200** · [เฟรมต้นฉบับ](screenshots/source_VID_20261201_130200.jpg) · [เฟรมตัดต่อ](screenshots/r4_a1_VID_20261201_130200_moments.jpg) · [ภาพช่วงซับ](screenshots/r4_a1_VID_20261201_130200_sub_sync.jpg) · [ตัวเลขสื่อ](logs/r4_a1_VID_20261201_130200_inspection.json)
- **VID_20261126_213040** · [เฟรมต้นฉบับ](screenshots/source_VID_20261126_213040.jpg) · [เฟรมตัดต่อ](screenshots/r4_a1_VID_20261126_213040_moments.jpg) · [ภาพช่วงซับ](screenshots/r4_a1_VID_20261126_213040_sub_sync.jpg) · [ตัวเลขสื่อ](logs/r4_a1_VID_20261126_213040_inspection.json)

![หน้าตั้งค่ามือถือจากคลิป 130200](screenshots/r4_a1_VID_20261201_130200__02_input_ready.png)

![เฟรมคลิป 213040 ตามเวลาผลลัพธ์และต้นฉบับ](screenshots/r4_a1_VID_20261126_213040_moments.jpg)

## รอบแก้ไขและทดสอบซ้ำ

| รอบ | สาเหตุหรือสิ่งที่ตรวจ | ผลและหลักฐาน |
|---|---|---|
| base_a1 | ตัวทดสอบใช้สตริง eval ขัด CSP สามเคส และ DNS cache ของเครื่องทำให้เปิดไม่ได้อีกสองเคส | [213040](pairs/base_a1_VID_20261126_213040__binding.json) · [125627](pairs/base_a1_VID_20261201_125627__binding.json) · [125847](pairs/base_a1_VID_20261201_125847__binding.json) · [130102](pairs/base_a1_VID_20261201_130102__binding.json) · [130200](pairs/base_a1_VID_20261201_130200__binding.json) |
| base_a2 | แก้ตัวจับภาพให้ตรวจการ decode ของ JPEG โดยตรง และยืนยันว่าไฟล์จริงออกได้บน r2 แต่ API ยังรายงานขนาดสลับ | [213040](pairs/base_a2_VID_20261126_213040__binding.json) |
| local_r4 | ทดสอบ Reels ทั่วไป ไฟล์ผิดชนิด และคลิปดำ | 3/3 [คู่ทดสอบ](test_matrix.json) |
| r3_a1 | งานผ่าน UI+API ห้าคลิป พบคำซับขาดตอนตรวจ SRT จึงแก้และรัน r4 | [หลักฐาน r3 ตัวอย่าง 213040](pairs/r3_a1_VID_20261126_213040__binding.json) · [ตัวอย่างคำขาด](logs/r3_raw_thai_asr_rca.jsonl) |
| r4_a1 | รันต้นฉบับ nntv ครบหลัง deploy และตรวจไฟล์ดาวน์โหลด | 5/5 [ผลแต่ละคลิป](summary.json) |
| r4_trim | เลือกตัดช่วงเงียบด้วย UI เพื่อทดสอบ override | 1/1 [คู่ทดสอบ](pairs/r4_trim_VID_20261126_213040__binding.json) |

AI Full Dev บันทึกเริ่มงาน `20402` ระหว่างงาน `20403` และรอบแก้ซับ `20404` และปิดงาน `20405` [หลักฐานจากระบบติดตาม](logs/tracker_closeout.json)

[ผลสรุป JSON](summary.json) · [เมทริกซ์ทดสอบ](test_matrix.json) · [รายงาน Markdown](report.md) · [ตรวจความครบของหลักฐาน](logs/artifact_audit.json)
