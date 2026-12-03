# อัปโหลดวิดีโอและร่างรีวิวอัตโนมัติ

**FAIL** · รุ่น app2-20261201_171000-r6 · 0/1 คู่ UI/API

## r6_render_recheck_pure_foods

FAIL · HTTP 429

[คู่หลักฐาน](../pairs/r6_render_recheck_pure_foods__binding.json) · [คำขอ](../api/r6_render_recheck_pure_foods/request.json) · [ผลตอบกลับ](../api/r6_render_recheck_pure_foods/response.json)

จุดที่ต้องแก้ก่อนทดสอบซ้ำ

```
Traceback (most recent call last):
  File "C:\Users\SJ8888~1\AppData\Local\Temp\app2_upload_to_review_20261201_171000\upload_review_qa.py", line 433, in run
    self.observe_upload_and_draft()
  File "C:\Users\SJ8888~1\AppData\Local\Temp\app2_upload_to_review_20261201_171000\upload_review_qa.py", line 380, in observe_upload_and_draft
    raise RuntimeError(f"Expected automatic Thai review text, got HTTP {response.status}: {data}")
RuntimeError: Expected automatic Thai review text, got HTTP 429: {'error': 'REVIEW_BUSY', 'detail': 'ระบบกำลังอ่านคลิปอื่นอยู่ ลองสร้างบทอีกครั้ง'}

```

[เปิดหน้า Studio และอ่าน runtime health](../screenshots/r6_render_recheck_pure_foods__01_open_page.png)

[พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](../screenshots/r6_render_recheck_pure_foods__02_input_ready.png)

[เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](../screenshots/r6_render_recheck_pure_foods__03_click_generate.png)

[หน้าจอขณะเกิดปัญหา](../screenshots/r6_render_recheck_pure_foods__diagnostic.png)
