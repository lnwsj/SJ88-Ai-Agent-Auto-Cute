# พากย์หลังล็อกภาพ

เริ่มงานจากไฟล์วิดีโอที่ตัดเรียงช็อตเสร็จแล้ว แต่ละคลิปใช้บทที่เขียนจากภาพชุดนั้น ทีมพากย์ตรวจเลขคลิปและ SHA-256 ของภาพจริงก่อนส่งข้อความให้เครื่องสังเคราะห์เสียง

## ไฟล์ที่ส่งต่อจากทีมตัดภาพและทีมเขียนบท

| ไฟล์ในโฟลเดอร์งาน | ข้อมูลที่ใช้ |
| --- | --- |
| `ledger/clip_NNN.json` | เลขคลิป พาธภาพล็อก SHA-256 จำนวนเฟรม ระยะเวลา และช่วงต้นทางกับเวลาบนไทม์ไลน์ของแต่ละช็อต |
| `scripts/clip_NNN.json` | `clip`, `picture_sha256`, `cues` ที่มี `th` และ `en` ตามลำดับภาพ, `voice`, `tone_profile`, `direction`, `tagged_text` และ `omni_instruct` สำหรับเสียงที่ออกแบบในเครื่อง |
| `covers/clip_NNN.png` | ปก PNG โปร่งใสที่สร้างใหม่สำหรับคลิปนี้ |
| `audio_plan/source_audio.json` | SHA-256 ของต้นฉบับ ไทม์โค้ดเสียงพูดที่ตรวจพบ และผลถอดรหัสเสียงของแต่ละไฟล์ |

บทสุดท้ายพูดว่า “ใครสนใจ กดตะกร้าด้านล่างได้เลยนะ” ข้อความที่เหลือหลังตัดแท็กออกต้องตรงกับคำพูดภาษาไทยทุกคำ ซับอังกฤษแปลความหมายของประโยคที่ได้ยิน

## คำสั่ง PowerShell

```powershell
$work = (Resolve-Path 'output/ชื่อรอบงาน').Path
py -3.11 scripts/picture_first_audio_scan.py --input 'D:\footage 90001' --work $work
py -3.11 scripts/picture_first_voice.py --work $work --clip 1 --provider google --pair-id RUN-001-G1 --describe
```

`--describe` แสดงเนื้อหาที่จะส่งให้ provider และแฮชของภาพล็อก คำขอ Google ส่ง `speech_metadata.style` พร้อมคำกำกับรายคลิป และแท็กเหตุการณ์อยู่ในข้อความตรงคำที่ต้องการกำกับ หน้า QA ใช้เลข `pair_id` เดียวกันตอนเปิดแบบฟอร์มและตอนกด Generate

```powershell
# เรียกจากตัวควบคุมการทดสอบหนึ่งครั้งต่อคู่
py -3.11 scripts/picture_first_voice.py --work $work --clip 1 --provider google --pair-id RUN-001-G1 --speech-only
```

ตัวส่ง Google ใช้ credential ที่กำหนดเพียงรายการเดียวและเก็บผล HTTP จริง เมื่อ Google แจ้งว่าโควตาเต็ม ให้บันทึกสถานะ ข้อความ และเวลารอในรายงาน แล้วเลือกขั้นถัดไปตามผู้สั่งงาน

## เสียงภาษาไทย OmniVoice ภายในเครื่อง

เมื่อเจ้าของงานเลือกใช้เสียงภายในเครื่อง ให้ใช้ Python environment ที่มีโมเดล OmniVoice และน้ำหนักเสียงในแคชอยู่แล้ว ตัวอย่าง environment ที่ทดสอบกับงานนี้ใช้ OmniVoice 0.2.1, PyTorch 2.11.0+cu128, CUDA และ bfloat16

```powershell
$env:AUTOCUTE_OMNI_DEVICE = 'cuda'
$env:AUTOCUTE_OMNI_DTYPE = 'bfloat16'
& 'E:\Voice-GPU\.venv-omnivoice\Scripts\python.exe' scripts/picture_first_voice.py --work $work --serve-omni --port 0
```

เปิดอีกเทอร์มินัลสำหรับ QA สถานะพร้อมใช้งานและพอร์ตอยู่ใน `provider_state/omni.json` ตรวจ `GET /health` แล้วเปิดแบบฟอร์มจาก `--describe` กระบวนการนี้ใช้โมเดลและ audio tokenizer ที่ติดตั้งอยู่ในเครื่อง ผู้รันตรวจสอบ revision, device, dtype และเวอร์ชันได้ในหลักฐานการตอบกลับแต่ละคู่ เก็บ `provider_state/omni.token` เฉพาะในเครื่องและกันออกจากชุดส่งมอบ

```powershell
py -3.11 scripts/picture_first_voice.py --work $work --clip 1 --provider omnivoice --pair-id RUN-001-L1 --describe
py -3.11 scripts/picture_first_voice.py --work $work --clip 1 --provider omnivoice --pair-id RUN-001-L1 --speech-only
```

โหมด `design` ใช้นักพากย์สังเคราะห์จากอายุ เพศ และระดับเสียง พร้อม seed ของภาพและระยะเวลาเป้าหมาย คำสั่งแบบ Google และแบบ OmniVoice ใช้พารามิเตอร์คนละชุด ดูคำที่ส่งจริงใน `request.json` แท็กหยุดสั้นจะแปลงเป็นเครื่องหมายหยุดในข้อความของ OmniVoice ส่วนแท็กอุทานหรือหัวเราะใช้สัญลักษณ์ที่โมเดลรองรับ ประเมินความชัดและจังหวะจากไฟล์เสียงจริง

## จับเวลาเสียง ผสมเสียงสถานที่ และประกอบ MP4

```powershell
# ใช้ provider.wav ที่จับจากการส่งจริงแล้ว
py -3.11 scripts/picture_first_voice.py --work $work --clip 1 --provider omnivoice --pair-id RUN-001-L1 --postprocess

# เฝ้ารอไฟล์เสียงที่ทยอยกลับมาและประกอบคลิปในงานนี้
py -3.11 scripts/picture_first_voice.py --work $work --finish-batch --wait-seconds 1800
```

ทั้งสองคำสั่งนี้ทำงานกับไฟล์ในเครื่อง ระบบอ่านคำขอและผลจริงที่ผูก SHA-256 กับภาพและเสียงดิบ ถอดเสียงภาษาไทยโดยไม่ใส่คำใบ้เพื่อประเมินบทและ CTA แล้วจับต้นประโยคกับเสียง ตัดช่วงว่างยาวและปรับความเร็วแบบรักษาระดับเสียง ตรวจว่าปลาย CTA อยู่ในระยะภาพ

ระบบใช้เสียงสถานที่เฉพาะช็อตที่ตรวจต้นฉบับแล้ว เสียงต้นฉบับส่วนที่อาจมีคนพูดจะถูกปิด ระหว่างพากย์ให้ลดระดับเสียงสถานที่ เก็บเสียงพากย์ล้วนไว้ใน `narration/` และ PCM master พร้อมเสียงผสมใน `audio/` แล้วฝังซับสองภาษาและปก PNG ไว้ด้านบนช่วงเปิด

| หลักฐาน | ใช้ตรวจ |
| --- | --- |
| `api/<pair>/input.json`, `request.json`, `response.json`, `timing.json`, `provider.wav` | แบบฟอร์มที่คาดหวัง คำขอที่สร้างจาก transport จริง รหัสตอบกลับ ระยะเวลาและไบต์เสียงจริง |
| `api/<pair>/asr.json` | โมเดลที่ใช้ถอดเสียง ข้อความที่ฟังได้จริง คะแนนเทียบทั้งบทและเฉพาะ CTA รวมถึงจุดอ้างอิงเวลา |
| `voice_evidence/clip_NNN.json` | cue ไทย/อังกฤษ เวลาจริง การตัดช่วงเงียบ ความเร็วจังหวะ ผลตรวจเสียงต้นฉบับและการผสม |
| `finished_receipts/clip_NNN.json`, `verify/clip_NNN.json` | แฮชภาพ ปก เสียง ซับ MP4 เวลา CTA และค่าสหสัมพันธ์ของ AAC กับ PCM master ตรงช่วง CTA |
| `final/clip_NNN.mp4` | ไฟล์เปิดดูและฟังสำหรับเทียบเสียงพากย์จริงกับจังหวะภาพ |

HTTP 200 ยืนยันเพียงว่ามีข้อมูลตอบกลับ หากการถอดเสียงและการตรวจคลื่นเสียงพบเสียงรบกวน หรือคำชวนกดตะกร้าหาย ให้เก็บไฟล์และผลตัดสินของคู่เดิม เปิดคู่ใหม่สำหรับเทคแก้ เก็บไฟล์ `voice_retakes/<pair ใหม่>.json` ที่มี `clip`, `picture_sha256`, `prior_pair`, `prior_raw_sha256`, `seed`, `reason` และ `instruct` หากต้องปรับเสียง ตัวตรวจเทคใหม่จะเทียบคู่เดิมและ SHA-256 ก่อนใช้การตั้งค่าที่แก้ แล้วตรวจซ้ำจากไฟล์ที่ได้

## ตารางพากย์และการตรวจไฟล์ส่งมอบ

```powershell
py -3.11 scripts/report_picture_first_voice.py --work $work --output 'docs/reports/ชื่อรอบงาน/evidence'
```

`voice_delivery_audit.csv` เปิดใน Excel ได้ ส่วน `voice_delivery_audit.json` เก็บสถานะและหมายเลขคลิปที่ยังขาด แต่ละแถวผูกไฟล์ MP4 กับเสียงดิบ PCM master และผลตอบกลับของเทคที่เลือก คอลัมน์ `authored_events` กับ `submitted_events` บอกแท็กที่คนเขียนและเครื่องพากย์ได้รับจริง คอลัมน์ CTA แสดงเวลาเริ่ม จบ คะแนนที่ระบบถอดเสียงเทียบกับข้อความ และค่าสหสัมพันธ์ช่วงนั้นหลังถอดรหัส AAC จาก MP4 การวัดช่วงเงียบใช้หน้าต่าง 20 มิลลิวินาทีและระดับ −45 dBFS วัดเสียงพากย์ล้วนและเสียงผสมแยกกัน ตรวจซ้ำหลังเปลี่ยนไฟล์ปลายทางเพื่อให้แฮชในตารางตรงกับฉบับที่ส่ง
