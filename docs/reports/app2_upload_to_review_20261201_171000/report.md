# อัปโหลดคลิปแล้วให้ App2 เขียนบทรีวิวเอง

**PASS** · รุ่น app2-20261201_171000-r7 · คู่ UI/API 9/9 · จุดตรวจ 256/256 · [เปิดเว็บไซต์](https://app2.cutdee.com/)

## ปัญหาและการแก้

รุ่นเดิมต้องได้รับบทพากย์จากผู้ใช้ก่อน เว็บรุ่นนี้เปิดช่องบทว่าง เมื่ออัปโหลดเสร็จจะขอร่างจากงานอัปโหลดนั้นโดยส่ง JSON ว่าง เซิร์ฟเวอร์อ่านฉลากจากหลายเฟรมด้วย PaddleOCR ONNX แล้วประกอบบทรีวิวไทยจากประเภทสินค้าและข้อเท็จจริงที่อ่านได้ ผู้ใช้แก้ร่างหรือกดเริ่มตัดต่อด้วยบทเดิมได้ [โมเดลตรวจข้อความ](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_onnx) · [โมเดลอ่านฉลากไทย](https://huggingface.co/PaddlePaddle/th_PP-OCRv5_mobile_rec_onnx)

คำแนะนำการปรุงและการเสิร์ฟอ้างอิงประเภทสินค้าในฉลาก หลักฐาน OCR เก็บข้อความดิบ เวลาในคลิป ตำแหน่ง และคะแนนความมั่นใจ บริการร่างบททำงานบนเซิร์ฟเวอร์และยังไม่เรียก TTS เมื่อกดเริ่มตัดต่อจึงสร้างเสียงพากย์

## ผลจากหน้าเว็บและ API

| กรณี | ผล | รุ่นที่ทดสอบ | HTTP ตอนร่าง | หลักฐาน |
|---|---|---|---:|---|
| ซอสเคลือบไก่ เพียวฟู้ดส์ | PASS | app2-20261201_171000-r7 | 200 | [คู่ UI/API](pairs/r7_render_pure_foods__binding.json) · [คำขอ](api/r7_render_pure_foods/request.json) · [ผลตอบกลับ](api/r7_render_pure_foods/response.json) · [MP4](../../../output/app2_upload_to_review_20261201_171000/r7_render/VID_20261126_213040/VID_20261126_213040_creative.mp4) |
| ซอสอเนกประสงค์ ไนซ์ | PASS | app2-20261201_171000-r6 | 200 | [คู่ UI/API](pairs/r6_review_nize_sauce__binding.json) · [คำขอ](api/r6_review_nize_sauce/request.json) · [ผลตอบกลับ](api/r6_review_nize_sauce/response.json) |
| คลิปไก่เดิม เปลี่ยนชื่อไฟล์ | PASS | app2-20261201_171000-r6 | 200 | [คู่ UI/API](pairs/r6_review_misleading_filename__binding.json) · [คำขอ](api/r6_review_misleading_filename/request.json) · [ผลตอบกลับ](api/r6_review_misleading_filename/response.json) |
| วิดีโอลายทดสอบ ไม่มีฉลาก | PASS | app2-20261201_171000-r6 | 422 | [คู่ UI/API](pairs/r6_review_unsupported_control__binding.json) · [คำขอ](api/r6_review_unsupported_control/request.json) · [ผลตอบกลับ](api/r6_review_unsupported_control/response.json) |
| ผงปรุงรสหมู กระปุก | PASS | app2-20261201_171000-r7 | 200 | [คู่ UI/API](pairs/r7_powder_jar_nize_pork_jar__binding.json) · [คำขอ](api/r7_powder_jar_nize_pork_jar/request.json) · [ผลตอบกลับ](api/r7_powder_jar_nize_pork_jar/response.json) |
| ผงปรุงรสหมู ซอง | PASS | app2-20261201_171000-r7 | 200 | [คู่ UI/API](pairs/r7_powder_packet_nize_pork_packet__binding.json) · [คำขอ](api/r7_powder_packet_nize_pork_packet/request.json) · [ผลตอบกลับ](api/r7_powder_packet_nize_pork_packet/response.json) |
| ผงปรุงรสสูตรกลมกล่อม กระปุกฟ้า | PASS | app2-20261201_171000-r6 | 200 | [คู่ UI/API](pairs/r6_review_nize_mellow_jar__binding.json) · [คำขอ](api/r6_review_nize_mellow_jar/request.json) · [ผลตอบกลับ](api/r6_review_nize_mellow_jar/response.json) |
| โหมดคงเสียงต้นฉบับ | PASS | app2-20261201_171000-r6 | – | [คู่ UI/API](pairs/r6_review_original_mode_bypass__binding.json) |
| น้ำจิ้มงาคั่ว รสหม่าล่า | PASS | app2-20261201_171000-r7 | 200 | [คู่ UI/API](pairs/r7_mala_mala__binding.json) · [คำขอ](api/r7_mala_mala/request.json) · [ผลตอบกลับ](api/r7_mala_mala/response.json) |

หลักฐานครบ 100% ข้อมูลตรงกัน 100% ความผิดพลาดวิกฤต 0

## บทที่เว็บเขียนและเฟรมที่ใช้

### ซอสเคลือบไก่ เพียวฟู้ดส์

> อยากกินปีกไก่ฉ่ำซอสสักจานไหม? ใช้ซอสเคลือบไก่ เพียวฟู้ดส์ สูตรเผ็ดคูณสอง ลองคลุกไก่ทอดตอนร้อน ๆ ให้ซอสเคลือบทั่ว กินคู่บะหมี่ร้อน ๆ หรือข้าวสวยก็น่าลอง ใครอยากลองกดตะกร้าเหลืองเลย!

![ตำแหน่งที่เว็บอ่านในเฟรมต้นฉบับ](screenshots/r7_render_pure_foods__actual_label_frames.png)

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r7_render_pure_foods__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r7_render_pure_foods__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r7_render_pure_foods__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r7_render_pure_foods__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r7_render_pure_foods__05_audio_ready_or_error.png) · [กดเริ่มตัดต่อหนึ่งครั้งจากบทที่เว็บสร้าง](screenshots/r7_render_pure_foods__06_render_submit.png) · [สถานะสุดท้ายจากหน้าและ API ตรงกัน](screenshots/r7_render_pure_foods__07_render_terminal.png) · [เล่นวิดีโอผลจริงที่มีเสียงพากย์ในไฟล์](screenshots/r7_render_pure_foods__08_render_playback.png)

### ซอสอเนกประสงค์ ไนซ์

> ซุปเห็ดร้อน ๆ หรือผัดผักมื้อนี้ เลือกได้ทั้งสอง! ใช้ซอสปรุงรสอเนกประสงค์ ไนซ์ ซีซันนิ่ง สูตรไม่ใส่น้ำตาล ค่อย ๆ เติมในหม้อซุปแล้วชิม วันไหนอยากผัดผักก็หยิบซอสขวดเดิมมาปรุงได้ ใครอยากลองกดตะกร้าเหลืองเลย!

![ตำแหน่งที่เว็บอ่านในเฟรมต้นฉบับ](screenshots/r6_review_nize_sauce__actual_label_frames.png)

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r6_review_nize_sauce__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r6_review_nize_sauce__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r6_review_nize_sauce__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r6_review_nize_sauce__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r6_review_nize_sauce__05_audio_ready_or_error.png)

### คลิปไก่เดิม เปลี่ยนชื่อไฟล์

> อยากกินปีกไก่ฉ่ำซอสสักจานไหม? ใช้ซอสเคลือบไก่ เพียวฟู้ดส์ สูตรเผ็ดคูณสอง ลองคลุกไก่ทอดตอนร้อน ๆ ให้ซอสเคลือบทั่ว กินคู่บะหมี่ร้อน ๆ หรือข้าวสวยก็น่าลอง ใครอยากลองกดตะกร้าเหลืองเลย!

![ตำแหน่งที่เว็บอ่านในเฟรมต้นฉบับ](screenshots/r6_review_misleading_filename__actual_label_frames.png)

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r6_review_misleading_filename__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r6_review_misleading_filename__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r6_review_misleading_filename__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r6_review_misleading_filename__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r6_review_misleading_filename__05_audio_ready_or_error.png)

### วิดีโอลายทดสอบ ไม่มีฉลาก

อ่านชื่อสินค้าจากคลิปได้ไม่ชัด ลองใช้คลิปที่เห็นด้านหน้าฉลากชัดขึ้น

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r6_review_unsupported_control__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r6_review_unsupported_control__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r6_review_unsupported_control__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r6_review_unsupported_control__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r6_review_unsupported_control__05_audio_ready_or_error.png)

### ผงปรุงรสหมู กระปุก

> ซุปเห็ดร้อน ๆ กับข้าวสวยสักถ้วย มื้อนี้ลงตัวเลย! ใช้ผงปรุงรส ไนซ์ ซีซันนิ่ง สูตรหมูครบรส เติมทีละนิดแล้วชิมให้พอดี โรยต้นหอมก่อนตัก น่าจะเข้ากับน้ำซุปร้อน ๆ

![ตำแหน่งที่เว็บอ่านในเฟรมต้นฉบับ](screenshots/r7_powder_jar_nize_pork_jar__actual_label_frames.png)

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r7_powder_jar_nize_pork_jar__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r7_powder_jar_nize_pork_jar__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r7_powder_jar_nize_pork_jar__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r7_powder_jar_nize_pork_jar__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r7_powder_jar_nize_pork_jar__05_audio_ready_or_error.png)

### ผงปรุงรสหมู ซอง

> ซุปเห็ดร้อน ๆ กับข้าวสวยสักถ้วย มื้อนี้ลงตัวเลย! ใช้ผงปรุงรส ไนซ์ ซีซันนิ่ง สูตรหมูกลมกล่อม เติมทีละนิดแล้วชิมให้พอดี โรยต้นหอมก่อนตัก น่าจะเข้ากับน้ำซุปร้อน ๆ

![ตำแหน่งที่เว็บอ่านในเฟรมต้นฉบับ](screenshots/r7_powder_packet_nize_pork_packet__actual_label_frames.png)

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r7_powder_packet_nize_pork_packet__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r7_powder_packet_nize_pork_packet__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r7_powder_packet_nize_pork_packet__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r7_powder_packet_nize_pork_packet__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r7_powder_packet_nize_pork_packet__05_audio_ready_or_error.png)

### ผงปรุงรสสูตรกลมกล่อม กระปุกฟ้า

> ชอบน้ำซุปร้อน ๆ ที่ตักเห็ดได้เต็มคำไหม? ใช้ผงปรุงรส ไนซ์ ซีซันนิ่ง สูตรวีแกน ค่อย ๆ เติมผงลงในน้ำซุปแล้วชิม มื้อไหนอยากงดเนื้อ เอาไปปรุงซุปเห็ดล้วนได้ ใครอยากลองกดตะกร้าเหลืองเลย!

![ตำแหน่งที่เว็บอ่านในเฟรมต้นฉบับ](screenshots/r6_review_nize_mellow_jar__actual_label_frames.png)

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r6_review_nize_mellow_jar__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r6_review_nize_mellow_jar__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r6_review_nize_mellow_jar__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r6_review_nize_mellow_jar__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r6_review_nize_mellow_jar__05_audio_ready_or_error.png)

### โหมดคงเสียงต้นฉบับ

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r6_review_original_mode_bypass__01_open_page.png) · [เลือกคงเสียงต้นฉบับก่อนอัปโหลด](screenshots/r6_review_original_mode_bypass__02_input_ready.png) · [อัปโหลดในโหมดคงเสียงต้นฉบับ](screenshots/r6_review_original_mode_bypass__03_click_generate.png) · [ไฟล์พร้อมในโหมดเสียงต้นฉบับ](screenshots/r6_review_original_mode_bypass__04_result_state.png) · [ช่องบทพากย์ยังว่างและไม่มีคำขอร่างรีวิว](screenshots/r6_review_original_mode_bypass__05_audio_ready_or_error.png)

### น้ำจิ้มงาคั่ว รสหม่าล่า

> ชวนทำมื้อปิ้งย่างกับเพื่อน! ใช้น้ำจิ้มงาคั่ว เพียวฟู้ดส์ รสหม่าล่า ลองจิ้มหมูย่างกับน้ำจิ้มทีละนิด จะกินคู่ชาบูร้อน ๆ ก็เข้ากัน ใครอยากลองกดตะกร้าเหลืองเลย!

![ตำแหน่งที่เว็บอ่านในเฟรมต้นฉบับ](screenshots/r7_mala_mala__actual_label_frames.png)

[เปิดหน้า Studio และอ่าน runtime health](screenshots/r7_mala_mala__01_open_page.png) · [พร้อมเลือกวิดีโอ ช่องบทพากย์ว่าง](screenshots/r7_mala_mala__02_input_ready.png) · [เลือกไฟล์จากเครื่องเพื่อให้เว็บเริ่มร่างบทอัตโนมัติ](screenshots/r7_mala_mala__03_click_generate.png) · [ผลร่างจากวิดีโอในหน้าเดียวกัน](screenshots/r7_mala_mala__04_result_state.png) · [บทพากย์พร้อมให้แก้หรือแสดงเหตุผลเมื่ออ่านสินค้าไม่ได้](screenshots/r7_mala_mala__05_audio_ready_or_error.png)

## ประเมินและบันทึกการทดสอบ

- [ผลสรุป](summary.json) · [เมทริกซ์](test_matrix.json)
- [ตรวจ draft API ด้วยคลิปจริงที่เปลี่ยนชื่อไฟล์](logs/local_integration_preflight.json)
- [ทดสอบร่างจากสองเซสชันพร้อมกัน](logs/local_r7_parallel_api.json)
- [ผลตรวจสูตรหมูบนเซิร์ฟเวอร์จากไฟล์ต้นฉบับ](logs/native_r7_both_pork_candidates.json)
- [ผูกบทเว็บสร้างกับคำสั่งตัดต่อ เสียง AI และ MP4/SRT ที่ดาวน์โหลด](logs/r7_automatic_draft_to_voice_proof.json)
- [ช่วงเวลาซ้อนของคำขอร่างสองไฟล์บนเว็บจริง](logs/r7_draft_request_overlap.json)
- [สถานะรุ่น R6 และ HTTPS](logs/deploy_release_r6.log)
- [สถานะรุ่น R7 และ HTTPS](logs/deploy_release_r7.log)
- [SHA-256 ของไฟล์โมเดล](logs/stage_paddle_models.log)
- [เปลี่ยนชื่อไฟล์และคง SHA-256 ของข้อมูลและบท](logs/renamed_source_control_partial.json)
- [ตรวจคู่ของ R6 ซ้ำจากภาพและ API ที่บันทึกไว้](logs/r6_review_offline_audit.json)
- [ยืนยันเฟรมฉลากรสหม่าล่าจากคำขอเว็บเดิม](logs/r7_mala_offline_audit.json)
- [ภาพเทียบฉลากนอกชุดทดสอบเดิม](logs/holdout_ground_truth.json)
- R6 ตัวตรวจรอบแรกเทียบเวลาเล็งเฟรมกับเวลา PTS ของเฟรมจริงแบบต้องเท่ากันพอดี จึงตกทั้งที่เปิดเฟรมได้ แก้ตัวตรวจให้ถอดเฟรมจากต้นฉบับที่เวลาเล็งและเทียบ PTS ที่ถอดได้จริง เก็บหลักฐานรอบแรกไว้ [บันทึกรอบแรก](logs/r6_review_runner.log) · [ผลตรวจซ้ำจากคู่เดิม](logs/r6_review_offline_audit.json)
- R6 งานซ้อนชนช่อง OCR เดียวและตอบ REVIEW_BUSY HTTP 429 ยังไม่ส่งงานเสียง R7 ให้ประมวลผลพร้อมกันสองงานและรอคิวได้ 20 วินาที [API รอบที่ชนคิว](api/r6_render_recheck_pure_foods/response.json) · [ทดสอบสองเซสชันในเครื่อง](logs/local_r7_parallel_api.json)
- R6 อ่านฉลากหลักได้แต่หลักฐานสูตรหมูและรสหม่าล่าไม่ถึงเกณฑ์ในสามคลิป R7 ตรวจป้ายสูตรจากเฟรมใกล้กัน ปรับคอนทราสต์และตรวจตำแหน่งคำบนฉลากเดียวกัน [หลักฐานกระปุกหมู](screenshots/r6_pork_jar_independent_label.png) · [หลักฐานซองหมู](screenshots/r6_pork_packet_independent_label.png) · [หลักฐานฉลากหม่าล่า](logs/holdout_ground_truth.json) · [ผลทดสอบสูตรหมูบนเซิร์ฟเวอร์](logs/native_r7_both_pork_candidates.json)
- งาน AI Full Dev เลข 20414 [หลักฐาน](logs/tracker_closeout.json)
