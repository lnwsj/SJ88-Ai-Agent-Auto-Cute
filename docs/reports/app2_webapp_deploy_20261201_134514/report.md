# SJ88 AutoCute Studio

**BLOCKED สำหรับ HTTPS สาธารณะ** · ติดตั้ง App บน origin แล้ว · 2026-12-01 เวลาไทย

App สำหรับทำ Reels ทำงานบนเซิร์ฟเวอร์ 110.164.203.216 ด้วย release `app2-20261201-134514-r2` การทดสอบผ่าน SSH tunnel จาก Chrome ผ่าน 5/5 กรณีและ 54/54 checks ส่วน `https://app2.cutdee.com` เปิดไม่ได้เพราะ authoritative DNS คืน `NXDOMAIN` จึงยังออกใบรับรองไม่ได้ [ผล UI+API](test_matrix.json) · [สถานะ service](logs/origin_readback.log) · [DNS](logs/dns_resolution.json)

## สิ่งที่ติดตั้ง

- Studio ภาษาไทยสำหรับเลือกวิดีโอ ตั้งค่าซับและปก ดูตัวอย่าง และรับ MP4 แนวตั้ง รองรับ MP4/MOV/M4V สูงสุด 256 MB และ 120 วินาที งานผูกกับเบราว์เซอร์และเก็บ 24 ชั่วโมง [หน้า Studio](screenshots/origin_a3_reels__01_open_page.png) · [Health](api/origin_a3_reels/health_response.json)
- `sj88-app2-web.service` และ `sj88-app2-worker.service` ทำงานภายใต้ `sj88app2` API รับบน `127.0.0.1:22155` และเก็บคิวกับสื่อใน `/var/lib/sj88-app2` ทั้งสองบริการเป็น `active` และ `enabled` [หลักฐานการติดตั้ง](logs/deploy_release_r2.log) · [Readback](logs/origin_readback.log)
- Release ใช้ engine จาก Git `f91bff86e8ff749e9badec3e3fe23419dec6fe0f` กับโค้ด `app2/` Archive มี 108 ไฟล์และตรวจ SHA-256 ก่อนเปิดบริการ README ใน checkout เพิ่มหมายเหตุ TorchAudio และ HTTPS หลังสร้าง archive [รายการไฟล์ของ release](logs/release_manifest_r2.json) · [Runtime เสียง](logs/denoise_runtime.log)

## UI และหลักฐานการทดสอบ

ตรวจด้วย Chrome จากเดสก์ท็อป 1440×960 และ viewport มือถือ 390×844 ฝั่ง origin ใช้ SSH tunnel เข้าบริการจริง จับห้าจังหวะต่อเคสและผูก UI กับ request/response/timing ด้วย `pair_id`, request ID, โหมด และ hash ข้อความ [แผนและผลรายเคส](test_matrix.json)

- **Origin PASS** · 5/5 pairs · 54/54 checks · ความครบและความสอดคล้อง 100% · critical errors 0
- **Local PASS** · 3/3 pairs · 31/31 checks · ความครบและความสอดคล้อง 100%
- **Public HTTPS BLOCKED** · pair `public_https` เป็น FAIL เพราะได้เฉพาะหน้าข้อผิดพลาดและไม่มี HTTP response จึงขาดสี่จังหวะของ UI และหลักฐานการจับคู่ [ผล probe](logs/public_https_probe.json) · [Binding](pairs/public_https__binding.json)

| กรณี | สถานะ | UI | API | Pair |
|---|---|---|---|---|
| อัปโหลด ดูปกจริง เล่นและดาวน์โหลด Reels | PASS | [ภาพ](screenshots/origin_a3_reels__04_result_state.png) | [Request](api/origin_a3_reels/request.json) · [Response](api/origin_a3_reels/response.json) · [Timing](api/origin_a3_reels/timing.json) | [Binding](pairs/origin_a3_reels__binding.json) |
| ไฟล์ผิดชนิดบนมือถือ 390×844 | PASS | [ภาพ](screenshots/origin_a3_invalid__04_result_state.png) | [Request](api/origin_a3_invalid/request.json) · [Response](api/origin_a3_invalid/response.json) · [Timing](api/origin_a3_invalid/timing.json) | [Binding](pairs/origin_a3_invalid__binding.json) |
| คลิปดำถูกปฏิเสธ | PASS | [ภาพ](screenshots/origin_a3_verify_gate__04_result_state.png) | [Request](api/origin_a3_verify_gate/request.json) · [Response](api/origin_a3_verify_gate/response.json) · [Timing](api/origin_a3_verify_gate/timing.json) | [Binding](pairs/origin_a3_verify_gate__binding.json) |
| คลิปพูดพร้อมซับและเสียงต้นฉบับ | PASS | [ภาพ](screenshots/origin_a3_speech__04_result_state.png) | [Request](api/origin_a3_speech/request.json) · [Response](api/origin_a3_speech/response.json) · [Timing](api/origin_a3_speech/timing.json) | [Binding](pairs/origin_a3_speech__binding.json) |
| คลิปตัวอย่างที่อ่าน QR ได้ถูกปฏิเสธ | PASS | [ภาพ](screenshots/origin_a3_qr__04_result_state.png) | [Request](api/origin_a3_qr/request.json) · [Response](api/origin_a3_qr/response.json) · [Timing](api/origin_a3_qr/timing.json) | [Binding](pairs/origin_a3_qr__binding.json) |
| เปิด app2.cutdee.com จากอินเทอร์เน็ต | BLOCKED / FAIL | [ภาพ](screenshots/public_https__01_open_page.png) | [Request](api/public_https/request.json) · [Response](api/public_https/response.json) · [Timing](api/public_https/timing.json) | [Binding](pairs/public_https__binding.json) |


- ไฟล์ Reels ทดสอบมีขนาด 1080×1920 H.264/AAC 5.6 วินาที ใช้ `h264_nvenc` SHA-256 ตรงกันระหว่างไฟล์ที่ Chrome บันทึก, API ดาวน์โหลด และใบตรวจของ worker ปกไทยปรากฏช่วงเปิดและหายหลัง intro [หลักฐานไฟล์](logs/origin_a3_reels_media.json) · [ผล Verify](api/origin_a3_reels/terminal_response.json)
- คลิปเสียงพูดสังเคราะห์ภาษาอังกฤษยาว 9.000 วินาที เหลือ 7.058 วินาที มีซับ 6 ช่วง ใช้ DeepFilterNet3 บน CPU และเรียก TTS 0 ครั้ง noise floor ของ fixture เท่ากันก่อนและหลังที่ -120 dBFS รอบนี้ยังไม่มีหลักฐานตรวจคำและเสียงภาษาไทยกับคลิปงานจริง [ผล Verify](api/origin_a3_speech/terminal_response.json) · [ไฟล์ที่ Chrome บันทึก](logs/origin_a3_speech_media.json)
- คลิปดำและคลิป QR สังเคราะห์ถูกปฏิเสธ การตรวจ QR ใช้ตัวอย่างเฟรม 2 ครั้งต่อวินาที ผู้ใช้อัปโหลดคลิปที่ปิด QR เบอร์โทรและโลโก้คู่แข่งแล้วตามกติกางาน [หลักฐานคลิปดำ](api/origin_a3_verify_gate/download_denied_response.json) · [หลักฐานคลิป QR](api/origin_a3_qr/terminal_response.json)

### ภาพต้นแบบเทียบกับหน้าจริง

| จุดตรวจ | หน้าจริงของ release r2 |
|---|---|
| การนำทาง | ชื่อ Studio และสี่ขั้นตอนปรากฏทั้งบนเดสก์ท็อปและมือถือ |
| เลือกวิดีโอ | พื้นที่ลากวางสีเขียวอ่อน มีปุ่มชัดเจนและข้อจำกัดที่ API ใช้จริง |
| ตั้งค่า | ซับกับปกเปิดปิดได้ เสียงจริงแสดงเป็นค่าของ workflow |
| ตัวอย่าง | วิดีโอแนวตั้งและภาพปกจากเฟรมต้นฉบับ |
| ตรวจและรับงาน | สรุปค่าและรายการงานอยู่ในหน้าเดียว เปิดและดาวน์โหลดได้หลัง Verify |
| มือถือ | แผงเรียงหนึ่งคอลัมน์ ปุ่มหลักอยู่ด้านล่าง และหน้ากว้างเท่ากับ viewport 390 พิกเซล |

[ภาพต้นแบบ](screenshots/design_concept.png) · [ตัวอย่างปก](screenshots/origin_a3_reels__preview_cover.png) · [หน้าผลคลิปพูด](screenshots/origin_a3_speech__05_audio_ready_or_error.png)

![หน้า Studio จาก Chrome ผ่าน SSH tunnel](screenshots/origin_a3_reels__01_open_page.png)

![ข้อผิดพลาดไฟล์ไม่รองรับบน 390×844](screenshots/origin_a3_invalid__04_result_state.png)

## DNS และ SSL

- DNS เวลา 14:19:10 ICT คืน `NXDOMAIN` จาก `bella.ns.cloudflare.com`, `oswald.ns.cloudflare.com`, `1.1.1.1` และ `8.8.8.8` Chrome รายงาน `ERR_NAME_NOT_RESOLVED` และคำขอ `/api/health` รายงาน `ENOTFOUND` ตรวจซ้ำเวลา 14:25:53 ICT ได้ผลเดียวกัน [DNS ดิบ](logs/dns_resolution.json) · [ตรวจซ้ำ](logs/dns_closeout.json) · [ภาพ Chrome](screenshots/public_https__01_open_page.png) · [API probe](api/public_https/response.json)
- คำขอ HTTP จากภายนอกที่ระบุ IP `110.164.203.216` กับ host `app2.cutdee.com` ได้ HTTP 200 ที่พาธ ACME พร้อมเนื้อหาตรงกับไฟล์ทดสอบ หน้า root คืน HTTP 503 ระหว่างรอ HTTPS โฮสต์ยังไม่มีใบรับรองของ app2 [HTTP probe](logs/acme_probe.log) · [Readback](logs/origin_readback.log)
- แก้ Nginx ร่วมสองจุด ย้ายไฟล์ stock `sites-enabled/default` ที่ประกาศ default ซ้ำไปยัง backup และถอด `default_server` ที่ซ้ำใน listener 443 ของ `sj88-v9-ip` โดยใช้ `server_name` IP เดิม `nginx -t` ผ่านและ reload โดย master PID 1864 เดิม ตรวจสองเส้นทางผ่าน HTTPS ก่อนและหลังได้ `voice5` HTTP 302 และ `vdotool` HTTP 502 ค่า 502 มีตั้งแต่ก่อนเปลี่ยน สำรองที่ `/opt/sj88-app2/backups/nginx-preflight-20261201_134514` [หลักฐาน Nginx](logs/nginx_stage.log)
- ต้องใช้สิทธิ์ DNS zone `cutdee.com` ใน Cloudflare เพื่อเพิ่ม `A app2 → 110.164.203.216` โหมด DNS only เมื่อชื่อ resolve แล้วจึงรัน Certbot HTTP-01 ติดตั้ง HTTPS vhost และ renewal hook แล้วทดสอบ UI+API ผ่านโดเมนสาธารณะ [Let’s Encrypt HTTP-01](https://letsencrypt.org/docs/challenge-types/#http-01-challenge)

## ประวัติแก้ไขและทดสอบซ้ำ

| รอบ | สาเหตุ | การแก้และผล | หลักฐาน |
|---|---|---|---|
| local_a1 | Chrome ลบ upload response จาก inspector cache | เก็บ receipt จาก XHR ด้วย request ID (1/3 ผ่าน) | [invalid](pairs/local_a1_invalid__binding.json) · [reels](pairs/local_a1_reels__binding.json) · [verify_gate](pairs/local_a1_verify_gate__binding.json) |
| local_a2 | ฟังก์ชัน JavaScript ที่เก็บ receipt ยังไม่ถูกเรียก | แก้การเรียกเมื่อเริ่มโหลดหน้า (0/3 ผ่าน) | [invalid](pairs/local_a2_invalid__binding.json) · [reels](pairs/local_a2_reels__binding.json) · [verify_gate](pairs/local_a2_verify_gate__binding.json) |
| local_a3 | ช่วงวิดีโอใช้ฟิลด์ผิด จึงเกิด KeyError: 'len' | ส่ง src/start/len ตามสัญญาของ render_cut (1/3 ผ่าน) | [invalid](pairs/local_a3_invalid__binding.json) · [reels](pairs/local_a3_reels__binding.json) · [verify_gate](pairs/local_a3_verify_gate__binding.json) |
| local_a4 | การวัดแสงนับพื้นที่ปกทึบรวมกับเฟรม | วัดแสงจากวิดีโอก่อนวางปกและตรวจภาพดำจากไฟล์สุดท้าย (1/3 ผ่าน) | [invalid](pairs/local_a4_invalid__binding.json) · [reels](pairs/local_a4_reels__binding.json) · [verify_gate](pairs/local_a4_verify_gate__binding.json) |
| local_a5 | request ID ของตัวทดสอบมี underscore API จึงสร้าง ID ใหม่ | ใช้ UUID ใน API ตรวจดาวน์โหลดทั้งสองทาง (1/3 ผ่าน) | [invalid](pairs/local_a5_invalid__binding.json) · [reels](pairs/local_a5_reels__binding.json) · [verify_gate](pairs/local_a5_verify_gate__binding.json) |
| local_a6 | รันจาก checkout แยกด้วยตัวจับหลักฐานที่แก้แล้ว | ครบสามเคส (3/3 ผ่าน) | [invalid](pairs/local_a6_invalid__binding.json) · [reels](pairs/local_a6_reels__binding.json) · [verify_gate](pairs/local_a6_verify_gate__binding.json) |
| origin_a1 | PyAV 19.0.2 ยกเลิก metadata_errors ที่ faster-whisper 1.2.1 ส่ง | กำหนด av==17.1.0 และออก release r2 (1/4 ผ่าน) | [invalid](pairs/origin_a1_invalid__binding.json) · [reels](pairs/origin_a1_reels__binding.json) · [speech](pairs/origin_a1_speech__binding.json) · [verify_gate](pairs/origin_a1_verify_gate__binding.json) |
| origin_a2 | DeepFilterNet3 เรียก torchaudio.compliance แต่ runtime ขาด TorchAudio | ติดตั้ง TorchAudio CPU 2.5.1 ให้ตรงกับ Torch และรัน inference ด้วยบัญชี service (3/4 ผ่าน) | [invalid](pairs/origin_a2_invalid__binding.json) · [reels](pairs/origin_a2_reels__binding.json) · [speech](pairs/origin_a2_speech__binding.json) · [verify_gate](pairs/origin_a2_verify_gate__binding.json) |
| origin_a3 | ทดสอบ release r2 บนเซิร์ฟเวอร์ผ่าน SSH tunnel พร้อมกรณี QR | ผ่านทั้งห้าเคส (5/5 ผ่าน) | [invalid](pairs/origin_a3_invalid__binding.json) · [qr](pairs/origin_a3_qr__binding.json) · [reels](pairs/origin_a3_reels__binding.json) · [speech](pairs/origin_a3_speech__binding.json) · [verify_gate](pairs/origin_a3_verify_gate__binding.json) |
| public_https | authoritative DNS สองเครื่องคืน NXDOMAIN | เพิ่ม A record แล้วออกใบรับรองและทดสอบผ่าน URL สาธารณะ (0/1 ผ่าน) | [https](pairs/public_https__binding.json) |


[รายละเอียด PyAV จาก faster-whisper](https://github.com/SYSTRAN/faster-whisper/issues/1589) · [Worker รอบแรก](logs/origin_a1_worker.log) · [Worker รอบตรวจเสียง](logs/origin_a2_worker.log)

## ไฟล์หลักฐาน

- บันทึกเริ่มงาน `20399` และระหว่างทำ `20400` และบันทึกปิดงาน `20401` สถานะ `blocked` ทั้งสองรายการเดิมได้รับการอัปเดตเป็น `blocked` แล้ว [หลักฐาน AI Full Dev](logs/tracker_closeout.json)
- [ผลสรุป JSON](summary.json) · [แผนทดสอบ JSON](test_matrix.json) · [ตรวจความครบของหลักฐาน](logs/artifact_audit.json) · [รายงาน Markdown](report.md)
