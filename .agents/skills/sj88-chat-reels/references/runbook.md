# จากโฟลเดอร์ที่ผู้ใช้ระบุถึง MP4 ที่เปิดได้

สำหรับเอเจนต์ที่เปิด workspace ของ `SJ88-Ai-Agent-Auto-Cute` บน Windows ใช้ PowerShell และ Python 3.11 คำว่า “จากแชท” หมายถึงแชทเรียกคำสั่งในเครื่อง นำวิดีโอจากดิสก์และส่งลิงก์ไฟล์ในแชท ตัวสร้างเสียงรับบทภาษาไทยผ่าน TTS เพียงขั้นเดียว

## 1. ตั้งชื่อสิ่งที่กำลังทำ

| คำในคู่มือ | หมายถึง | ตัวอย่าง |
|---|---|---|
| ต้นฉบับ | วิดีโอที่ถ่ายจริงในพาธที่ผู้ใช้ให้ เก็บไว้อ่าน | `input/nntv/dip2/VID_20261130_203532.mp4` |
| stem | ชื่อไฟล์โดยเอาเฉพาะนามสกุลสุดท้ายออก | `VID_20261130_203532` |
| batch | โฟลเดอร์งานหนึ่งครั้ง เก็บบท เทก และไฟล์แต่ละคลิป | โฟลเดอร์ใหม่ภายใต้ `output` |
| take หรือเทก | เสียงพากย์หนึ่งครั้งของบทหนึ่งคลิป | `voice_raw.wav` พร้อม `tts_take.json` |
| เวลาต้นฉบับ | วินาทีที่ตำแหน่งนั้นเกิดขึ้นในวิดีโอก่อนตัด | ใช้อ่านฉลาก หาเฟรมและปักจุด QR |
| เวลาหลังตัด | วินาทีที่คนดูเห็นหรือได้ยินใน Reel | ใช้กับป้ายข้อความ ซับ เอฟเฟกต์ เสียงเสริม |
| SHA-256 | ลายนิ้วมือจากไบต์จริง 64 ตัวอักษร | ถ้าบิตในไฟล์เปลี่ยน ให้ตรวจงานรุ่นนั้นใหม่ |

คำสั่งตัวอย่างสำหรับผู้ใช้มีเพียงบรรทัดเดียว

> ใช้ $sj88-chat-reels ตัดวิดีโอในโฟลเดอร์ที่ให้เป็นรีวิวน่ากิน พากย์ AI ไทยใหม่ ใส่ซูม ตัดสลับและเอฟเฟกต์ ส่ง MP4 ในแชท

หากผู้ใช้ให้พาธชัดแล้ว เอเจนต์ใช้พาธนั้นเอง กรณีแชทเข้าถึงไฟล์แนบได้ ให้ใช้พาธที่ระบบให้กับไฟล์แนบนั้น เมื่อขอให้ทำจนจบ เอเจนต์ตรวจบทและทำต่อจนส่ง MP4 ได้เลย เมื่อระบุว่า “ขอดูบทก่อน” ให้ส่งบทแล้วรอคำสั่งทำเสียง งานที่ขอให้ดูผลเก่าหรืออ่านคู่มืออย่างเดียวจบได้ด้วยการตรวจไฟล์เดิม

ชุด ZIP ให้ทำตาม [การติดตั้ง Windows และทดสอบคลิปตัวอย่าง](installation.md) ก่อน ส่วนเครื่องที่เปิด repo โดยตรงให้เริ่มจาก [วิธีติดตั้งเครื่องมือตัดต่อของโครงการ](../../../../README.md) แล้วตรวจว่า `py -3.11 --version`, `ffmpeg -version` และ `ffprobe -version` ใช้ได้ใน PowerShell เดียวกัน สกิลนี้ใช้ `filelock` ป้องกันสองงานเขียนทับกัน และใช้ Python Playwright กับ Google Chrome เมื่อตรวจไฟล์ปลายทาง ถ้า Python แจ้งว่าขาดแพ็กเกจเหล่านี้ ติดตั้งด้วย `py -3.11 -m pip install filelock playwright` บนเครื่องที่ไม่มี Chrome ให้ติดตั้ง Chrome ก่อนตรวจรายงาน ส่วน `Markdown` และ `beautifulsoup4` ใช้เฉพาะผู้ดูแลที่ต้องการสร้างคู่มือ HTML ซ้ำ เปิดคู่มือที่ให้มาได้ทันทีโดยดับเบิลคลิกไฟล์

## 2. เปิดงานใหม่หรือกลับไปทำงานเดิม

เริ่มในราก repo ใช้ชื่อ batch ใหม่ทุกครั้งที่สั่ง “วันใหม่” หรือ “ถ่ายใหม่” เปลี่ยนบรรทัด `$Source` ให้ตรงกับคำขอจริง คำสั่งนี้รันเมื่อเริ่มงานครั้งเดียว

```powershell
$Root = (Get-Location).Path
$Py = if (Test-Path ".venv/Scripts/python.exe") { (Resolve-Path ".venv/Scripts/python.exe").Path } else { (py -3.11 -c "import sys; print(sys.executable)").Trim() }
Set-Location -LiteralPath $Root
$Tool = Join-Path $Root '.agents/skills/sj88-chat-reels/scripts'
$Engine = Join-Path $Root '.agents/skills/sj88-auto-cute/scripts'
$env:PYTHONUTF8 = '1'
$Source = (Resolve-Path -LiteralPath 'input/nntv/dip2').Path
$Batch = Join-Path $Root ('output/chat_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + [guid]::NewGuid().ToString('N').Substring(0,6))
& $Py "$Tool/chat_batch.py" start --input "$Source" --batch "$Batch"
if ($LASTEXITCODE -ne 0) { throw 'เปิด batch ไม่สำเร็จ ให้ดูบรรทัด STOP' }
$Batch
```

ผลที่ต้องเห็นคือ `PREPARED N sources` กับพาธเต็ม บันทึกพาธนี้ไว้ในงาน ปกติอ่านไฟล์ชั้นที่ระบุ รวมโฟลเดอร์ลูกด้วย `--recursive` เมื่อคำขอครอบคลุมโฟลเดอร์ลูก หากชื่อ stem ซ้ำจะหยุด ให้ทำคนละ batch สำหรับไฟล์ที่ชื่อชนกัน สกิลรองรับ MP4, MOV, M4V, WebM และ MKV

ถ้าคำสั่งถัดไปรันคนละหน้าต่างหรือคนละ tool call ให้ตั้ง `$Root`, `$Py`, `$Tool`, `$Engine` และ `$env:PYTHONUTF8` อีกครั้ง แล้วใช้พาธ batch ที่พิมพ์จากงานนี้ เช่น กำหนด `$Batch` เป็นสตริงพาธเต็มเดิม อย่าเลือกโฟลเดอร์ด้วยคำว่า “ล่าสุด” อย่างเดียว ในขั้นถัดไป `$Stems` เป็นอาร์เรย์แม้มีต้นฉบับเพียงไฟล์เดียว

```powershell
$Inventory = Get-Content -LiteralPath "$Batch/sources.json" -Encoding utf8 -Raw | ConvertFrom-Json
$Stems = @($Inventory.clips.PSObject.Properties.Name)
$Stem = $Stems[0]
$Inventory.clips.PSObject.Properties | ForEach-Object {
    [pscustomobject]@{ Stem=$_.Name; File=$_.Value.input; Seconds=$_.Value.duration; SHA256=$_.Value.source_sha256 }
}
& $Py scripts/autocute.py doctor
& $Py "$Engine/tts_only_keys.py"
```

`sources.json` เป็นบัญชีต้นฉบับ ส่วน `content.json` เป็นไฟล์ที่แก้บท การเตรียมงานไม่สร้างเสียง ตรวจเครื่องจาก `doctor` และดูจำนวนสล็อตจากคำสั่งสุดท้าย การตรวจสล็อตแบบนี้ใช้ 0 คำขอ ถ้าจำนวนเป็นศูนย์ยังทำงานภาพและเขียนบทได้ เมื่อถึงงานพากย์ต้องมีคีย์ใน `.env` ที่ถูกละเว้นจาก Git โควตาฟรีที่เคยบันทึกใน repo คือ 10 คำขอต่อคีย์ต่อวัน สถานะจริงมาจากคำตอบของบริการ หลีกเลี่ยง `--ping` ระหว่างเตรียมงานเพราะการ ping สร้างเสียงจริงต่อคีย์

## 3. ดูฟุตเทจทุกไฟล์

```powershell
foreach ($Name in $Stems) {
    $Clip = $Inventory.clips.PSObject.Properties[$Name].Value
    $Dir = Join-Path $Batch "frames/$Name"
    & $Py "$Engine/tts_only_frames.py" --input "$($Clip.input)" --out "$Dir"
    if ($LASTEXITCODE -ne 0) { throw "อ่านเฟรมไม่ได้ $Name" }
}
```

เปิด `frames/<stem>/sheet_1.jpg`, แผ่นถัดไปทั้งหมด และภาพใน `opening/` ด้วยเครื่องมือดูภาพของแชท หาเวลาอ่านฉลากกับจังหวะสำคัญ เช่น ตัก จุ่ม ดึงให้ซอสไหล กัด หรือชูซอง ตัวอย่างการขยายเฉพาะคลิปที่กำลังทำอยู่ ใช้เวลาในช่วงความยาวของคลิปนั้น

```powershell
$Clip = $Inventory.clips.PSObject.Properties[$Stem].Value
$Dir = Join-Path $Batch "frames/$Stem"
& $Py "$Engine/tts_only_frames.py" --input "$($Clip.input)" --out "$Dir" --at 1.2 --grid --name label_grid
```

อ่านขนาดภาพจาก `full frame px` พารามิเตอร์ `--crop X1 Y1 X2 Y2` ของเครื่องมือขยายภาพใช้พิกเซลของภาพเต็มที่หมุนถูกทางแล้ว ส่วน `product_boxes` ในเนื้อหาใช้สัดส่วน 0 ถึง 1 จดว่าเห็นข้อความใด ณ วินาทีไหน ถ้าสองไฟล์ถ่ายสินค้าเดียวกันแต่คนละวัน ให้เปิดภาพของทั้งสองไฟล์

## 4. เขียนเนื้อหาและตรวจแบบไม่ใช้โควตา

**เมื่อผู้ใช้ขอดูบทก่อน** กรอกเพียง `product`, `shot_notes` และ `phrases` ใส่ `extra_tokens` หากจำเป็น ใช้คำสั่งต่อไปแล้วส่งข้อความไทยจากช่อง `thai` พร้อมคู่แปลตามที่ขอ จบงานรอบขอดูบทตรงนี้ ผู้ใช้ให้สัญญาณทำเสียงเมื่อไรจึงกลับมาเตรียมปกและงานภาพขั้นถัดไป

ถ้าเริ่มจากหน้าว่าง วิธีที่ง่ายคือเขียนบทไทยที่ฟังลื่นต่อกันก่อน เซฟข้อความล้วน UTF-8 ที่ `$Batch/<stem>.th.txt` แล้วรัน `& $Py "$Tool/chat_batch.py" cues --batch "$Batch" --stem "$Stem" --text-file "$Batch/$Stem.th.txt"` เปิดไฟล์ `evidence/scripts/<stem>.suggested.json` ตัวโปรแกรมแบ่งตามตัวตัดซับจริง เอเจนต์เติมคำแปลอังกฤษทุกช่อง แล้วนำเฉพาะค่า `phrases` มาใส่ `content.json` ถ้าเคยเขียนวลีไว้แล้วและถูกตัดกลางคำ รัน `cues` โดยละ `--text-file` ได้ ข้อความเดิมและฉลากยังอยู่ครบ

```powershell
& $Py "$Tool/chat_batch.py" script --batch "$Batch" --stem "$Stem"
if ($LASTEXITCODE -ne 0) { throw 'แก้วลีตามที่ตัวตรวจแจ้ง' }
Get-Content -LiteralPath "$Batch/evidence/scripts/$Stem.json" -Encoding utf8 -Raw
```

`SCRIPT READY` หมายถึงซับแบ่งวลีได้ ตรวจคำในบทแล้ว และความยาวพอดีกับคลิป เมื่อขึ้น `Full script is … target …` ให้อ่านจำนวนที่ยังขาดหรือเกิน เติมคำแนะนำการจัดเสิร์ฟ การแบ่งกิน หรือคำชวนเลือกวิธีกินที่ยึดกับสินค้านั้น แล้วตรวจซ้ำจนขึ้น `SCRIPT READY` ใช้ `--short-preview` เฉพาะเมื่อผู้ใช้ขอเพียงฮุกหรือตัวอย่างสั้น ผลจะขึ้น `SHORT PREVIEW` หากฟุตเทจทั้งคลิปเป็นฉลากนิ่งที่อ่านชื่อและรสได้ ทำบทชวนกินจากฉลากได้ทันที ชื่อฝรั่งที่ยังไม่ทราบคำอ่านให้รักษาตัวสะกดในช่องสินค้าและใช้คำไทยเรียกชนิดสินค้าในบท หรือแจ้งจุดให้ผู้ใช้ยืนยัน เมื่อขอภาพ “คนกัดจริง” เพิ่มภายหลังจึงค่อยแจ้งว่าต้องใช้ช็อตนั้น

แก้เฉพาะข้อมูลสร้างสรรค์ใน `$Batch/content.json` รักษา `input`, `source_sha256`, `duration` และชื่อคีย์ของคลิปที่เครื่องมือเตรียมให้ อ่าน [ตัวอย่างและคำอธิบายแต่ละช่อง](directing.md) ตัวอย่างเต็มเป็น JSON ที่เปิดอ่านได้ บันทึกไฟล์ใช้งานเป็น UTF-8 ไม่มี BOM

```powershell
& $Py "$Tool/chat_batch.py" check --batch "$Batch" --stem "$Stem"
if ($LASTEXITCODE -ne 0) { throw "อ่านบรรทัด STOP ถ้ามี $Batch/evidence/check-$Stem.log ให้เปิดดูวลีที่ต้องแก้" }
```

ตรวจคลิปแรกได้ระหว่างที่คลิปอื่นยังกรอกไม่ครบ เมื่อเขียนครบแล้วรัน `& $Py "$Tool/chat_batch.py" check --batch "$Batch"` ให้เห็น `hard problems=0` และอ่านจำนวนคำเตือน เปิด log ดู `mixed=0`, `untranslated=0`, จำนวน cues เท่ากับจำนวนคู่ภาษา และช่วงความยาวที่เครื่องมือคำนวณจากความยาวของคลิปนั้น คำเตือนว่าบทจะถูกเร่งมักแก้ด้วยการตัดคำฟุ่มเฟือยหรือเขียนวลีใหม่ เครื่องมือพิมพ์ `CHECKED` เมื่อผ่านขั้นตรวจบท ผลนี้ยังไม่มี MP4

## 5. ลงเสียงใหม่หนึ่งคลิป

```powershell
& $Py "$Tool/voice_take.py" --batch "$Batch" --stem "$Stem" --mode new
if ($LASTEXITCODE -ne 0) { throw "หยุดที่ $Stem อ่านใบรับและ log ก่อนขอเทกซ้ำ" }
```

ต้องเห็น `RENDERED` พร้อมที่อยู่ใบรับ `evidence/api/<pair_id>/` เก็บ request, response และ timing ที่ตัดคีย์ออก แต่ละความพยายามอยู่ใต้ `attempts/<request_id>/` ต้นฉบับไม่ถูกส่งไปบริการพากย์ ค่า `source_sha256` ในใบรับเป็นข้อมูลที่จดในเครื่อง ตรวจ MP4 จาก `$Batch/<stem>/manifest.json` เลือก `platform == reels` แล้วดู `final_mp4` ตรวจ `.cache/<stem>/voice_raw.wav` กับ `tts_take.json` ก่อนเริ่มอีกคลิป ถ้ารัน 14 งาน ให้ทำเสียงแรกและเปิดผลก่อน แล้ววนไฟล์ที่ยังเหลือทีละไฟล์

กรณีแก้เฉพาะภาพ หรืองานล้มหลังได้รับ WAV แล้ว ใช้ `--mode reuse` เมื่อแหล่งที่มา บทที่ออกเสียง ผู้พากย์ สไตล์และแฮช WAV ตรงกัน โหมดนี้ปิด HTTP ที่ตัวส่ง ถ้าบันทึกไม่ครบจะหยุด สามารถกู้หลักฐานที่ยืนยันได้ตาม [ตารางแก้ปัญหา](verification.md) หากตั้งใจเปลี่ยนบทพูดหรือเสียง ให้เตรียม batch ของเทกใหม่จากต้นฉบับเดียวกัน เก็บเทกเก่าไว้ตรวจย้อนหลัง

## 6. จับเวลาป้ายและตรวจภาพที่ตัดแล้ว

```powershell
& $Py "$Tool/chat_batch.py" retime --batch "$Batch" --stem "$Stem"
if ($LASTEXITCODE -ne 0) { throw 'อ่านชื่อวลีหรือระยะห่างของป้ายแล้วแก้ก่อน' }
```

`RETIMED` หมายถึงแก้เวลาป้ายใน content แล้ว และมีสำเนาบทก่อนแก้ใน `evidence` ให้รันคำสั่งต่อไป `CURRENT` หมายถึงป้ายตรงอยู่แล้ว ข้ามการเผาภาพรอบนี้ได้ถ้าไม่ได้แก้ภาพอย่างอื่น

```powershell
& $Py "$Tool/voice_take.py" --batch "$Batch" --stem "$Stem" --mode reuse
if ($LASTEXITCODE -ne 0) { throw 'ตรวจเทกที่บันทึกไว้และสิ่งที่เพิ่งแก้' }
```

ดูเฟรมตอนเริ่ม กลาง และท้ายของเอฟเฟกต์หลังซูมทุกครั้ง กล่องที่พอดีกับถ้วยในต้นฉบับอาจไปอยู่บนนิ้วเมื่อครอปแนวตั้ง เปิดทั้งตอนปกขึ้นและตอนชิม วิธีอ่านไฟล์ไทม์ไลน์และเลือกตำแหน่งใน [คู่มือกำกับภาพ](directing.md)

## 7. ตรวจปลายทางและเก็บไฟล์

```powershell
& $Py "$Tool/delivery.py" verify --batch "$Batch" --stem "$Stem"
if ($LASTEXITCODE -ne 0) { throw 'เปิด verify.log ของความพยายามนี้ แก้ก่อนส่ง' }
$Receipt = Get-Content -LiteralPath "$Batch/evidence/verify/$Stem/latest.json" -Encoding utf8 -Raw | ConvertFrom-Json
$Receipt.path
$Receipt.attempt
$Receipt.files.reels
```

เปิด MP4 ที่ `$Receipt.path` และแผ่นภาพใน `$Receipt.attempt/frames` ดูจุดตาม [เกณฑ์ตรวจ](verification.md) ถ้าต้องแก้ให้ย้อนขั้นที่ตรงกับสาเหตุ แล้ว `verify` ใหม่ เมื่อภาพที่ตรวจตรงกับ SHA ในใบรับจึงเก็บเข้าคลัง

```powershell
& $Py "$Tool/delivery.py" save --batch "$Batch" --stem "$Stem" --reviewed-sha "$($Receipt.files.reels)"
if ($LASTEXITCODE -ne 0) { throw 'ตรวจว่าเป็น SHA ของชุดภาพที่เพิ่งดู' }
```

ได้ไฟล์เดียวกันใน `$Batch/Reels/` สำหรับเปิดทั้งชุด และ `%USERPROFILE%/Videos/For bot/<ชื่อโฟลเดอร์ต้นฉบับ>/` สำหรับส่งมอบ หากผู้ใช้ระบุคลังเลขห้าหลักให้เพิ่ม `--archive "$Root/output/Real"` ลงท้ายคำสั่ง save เก็บที่อยู่จริงและ SHA ใน `$Batch/evidence/saved/<stem>.json` หากทำต่อหลังปิดแชท เปิดบัญชีต้นฉบับและใบรับแต่ละ stem ก่อนเลือกขั้นค้าง จำนวนที่ส่งต้องเท่ากับจำนวนที่ขอ หรือระบุชื่อคลิปและสาเหตุที่ยังค้าง ส่งโฟลเดอร์รวม คลิปตัวอย่างที่เห็นจุดขายชัด และรายงานหลักฐานในข้อความเดียว

## 8. สร้างรายงานพร้อมภาพและใบรับ

```powershell
$Report = Join-Path $Root ('docs/reports/chat_reels_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + [guid]::NewGuid().ToString('N').Substring(0,6))
& $Py "$Tool/report.py" --batch "$Batch" --out "$Report"
if ($LASTEXITCODE -ne 0) { Write-Output "ตรวจรายการที่ขาดใน $Report/report.html" }
```

ใช้ Python Playwright กับ Chrome บนเครื่องเพื่อเปิดไฟล์ที่บันทึกไว้ในคลัง เบราว์เซอร์ของรายงานปิดการเข้าถึง HTTP ภายนอก อ่าน `report.html` กับ `summary.json` ยอดต้องตรงกับรายการต้นฉบับ รายงานใหม่ใช้โฟลเดอร์ว่างคนละชื่อ ถ้าติดอุปสรรคจริง เพิ่ม `--blocked "สาเหตุที่พิสูจน์ได้ และขั้นถัดไป"` จะได้รายงานสำหรับไฟล์ที่ทำได้และชื่อที่ค้าง เมื่อติดตรง Chrome ให้เปิด log และติดตั้ง dependency ของการตรวจในเครื่องตามสภาพแวดล้อมจริง สคริปต์ไม่อัปโหลด MP4

ขณะเปิดโครงการ อ่าน AGENTS.md และใช้ชื่อโปรเจกต์ที่ตรวจจาก repo ใน AI Full Dev บันทึกก่อนเริ่ม ระหว่างทำ และปิดงานด้วยพาธรายงานจริง เก็บ token ในช่องทางที่เครื่องจัดไว้ บท ไฟล์วิดีโอ และคีย์ไม่ต้องอยู่ในข้อความติดตามงาน
