# ตัดหลายช็อตจากหลายวิดีโอต่อหนึ่ง output

Project ID: SJ88-Ai-Agent-Auto-Cute

Repo: D:\codex\SJ88-Ai-Agent-Auto-Cute

Environment: local; MCP JSON-RPC ผ่าน `scripts/mcp_server.py`

## พฤติกรรม

หากงานกำหนดให้ชิ้นส่วนใช้ได้ครั้งเดียวและช่วงจากต้นฉบับไม่ทับกันข้ามคลิป ให้ใช้ workflow โฟลเดอร์ที่จองช่วงทั้งชุด ตัดภาพให้เสร็จก่อนวางเสียง แล้วตรวจแผนกับทะเบียนก่อน `export` พร้อมรายงานช็อตทุกครั้ง [คู่มือ AutoCute ตัดภาพก่อนและใช้ชิ้นครั้งเดียว](NONREPEAT_WORKFLOW.md)

`autocute_render` ใช้ `cut_mode=autocute` เพื่อสร้าง output ที่สลับช็อตสั้นจากวิดีโอในโฟลเดอร์ input โดยพยายามใช้แหล่งภาพต่างกันก่อนวนรอบถัดไป ค่าเริ่มต้น `seg_min=1.2`, `seg_max=1.8` วินาที และปรับ `target_sec` ได้ตามเนื้อหา

แต่ละ output เลือกช่วงภาพที่ไม่ทับกันภายในคลิปเดียวกัน ข้าม output สามารถใช้ฟุตเทจซ้ำได้เพื่อสร้างหลายเวอร์ชัน ลำดับและช่วงที่เลือกกำหนดซ้ำได้ด้วย `seed` หากฟุตเทจไม่พอตามความยาวโดยไม่ซ้ำภายใน output ระบบแจ้งข้อผิดพลาดแทนส่งคลิปสั้นโดยไม่แจ้ง

`--outputs max` เป็นอีกนโยบายหนึ่งที่พยายามใช้ฟุตเทจไม่ซ้ำข้ามทั้ง batch และอาจได้จำนวน output น้อยกว่า

เมื่อ `audio_mode=original` เสียงของแต่ละช็อตถูกตัดมาจากไฟล์ต้นทางเดียวกับภาพ โดยใส่ fade สั้นที่รอยต่อ เสียงอาจเปลี่ยนตามสถานที่/กล้อง หากต้นทางของช็อตไม่มีเสียงจะใช้ความเงียบในช็อตนั้น และหากทุกต้นทางไม่มีเสียงจะรายงานข้อผิดพลาด การตัดช่วงเงียบหลังประกอบจะถูกข้ามเพื่อไม่ให้ลบช็อตที่วางแผนไว้ โดยบันทึกเหตุผลใน audio receipt

## เรียกผ่านแชทด้วย MCP

ก่อน render ให้เจน PNG โปร่งใสพร้อมข้อความใหม่หนึ่งภาพต่อ output ตาม [คู่มือปก](COVER_ART_GENERATION.md) จากนั้นส่งตัวอย่าง request นี้ผ่าน MCP โดยแทนที่ path ด้วยไฟล์จริง:

```json
{
  "jsonrpc": "2.0",
  "id": 302,
  "method": "tools/call",
  "params": {
    "name": "autocute_render",
    "arguments": {
      "input_path": "C:\\path\\to\\source_videos",
      "output_dir": "C:\\path\\to\\output",
      "outputs": 2,
      "cut_mode": "autocute",
      "target_sec": 12.0,
      "seg_min": 1.2,
      "seg_max": 1.8,
      "seed": 42,
      "audio_mode": "original",
      "trim_silence": false,
      "reduce_noise": false,
      "enable_subtitles": false,
      "cover_art_paths": ["C:\\path\\to\\badge_01.png", "C:\\path\\to\\badge_02.png"]
    }
  }
}
```

ลำดับ `cover_art_paths` ตรงกับลำดับ outputs จำนวนภาพต้องตรงกับจำนวน output และต้องเป็นคนละไฟล์ รายการ `outputs[].cut_segments` กับ `inputs[]` ใน response/manifest ระบุแหล่งและช่วงเวลาของแต่ละช็อต ใช้ตรวจเฟรมจาก MP4 จริงประกอบ ไม่ถือว่าแผนหรือ receipt อย่างเดียวพิสูจน์ภาพที่ render แล้ว
