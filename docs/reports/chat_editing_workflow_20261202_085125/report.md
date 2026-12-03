# รายงานศึกษา workflow ตัดต่อผ่านแชท

- วันที่: 2 ธันวาคม 2026 (Asia/Bangkok)
- สถานะ: ศึกษาไฟล์และจัดทำคู่มือเสร็จ; รอบนี้ไม่ได้รัน testcase
- โครงการ: SJ88-Ai-Agent-Auto-Cute
- ไฟล์หลักที่ตรวจ: output/batch_20261202_nntv_nga/VID_20261129_142018/VID_20261129_142018_reels.mp4

## สรุปสิ่งที่พบ

ทางเดินที่ตรงกับความต้องการคือผู้ใช้แนบคลิปและสั่งครั้งเดียวให้ทำรีวิวสินค้า เอเจนต์อ่านภาพ/ฉลากเอง เขียนบทให้น่ากิน สร้างเสียง AI ใหม่ ตัดต่อและตรวจผล แล้วตอบกลับด้วย MP4 สำเร็จ ผู้ใช้ไม่ต้องเขียนบทหรืออัดเสียงเอง และไม่ควรเห็นขั้นตอนย่อยเป็นภาระ

ใน repository มี workflow TTS-only ที่กำหนดให้ agent อ่านเฟรมและเขียนบทเอง; Gemini ใช้เฉพาะ TTS ไม่มีการใช้ Gemini Vision/Text ร่างบท คู่มือปฏิบัติอยู่ใน docs/CHAT_WORKFLOW.md และอ้าง docs/WORKFLOW_TTS_ONLY.md

## ระบุไฟล์ล่าสุดจากหลักฐาน

ไฟล์เรนเดอร์ล่าสุดที่พบคือ VID_20261129_142018_reels.mp4 ใน batch วันที่ 2 ธ.ค. เวลาแก้ไข 08:55:21 น. ไฟล์นี้ใหม่กว่าไฟล์ใน output/Real/00052; output/Real/00052/MVI_6928_reels.mp4 เป็นตัวอย่างล่าสุดในคลัง Real ที่พบ แต่ไม่ใช่ render ล่าสุดโดยรวม

- ต้นฉบับ: input/nntv/nga/VID_20261129_142018.mp4
- ต้นฉบับ SHA-256: 979fdebd6c95d56565be6f5ffdbcd3908f94a47d0af16a0c2a729890f71ec9dc
- ต้นฉบับตาม manifest: 17.38 วินาที, 2160×3840, 30 fps, มี audio stream
- ไฟล์ reels SHA-256: 9e0fe384e98c751c941ee85a6b54c34c0697d0cd11d275f80ddd575587a7af
- ไฟล์ edited SHA-256 ตาม manifest: 030f15aa8f29bea60f1599915882c8010189e08faced33f2fb5f7133ae9dcba2
- Manifest ของงาน: output/batch_20261202_nntv_nga/VID_20261129_142018/manifest.json

## ไล่จากต้นฉบับถึงผลลัพธ์

1. input/nntv/nga/VID_20261129_142018.mp4 เป็นคลิปแนวตั้ง 4K ของน้ำจิ้มชาบู/สุกี้รสงาคั่ว Pure Foods เห็นซองสินค้า ถ้วยน้ำจิ้ม และการจุ่มอาหาร
2. output/batch_20261202_nntv_nga/content.json ระบุ batch แบบ TTS-only 5 คลิป, 5 เสียงผู้หญิง และ gemini_text_attempts: 0; สถิติ batch ระบุ tts_calls: 5 และ tts_reused: 0
3. บทจริงอยู่ใน VID_20261129_142018_script.txt: “จุ่มฉ่ำๆ เลยค่ะ! หอมงาคั่วมาก! น้ำจิ้มชาบูค่ะ รสงาคั่วญี่ปุ่น ตราเพียวฟู้ดส์ เนื้อข้นหอมนัว กลมกล่อมลงตัว จิ้มชาบูสุกี้ จิ้มปิ้งย่างดี ราดผักสลัดฟิน ฝาเกลียวใช้ง่าย คุ้มค่าหลายมื้อ ต้องมีติดครัว กดตะกร้าเหลืองเลย!”
4. Usage log ระบุ cmd=render, voice=Aoede, target_lang=th, ใช้ TTS 1 ครั้งกับคลิปนี้; ไม่มีการพิมพ์ค่า key ออกมา
5. SRT/ASS มี 14 cue ไทยพร้อมอังกฤษ จัดเวลาในช่วง 0–16.37 วินาที วิดีโอ track มี 6 ช่วง beat-synced; timeline ระบุเสียง voice Aoede, master tiktok_punch, BGM mood cooking และ SFX
6. ผลเป็นแนวตั้ง 9:16; manifest ของ edited ระบุ 1080×1920, H.264/AAC, 30 fps, 19.3 วินาที มี cover 3 วินาที, end card 2.2 วินาที, CTA ตะกร้าเหลือง, teal-orange look, Ken Burns, zoom สูงสุดที่อนุญาต 1.9, exposure auto และ QR censor
7. โฟลเดอร์ผลมี manifest.json, report.html, QA sheets, SRT/ASS, timeline, voice WAV, social files และ ZIP deliverables ภาพตรวจ moments, subtitle sync, censor และ FX ของ stem นี้อยู่ใน output/_frames/verify/

## QA ที่มีอยู่และข้อจำกัด

ผล QA ที่สร้างไว้เดิมใน manifest ระบุ passed=true, errors/warnings ว่าง, 14 cue, pronunciation similarity 0.915, integrated loudness −14.6 LUFS, true peak −3.8 dBFS และตรวจว่า cover แสดงช่วงต้น/หายหลัง intro แล้ว report.html ระบุ QA Passed 3/3 variants นี่คือสถานะจากไฟล์รายงานที่มีอยู่ ไม่ใช่การทดสอบซ้ำในรอบเอกสารนี้

มีภาพ QR audit และภาพ censor อยู่ แต่ไม่พบ saved console log ที่ผูกกับคำสั่ง tts_only_verify.py และบรรทัด RESULT: PASS ในหลักฐานที่ตรวจรอบนี้ จึงไม่อ้างว่าได้ rerun verifier หรือได้ PASS ใหม่

จากการเปิด contact sheet ของ reels/moments/FX พบ reaction sticker หน้ายิ้มบังถ้วยน้ำจิ้มในช่วงเปิดและหลายช่วงกลางคลิป ส่วนเอฟเฟกต์ไฟก็ทับพื้นที่อาหารบางเฟรม จุดนี้ควรแก้ตำแหน่งหรือปิด reaction icon ก่อนส่งหากต้องการโชว์เนื้ออาหาร/ซอสชัด ๆ

บทเป็นรีวิวอาหาร ไม่ใช่การอ่านภาพ แต่คำเกี่ยวกับกลิ่น/รสเป็นถ้อยคำรีวิว และ “คุ้มค่าหลายมื้อ” เป็นคำแนะนำเชิงปริมาณที่ควรยืนยันกับผู้ใช้หรือข้อมูลสินค้าก่อนใช้ในงานที่ต้องการหลักฐานแน่น บทในงานใหม่ควรแยกข้อเท็จจริงบนฉลากออกจากคำเชิญชวน และไม่แต่งราคา/สรรพคุณ

## แนวทางใช้งานผ่านแชท

ดูขั้นตอนและ prompt ตัวอย่างที่ docs/CHAT_WORKFLOW.md ผู้ใช้แนบคลิปและสั่งครั้งเดียว ระบบทำงานเบื้องหลังตาม workflow TTS-only และส่ง MP4 กลับ แชทต้องเห็นไฟล์หรือทำงานใน workspace นี้; การพิมพ์พาธไฟล์ในแชทปกติอย่างเดียวไม่ทำให้เอเจนต์อ่านไฟล์ในเครื่องได้

## การทดสอบของรายงานนี้

รอบนี้เป็นการตรวจ artifact และอ่านเอกสาร ไม่มี testcase ของหน้าเว็บ/API จึงไม่มี browser screenshot, API request/response pair หรือ pair_id ใหม่ ภาพใน screenshots/ เป็น contact sheet จากวิดีโอ ไม่ใช่ภาพ browser UI และไม่ถูกนับเป็น UI test

## RCA / แผนแก้

- ประเด็นตรวจพบจาก output: reaction sticker/เอฟเฟกต์บังอาหารและซับบางเฟรม
- สาเหตุที่เห็นจาก artifact: content กำหนด --reaction-icons และ FX ในพื้นที่กว้างของภาพ
- แนวทาง: ย้าย/ลด reaction sticker ให้อยู่นอกถ้วยและซับ; ตรวจ moments และ FX sheet อีกครั้ง; รัน workflow verifier และบันทึกผลจริงก่อนกล่าวว่า PASS
- งานรอบนี้ไม่ได้แก้หรือ rerender วิดีโอ เพราะคำขอคือศึกษา workflow และอธิบายวิธีทำผ่านแชท
