# เจนป้ายข้อความไทยสำหรับวางด้านบนวิดีโอ

Project ID: `SJ88-Ai-Agent-Auto-Cute` (อ้างอิงจาก repo ที่กำลังทำงาน)
Project Name: `SJ88-Ai-Agent-Auto-Cute`
Repo Root: `D:\codex\SJ88-Ai-Agent-Auto-Cute`
Environment: `local`
Current Version: `5.0.0` (MCP server)
Notion Hub: `ยังหา hub เฉพาะ repo นี้ไม่พบ; หน้า App Pro ที่ค้นพบชี้ไปคนละ checkout`
Project Rules: [Second Brain Operating Rules](https://www.notion.so/3435a17a475f818bae05c4dca1bb6aba)
API Base URL: `MCP JSON-RPC over stdio: scripts/mcp_server.py`
Last Updated: `2026-12-07`

## เป้าหมาย

สร้างกราฟิกข้อความใหม่ทุกคลิปเป็น PNG โปร่งใส ใช้เป็นป้ายเล็กวางด้านบนของวิดีโอ โดยเว้นให้เห็นภาพวิดีโอจริงด้านล่าง และไม่ใส่รูปสินค้าลงในกราฟิก ข้อความเริ่มต้นตามตัวอย่าง:

- `ไฟประดับ`
- `ตกแต่ง`
- `คริสต์มาสปีใหม่`

รูปตัวอย่างใช้เป็นแนวทางด้านสี การจัดวาง และลักษณะตัวอักษรเท่านั้น ไม่ต้องแนบภาพสินค้าหรือ still จากวิดีโอไปกับ image_gen และห้ามเพิ่มข้อความอื่นที่ไม่ได้ระบุ

## สร้าง prompt แยกตามคลิป

```powershell
py -3.11 scripts/generate_cover_art_prompts.py `
  --input "C:\Users\sj88888888\Videos\000000" `
  --output "docs\reports\cover_art_refresh_<timestamp>" `
  --ffprobe "C:\Users\sj88888888\AppData\Local\AutoPicToVDO\ffmpeg\9.0.1\bin\ffprobe.exe"
```

สคริปต์จะสร้าง `covers/`, `cover_art_prompts.json` และ `cover_art_prompts.md` บันทึก SHA256/ขนาดภาพที่แสดงจริงของต้นฉบับ และสร้าง prompt เฉพาะคลิปเพื่อให้กราฟิกไม่ซ้ำกัน

## สร้างภาพผ่านแชท

1. เปิด `cover_art_prompts.md` แล้วเลือก prompt ของคลิปนั้น
2. เรียก ChatGPT `image_gen` โดยแนบเฉพาะ `style_reference_path` เป็นภาพอ้างอิงสไตล์ และตั้ง `transparent_background=true`
3. Prompt ระบุข้อความไทยแบบ verbatim ให้แสดงบนป้ายแนวนอนโปร่งใส ตรวจคำทั้งสามบรรทัดก่อนใช้งาน และบันทึกภาพที่สร้างเป็น `expected_cover_path`
4. ทำซ้ำสำหรับทุกคลิป โดยใช้ prompt และภาพอ้างอิงของคลิปนั้นเอง ห้ามนำภาพปกเดิมมาใช้ซ้ำ
5. เปิดภาพผลลัพธ์เพื่อตรวจข้อความไทย ความอ่านง่าย ขอบโปร่งใส และดูว่าไม่มีสินค้า/ฉากเต็มเฟรม

`generate_cover_art_prompts.py` เตรียม prompt และ manifest เท่านั้น ไม่เรียก image-generation API เอง การสร้างภาพทำผ่านแชทตามขั้นตอนข้างบน

## ใส่ภาพเข้า AutoCute

`cover_art_path` ใน MCP ทั้ง `autocute_render` และ `autocute_patch` จะแสดงภาพโปร่งใสเป็นป้ายตรงกึ่งกลางด้านบนของวิดีโอ:

```json
{
  "input_path": "C:\\path\\to\\one-video.mp4",
  "output_dir": "C:\\path\\to\\output",
  "cover_art_path": "C:\\path\\to\\one-video_cover.png"
}
```

สำหรับ `autocute_render` ที่สร้างหลาย output ให้ส่ง `cover_art_paths` เป็นรายการภาพปกแยกตามลำดับ output จำนวนภาพต้องตรงกับจำนวนคลิป ดูตัวอย่างรวมหลายช็อตใน [VARIED_MONTAGE.md](VARIED_MONTAGE.md)

AutoCute ตัดขอบโปร่งใสรอบภาพออกก่อนวาง แล้วจำกัดกราฟิกไม่เกิน 82% ของความกว้างและ 22% ของความสูง เว้นขอบบน 3.5% แสดง 3 วินาทีแรก และคงพื้นหลังโปร่งใสเพื่อให้วิดีโอจริงยังมองเห็น สร้าง thumbnail จากเฟรมจริงพร้อมป้ายเดียวกัน บันทึก SHA256 ของไฟล์ต้นฉบับไว้ใน cover receipt และส่ง `cover_text_hash` จาก prompt manifest เพื่อผูกข้อความที่ขอกับ MCP response หาก patch จาก cache ภาพและ text hash ที่เลือกจะถูกเก็บใน `state.json` เพื่อให้ patch รอบถัดไปคงป้ายเดิม เว้นแต่ส่งค่าใหม่

## หลักฐานที่ต้องเก็บ

- SHA256 ของวิดีโอต้นฉบับก่อนและหลังงาน
- prompt manifest และ SHA256 ของภาพปกแต่ละใบ
- MCP JSON-RPC request/response และเวลาเริ่ม/จบ
- PNG ป้ายโปร่งใสที่ใช้จริง, thumbnail และเฟรมเปิดคลิปที่เรนเดอร์แล้ว
- UI screenshot และ API response ที่ผูกด้วย `pair_id` ตาม test matrix

อย่าบันทึก API keys หรือ raw secrets ลง prompt, report, repository หรือภาพหน้าจอ
