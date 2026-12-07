# ศึกษาเชิงลึก: SJ88-Ai-Agent-Auto-Cute

## ข้อมูลระบุตัวตนและขอบเขต

| ฟิลด์ | ค่า |
|---|---|
| Project name | SJ88-Ai-Agent-Auto-Cute |
| Project ID | ไม่พบ mapping ใน Notion ที่ยืนยันว่าเป็น repo นี้ จึงไม่เดา |
| Repository | https://github.com/lnwsj/SJ88-Ai-Agent-Auto-Cute |
| Repo root ที่ clone | D:\codex\SJ88-Ai-Agent-Auto-Cute |
| เวลา snapshot | 2026-12-07, Asia/Bangkok |
| Branch หลัก | main |
| Commit หลัก | 7679c91567c1c1b04783666d25a42e956d86ffa8 |
| Branch ที่เทียบเพิ่ม | refactor/max-400-lines-per-file |
| Commit branch ที่เทียบ | 8448d042b45ea52c9b65e33738ba0b81e9464927 |
| วิธีศึกษา | อ่านเอกสารและ source ใน Git tree ทั้งสอง branch, ตรวจ GitHub UI กับ GitHub REST API แบบจับคู่ และตรวจ artifact |

Clone ใหม่อยู่ที่ path ข้างต้น และ checkout branch main ตรงกับ origin/main ณ เวลาศึกษา ไม่มีการแก้ source code หรือรัน pytest/render ในงานนี้ รายงานนี้เป็นผล static study; ไม่ใช่ผลรับรอง runtime หรือคุณภาพคลิป

ใช้ Notion knowledge-capture skill และอ่านรูปแบบบันทึกในหน้า [Second Brain Operating Rules](https://www.notion.so/3435a17a475f818bae05c4dca1bb6aba) ที่ผู้ใช้ระบุ โดยยึดหัวข้อระบุตัวตน, ขอบเขต, หลักฐาน, ผลตรวจ, ประเด็นค้าง และแผนแก้ไข ไม่แก้หน้า Notion ดังกล่าว

## ข้อสรุปสำคัญ

1. GitHub default branch ปัจจุบันคือ main ที่ commit 7679c91. นี่คือรุ่น CLI/MCP Python ที่มีคู่มือ reliability ชุดใหม่ใน commit ล่าสุด ณ snapshot นี้
2. branch refactor/max-400-lines-per-file เป็นสายงานที่แยกต่างหากและ diverge จาก main (main มี 12 commits ที่ branch นี้ไม่มี; branch นี้มี 13 commits ที่ main ไม่มี). มี WebApp, app2, Chat Reels skill, distribution files และชุดเอกสาร/ทดสอบที่ main ไม่มี การศึกษา branch นี้จึงไม่ควรถูกตีความว่าเป็นสิ่งที่อยู่ใน main
3. พบข้อบกพร่องเชิง source ที่มีผลต่อการส่งงานใน WebApp branch: คำสั่ง post-render verifier ถูกเรียก แต่ return code ไม่ถูกตรวจ ก่อนเริ่ม copy ไฟล์ไป output/Real และปิด job เป็น completed/exit_code 0. หลักฐานอยู่ใน WebApp/app.py บรรทัด 1403–1454 ของ commit branch 8448d04. ยังไม่ได้รันทดสอบ runtime
4. ใน main, batch fingerprint ใช้ชื่อไฟล์, ขนาด และ mtime แบบจำนวนเต็ม ก่อนทำ SHA-256 ของ payload; ไม่ได้ hash bytes ของไฟล์ต้นฉบับ. แต่ README อธิบาย checkpoint resume ว่าใช้ SHA256. หากแทนเนื้อหาโดยคงชื่อ/ขนาด/mtime เดิม ระบบอาจ reuse checkpoint เก่าได้. เป็นความเสี่ยงจาก static source ไม่ใช่เหตุการณ์ runtime ที่ยืนยันแล้ว
5. ทำการตรวจ repo identity แบบ paired evidence สำเร็จ: GitHub UI แสดง commit สั้น 7679c91; GitHub API และ clone ในเครื่องตรงกันที่ SHA เต็ม 7679c91567c1c1b04783666d25a42e956d86ffa8. ไม่มี product feature testcase หรือ UI/API runtime acceptance ในรอบนี้

## ภาพรวมโครงสร้างและผลิตภัณฑ์

### main: CLI และ MCP studio

main มี 62 tracked paths และ source Python 29 โมดูลใน src/sj88_autocute. Python รวม scripts และ tests จำนวน 40 ไฟล์; tests 5 ไฟล์ มี test_ function 41 รายการจากการนับ source โดยไม่ได้ execute.

เป้าหมายผลิตภัณฑ์คือสร้าง short-form product video/Reels จากวิดีโอหรือภาพสินค้า พร้อมบทพูดไทย, เสียงพากย์, subtitle, cover/callout, CTA, compliance checks และแพ็กผลลัพธ์สำหรับ QA/เผยแพร่. README ระบุ 12 CLI subcommands และ MCP server แบบ JSON-RPC 2.0 ผ่าน stdio ที่มี 9 tools.

เอกสารหลักที่อยู่ใน main:

- README.md: ภาพรวม, pipeline, installation, คำสั่ง, recipes และข้อกำหนดระบบ
- AGENTS.md: แนวทางใช้งาน agent, secrets, QA, preset, cache และ public imports
- docs/ARCHITECTURE.md: โครงสร้างโมดูลและเส้นทางประมวลผล
- docs/RELIABILITY_AND_PLATFORM_UPGRADES.md: reliability upgrades 10 ข้อ
- docs/CLI_REFERENCE.md: CLI และ schema/flags
- docs/MCP_AND_AGENT_GUIDE.md: MCP tools และ agent workflows
- docs/PRODUCTION_PLAYBOOK.md: production recipes และ QA
- docs/TROUBLESHOOTING.md: เกณฑ์ QA และแนวทางแก้ปัญหา

เส้นทางประมวลผลตามเอกสารและ source:

1. รับ input เป็นคลิป, ภาพสินค้า, batch CSV/JSON หรือวิดีโอยาว และอ่าน config/preset
2. ตรวจไฟล์/สภาพแวดล้อม, ดึงเฟรมและให้คะแนน shot; ใช้ Gemini Vision/OCR และ logic เขียนบท/วาง callout เมื่อ workflow ต้องใช้
3. ตรวจข้อกำหนด commerce/compliance และปรับข้อความไทย โดยแยกข้อความที่แสดงจากข้อความอ่าน TTS
4. สร้างหรือ reuse เสียงด้วย Gemini TTS; ประมวลผลเสียง, alignment/subtitle และ optional translation
5. ใช้ FFmpeg วางภาพ/ข้อความ/animation/audio, รีเฟรมและ encode โดยเลือก NVENC หรือ fallback x264
6. ทำ QA, สร้าง manifest/timeline/QA sheet, HTML gallery และ ZIP ตาม workflow

ขอบเขตโมดูลที่ตรวจพบ:

| กลุ่ม | โมดูล | บทบาทตามชื่อ/เอกสาร/source |
|---|---|---|
| Orchestration | pipeline.py, pipeline_ops.py, iterate.py, factory.py | public workflow facade, render, restyle/patch, batch/watch |
| Config/contracts | config.py, config_model.py, contracts.py | โหลดและตรวจ preset/config, key ring, schema contracts |
| Vision/text | vision_script.py, spoken_hook.py, thai_normalizer.py, compliance.py, translator.py | วิเคราะห์สินค้า/เขียนบท, hook, normalization, compliance, translation |
| Media/graphics | media.py, cover.py, overlay_burn.py, text_anim.py, photo_reel.py, shot_scorer.py | extraction, cover, overlays, motion, photo reel และ shot scoring |
| Audio/speech | google_tts_38.py, audio_dsp.py, subtitles.py, voice_lab.py | TTS, mastering, subtitle/Whisper และ voice audition |
| QA/operations | qa_verify.py, batch_report.py, timeline.py, agent_ops.py, platform_safe.py, logging_util.py, highlights.py | QA, reports, timeline, safe paths/usage ledger, portability, logs และ highlight clipping |

### การติดตั้งและ dependency

เอกสารระบุ Python 3.11+, FFmpeg/FFprobe, ฟอนต์ที่รองรับภาษาไทย และ Google API keys ใน .env ที่ถูก ignore; GPU NVIDIA/CUDA เป็นตัวเลือกเพื่อเร่ง Whisper/NVENC และมี fallback ตามที่เอกสารอธิบาย. requirements.txt เป็น dependency manifest หลักที่เห็นใน root. ไม่พบ pyproject.toml, setup.py, Dockerfile, Makefile หรือ GitHub Actions workflow ใน tree ของ main.

ค่าใช้จ่าย/เครือข่ายสำคัญ: Vision และ TTS เรียกบริการ Google เมื่อ workflow ต้องใช้; restyle/patch บาง tier มีการ reuse cache เพื่อลดการเรียก API; batch/watch ช่วยทำงานหลาย input. แผนใช้งานจริงควรแยกการทำงาน local/mock ออกจากการทดสอบ API ที่มีค่าใช้จ่าย และเก็บ API key เฉพาะใน local .env ตาม AGENTS.md.

### reliability ที่ main ระบุ

- ตรวจ sanitize path และ resolve output ให้อยู่ใต้ working directory ที่กำหนด
- ApiKeyRing มี cooldown/failover และรองรับ Retry-After/sticky success ตามเอกสาร
- ดึงเฟรม/สร้าง TTS แบบ parallel ในบางขั้น
- warm Whisper และมี AUTOCUTE_SKIP_WHISPER_WARM=1 สำหรับ pytest
- ตรวจ enum ของ preset ก่อนเริ่มงาน เพื่อไม่เสีย API กับ config ที่ผิด
- ใช้ TypedDict/schema validators กับ Vision, cache, manifest และ timeline
- usage/cost ledger, doctor command และ batch resume/checkpoint
- แยก pipeline เป็น facade กับ modules ภายใน เพื่อคง public import เดิม

สิ่งเหล่านี้เป็นคำอธิบายจาก repo; รอบนี้ไม่ได้ทดสอบพฤติกรรมจริงหรือ credentials.

## เปรียบเทียบ branches

| ตัวชี้วัด | main | refactor/max-400-lines-per-file |
|---|---:|---:|
| Commit | 7679c91567c1c1b04783666d25a42e956d86ffa8 | 8448d042b45ea52c9b65e33738ba0b81e9464927 |
| Tracked paths | 62 | 4,301 |
| Python files ทั้ง tree | 40 | 171 |
| Test files | 5 | 18 |
| test_ function definitions ที่นับได้จาก source | 41 | 122 |
| Runtime/UI status ใน branch | CLI/MCP | มี WebApp และ app2 เพิ่ม |

ผล git diff แบบ three-dot: เพิ่ม 4,262 paths, ลบ 7, แก้ 17, rename ที่รายงานโดย Git 0. การเปลี่ยนแปลงกระจุกใน docs (4,105 paths), src (84), .agents (25), app2 (24), tests (19), distribution (12), WebApp (9), scripts (4) และ root (4). Branch diverge จาก common history โดย main ahead 12 และ branch นี้ ahead 13 commits.

### สิ่งที่เพิ่มใน branch ที่เทียบ

- WebApp: FastAPI studio มี static UI และ REST routes สำหรับ catalog, doctor, keys, inputs/batches/jobs, phrase analysis, checks, frame/cover preview, autopilot, restyle และ delivery. job runner ใน app.py ใช้ in-process dictionary และ daemon threads ตาม source ที่เห็น
- app2: FastAPI workflow อีกชุดสำหรับ upload, queue/job, draft review, preview, retry และ media/cover; มี SQLite store/worker และ systemd/nginx deployment files. เป็นอีก architecture แยกจาก WebApp และจาก main CLI
- .agents/skills/sj88-chat-reels: workflow สร้าง batch, voice take, delivery verification และ SHA binding
- scripts/tests สำหรับ TTS-only, 4K toolkit, denoise และ motion upgrades
- distribution/media/documentation ที่เพิ่มจาก main

ห้ามสรุปว่า WebApp/app2 เป็น production ที่พร้อมใช้จากการมี source/config เท่านั้น; รอบนี้ไม่ได้ build, deploy, run server หรือทดสอบ browser/API ของแอปเหล่านั้น.

## ข้อค้นพบและ RCA

### R1 — post-render QA failure ไม่กั้นการส่งไฟล์ใน WebApp branch

- ประเภท: code / correctness
- ความรุนแรงเชิงความเสี่ยง: สูงสำหรับการรับรองไฟล์อัตโนมัติ
- ความมั่นใจ: ยืนยันจาก static source; ยังไม่ยืนยัน runtime
- หลักฐาน: [WebApp/app.py ที่ commit 8448d04 บรรทัด 1346–1454](https://github.com/lnwsj/SJ88-Ai-Agent-Auto-Cute/blob/8448d042b45ea52c9b65e33738ba0b81e9464927/WebApp/app.py#L1346-L1454) แสดงว่า _run_cmd คืน process return code; Step 1 และ Step 2 ตรวจ code != 0 แล้ว raise ที่บรรทัด 1371–1401. Step 3 เรียก tts_only_verify.py ที่ 1403–1418 แต่ไม่เก็บ/ตรวจค่าที่คืน. Step 4 เริ่ม delivery ที่ 1420, copy MP4 ที่ 1431–1447 และกำหนด exit_code=0/status=completed ที่ 1449–1454.
- Root cause: control flow ของ QA step ไม่ใช้ผล return code และไม่ได้ตรวจ machine-readable QA result ก่อนเข้าสู่ delivery.
- ผลที่อาจเกิด: verifier exit non-zero แต่ไฟล์ยังถูก copy และ job รายงาน completed ได้ หากมี MP4 output อยู่แล้ว. นี่เป็นการอนุมานจาก source; ไม่ได้ทำให้ verifier ล้มเหลวเพื่อทดลองจริง.
- Corrective plan: เก็บ return code ของ Step 3 และ raise เมื่อไม่เป็น 0; ตรวจ manifest/QA result ว่า passed=true และ errors ว่าง ก่อนสร้าง/copy deliverable; เพิ่ม regression test ที่จำลอง verifier non-zero แล้วตรวจว่าไม่เกิดไฟล์ใน output/Real และ job เป็น failed. จากนั้นทำ UI+API paired test ที่ผูก job_id/request_id กับภาพสถานะ error และตรวจว่าไม่มี delivery.
- การแก้ source: ไม่ได้ทำ เพราะคำขอรอบนี้คือศึกษา repo ไม่ใช่แก้โค้ด.

### R2 — batch resume ใช้ fingerprint จาก metadata ไม่ใช่ content bytes

- ประเภท: code + documentation contract
- ความรุนแรงเชิงความเสี่ยง: ปานกลาง
- ความมั่นใจ: ยืนยัน static source; ยังไม่มี reproduction
- หลักฐาน main: [factory.py:25–37](https://github.com/lnwsj/SJ88-Ai-Agent-Auto-Cute/blob/7679c91567c1c1b04783666d25a42e956d86ffa8/src/sj88_autocute/factory.py#L25-L37) สร้าง files fingerprint จากชื่อ, stat().st_size และ int(stat().st_mtime) แล้ว hash JSON payload; [README.md:153](https://github.com/lnwsj/SJ88-Ai-Agent-Auto-Cute/blob/7679c91567c1c1b04783666d25a42e956d86ffa8/README.md#L153) และ factory.py:47 เรียก checkpoint นี้ว่า SHA256 resume.
- Root cause: digest เป็น SHA-256 ของ metadata/config payload แทน hash ของ media content.
- ผลที่อาจเกิด: เมื่อเนื้อหาไฟล์เปลี่ยนแต่ชื่อ, ขนาด และ mtime เท่าเดิม checkpoint fingerprint ไม่เปลี่ยน และ resume อาจ reuse output เดิม.
- Corrective plan: เลือก hash bytes ของ input หรือระบุใน docs ว่าเป็น metadata fingerprint พร้อมเพิ่ม test ที่เปลี่ยน bytes แล้วคง name/size/mtime และยืนยันว่าระบบไม่ reuse checkpoint เก่า.
- การแก้ source: ไม่ได้ทำในงานศึกษา.

### R3 — สาย branch มีแอปหลายชุด แต่ไม่มี parity proof กับ main

- ประเภท: scope/integration
- ความรุนแรง: ปานกลางสำหรับการนำไป deploy/เลือก checkout
- หลักฐาน: 12/13 commit divergence; WebApp, app2 และ Chat Reels skill มีอยู่ใน refactor branch tree แต่ไม่มีใน main tree.
- Root cause: งานพัฒนาอยู่คนละ branch และไม่ได้รวมเข้ากับ default branch ณ snapshot.
- Corrective plan: ก่อนติดตั้งหรือเปลี่ยนระบบ ให้ระบุ branch ที่เป็น source of truth ต่อ deployment, ทำ migration/parity checklist ของ routes/config/data และทดสอบ branch เป้าหมายจริง. ไม่ควรเลือก branch จากชื่อเพียงอย่างเดียว.

## หลักฐาน UI + API และ pair consistency

| รายการ | หลักฐาน |
|---|---|
| UI | screenshots/01_github_repository.png และ screenshots/01_github_main_commit.png |
| API request | api/request.json |
| API response | api/response.json, status 200 |
| timing | api/timing.json, elapsed ประมาณ 642.13 ms |
| request ID | 24EA:30B637:8AFD4E9:CFEB439:6B165914 |
| mode/text binding | repo_identity และ SHA-256 ของ subject ตรงกันระหว่าง request/response |
| consistency | UI แสดง short SHA 7679c91; API และ clone แสดง full SHA 7679c91567c1c1b04783666d25a42e956d86ffa8 |
| pair verdict | PASS สำหรับ repo identity provenance เท่านั้น |

การพยายามเปิดหน้า commit โดยตรงครั้งแรกได้ GitHub UI 404. แก้โดยเปิดหน้า repo แล้วตามลิงก์ commit ที่ UI แสดง; ได้หน้า commit เดียวกันและ SHA ตรงกับ API. บันทึก attempt และการแก้ทางอยู่ใน logs/attempt_history.log. สาเหตุของ 404 ครั้งแรกยังยืนยันไม่ได้ จึงจัดเป็น navigation/transient ภายนอกและไม่กล่าวว่าเป็นบั๊กของ repo.

## Test matrix และสถานะ gate

- Source identity provenance check: 1/1 ผ่าน, มี UI screenshot และ API request/response/timing ที่จับคู่ด้วย pair_id
- Product feature testcase: 0 รายการในรอบนี้; ไม่ได้เริ่ม WebApp/app2, ไม่ได้ generate/verify media และไม่ได้เรียก Vision/TTS API
- UI minimum 5 ภาพต่อ feature testcase: ไม่มี feature testcase ให้ดำเนินการ; จึงไม่สร้างภาพหลอกแทน input/generate/audio state
- pair completeness/consistency: 100% สำหรับ provenance pair จำนวน 1 คู่
- checks_passed/checks_total: 1/1 สำหรับ repo identity check
- critical_errors: 0 ในการตรวจ identity
- functional acceptance: NOT EVALUATED
- pytest/runtime acceptance: NOT RUN

ผล 1/1 เป็นการผ่านเฉพาะการยืนยันตัวตน source snapshot ไม่ใช่การรับรองคุณภาพหรือการทำงานของแอป. Artifact ของ feature runtime ที่ไม่ได้รันจะไม่ถูกอ้างว่า PASS.

## Artifact index

- report.md — รายงานฉบับนี้
- report.html — รายงาน HTML พร้อมภาพหลักฐาน
- summary.json — ผลรวมและสถานะ gate
- test_matrix.json — pair check และขอบเขตที่ไม่ได้รัน
- screenshots/*.png — ภาพ GitHub repo และ commit
- api/request.json, response.json, timing.json — request/response/timing
- pairs/source_identity__binding.json — binding และ consistency
- logs/source_identity_api.log, source_inventory.log, attempt_history.log — provenance, inventory และประวัติการลอง

## สรุปการประเมิน

การ clone และศึกษา static source เสร็จแล้ว. main คือ CLI/MCP default branch; branch refactor มีแอปและ workflow เพิ่มซึ่งยังไม่ merge. ก่อนใช้ branch refactor ส่งงานจริง ควรแก้/พิสูจน์ QA gate ของ Auto-Pilot และก่อนพึ่ง batch resume ควรตัดสินใจเรื่อง content hashing. ไม่มีการแก้โค้ดหรือ runtime test ในรอบนี้; สถานะ functional acceptance จึงยังไม่ประเมิน.
