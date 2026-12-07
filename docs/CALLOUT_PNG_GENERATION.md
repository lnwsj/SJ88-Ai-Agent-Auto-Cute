# ข้อความ PNG ขนาดใหญ่วางระหว่างวิดีโอ

Project: SJ88-Ai-Agent-Auto-Cute

ข้อความระหว่างคลิปสามารถเจนเป็นภาพตัวหนังสือ PNG โปร่งใสที่ใส่คำไทยลงในภาพตั้งแต่ขั้นสร้าง จัดกราฟิกใหม่ต่อข้อความและต่อ output แล้วตรวจการสะกดจริงก่อนนำไปใช้

## เตรียม prompt

สร้าง JSON ที่ระบุเวลาและข้อความ เช่น:

```json
[
  {"start": 3.15, "end": 6.0, "text": "ไฟหลายสีใกล้ ๆ"},
  {"start": 9.1, "end": 11.75, "text": "ประดับตามกิ่งไม้"}
]
```

จากนั้นสร้าง prompt แยกทุกข้อความสำหรับทุกวิดีโอ:

```powershell
py -3.11 scripts/generate_callout_art_prompts.py --callouts callouts.json --output output_prompts --outputs 6
```

สคริปต์สร้าง `callout_art_prompts.json`, `callout_art_prompts.md` และโฟลเดอร์ `art/` แต่ไม่ได้เรียกโมเดลสร้างภาพ ใช้แต่ละ prompt กับ ChatGPT image_gen ในแชท ตั้ง `transparent_background=true` บันทึก PNG ไปยัง `expected_art_path` และเปิดตรวจตัวอักษรไทย ขอบภาพ ความโปร่งใสและขนาดจริงก่อนใช้ ห้ามใส่สินค้าในกราฟิกเมื่อผู้ใช้ไม่ต้องการ

## นำ PNG ไปวางบนคลิป

ตัวอย่าง arguments ของ MCP `autocute_patch`:

```json
{
  "cache_dir": "C:\\path\\to\\cache",
  "output_dir": "C:\\path\\to\\output",
  "enable_subtitles": false,
  "callouts": [
    {"start": 3.15, "end": 6.0, "text": "ไฟหลายสีใกล้ ๆ", "art_path": "C:\\path\\to\\callout_1.png"},
    {"start": 9.1, "end": 11.75, "text": "ประดับตามกิ่งไม้", "art_path": "C:\\path\\to\\callout_2.png"}
  ]
}
```

สำหรับ MCP `autocute_render` สามารถส่ง `callouts` สำหรับ output เดียว หรือ `callouts_by_output` เป็น array ของ callouts แยกตามลำดับ output จำนวน array ต้องตรงกับจำนวนคลิป เมื่อตั้ง `art_path` ระบบตรวจว่าเป็น PNG มีพื้นโปร่งใสและมีส่วนที่มองเห็น วางตรงกลางด้านบนโดยจำกัดกรอบสูงสุด 90% ของความกว้างและ 15% ของความสูงวิดีโอ

ระบบรายงาน error เมื่อไฟล์หาย ไม่มี alpha เป็นภาพโปร่งใสล้วน ช่วงเวลาใช้ไม่ได้ หรือข้อความซ้อนกัน ช่วงเวลา PNG ต้องอยู่หลังช่วงปกอย่างน้อย 0.15 วินาที ยาวอย่างน้อย 0.85 วินาที และจบก่อนท้ายคลิป 0.25 วินาที การ patch ครั้งต่อไปต้องส่ง `callouts` อีกครั้งหาก cache ต้นทางยังไม่มีรายการนี้

## ตรวจผล

- ตรวจเฟรมจริงระหว่างแต่ละช่วง และก่อน/หลังช่วงนั้นเพื่อยืนยันว่าภาพขึ้นและหายถูกเวลา
- ตรวจ `visual_callouts` ใน response ว่า `mode=png_image_art` และ SHA256 ของ PNG ตรงกับไฟล์ที่ใช้จริง; text hash เป็น hash ของข้อความที่ร้องขอ ไม่ใช่ผล OCR ของภาพ
- ตรวจความถูกต้องของข้อความด้วยการดูภาพ PNG และเฟรมจากวิดีโอจริง โดยเฉพาะข้อความยาวหรือมีวรรณยุกต์
- ตรวจ duration, audio stream, source hash และเก็บ API/UI evidence ตามกติกา task
