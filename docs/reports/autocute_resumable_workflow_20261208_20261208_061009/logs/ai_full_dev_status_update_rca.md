# RCA: AI Full Dev status close-out

วันที่: 2026-12-08 (Asia/Bangkok)

## ขอบเขต

ปิดสถานะ activity `20884`, activity `20885` และ plan `2955` หลัง commit โปรแกรมและคู่มือ AutoCute ขึ้น `origin/main` แล้ว การอัปเดตสถานะเป็นงานบันทึกติดตาม ไม่ใช่ testcase ของ TTS และไม่เปลี่ยนผล pair UI/API ของ workflow

## Attempt history

| Attempt | ผล | Root cause | การแก้ |
|---|---|---|---|
| 1 | activity ทั้งสองได้ 404; plan ได้ 400 | สร้าง path จาก `activity` แล้วเติม `s` เป็น `activitys`; plan ใช้ `status=complete` | กำหนด resource path เป็น `activities` และ `plans` อย่างชัดเจน |
| 2 | ทั้งสามรายการได้ 400 | ใช้ path ถูกแต่ API ปฏิเสธ `complete`; response ระบุ enum สำหรับ activities คือ `todo`, `in_progress`, `blocked`, `done`, `cancelled`; plans คือ `planned`, `in_progress`, `blocked`, `done`, `cancelled` | เปลี่ยนสถานะเป็น `done` และส่งซ้ำ |
| 3 | ทั้งสามรายการได้ HTTP 200, body `{"ok":true}` | ไม่มี | ยืนยันบันทึกสำเร็จ |

## หลักฐาน

- Attempt 1 request/response/timing: `api/activity_20884_complete/`, `api/activity_20885_complete/` และ `api/plan_2955_complete/`.
- Attempt 2 ซึ่งใช้ paths ถูกต้องและส่ง `status=complete`: PowerShell request เก็บใน `api/activitie_20884_complete/`, `api/activitie_20885_complete/`; request ที่อ่าน response body เพื่อยืนยัน enum เก็บใน `api/activity_20884_complete_attempt2/`, `api/activity_20885_complete_attempt2/`, `api/plan_2955_complete_attempt2/`.
- Attempt 3 ที่สำเร็จ: `api/activity_20884_done/`, `api/activity_20885_done/`, `api/plan_2955_done/`.
- ทุก request artifact ปิดบังค่า `X-AI-Token`; ไม่มี secret ถูกเขียนลง report.

## การยืนยันผล

PATCH สำเร็จทั้งสาม resource ด้วย `status=done`. Evidence อ้างอิง commit `29729339797338b881c453eb6fd6dd9888632923`, ซึ่ง `origin/main` มี SHA เดียวกับ local `HEAD` ณ เวลาตรวจสอบ ผล regression คือ 72/72 ผ่าน และคู่ UI/API ตัวอย่างผ่าน 16/16 consistency checks.
