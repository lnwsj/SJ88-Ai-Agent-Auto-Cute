# ตรวจคีย์เสียงพากย์

ตรวจพบคีย์ที่ส่งมาครบ 13 จาก 13 คีย์ มีอยู่ก่อนแล้ว 13 คีย์ เพิ่ม 0 คีย์ ตัวโหลดของโปรเจกต์อ่านได้ 17 คีย์ ใช้โควตาเสียง Google 0 ครั้ง

ทดสอบการตั้งค่าในเครื่องผ่านจุดบริการ GET /api/keys และ tts_only_keys.py สถานะสิทธิ์และโควตารายคีย์ที่ Google ยังไม่ได้ทดสอบ

PASS · 10/10 ข้อ

- [คำขอของเบราว์เซอร์](api/request.json)
- [ผลตอบจาก Studio](api/response.json)
- [ผลที่อ่านจากตัวพากย์](api/cli.json)
- [เวลา](api/timing.json)
- [คู่หลักฐาน](pairs/tts_keyring_3ab3cdbe84dd__binding.json)
- [ผลตรวจ](summary.json)

- [เปิดหน้าตรวจ](screenshots/01_open_page.png)
- [เลือกแหล่งตรวจ](screenshots/02_input_ready.png)
- [เรียกอ่านจำนวนคีย์](screenshots/03_click_generate.png)
- [ผลจาก Studio](screenshots/04_result_state.png)
- [เทียบผลกับตัวพากย์](screenshots/05_audio_ready_or_error.png)
