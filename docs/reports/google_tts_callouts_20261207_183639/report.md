# รายงาน: เสียงพากย์ Google TTS 3.8 ทั้ง 6 คลิป

**สถานะการยอมรับตามกติกา UI+API: BLOCKED** — ไม่มีภาพ Browser UI 5 ขั้นต่อกรณี จึงผูก UI กับ API ไม่ได้และทั้ง 6 pair เป็น FAIL ห้ามนับภาพเฟรมวิดีโอเป็น screenshot ของ UI

สร้างเสียงจริงผ่าน Google Gemini Interactions `gemini-3.8-flash-tts` เสียง Kore สำเร็จ 6/6; มีบทพากย์และ WAV แยกกันทุกคลิป ภาพเดิมทั้งสตรีมยังตรง byte hash หลังใส่เสียง จึงรักษาช็อต ปก และ PNG ที่ตรวจไว้เดิม เสียงต้นฉบับถูกผสมเบาลงเหลือ 25% เสียงพากย์เริ่มราว 0.25 วินาที

ตรวจไฟล์สื่อ 78/78 รายการ; pytest 56 ผ่าน; ตรวจ ZIP ทั้ง 24 ไฟล์ด้วย SHA-256 และ CRC แต่ยัง **ไม่ได้ฟังโดยมนุษย์**. ค่า ASR ใช้โมเดล Whisper large-v3-turbo ประเมินคร่าว ๆ ไม่ใช่การยืนยันการออกเสียงจากผู้ฟัง.

| คลิป | เสียง TTS (วินาที) | LUFS | True peak dB | สหสัมพันธ์เสียง | ASR similarity |
|---|---:|---:|---:|---:|---:|
| clip_01 | 8.20 | -15.65 | -2.87 | 0.9955 | 0.970 |
| clip_02 | 7.88 | -15.27 | -2.92 | 0.9981 | 0.978 |
| clip_03 | 7.62 | -15.83 | -2.13 | 0.9976 | 0.920 |
| clip_04 | 7.37 | -15.29 | -2.99 | 0.9968 | 0.929 |
| clip_05 | 8.16 | -15.62 | -3.01 | 0.9989 | 0.916 |
| clip_06 | 8.27 | -15.51 | -2.94 | 0.9971 | 0.922 |

## หลักฐาน

- [ภาพจากเฟรมวิดีโอจริง](frames/final_callouts_contact.jpg) (ไม่ใช่ UI screenshot)
- [ผลตรวจสื่อ](media_validation.json), [ผลตรวจ Google](provider_validation.json), [บทที่ ASR ถอด](transcripts_turbo.json), [manifest ZIP](delivery_manifest.json)
- [ผลตรวจ pair/UI+API](logs/evidence_validator.json), [test matrix](test_matrix.json), [ประวัติแก้ไขและ RCA](logs/attempt_history.log)
- [ไฟล์วิดีโอและเสียงรวม ZIP](../../../output/SJ88_6clips_GoogleTTS38_PNG_20261207_183639.zip)

Google ไม่ได้ส่ง request ID ใน response เหล่านี้: รหัสในหลักฐานเป็น correlation ID ที่สร้างในเครื่องเพื่อผูก request กับ response เท่านั้น ไม่ใช่รหัสจากผู้ให้บริการ

ผล validator: 45/93 checks, 48 critical errors, completeness 0.0%, consistency 0.0%. ต้องมี Browser UI ที่ใช้งานได้และภาพจริงทั้งห้าขั้นต่อคลิปพร้อมค่าผูก request/mode/text เพื่อทดสอบใหม่.
