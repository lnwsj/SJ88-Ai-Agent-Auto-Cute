# สรุปการศึกษา SJ88-Ai-Agent-Auto-Cute

| ข้อมูลโครงการ | ค่าที่ใช้ในรายงาน |
| --- | --- |
| Project ID และชื่อ | SJ88-Ai-Agent-Auto-Cute |
| Repo Root | C:\Users\sj88888888\Documents\codex\SJ88-Ai-Agent-Auto-Cute |
| Branch และ revision ต้นทาง | refactor/max-400-lines-per-file · 06f655a01049960aa21aaae6a0d2d1779c60cb73 |
| Environment | Windows local · Python 3.11.9 · FFmpeg จาก AutoPicToVDO · NVIDIA GeForce RTX 4060 |
| เวอร์ชันจาก source | README ใช้ชื่อ v6 Viral Edition · MCP ประกาศ 5.0.0 และโปรโตคอล 2024-11-05 |
| App และ API entrypoints | CLI ที่ scripts/autocute.py · MCP ที่ scripts/mcp_server.py ผ่าน stdio · WebApp ฉบับ local ที่ http://127.0.0.1:8888 และ /openapi.json |
| Project Rules | [AGENTS.md](../AGENTS.md) |
| Notion ที่ใช้เป็นแบบบันทึก | [Second Brain Operating Rules](https://www.notion.so/3435a17a475f818bae05c4dca1bb6aba) |
| Last Updated | 2026-12-01 · Asia/Bangkok |

## ข้อสรุป

โปรแกรมเป็นชุดเครื่องมือตัดต่อคลิปสั้นที่รันบนเครื่อง ตัวตัดภาพ เสียง ซับ ปก และตัวตรวจอยู่ใน Python กับ FFmpeg ส่วน CLI และ MCP เรียกใช้แกนร่วมกัน ขั้นตอนมาตรฐานให้ผู้ทำงานอ่านเฟรม เขียนเนื้อหา แล้วส่งบทที่ผ่านตัวตรวจไปยัง Google TTS เฉพาะตอนต้องสร้างเสียงใหม่ [README](../README.md) · [Workflow TTS-only](WORKFLOW_TTS_ONLY.md) · [แกนเรนเดอร์](../src/sj88_autocute/pipeline/render.py)

Git revision ที่ศึกษาไม่มี `WebApp/` ตัว UI และ API HTTP ที่พบอยู่ในไฟล์ local 9 ไฟล์ ร่วมกับชุดทดสอบ local 1 ไฟล์ เอกสารนี้บันทึก contract ของทั้งสองส่วนตาม snapshot และระบุผลตรวจ runtime ในรายงาน [Snapshot และ SHA-256](reports/program_study_20261201_120918/logs/source_snapshot.json) · [รายงาน HTML](reports/program_study_20261201_120918/report.html)

## แผนผังการทำงาน

```mermaid
flowchart TD
    A["วิดีโอจาก input/"] --> B["สกัดเฟรม อ่านฉลาก และเขียน content.json"]
    B --> C["tts_only_check ตรวจวลี ความยาว และข้อความโฆษณา"]
    C --> D["tts_only_render สร้าง draft และล็อกการใช้ Gemini"]
    D --> E["CLI render และ AutoCuteConfig"]
    M["MCP stdio tools/call"] --> E
    E --> F["วางช็อตและเลือกแขนงเสียง"]
    F --> G["FFmpeg ตัดและประกอบเสียง"]
    G --> H["ซับ ปก Callout FX และ CTA"]
    H --> I["Manifest และ export matrix"]
    I --> J["Verify ภาพ เสียง ซับ และ QR audit เมื่อมี QR"]
    J --> K["Reels ที่ตรวจแล้วไป output/Real/"]
```

MCP เรียกแกนเรนเดอร์ผ่านเครื่องมือที่รับพารามิเตอร์ของตัวเอง ส่วนเส้นทาง TTS-only ใช้ driver เฉพาะเพื่อบังคับให้ translation, การเตรียม draft และการจัดวลีเกิดในเครื่อง [MCP dispatch](../src/sj88_autocute/mcp/dispatch.py) · [TTS-only driver](../.agents/skills/sj88-auto-cute/scripts/tts_only_render.py)

## จุดเข้าโปรแกรมและ contract

| ทางเข้าหรือกลุ่มงาน | สิ่งที่ source ทำ |
| --- | --- |
| CLI | `scripts/autocute.py` โหลด package จาก `src` และส่งให้ parser กับ handlers บรรทัดคำสั่งที่ละเว้นชื่อคำสั่งใช้ `render` |
| ตรวจเครื่องและตรวจงาน | `doctor` ตรวจเครื่องมือ แพ็กเกจ ฟอนต์ GPU แคช และสล็อตคีย์ ส่วน `verify` ตรวจจากไฟล์และข้อมูลงาน |
| เตรียมงาน | `draft` สร้างข้อมูลจากภาพเมื่อเปิดใช้ flow แบบ Gemini Vision และ `compliance` ตรวจข้อความตามโปรไฟล์ |
| สร้างและแก้คลิป | `render` ตัดต่อและ export ส่วน `restyle` ใช้ cache เพื่อเปลี่ยนภาพทับ และ `patch` เลือกเส้นทางตามสิ่งที่แก้ |
| เสียง ภาษา และคลิปยาว | `audition`, `translate`, `clip-highlights` ใช้สำหรับลองเสียง แปล/พากย์ และคัดช่วงไฮไลต์ |
| งานต่อเนื่อง | `batch` อ่าน CSV/JSON และเก็บสถานะด้วย fingerprint ส่วน `watch` ตรวจโฟลเดอร์แล้วส่งงานเข้า pipeline |
| MCP | JSON-RPC 2.0 ทีละบรรทัดบน stdin/stdout รับ `initialize`, `tools/list` และ `tools/call` คืนค่า `id` ของคำขอ ส่วนผลเครื่องมืออยู่ใน `content[].text` |

[CLI parser และรายการ 12 คำสั่ง](../src/sj88_autocute/cli/parser.py) · [CLI dispatch](../src/sj88_autocute/cli/main.py) · [MCP server](../src/sj88_autocute/mcp/server.py) · [MCP tool schemas](../src/sj88_autocute/mcp/tools.py)

MCP มี 9 tools ได้แก่ `autocute_doctor`, `autocute_list_catalog`, `autocute_compliance_check`, `autocute_audition`, `autocute_draft`, `autocute_render`, `autocute_patch`, `autocute_translate`, `autocute_clip_highlights` การตรวจ stdio รอบนี้เรียก handshake, รายการเครื่องมือ และ compliance แบบ offline [MCP Guide](MCP_AND_AGENT_GUIDE.md) · [stdio transcript](reports/program_study_20261201_120918/logs/mcp_stdio.log)

## ส่วนประกอบของแกนโปรแกรม

| ส่วน | หน้าที่และจุดตามรอย |
| --- | --- |
| Config และ preset | อ่านค่าจาก CLI/preset และตั้งต้นจาก `AutoCuteConfig` ตัว config ดูแลการอ่าน dotenv, จัดสล็อตคีย์, หา FFmpeg และฟอนต์ไทย [settings.py](../src/sj88_autocute/pipeline/settings.py) · [config.py](../src/sj88_autocute/config.py) |
| เตรียมวิดีโอ | ตรวจ input, เลือก aspect/safe-zone, วิเคราะห์ช็อตและวาง cut plan ก่อนจัดการ motion, crop, transition และ exposure บนเฟรม [video_job.py](../src/sj88_autocute/pipeline/video_job.py) · [media](../src/sj88_autocute/media) · [shot_scorer.py](../src/sj88_autocute/shot_scorer.py) |
| เสียงพากย์ AI | เตรียม draft/บท, ทำ normalization สำหรับการอ่าน, สร้างหรือนำเสียงกลับมาใช้, ปรับ pacing, master และ mux [branch_dub.py](../src/sj88_autocute/pipeline/branch_dub.py) · [google_tts_38.py](../src/sj88_autocute/google_tts_38.py) |
| เสียงที่มีอยู่ | แยกแขนงเสียงจากคลิปต้นฉบับและเสียงพากย์จากไฟล์ เสียงต้นฉบับแบบพูดเองวาง timeline หลังตัดช่วงเงียบก่อนจัดซับ [branches.py](../src/sj88_autocute/pipeline/branches.py) · [audio_dsp](../src/sj88_autocute/audio_dsp) |
| ปกและพื้นที่ปลอดภัย | เลือก layout ตาม face/product ROI สร้างกราฟิกและ motion ใน ASS พร้อมเลเยอร์ซับ ปก ป้าย และเอฟเฟกต์ [cover](../src/sj88_autocute/cover) · [burn.py](../src/sj88_autocute/pipeline/burn.py) |
| ซับและภาษา | แยกบทที่แสดงกับบทที่อ่าน จัดวลีด้วยตัวตัดคำไทย และใช้ word anchors กับกำหนดเวลา ASS/SRT [thai_normalizer.py](../src/sj88_autocute/thai_normalizer.py) · [subtitles](../src/sj88_autocute/subtitles) |
| ผลผลิตและ QA | Burn ภาพทับ ตรวจเสียง/ซับ/ปก สร้าง thumbnail, QA sheet, timeline, manifest และ matrix แยกตามแพลตฟอร์ม [finalize.py](../src/sj88_autocute/pipeline/finalize.py) · [matrix.py](../src/sj88_autocute/pipeline/matrix.py) · [qa_verify.py](../src/sj88_autocute/qa_verify.py) |
| งานเฉพาะทาง | สายรูปนิ่งสร้าง Photo-to-Reel สายคลิปยาวคัดไฮไลต์ สายแปลใช้ transcript และ pipeline แปล/พากย์ [photo.py](../src/sj88_autocute/pipeline/photo.py) · [highlights.py](../src/sj88_autocute/highlights.py) · [translate.py](../src/sj88_autocute/pipeline/translate.py) |

`run_autocute` แตกสาย Photo-to-Reel เมื่อมีแต่ภาพนิ่ง สำหรับวิดีโอจะวนทีละ output และเลือก `original`, `voice_file` หรือ `ai_dub` ก่อนเข้าส่วนออกไฟล์ร่วมกัน branch catalog และชื่อเวอร์ชันใน help/README แตกต่างกันตามส่วนของโปรแกรม จึงใช้ revision เป็นตัวอ้างอิงการตรวจ [render.py](../src/sj88_autocute/pipeline/render.py) · [Architecture](ARCHITECTURE.md)

## ข้อมูลและขั้นตอน TTS-only

1. ใช้ `tts_only_frames.py` สกัด contact sheet และเฟรมเปิด อ่านฉลากและวาง `product_boxes` จากภาพจริง บันทึกพิกัดแบบ 0–1
2. เขียน `output/<batch>/content.json` ให้มี `common_args`, `pronunciation`, `extra_tokens` และ `clips` ที่อ้างตาม stem แต่ละคลิปมี `phrases` คู่ไทย–อังกฤษ ปก callout พิกัดสินค้า และ social pack ส่วน `sfx`, `fx`, `censor` เป็นข้อมูลเพิ่มเติม
3. `tts_only_check.py` ตรวจ schema, วลี 2–3 คำ, คำเชื่อม, การตัดคิว, ความยาวบทกับเวลา, เวลา callout และข้อความตาม compliance profile ใช้ค่า `hard problems=0` เป็นเงื่อนไขก่อนการสร้างเสียง
4. `tts_only_render.py` แปลง content เป็น draft และเรียก `render --from-draft` ตัว driver ปิด Gemini text endpoints และติดตั้ง translation จากวลีที่ให้มา ช่วง dry-run ใช้ WAV ตัวอย่าง ส่วนงานสร้างเสียงใช้ `gemini-3.8-flash-tts` ผ่าน Interactions API
5. `tts_only_verify.py` ตรวจทุก export และบันทึกภาพจังหวะสำคัญกับซับ เลือก `--asr` เมื่อตรวจคำที่ได้ยินและ sync ของเสียงจริง คลิปที่มี QR ใช้ `tts_only_qr_audit.py` และตรวจภาพ coverage ก่อนส่งออก
6. ส่งไฟล์ `*_reels.mp4` ที่ผ่านเกณฑ์เข้า `output/Real/<NNNNN>/` และใช้ manifest/รายงานเพื่อตรวจกลับถึงผลของแต่ละ export

[Workflow และตัวอย่างคำสั่ง](WORKFLOW_TTS_ONLY.md) · [ตัวอย่าง content schema](../.agents/skills/sj88-auto-cute/references/tts_only_example.content.json) · [ตัวตรวจ offline](../.agents/skills/sj88-auto-cute/scripts/tts_only_check.py) · [ตัวตรวจผลลัพธ์](../.agents/skills/sj88-auto-cute/scripts/tts_only_verify.py)

### เสียงพูดเดิม ฟุตเทจ 4K และการเซนเซอร์

- คลิปผู้พูดใช้ `"audio": "speech"` สายงานอ่าน Silero VAD หรือ fallback แบบ energy เพื่อตัด dead air และ map เวลาระหว่าง source กับ output ใช้ Whisper anchors จับคิววลี และใช้ DeepFilterNet3 หรือ fallback FFmpeg `afftdn` ตามเครื่องมือที่ติดตั้ง กฎส่งมอบคลิปพูดกำหนด DeepFilterNet3 และตรวจ `speech-track sync` ไม่เกิน 1.0 วินาที [speech.py](../src/sj88_autocute/audio_dsp/speech.py) · [denoise.py](../src/sj88_autocute/audio_dsp/denoise.py) · [word_align.py](../src/sj88_autocute/subtitles/word_align.py)
- ฟุตเทจ 4K ตามกฎงานใช้ `--zoom-max 1.9 --exposure auto` พร้อมตรวจความสว่างของไฟล์ส่งออก ค่า CLI เปล่าคือ zoom max 1.26 และ exposure off ส่วนผู้พูดใช้ปกด้านล่างและตรวจภาพที่ 0.3/1.2 วินาที [CLI parser](../src/sj88_autocute/cli/parser.py) · [Exposure](../src/sj88_autocute/media/exposure.py) · [Workflow 4K](WORKFLOW_TTS_ONLY.md#153-กลไก-ซูม-4k-ปรับแสง-และสติ๊กเกอร์เซนเซอร์)
- เซนเซอร์แบบเดิมเอา seed ที่บันทึกจากเฟรมไป track แล้ว map ตาม crop และ timeline ของช็อตก่อนสร้างเลเยอร์ทับ ใน working copy มีการทดลอง overlay แว่นขยายและแก้การวัดแสงให้ดูเฟรมของคลิปและตัดช่วง end-card ออกจากการวัดผล ฟีเจอร์ฉบับทดลองมีหลักฐาน source diff และชุดทดสอบ local [censor.py](../src/sj88_autocute/cover/censor.py) · [source snapshot](reports/program_study_20261201_120918/logs/source_snapshot.json)

### Cache และการตรวจส่งมอบ

| สิ่งที่จะเปลี่ยน | ทางเข้าที่เกี่ยวข้อง | ไฟล์หลัก |
| --- | --- | --- |
| เฉพาะปก ซับ โลโก้ และองค์ประกอบทับภาพ | `restyle` หรือ overlay-only `patch` | `.cache/<stem>/state.json`, `muxed.mp4`, cue/ASS |
| เปลี่ยนบทหรือเสียงและคง cut plan เดิม | `patch` สายเสียง หรือ TTS-only render ตามเงื่อนไข | `cut_base.mp4`, voice WAV, metadata |
| เรนเดอร์ซ้ำด้วยบทและรูปแบบเสียงเดิม | `tts_only_render.py --reuse-voice` ตรวจบทและ metadata ก่อนใช้เสียงเดิม | `voice_raw.wav`, `tts_take.json` หรือ `state.json` |
| เปลี่ยนช็อตหรือ input | `render` ประกอบสื่อใหม่ | `content.json`/draft, input, preset, manifest |
| ตัดสินคุณภาพ | ดู `outputs[i].qa` ของทุก platform และผล verifier แยกกัน | `manifest.json`, `*_qa_sheet.jpg`, `*_moments.jpg`, `*_sub_sync.jpg` |

`--reuse-voice` ตรวจความเข้ากันได้ของ take และสามารถกลับไปสร้าง TTS เมื่อไม่มี cache ที่ใช้ได้ `--dry-voice` เป็นเส้นทางซ้อมที่ป้อน WAV เข้า driver โดยตรง `render_done` ใช้ manifest เพื่อตัดสินข้ามงานที่เสร็จแล้ว ส่วน take journal ช่วยเมื่อได้เสียงมาแล้วแต่เรนเดอร์ล้ม [cache และ take journal](../.agents/skills/sj88-auto-cute/scripts/tts_only_render.py) · [restyle.py](../src/sj88_autocute/pipeline/restyle.py) · [patch.py](../src/sj88_autocute/pipeline/patch.py)

ตัวตรวจ core ประเมินความดัง clipping ซับ ข้อความ และหลักฐานว่าปกถูก burn ตัวตรวจ workflow เพิ่ม cue count เทียบกับ content, bilingual, exposure และภาพ QA การตรวจคุณภาพการพูดจริงต้องใช้ take และผล ASR จริง ส่วนการตรวจ QR ต้องใช้คลิปที่มี QR และ seed ของเฟรมนั้น [qa_verify.py](../src/sj88_autocute/qa_verify.py) · [ตัวตรวจ workflow](../.agents/skills/sj88-auto-cute/scripts/tts_only_verify.py)

## WebApp บนเครื่องที่พบใน working copy

ตัวแอปใช้ FastAPI กับ Uvicorn และหน้า HTML/CSS/JavaScript ใน `WebApp/static/` หน้า Studio ปัจจุบันมีตัวเลือกไฟล์ โหมดซ้อมหรือ TTS สถานะงาน Gallery และตัวจัดการคีย์ การรันอยู่ใน localhost และเขียนไฟล์ใต้ root ของสำเนาที่เปิด ข้อมูล jobs อยู่ใน dictionary ของโปรเซส ส่วน config, cache และผลลัพธ์เก็บลงไฟล์ Runtime ต้องมีแพ็กเกจ FastAPI, Uvicorn และ python-multipart เพิ่มจาก requirements ของ CLI [ซอร์สที่ระบุใน snapshot](reports/program_study_20261201_120918/logs/source_snapshot.json)

| กลุ่ม API | Contract ตาม working copy |
| --- | --- |
| `GET /`, `/static/*`, `/openapi.json` | หน้า Studio, UI assets และ OpenAPI ของ FastAPI |
| `/api/catalog`, `/api/doctor`, `/api/keys` | catalog, readiness และสล็อตคีย์ มี endpoint แยกสำหรับบันทึกและ ping |
| `/api/inputs*`, `/api/batches`, `/api/batch/{batch_name}` | รายการและอัปโหลด input, อ่าน/แก้ `content.json` และสถานะ export |
| `POST /api/phrase/analyze`, `/api/check`, `/api/frames/extract`, `/api/cover/preview` | วิเคราะห์วลี ตรวจ offline สกัดภาพ และพรีวิวปก |
| `POST /api/autopilot/upload-and-run` | รับ multipart และสร้างงานจาก `files` หรือ `existing_inputs` พร้อม `mode`, `product_hint`, `auto_qr` |
| `/api/jobs/start`, `GET /api/jobs/{job_id}?since=…` | เริ่มงานย่อยและอ่านสถานะ/log ตาม cursor |
| `/api/autopilot/restyle-zero-api`, `/api/deliver`, `/media/*` | เปลี่ยนชุดสไตล์ ส่งมอบ Reels และอ่านไฟล์สื่อรวมถึง HTTP Range |

### ข้อค้นพบและสถานะ

| ข้อค้นพบ | ผลและหลักฐาน |
| --- | --- |
| CLI help เกิด exception เมื่อ argparse ขยายเครื่องหมาย `%` | แก้ด้วย `%%` ใน help ของ `--progress-bar` แล้วรัน CLI เดิมจากหน้า browser ตรวจหลักฐานอีกครั้ง [ผลก่อนแก้](reports/program_study_20261201_120918/pairs/cli_help_head__binding.json) · [ผลหลังแก้](reports/program_study_20261201_120918/pairs/cli_help_fixed__binding.json) |
| Auto-Pilot จัดส่งแม้ verifier คืนความล้มเหลว | รอบซ้อมได้ความสว่างเฉลี่ย 109 เทียบเป้า 132 และ verifier ขึ้น `RESULT: FAIL` แต่ WebApp บันทึก job ว่า `completed` และคัดลอก Reels ไป `output/Real/` สาเหตุอยู่ที่ `WebApp/app.py` ซึ่งไม่อ่าน exit code ขั้น Verify เมื่อใช้ exit code เป็น gate ในสำเนาแยก งานขึ้น `failed` และไม่มีไฟล์ส่งมอบ [ผลฉบับเดิม](reports/program_study_20261201_120918/pairs/a2_dry_render__binding.json) · [ผลทดสอบ gate](reports/program_study_20261201_120918/pairs/a4_verify_failure_guard__binding.json) |
| Auto-Pilot เลือกบทจาก template และชุดวลีตามความยาว | ตรวจบทจาก template ที่ผูกกับชื่อไฟล์หรือคลังวลีใน `WebApp/autopilot.py` ประกอบกับ `product_hint` คำอ้างอิงสินค้าในงานจริงต้องอ่านฉลากและเฟรมตาม flow มาตรฐาน [Workflow TTS-only](WORKFLOW_TTS_ONLY.md) |
| ปุ่ม restyle ที่เขียนว่า 0 API ใช้ job โหมด `tts` | Source ของ `api_autopilot_restyle_zero_api` ส่งเข้า worker ด้วย `mode="tts"` ขณะที่ worker ส่ง `--reuse-voice` ต่อ หาก take เดิมใช้ไม่ได้ driver มีทางสร้าง TTS ใหม่ [เงื่อนไขนำเสียงกลับมาใช้](../.agents/skills/sj88-auto-cute/scripts/tts_only_render.py) |
| คู่มือ WebApp และหน้า Studio แสดงความสามารถต่างกัน | Backend มี API เปิดสำหรับเครื่องมือตรวจวลี ตีกรอบ และพรีวิว แต่หน้า Studio snapshot ใช้ Auto-Pilot และ Gallery เป็นหลัก โดย `triggerLivePhraseAnalysis` เป็นฟังก์ชันว่าง และ worker Auto-Pilot ไม่มีขั้นเรียก QR audit อิสระ [inventory ของ WebApp](reports/program_study_20261201_120918/logs/source_snapshot.json) |

Gallery ใช้ QA จาก manifest เพื่อแสดงป้ายพร้อมโพสต์ การเชื่อมสถานะ Gallery และการส่งมอบกับผล verifier ยังเป็นงานเปิดสำหรับ WebApp ฉบับ local [ภาพหลัง Verify ล้มเหลว](reports/program_study_20261201_120918/screenshots/a2_dry_render__05_audio_ready_or_error.png) · [diff ของการทดลองแก้ worker](reports/program_study_20261201_120918/logs/webapp_verify_guard_trial.log)

## เปิดอ่านและตรวจบนเครื่อง

```powershell
py -3.11 scripts/autocute.py --help
py -3.11 scripts/autocute.py doctor
py -3.11 -m pytest -q -ra
```

`doctor` รอบนี้พบ FFmpeg/NVENC, CUDA, cache ของ Whisper และฟอนต์ Bai Jamjuree ผล readiness เป็น false ตามการตั้งสำเนาทดสอบที่มีคีย์ 0 สล็อต การตรวจเครื่องไม่ ping API [doctor log](reports/program_study_20261201_120918/logs/doctor_offline.log)

รายงานของวันที่ 2026-12-01 รวมภาพหน้าจอ browser, request/response/timing, SHA-256 ของข้อความ, binding แต่ละ testcase, ผล pytest และประวัติ FAIL → ทดลองแก้ → ทดสอบซ้ำ [รายงาน HTML](reports/program_study_20261201_120918/report.html) · [test matrix](reports/program_study_20261201_120918/test_matrix.json)
