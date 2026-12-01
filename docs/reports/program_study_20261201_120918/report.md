# รายงานศึกษาโปรแกรม SJ88-Ai-Agent-Auto-Cute

| ข้อมูล | ค่า |
| --- | --- |
| Project ID และชื่อ | SJ88-Ai-Agent-Auto-Cute |
| Repo Root | `C:\Users\sj88888888\Documents\codex\SJ88-Ai-Agent-Auto-Cute` |
| Environment | Windows local และ Chrome บน loopback |
| Source revision | `06f655a01049960aa21aaae6a0d2d1779c60cb73` บน `refactor/max-400-lines-per-file` |
| Current Version | v6 Viral Edition ตาม README · MCP 5.0.0 |
| API ที่ตรวจ | Local Studio บนพอร์ตชั่วคราว · Local CLI verification harness · MCP stdio |
| Project Rules | [AGENTS.md](../../../AGENTS.md) |
| รูปแบบบันทึก | [Second Brain Operating Rules](https://www.notion.so/3435a17a475f818bae05c4dca1bb6aba) |
| Last Updated | 2026-12-01 · Asia/Bangkok |

## ผลตรวจ

**FAIL สำหรับผลรวม UI/API** เพราะ WebApp ฉบับเดิมส่งไฟล์หลัง Verify ล้มเหลว ข้อผิดพลาดของ `--help` ได้รับการแก้ใน source ที่อยู่ในขอบเขตส่งมอบ [สรุปการศึกษา](../../PROGRAM_STUDY.md) · [ค่าตรวจรับ](summary.json) · [test matrix](test_matrix.json)

| เกณฑ์ | ผล |
| --- | --- |
| คู่ที่มีหลักฐานครบ | 4/4 · 100% |
| คู่ที่มีหลักฐานตรงกัน | 4/4 · 100% |
| Checks ที่ผ่าน | 46/48 |
| Critical errors | 1 |
| Testcases ผ่าน | 3/4 |

## วิเคราะห์และวางแผน

สำรวจ CLI, pipeline, TTS-only skill, QA, cache, MCP และ WebApp ใน working copy ใช้ Git archive และสำเนา local แยกเพื่อทดสอบตาม revision ที่ยืนยันกับ remote [snapshot](logs/source_snapshot.json) · [Git ตั้งต้น](logs/git_baseline.log)

ทดสอบไฟล์อัปโหลดผิดชนิดและ dry-run ด้วยคลิปสังเคราะห์ สำเนามีคีย์ TTS 0 สล็อตและจำกัด browser traffic ไว้ที่ loopback ใช้ fixture เดียวกันเมื่อทดลองเงื่อนไขหยุดส่งมอบ หน้าตรวจ CLI ใช้ API บน localhost เรียก `scripts/autocute.py --help` จริง [fixture เดิม](logs/fixture_a2.json) · [fixture รอบซ้ำ](logs/fixture_a4.json) · [doctor](logs/doctor_offline.log)

## ทดสอบ UI และ API

| กรณี | สำเนาที่ตรวจ | ผล | Checks | หลักฐานคู่ |
| --- | --- | --- | --- | --- |
| เรียก CLI help หลังแก้ | fixed | PASS | 7/7 | [binding](pairs/cli_help_fixed__binding.json) |
| ปฏิเสธไฟล์ผิดชนิด รอบตรวจ File API | candidate | PASS | 12/12 | [binding](pairs/a3_invalid_upload__binding.json) |
| WebApp ฉบับเดิมเมื่อ Verify ล้มเหลว | candidate | FAIL | 9/11 | [binding](pairs/a2_dry_render__binding.json) |
| WebApp สำเนาทดลองหยุดส่งมอบเมื่อ Verify ล้มเหลว | guard_trial | PASS | 18/18 | [binding](pairs/a4_verify_failure_guard__binding.json) |

จับ `request_id` ของ WebApp จาก Chromium DevTools Protocol และใช้ `job.id` จับคู่ response เริ่มต้นกับสถานะสุดท้าย หน้าตรวจ CLI ส่งและคืน `request_id` ผ่าน API ของตัวตรวจ โหมดและ SHA-256 ของข้อความใน UI ตรงกับ request ของทุกคู่ในตาราง [คู่ CLI](pairs/cli_help_fixed__binding.json) · [คู่ WebApp](pairs/a2_dry_render__binding.json)

## ข้อผิดพลาดและการทดสอบซ้ำ

### CLI help

Argparse ขยาย `%` ใน help string จึงเกิด `ValueError` ที่ `--progress-bar` แก้เป็น `%%` ใน source แล้วทดสอบว่าคำสั่งออกด้วยรหัส 0 และ UI ยังแสดง `0->100%` [ก่อนแก้](logs/cli_help_before.log) · [หลังแก้](logs/cli_help_after.log)

### WebApp ส่งมอบแม้ Verify ล้มเหลว

Worker อ่าน exit code ของ Check และ Render แต่ข้าม exit code ของ Verify ฟุตเทจสังเคราะห์รายงานความสว่าง 109 เทียบเป้า 132 และ `RESULT: FAIL` ตัว worker ยังบันทึก `completed` และส่ง `output/Real/00001/study_fixture_2_reels.mp4` ในสำเนาทดสอบ MP4 ที่ส่งจริงยาว 18.166667 วินาที ขนาด 1080×1920 มี H.264 และ AAC โดย SHA-256 ตรงกับไฟล์จากขั้น render [log](logs/a2_dry_render_job.log) · [สถานะ API](api/a2_dry_render/terminal_job_response.json) · [ffprobe และ SHA-256](logs/a2_dry_render_media.json)

ทดลองให้ worker หยุดเมื่อ Verify คืนรหัสต่างจากศูนย์ ผลซ้ำจากคลิป SHA-256 เดียวกันรายงาน Verify FAIL ตามเกณฑ์แสง จากนั้น API คืน job `failed` และ `delivered=[]` โดยไม่มีไฟล์เข้า `output/Real/` เงื่อนไขหยุดส่งมอบจึงผ่านในสำเนาแยก [diff ที่ทดสอบ](logs/webapp_verify_guard_trial.log) · [log รอบซ้ำ](logs/a4_verify_failure_guard_job.log) · [สถานะ API รอบซ้ำ](api/a4_verify_failure_guard/terminal_job_response.json)

**WebApp ฉบับเดิม FAIL และการรวมทางแก้ BLOCKED** ไฟล์ WebApp ยังอยู่ใน working copy นอก Git branch นี้ เมื่อจัด scope สำหรับนำ WebApp เข้า Git แล้ว งานที่เหลือคือให้ผล Verify คุม worker, Gallery และการส่งมอบ และทดสอบซ้ำทั้งกรณี Verify ผ่านและไม่ผ่าน Gallery ฉบับที่ศึกษาอ้าง QA ของ manifest สำหรับป้ายพร้อมโพสต์ [ภาพ Gallery](screenshots/a2_dry_render__05_audio_ready_or_error.png) · [source snapshot](logs/source_snapshot.json)

### ตัวจับหลักฐาน

- รอบแรกหยุดก่อน testcase เพราะ Playwright ไม่รับ callback แบบ builtin แก้ให้ callback เป็นฟังก์ชัน Python แล้วเริ่มใหม่ [log รอบแรก](logs/harness_a1.log)
- รอบอัปโหลดแรกมี HTTP 400 และ toast ตรงกัน แต่ CDP เก็บได้เฉพาะชื่อไฟล์ใน multipart รอบซ้ำใช้ Browser File API วัด SHA-256 และเทียบชื่อกับ multipart [รอบแรก](pairs/a2_invalid_upload__binding.json) · [รอบซ้ำ](pairs/a3_invalid_upload__binding.json)
- ตัวจับรอบ dry-run ค้างระหว่างรอให้การอ่านวิดีโอแบบ Range จบ ภาพห้าจุดและ API JSON สามชุดถูกบันทึกก่อนค้าง ตรวจภาพกับไฟล์ที่บันทึกจริงและใช้ access log เป็นหลักฐาน HTTP 206 [binding](pairs/a2_dry_render__binding.json) · [access log](logs/webapp_a2.log)

## ผลตรวจ source และเครื่องมือ

| สำเนา | Pytest | หลักฐาน |
| --- | --- | --- |
| HEAD เดิม | 99 passed | [log](logs/pytest_head.log) |
| Working copy เดิมพร้อม WebApp | 107 passed | [log](logs/pytest_candidate.log) |
| HEAD พร้อมแก้ CLI help และ regression test | 100 passed | [log](logs/pytest_fixed.log) |

ตรวจ MCP แบบ stdio ได้ protocol `2024-11-05` และเครื่องมือ 9 รายการ พร้อมเรียก compliance แบบ offline ส่วน `doctor` พบ FFmpeg/NVENC, CUDA, ฟอนต์ไทยและคีย์ 0 สล็อตตามการตั้งสำเนาทดสอบ [MCP transcript](logs/mcp_stdio.log) · [doctor log](logs/doctor_offline.log)

ภาพตรวจซับของคลิปสังเคราะห์แสดงคิวบนภาพต่างจากป้ายเวลาในแผ่นที่ 4.29 และ 12.66 วินาที แม้ Verify จะนับ cues ได้ 16/16 ประเด็นนี้เป็นข้อสังเกตจากภาพ ต้องตรวจ timing และ ASR กับเสียงพูดจริงก่อนใช้ตัดสินความตรงของซับ [แผ่นตรวจซับ](screenshots/a2_dry_render__sub_sync.jpg)

การยอมรับเสียง TTS จริง ฟุตเทจส่งมอบจริง QR ของงานจริง และ Voice8 production ยังไม่มีผลตรวจสำหรับรอบนี้

## บันทึกงาน

AI Full Dev รับรายการเริ่มต้น `20390` และระหว่างงาน `20391` แล้ว การอ่านกลับ SHA ของ remote และการปิดงานใช้ผลจากหลัง push [ใบตอบรับเริ่มและระหว่างงาน](logs/tracker_receipts.json)

## ภาพและหลักฐานแยกตามคู่

### เรียก CLI help หลังแก้

**PASS** · [รายละเอียด binding](pairs/cli_help_fixed__binding.json)

![เรียก CLI help หลังแก้](screenshots/cli_help_fixed__04_result_state.png)

จุดบันทึกภาพ · [01_open_page](screenshots/cli_help_fixed__01_open_page.png) · [02_input_ready](screenshots/cli_help_fixed__02_input_ready.png) · [03_click_generate](screenshots/cli_help_fixed__03_click_generate.png) · [04_result_state](screenshots/cli_help_fixed__04_result_state.png) · [05_audio_ready_or_error](screenshots/cli_help_fixed__05_audio_ready_or_error.png)

cli_help · [request](api/cli_help_fixed/request.json) · [response](api/cli_help_fixed/response.json) · [timing](api/cli_help_fixed/timing.json)

### ปฏิเสธไฟล์ผิดชนิด รอบตรวจ File API

**PASS** · [รายละเอียด binding](pairs/a3_invalid_upload__binding.json)

![ปฏิเสธไฟล์ผิดชนิด รอบตรวจ File API](screenshots/a3_invalid_upload__05_audio_ready_or_error.png)

จุดบันทึกภาพ · [01_open_page](screenshots/a3_invalid_upload__01_open_page.png) · [02_input_ready](screenshots/a3_invalid_upload__02_input_ready.png) · [03_click_generate](screenshots/a3_invalid_upload__03_click_generate.png) · [04_result_state](screenshots/a3_invalid_upload__04_result_state.png) · [05_audio_ready_or_error](screenshots/a3_invalid_upload__05_audio_ready_or_error.png)

submission · [request](api/a3_invalid_upload/request.json) · [response](api/a3_invalid_upload/response.json) · [timing](api/a3_invalid_upload/timing.json)

### WebApp ฉบับเดิมเมื่อ Verify ล้มเหลว

**FAIL** · [รายละเอียด binding](pairs/a2_dry_render__binding.json)

![WebApp ฉบับเดิมเมื่อ Verify ล้มเหลว](screenshots/a2_dry_render__04_result_state.png)

จุดบันทึกภาพ · [01_open_page](screenshots/a2_dry_render__01_open_page.png) · [02_input_ready](screenshots/a2_dry_render__02_input_ready.png) · [03_click_generate](screenshots/a2_dry_render__03_click_generate.png) · [04_result_state](screenshots/a2_dry_render__04_result_state.png) · [05_audio_ready_or_error](screenshots/a2_dry_render__05_audio_ready_or_error.png)

submission · [request](api/a2_dry_render/request.json) · [response](api/a2_dry_render/response.json) · [timing](api/a2_dry_render/timing.json)

terminal_job · [request](api/a2_dry_render/terminal_job_request.json) · [response](api/a2_dry_render/terminal_job_response.json) · [timing](api/a2_dry_render/terminal_job_timing.json)

gallery · [request](api/a2_dry_render/gallery_request.json) · [response](api/a2_dry_render/gallery_response.json) · [timing](api/a2_dry_render/gallery_timing.json)

ภาพจากตัวเรนเดอร์ · [qa_sheet](screenshots/a2_dry_render__qa_sheet.jpg) · [moments](screenshots/a2_dry_render__moments.jpg) · [sub_sync](screenshots/a2_dry_render__sub_sync.jpg)

### WebApp สำเนาทดลองหยุดส่งมอบเมื่อ Verify ล้มเหลว

**PASS** · [รายละเอียด binding](pairs/a4_verify_failure_guard__binding.json)

![WebApp สำเนาทดลองหยุดส่งมอบเมื่อ Verify ล้มเหลว](screenshots/a4_verify_failure_guard__04_result_state.png)

จุดบันทึกภาพ · [01_open_page](screenshots/a4_verify_failure_guard__01_open_page.png) · [02_input_ready](screenshots/a4_verify_failure_guard__02_input_ready.png) · [03_click_generate](screenshots/a4_verify_failure_guard__03_click_generate.png) · [04_result_state](screenshots/a4_verify_failure_guard__04_result_state.png) · [05_audio_ready_or_error](screenshots/a4_verify_failure_guard__05_audio_ready_or_error.png)

submission · [request](api/a4_verify_failure_guard/request.json) · [response](api/a4_verify_failure_guard/response.json) · [timing](api/a4_verify_failure_guard/timing.json)

terminal_job · [request](api/a4_verify_failure_guard/terminal_job_request.json) · [response](api/a4_verify_failure_guard/terminal_job_response.json) · [timing](api/a4_verify_failure_guard/terminal_job_timing.json)

### เรียก CLI help ก่อนแก้

**FAIL** · [รายละเอียด binding](pairs/cli_help_head__binding.json)

![เรียก CLI help ก่อนแก้](screenshots/cli_help_head__04_result_state.png)

จุดบันทึกภาพ · [01_open_page](screenshots/cli_help_head__01_open_page.png) · [02_input_ready](screenshots/cli_help_head__02_input_ready.png) · [03_click_generate](screenshots/cli_help_head__03_click_generate.png) · [04_result_state](screenshots/cli_help_head__04_result_state.png) · [05_audio_ready_or_error](screenshots/cli_help_head__05_audio_ready_or_error.png)

cli_help · [request](api/cli_help_head/request.json) · [response](api/cli_help_head/response.json) · [timing](api/cli_help_head/timing.json)

### ปฏิเสธไฟล์ผิดชนิด รอบจับไบต์จาก CDP

**FAIL** · [รายละเอียด binding](pairs/a2_invalid_upload__binding.json)

![ปฏิเสธไฟล์ผิดชนิด รอบจับไบต์จาก CDP](screenshots/a2_invalid_upload__04_result_state.png)

จุดบันทึกภาพ · [01_open_page](screenshots/a2_invalid_upload__01_open_page.png) · [02_input_ready](screenshots/a2_invalid_upload__02_input_ready.png) · [03_click_generate](screenshots/a2_invalid_upload__03_click_generate.png) · [04_result_state](screenshots/a2_invalid_upload__04_result_state.png) · [05_audio_ready_or_error](screenshots/a2_invalid_upload__05_audio_ready_or_error.png)

submission · [request](api/a2_invalid_upload/request.json) · [response](api/a2_invalid_upload/response.json) · [timing](api/a2_invalid_upload/timing.json)
