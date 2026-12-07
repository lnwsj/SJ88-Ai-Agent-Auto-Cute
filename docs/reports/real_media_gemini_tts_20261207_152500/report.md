# รายงานทดลอง Gemini TTS กับคลิปจริง

**ผลเคส: FAIL** · pair real_media_gemini_tts_20261207 · source SHA-256 b3336c31cc5f0b4d53fda6a577e516f2b5306efb6002252ade6bdc3167ced66d

## หลักฐาน

- Browser ส่งคำขอ autocute_patch แล้ว bridge ตอบ HTTP 500; MCP process ออกด้วย code 3221226505 (0xC0000409) ก่อนบันทึก JSON-RPC response
- Usage log ภายในระบุ tts_calls=1, api_key_slot=1, qa_passed=True, warnings=[]. หลักฐานนี้ไม่แทน provider response ที่หายไป
- MP4 สร้างได้: 20720779 bytes, SHA-256 75bacdfaa1a9863b0153e064c46d07f5ad062a185c414c7c9df36a0b90bd1e4a; ffprobe พบ H.264 1080x1920, AAC 48kHz stereo, 11.900000 วินาที
- WAV สร้างได้: 1897038 bytes, SHA-256 b7ff2a9aead2ed8a293b352584bc590a271146cbfb8cb46e08b1e11523a9adf3; browser player ยังไม่ ready
- QA contact sheet: output/a_roll_with_lofi_target11_gemini_tts_20261207_qa_sheet.jpg
- Browser: screenshots/01_open_page.png ถึง screenshots/05_audio_ready_or_error.png
- API: api/request.json, api/response.json, api/timing.json; binding: pairs/real_media_gemini_tts_20261207__binding.json

## RCA และ corrective plan

จัดเป็น runtime/integration. Harness พบ MCP process exit 3221226505 และส่ง HTTP 500 ก่อนเก็บ JSON-RPC response แม้ usage log กับไฟล์ผลลัพธ์ถูกเขียนแล้ว; สาเหตุ native ที่ทำให้ process ออกผิดปกติยังยืนยันไม่ได้.

แผนแก้: บันทึก/ตรวจ stdout ของ MCP ก่อนปิด child process, สืบสวน Windows exit code, แล้ว rerun ด้วย pair_id ใหม่. ยังไม่ rerun หลังคำสั่งผู้ใช้ให้ลบ QA Web App และ commit/push; เคสนี้คง FAIL และไม่อ้าง PASS.

## Acceptance

- Pair artifacts ครบ: 100%
- Pair consistency: 40.0% (2/5 checks)
- Checks: 21/28
- Critical errors: 1
- Secret scan: ผ่าน ไม่พบ key-like strings ใน text artifacts
- สถานะ: FAIL
