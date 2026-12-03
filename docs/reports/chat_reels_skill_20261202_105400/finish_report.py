"""Recompute the acceptance totals and make a local, linked Thai report from the receipts."""
from pathlib import Path
import hashlib
import json
import sys
import markdown

BASE = Path(__file__).resolve().parent
def read(name):
    return json.loads((BASE / name).read_text(encoding="utf-8-sig"))
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def txt(path):
    return (BASE / path).read_text(encoding="utf8")
def link(label, file):
    return f"[{label}]({file})"

labels = ["01_open_page", "02_input_ready", "03_click_generate", "04_result_state", "05_audio_ready_or_error"]
matrix = read("test_matrix.json")["cases"]
records = []
for row in matrix:
    pair = row["pair_id"]
    binding_file = f"pairs/{pair}__binding.json"
    bound = read(binding_file)
    request, response, timing = [read(bound[k]) for k in ("request", "response", "timing")]
    wire_file = f"api/{pair}/browser_exchange.json"
    wire = read(wire_file)
    files = bound["screenshots"]
    found = [BASE / f["file"] for f in files]
    complete = len(files) == 5 and all((p.is_file() and p.name.endswith("__"+label+".png") and
        p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and digest(p) == f["sha256"])
        for f, p, label in zip(files, found, labels))
    key = (pair, request["request_id"], row["mode"], hashlib.sha256(request["body"]["text"].encode()).hexdigest())
    consistent = (bound == row and all((o["pair_id"], o["request_id"], o["mode"], o["text_sha256"]) == key
        for o in (request, response, timing)) and wire["request"] == request["body"] and
        wire["status"] == response["http"] and wire["response"] == response and timing["ms"] >= 0)
    checks = {**bound["checks"], "five_png_hashes": complete, "independent_pair_readback": consistent}
    passed = bound["pair_verdict"] == "PASS" and all(checks.values())
    records.append(dict(name=row["case"], pair_id=pair, checks=checks, complete=complete, consistent=consistent,
        http=response["http"], result="PASS" if passed else "FAIL", binding=binding_file, api=row["request"].rsplit("/",1)[0],
        wire=wire_file, images=[p.relative_to(BASE).as_posix() for p in found]))
expected = {"archive","wrong-source","no-take","reuse-http","stale-review","repeated","full-script","short-script","split-cues","unreviewed-text","keep-batch","handbook"}
all_cases = {r["pair_id"].removeprefix("skill_") for r in records} == expected and len(records) == len(expected)
total = sum(len(r["checks"]) for r in records)
passed_checks = sum(sum(r["checks"].values()) for r in records)
ok = sum(r["result"] == "PASS" for r in records)
reader = read("logs/luna_final_preview.json")
media = read("logs/media_result.json")
player = read("logs/replay_player.json")
reader_api = read("api/skill_full-script/response.json")["detail"]
history = read("attempts/01/test_matrix.json")["cases"]
initial = sum(r["pair_verdict"] == "PASS" for r in history)
page = read("logs/handbook.json")
index_ok = "All four production CLI entry points" in txt("logs/staged_test.log")
assert "RESULT: PASS" in txt("logs/media_verify.log") and player["transport_test_fixture"] and media["verified"]
assert reader_api["chars"] == reader["chars"] and reader_api["draft_hash"] == hashlib.sha256(reader["thai"].encode()).hexdigest()
assert '"tts_calls": 0, "tts_reused": 1' in txt("logs/reuse.log") and reader_api["voice_files"] == 0
critical = len(records) - ok + int(not all_cases) + int(not index_ok)
verdict = "PASS" if all_cases and ok == len(expected) and total == passed_checks and not critical else "FAIL"
summary = dict(project="SJ88-Ai-Agent-Auto-Cute",scope="local chat skill acceptance via loopback QA UI and API",
    verdict=verdict, checks_total=total,checks_passed=passed_checks, cases_total=len(expected),cases_passed=ok,
    pair_completeness_percent=round(100*sum(r["complete"] for r in records)/len(expected),2),
    pair_consistency_percent=round(100*sum(r["consistent"] for r in records)/len(expected),2), critical_errors=critical,
    latest_screenshots=sum(len(r["images"]) for r in records), actual_test_reader="gpt-6-luna", requested_reader="GPT 6.1 Luna",
    reader_chars=reader["chars"], reader_cues=len(reader["phrases"]), live_tts_requests=0, offline_tts_replay=1,
    visual_revision_tts_requests=0, local_media_sha256=media["files"]["reels"], final_mix_sync_max_seconds=media["sync_max_s"],
    paired_case_history=[dict(passed=initial,total=len(history),matrix="attempts/01/test_matrix.json"),dict(passed=ok,total=len(records),matrix="test_matrix.json")],
    staged_unit_tests=7, staged_snapshot_tests_passed=index_ok, handbook_viewports=page["cases"])
(BASE/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
parts=["# ผลตรวจสกิลตัด Reels ผ่านแชท", "",
    f"**{verdict} สำหรับสกิลในเครื่อง** · จับคู่ภาพเบราว์เซอร์กับ API ได้ {ok}/{len(expected)} กรณี ตรวจผ่าน {passed_checks}/{total} ข้อ มีภาพตามลำดับ {summary['latest_screenshots']} ภาพ ข้อผิดพลาดวิกฤต {critical} รายการ",
    "", f"หลักฐานครบ {summary['pair_completeness_percent']:g}% และตรงกัน {summary['pair_consistency_percent']:g}% ตรวจซ้ำจากไฟล์ PNG, SHA-256, request ID, โหมด, แฮชข้อความ และผลตอบ HTTP ที่เบราว์เซอร์ได้รับจริง [ตารางผลดิบ](test_matrix.json) · [ผลรวม JSON](summary.json)",
    "", "[คู่มือพร้อมสารบัญ](../../CHAT_REELS_LUNA.html) · [ข้อกำหนดสกิล](../../../.agents/skills/sj88-chat-reels/SKILL.md) · [หน้าคู่มือจอใหญ่](handbook/desktop.png) · [หน้าคู่มือมือถือ](handbook/mobile.png)",
    "", "## สิ่งที่ทดสอบ", "",
    "ผู้ใช้สั่งงานด้วยพาธในแชท การทดสอบเปิดหน้าตรวจบน 127.0.0.1 แล้วกดปุ่มให้ API ตรวจคำสั่งจริงในเครื่อง สถานะ 422 ในกรณีคัดข้อมูลเก่า ส่งบทผิด หรือสั่งใช้เทกที่ไม่มี เป็นผลการปฏิเสธตามที่ออกแบบไว้ รายงานนี้วัดการทำงานของสกิลและตัวตรวจในเครื่อง",
    "",f"ให้ผู้ทดสอบอิสระรุ่น gpt-6-luna อ่านคู่มือแล้วทำบทจากป้ายโอ๊ตแครกเกอร์รสซีซอลต์ 18 วินาที บทสุดท้าย {reader['chars']} ตัวอักษร อยู่ในช่วง {reader['natural_fit_window'][0]}–{reader['natural_fit_window'][1]} ได้ {len(reader['phrases'])} คู่ซับไทย–อังกฤษ ใช้โควตาเสียง 0 ครั้ง รุ่นที่ขอคือ GPT 6.1 Luna และรุ่นที่ระบบเปิดให้ทดสอบครั้งนี้คือ gpt-6-luna การให้คะแนนความน่ากินและการออกเสียงด้วยหูยังต้องอาศัยคนฟัง [ภาพที่ Luna ได้รับ](handbook/luna-input.jpg) · [บทเต็ม](logs/luna_final_preview.json) · [ผลคำสั่ง](logs/luna_final.log)",
    "",f"อีกกรณีใช้ฟุตเทจชีสดิปจริงหนึ่งต้นฉบับและเสียงเทกที่บันทึกไว้จากงานก่อน ตัวจำลองตอบคำขอสังเคราะห์ภายในเครื่องหนึ่งครั้ง รอบแก้ภาพใช้เสียงเดิมและมีคำขอเสียงใหม่ 0 ครั้ง เรนเดอร์ Reels 1080 × 1920 และเปิดไฟล์จากคลังทดลองด้วย Chrome ซับตรงกับเสียงภายใน {media['sync_max_s']:.3f} วินาทีที่คลาดมากที่สุดในกลุ่มวลีที่ Whisper จับคู่ได้ รายงานตัวเรนเดอร์ระบุ 13 วลีที่จับคู่ได้จากซับ 20 ช่วง, ป้าย 3 จุด, FX 2/2 จุดใน Reels และความดัง -14.8 LUFS [เฟรมที่ตรวจ](handbook/reel-review.jpg) · [ผลตรวจเสียงและภาพ](logs/media_verify.log) · [ผลเปิด MP4](logs/replay_player.json) · [ผลแก้ภาพ](logs/reuse.log)",
    "", "ไฟล์ Reels ที่เก็บซ้ำและไฟล์รวมแบตช์มี SHA-256 ตรงกัน " + chr(96) + media["files"]["reels"] + chr(96) + " การทดสอบใช้คลังชั่วคราว คำเตือนตัวเรนเดอร์ของตัวอย่างคือ TikTok เร่งเสียง 1.12 เท่า และวิดีโอจัตุรัสดึงเอฟเฟกต์สินค้าได้ 1 ใน 2 ตำแหน่ง ส่วนการกด Generate บนเว็บตัดต่อจริงมีสถานะ FAIL ในรายงานตัวอย่างเพราะคลิปนี้ผลิตจากแชท ผู้ทดสอบไม่ได้เรียก Google TTS สด [ผลแต่ละไฟล์](logs/media_result.json) · [ผลเก็บไฟล์](logs/save_final.log)",
    "", "## กรณีทดสอบล่าสุด", "",
    "| กรณี | ผลและ HTTP | ภาพ 5 ขั้นตามลำดับ | ใบรับและคู่หลักฐาน |",
    "|---|---|---|---|"]
for r in records:
    imgs = " · ".join(link(str(i), f) for i,f in enumerate(r["images"],1))
    receipts = " · ".join(link(k, f"{r['api']}/{k}.json") for k in ("request","response","timing"))
    parts.append(f"| {r['name']} | {r['result']} · {r['http']} | {imgs} | {receipts} · {link('browser',r['wire'])} · {link('pair',r['binding'])} |")
parts += ["", "## ประวัติสิ่งที่แก้และตรวจซ้ำ","",
    f"1. ตัวตรวจงานเต็มขอปกและ FX แม้ผู้ใช้ต้องการดูบทอย่างเดียว รอบทดสอบก่อนแก้ได้ {initial}/{len(history)} คู่ อีกคู่ได้ HTTP 500 เพราะฟิกซ์เจอร์บทเต็มยังไม่พร้อม เบราว์เซอร์รอแล้วหมดเวลา จึงเพิ่มทางเดิน script ที่ทำต่อได้จากป้ายสินค้าและกำหนดให้สร้างบทเต็มได้จริงก่อนเริ่มชุดทดสอบ [รอบที่ล้ม](attempts/01/test_matrix.json) · [ผล HTTP](attempts/01/api/skill_full-script/response.json) · [ข้อความที่ Luna พบ](logs/luna_first.log)",
    "2. บทสั้นและบทยืดด้วยการคัดวลีซ้ำผ่านได้ง่าย เพิ่มช่วงความยาวตามคลิป ตรวจวลีสามช่วงที่ซ้ำกัน แยกคำสั่งดูฮุกสั้น และตรวจชื่อภาษาละตินที่ยังไม่มีคำอ่านภาษาไทย [หลักฐานคำซ้ำ](logs/luna_repeated_draft.json) · [ผลทดสอบฮุกและบทเต็ม](api/skill_short-script/response.json)",
    "3. การใส่ทั้งประโยคลงพจนานุกรมทำให้ตัดซับผิด เพิ่มคำแนะนำในข้อความผิดพลาดและคำสั่ง cues สำหรับช่วยแบ่งย่อหน้าไทยออกเป็นวลี จากนั้นให้ผู้อ่านใส่คำแปลและอ่านบทต่อเนื่องเพื่อตรวจสำนวน [บันทึกตัวตัดคำ](logs/luna_tokenizer_failure.log) · [ผลรักษาข้อความไทย](api/skill_split-cues/response.json)",
    "4. ตัวตัดต่อเดิมสามารถขอเสียงใหม่เมื่อใช้โหมดแก้ภาพแล้วแคชใช้ไม่ได้ สกิลตรวจบทกับแฮชเสียงและปิด HTTP ที่ตัวส่งในโหมด reuse ทดสอบทั้งแคชหายและความพยายามส่งคำขอจริงถึงชั้น HTTP [ผลแคชหาย](api/skill_no-take/response.json) · [ผลตัวส่ง HTTP](api/skill_reuse-http/response.json)",
    "5. รอบตรวจ Git ครั้งแรกใช้แฮช HTML จาก ZIP ที่ Git บน Windows แปลงขึ้นบรรทัดใหม่ จึงได้ผลต่างแม้เนื้อหาตรงกัน แก้เครื่องมือตรวจให้อ้างอิงไบต์ของ Git blob โดยตรงและสร้าง ZIP โดยคง LF จากนั้นสร้าง HTML ซ้ำและเทียบ SHA ของไบต์ [ผลตรวจครั้งแรก](attempts/02-index/staged_test.log) · [ผลรวมรอบแรก](attempts/02-index/summary.json) · [ผลตรวจซ้ำ](logs/staged_test.log)",
    "", "## หลักฐานการส่งมอบ","",
    "ตรวจ CLI ทั้งสี่จาก Git tree ที่เตรียม commit ทดสอบหน่วย 7 ข้อ สร้างคู่มือซ้ำแล้วตรวจไบต์ตรงกับที่ส่งมอบ และตรวจสกิลด้วย quick_validate.py [ผลจากชุดไฟล์ที่จะ commit](logs/staged_test.log) · [การตรวจคู่มือสองขนาดจอ](logs/handbook.json) · [กรณีไม่มีไฟล์ต้นฉบับ](logs/missing_sources.json)",
    "", "บันทึกงานใน AI Full Dev ของโครงการ SJ88-Ai-Agent-Auto-Cute [กิจกรรมเริ่มและระหว่างทำ](logs/tracker.log)"]
if (BASE/"logs/git_delivery.log").is_file():
    parts.append("\n[ผลเปรียบเทียบ SHA ของ Git ในเครื่องและบน remote](logs/git_delivery.log)")
if (BASE/"logs/tracker_done.log").is_file():
    parts.append("\n[ผลปิดงานใน AI Full Dev](logs/tracker_done.log)")
md = "\n".join(parts)+"\n"
(BASE/"report.md").write_text(md,encoding="utf8")
body = markdown.markdown(md,extensions=["tables","fenced_code"])
css = "body{max-width:1150px;margin:auto;padding:24px;color:#1c2d24;background:#fafaf6;font:16px/1.65 'Leelawadee UI',Tahoma,sans-serif}h1,h2{line-height:1.4}a{color:#24613e}table{display:block;overflow:auto;border-collapse:collapse}th,td{border:1px solid #c5cec5;text-align:left;padding:7px}code{overflow-wrap:anywhere}"
(BASE/"report.html").write_text('<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ผลตรวจสกิลตัด Reels ผ่านแชท</title><style>'+css+"</style><main>"+body+"</main></html>",encoding="utf8")
from bs4 import BeautifulSoup
for a in BeautifulSoup(body,"html.parser").find_all("a",href=True):
    if not (BASE/a["href"]).resolve().is_file():
        raise SystemExit("Missing linked evidence " + a["href"])
print(verdict, ok, "/", len(expected), "cases,", passed_checks, "/", total, "checks,", critical, "critical")
sys.exit(0 if verdict == "PASS" else 1)
