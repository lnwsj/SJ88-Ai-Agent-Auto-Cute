# เริ่มใช้ชุด ZIP บน Windows

ชุดนี้คือ workspace ที่เปิดใน Codex ได้ทั้งโฟลเดอร์ สกิล `sj88-chat-reels` รับคำสั่งจากแชท ส่วน `sj88-auto-cute` จัดการเสียง ซับ ภาพ เอฟเฟกต์ และไฟล์วิดีโอ เมื่อทำงานจริง ผู้ใช้ให้พาธคลิปกับคำสั่งเพียงข้อความเดียว ขั้นตอนทางเทคนิคด้านล่างมีไว้สำหรับติดตั้ง ตรวจผล หรือแก้งานที่ค้าง

## 1. แตกไฟล์และตรวจเครื่อง

1. วาง ZIP บนไดรฟ์ที่มีพื้นที่สำหรับ ZIP ไฟล์ที่แตก สภาพแวดล้อม Python และวิดีโอที่เรนเดอร์ แนะนำให้เผื่อพื้นที่ว่าง 25 GB สำหรับการติดตั้งและคลิปทดลองหนึ่งคลิป ไฟล์งานหลายคลิปใช้พื้นที่เพิ่ม
2. แตก ZIP จนเห็นโฟลเดอร์ `sj88-chat-reels` ที่มี `setup.ps1`, `BUNDLE-MANIFEST.json`, `.agents`, `src` และ `runtime` อยู่ระดับเดียวกัน เลือกพาธสั้นที่เขียนได้ เช่น `D:\Reels\sj88-chat-reels` สำหรับชุดใหญ่ที่ตัวแตกไฟล์เดิมเปิดไม่ได้ ใช้ 7-Zip หรือ Python 3.11 ตามคำสั่งด้านล่าง
3. เครื่องสำหรับเรนเดอร์ตัวอย่างใช้ Windows x64, ไดรเวอร์ NVIDIA ที่รองรับ PyTorch CUDA 12.6 และ GPU ที่มีหน่วยความจำพอสำหรับ Whisper large-v3-turbo การอ่านคู่มือ ตรวจไฟล์และเตรียมบทใช้ CPU ได้ สำหรับตรวจด้วยเบราว์เซอร์ให้มี Google Chrome หรือ Microsoft Edge
4. หากเครื่องมี Python 3.11 x64 แล้ว ใช้ตัวเดิมได้ หากยังไม่มี เปิด `runtime\installers\python-3.11.9-amd64.exe` เลือกติดตั้ง Python launcher แล้วเปิด PowerShell ใหม่

```powershell
# ตัวอย่างกรณีใช้ Python แตกไฟล์ ให้เปลี่ยนชื่อไดรฟ์และพาธ ZIP ให้ตรงเครื่อง
py -3.11 -m zipfile -e 'D:\Reels\sj88-chat-reels-windows-x64.zip' 'D:\Reels'
Set-Location -LiteralPath 'D:\Reels\sj88-chat-reels'
py -3.11 check_bundle.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
```

`check_bundle.py` เทียบขนาดและ SHA-256 ของไฟล์ทุกรายการในบัญชี ฟิลด์ `bytes` คือขนาดเมื่อแตกแล้ว หากมีชื่อไฟล์ขึ้นหลัง `STOP` ให้แตกใหม่จาก ZIP ที่ตรวจ SHA แล้ว `setup.ps1` สร้าง `.venv` ภายในโฟลเดอร์นี้ ติดตั้งไลบรารีจาก `runtime/wheels` แบบออฟไลน์ แล้วเรียก doctor หากมี Python หลายตัว ให้ระบุ `-PythonExe 'C:\พาธ\python.exe'` ให้สคริปต์ติดตั้ง ใช้ Python ใน `.venv` นี้กับทุกคำสั่งถัดไป

FFmpeg, FFprobe, ฟอนต์ Bai Jamjuree, โมเดล Whisper พร้อม tokenizer, โมเดล DeepFilterNet3 และ Python wheels อยู่ใน ZIP ดูรุ่นและแฮชจาก `BUNDLE-MANIFEST.json` โปรแกรม Codex และบัญชีของผู้ใช้เป็นเครื่องมือที่เปิด workspace นี้ การเรียกโมเดลแชทและการขอเสียงใหม่ต้องเชื่อมต่อบริการของตน

## 2. เปิดสกิลและลองแบบไม่ใช้โควตาเสียง

อยากเห็นผลก่อนติดตั้ง ให้เปิด `example/finished/cheese-dip_reels.mp4` จากโฟลเดอร์ที่แตกได้ทันที เป็น Reel ที่พากย์และตรวจจริงจากคลิปตัวอย่างในชุดนี้ ไฟล์ `cheese-dip_reels.srt` อยู่ข้างกัน และ `receipt.json` บันทึก SHA ของต้นฉบับ เสียง MP4 และซับ พร้อมผลตรวจจังหวะ

ใน Codex Desktop เลือกเปิดโฟลเดอร์ `sj88-chat-reels` ที่เห็น `setup.ps1` แล้วสร้างแชทในโครงการนั้น พิมพ์ `$sj88-chat-reels` หรือเลือกชื่อจากรายการสกิล หากชื่อยังไม่ปรากฏ ตรวจว่า `.agents/skills/sj88-chat-reels/SKILL.md` มีอยู่และเปิดแชทใหม่ที่รากเดียวกัน สกิลเรียกสคริปต์จากโฟลเดอร์ข้างเคียง การเปิดทั้ง workspace ช่วยให้หาโปรแกรมตัดต่อได้ครบ

> ใช้ $sj88-chat-reels ทดลองกับ example/sj88-demo เรียก scripts/try_chat_reels.py ด้วย Python ของ workspace เปิดดูภาพตัวอย่างและส่งบทไทยให้ดู ยังไม่ต้องสร้างเสียง

ตัวอย่างใช้ภาพเฟรนช์ฟรายส์จิ้มชีสดิปจากการถ่ายจริง เป็นสำเนาแนวตั้งแบบไม่มีเสียงต้นฉบับ พร้อมบทและแผนตัด 8 ช็อตที่เตรียมไว้เฉพาะ SHA นี้ เอเจนต์เปิดภาพเทียบกับบทได้ทันที เมื่อต้องการรันขั้นเดียวกันด้วยตนเอง ให้เปิด PowerShell ในรากที่แตกแล้ว

```powershell
$Py = (Resolve-Path '.venv/Scripts/python.exe').Path
$Tool = Join-Path (Get-Location).Path '.agents/skills/sj88-chat-reels/scripts'
$Batch = Join-Path (Get-Location).Path ('output/demo_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
& $Py scripts/try_chat_reels.py --batch "$Batch"
```

ผลที่ต้องเห็นคือ `PREPARED 1 sources`, `SCRIPT READY`, `hard problems=0` และ `CHECKED 1 source(s)` เปิด `$Batch/frames/cheese-dip/sheet_1.jpg` ดูจังหวะจุ่ม และเปิด `$Batch/evidence/scripts/cheese-dip.json` ดูบทตามวลี ทั้งขั้นนี้ใช้ 0 คำขอ TTS เก็บพาธ `$Batch` เดิมไว้เมื่อจะทำเสียงต่อ

## 3. ใช้เสียง AI และทำจนได้ MP4

เปิดไฟล์ `.env` ที่ setup สร้างไว้ในราก เติมคีย์ของเจ้าของบัญชีหลัง `GOOGLE_TTS_API_KEYS=` คั่นหลายคีย์ด้วยจุลภาค บันทึกเป็น UTF-8 ตรวจจำนวนสล็อตด้วย `& $Py .agents/skills/sj88-auto-cute/scripts/tts_only_keys.py` โดยไม่เติม `--ping` เก็บคีย์บนเครื่องของตน โปรแกรมส่งข้อความพากย์ที่ตรวจแล้วให้โมเดล `gemini-3.8-flash-tts` ส่วนการดูเฟรม เขียนบท จัดจังหวะและตรวจเสียงทำใน workflow ของแชท

> ใช้ $sj88-chat-reels ทำตัวอย่างชีสดิปจาก batch ที่เพิ่งตรวจบท พากย์ AI ไทยใหม่ ตัดตามแผน 8 ช็อต ใส่ซูมและเอฟเฟกต์ ตรวจไฟล์ที่ได้ แล้วส่ง MP4 ในแชทเลย

หากรันตัวอย่างด้วยมือหลังจบขั้น 2 ใช้คำสั่งเหล่านี้ทีละช่วง อ่านผลของแต่ละคำสั่งก่อนทำต่อ

```powershell
$Stem = 'cheese-dip'
& $Py "$Tool/voice_take.py" --batch "$Batch" --stem "$Stem" --mode new
& $Py "$Tool/chat_batch.py" retime --batch "$Batch" --stem "$Stem"
# เมื่อ retime ขึ้น RETIMED ให้เผาป้ายใหม่ด้วย WAV ของเทกเดิม
# & $Py "$Tool/voice_take.py" --batch "$Batch" --stem "$Stem" --mode reuse
& $Py "$Tool/delivery.py" verify --batch "$Batch" --stem "$Stem"
$V = Get-Content "$Batch/evidence/verify/$Stem/latest.json" -Raw -Encoding utf8 | ConvertFrom-Json
```

เมื่อ verify ผ่าน เปิดภาพ QA ของคลิป ภาพ `*_moments.jpg` และ `*_sub_sync.jpg` ในโฟลเดอร์ที่พิมพ์จาก verify ตรวจว่าปกอ่านได้ ช็อตจุ่มอยู่ในวลีที่ตั้งใจ และเอฟเฟกต์ตกบนอาหาร จากนั้นใช้ SHA ของ Reel ที่ดูแล้ว

```powershell
& $Py "$Tool/delivery.py" save --batch "$Batch" --stem "$Stem" --reviewed-sha "$($V.files.reels)"
$S = Get-Content "$Batch/evidence/saved/$Stem.json" -Raw -Encoding utf8 | ConvertFrom-Json
Get-FileHash -LiteralPath $S.canonical -Algorithm SHA256
& $Py "$Tool/report.py" --batch "$Batch" --out ("docs/reports/demo_" + (Get-Date -Format 'yyyyMMdd_HHmmss'))
```

ไฟล์ต้นฉบับที่เรนเดอร์อยู่ใน `output/<batch>/<stem>/` คำสั่ง save จะเก็บสำเนารวมใน `<batch>/Reels/` และสำเนาส่งมอบใน `%USERPROFILE%\Videos\For bot\<ชื่อโฟลเดอร์ต้นฉบับ>\` ตัวอย่างนี้ลง `For bot\sj88-demo\` เมื่อมีไฟล์ชื่อเดิมและเนื้อหาตรงกัน โปรแกรมใช้ไฟล์เดิมอีกครั้ง หากแฮชต่างกัน โปรแกรมเก็บรุ่นใหม่ด้วยชื่อที่มี SHA ต่อท้าย ผู้ใช้ที่สั่งคลังแบบเลขห้าหลักระบุ `--archive "$Root/output/Real"` ได้

## 4. เปลี่ยนเป็นฟุตเทจที่เพิ่งถ่าย

> ใช้ $sj88-chat-reels ทำทุกคลิปจาก D:\ถ่ายวันนี้\ชีสดิป เขียนบทรีวิวให้น่ากินจากคลิปรอบนี้ พากย์ AI ใหม่ ตัดสลับ ซูมตามจังหวะ ใส่เอฟเฟกต์ แล้วส่ง MP4 มาเลย

เอเจนต์เปิด batch ใหม่ เก็บ SHA ของต้นฉบับทุกไฟล์ แล้วดูทั้งแผ่นเฟรม ภาพเปิด และช็อตอาหารที่ต้องใช้เป็นจังหวะขาย ตัวอย่างเช่น ถ้าเห็นซอสเกาะปลายเฟรนช์ฟรายส์ ให้เขียนคำชวนเลือกว่าจะจุ่มบางหรือเต็มคำ จับภาพจุ่มให้ตรงคำพากย์ เมื่อมองเห็นเพียงบรรจุภัณฑ์ ให้อ้างอิงข้อความบนฉลากและเสนอวิธีกินที่เหมาะกับสินค้า ชื่อรส ส่วนผสม ราคา โปรโมชัน หรือการันตีผลต้องมีหลักฐานจากไฟล์หรือข้อมูลผู้ใช้

เวลาสั่ง “ขอดูบทก่อน” ให้หยุดที่บทกับคำแปล เวลาสั่ง “เปลี่ยนปก เพิ่มซูม” ให้ใช้ batch เดิมและ `reuse` ถ้าต้องการเก็บเสียงผู้พูดจริงให้ระบุในแชท เอเจนต์จะใช้เส้นทางเสียงพูดในสกิลหลัก สคริปต์ตัวอย่างผูกกับ SHA ของคลิปชีสดิปที่แนบไว้ คลิปที่ถ่ายวันใหม่ใช้ขั้นตอนใน [คู่มือลงมือทำ](runbook.md) และ [คู่มือกำกับภาพ](directing.md)

## 5. แก้อาการที่พบได้

| อาการ | ตรวจตรงไหน | วิธีทำต่อ |
|---|---|---|
| ไม่เห็นชื่อสกิล | พาธในหน้าต่างโครงการ Codex | เปิดรากที่มี `.agents` และ `runtime` แล้วเริ่มแชทใหม่ |
| Python แจ้งขาดโมดูล | `& $Py -c "import sys; print(sys.executable)"` | เรียก setup แล้วเลือก Python ใต้ `.venv` ของชุดนี้ |
| CUDA ใช้ไม่ได้ | `& $Py -c "import torch; print(torch.__version__,torch.cuda.is_available())"` | ตรวจไดรเวอร์ NVIDIA และ GPU ก่อนเริ่มพากย์ การตรวจบททำต่อได้ |
| เครื่องช้า/ดิสก์เต็ม | ขนาดไดรฟ์ที่วาง batch กับ ZIP | เผื่อพื้นที่สำหรับวิดีโอทั้งสามแพลตฟอร์ม WAV และ cache ต่อคลิป แล้วกลับไปตรวจ batch เดิม |
| `hard problems` มากกว่า 0 | `evidence/check-*.log` | แก้วลีไทย/อังกฤษ คำยาว หรือป้ายที่หา anchor ไม่เจอแล้ว check ใหม่ |
| TTS ไม่ได้เสียง | `evidence/api/<pair_id>/attempts/` | ตรวจ HTTP และจำนวนสล็อต เมื่อมี WAV ที่ตรงบทแล้วให้ใช้ reuse หากบริการคืนโควตาเต็มให้เก็บ batch ไว้ |
| เห็น `FAILED` จาก verify | `evidence/verify/<stem>/latest.json` และ log ใน attempt | ตรวจความคลาดของซับ เสียงถูกเร่ง ความสว่าง หรือจุดสติกเกอร์แล้วแก้สาเหตุ |
| เปิดรายงานไม่ได้หรือไม่มีหลักฐานเสียง | Chrome/Edge และ `report.html` | เปิดไฟล์ส่งมอบจริง ตรวจการเล่นและใบรับ request/response ของเทกเดียวกัน |
| ส่งให้คนอื่นใช้ | ZIP ต้นฉบับและ SHA ในรายงาน | ส่ง ZIP ที่ยังไม่ได้ตั้งคีย์ ผู้รับแตกไฟล์แล้วตั้งคีย์ของตน |

## 6. เปิดหลักฐานและค้นไฟล์ในชุด

| สิ่งที่ต้องการ | ตำแหน่งในโฟลเดอร์ที่แตก |
|---|---|
| คู่มือรวมภาษาไทย เปิดโดยไม่ต่อเน็ต | `docs/CHAT_REELS_LUNA.html` |
| สกิลที่ผู้ใช้เรียกและคู่มือย่อย | `.agents/skills/sj88-chat-reels/` |
| เครื่องมือเสียง เฟรม QR และตรวจ Whisper | `.agents/skills/sj88-auto-cute/scripts/` |
| โปรแกรมตัดต่อและพรีเซ็ต | `src/sj88_autocute/`, `scripts/`, `presets/` |
| คลิปตัวอย่าง บทพร้อมคำแปล และจังหวะซูม | `example/sj88-demo/cheese-dip.mp4`, `example/review.json`, `example/storyboard.json` |
| เปิด Reel ที่พากย์เสร็จแล้ว พร้อมซับและใบตรวจ | `example/finished/` |
| ตัวติดตั้ง เครื่องมือ ฟอนต์ น้ำหนักโมเดลและไลบรารี | `runtime/` และไฟล์อนุญาตใน `licenses/` กับโฟลเดอร์ของแต่ละส่วน |
| เช็กว่า MP4 เสียงและซับมาจากเทกเดียวกันอย่างไร | [คู่มือตรวจหลักฐาน](verification.md) |

เมื่อตรวจงานที่ทำผ่านแชท ให้เปิดรายงานอ่านขอบเขตการทดสอบ ค่าที่พิสูจน์การเล่นไฟล์และแฮชของเสียงมาจากไฟล์ที่บันทึกจริง ส่วนคุณภาพรสเสียง คำอ่านชื่อแบรนด์ และความถูกต้องของข้อมูลสินค้า ให้เจ้าของสินค้าฟังและยืนยันเอง
