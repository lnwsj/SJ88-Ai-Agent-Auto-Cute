# ตรวจชุดสกิลตัด Reels ผ่านแชท

PASS · 46/46 ข้อ · 2/2 คู่ UI/API

การเรียกสกิล การตัดต่อและพากย์เกิดใน workspace ที่แตก ZIP ผ่านแชทและ CLI ปุ่มบนหน้าตรวจเรียก HTTP บนเครื่องเพื่ออ่านผลจากไฟล์ที่ส่งมอบ

ZIP มี 270 รายการ 4,845,144,829 ไบต์ SHA-256 `1968bbfb2de54a20e241b58bf13317acf207d5b99eb288f36920c2f415eb5b52`

[ดาวน์โหลด ZIP รุ่นส่งมอบ](../../../output/skill-distribution/sj88-chat-reels-windows-x64.zip) · [คู่มือภาษาไทย](../../CHAT_REELS_LUNA.html) · [เปิด MP4 ตัวอย่าง](../../../distribution/chat-reels/example/finished/cheese-dip_reels.mp4)

คลิปชีสดิปยาว 20.4 วินาที ที่ 1080 × 1920 มี 8 ช็อต ซับ 22 วลี ความคลาดสูงสุด 0.193 วินาที ระดับเสียง -14.5 LUFS

ทดสอบติดตั้ง Python wheels ใน virtual environment ใหม่จาก ZIP บน Windows เครื่องเดียวกันสองไดรฟ์ เทียบแฮชโปรแกรมตัดต่อกับรอบที่เรนเดอร์จริงทุกไฟล์ และเปิดคลิปพร้อมเสียงจากภายในชุดที่แตกแล้ว

## ตรวจชุด ZIP และการติดตั้งออฟไลน์

PASS · [archive-07ea68497478](pairs/archive-07ea68497478__binding.json)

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
- ✓ bundled_final_mp4
- ✓ tested_runtime_identical
- ✓ fresh_machine_path
- ✓ final_archive_chat_invoked
- ✓ separate_checkout
- ✓ bound_request
- ✓ bound_response
- ✓ request_id_match
- ✓ mode_text_hash_match
- ✓ actual_output
- ✓ five_screens
- ✓ api_success

[01_open_page](screenshots/archive-07ea68497478__01_open_page.png)
[02_input_ready](screenshots/archive-07ea68497478__02_input_ready.png)
[03_click_generate](screenshots/archive-07ea68497478__03_click_generate.png)
[04_result_state](screenshots/archive-07ea68497478__04_result_state.png)
[05_audio_ready_or_error](screenshots/archive-07ea68497478__05_audio_ready_or_error.png)

## ตรวจการเรียกสกิลและเล่น Reel ที่ส่งมอบ

PASS · [invocation-b718dda5f4ee](pairs/invocation-b718dda5f4ee__binding.json)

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

[01_open_page](screenshots/invocation-b718dda5f4ee__01_open_page.png)
[02_input_ready](screenshots/invocation-b718dda5f4ee__02_input_ready.png)
[03_click_generate](screenshots/invocation-b718dda5f4ee__03_click_generate.png)
[04_result_state](screenshots/invocation-b718dda5f4ee__04_result_state.png)
[05_audio_ready_or_error](screenshots/invocation-b718dda5f4ee__05_audio_ready_or_error.png)

## ปัญหาที่พบและผลหลังแก้

รอบแรกหยุดก่อนติดตั้งเพราะ Windows PowerShell 5 ตัดเครื่องหมายคำพูดในคำสั่งตรวจ Python จึงปรับคำสั่งตรวจสถาปัตยกรรม แล้วสร้าง ZIP และทดสอบจากโฟลเดอร์ว่างอีกครั้ง [หลักฐานรอบแรก](logs/setup-attempt-1.log) · [บันทึกติดตั้งรอบแก้](logs/setup-release.log)

รอบสองติดตั้ง wheels สำเร็จ แต่ doctor รายงานว่ายังไม่ตั้งคีย์ ทำให้ตัวติดตั้งจบด้วยข้อผิดพลาดทั้งที่งานดูบทใช้ 0 TTS ปรับตัวติดตั้งให้ยอมรับสถานะนี้โดยเฉพาะ แล้วทดสอบอีกครั้งจากโฟลเดอร์ว่าง [หลักฐานรอบสอง](logs/setup-attempt-2.log)

แชททดลองแรกสิ้นสุดก่อนรันตัวอย่าง จึงเปิดแชทใหม่กับรุ่นแจก ตรวจว่าคำสั่งรันสำเร็จ และส่งภาพที่มี SHA ตรงเข้าโมเดลโดยตรง ช่วงจัดเวลาเสียงของการเรนเดอร์ครั้งแรกโปรเซสจบด้วย 0xC0000005 หลังบันทึก WAV แล้ว จึงใช้เทกเดิมในโหมด reuse และตรวจใหม่ [สถานะโปรเซส](logs/new.json) · [ผลรอบกู้](logs/reuse.json)

## หลักฐานจากการใช้งาน

[คำตอบจาก ZIP รุ่นส่งมอบ](logs/luna-shipping-answer.txt) · [การเปิดภาพจริง](logs/visual-input.json) · [ใบรับเสียง](api/tts/response.json) · [บันทึกติดตั้งรุ่นส่งมอบ](logs/setup-shipping.log) · [ผลตรวจละเอียด](summary.json)

รายงานมาตรฐานของตัวตัดต่อให้ media_evidence เป็น PASS และ strict_web_generate เป็น FAIL เพราะงานนี้สร้างวิดีโอผ่านแชท การทดสอบสองกรณีในรายงานนี้ใช้หน้าเบราว์เซอร์สร้างผลตรวจบนเครื่อง พร้อมบันทึกคำขอและผลตอบจริง

ตรวจคำอ่านและน้ำเสียงด้วย Whisper และข้อมูลเสียงที่ถอดรหัส การรับรองความไพเราะและการออกเสียงชื่อการค้าเป็นการฟังของผู้ใช้
