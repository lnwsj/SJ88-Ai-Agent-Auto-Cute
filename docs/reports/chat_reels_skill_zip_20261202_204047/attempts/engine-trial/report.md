# ตรวจชุดสกิลตัด Reels ผ่านแชท

PASS · 42/42 ข้อ · 2/2 คู่ UI/API

การเรียกสกิล การตัดต่อและพากย์เกิดใน workspace ที่แตก ZIP ผ่านแชทและ CLI ปุ่มบนหน้าตรวจเรียก HTTP บนเครื่องเพื่ออ่านผลจากไฟล์ที่ส่งมอบ

ZIP มี 267 รายการ 4,812,516,577 ไบต์ SHA-256 `33b69a620bef9c2277fffbfc80c86990712bab5b5d2f2f43caf37ce298614ec9`

## ตรวจชุด ZIP และการติดตั้งออฟไลน์

PASS · [archive-fdadab301bf9](pairs/archive-fdadab301bf9__binding.json)

- ✓ archive_digest
- ✓ archive_size
- ✓ exact_members
- ✓ manifest_identity
- ✓ all_extracted_sha
- ✓ new_environment
- ✓ offline_install_completed
- ✓ portable_model_and_tools
- ✓ no_user_credentials
- ✓ handbook_links_resolve
- ✓ example_and_manual
- ✓ separate_checkout
- ✓ bound_request
- ✓ bound_response
- ✓ request_id_match
- ✓ mode_text_hash_match
- ✓ actual_output
- ✓ five_screens
- ✓ api_success

[01_open_page](screenshots/archive-fdadab301bf9__01_open_page.png)
[02_input_ready](screenshots/archive-fdadab301bf9__02_input_ready.png)
[03_click_generate](screenshots/archive-fdadab301bf9__03_click_generate.png)
[04_result_state](screenshots/archive-fdadab301bf9__04_result_state.png)
[05_audio_ready_or_error](screenshots/archive-fdadab301bf9__05_audio_ready_or_error.png)

## ตรวจการเรียกสกิลและเล่น Reel ที่ส่งมอบ

PASS · [invocation-1157ae1db38a](pairs/invocation-1157ae1db38a__binding.json)

- ✓ codex_completed
- ✓ requested_skill_and_model
- ✓ actual_codex_tool_run
- ✓ direct_image_input
- ✓ chat_script_matches_render
- ✓ demo_identity
- ✓ provider_receipt
- ✓ provider_pair
- ✓ provider_text
- ✓ voice_identity
- ✓ media_checks
- ✓ audio_and_dimensions
- ✓ cut_and_effects
- ✓ final_mix_sync
- ✓ for_bot_copy
- ✓ delivered_hashes
- ✓ bound_request
- ✓ bound_response
- ✓ request_id_match
- ✓ mode_text_hash_match
- ✓ actual_output
- ✓ five_screens
- ✓ api_success

[01_open_page](screenshots/invocation-1157ae1db38a__01_open_page.png)
[02_input_ready](screenshots/invocation-1157ae1db38a__02_input_ready.png)
[03_click_generate](screenshots/invocation-1157ae1db38a__03_click_generate.png)
[04_result_state](screenshots/invocation-1157ae1db38a__04_result_state.png)
[05_audio_ready_or_error](screenshots/invocation-1157ae1db38a__05_audio_ready_or_error.png)

## ปัญหาที่พบและผลหลังแก้

รอบแรกหยุดก่อนติดตั้งเพราะ Windows PowerShell 5 ตัดเครื่องหมายคำพูดในคำสั่งตรวจ Python จึงปรับคำสั่งตรวจสถาปัตยกรรม แล้วสร้าง ZIP และทดสอบจากโฟลเดอร์ว่างอีกครั้ง [หลักฐานรอบแรก](logs/setup-attempt-1.log) · [บันทึกติดตั้งรอบแก้](logs/setup-release.log)

รอบสองติดตั้ง wheels สำเร็จ แต่ doctor รายงานว่ายังไม่ตั้งคีย์ ทำให้ตัวติดตั้งจบด้วยข้อผิดพลาดทั้งที่งานดูบทใช้ 0 TTS ปรับตัวติดตั้งให้ยอมรับสถานะนี้โดยเฉพาะ แล้วทดสอบอีกครั้งจากโฟลเดอร์ว่าง [หลักฐานรอบสอง](logs/setup-attempt-2.log)

แชททดลองแรกสิ้นสุดก่อนรันตัวอย่าง จึงเปิดแชทใหม่กับรุ่นแจก ตรวจว่าคำสั่งรันสำเร็จ และส่งภาพที่มี SHA ตรงเข้าโมเดลโดยตรง ช่วงจัดเวลาเสียงของการเรนเดอร์ครั้งแรกโปรเซสจบด้วย 0xC0000005 หลังบันทึก WAV แล้ว จึงใช้เทกเดิมในโหมด reuse และตรวจใหม่ [สถานะโปรเซส](logs/new.json) · [ผลรอบกู้](logs/reuse.json)

## หลักฐานจากการใช้งาน

[คำตอบของ Luna](logs/luna-release-answer.txt) · [การเปิดภาพจริง](logs/visual-input.json) · [ใบรับเสียง](api/tts/response.json) · [ผลตรวจละเอียด](summary.json)

ตรวจคำอ่านและน้ำเสียงด้วย Whisper และข้อมูลเสียงที่ถอดรหัส การรับรองความไพเราะและการออกเสียงชื่อการค้าเป็นการฟังของผู้ใช้
